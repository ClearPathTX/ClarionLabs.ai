"""
Test: /llm/compare endpoint — context forwarding fix (bug 86e03k72g)

Verifies that the comparison context built in the route is actually passed
to generate_comparison_insight (and not silently discarded via
generate_general_insight as in the original bug).
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-compare-endpoint-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# ---------------------------------------------------------------------------
# SQLite type compatibility
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _jsonb(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import User, Organization, OrganizationMember
from app.core.security import get_current_active_user, get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.llm_api import router as llm_router

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_ID = "org-cmp-0000-0000-000000000001"

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
]

# ---------------------------------------------------------------------------
# DB setup
# ---------------------------------------------------------------------------
engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def _fk_pragma(dbapi_conn, _):
    dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for tbl in reversed(_TEST_TABLES):
        session.execute(tbl.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def admin_user(db):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org",
                       industry="addiction_treatment", status="active")
    db.add(org)
    db.flush()
    user = User(email="admin@test.com", hashed_password="x",
                full_name="Admin", is_active=True, role="admin")
    db.add(user)
    db.flush()
    db.add(OrganizationMember(
        id=f"mem-{user.id}", organization_id=ORG_ID,
        user_id=user.id, role="admin", status="active",
    ))
    db.commit()
    return user


@pytest.fixture
def client(db, admin_user):
    app = FastAPI()
    app.include_router(llm_router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: (yield db)
    app.dependency_overrides[get_current_active_user] = lambda: admin_user
    app.dependency_overrides[get_current_user] = lambda: admin_user
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
        organization=MagicMock(id=ORG_ID),
        membership=MagicMock(),
        user=admin_user,
        org_id=ORG_ID,
        is_platform_admin=False,
    )
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _mock_comparison_result(comparison_type="time_period"):
    return {
        "response": "Analysis complete.",
        "data_summary": {
            "comparison_type": comparison_type,
            "time_period_days": 30,
            "anomaly_detection_available": False,
        },
        "timestamp": datetime.utcnow().isoformat(),
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestCompareEndpointContextFix:
    """
    Tests for bug 86e03k72g: /compare silently discarded comparison context.

    The fix replaces the generate_general_insight() call with
    generate_comparison_insight(context=...) so Claude actually receives data.
    """

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_1_time_period_returns_200(self, MockGen, client):
        """TEST 12.1 — Time period comparison returns 200 with response text."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[])
        inst._calculate_aggregate_metrics = MagicMock(return_value={})
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result("time_period")
        )

        resp = client.post("/api/v1/llm/compare", json={
            "comparison_type": "time_period",
            "period_1_days": 30,
            "period_2_days": 30,
        })

        assert resp.status_code == 200
        assert resp.json()["response"] == "Analysis complete."

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_2_campaign_comparison_returns_200(self, MockGen, client):
        """TEST 12.2 — Campaign comparison with 2+ IDs returns 200."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[
            {"campaign_id": 111, "cost": 500.0},
            {"campaign_id": 222, "cost": 300.0},
        ])
        inst._calculate_aggregate_metrics = MagicMock(return_value={})
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result("campaigns")
        )

        resp = client.post("/api/v1/llm/compare", json={
            "comparison_type": "campaigns",
            "campaign_ids": [111, 222],
            "period_1_days": 30,
        })

        assert resp.status_code == 200

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_3_context_forwarded_time_period(self, MockGen, client):
        """TEST 12.3 — period_1/period_2 metrics are passed to generate_comparison_insight.

        This is the core regression test for bug 86e03k72g:
        the route must NOT call generate_general_insight (which ignores context).
        """
        metrics_p1 = {"clicks": 100, "cost": 500.0, "conversions": 5}
        metrics_p2 = {"clicks": 80,  "cost": 400.0, "conversions": 3}

        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(side_effect=[[], []])
        inst._calculate_aggregate_metrics = MagicMock(side_effect=[metrics_p1, metrics_p2])
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result("time_period")
        )
        inst.generate_general_insight = AsyncMock(
            return_value=_mock_comparison_result()
        )

        client.post("/api/v1/llm/compare", json={
            "comparison_type": "time_period",
            "period_1_days": 30,
            "period_2_days": 60,
        })

        # Must call the new method, never the old broken one
        assert inst.generate_comparison_insight.called, \
            "generate_comparison_insight was not called — context is still being discarded"
        assert not inst.generate_general_insight.called, \
            "generate_general_insight was called — bug 86e03k72g not fixed"

        kwargs = inst.generate_comparison_insight.call_args.kwargs
        ctx = kwargs.get("context")
        assert ctx is not None, "context kwarg missing from generate_comparison_insight call"
        assert "period_1" in ctx, "period_1 missing from context"
        assert "period_2" in ctx, "period_2 missing from context"
        assert ctx["period_1"] == metrics_p1, "period_1 metrics don't match fetched data"
        assert ctx["period_2"] == metrics_p2, "period_2 metrics don't match fetched data"

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_4_organization_id_forwarded(self, MockGen, client):
        """TEST 12.4 — organization_id is forwarded for token usage tracking."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[])
        inst._calculate_aggregate_metrics = MagicMock(return_value={})
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result()
        )

        client.post("/api/v1/llm/compare", json={
            "comparison_type": "time_period",
            "period_1_days": 7,
            "period_2_days": 7,
        })

        kwargs = inst.generate_comparison_insight.call_args.kwargs
        assert kwargs.get("organization_id") == ORG_ID, (
            f"organization_id not forwarded (got {kwargs.get('organization_id')!r},"
            f" expected {ORG_ID!r})"
        )

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_5_campaigns_context_keyed_by_campaign(self, MockGen, client):
        """TEST 12.5 — Campaign comparison context uses campaign_<id> keys."""
        cid_a, cid_b = 23027192055, 20941867162
        metrics_a = {"clicks": 200, "cost": 1000.0}
        metrics_b = {"clicks": 150, "cost": 800.0}

        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[
            {"campaign_id": cid_a, "cost": 1000.0},
            {"campaign_id": cid_b, "cost": 800.0},
        ])
        inst._calculate_aggregate_metrics = MagicMock(side_effect=[metrics_a, metrics_b])
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result("campaigns")
        )

        client.post("/api/v1/llm/compare", json={
            "comparison_type": "campaigns",
            "campaign_ids": [cid_a, cid_b],
            "period_1_days": 30,
        })

        kwargs = inst.generate_comparison_insight.call_args.kwargs
        ctx = kwargs.get("context")
        assert ctx is not None
        assert f"campaign_{cid_a}" in ctx, f"campaign_{cid_a} key missing from context"
        assert f"campaign_{cid_b}" in ctx, f"campaign_{cid_b} key missing from context"

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_6_rows_missing_campaign_id_skipped(self, MockGen, client):
        """TEST 12.6 — Rows without campaign_id are skipped safely (no KeyError)."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[
            {"campaign_id": 111, "cost": 500.0},
            {"cost": 200.0},               # missing campaign_id — must not crash
            {"campaign_id": 222, "cost": 300.0},
        ])
        inst._calculate_aggregate_metrics = MagicMock(return_value={})
        inst.generate_comparison_insight = AsyncMock(
            return_value=_mock_comparison_result("campaigns")
        )

        resp = client.post("/api/v1/llm/compare", json={
            "comparison_type": "campaigns",
            "campaign_ids": [111, 222],
            "period_1_days": 30,
        })

        assert resp.status_code == 200

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_7_invalid_comparison_type_returns_400(self, MockGen, client):
        """TEST 12.7 — Unknown comparison_type returns 400."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[])

        resp = client.post("/api/v1/llm/compare", json={
            "comparison_type": "invalid_type",
            "period_1_days": 30,
        })

        assert resp.status_code == 400

    @patch("app.routes.llm_api.InsightsGenerator")
    def test_12_8_campaigns_type_requires_two_ids(self, MockGen, client):
        """TEST 12.8 — campaigns comparison with <2 IDs returns 400."""
        inst = MockGen.return_value
        inst._fetch_campaign_data = AsyncMock(return_value=[])

        resp = client.post("/api/v1/llm/compare", json={
            "comparison_type": "campaigns",
            "campaign_ids": [111],
            "period_1_days": 30,
        })

        assert resp.status_code == 400
