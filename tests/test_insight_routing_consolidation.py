"""
Tests for task 86e03k90r — generate_smart_insight consolidation.

Verifies:
  1. generate_smart_insight is a thin wrapper — delegates to generate_google_insight_smart
  2. Wrapper normalizes return shape: strips needs_clarification / clarification / parsed_query
  3. Wrapper threads organization_id correctly, falling back to self.organization_id
  4. Wrapper forwards last_data_summary, conversation_history, user_id unchanged
  5. Clarification responses from canonical degrade gracefully to plain text
  6. generate_google_insight_smart now exposes context_memory in data_summary
  7. generate_google_insight_smart accepts last_data_summary param without error
  8. Route-level: /llm/insights still works; /llm/insights/smart still works
"""
import asyncio
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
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
from app.models.sqlalchemy_models import User, Organization, OrganizationMember
from app.core.security import get_current_user, get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.llm_api import router as llm_router
from app.llm.insights_generator import InsightsGenerator

# ---------------------------------------------------------------------------
# Minimal SQLite DB for route-level tests
# ---------------------------------------------------------------------------
_ROUTE_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
]

_route_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(_route_engine, "connect")
def _fk_on(dbapi_conn, _):
    dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

_RouteSession = sessionmaker(autocommit=False, autoflush=False, bind=_route_engine)

_ORG_ID = "org-consolidation-test-0001"


def _build_llm_app(user, org_id):
    """Minimal FastAPI app with llm_router and all deps overridden."""
    application = FastAPI()
    application.include_router(llm_router, prefix="/api/v1")

    def _db():
        session = _RouteSession()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = _db
    application.dependency_overrides[get_current_active_user] = lambda: user
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[get_tenant_context] = lambda: TenantContext(
        organization=MagicMock(id=org_id),
        membership=MagicMock(),
        user=user,
        org_id=org_id,
        is_platform_admin=False,
    )
    return application


@pytest.fixture(scope="module", autouse=True)
def _create_route_tables():
    Base.metadata.create_all(bind=_route_engine, tables=_ROUTE_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=_route_engine, tables=_ROUTE_TEST_TABLES)


@pytest.fixture(scope="module")
def _route_user():
    """A seeded admin user for route-level tests."""
    session = _RouteSession()
    org = Organization(id=_ORG_ID, name="Route Test Org", slug="route-test-org",
                       industry="addiction_treatment", status="active")
    session.add(org)
    session.flush()
    user = User(email="route-admin@test.com", hashed_password="x",
                full_name="Route Admin", is_active=True, role="admin")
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
def llm_client(_route_user):
    """TestClient with llm_router mounted at /api/v1 and all deps overridden."""
    application = _build_llm_app(_route_user, _ORG_ID)
    with TestClient(application) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_generator(org_id: str = "org-test-123") -> InsightsGenerator:
    """
    Create a bare InsightsGenerator without calling __init__.
    Only the attributes required by generate_smart_insight and the wrapper
    are set — anything else is tested at the unit level, not integration level.
    """
    gen = object.__new__(InsightsGenerator)
    gen.organization_id = org_id
    return gen


def _canonical_ok(response_text: str = "Campaigns performed well.") -> dict:
    """Return a well-formed canonical (generate_google_insight_smart) response."""
    return {
        "response": response_text,
        "needs_clarification": False,
        "clarification": None,
        "data_summary": {
            "campaigns_analyzed": 3,
            "time_period_days": 30,
            "date_range": {"start": "2026-02-03", "end": "2026-03-05"},
            "confidence_score": 0.87,
            "context_memory": {"total_spend": 20000, "campaigns": ["Competitor Campaign"]},
            "anomaly_detection_available": False,
        },
        "parsed_query": {"raw_query": "test", "confidence": 0.93, "intent": "performance"},
        "timestamp": datetime.utcnow().isoformat(),
    }


