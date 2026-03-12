"""
Tests for atomic transaction behavior in /chat and /chat/stream endpoints.

Bug: 86e03kwgy — Uncommitted conversation record on exception between
flush() and commit() in /chat endpoint.

Verifies:
  1. Non-streaming /chat, new conversation, Claude fails
       → zero Conversation rows, zero Message rows (nothing written)
  2. Non-streaming /chat, new conversation, Claude succeeds
       → conversation + user_message + assistant_message all in DB atomically
  3. Non-streaming /chat, existing conversation, Claude fails
       → no new messages; existing conversation untouched
  4. Non-streaming /chat, existing conversation, Claude succeeds
       → user_message + assistant_message appended to existing conversation
  5. Streaming /chat/stream, new conversation, stream raises AFTER early commit
       → error assistant_message saved (conversation not left orphaned)
  6. Streaming /chat/stream, new conversation, stream succeeds
       → all records saved, assistant content matches streamed output
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-for-testing-only")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from sqlalchemy import create_engine, BigInteger, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# ---------------------------------------------------------------------------
# SQLite compatibility shims (mirrors conftest.py)
# ---------------------------------------------------------------------------

@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.db.session import Base
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, Conversation, Message,
    RevokedToken, UserEmailPreference, MessageTemplate, LLMTokenUsage,
    AdGroupPerformance, FacilityService, CampaignAlert, Notification,
)
from app.models.activity_models import UserActivity, SecurityEvent
from app.core.security import get_password_hash
from app.core.tenant import TenantContext
from app.routes.llm_api import chat_with_assistant, stream_chat_with_assistant

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    FacilityService.__table__,
    AdGroupPerformance.__table__,
    CampaignAlert.__table__,
    UserEmailPreference.__table__,
    Conversation.__table__,
    Message.__table__,
    Notification.__table__,
    MessageTemplate.__table__,
    LLMTokenUsage.__table__,
    UserActivity.__table__,
    SecurityEvent.__table__,
]

ORG_ID = "00000000-0000-4000-a000-cccccccccccc"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(conn, _):
        conn.cursor().execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield engine


@pytest.fixture
def db(test_engine):
    """Fresh session; all rows deleted after each test."""
    Session = sessionmaker(bind=test_engine)
    session = Session()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seeded(db):
    """Create one org and one user."""
    org = Organization(
        id=ORG_ID,
        name="Test Org",
        slug="test-org",
        industry="addiction_treatment",
        status="active",
    )
    db.add(org)
    db.flush()

    user = User(
        email="test@testorg.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Test User",
        is_active=True,
        role="admin",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"org": org, "user": user}


@pytest.fixture
def ctx():
    mock = MagicMock(spec=TenantContext)
    mock.org_id = ORG_ID
    return mock


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _claude_result(text="Here is your insight."):
    return {"response": text, "data_summary": {"context_memory": None}}


async def _consume(streaming_response):
    """Drain a StreamingResponse body iterator; return concatenated string."""
    chunks = []
    async for chunk in streaming_response.body_iterator:
        if isinstance(chunk, bytes):
            chunks.append(chunk.decode())
        else:
            chunks.append(chunk)
    return "".join(chunks)


# ---------------------------------------------------------------------------
# Non-streaming /chat
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_new_conversation_claude_failure_leaves_zero_records(db, seeded, ctx):
    """
    CORE BUG SCENARIO (non-streaming).
    Before fix: flush() got conv.id, Claude failed, rollback() silently dropped
    the flushed-but-uncommitted Conversation and both Messages.
    After fix: Claude is called BEFORE any DB write, so failure leaves nothing.
    """
    user = seeded["user"]

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        MockIG.return_value.generate_smart_insight = AsyncMock(
            side_effect=Exception("Claude API timeout")
        )

        with pytest.raises(HTTPException) as exc:
            await chat_with_assistant(
                message="What are my top campaigns?",
                conversation_id=None,
                marketing_db=db,
                app_db=db,
                current_user=user,
                ctx=ctx,
                _rate_limit=None,
                _quota=None,
            )

    assert exc.value.status_code == 500
    assert db.query(Conversation).count() == 0, "Conversation must not be written on Claude failure"
    assert db.query(Message).count() == 0, "Messages must not be written on Claude failure"


@pytest.mark.asyncio
async def test_new_conversation_claude_success_writes_all_three_records(db, seeded, ctx):
    """
    Happy path (non-streaming, new conversation).
    Conversation + user_message + assistant_message all saved in one commit.
    """
    user = seeded["user"]

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        MockIG.return_value.generate_smart_insight = AsyncMock(
            return_value=_claude_result("Your top campaign is X.")
        )

        result = await chat_with_assistant(
            message="What is my top campaign?",
            conversation_id=None,
            marketing_db=db,
            app_db=db,
            current_user=user,
            ctx=ctx,
            _rate_limit=None,
            _quota=None,
        )

    assert result["response"] == "Your top campaign is X."
    assert db.query(Conversation).count() == 1
    conv_id = result["conversation_id"]
    messages = db.query(Message).filter(Message.conversation_id == conv_id).all()
    assert len(messages) == 2
    roles = {m.role for m in messages}
    assert roles == {"user", "assistant"}


@pytest.mark.asyncio
async def test_existing_conversation_claude_failure_leaves_no_new_messages(db, seeded, ctx):
    """
    Claude fails on an existing conversation.
    The pre-existing conversation must survive; no orphaned messages.
    """
    user = seeded["user"]

    conv = Conversation(
        title="Pre-existing convo",
        user_id=user.id,
        organization_id=ORG_ID,
        tags=[],
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        MockIG.return_value.generate_smart_insight = AsyncMock(
            side_effect=Exception("Claude error")
        )

        with pytest.raises(HTTPException) as exc:
            await chat_with_assistant(
                message="Tell me more.",
                conversation_id=conv.id,
                marketing_db=db,
                app_db=db,
                current_user=user,
                ctx=ctx,
                _rate_limit=None,
                _quota=None,
            )

    assert exc.value.status_code == 500
    assert db.query(Conversation).count() == 1   # original still present
    assert db.query(Message).count() == 0        # no orphaned messages


@pytest.mark.asyncio
async def test_existing_conversation_claude_success_appends_both_messages(db, seeded, ctx):
    """Continuing a conversation saves user + assistant messages under the same conv."""
    user = seeded["user"]

    conv = Conversation(
        title="Existing convo",
        user_id=user.id,
        organization_id=ORG_ID,
        tags=[],
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        MockIG.return_value.generate_smart_insight = AsyncMock(
            return_value=_claude_result("CTR is 4.5%.")
        )

        result = await chat_with_assistant(
            message="What's my CTR?",
            conversation_id=conv.id,
            marketing_db=db,
            app_db=db,
            current_user=user,
            ctx=ctx,
            _rate_limit=None,
            _quota=None,
        )

    assert result["conversation_id"] == conv.id
    msgs = db.query(Message).filter(Message.conversation_id == conv.id).all()
    assert len(msgs) == 2
    assert any(m.role == "user" and m.content == "What's my CTR?" for m in msgs)
    assert any(m.role == "assistant" and "CTR" in m.content for m in msgs)


# ---------------------------------------------------------------------------
# Streaming /chat/stream
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_stream_failure_after_early_commit_saves_error_assistant_message(db, seeded, ctx):
    """
    STREAMING BUG SCENARIO.
    Before fix: user_message committed at line ~840, stream raises, rollback()
    is a no-op on the already-committed row → orphaned user_message with no reply.
    After fix: an error assistant_message (error=True) is saved instead.
    """
    user = seeded["user"]

    async def failing_stream(*args, **kwargs):
        yield "partial..."
        raise Exception("Connection dropped mid-stream")

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        mock_ig = MockIG.return_value
        mock_ig._fetch_campaign_data = AsyncMock(return_value=[])
        mock_ig._generate_overview_stats = MagicMock(return_value={})
        mock_ig.claude_service = MagicMock()
        mock_ig.claude_service.stream_insight = failing_stream

        response = await stream_chat_with_assistant(
            message="What is my spend?",
            conversation_id=None,
            marketing_db=db,
            app_db=db,
            current_user=user,
            ctx=ctx,
            _rate_limit=None,
            _quota=None,
        )
        await _consume(response)

    assert db.query(Conversation).count() == 1
    assert db.query(Message).filter(Message.role == "user").count() == 1

    error_msg = db.query(Message).filter(Message.role == "assistant").first()
    assert error_msg is not None, "Error assistant_message must be saved to prevent orphan"
    assert error_msg.error is True


@pytest.mark.asyncio
async def test_stream_success_saves_all_records_with_full_content(db, seeded, ctx):
    """Happy path streaming: all records saved, assistant content = joined chunks."""
    user = seeded["user"]

    async def good_stream(*args, **kwargs):
        yield "Spend is "
        yield "$20,000."

    with patch("app.routes.llm_api.InsightsGenerator") as MockIG:
        mock_ig = MockIG.return_value
        mock_ig._fetch_campaign_data = AsyncMock(return_value=[])
        mock_ig._generate_overview_stats = MagicMock(return_value={})
        mock_ig.claude_service = MagicMock()
        mock_ig.claude_service.stream_insight = good_stream

        response = await stream_chat_with_assistant(
            message="What is my spend?",
            conversation_id=None,
            marketing_db=db,
            app_db=db,
            current_user=user,
            ctx=ctx,
            _rate_limit=None,
            _quota=None,
        )
        body = await _consume(response)

    assert "Spend is $20,000." in body
    assert db.query(Conversation).count() == 1
    assert db.query(Message).filter(Message.role == "user").count() == 1
    asst = db.query(Message).filter(Message.role == "assistant").first()
    assert asst is not None
    assert asst.error is False
    assert "Spend is $20,000." in asst.content
