"""
Tests for Search-term Recommendation lifecycle endpoints.

  PATCH /google-ads-dashboard/search-term-recommendations/{id}/dismiss
  PATCH /google-ads-dashboard/search-term-recommendations/{id}/restore
  PATCH /google-ads-dashboard/search-term-recommendations/negatives/{id}/dismiss
  PATCH /google-ads-dashboard/search-term-recommendations/negatives/{id}/restore

Hermetic — a fresh in-memory SQLite engine, raw CREATE TABLE for the two
recommendation tables (they're ORM-mapped but we don't need the full base
metadata to come along), FastAPI dependency overrides for auth + db + tenant.
Does NOT touch the global conftest's `_TEST_TABLES`.
"""
import os

os.environ.setdefault(
    "SECRET_KEY", "test-secret-key-for-rec-dismiss-tests-minimum-32-chars!!!"
)
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.tenant import TenantContext, get_tenant_context
from app.core.security import get_current_user
from app.db.session import get_db
from app.routes import google_ads_dashboard_api


# ---------------------------------------------------------------------------
# Hermetic SQLite engine + raw schema
# ---------------------------------------------------------------------------
ORG_A = "00000000-0000-4000-a000-grad-test-aaa"
ORG_B = "00000000-0000-4000-a000-grad-test-bbb"


def _make_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        # NOTE: column list must match the ORM definitions in
        # app/models/sqlalchemy_models.py:1736 / :1780 — SQLAlchemy SELECTs
        # every column the model declares, even if we don't read them.
        conn.execute(text("""
            CREATE TABLE search_term_keyword_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id TEXT NOT NULL,
                campaign_id INTEGER NOT NULL,
                campaign_name TEXT,
                search_term TEXT NOT NULL,
                opportunity_score REAL NOT NULL,
                confidence REAL NOT NULL,
                conversions INTEGER,
                cost REAL,
                ctr REAL,
                cpa REAL,
                volume INTEGER,
                recommended_match_type TEXT,
                estimated_monthly_impact REAL,
                status TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL,
                implemented_date TIMESTAMP,
                measured_date TIMESTAMP,
                actual_impact REAL,
                user_notes TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE search_term_negative_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id TEXT NOT NULL,
                campaign_id INTEGER NOT NULL,
                campaign_name TEXT,
                search_term TEXT NOT NULL,
                risk_score REAL NOT NULL,
                confidence REAL NOT NULL,
                clicks INTEGER,
                cost REAL,
                conversions INTEGER,
                reason TEXT,
                recommended_match_type TEXT,
                estimated_monthly_savings REAL,
                status TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL,
                implemented_date TIMESTAMP,
                measured_date TIMESTAMP,
                actual_savings REAL,
                user_notes TEXT
            )
        """))
    return engine


@pytest.fixture(scope="module")
def engine():
    return _make_engine()


def _build_app(engine, *, org_id: str) -> FastAPI:
    TestSession = sessionmaker(bind=engine)

    def _override_db():
        s = TestSession()
        try:
            yield s
        finally:
            s.close()

    def _override_user():
        class _U:
            id = "user-1"
            email = "kevin@clearpathtx.com"
        return _U()

    def _override_tenant():
        return TenantContext(
            organization=None,
            membership=None,
            user=None,
            org_id=org_id,
            is_platform_admin=False,
        )

    fast = FastAPI()
    fast.include_router(google_ads_dashboard_api.router)
    fast.dependency_overrides[get_db] = _override_db
    fast.dependency_overrides[get_current_user] = _override_user
    fast.dependency_overrides[get_tenant_context] = _override_tenant
    return fast


@pytest.fixture
def client_a(engine):
    return TestClient(_build_app(engine, org_id=ORG_A))


@pytest.fixture
def client_b(engine):
    return TestClient(_build_app(engine, org_id=ORG_B))