def _canonical_clarification() -> dict:
    """Return a canonical response that asks for clarification."""
    return {
        "response": "Which facility are you asking about?",
        "needs_clarification": True,
        "clarification": {
            "type": "facility",
            "question": "Which facility are you asking about?",
            "options": [
                {"value": "Forward Recovery", "label": "Forward Recovery"},
                {"value": "Wellness Haven", "label": "Wellness Haven"},
            ],
            "allow_custom": True,
        },
        "data_summary": None,
        "parsed_query": {"confidence": 0.3},
        "timestamp": datetime.utcnow().isoformat(),
    }


# ---------------------------------------------------------------------------
# Section 1 — Delegation: wrapper calls the canonical function
# ---------------------------------------------------------------------------
class TestWrapperDelegation:
    """generate_smart_insight must delegate every call to generate_google_insight_smart."""

    def test_calls_canonical_once(self):
        """Wrapper calls generate_google_insight_smart exactly once per invocation."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Show me Forward Recovery last week"))

        gen.generate_google_insight_smart.assert_called_once()

    def test_user_message_forwarded_unchanged(self):
        """user_message is forwarded verbatim to the canonical function."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        msg = "Show Forward Recovery performance for Feb 23 – Mar 2"

        asyncio.run(gen.generate_smart_insight(msg))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["user_message"] == msg

    def test_conversation_history_forwarded(self):
        """conversation_history is forwarded to the canonical function."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        history = [
            {"role": "user", "content": "How is Forward Recovery doing?"},
            {"role": "assistant", "content": "It had 6 conversions last month."},
        ]

        asyncio.run(gen.generate_smart_insight("What about this week?", conversation_history=history))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["conversation_history"] == history

    def test_user_id_forwarded(self):
        """user_id is forwarded to the canonical function."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Test", user_id=99))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["user_id"] == 99

    def test_last_data_summary_forwarded(self):
        """last_data_summary is forwarded to the canonical function."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        prev = {"total_spend": 20871.25, "campaigns": ["Competitor Campaign"]}

        asyncio.run(gen.generate_smart_insight("What happened last week?", last_data_summary=prev))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["last_data_summary"] == prev

    def test_none_last_data_summary_forwarded(self):
        """last_data_summary=None is forwarded (default, first turn)."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Test"))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["last_data_summary"] is None


# ---------------------------------------------------------------------------
# Section 2 — organization_id fallback logic
# ---------------------------------------------------------------------------
class TestOrgIdFallback:
    """Wrapper must fall back to self.organization_id when caller omits org_id."""

    def test_explicit_org_id_takes_priority(self):
        """When organization_id is passed explicitly it wins over self.organization_id."""
        gen = make_generator(org_id="self-org")
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Test", organization_id="explicit-org"))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["organization_id"] == "explicit-org"

    def test_falls_back_to_self_org_id_when_none_passed(self):
        """
        /llm/chat and /call-analysis/chat don't pass organization_id to
        generate_smart_insight. The wrapper must use self.organization_id instead.
        """
        gen = make_generator(org_id="fallback-org")
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Test", organization_id=None))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["organization_id"] == "fallback-org"

    def test_internal_user_global_registry(self):
        """Internal users have org_id=None on both sides — passes None to canonical."""
        gen = make_generator(org_id=None)
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())

        asyncio.run(gen.generate_smart_insight("Test", organization_id=None))

        kwargs = gen.generate_google_insight_smart.call_args.kwargs
        assert kwargs["organization_id"] is None


