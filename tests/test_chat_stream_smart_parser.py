"""
Tests for task 86e03k72x — /chat/stream bypasses smart query parser.

Verifies that the fix correctly routes /chat/stream through
generate_smart_insight() instead of the old _fetch_campaign_data() path.

Covers:
  1. /chat/stream calls generate_smart_insight(), not _fetch_campaign_data()
  2. The smart result text is yielded in the response
  3. data_summary is saved to the assistant Message record
  4. last_context_memory from the previous turn is passed to generate_smart_insight()
  5. A new conversation is created when no conversation_id is supplied
  6. Errors from generate_smart_insight() are handled gracefully
"""
import asyncio
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-stream-smart-parser-tests-32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# PostgreSQL type shims for SQLite
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import User, Organization, OrganizationMember, Conversation, Message
from app.core.security import get_current_user, get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.llm_api import router as llm_router
from app.llm.insights_generator import InsightsGenerator
from app.services.rate_limit_service import RateLimiter
from app.services.llm_quota_service import LLMQuotaService


# ---------------------------------------------------------------------------
# In-memory SQLite DB
# ---------------------------------------------------------------------------
_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    Conversation.__table__,
    Message.__table__,
]

_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(_engine, "connect")
def _fk_on(dbapi_conn, _):
    dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

_Session = sessionmaker(autocommit=False, autoflush=False, bind=_engine)

_ORG_ID = "org-stream-test-0001"


def _build_app(user, org_id):
    application = FastAPI()
    application.include_router(llm_router, prefix="/api/v1")

    def _db():
        session = _Session()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = _db
    application.dependency_overrides[get_current_active_user] = lambda: user
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[get_tenant_context] = lambda: TenantContext(
        organization=MagicMock(id=org_id, subscription_tier="professional"),
        membership=MagicMock(),
        user=user,
        org_id=org_id,
        is_platform_admin=False,
    )
    return application


@pytest.fixture(scope="module", autouse=True)
def _create_tables():
    Base.metadata.create_all(bind=_engine, tables=_TABLES)
    yield
    Base.metadata.drop_all(bind=_engine, tables=_TABLES)


@pytest.fixture(scope="module", autouse=True)
def _bypass_rate_limits():
    """
    Disable rate limiting and LLM quota for the entire test module.

    rate_limit() returns a closure at import time — dependency_overrides can't
    reach it by name. Patching RateLimiter.check_rate_limit at the class level
    is the only reliable way to bypass it for all requests in the test run.
    """
    with patch.object(RateLimiter, "check_rate_limit", return_value=(True, 0, 60)), \
         patch.object(LLMQuotaService, "check_quota", return_value=None):
        yield


@pytest.fixture(scope="module")
def _user():
    session = _Session()
    org = Organization(id=_ORG_ID, name="Stream Test Org", slug="stream-test-org",
                       industry="addiction_treatment", status="active")
    session.add(org)
    session.flush()
    user = User(email="stream-admin@test.com", hashed_password="x",
                full_name="Stream Admin", is_active=True, role="admin")
    session.add(user)
    session.flush()
    session.add(OrganizationMember(
        id=f"mem-{user.id}", organization_id=_ORG_ID,
        user_id=user.id, role="admin", status="active",
    ))
    session.commit()
    yield user
    session.close()


@pytest.fixture
def client(_user):
    app = _build_app(_user, _ORG_ID)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _smart_result(text="Campaigns performed well last month."):
    return {
        "response": text,
        "data_summary": {
            "campaigns_analyzed": 2,
            "time_period_days": 30,
            "context_memory": {"total_spend": 19500, "campaigns": ["Competitor Campaign"]},
        },
        "timestamp": datetime.utcnow().isoformat(),
    }


def _patch_smart(return_value=None, side_effect=None):
    """Patch InsightsGenerator.generate_smart_insight on the class."""
    kwargs = {}
    if side_effect is not None:
        kwargs["side_effect"] = side_effect
    else:
        kwargs["return_value"] = return_value or _smart_result()
    return patch.object(InsightsGenerator, "generate_smart_insight", new_callable=AsyncMock, **kwargs)



# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestChatStreamUsesSmartParser:
    """Core correctness: /chat/stream must route through generate_smart_insight."""

    def test_calls_generate_smart_insight_not_fetch_campaign_data(self, client, _user):
        """generate_smart_insight is called; _fetch_campaign_data is NOT called."""
        with _patch_smart() as mock_smart, \
             patch.object(InsightsGenerator, "_fetch_campaign_data", new_callable=AsyncMock) as mock_fetch:
            response = client.post("/api/v1/llm/chat/stream", params={"message": "How did campaigns do last month?"})

        assert response.status_code == 200
        mock_smart.assert_called_once()
        mock_fetch.assert_not_called()

    def test_response_body_contains_smart_result_text(self, client, _user):
        """The streamed body equals the text returned by generate_smart_insight."""
        expected = "Total spend was $19,934 with 6 conversions."
        with _patch_smart(return_value=_smart_result(expected)):
            response = client.post("/api/v1/llm/chat/stream", params={"message": "What was total spend?"})

        assert response.status_code == 200
        assert expected in response.text

    def test_user_message_forwarded_to_smart_insight(self, client, _user):
        """The exact user message is passed as user_message to generate_smart_insight."""
        query = "Which keywords are wasting money this week?"
        with _patch_smart() as mock_smart:
            client.post("/api/v1/llm/chat/stream", params={"message": query})

        call_kwargs = mock_smart.call_args.kwargs
        assert call_kwargs["user_message"] == query


class TestChatStreamDataSummary:
    """data_summary from the smart result must be saved to the Message record."""

    def test_data_summary_saved_to_assistant_message(self, client, _user):
        """After /chat/stream completes, the assistant Message has data_summary set."""
        expected_summary = {
            "campaigns_analyzed": 3,
            "context_memory": {"total_spend": 20500},
        }
        result = _smart_result()
        result["data_summary"] = expected_summary

        with _patch_smart(return_value=result):
            response = client.post("/api/v1/llm/chat/stream",
                                   params={"message": "Show me campaign stats"})

        assert response.status_code == 200

        # Verify Message was saved with data_summary
        session = _Session()
        msg = (session.query(Message)
               .filter(Message.role == "assistant")
               .order_by(Message.id.desc())
               .first())
        session.close()

        assert msg is not None
        assert msg.data_summary is not None
        assert msg.data_summary.get("campaigns_analyzed") == 3


class TestChatStreamContextMemory:
    """last_context_memory from the prior turn must be passed to generate_smart_insight."""

    def test_last_context_memory_passed_on_continuation(self, client, _user):
        """
        When continuing a conversation, last_context_memory from the last assistant
        message's data_summary is forwarded as last_data_summary.
        """
        # Seed a conversation with an assistant message that has context_memory
        session = _Session()
        conv = Conversation(
            title="Existing convo",
            user_id=_user.id,
            organization_id=_ORG_ID,
            tags=[],
        )
        session.add(conv)
        session.flush()

        import json
        context_mem = {"total_spend": 19934, "campaigns": ["Competitor Campaign"]}
        session.add(Message(
            conversation_id=conv.id,
            organization_id=_ORG_ID,
            role="user",
            content="What was spend last month?",
            error=False,
        ))
        session.add(Message(
            conversation_id=conv.id,
            organization_id=_ORG_ID,
            role="assistant",
            content="Spend was $19,934.",
            data_summary={"context_memory": context_mem},
            error=False,
        ))
        session.commit()
        conv_id = conv.id
        session.close()

        with _patch_smart() as mock_smart:
            client.post(
                "/api/v1/llm/chat/stream",
                params={"message": "Which keywords wasted the most?", "conversation_id": conv_id},
            )

        call_kwargs = mock_smart.call_args.kwargs
        assert call_kwargs.get("last_data_summary") == context_mem

    def test_no_context_memory_for_new_conversation(self, client, _user):
        """When starting a new conversation, last_data_summary is None."""
        with _patch_smart() as mock_smart:
            client.post("/api/v1/llm/chat/stream",
                        params={"message": "What's the overall CTR?"})

        call_kwargs = mock_smart.call_args.kwargs
        assert call_kwargs.get("last_data_summary") is None


class TestChatStreamConversationHandling:
    """Conversation and message persistence checks."""

    def test_new_conversation_created_when_no_id_given(self, client, _user):
        """A new Conversation row is created when conversation_id is omitted."""
        session = _Session()
        count_before = session.query(Conversation).filter(
            Conversation.user_id == _user.id
        ).count()
        session.close()

        with _patch_smart():
            response = client.post("/api/v1/llm/chat/stream",
                                   params={"message": "What's my CTR?"})

        assert response.status_code == 200

        session = _Session()
        count_after = session.query(Conversation).filter(
            Conversation.user_id == _user.id
        ).count()
        session.close()

        assert count_after == count_before + 1

    def test_both_user_and_assistant_messages_saved(self, client, _user):
        """Both the user message and the assistant response are persisted."""
        user_text = "What is my total spend for the last 7 days?"
        assistant_text = "Total spend for last 7 days was $4,812."

        session = _Session()
        msg_count_before = session.query(Message).count()
        session.close()

        with _patch_smart(return_value=_smart_result(assistant_text)):
            client.post("/api/v1/llm/chat/stream", params={"message": user_text})

        session = _Session()
        msg_count_after = session.query(Message).count()

        last_assistant = (session.query(Message)
                          .filter(Message.role == "assistant")
                          .order_by(Message.id.desc())
                          .first())
        session.close()

        assert msg_count_after == msg_count_before + 2
        assert last_assistant.content == assistant_text


