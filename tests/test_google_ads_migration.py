"""
Test Suite: google_ads_data → campaign_performance migration

Verifies that all read paths previously using the stale google_ads_data table
now correctly read from campaign_performance.

Assertion pattern:
  - Seed CampaignPerformance with org-A data, GoogleAdsData with NOTHING
    → endpoint returns CP data (proves it reads CP)
  - Seed GoogleAdsData with org-A data, CampaignPerformance with NOTHING
    → endpoint returns nothing (proves it no longer falls back to GAD)

Coverage:
  app/routes/data_api.py             GET /data/campaigns
  app/routes/analytics_api.py        GET /analytics/facilities
  app/routes/analytics_api.py        GET /analytics/timeseries
  app/routes/notification_api.py     GET /notifications/campaigns
  app/routes/notification_api.py     GET /notifications/campaigns/details
  app/routes/notification_api.py     POST /notifications/alerts (validation)
  app/llm/facility_matcher.py        _get_all_campaigns() primary source
  app/llm/data_fetcher.py            no fallback to google_ads_data
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-migration-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timedelta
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
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    CampaignPerformance, GoogleAdsData, KeywordPerformance,
    CampaignAlert, UserEmailPreference,
)
from app.core.security import get_current_user, get_api_key, get_password_hash
from app.core.tenant import TenantContext, get_tenant_context

# ---------------------------------------------------------------------------
# Tables needed for this test suite
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CampaignPerformance.__table__,
    GoogleAdsData.__table__,
    KeywordPerformance.__table__,
    CampaignAlert.__table__,
    UserEmailPreference.__table__,
]

# ---------------------------------------------------------------------------
# In-memory SQLite engine (session-scoped — tables created once)
# ---------------------------------------------------------------------------
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def _fk_pragma(dbapi_conn, _record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_ID = "migration-test-org-0000-0001"
CAMPAIGN_A_ID = 111111111
CAMPAIGN_B_ID = 222222222
STALE_ONLY_CAMPAIGN_ID = 999999999  # exists in GAD only, not in CP


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestingSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for tbl in reversed(_TEST_TABLES):
        session.execute(tbl.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def org(db):
    o = Organization(id=ORG_ID, name="Test Org", slug="test-org",
                     industry="addiction_treatment", status="active")
    db.add(o)
    db.commit()
    return o


@pytest.fixture
def user(db, org):
    u = User(email="test@testorg.com",
             hashed_password=get_password_hash("testpass"),
             full_name="Test User", is_active=True, role="admin")
    db.add(u)
    db.flush()
    mem = OrganizationMember(id="mem-migration-001", organization_id=ORG_ID,
                              user_id=u.id, role="admin", status="active")
    db.add(mem)
    db.commit()
    return u


def _mock_tenant(org_id=ORG_ID):
    return TenantContext(
        organization=MagicMock(id=org_id),
        membership=MagicMock(),
        user=MagicMock(id=1),
        org_id=org_id,
        is_platform_admin=False,
    )


def _make_cp_row(campaign_id, campaign_name, clicks=100, impressions=2000,
                 conversions=5.0, date=None):
    """Build a CampaignPerformance row."""
    return CampaignPerformance(
        organization_id=ORG_ID,
        customer_id=3362544966,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        campaign_status="ENABLED",
        clicks=clicks,
        impressions=impressions,
        conversions=conversions,
        click_through_rate=clicks / impressions if impressions else 0.0,
        average_cpc=2.50,
        cost_micros=int(clicks * 2.50 * 1_000_000),
        roas=1.5,
        date=date or datetime(2026, 3, 7),
    )


def _make_gad_row(campaign_id, campaign_name, clicks=50, impressions=1000,
                  conversions=2.0, date=None):
    """Build a GoogleAdsData row (stale data)."""
    return GoogleAdsData(
        organization_id=ORG_ID,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        ad_group_id=8888888,
        ad_group_name="Test Ad Group",
        clicks=clicks,
        impressions=impressions,
        conversions=conversions,
        click_through_rate=clicks / impressions if impressions else 0.0,
        average_cost_per_click=3.00,
        date=date or datetime(2026, 2, 18),  # stale — 9 days old
    )


# ===========================================================================
# data_api.py — GET /data/campaigns
# ===========================================================================

def _build_data_app(db_session):
    from app.routes import data_api
    app = FastAPI()
    app.include_router(data_api.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_api_key] = lambda: "test-api-key"
    app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()
    return app


def test_data_api_reads_campaign_performance(db, org):
    """When CP has 2 campaigns, /data/campaigns returns 2 results."""
    db.add(_make_cp_row(CAMPAIGN_A_ID, "Alpha Campaign"))
    db.add(_make_cp_row(CAMPAIGN_B_ID, "Beta Campaign"))
    db.commit()

    app = _build_data_app(db)
    with TestClient(app) as client:
        resp = client.get("/data/campaigns?days=30")

    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 2
    names = {c["campaign_name"] for c in data["campaigns"]}
    assert names == {"Alpha Campaign", "Beta Campaign"}
    # Verify the click values come from CP (100), not GAD (50)
    for c in data["campaigns"]:
        assert c["total_clicks"] == 100


def test_data_api_ignores_google_ads_data(db, org):
    """When only GAD has data (CP empty), /data/campaigns returns 0 results."""
    db.add(_make_gad_row(STALE_ONLY_CAMPAIGN_ID, "Stale Only Campaign"))
    db.commit()

    app = _build_data_app(db)
    with TestClient(app) as client:
        resp = client.get("/data/campaigns?days=30")

    assert resp.status_code == 200
    assert resp.json()["count"] == 0


# ===========================================================================
# analytics_api.py — GET /analytics/facilities
# ===========================================================================

def _build_analytics_app(db_session, user_obj=None):
    from app.routes import analytics_api
    from app.core.security import get_current_user
    app = FastAPI()
    app.include_router(analytics_api.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_api_key] = lambda: "test-api-key"
    app.dependency_overrides[analytics_api.get_user_or_api_key] = lambda: user_obj
    app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()

    # Disable Redis cache for tests
    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set"):
        yield app


@pytest.fixture
def analytics_app(db, org):
    """Analytics app fixture with cache patched."""
    yield from _build_analytics_app(db)


def test_analytics_facilities_reads_campaign_performance(db, org):
    """Facilities endpoint pulls campaign names from CP."""
    db.add(_make_cp_row(CAMPAIGN_A_ID, "Wellness Haven | Search"))
    db.add(_make_cp_row(CAMPAIGN_B_ID, "Forward Recovery | Leads"))
    db.commit()

    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set"):
        app = FastAPI()
        from app.routes import analytics_api
        app.include_router(analytics_api.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[analytics_api.get_user_or_api_key] = lambda: None
        app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()

        with TestClient(app) as client:
            resp = client.get("/analytics/facilities")

    assert resp.status_code == 200
    facilities = resp.json()
    facility_names = {f["name"] for f in facilities}
    assert "Wellness Haven" in facility_names
    assert "Forward Recovery" in facility_names


def test_analytics_facilities_ignores_google_ads_data(db, org):
    """Facilities endpoint returns nothing when only GAD has data."""
    db.add(_make_gad_row(STALE_ONLY_CAMPAIGN_ID, "Stale Campaign | Old"))
    db.commit()

    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set"):
        app = FastAPI()
        from app.routes import analytics_api
        app.include_router(analytics_api.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[analytics_api.get_user_or_api_key] = lambda: None
        app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()

        with TestClient(app) as client:
            resp = client.get("/analytics/facilities")

    assert resp.status_code == 200
    assert resp.json() == []


# ===========================================================================
# analytics_api.py — GET /analytics/timeseries
# ===========================================================================

def test_analytics_timeseries_reads_campaign_performance(db, org):
    """Timeseries endpoint returns CP clicks/impressions, not GAD values."""
    day = datetime(2026, 3, 7)
    # CP: 100 clicks. GAD: 50 clicks (stale). Only CP should be returned.
    db.add(_make_cp_row(CAMPAIGN_A_ID, "Alpha Campaign", clicks=100,
                        impressions=2000, conversions=5.0, date=day))
    db.commit()

    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set"):
        app = FastAPI()
        from app.routes import analytics_api
        app.include_router(analytics_api.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[analytics_api.get_user_or_api_key] = lambda: None
        app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()

        with TestClient(app) as client:
            resp = client.get("/analytics/timeseries?days=7")

    assert resp.status_code == 200
    series = resp.json()
    assert len(series) >= 1
    # The CP row for 2026-03-07 should appear with 100 clicks
    day_row = next((r for r in series if "2026-03-07" in r["date"]), None)
    assert day_row is not None
    assert day_row["clicks"] == 100
    assert day_row["impressions"] == 2000


def test_analytics_timeseries_ignores_google_ads_data(db, org):
    """Timeseries returns nothing when only GAD has data."""
    day = datetime(2026, 3, 7)
    db.add(_make_gad_row(STALE_ONLY_CAMPAIGN_ID, "Stale", clicks=999,
                         impressions=9999, date=day))
    db.commit()

    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set"):
        app = FastAPI()
        from app.routes import analytics_api
        app.include_router(analytics_api.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[analytics_api.get_user_or_api_key] = lambda: None
        app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()

        with TestClient(app) as client:
            resp = client.get("/analytics/timeseries?days=7")

    assert resp.status_code == 200
    # GAD data must not appear — all zeros or empty
    for row in resp.json():
        assert row["clicks"] != 999


# ===========================================================================
# notification_api.py — GET /notifications/campaigns
# ===========================================================================

def _build_notification_app(db_session, user_obj):
    from app.routes import notification_api
    app = FastAPI()
    app.include_router(notification_api.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: user_obj
    app.dependency_overrides[get_tenant_context] = lambda: _mock_tenant()
    return app


def test_notification_campaigns_reads_campaign_performance(db, org, user):
    """Alert campaign dropdown pulls names from CP, not GAD."""
    db.add(_make_cp_row(CAMPAIGN_A_ID, "Alpha CP Campaign"))
    db.add(_make_cp_row(CAMPAIGN_B_ID, "Beta CP Campaign"))
    db.commit()

    app = _build_notification_app(db, user)
    with TestClient(app) as client:
        resp = client.get("/notifications/campaigns")

    assert resp.status_code == 200
    campaigns = resp.json()
    assert len(campaigns) == 2
    names = {c["campaign_name"] for c in campaigns}
    assert names == {"Alpha CP Campaign", "Beta CP Campaign"}


def test_notification_campaigns_ignores_google_ads_data(db, org, user):
    """Alert dropdown returns nothing when only GAD has data."""
    db.add(_make_gad_row(STALE_ONLY_CAMPAIGN_ID, "Stale GAD Campaign"))
    db.commit()

    app = _build_notification_app(db, user)
    with TestClient(app) as client:
        resp = client.get("/notifications/campaigns")

    assert resp.status_code == 200
    assert resp.json() == []


# ===========================================================================
# notification_api.py — POST /notifications/alerts (validation)
# ===========================================================================

def test_alert_validation_passes_for_cp_campaign(db, org, user):
    """Creating an alert for a campaign that exists in CP succeeds."""
    db.add(_make_cp_row(CAMPAIGN_A_ID, "Real CP Campaign"))
    db.commit()

    app = _build_notification_app(db, user)
    payload = {
        "campaign_id": CAMPAIGN_A_ID,
        "campaign_name": "Real CP Campaign",
        "alert_type": "cost",
        "threshold_value": 500.0,
        "comparison_operator": ">",
        "notification_method": "in_app",
    }
    with TestClient(app) as client:
        resp = client.post("/notifications/alerts", json=payload)

    # Campaign exists in CP → validation passes → alert is created (201)
    assert resp.status_code == 201


def test_alert_validation_fails_for_gad_only_campaign(db, org, user):
    """Creating an alert for a campaign that only exists in GAD fails (400)."""
    # Only seed GAD — CP has no record for this campaign
    db.add(_make_gad_row(STALE_ONLY_CAMPAIGN_ID, "GAD Only Campaign"))
    db.commit()

    app = _build_notification_app(db, user)
    payload = {
        "campaign_id": STALE_ONLY_CAMPAIGN_ID,
        "campaign_name": "GAD Only Campaign",
        "alert_type": "cost",
        "threshold_value": 500.0,
        "comparison_operator": ">",
        "notification_method": "in_app",
    }
    with TestClient(app) as client:
        resp = client.post("/notifications/alerts", json=payload)

    # Campaign NOT in CP → validation fails → 400
    assert resp.status_code == 400
    assert str(STALE_ONLY_CAMPAIGN_ID) in resp.json()["detail"]


# ===========================================================================
# facility_matcher.py — _get_all_campaigns() uses CP as primary source
# ===========================================================================

def test_facility_matcher_primary_is_campaign_performance():
    """
    FacilityMatcher._get_all_campaigns() should query CampaignPerformance first.
    CP rows with customer_id should appear in the result.
    """
    from app.llm.facility_matcher import FacilityMatcher

    mock_db = MagicMock()

    # CP returns 2 campaigns with customer_ids
    cp_row_1 = MagicMock(campaign_id=CAMPAIGN_A_ID,
                          campaign_name="Alpha Campaign", customer_id=3362544966)
    cp_row_2 = MagicMock(campaign_id=CAMPAIGN_B_ID,
                          campaign_name="Beta Campaign", customer_id=9876543210)

    # GAD returns an additional (stale-only) campaign — should be supplemented
    gad_row = MagicMock(campaign_id=STALE_ONLY_CAMPAIGN_ID,
                         campaign_name="Stale Campaign", customer_id=1111111111)

    # First query call → CP distinct → returns [cp_row_1, cp_row_2]
    # Second query call (supplement) → GAD distinct → returns [gad_row]
    mock_query = MagicMock()
    mock_db.query.return_value = mock_query
    mock_query.distinct.return_value.all.side_effect = [
        [cp_row_1, cp_row_2],   # CampaignPerformance query
        [gad_row],               # GoogleAdsData supplement query
    ]

    matcher = FacilityMatcher(mock_db)
    campaigns = matcher._get_all_campaigns()

    # All 3 campaigns should be in the result (CP primary + GAD supplement)
    campaign_ids = {c["campaign_id"] for c in campaigns if "campaign_id" in c}
    assert CAMPAIGN_A_ID in campaign_ids
    assert CAMPAIGN_B_ID in campaign_ids
    assert STALE_ONLY_CAMPAIGN_ID in campaign_ids

    # CP campaigns should carry customer_id
    cp_a = next(c for c in campaigns if c.get("campaign_id") == CAMPAIGN_A_ID)
    assert cp_a["customer_id"] == 3362544966

    # Verify CampaignPerformance was queried FIRST
    # facility_matcher queries columns: CampaignPerformance.campaign_id, .campaign_name, .customer_id
    # So the first arg to db.query() is the CampaignPerformance.campaign_id attribute.
    from app.models.sqlalchemy_models import CampaignPerformance
    first_query_args = mock_db.query.call_args_list[0][0]
    assert any(arg is CampaignPerformance.campaign_id for arg in first_query_args), (
        f"Expected CampaignPerformance to be queried first, got: {first_query_args}"
    )


# ===========================================================================
# data_fetcher.py — no fallback to google_ads_data
# ===========================================================================

@pytest.mark.asyncio
async def test_data_fetcher_no_google_ads_fallback():
    """
    When campaign_performance returns empty results, the fetcher should NOT
    fall back to google_ads_data. The result should have no 'google_ads_data' key.
    """
    from app.llm.data_fetcher import EnhancedDataFetcher
    from datetime import date as date_type

    mock_db = MagicMock()
    fetcher = EnhancedDataFetcher(mock_db)

    with patch.object(fetcher, "fetch_campaign_performance",
                      new_callable=AsyncMock, return_value=[]) as mock_cp, \
         patch.object(fetcher, "fetch_google_ads_data",
                      new_callable=AsyncMock, return_value=[{"campaign_id": 999}]) as mock_gad, \
         patch.object(fetcher, "_determine_tables_needed",
                      return_value={"campaign_performance"}), \
         patch("app.llm.data_fetcher.cache_get", return_value=None), \
         patch("app.llm.data_fetcher.cache_set"):

        result = await fetcher.fetch_comprehensive_data(
            campaign_ids=[CAMPAIGN_A_ID],
            start_date=date_type(2026, 3, 1),
            end_date=date_type(2026, 3, 7),
            metrics_focus=["spend", "conversions"],
        )

    # CP returned empty — fallback was removed, so google_ads_data must NOT appear
    assert "google_ads_data" not in result, (
        "Fallback to google_ads_data should have been removed. "
        f"Keys present: {list(result.keys())}"
    )
    # fetch_google_ads_data should NOT have been called as a fallback
    mock_gad.assert_not_called()