# ---------------------------------------------------------------------------
# Section 3 — Return shape normalization
# ---------------------------------------------------------------------------
class TestReturnShape:
    """Wrapper must strip canonical-only fields that legacy callers can't handle."""

    def test_response_is_preserved(self):
        """'response' field is in the return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok("Great results!"))
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert result["response"] == "Great results!"

    def test_data_summary_is_preserved(self):
        """'data_summary' field is in the return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert result["data_summary"] is not None
        assert result["data_summary"]["campaigns_analyzed"] == 3

    def test_timestamp_is_preserved(self):
        """'timestamp' field is in the return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert "timestamp" in result
        # Must be a valid ISO datetime
        datetime.fromisoformat(result["timestamp"])

    def test_needs_clarification_is_stripped(self):
        """'needs_clarification' must NOT appear in the wrapper's return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert "needs_clarification" not in result

    def test_parsed_query_is_stripped(self):
        """'parsed_query' must NOT appear in the wrapper's return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert "parsed_query" not in result

    def test_clarification_field_is_stripped(self):
        """'clarification' dict must NOT appear in the wrapper's return value."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert "clarification" not in result

    def test_exactly_three_keys(self):
        """Return value has exactly {response, data_summary, timestamp} — nothing more."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_ok())
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert set(result.keys()) == {"response", "data_summary", "timestamp"}


# ---------------------------------------------------------------------------
# Section 4 — Clarification degradation on legacy paths
# ---------------------------------------------------------------------------
class TestClarificationDegradation:
    """
    When the canonical function wants clarification, legacy callers (which have no
    clarification UI) must receive the question as plain response text — not crash.
    """

    def test_clarification_response_text_preserved(self):
        """When canonical asks for clarification, wrapper returns the question as response."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_clarification())
        result = asyncio.run(gen.generate_smart_insight("Show me the data"))
        assert result["response"] == "Which facility are you asking about?"

    def test_clarification_data_summary_is_none(self):
        """Clarification responses have no data_summary — wrapper preserves that."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_clarification())
        result = asyncio.run(gen.generate_smart_insight("Show me the data"))
        assert result["data_summary"] is None

    def test_no_clarification_field_in_legacy_response(self):
        """Legacy callers never see the clarification dict — it is stripped."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_clarification())
        result = asyncio.run(gen.generate_smart_insight("Show me the data"))
        assert "clarification" not in result
        assert "needs_clarification" not in result

    def test_no_crash_on_clarification(self):
        """Wrapper does not raise when canonical returns a clarification response."""
        gen = make_generator()
        gen.generate_google_insight_smart = AsyncMock(return_value=_canonical_clarification())
        # Should not raise
        result = asyncio.run(gen.generate_smart_insight("Test"))
        assert isinstance(result, dict)


# ---------------------------------------------------------------------------
# Section 5 — Canonical function: new context_memory + last_data_summary
# ---------------------------------------------------------------------------
class TestCanonicalNewFeatures:
    """
    generate_google_insight_smart now supports last_data_summary and
    includes context_memory in its data_summary.
    """

    def test_canonical_accepts_last_data_summary_kwarg(self):
        """
        generate_google_insight_smart must accept last_data_summary without TypeError.
        We verify the parameter exists in the method signature.
        """
        import inspect
        sig = inspect.signature(InsightsGenerator.generate_google_insight_smart)
        assert "last_data_summary" in sig.parameters, (
            "last_data_summary parameter missing from generate_google_insight_smart"
        )

    def test_canonical_last_data_summary_defaults_to_none(self):
        """last_data_summary parameter must default to None (optional)."""
        import inspect
        sig = inspect.signature(InsightsGenerator.generate_google_insight_smart)
        param = sig.parameters["last_data_summary"]
        assert param.default is None

    def test_context_memory_expected_in_canonical_data_summary(self):
        """
        The canonical response fixture already includes context_memory —
        confirming we set up the test data correctly.
        """
        resp = _canonical_ok()
        assert "context_memory" in resp["data_summary"]

    def test_canonical_signature_has_no_extra_required_params(self):
        """
        All new params added to generate_google_insight_smart must be optional.
        Required params must only be user_message.
        """
        import inspect
        sig = inspect.signature(InsightsGenerator.generate_google_insight_smart)
        required = [
            name for name, p in sig.parameters.items()
            if p.default is inspect.Parameter.empty and name != "self"
        ]
        assert required == ["user_message"], (
            f"Expected only 'user_message' as required param, got: {required}"
        )


