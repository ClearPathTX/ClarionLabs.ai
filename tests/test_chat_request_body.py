"""
Tests for fix 86e03k740: /chat and /chat/stream accept JSON body, not query params.

Verifies:
  1. Both endpoints accept JSON body (json= works, returns 200)
  2. Both endpoints reject bare query params (params= returns 422)
  3. /chat/stream uses generate_smart_insight (full pipeline), not the old
     _fetch_campaign_data + stream_insight path
  4. /chat/stream now saves data_summary on the assistant message
  5. /chat/stream extracts context_memory for multi-turn conversations
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, BigInteger, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    Conversation, Message, Organization, OrganizationMember, User,
)
from app.core.security import get_current_active_user, get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.llm_api import router as llm_router

# ---------------------------------------------------------------------------
# PostgreSQL type shims for SQLite
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ---------------------------------------------------------------------------
# In-memory DB — only tables our endpoints actually touch
# ---------------------------------------------------------------------------
_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    Conversation.__table__,
    Message.__table__,
]

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def _fk_pragma(dbapi_conn, _):
    dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_ID = "org-chat-fix-test-0001"


@pytest.fixture(scope="module", autouse=True)
def _tables():
    Base.metadata.create_all(bind=engine, tables=_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TABLES)


@pytest.fixture
def db():
    session = TestingSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for tbl in reversed(_TABLES):
        session.execute(tbl.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed(db):
    org = Organization(id=ORG_ID, name="Fix Test Org", slug="fix-test-org",
                       industry="addiction_treatment", status="active")
    db.add(org)
    db.flush()
    user = User(email="fix@test.com", hashed_password="x",
                full_name="Fix User", is_active=True, role="admin")
    db.add(user)
    db.flush()
    db.add(OrganizationMember(
        id=f"mem-{user.id}", organization_id=ORG_ID,
        user_id=user.id, role="admin", status="active",
    ))
    db.commit()
    return user


def _build(user, db_session):
    app = FastAPI()
    app.include_router(llm_router, prefix="/api/v1")

    def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
        organization=MagicMock(id=ORG_ID),
        membership=MagicMock(),
        user=user,
        org_id=ORG_ID,
        is_platform_admin=False,
    )
    return app


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestChatBodyParams:
    """
    Fix 86e03k740 — /chat and /chat/stream must accept JSON body, not query params.
    """

    # ------------------------------------------------------------------ /chat

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_chat_accepts_json_body(self, MockGen, db, seed):
        """POST /chat with json= body returns 200."""
        MockGen.return_value.generate_smart_insight = AsyncMock(return_value={
            "response": "All good.", "data_summary": {},
        })
        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat", json={"message": "How are campaigns?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["response"] == "All good."
        assert "conversation_id" in data

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_chat_rejects_query_params(self, MockGen, db, seed):
        """POST /chat with params= (old style) must return 422 — message is required in body."""
        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat", params={"message": "How are campaigns?"})
        assert resp.status_code == 422

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_chat_calls_generate_smart_insight(self, MockGen, db, seed):
        """POST /chat must invoke generate_smart_insight (full pipeline)."""
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Smart response.", "data_summary": {"campaigns_analyzed": 3},
        })
        with TestClient(_build(seed, db)) as c:
            c.post("/api/v1/llm/chat", json={"message": "Keyword analysis"})

        instance.generate_smart_insight.assert_awaited_once()
        call_kwargs = instance.generate_smart_insight.call_args.kwargs
        assert call_kwargs["user_message"] == "Keyword analysis"

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_chat_passes_conversation_id_in_body(self, MockGen, db, seed):
        """POST /chat with conversation_id in body loads existing conversation."""
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Follow-up.", "data_summary": {},
        })
        # Create a conversation first
        conv = Conversation(title="Existing", user_id=seed.id,
                            organization_id=ORG_ID, tags=[])
        db.add(conv)
        db.commit()

        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat",
                          json={"message": "Follow up", "conversation_id": conv.id})
        assert resp.status_code == 200
        assert resp.json()["conversation_id"] == conv.id

    # -------------------------------------------------------------- /chat/stream

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_stream_accepts_json_body(self, MockGen, db, seed):
        """POST /chat/stream with json= body returns 200."""
        MockGen.return_value.generate_smart_insight = AsyncMock(return_value={
            "response": "Streamed response.", "data_summary": {},
        })
        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat/stream",
                          json={"message": "How are campaigns?"})
        assert resp.status_code == 200
        assert "Streamed" in resp.text

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_stream_rejects_query_params(self, MockGen, db, seed):
        """POST /chat/stream with params= (old style) must return 422."""
        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat/stream",
                          params={"message": "How are campaigns?"})
        assert resp.status_code == 422

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_stream_calls_generate_smart_insight_not_old_pipeline(self, MockGen, db, seed):
        """
        POST /chat/stream must call generate_smart_insight (full pipeline).
        The old path (_fetch_campaign_data + stream_insight) must NOT be called.
        """
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Pipeline response.", "data_summary": {},
        })

        with TestClient(_build(seed, db)) as c:
            c.post("/api/v1/llm/chat/stream", json={"message": "Spend this week"})

        instance.generate_smart_insight.assert_awaited_once()
        # Old path methods must NOT have been called
        instance._fetch_campaign_data.assert_not_called()

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_stream_saves_data_summary_on_assistant_message(self, MockGen, db, seed):
        """
        POST /chat/stream must persist data_summary on the assistant Message row.
        The original endpoint omitted this, breaking multi-turn context memory.
        """
        summary = {"campaigns_analyzed": 5, "context_memory": {"key": "value"}}
        MockGen.return_value.generate_smart_insight = AsyncMock(return_value={
            "response": "Here is the analysis.", "data_summary": summary,
        })

        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat/stream", json={"message": "Analyze"})
        assert resp.status_code == 200

        conv_id = db.query(Conversation).filter(
            Conversation.user_id == seed.id
        ).order_by(Conversation.id.desc()).first().id

        assistant_msg = db.query(Message).filter(
            Message.conversation_id == conv_id,
            Message.role == "assistant",
        ).first()
        assert assistant_msg is not None
        assert assistant_msg.data_summary == summary

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_stream_passes_context_memory_on_followup(self, MockGen, db, seed):
        """
        POST /chat/stream with an existing conversation_id must extract
        context_memory from the last assistant message and pass it as
        last_data_summary to generate_smart_insight.
        """
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Follow-up answer.", "data_summary": {},
        })

        # Seed: conversation with one assistant message that has context_memory
        conv = Conversation(title="Prior conv", user_id=seed.id,
                            organization_id=ORG_ID, tags=[])
        db.add(conv)
        db.flush()
        db.add(Message(
            conversation_id=conv.id, organization_id=ORG_ID,
            role="assistant", content="Prior answer.", error=False,
            data_summary={"context_memory": {"last_campaigns": [123]}},
        ))
        db.commit()

        with TestClient(_build(seed, db)) as c:
            resp = c.post("/api/v1/llm/chat/stream",
                          json={"message": "What about this week?",
                                "conversation_id": conv.id})
        assert resp.status_code == 200

        call_kwargs = instance.generate_smart_insight.call_args.kwargs
        assert call_kwargs.get("last_data_summary") == {"last_campaigns": [123]}