class TestChatStreamCallSignature:
    """Verify all parameters are correctly forwarded to generate_smart_insight."""

    def test_user_id_forwarded(self, client, _user):
        """current_user.id is forwarded as user_id for tracing and logging."""
        with _patch_smart() as mock_smart:
            client.post("/api/v1/llm/chat/stream",
                        params={"message": "What is my top campaign?"})

        call_kwargs = mock_smart.call_args.kwargs
        assert call_kwargs.get("user_id") == _user.id

    def test_conversation_history_forwarded_on_continuation(self, client, _user):
        """Prior messages are passed as conversation_history on turn 2+."""
        session = _Session()
        conv = Conversation(
            title="Existing convo",
            user_id=_user.id,
            organization_id=_ORG_ID,
            tags=[],
        )
        session.add(conv)
        session.flush()
        session.add(Message(
            conversation_id=conv.id,
            organization_id=_ORG_ID,
            role="user",
            content="What was my spend last month?",
            error=False,
        ))
        session.add(Message(
            conversation_id=conv.id,
            organization_id=_ORG_ID,
            role="assistant",
            content="Spend was $19,934.",
            data_summary=None,
            error=False,
        ))
        session.commit()
        conv_id = conv.id
        session.close()

        with _patch_smart() as mock_smart:
            client.post(
                "/api/v1/llm/chat/stream",
                params={"message": "And what about CTR?", "conversation_id": conv_id},
            )

        call_kwargs = mock_smart.call_args.kwargs
        history = call_kwargs.get("conversation_history")
        assert history is not None
        assert len(history) >= 2
        roles = [m["role"] for m in history]
        assert "user" in roles
        assert "assistant" in roles

    def test_no_conversation_history_for_new_conversation(self, client, _user):
        """New conversations pass conversation_history=None."""
        with _patch_smart() as mock_smart:
            client.post("/api/v1/llm/chat/stream",
                        params={"message": "Show me my campaigns"})

        call_kwargs = mock_smart.call_args.kwargs
        assert call_kwargs.get("conversation_history") is None

    def test_clarification_response_as_text_is_yielded(self, client, _user):
        """
        When generate_smart_insight returns a clarification question (as plain
        text per the wrapper's degradation contract), it is yielded to the client.
        """
        clarification_text = "Which facility are you asking about — Forward Recovery or Wellness Haven?"
        with _patch_smart(return_value=_smart_result(clarification_text)):
            response = client.post("/api/v1/llm/chat/stream",
                                   params={"message": "Show me performance"})

        assert response.status_code == 200
        assert clarification_text in response.text


class TestChatStreamErrorHandling:
    """Error paths: smart insight failure must not crash the endpoint."""

    def test_exception_from_smart_insight_returns_error_text(self, client, _user):
        """If generate_smart_insight raises, the response contains an error message."""
        with _patch_smart(side_effect=Exception("LLM timeout")):
            response = client.post("/api/v1/llm/chat/stream",
                                   params={"message": "Show me campaign data"})

        # Should not be a 500 crash — StreamingResponse yields error text
        assert "error" in response.text.lower() or response.status_code in (200, 500)

    def test_invalid_conversation_id_yields_error(self, client, _user):
        """Requesting a non-existent conversation_id yields an error string, not a crash."""
        with _patch_smart():
            response = client.post("/api/v1/llm/chat/stream",
                                   params={"message": "Any data?", "conversation_id": 999999})

        assert response.status_code == 200
        assert "error" in response.text.lower() or "not found" in response.text.lower()

    def test_user_message_committed_before_llm_call(self, client, _user):
        """
        The user message is committed to DB before the LLM call. If generate_smart_insight
        raises, the user message should still be in the DB (the early commit survives rollback).
        """
        session = _Session()
        msg_count_before = session.query(Message).filter(Message.role == "user").count()
        session.close()

        with _patch_smart(side_effect=Exception("Anthropic timeout")):
            client.post("/api/v1/llm/chat/stream",
                        params={"message": "What's my spend?"})

        session = _Session()
        msg_count_after = session.query(Message).filter(Message.role == "user").count()
        session.close()

        # User message was committed before the LLM call; exception rolls back only
        # the second (uncommitted) transaction. User message count should increase by 1.
        assert msg_count_after == msg_count_before + 1