@pytest.fixture(autouse=True)
def _reset_data(engine):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM search_term_keyword_recommendations"))
        conn.execute(text("DELETE FROM search_term_negative_recommendations"))
    yield


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _seed_keyword_rec(engine, *, organization_id=ORG_A, status="pending", id_=None):
    with engine.begin() as conn:
        params = {
            "org": organization_id,
            "cid": 12345,
            "cname": "Test Campaign",
            "term": "rehab tampa fl",
            "score": 92.0,
            "conf": 0.85,
            "conversions": 8,
            "cost": 320.0,
            "ctr": 0.03,
            "cpa": 40.0,
            "volume": 2400,
            "match": "EXACT",
            "impact": 1200.0,
            "status": status,
            "created_at": datetime.utcnow().isoformat(),
        }
        if id_ is not None:
            conn.execute(text("""
                INSERT INTO search_term_keyword_recommendations
                    (id, organization_id, campaign_id, campaign_name, search_term,
                     opportunity_score, confidence, conversions, cost, ctr, cpa,
                     volume, recommended_match_type, estimated_monthly_impact,
                     status, created_at)
                VALUES (:id, :org, :cid, :cname, :term, :score, :conf, :conversions,
                        :cost, :ctr, :cpa, :volume, :match, :impact, :status, :created_at)
            """), {**params, "id": id_})
            return id_
        result = conn.execute(text("""
            INSERT INTO search_term_keyword_recommendations
                (organization_id, campaign_id, campaign_name, search_term,
                 opportunity_score, confidence, conversions, cost, ctr, cpa,
                 volume, recommended_match_type, estimated_monthly_impact,
                 status, created_at)
            VALUES (:org, :cid, :cname, :term, :score, :conf, :conversions,
                    :cost, :ctr, :cpa, :volume, :match, :impact, :status, :created_at)
            RETURNING id
        """), params)
        return result.scalar_one()


def _seed_negative_rec(engine, *, organization_id=ORG_A, status="pending", id_=None):
    with engine.begin() as conn:
        params = {
            "org": organization_id,
            "cid": 12345,
            "cname": "Test Campaign",
            "term": "free rehab",
            "risk": 78.0,
            "conf": 0.72,
            "clicks": 14,
            "cost": 120.0,
            "conversions": 0,
            "reason": "no_conversions_high_cost",
            "match": "BROAD",
            "savings": 480.0,
            "status": status,
            "created_at": datetime.utcnow().isoformat(),
        }
        if id_ is not None:
            conn.execute(text("""
                INSERT INTO search_term_negative_recommendations
                    (id, organization_id, campaign_id, campaign_name, search_term,
                     risk_score, confidence, clicks, cost, conversions, reason,
                     recommended_match_type, estimated_monthly_savings,
                     status, created_at)
                VALUES (:id, :org, :cid, :cname, :term, :risk, :conf, :clicks,
                        :cost, :conversions, :reason, :match, :savings,
                        :status, :created_at)
            """), {**params, "id": id_})
            return id_
        result = conn.execute(text("""
            INSERT INTO search_term_negative_recommendations
                (organization_id, campaign_id, campaign_name, search_term,
                 risk_score, confidence, clicks, cost, conversions, reason,
                 recommended_match_type, estimated_monthly_savings,
                 status, created_at)
            VALUES (:org, :cid, :cname, :term, :risk, :conf, :clicks,
                    :cost, :conversions, :reason, :match, :savings,
                    :status, :created_at)
            RETURNING id
        """), params)
        return result.scalar_one()


def _row_status(engine, table: str, rec_id: int) -> str:
    with engine.begin() as conn:
        return conn.execute(
            text(f"SELECT status FROM {table} WHERE id = :id"), {"id": rec_id}
        ).scalar()