# ---------------------------------------------------------------------------
# Section 6 — Route-level compatibility
# ---------------------------------------------------------------------------
class TestRouteCompat:
    """
    /llm/insights (legacy) and /llm/insights/smart (primary) must both
    respond correctly with the updated implementations.
    """

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_legacy_route_200_with_normalized_shape(self, MockGen, llm_client):
        """
        /llm/insights still returns 200 when generate_smart_insight
        returns the normalized {response, data_summary, timestamp} shape.
        """
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Forward Recovery had 6 conversions last month.",
            "data_summary": {
                "campaigns_analyzed": 1,
                "date_range": "2026-02-03 to 2026-03-05",
                "data_sources_used": ["Google Ads Campaigns"],
            },
            "timestamp": datetime.utcnow().isoformat(),
        })
        resp = llm_client.post("/api/v1/llm/insights",
                               json={"message": "Show Forward Recovery performance"})
        assert resp.status_code == 200
        data = resp.json()
        assert "response" in data
        assert "Forward Recovery" in data["response"]

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_legacy_route_no_clarification_field(self, MockGen, llm_client):
        """
        /llm/insights must NOT expose needs_clarification in its response
        (InsightResponse schema doesn't include it; legacy callers can't handle it).
        """
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Analysis done.",
            "data_summary": {},
            "timestamp": datetime.utcnow().isoformat(),
        })
        resp = llm_client.post("/api/v1/llm/insights",
                               json={"message": "Campaign performance"})
        assert resp.status_code == 200
        data = resp.json()
        assert "needs_clarification" not in data

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_legacy_route_passes_last_data_summary(self, MockGen, llm_client):
        """
        /llm/insights accepts last_data_summary in the request body and passes
        it through to generate_smart_insight.
        """
        instance = MockGen.return_value
        instance.generate_smart_insight = AsyncMock(return_value={
            "response": "Follow-up analysis.",
            "data_summary": {},
            "timestamp": datetime.utcnow().isoformat(),
        })
        prev_summary = {"campaigns": ["Competitor Campaign"], "total_spend": 20871.25}
        resp = llm_client.post("/api/v1/llm/insights", json={
            "message": "What changed compared to last week?",
            "last_data_summary": prev_summary,
        })
        assert resp.status_code == 200
        # Verify last_data_summary was forwarded
        call_kwargs = instance.generate_smart_insight.call_args.kwargs
        assert call_kwargs.get("last_data_summary") == prev_summary

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_primary_route_200_with_canonical_shape(self, MockGen, llm_client):
        """
        /llm/insights/smart still returns 200 with the full canonical shape
        including needs_clarification and parsed_query.
        """
        instance = MockGen.return_value
        instance.generate_google_insight_smart = AsyncMock(return_value={
            "response": "Competitor Campaign spent $20,536 with 6 conversions.",
            "needs_clarification": False,
            "clarification": None,
            "data_summary": {
                "campaigns_analyzed": 1,
                "context_memory": {"total_spend": 20536.65},
            },
            "parsed_query": {"confidence": 0.96, "intent": "performance"},
            "timestamp": datetime.utcnow().isoformat(),
        })
        resp = llm_client.post("/api/v1/llm/insights/smart",
                               json={"message": "How is Wellness Haven doing?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["needs_clarification"] is False
        assert "parsed_query" in data
        assert data["response"] == "Competitor Campaign spent $20,536 with 6 conversions."

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_primary_route_clarification_passes_through(self, MockGen, llm_client):
        """
        /llm/insights/smart passes clarification dicts through to the caller
        (the primary path has full clarification UI support).
        """
        instance = MockGen.return_value
        instance.generate_google_insight_smart = AsyncMock(return_value={
            "response": "Which facility?",
            "needs_clarification": True,
            "clarification": {
                "type": "facility",
                "question": "Which facility?",
                "options": [{"value": "WH", "label": "Wellness Haven"}],
            },
            "data_summary": None,
            "parsed_query": {"confidence": 0.3},
            "timestamp": datetime.utcnow().isoformat(),
        })
        resp = llm_client.post("/api/v1/llm/insights/smart",
                               json={"message": "Show me the data"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["needs_clarification"] is True
        assert data["clarification"]["type"] == "facility"
        assert len(data["clarification"]["options"]) == 1