# ---------------------------------------------------------------------------
# Keyword (positive) recommendations
# ---------------------------------------------------------------------------
class TestDismissKeywordRec:
    def test_dismiss_pending_row_returns_archived(self, client_a, engine):
        rec_id = _seed_keyword_rec(engine, status="pending")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/dismiss"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "archived"
        assert resp.json()["id"] == rec_id
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "archived"

    def test_dismiss_already_archived_is_idempotent(self, client_a, engine):
        rec_id = _seed_keyword_rec(engine, status="archived")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/dismiss"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "archived"

    def test_dismiss_nonexistent_id_returns_404(self, client_a):
        resp = client_a.patch(
            "/google-ads-dashboard/search-term-recommendations/9999999/dismiss"
        )
        assert resp.status_code == 404

    def test_cross_org_dismiss_returns_404_not_403(self, client_b, engine):
        """A rec owned by org A must look like 'not found' from org B's session.
        Returning 403 would leak the fact that the ID exists somewhere."""
        rec_id = _seed_keyword_rec(engine, organization_id=ORG_A, status="pending")
        resp = client_b.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/dismiss"
        )
        assert resp.status_code == 404
        # Original row must remain pending in DB
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "pending"


class TestRestoreKeywordRec:
    def test_restore_archived_row_returns_pending(self, client_a, engine):
        rec_id = _seed_keyword_rec(engine, status="archived")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/restore"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "pending"
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "pending"

    def test_restore_already_pending_is_idempotent(self, client_a, engine):
        rec_id = _seed_keyword_rec(engine, status="pending")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/restore"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "pending"

    def test_restore_cross_org_returns_404(self, client_b, engine):
        rec_id = _seed_keyword_rec(engine, organization_id=ORG_A, status="archived")
        resp = client_b.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/restore"
        )
        assert resp.status_code == 404
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "archived"


# ---------------------------------------------------------------------------
# Negative recommendations
# ---------------------------------------------------------------------------
class TestDismissNegativeRec:
    def test_dismiss_pending_returns_archived(self, client_a, engine):
        rec_id = _seed_negative_rec(engine, status="pending")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/negatives/{rec_id}/dismiss"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "archived"
        assert resp.json()["id"] == rec_id
        assert _row_status(engine, "search_term_negative_recommendations", rec_id) == "archived"

    def test_dismiss_already_archived_is_idempotent(self, client_a, engine):
        rec_id = _seed_negative_rec(engine, status="archived")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/negatives/{rec_id}/dismiss"
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"

    def test_dismiss_nonexistent_id_returns_404(self, client_a):
        resp = client_a.patch(
            "/google-ads-dashboard/search-term-recommendations/negatives/9999999/dismiss"
        )
        assert resp.status_code == 404

    def test_cross_org_dismiss_returns_404(self, client_b, engine):
        rec_id = _seed_negative_rec(engine, organization_id=ORG_A, status="pending")
        resp = client_b.patch(
            f"/google-ads-dashboard/search-term-recommendations/negatives/{rec_id}/dismiss"
        )
        assert resp.status_code == 404
        assert _row_status(engine, "search_term_negative_recommendations", rec_id) == "pending"


class TestRestoreNegativeRec:
    def test_restore_archived_returns_pending(self, client_a, engine):
        rec_id = _seed_negative_rec(engine, status="archived")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/negatives/{rec_id}/restore"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "pending"
        assert _row_status(engine, "search_term_negative_recommendations", rec_id) == "pending"

    def test_restore_already_pending_is_idempotent(self, client_a, engine):
        rec_id = _seed_negative_rec(engine, status="pending")
        resp = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/negatives/{rec_id}/restore"
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "pending"


# ---------------------------------------------------------------------------
# Round-trip: dismiss then restore the same row
# ---------------------------------------------------------------------------
class TestRoundTrip:
    def test_keyword_rec_can_be_dismissed_then_restored(self, client_a, engine):
        rec_id = _seed_keyword_rec(engine, status="pending")
        r1 = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/dismiss"
        )
        assert r1.status_code == 200
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "archived"

        r2 = client_a.patch(
            f"/google-ads-dashboard/search-term-recommendations/{rec_id}/restore"
        )
        assert r2.status_code == 200
        assert _row_status(engine, "search_term_keyword_recommendations", rec_id) == "pending"
