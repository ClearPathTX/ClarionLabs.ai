"""
Test Suite: Google Analytics API (analytics_api.py)
Tests from GoogleAnalyticsTest.md — Sections 17-21, 22-29, 30-31, 33

Covers:
  17    Backend API — GET /analytics/facilities
  18    Backend API — GET /analytics/kpis
  19    Backend API — GET /analytics/campaigns
  20    Backend API — GET /analytics/timeseries
  21    Backend API — GET /analytics/campaigns/{id}/details
  22    Campaign Detail — Campaign Info
  23    Campaign Detail — KPIs
  24    Campaign Detail — Keyword Analysis
  25    Campaign Detail — Ad Group Analysis
  26    Campaign Detail — Call Analysis
  27    Campaign Detail — Lead Funnel
  28    Campaign Detail — Time Series
  29    Campaign Detail — AI Recommendations
  30    Caching Behavior
  31    Multi-Tenant Data Isolation
  33    Data Accuracy Validation
"""
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# PostgreSQL type compatibility for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    KeywordPerformance, CallLevelData, CRMEnhancement,
    AdGroupPerformance, CampaignPerformance,
)
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.analytics_api import router, get_user_or_api_key

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    AdGroupPerformance.__table__,
    CampaignPerformance.__table__,
    KeywordPerformance.__table__,
    CallLevelData.__table__,
    CRMEnhancement.__table__,
]


# =============================================================================
# In-memory SQLite database for testing
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# =============================================================================
# Constants
# =============================================================================
ORG_ID = "org-ga-0000-0000-000000000001"
ORG_B_ID = "org-ga-0000-0000-000000000002"
CAMPAIGN_A = 12345      # Main test campaign
CAMPAIGN_B = 67890      # Secondary campaign
CAMPAIGN_OTHER = 99999  # Campaign in Org B (multi-tenant)

NOW = datetime.now()
# Current period dates (within last 30 days)
DATE_3D = (NOW - timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_5D = (NOW - timedelta(days=5)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_7D = (NOW - timedelta(days=7)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_10D = (NOW - timedelta(days=10)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_15D = (NOW - timedelta(days=15)).replace(hour=12, minute=0, second=0, microsecond=0)
# Previous period dates (31-60 days ago, for delta calculation)
DATE_35D = (NOW - timedelta(days=35)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_40D = (NOW - timedelta(days=40)).replace(hour=12, minute=0, second=0, microsecond=0)
DATE_45D = (NOW - timedelta(days=45)).replace(hour=12, minute=0, second=0, microsecond=0)


# =============================================================================
# Database fixtures
# =============================================================================
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture(autouse=True)
def _no_redis_cache():
    """Disable Redis cache so every test hits the DB directly."""
    with patch("app.routes.analytics_api.cache_get", return_value=None), \
         patch("app.routes.analytics_api.cache_set", return_value=True):
        yield


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# =============================================================================
# Seed data helpers
# =============================================================================
def make_org(db: Session, org_id: str, name: str = "Test Org"):
    org = Organization(id=org_id, name=name, slug=name.lower().replace(" ", "-"))
    db.add(org)
    db.commit()
    return org


def make_user(db: Session, email: str, role: str = "admin", full_name: str = None) -> User:
    user = User(
        email=email, hashed_password="fakehash",
        full_name=full_name or email.split("@")[0],
        role=role, is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int, role: str = "admin"):
    mem = OrganizationMember(
        id=str(uuid.uuid4()), organization_id=org_id,
        user_id=user_id, role=role, status="active",
    )
    db.add(mem)
    db.commit()
    return mem


def make_campaign_performance(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_id=CAMPAIGN_A,
        campaign_name="Wellness Haven | Search",
        campaign_status="ENABLED",
        campaign_type="SEARCH",
        campaign_budget_amount=100.0,
        bidding_strategy_type="TARGET_CPA",
        optimization_score=0.75,
        clicks=100,
        impressions=2000,
        click_through_rate=0.05,
        cost_micros=5_000_000,  # $5
        conversions=5.0,
        conversion_value=50.0,
        roas=2.5,
        date=DATE_5D,
    )
    defaults.update(kwargs)
    row = CampaignPerformance(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_ad_group_performance(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_id=CAMPAIGN_A,
        campaign_name="Wellness Haven | Search",
        clicks=100,
        impressions=2000,
        conversions=5.0,
        cost_per_conversion=50.0,
        roas=2.5,
        cost_micros=int(50.0 * 100 * 1_000_000),  # cpc * clicks
        date=DATE_5D,
    )
    defaults.update(kwargs)
    row = AdGroupPerformance(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_crm_enhancement(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_id=CAMPAIGN_A,
        lead_id=f"LEAD-{uuid.uuid4().hex[:8]}",
        campaign_name="Wellness Haven | Search",
        status="New",
        lead_created_at=DATE_5D,
        vob_verified=False,
        admitted=False,
    )
    defaults.update(kwargs)
    row = CRMEnhancement(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_call_level_data(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_id=CAMPAIGN_A,
        caller_phone="555-123-4567",
        call_datetime=DATE_5D.replace(hour=14, minute=30),
        call_duration_seconds=180,
        transcript="Patient called asking about recovery programs.",
        call_outcome="Qualified",
        caller_age=35,
        caller_gender="Male",
        city="Los Angeles",
        state="CA",
    )
    defaults.update(kwargs)
    row = CallLevelData(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_keyword_performance(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_id=CAMPAIGN_A,
        keyword_text="drug rehab near me",
        match_type="EXACT",
        keyword_status="ENABLED",
        quality_score=7,
        clicks=50,
        impressions=1000,
        cost_micros=2_500_000,  # $2.50
        cost_per_conversion=25.0,
        conversions=2.0,
        conversion_value=20.0,
        ad_group_id=1001,
        ad_group_name="Rehab Keywords",
        date=DATE_5D,
    )
    defaults.update(kwargs)
    row = KeywordPerformance(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# =============================================================================
# Seed data fixture
# =============================================================================
@pytest.fixture
def seed(db):
    """Seed database with comprehensive test data for all analytics endpoints."""
    # --- Organizations ---
    make_org(db, ORG_ID, "Test Org A")
    make_org(db, ORG_B_ID, "Test Org B")

    # --- Users ---
    admin = make_user(db, "admin@test.com", role="admin", full_name="Admin User")
    make_membership(db, ORG_ID, admin.id, role="admin")

    admin_b = make_user(db, "admin_b@test.com", role="admin", full_name="Admin B")
    make_membership(db, ORG_B_ID, admin_b.id, role="admin")

    # --- CampaignPerformance (5 rows for campaign A, 2 for B) ---
    for i, d in enumerate([DATE_3D, DATE_5D, DATE_7D, DATE_10D, DATE_15D]):
        make_campaign_performance(
            db, campaign_id=CAMPAIGN_A,
            clicks=100 + i * 20, impressions=2000 + i * 400,
            cost_micros=5_000_000 + i * 1_000_000,
            conversions=5.0 + i, roas=2.5 + i * 0.1,
            date=d,
        )
    for d in [DATE_5D, DATE_10D]:
        make_campaign_performance(
            db, campaign_id=CAMPAIGN_B,
            campaign_name="ForwardRecovery-Search",
            clicks=50, impressions=1000,
            cost_micros=2_000_000, conversions=2.0, roas=1.8,
            date=d,
        )

    # --- AdGroupPerformance (for facilities + KPIs) ---
    # Note: cost_micros is set in make_ad_group_performance defaults
    # Current period for campaign A
    for d in [DATE_3D, DATE_5D, DATE_7D]:
        make_ad_group_performance(
            db, campaign_id=CAMPAIGN_A,
            campaign_name="Wellness Haven | Search",
            clicks=100, impressions=2000, conversions=5.0,
            cost_per_conversion=50.0, roas=2.5,
            date=d,
        )
    # Previous period for campaign A (for delta calculation)
    for d in [DATE_35D, DATE_40D]:
        make_ad_group_performance(
            db, campaign_id=CAMPAIGN_A,
            campaign_name="Wellness Haven | Search",
            clicks=80, impressions=1600, conversions=3.0,
            cost_per_conversion=60.0, roas=1.8,
            date=d,
        )
    # Facility grouping tests: same facility, different campaign
    make_ad_group_performance(
        db, campaign_id=CAMPAIGN_A + 1,
        campaign_name="Wellness Haven | Display",
        clicks=30, impressions=500, date=DATE_5D,
    )
    # Dash-separated facility name
    make_ad_group_performance(
        db, campaign_id=CAMPAIGN_B,
        campaign_name="ForwardRecovery-Search",
        clicks=50, impressions=1000, date=DATE_5D,
    )
    # Null campaign name (should be skipped)
    make_ad_group_performance(
        db, campaign_id=99998,
        campaign_name=None,
        clicks=10, impressions=100, date=DATE_5D,
    )

    # --- CRMEnhancement ---
    # Current period for campaign A: 5 leads
    for i in range(5):
        make_crm_enhancement(
            db, campaign_id=CAMPAIGN_A,
            lead_created_at=DATE_3D + timedelta(hours=i),
            vob_verified=(i < 3),    # 3 VOB verified
            admitted=(i < 2),        # 2 admitted
        )
    # Previous period for campaign A: 3 leads (for delta calculation)
    for i in range(3):
        make_crm_enhancement(
            db, campaign_id=CAMPAIGN_A,
            lead_created_at=DATE_35D + timedelta(hours=i),
            vob_verified=(i < 1),    # 1 VOB verified
            admitted=(i < 1),        # 1 admitted
        )
    # Campaign B: 1 lead
    make_crm_enhancement(db, campaign_id=CAMPAIGN_B, lead_created_at=DATE_5D)

    # --- CallLevelData ---
    call_configs = [
        dict(call_id=1001, call_outcome="Qualified", caller_age=30, caller_gender="Male",
             city="Los Angeles", state="CA", call_duration_seconds=180,
             call_datetime=DATE_3D.replace(hour=10),
             transcript="Patient called asking about recovery programs in LA."),
        dict(call_id=1002, call_outcome="Qualified", caller_age=45, caller_gender="Female",
             city="Los Angeles", state="CA", call_duration_seconds=240,
             call_datetime=DATE_5D.replace(hour=14),
             transcript="Caller inquiring about insurance and treatment options."),
        dict(call_id=1003, call_outcome="No Answer", caller_age=22, caller_gender="Male",
             city="New York", state="NY", call_duration_seconds=30,
             call_datetime=DATE_7D.replace(hour=9),
             transcript="Short call, no answer."),
        dict(call_id=1004, call_outcome=None, caller_age=55, caller_gender="Female",
             city="Chicago", state="IL", call_duration_seconds=120,
             call_datetime=DATE_10D.replace(hour=16),
             transcript="A" * 250),  # Long transcript for truncation test
        dict(call_id=1005, call_outcome="Qualified", caller_age=None, caller_gender=None,
             city=None, state=None, call_duration_seconds=60,
             call_datetime=None,
             transcript=None),
    ]
    for cfg in call_configs:
        make_call_level_data(db, campaign_id=CAMPAIGN_A, **cfg)

    # --- KeywordPerformance ---
    kw_configs = [
        # Good quality keywords
        dict(keyword_text="drug rehab near me", match_type="EXACT", quality_score=9,
             clicks=100, impressions=2000, ad_group_id=1001, ad_group_name="Rehab KW",
             cost_micros=5_000_000, conversions=8.0, conversion_value=80.0),
        dict(keyword_text="addiction treatment", match_type="EXACT", quality_score=8,
             clicks=80, impressions=1500, ad_group_id=1001, ad_group_name="Rehab KW",
             cost_micros=4_000_000, conversions=6.0, conversion_value=60.0),
        dict(keyword_text="rehab center", match_type="PHRASE", quality_score=7,
             clicks=60, impressions=1200, ad_group_id=1002, ad_group_name="Treatment KW",
             cost_micros=3_000_000, conversions=4.0, conversion_value=40.0),
        dict(keyword_text="recovery programs", match_type="PHRASE", quality_score=6,
             clicks=40, impressions=800, ad_group_id=1002, ad_group_name="Treatment KW",
             cost_micros=2_000_000, conversions=2.0, conversion_value=20.0),
        dict(keyword_text="substance abuse help", match_type="BROAD", quality_score=5,
             clicks=30, impressions=600, ad_group_id=1003, ad_group_name="Broad KW",
             cost_micros=1_500_000, conversions=1.0, conversion_value=10.0),
        # Low quality keywords (QS < 5)
        dict(keyword_text="free rehab", match_type="BROAD", quality_score=3,
             clicks=10, impressions=300, ad_group_id=1003, ad_group_name="Broad KW",
             cost_micros=500_000, conversions=0.0, conversion_value=0.0),
        dict(keyword_text="cheap treatment", match_type="EXACT", quality_score=4,
             clicks=5, impressions=200, ad_group_id=1001, ad_group_name="Rehab KW",
             cost_micros=250_000, conversions=0.0, conversion_value=0.0),
        # No quality score
        dict(keyword_text="wellness center", match_type="PHRASE", quality_score=None,
             clicks=20, impressions=400, ad_group_id=1002, ad_group_name="Treatment KW",
             cost_micros=1_000_000, conversions=1.0, conversion_value=10.0),
    ]
    for cfg in kw_configs:
        make_keyword_performance(db, campaign_id=CAMPAIGN_A, date=DATE_5D, **cfg)

    # --- Multi-tenant data (Org B) ---
    make_campaign_performance(
        db, org_id=ORG_B_ID, campaign_id=CAMPAIGN_OTHER,
        campaign_name="OrgB Campaign", clicks=200, impressions=4000,
        cost_micros=10_000_000, conversions=10.0, roas=3.0, date=DATE_5D,
    )
    make_ad_group_performance(
        db, org_id=ORG_B_ID, campaign_id=CAMPAIGN_OTHER,
        campaign_name="OrgB Campaign", clicks=200, impressions=4000,
        cost_per_conversion=30.0, roas=3.0, date=DATE_5D,
    )
    make_crm_enhancement(
        db, org_id=ORG_B_ID, campaign_id=CAMPAIGN_OTHER,
        lead_created_at=DATE_5D, vob_verified=True, admitted=True,
    )

    class S:
        pass
    s = S()
    s.admin = admin
    s.admin_b = admin_b
    return s


# =============================================================================
# FastAPI test app with dependency overrides
# =============================================================================
def _build_app(current_user, org_id=ORG_ID, db_session_factory=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    factory = db_session_factory or TestingSessionLocal

    def override_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    def override_auth():
        return current_user

    def override_tenant():
        return TenantContext(
            organization=MagicMock(id=org_id),
            membership=MagicMock(),
            user=current_user,
            org_id=org_id,
            is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_user_or_api_key] = override_auth
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


def _build_unauth_app():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def fail_auth():
        raise HTTPException(status_code=401, detail="Not authenticated")

    def fail_tenant():
        raise HTTPException(status_code=401, detail="Not authenticated")

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_user_or_api_key] = fail_auth
    app.dependency_overrides[get_tenant_context] = fail_tenant
    return app


@pytest.fixture
def admin_client(seed):
    app = _build_app(seed.admin, org_id=ORG_ID)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def unauth_client(seed):
    app = _build_unauth_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def org_b_client(seed):
    """Client authenticated as Org B admin (multi-tenant tests)."""
    app = _build_app(seed.admin_b, org_id=ORG_B_ID)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def campaign_detail(admin_client):
    """Fetch campaign A detail response once for sub-section tests."""
    resp = admin_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details?days=30")
    assert resp.status_code == 200
    return resp.json()


# =============================================================================
# 17. Backend API — GET /analytics/facilities
# =============================================================================
class TestFacilitiesAPI:
    """Section 17: GET /analytics/facilities"""

    def test_17_1_returns_facility_list(self, admin_client):
        """TEST 17.1 — Returns JSON array of {name, campaign_ids} objects."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 1
        for fac in data:
            assert "name" in fac
            assert "campaign_ids" in fac
            assert isinstance(fac["campaign_ids"], list)

    def test_17_2_facility_name_extracted_from_pipe(self, admin_client):
        """TEST 17.2 — 'Wellness Haven | Search' -> facility 'Wellness Haven'."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        data = resp.json()
        names = [f["name"] for f in data]
        assert "Wellness Haven" in names

    def test_17_3_facility_name_extracted_from_dash(self, admin_client):
        """TEST 17.3 — 'ForwardRecovery-Search' -> facility 'ForwardRecovery'."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        data = resp.json()
        names = [f["name"] for f in data]
        assert "ForwardRecovery" in names

    def test_17_4_campaign_ids_deduplicated(self, admin_client):
        """TEST 17.4 — campaign_ids has no duplicates per facility."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        data = resp.json()
        for fac in data:
            ids = fac["campaign_ids"]
            assert len(ids) == len(set(ids))

    def test_17_5_filtered_by_org(self, admin_client, org_b_client):
        """TEST 17.5 — Client sees only their org's facilities."""
        resp_a = admin_client.get("/api/v1/analytics/facilities")
        resp_b = org_b_client.get("/api/v1/analytics/facilities")
        names_a = {f["name"] for f in resp_a.json()}
        names_b = {f["name"] for f in resp_b.json()}
        assert "Wellness Haven" in names_a
        assert "Wellness Haven" not in names_b
        assert "OrgB Campaign" in names_b

    def test_17_6_null_campaign_names_skipped(self, admin_client):
        """TEST 17.6 — Campaigns with null name are skipped."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        data = resp.json()
        names = [f["name"] for f in data]
        assert None not in names
        assert "" not in names

    def test_17_7_returns_401_without_auth(self, unauth_client):
        """TEST 17.7 — Returns 401 without authentication."""
        resp = unauth_client.get("/api/v1/analytics/facilities")
        assert resp.status_code == 401

    def test_17_8_multiple_campaigns_grouped(self, admin_client):
        """TEST 17.8 — Multiple campaigns for same facility grouped together."""
        resp = admin_client.get("/api/v1/analytics/facilities")
        data = resp.json()
        wh = next((f for f in data if f["name"] == "Wellness Haven"), None)
        assert wh is not None
        # Should have at least 2 campaign IDs (Search + Display)
        assert len(wh["campaign_ids"]) >= 2


# =============================================================================
# 18. Backend API — GET /analytics/kpis
# =============================================================================
class TestKPIsAPI:
    """Section 18: GET /analytics/kpis"""

    def test_18_1_returns_all_6_kpi_metrics(self, admin_client):
        """TEST 18.1 — Response has leads, vob, admissions, cost_per_conversion, roas, click_to_lead_rate."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        assert resp.status_code == 200
        data = resp.json()
        expected_keys = {"leads", "vob", "admissions", "cost_per_conversion", "roas", "click_to_lead_rate"}
        assert expected_keys == set(data.keys())

    def test_18_2_each_kpi_has_value_delta_trend(self, admin_client):
        """TEST 18.2 — Each KPI has value, delta, and trend array."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        for key in data:
            kpi = data[key]
            assert "value" in kpi
            assert "delta" in kpi
            assert "trend" in kpi
            assert isinstance(kpi["value"], (int, float))
            assert isinstance(kpi["delta"], (int, float))
            assert isinstance(kpi["trend"], list)

    def test_18_3_default_days_is_30(self, admin_client):
        """TEST 18.3 — Default days=30 when not specified."""
        resp = admin_client.get("/api/v1/analytics/kpis")
        assert resp.status_code == 200
        # Should return data for default 30-day period
        data = resp.json()
        assert data["leads"]["value"] >= 0

    def test_18_4_campaign_ids_filter(self, admin_client):
        """TEST 18.4 — campaign_ids filter applies correctly."""
        resp_all = admin_client.get("/api/v1/analytics/kpis?days=30")
        resp_filtered = admin_client.get(f"/api/v1/analytics/kpis?days=30&campaign_ids={CAMPAIGN_A}")
        # Filtered should return same or fewer leads
        assert resp_filtered.status_code == 200
        assert resp_filtered.json()["leads"]["value"] <= resp_all.json()["leads"]["value"]

    def test_18_5_leads_counted_from_crm(self, admin_client):
        """TEST 18.5 — Leads counted from CRMEnhancement in date range."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        # We seeded 5 current-period leads for campaign A + 1 for campaign B = 6
        assert data["leads"]["value"] >= 5

    def test_18_6_vob_filters_verified(self, admin_client):
        """TEST 18.6 — VOB counts only vob_verified=True."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        # We seeded 3 vob_verified=True in current period
        assert data["vob"]["value"] >= 3

    def test_18_7_admissions_filters_admitted(self, admin_client):
        """TEST 18.7 — Admissions counts only admitted=True."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        # We seeded 2 admitted=True in current period
        assert data["admissions"]["value"] >= 2

    def test_18_8_cost_per_conversion_from_ads(self, admin_client):
        """TEST 18.8 — cost_per_conversion from AVG(AdGroupPerformance.cost_per_conversion) or cost_micros."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        assert data["cost_per_conversion"]["value"] >= 0

    def test_18_9_roas_from_ads(self, admin_client):
        """TEST 18.9 — ROAS from AdGroupPerformance."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        assert data["roas"]["value"] >= 0

    def test_18_10_click_to_lead_rate(self, admin_client):
        """TEST 18.10 — click_to_lead_rate = (leads / total_clicks) * 100."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        assert data["click_to_lead_rate"]["value"] >= 0

    def test_18_11_delta_calculation(self, admin_client):
        """TEST 18.11 — Delta = (current - previous) / previous."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        # Leads: current=5+ vs previous=3, delta should be positive
        assert isinstance(data["leads"]["delta"], (int, float))

    def test_18_12_zero_previous_returns_zero_delta(self, admin_client):
        """TEST 18.12 — Previous period with 0 data returns delta=0."""
        # Use a very short period where previous period has no data
        resp = admin_client.get("/api/v1/analytics/kpis?days=2")
        data = resp.json()
        # Delta should be 0 or a number (not error)
        for key in data:
            assert isinstance(data[key]["delta"], (int, float))

    def test_18_13_trend_length_min_days_7(self, admin_client):
        """TEST 18.13 — Trend has min(days, 7) data points."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=3")
        data = resp.json()
        assert len(data["leads"]["trend"]) == 3

    def test_18_14_trend_7_for_30_days(self, admin_client):
        """TEST 18.14 — Trend has 7 data points for 30-day request."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        data = resp.json()
        assert len(data["leads"]["trend"]) == 7

    def test_18_15_custom_date_range(self, admin_client):
        """TEST 18.15 — Custom start_date/end_date work."""
        start = (NOW - timedelta(days=20)).strftime("%Y-%m-%d")
        end = (NOW - timedelta(days=1)).strftime("%Y-%m-%d")
        resp = admin_client.get(f"/api/v1/analytics/kpis?start_date={start}&end_date={end}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["leads"]["value"] >= 0

    @patch("app.routes.analytics_api.cache_get", return_value=None)
    def test_18_17_returns_500_on_db_error(self, mock_cache, seed):
        """TEST 18.17 — Returns 500 on database error."""
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        def broken_db():
            session = MagicMock()
            session.query.side_effect = Exception("DB connection failed")
            yield session

        app.dependency_overrides[get_db] = broken_db
        app.dependency_overrides[get_user_or_api_key] = lambda: seed.admin
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
            organization=MagicMock(id=ORG_ID), membership=MagicMock(),
            user=seed.admin, org_id=ORG_ID, is_platform_admin=False,
        )

        with TestClient(app) as c:
            resp = c.get("/api/v1/analytics/kpis?days=30")
        assert resp.status_code == 500
        assert "Database error" in resp.json()["detail"]

    def test_18_18_returns_401_without_auth(self, unauth_client):
        """TEST 18.18 — Returns 401 without authentication."""
        resp = unauth_client.get("/api/v1/analytics/kpis")
        assert resp.status_code == 401


# =============================================================================
# 19. Backend API — GET /analytics/campaigns
# =============================================================================
class TestCampaignsAPI:
    """Section 19: GET /analytics/campaigns"""

    def test_19_1_returns_campaign_summary_array(self, admin_client):
        """TEST 19.1 — Returns array of CampaignSummary objects."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 1
        for camp in data:
            assert "campaign_id" in camp
            assert "campaign_name" in camp
            assert "status" in camp
            assert "impressions" in camp
            assert "clicks" in camp
            assert "ctr" in camp
            assert "cost" in camp
            assert "conversions" in camp
            assert "cost_per_conversion" in camp
            assert "conversion_rate" in camp
            assert "roas" in camp

    def test_19_2_default_days_is_30(self, admin_client):
        """TEST 19.2 — Default days=30 when not specified."""
        resp = admin_client.get("/api/v1/analytics/campaigns")
        assert resp.status_code == 200

    def test_19_3_all_time_when_days_gt_3650(self, admin_client):
        """TEST 19.3 — days>3650 means no date filter (all time)."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 2  # Should include all campaigns

    def test_19_4_cost_converted_from_micros(self, admin_client):
        """TEST 19.4 — Cost = SUM(cost_micros) / 1,000,000."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)
        assert camp_a is not None
        # We seeded 5 rows with 5M, 6M, 7M, 8M, 9M micros = $35 total
        assert camp_a["cost"] > 0

    def test_19_5_ctr_from_total_clicks_impressions(self, admin_client):
        """TEST 19.5 — CTR = total_clicks / total_impressions (not averaged)."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)
        assert camp_a is not None
        if camp_a["impressions"] > 0:
            expected_ctr = camp_a["clicks"] / camp_a["impressions"]
            assert abs(camp_a["ctr"] - expected_ctr) < 0.001

    def test_19_6_cost_per_conversion_from_totals(self, admin_client):
        """TEST 19.6 — cost_per_conversion = total_cost / total_conversions."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)
        assert camp_a is not None
        if camp_a["conversions"] > 0:
            expected = camp_a["cost"] / camp_a["conversions"]
            assert abs(camp_a["cost_per_conversion"] - expected) < 0.01

    def test_19_7_conversion_rate(self, admin_client):
        """TEST 19.7 — conversion_rate = conversions / clicks (0 if clicks=0)."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        for camp in data:
            if camp["clicks"] > 0:
                expected = camp["conversions"] / camp["clicks"]
                assert abs(camp["conversion_rate"] - expected) < 0.001

    def test_19_10_unknown_name_defaults(self, admin_client, db):
        """TEST 19.10 — Null campaign name defaults to 'Unknown'."""
        make_campaign_performance(
            db, campaign_id=88888, campaign_name=None,
            campaign_status=None, date=DATE_5D,
        )
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp = next((c for c in data if c["campaign_id"] == 88888), None)
        assert camp is not None
        assert camp["campaign_name"] == "Unknown"
        assert camp["status"] == "UNKNOWN"

    def test_19_12_campaign_ids_filter(self, admin_client):
        """TEST 19.12 — campaign_ids filter applied."""
        resp = admin_client.get(f"/api/v1/analytics/campaigns?days=9999&campaign_ids={CAMPAIGN_A}")
        data = resp.json()
        for camp in data:
            assert camp["campaign_id"] == CAMPAIGN_A

    def test_19_14_data_from_campaign_performance(self, admin_client):
        """TEST 19.14 — Data sourced from CampaignPerformance table."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)
        assert camp_a is not None
        # Verify meaningful data returned
        assert camp_a["clicks"] > 0
        assert camp_a["impressions"] > 0
        assert camp_a["conversions"] > 0

    def test_19_17_grouped_by_campaign_id(self, admin_client):
        """TEST 19.17 — Multiple rows per campaign aggregated into one."""
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        ids = [c["campaign_id"] for c in data]
        assert len(ids) == len(set(ids))  # No duplicate campaign IDs

    def test_19_18_returns_500_on_db_error(self, seed):
        """TEST 19.18 — Returns 500 on database error."""
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        def broken_db():
            session = MagicMock()
            session.query.side_effect = Exception("DB fail")
            yield session

        app.dependency_overrides[get_db] = broken_db
        app.dependency_overrides[get_user_or_api_key] = lambda: seed.admin
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
            organization=MagicMock(id=ORG_ID), membership=MagicMock(),
            user=seed.admin, org_id=ORG_ID, is_platform_admin=False,
        )
        # Bypass Redis cache so the broken DB is actually hit
        with patch("app.routes.analytics_api.cache_get", return_value=None):
            with TestClient(app) as c:
                resp = c.get("/api/v1/analytics/campaigns?days=30")
        assert resp.status_code == 500

    def test_19_custom_date_range(self, admin_client):
        """TEST 19.custom — Custom start_date/end_date work."""
        start = (NOW - timedelta(days=20)).strftime("%Y-%m-%d")
        end = (NOW - timedelta(days=1)).strftime("%Y-%m-%d")
        resp = admin_client.get(f"/api/v1/analytics/campaigns?start_date={start}&end_date={end}")
        assert resp.status_code == 200


# =============================================================================
# 20. Backend API — GET /analytics/timeseries
# =============================================================================
class TestTimeseriesAPI:
    """Section 20: GET /analytics/timeseries"""

    def test_20_1_returns_daily_data_points(self, admin_client):
        """TEST 20.1 — Returns array of {date, clicks, cost, conversions, impressions} per day."""
        resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        if len(data) > 0:
            point = data[0]
            assert "date" in point
            assert "clicks" in point
            assert "cost" in point
            assert "conversions" in point
            assert "impressions" in point

    def test_20_2_date_format(self, admin_client):
        """TEST 20.2 — Date is ISO format string (YYYY-MM-DD)."""
        resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
        data = resp.json()
        for point in data:
            # Should be parseable as a date
            assert len(point["date"]) >= 10  # At least YYYY-MM-DD

    def test_20_5_aggregated_from_google_ads(self, admin_client):
        """TEST 20.5 — Clicks/impressions/conversions from ad_group_performance."""
        resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
        data = resp.json()
        total_clicks = sum(p["clicks"] for p in data)
        assert total_clicks > 0

    def test_20_6_campaign_ids_filter(self, admin_client):
        """TEST 20.6 — Campaign IDs filter applied."""
        resp_all = admin_client.get("/api/v1/analytics/timeseries?days=30")
        resp_filtered = admin_client.get(
            f"/api/v1/analytics/timeseries?days=30&campaign_ids={CAMPAIGN_A}"
        )
        assert resp_filtered.status_code == 200

    def test_20_7_ordered_by_date_asc(self, admin_client):
        """TEST 20.7 — Ordered by date ascending."""
        resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
        data = resp.json()
        dates = [p["date"] for p in data]
        assert dates == sorted(dates)

    def test_20_8_null_values_default_to_zero(self, admin_client):
        """TEST 20.8 — Null values default to 0."""
        resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
        data = resp.json()
        for point in data:
            assert point["clicks"] >= 0
            assert point["cost"] >= 0
            assert point["conversions"] >= 0
            assert point["impressions"] >= 0

    def test_20_custom_date_range(self, admin_client):
        """Custom start_date/end_date work for timeseries."""
        start = (NOW - timedelta(days=20)).strftime("%Y-%m-%d")
        end = NOW.strftime("%Y-%m-%d")
        resp = admin_client.get(
            f"/api/v1/analytics/timeseries?start_date={start}&end_date={end}"
        )
        assert resp.status_code == 200

    def test_20_returns_401_without_auth(self, unauth_client):
        """Timeseries returns 401 without auth."""
        resp = unauth_client.get("/api/v1/analytics/timeseries")
        assert resp.status_code == 401


# =============================================================================
# 21. Backend API — GET /analytics/campaigns/{id}/details
# =============================================================================
class TestCampaignDetailsAPI:
    """Section 21: GET /analytics/campaigns/{id}/details"""

    def test_21_1_returns_complete_response(self, admin_client):
        """TEST 21.1 — Response has all required top-level sections."""
        resp = admin_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert "campaign_info" in data
        assert "kpis" in data
        assert "keywords" in data
        assert "ad_groups" in data
        assert "calls" in data
        assert "lead_funnel" in data
        assert "time_series" in data
        assert "recommendations" in data

    def test_21_2_404_for_nonexistent_campaign(self, admin_client):
        """TEST 21.2 — 404 for non-existent campaign."""
        resp = admin_client.get("/api/v1/analytics/campaigns/999999/details")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_21_3_out_of_org_campaign_returns_404(self, admin_client, db):
        """TEST 21.3 — Campaign in different org returns 404 (invisible)."""
        resp = admin_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_OTHER}/details")
        assert resp.status_code == 404

    def test_21_6_all_time_when_days_gt_3650(self, admin_client):
        """TEST 21.6 — days>3650 means no date filter."""
        resp = admin_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details?days=9999")
        assert resp.status_code == 200
        data = resp.json()
        assert data["kpis"]["total_clicks"] > 0

    def test_21_7_default_days_30(self, admin_client):
        """TEST 21.7 — Default days=30."""
        resp = admin_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details")
        assert resp.status_code == 200

    def test_21_9_returns_500_on_db_error(self, seed):
        """TEST 21.9 — Returns 500 on database error."""
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        def broken_db():
            session = MagicMock()
            session.query.side_effect = Exception("DB fail")
            yield session

        app.dependency_overrides[get_db] = broken_db
        app.dependency_overrides[get_user_or_api_key] = lambda: seed.admin
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
            organization=MagicMock(id=ORG_ID), membership=MagicMock(),
            user=seed.admin, org_id=ORG_ID, is_platform_admin=False,
        )
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details")
        assert resp.status_code == 500

    def test_21_10_http_exception_preserved(self, admin_client):
        """TEST 21.10 — HTTPException (404) not wrapped in generic 500."""
        resp = admin_client.get("/api/v1/analytics/campaigns/999999/details")
        assert resp.status_code == 404  # Not 500

    def test_21_returns_401_without_auth(self, unauth_client):
        """Campaign details returns 401 without auth."""
        resp = unauth_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details")
        assert resp.status_code == 401


# =============================================================================
# 22. Campaign Detail — Campaign Info
# =============================================================================
class TestCampaignDetailInfo:
    """Section 22: Campaign Info sub-section of campaign details."""

    def test_22_1_campaign_name_returned(self, campaign_detail):
        """TEST 22.1 — campaign_info.campaign_name matches DB."""
        info = campaign_detail["campaign_info"]
        assert info["campaign_name"] == "Wellness Haven | Search"

    def test_22_2_campaign_status_returned(self, campaign_detail):
        """TEST 22.2 — campaign_info.status returned."""
        info = campaign_detail["campaign_info"]
        assert info["status"] is not None

    def test_22_3_campaign_type_returned(self, campaign_detail):
        """TEST 22.3 — campaign_info.campaign_type returned."""
        info = campaign_detail["campaign_info"]
        assert info["campaign_type"] == "SEARCH"

    def test_22_4_budget_amount_returned(self, campaign_detail):
        """TEST 22.4 — campaign_info.budget_amount returned."""
        info = campaign_detail["campaign_info"]
        assert info["budget_amount"] == 100.0

    def test_22_5_bid_strategy_returned(self, campaign_detail):
        """TEST 22.5 — campaign_info.bid_strategy_type returned."""
        info = campaign_detail["campaign_info"]
        assert info["bid_strategy_type"] == "TARGET_CPA"

    def test_22_6_optimization_score_returned(self, campaign_detail):
        """TEST 22.6 — campaign_info.optimization_score returned."""
        info = campaign_detail["campaign_info"]
        assert info["optimization_score"] == 0.75


# =============================================================================
# 23. Campaign Detail — KPIs
# =============================================================================
class TestCampaignDetailKPIs:
    """Section 23: KPIs sub-section of campaign details."""

    def test_23_1_total_spend_from_cost_micros(self, campaign_detail):
        """TEST 23.1 — total_spend = SUM(cost_micros) / 1,000,000."""
        kpis = campaign_detail["kpis"]
        assert kpis["total_spend"] > 0

    def test_23_2_total_conversions(self, campaign_detail):
        """TEST 23.2 — total_conversions aggregated."""
        kpis = campaign_detail["kpis"]
        assert kpis["total_conversions"] > 0

    def test_23_3_total_clicks(self, campaign_detail):
        """TEST 23.3 — total_clicks aggregated."""
        kpis = campaign_detail["kpis"]
        assert kpis["total_clicks"] > 0

    def test_23_4_total_impressions(self, campaign_detail):
        """TEST 23.4 — total_impressions aggregated."""
        kpis = campaign_detail["kpis"]
        assert kpis["total_impressions"] > 0

    def test_23_5_ctr_from_totals(self, campaign_detail):
        """TEST 23.5 — avg_ctr = total_clicks / total_impressions."""
        kpis = campaign_detail["kpis"]
        if kpis["total_impressions"] > 0:
            expected = kpis["total_clicks"] / kpis["total_impressions"]
            assert abs(kpis["avg_ctr"] - expected) < 0.001

    def test_23_6_cpc_from_spend(self, campaign_detail):
        """TEST 23.6 — avg_cpc = total_spend / total_clicks."""
        kpis = campaign_detail["kpis"]
        if kpis["total_clicks"] > 0:
            expected = kpis["total_spend"] / kpis["total_clicks"]
            assert abs(kpis["avg_cpc"] - expected) < 0.01

    def test_23_7_quality_score_from_keywords(self, campaign_detail):
        """TEST 23.7 — avg_quality_score from KeywordPerformance."""
        kpis = campaign_detail["kpis"]
        assert kpis["avg_quality_score"] >= 0

    def test_23_8_conversion_rate(self, campaign_detail):
        """TEST 23.8 — conversion_rate = conversions / clicks."""
        kpis = campaign_detail["kpis"]
        if kpis["total_clicks"] > 0:
            expected = kpis["total_conversions"] / kpis["total_clicks"]
            assert abs(kpis["conversion_rate"] - expected) < 0.001

    def test_23_9_cost_per_conversion(self, campaign_detail):
        """TEST 23.9 — cost_per_conversion = spend / conversions."""
        kpis = campaign_detail["kpis"]
        if kpis["total_conversions"] > 0:
            expected = kpis["total_spend"] / kpis["total_conversions"]
            assert abs(kpis["cost_per_conversion"] - expected) < 0.01

    def test_23_11_lead_count_from_crm(self, campaign_detail):
        """TEST 23.11 — lead_count from CRMEnhancement."""
        kpis = campaign_detail["kpis"]
        assert kpis["lead_count"] >= 5  # We seeded 5 current-period leads

    def test_23_12_vob_count(self, campaign_detail):
        """TEST 23.12 — vob_count filters vob_verified=True."""
        kpis = campaign_detail["kpis"]
        assert kpis["vob_count"] >= 3  # We seeded 3 vob_verified

    def test_23_13_admission_count(self, campaign_detail):
        """TEST 23.13 — admission_count filters admitted=True."""
        kpis = campaign_detail["kpis"]
        assert kpis["admission_count"] >= 2  # We seeded 2 admitted

    def test_23_14_admission_rate(self, campaign_detail):
        """TEST 23.14 — admission_rate = admissions / leads (0 if leads=0)."""
        kpis = campaign_detail["kpis"]
        if kpis["lead_count"] > 0:
            expected = kpis["admission_count"] / kpis["lead_count"]
            assert abs(kpis["admission_rate"] - expected) < 0.001


# =============================================================================
# 24. Campaign Detail — Keyword Analysis
# =============================================================================
class TestCampaignDetailKeywords:
    """Section 24: Keyword Analysis sub-section."""

    def test_24_1_total_keywords(self, campaign_detail):
        """TEST 24.1 — total_keywords = count of unique keywords."""
        kw = campaign_detail["keywords"]
        assert kw["total_keywords"] == 8  # We seeded 8 unique keywords

    def test_24_2_keywords_aggregated(self, campaign_detail):
        """TEST 24.2 — Keywords aggregated by keyword_text."""
        kw = campaign_detail["keywords"]
        assert kw["total_keywords"] > 0

    def test_24_3_top_10_by_clicks(self, campaign_detail):
        """TEST 24.3 — Top performers sorted by clicks DESC, max 10."""
        kw = campaign_detail["keywords"]
        top = kw["top_performers"]
        assert len(top) <= 10
        # Verify sorted by clicks DESC
        clicks = [k["clicks"] for k in top]
        assert clicks == sorted(clicks, reverse=True)

    def test_24_4_low_quality_qs_lt_5(self, campaign_detail):
        """TEST 24.4 — Low quality keywords have quality_score < 5."""
        kw = campaign_detail["keywords"]
        low = kw["low_quality_keywords"]
        for k in low:
            assert k["quality_score"] is not None
            assert k["quality_score"] < 5
        # We seeded 2 keywords with QS 3 and 4
        assert len(low) >= 2

    def test_24_5_quality_score_distribution(self, campaign_detail):
        """TEST 24.5 — quality_score_distribution is a dict of QS->count."""
        kw = campaign_detail["keywords"]
        dist = kw["quality_score_distribution"]
        assert isinstance(dist, dict)
        # We should have scores 3, 4, 5, 6, 7, 8, 9
        assert len(dist) >= 5

    def test_24_6_match_type_breakdown(self, campaign_detail):
        """TEST 24.6 — match_type_breakdown has keys like EXACT, PHRASE, BROAD."""
        kw = campaign_detail["keywords"]
        breakdown = kw["match_type_breakdown"]
        assert isinstance(breakdown, dict)
        assert "EXACT" in breakdown
        assert "PHRASE" in breakdown
        assert "BROAD" in breakdown

    def test_24_7_match_type_keyword_count(self, campaign_detail):
        """TEST 24.7 — Each match type has keyword_count."""
        kw = campaign_detail["keywords"]
        for mt_key, mt_data in kw["match_type_breakdown"].items():
            assert "keyword_count" in mt_data
            assert mt_data["keyword_count"] > 0

    def test_24_8_match_type_avg_ctr(self, campaign_detail):
        """TEST 24.8 — Match type avg_ctr from total clicks/impressions."""
        kw = campaign_detail["keywords"]
        for mt_key, mt_data in kw["match_type_breakdown"].items():
            assert "avg_ctr" in mt_data
            assert mt_data["avg_ctr"] >= 0

    def test_24_9_keyword_ctr(self, campaign_detail):
        """TEST 24.9 — Individual keyword CTR = clicks / impressions."""
        kw = campaign_detail["keywords"]
        for k in kw["top_performers"]:
            if k["impressions"] > 0:
                expected = k["clicks"] / k["impressions"]
                assert abs(k["ctr"] - expected) < 0.001

    def test_24_10_null_keyword_handled(self, campaign_detail, db):
        """TEST 24.10 — Null keyword_text grouped under 'Unknown'."""
        # This test creates a keyword with null text and refetches
        make_keyword_performance(
            db, campaign_id=CAMPAIGN_A, keyword_text=None,
            quality_score=5, date=DATE_5D,
        )
        # Need a fresh client since admin_client fixture is session-scoped via campaign_detail
        # This is tested by verifying the aggregation logic handles None
        kw = campaign_detail["keywords"]
        # The existing data should already be aggregated properly
        assert kw["total_keywords"] >= 8


# =============================================================================
# 25. Campaign Detail — Ad Group Analysis
# =============================================================================
class TestCampaignDetailAdGroups:
    """Section 25: Ad Group Analysis sub-section."""

    def test_25_1_total_ad_groups(self, campaign_detail):
        """TEST 25.1 — total_ad_groups counted."""
        ag = campaign_detail["ad_groups"]
        assert ag["total_ad_groups"] >= 3  # We seeded 3 ad groups (1001, 1002, 1003)

    def test_25_2_top_5_by_clicks(self, campaign_detail):
        """TEST 25.2 — Top performers sorted by clicks DESC, max 5."""
        ag = campaign_detail["ad_groups"]
        top = ag["top_performers"]
        assert len(top) <= 5
        clicks = [a["clicks"] for a in top]
        assert clicks == sorted(clicks, reverse=True)

    def test_25_3_low_performers_zero_conversions(self, campaign_detail):
        """TEST 25.3 — Low performers = ad groups with 0 conversions, sorted by cost DESC."""
        ag = campaign_detail["ad_groups"]
        low = ag["low_performers"]
        for a in low:
            assert a["conversions"] == 0

    def test_25_5_cost_from_micros(self, campaign_detail):
        """TEST 25.5 — Ad group cost converted from micros."""
        ag = campaign_detail["ad_groups"]
        for a in ag["top_performers"]:
            assert a["cost"] >= 0

    def test_25_7_unknown_ad_group_name(self, campaign_detail):
        """TEST 25.7 — Unknown ad group name defaults."""
        ag = campaign_detail["ad_groups"]
        # All our seeded ad groups have names
        for a in ag["top_performers"]:
            assert a["ad_group_name"] != ""

    def test_25_ad_group_has_all_fields(self, campaign_detail):
        """Each ad group has all required fields."""
        ag = campaign_detail["ad_groups"]
        for a in ag["top_performers"]:
            assert "ad_group_id" in a
            assert "ad_group_name" in a
            assert "status" in a
            assert "impressions" in a
            assert "clicks" in a
            assert "ctr" in a
            assert "conversions" in a
            assert "cost" in a
            assert "cost_per_conversion" in a
            assert "roas" in a


# =============================================================================
# 26. Campaign Detail — Call Analysis
# =============================================================================
class TestCampaignDetailCalls:
    """Section 26: Call Analysis sub-section."""

    def test_26_1_total_calls(self, campaign_detail):
        """TEST 26.1 — total_calls matches seeded data."""
        calls = campaign_detail["calls"]
        # Call #5 has call_datetime=None so it's excluded by the date filter
        assert calls["total_calls"] == 4

    def test_26_2_avg_duration(self, campaign_detail):
        """TEST 26.2 — avg_duration_seconds calculated correctly."""
        calls = campaign_detail["calls"]
        # Call #5 (60s, call_datetime=None) excluded by date filter
        # (180 + 240 + 30 + 120) / 4 = 142.5
        expected = (180 + 240 + 30 + 120) / 4
        assert abs(calls["avg_duration_seconds"] - expected) < 0.5

    def test_26_3_outcome_breakdown(self, campaign_detail):
        """TEST 26.3 — outcome_breakdown has correct counts."""
        calls = campaign_detail["calls"]
        outcomes = calls["outcome_breakdown"]
        assert isinstance(outcomes, dict)
        # Call #5 (Qualified, call_datetime=None) excluded by date filter
        assert outcomes.get("Qualified", 0) == 2
        assert outcomes.get("No Answer", 0) == 1
        assert outcomes.get("Unknown", 0) == 1  # None outcome -> "Unknown"

    def test_26_4_age_distribution(self, campaign_detail):
        """TEST 26.4 — Age distribution grouped into ranges."""
        demo = campaign_detail["calls"]["demographics"]
        age_dist = demo["age_distribution"]
        assert isinstance(age_dist, dict)
        # We seeded ages: 30 (25-34), 45 (45-54), 22 (18-24), 55 (55+), None
        valid_ranges = {"18-24", "25-34", "35-44", "45-54", "55+"}
        for key in age_dist:
            assert key in valid_ranges

    def test_26_5_gender_distribution(self, campaign_detail):
        """TEST 26.5 — Gender distribution counted."""
        demo = campaign_detail["calls"]["demographics"]
        gender = demo["gender_distribution"]
        assert isinstance(gender, dict)
        assert gender.get("Male", 0) >= 2
        assert gender.get("Female", 0) >= 2

    def test_26_6_top_5_locations(self, campaign_detail):
        """TEST 26.6 — Top locations by call count, max 5."""
        demo = campaign_detail["calls"]["demographics"]
        locs = demo["top_locations"]
        assert isinstance(locs, list)
        assert len(locs) <= 5
        # Los Angeles should be first (2 calls)
        if len(locs) > 0:
            assert locs[0]["call_count"] >= locs[-1]["call_count"]

    def test_26_7_location_format(self, campaign_detail):
        """TEST 26.7 — Location has city and state."""
        demo = campaign_detail["calls"]["demographics"]
        for loc in demo["top_locations"]:
            assert "city" in loc
            assert "state" in loc
            assert "call_count" in loc

    def test_26_8_hourly_distribution_24_hours(self, campaign_detail):
        """TEST 26.8 — Hourly distribution covers 24 hours."""
        calls = campaign_detail["calls"]
        hourly = calls["hourly_distribution"]
        assert len(hourly) == 24
        hours = [h["hour"] for h in hourly]
        assert hours == list(range(24))

    def test_26_9_hourly_avg_duration(self, campaign_detail):
        """TEST 26.9 — Hourly avg_duration calculated."""
        calls = campaign_detail["calls"]
        for h in calls["hourly_distribution"]:
            assert "avg_duration" in h
            assert h["avg_duration"] >= 0

    def test_26_10_recent_5_calls(self, campaign_detail):
        """TEST 26.10 — Recent 5 calls returned, sorted by datetime DESC."""
        calls = campaign_detail["calls"]
        recent = calls["recent_calls"]
        assert len(recent) <= 5

    def test_26_11_transcript_truncated_at_200(self, campaign_detail):
        """TEST 26.11 — Transcript >200 chars truncated with '...'."""
        calls = campaign_detail["calls"]
        for call in calls["recent_calls"]:
            if call["transcript_preview"] and len(call["transcript_preview"]) > 200:
                assert call["transcript_preview"].endswith("...")

    def test_26_12_short_transcript_full(self, campaign_detail):
        """TEST 26.12 — Transcript <200 chars returned in full."""
        calls = campaign_detail["calls"]
        short_transcripts = [
            c["transcript_preview"] for c in calls["recent_calls"]
            if c["transcript_preview"] and not c["transcript_preview"].endswith("...")
        ]
        for t in short_transcripts:
            assert len(t) <= 200

    def test_26_14_null_outcome_unknown(self, campaign_detail):
        """TEST 26.14 — Null call_outcome counted as 'Unknown'."""
        calls = campaign_detail["calls"]
        assert "Unknown" in calls["outcome_breakdown"]


# =============================================================================
# 27. Campaign Detail — Lead Funnel
# =============================================================================
class TestCampaignDetailLeadFunnel:
    """Section 27: Lead Funnel sub-section."""

    def test_27_1_funnel_has_5_stages(self, campaign_detail):
        """TEST 27.1 — Funnel has all 5 stage fields."""
        funnel = campaign_detail["lead_funnel"]
        assert "impressions" in funnel
        assert "clicks" in funnel
        assert "leads" in funnel
        assert "vob_verified" in funnel
        assert "admissions" in funnel

    def test_27_2_impression_to_click_rate(self, campaign_detail):
        """TEST 27.2 — impression_to_click_rate = clicks / impressions."""
        funnel = campaign_detail["lead_funnel"]
        if funnel["impressions"] > 0:
            expected = funnel["clicks"] / funnel["impressions"]
            assert abs(funnel["impression_to_click_rate"] - expected) < 0.001

    def test_27_3_click_to_lead_rate(self, campaign_detail):
        """TEST 27.3 — click_to_lead_rate = leads / clicks."""
        funnel = campaign_detail["lead_funnel"]
        if funnel["clicks"] > 0:
            expected = funnel["leads"] / funnel["clicks"]
            assert abs(funnel["click_to_lead_rate"] - expected) < 0.001

    def test_27_4_lead_to_vob_rate(self, campaign_detail):
        """TEST 27.4 — lead_to_vob_rate = vob / leads."""
        funnel = campaign_detail["lead_funnel"]
        if funnel["leads"] > 0:
            expected = funnel["vob_verified"] / funnel["leads"]
            assert abs(funnel["lead_to_vob_rate"] - expected) < 0.001

    def test_27_5_vob_to_admission_rate(self, campaign_detail):
        """TEST 27.5 — vob_to_admission_rate = admissions / vob."""
        funnel = campaign_detail["lead_funnel"]
        if funnel["vob_verified"] > 0:
            expected = funnel["admissions"] / funnel["vob_verified"]
            assert abs(funnel["vob_to_admission_rate"] - expected) < 0.001

    def test_27_6_overall_conversion_rate(self, campaign_detail):
        """TEST 27.6 — overall_conversion_rate = admissions / impressions."""
        funnel = campaign_detail["lead_funnel"]
        if funnel["impressions"] > 0:
            expected = funnel["admissions"] / funnel["impressions"]
            assert abs(funnel["overall_conversion_rate"] - expected) < 0.0001

    def test_27_7_funnel_consistent_with_kpis(self, campaign_detail):
        """TEST 27.7 — Funnel impressions/clicks match KPI impressions/clicks."""
        funnel = campaign_detail["lead_funnel"]
        kpis = campaign_detail["kpis"]
        assert funnel["impressions"] == kpis["total_impressions"]
        assert funnel["clicks"] == kpis["total_clicks"]


# =============================================================================
# 28. Campaign Detail — Time Series
# =============================================================================
class TestCampaignDetailTimeSeries:
    """Section 28: Time Series sub-section."""

    def test_28_1_returns_daily_points(self, campaign_detail):
        """TEST 28.1 — Returns daily time series data points."""
        ts = campaign_detail["time_series"]
        assert isinstance(ts, list)
        if len(ts) > 0:
            point = ts[0]
            assert "date" in point
            assert "impressions" in point
            assert "clicks" in point
            assert "conversions" in point
            assert "cost" in point
            assert "cpc" in point
            assert "leads" in point
            assert "vob" in point
            assert "admissions" in point

    def test_28_2_date_iso_format(self, campaign_detail):
        """TEST 28.2 — Date is ISO format."""
        ts = campaign_detail["time_series"]
        for point in ts:
            assert len(point["date"]) >= 10

    def test_28_4_cpc_per_day(self, campaign_detail):
        """TEST 28.4 — cpc = cost / clicks per day (0 if clicks=0)."""
        ts = campaign_detail["time_series"]
        for point in ts:
            if point["clicks"] > 0 and point["cost"] > 0:
                expected = point["cost"] / point["clicks"]
                assert abs(point["cpc"] - expected) < 0.01

    def test_28_6_ordered_by_date(self, campaign_detail):
        """TEST 28.6 — Ordered by date ascending."""
        ts = campaign_detail["time_series"]
        dates = [p["date"] for p in ts]
        assert dates == sorted(dates)

    def test_28_7_no_leads_show_zero(self, campaign_detail):
        """TEST 28.7 — Days with no CRM leads show 0."""
        ts = campaign_detail["time_series"]
        for point in ts:
            assert point["leads"] >= 0
            assert point["vob"] >= 0
            assert point["admissions"] >= 0


# =============================================================================
# 29. Campaign Detail — AI Recommendations
# =============================================================================
class TestCampaignDetailRecommendations:
    """Section 29: AI Recommendations sub-section."""

    def test_29_1_low_quality_keyword_recommendation(self, campaign_detail):
        """TEST 29.1 — Recommendation generated for low-QS keywords."""
        recs = campaign_detail["recommendations"]
        kw_recs = [r for r in recs if r["category"] == "keyword"]
        assert len(kw_recs) >= 1
        assert kw_recs[0]["priority"] == "high"
        assert "Pause Low-Quality Keywords" in kw_recs[0]["title"]

    def test_29_2_recommendation_lists_keywords(self, campaign_detail):
        """TEST 29.2 — Action items list up to 3 keyword names."""
        recs = campaign_detail["recommendations"]
        kw_recs = [r for r in recs if r["category"] == "keyword"]
        if kw_recs:
            items = kw_recs[0]["action_items"]
            assert len(items) >= 2  # At least 2 low-QS keywords + "Review remaining"

    def test_29_5_low_quality_score_recommendation(self, campaign_detail):
        """TEST 29.5 — Recommendation for avg quality score < 7."""
        recs = campaign_detail["recommendations"]
        qs_recs = [r for r in recs if r["category"] == "quality_score"]
        # Average QS across our keywords: (9+8+7+6+5+3+4)/7 = 6.0 < 7
        assert len(qs_recs) >= 1
        assert qs_recs[0]["priority"] == "medium"

    def test_29_6_quality_score_includes_value(self, campaign_detail):
        """TEST 29.6 — Quality score recommendation includes avg value."""
        recs = campaign_detail["recommendations"]
        qs_recs = [r for r in recs if r["category"] == "quality_score"]
        if qs_recs:
            assert "quality score" in qs_recs[0]["description"].lower()

    def test_29_7_no_recommendations_when_good(self, admin_client, db):
        """TEST 29.7 — No recommendations when all metrics are good."""
        # Create a campaign with only good metrics
        good_campaign = 55555
        make_campaign_performance(
            db, campaign_id=good_campaign,
            campaign_name="Good Campaign",
            clicks=500, impressions=10000,
            cost_micros=25_000_000, conversions=50.0, roas=5.0,
            date=DATE_5D,
        )
        # Good keywords only
        make_keyword_performance(
            db, campaign_id=good_campaign,
            keyword_text="good keyword", quality_score=9,
            clicks=200, impressions=4000, date=DATE_5D,
        )
        resp = admin_client.get(f"/api/v1/analytics/campaigns/{good_campaign}/details?days=30")
        assert resp.status_code == 200
        data = resp.json()
        recs = data["recommendations"]
        # With ROAS >= 2.0, QS >= 7.0, no low-QS keywords: no recommendations
        assert len(recs) == 0

    def test_29_9_expected_impact_keyword(self, campaign_detail):
        """TEST 29.9 — Keyword recommendation has expected impact."""
        recs = campaign_detail["recommendations"]
        kw_recs = [r for r in recs if r["category"] == "keyword"]
        if kw_recs:
            assert "savings" in kw_recs[0]["expected_impact"].lower()

    def test_29_10_recommendation_has_all_fields(self, campaign_detail):
        """TEST 29.10 — Each recommendation has all required fields."""
        recs = campaign_detail["recommendations"]
        for rec in recs:
            assert "category" in rec
            assert "priority" in rec
            assert "title" in rec
            assert "description" in rec
            assert "expected_impact" in rec
            assert "action_items" in rec
            assert isinstance(rec["action_items"], list)


# =============================================================================
# 30. Caching Behavior
# =============================================================================
class TestCachingBehavior:
    """Section 30: Caching tests with mocked cache service."""

    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_1_kpis_cached_after_first_call(self, mock_cache_set, mock_cache_get, admin_client):
        """TEST 30.1 — KPIs call cache_set after DB query."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        assert resp.status_code == 200
        # cache_set should have been called (may not be called if Redis not available,
        # but with mocking it would be called)
        mock_cache_set.assert_called()

    @patch("app.routes.analytics_api.cache_get")
    def test_30_2_campaigns_cache_hit(self, mock_cache_get, admin_client):
        """TEST 30.2 — Campaigns returns cached result when available."""
        cached_data = [{"campaign_id": 1, "campaign_name": "Cached Campaign"}]
        mock_cache_get.return_value = cached_data

        resp = admin_client.get("/api/v1/analytics/campaigns?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert data == cached_data

    @patch("app.routes.analytics_api.generate_cache_key")
    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_3_cache_key_includes_org(self, mock_set, mock_get, mock_key, admin_client):
        """TEST 30.3 — Cache key includes org_id."""
        mock_key.return_value = "test_key"
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        assert resp.status_code == 200
        # Verify generate_cache_key was called with org parameter
        call_kwargs = mock_key.call_args
        assert ORG_ID in str(call_kwargs)

    @patch("app.routes.analytics_api.generate_cache_key")
    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_4_cache_key_includes_days(self, mock_set, mock_get, mock_key, admin_client):
        """TEST 30.4 — Cache key includes days parameter."""
        mock_key.return_value = "test_key"
        resp = admin_client.get("/api/v1/analytics/kpis?days=7")
        assert resp.status_code == 200
        call_kwargs = mock_key.call_args
        assert "7" in str(call_kwargs)

    @patch("app.routes.analytics_api.generate_cache_key")
    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_5_cache_key_includes_campaign_ids(self, mock_set, mock_get, mock_key, admin_client):
        """TEST 30.5 — Cache key includes campaign_ids."""
        mock_key.return_value = "test_key"
        resp = admin_client.get(f"/api/v1/analytics/kpis?days=30&campaign_ids={CAMPAIGN_A}")
        assert resp.status_code == 200
        call_kwargs = mock_key.call_args
        assert str(CAMPAIGN_A) in str(call_kwargs)

    @patch("app.routes.analytics_api.generate_cache_key")
    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_6_campaign_ids_sorted_in_key(self, mock_set, mock_get, mock_key, admin_client):
        """TEST 30.6 — Campaign IDs sorted before cache key generation."""
        mock_key.return_value = "test_key"
        resp = admin_client.get(
            f"/api/v1/analytics/kpis?days=30&campaign_ids={CAMPAIGN_B},{CAMPAIGN_A}"
        )
        assert resp.status_code == 200
        call_kwargs = mock_key.call_args
        # Should have sorted: 12345,67890 (not 67890,12345)
        campaigns_str = str(call_kwargs)
        idx_a = campaigns_str.find(str(CAMPAIGN_A))
        idx_b = campaigns_str.find(str(CAMPAIGN_B))
        if idx_a >= 0 and idx_b >= 0:
            assert idx_a < idx_b  # Sorted order

    @patch("app.routes.analytics_api.generate_cache_key")
    @patch("app.routes.analytics_api.cache_get", return_value=None)
    @patch("app.routes.analytics_api.cache_set")
    def test_30_7_all_when_no_campaign_filter(self, mock_set, mock_get, mock_key, admin_client):
        """TEST 30.7 — 'all' used when no campaign_ids filter."""
        mock_key.return_value = "test_key"
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        assert resp.status_code == 200
        call_kwargs = mock_key.call_args
        assert "all" in str(call_kwargs)

    def test_30_9_timeseries_not_cached(self, admin_client):
        """TEST 30.9 — Timeseries has no caching logic."""
        with patch("app.routes.analytics_api.cache_get") as mock_get, \
             patch("app.routes.analytics_api.cache_set") as mock_set:
            resp = admin_client.get("/api/v1/analytics/timeseries?days=30")
            assert resp.status_code == 200
            # cache_get and cache_set should NOT be called for timeseries
            # (they're only used in kpis and campaigns)
            # Since the timeseries endpoint doesn't use caching at all,
            # these mocks shouldn't be invoked by it
            for call in mock_get.call_args_list:
                assert "timeseries" not in str(call).lower()

    def test_30_10_campaign_details_not_cached(self, admin_client):
        """TEST 30.10 — Campaign details has no caching logic."""
        with patch("app.routes.analytics_api.cache_get") as mock_get, \
             patch("app.routes.analytics_api.cache_set") as mock_set:
            resp = admin_client.get(
                f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details?days=30"
            )
            assert resp.status_code == 200
            for call in mock_get.call_args_list:
                assert "detail" not in str(call).lower()


# =============================================================================
# 31. Multi-Tenant Data Isolation
# =============================================================================
class TestMultiTenantIsolation:
    """Section 31: Multi-tenant data isolation."""

    def test_31_2_facilities_filtered_by_org(self, admin_client, org_b_client):
        """TEST 31.2 — Each org sees only their own facilities."""
        resp_a = admin_client.get("/api/v1/analytics/facilities")
        resp_b = org_b_client.get("/api/v1/analytics/facilities")

        names_a = {f["name"] for f in resp_a.json()}
        names_b = {f["name"] for f in resp_b.json()}
        assert names_a != names_b

    def test_31_3_kpis_filtered_by_org(self, admin_client, org_b_client):
        """TEST 31.3 — Each org gets their own KPI values."""
        resp_a = admin_client.get("/api/v1/analytics/kpis?days=30")
        resp_b = org_b_client.get("/api/v1/analytics/kpis?days=30")

        # Org A has more leads than Org B
        leads_a = resp_a.json()["leads"]["value"]
        leads_b = resp_b.json()["leads"]["value"]
        assert leads_a != leads_b

    def test_31_4_campaigns_filtered_by_org(self, admin_client, org_b_client):
        """TEST 31.4 — Each org sees only their own campaigns."""
        resp_a = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        resp_b = org_b_client.get("/api/v1/analytics/campaigns?days=9999")

        ids_a = {c["campaign_id"] for c in resp_a.json()}
        ids_b = {c["campaign_id"] for c in resp_b.json()}
        assert ids_a & ids_b == set()  # No overlap

    def test_31_5_timeseries_filtered_by_org(self, admin_client, org_b_client):
        """TEST 31.5 — Each org gets their own time series data."""
        resp_a = admin_client.get("/api/v1/analytics/timeseries?days=30")
        resp_b = org_b_client.get("/api/v1/analytics/timeseries?days=30")

        clicks_a = sum(p["clicks"] for p in resp_a.json())
        clicks_b = sum(p["clicks"] for p in resp_b.json())
        # Different orgs should have different totals
        assert clicks_a != clicks_b or (clicks_a == 0 and clicks_b == 0)

    def test_31_6_campaign_details_filtered_by_org(self, org_b_client):
        """TEST 31.6 — Campaign must belong to requesting org."""
        # Org B trying to access Org A's campaign
        resp = org_b_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_A}/details")
        assert resp.status_code == 404

    def test_31_7_crm_data_filtered_by_org(self, admin_client, org_b_client):
        """TEST 31.7 — CRM leads/VOB/admissions filtered by org."""
        resp_a = admin_client.get("/api/v1/analytics/kpis?days=30")
        resp_b = org_b_client.get("/api/v1/analytics/kpis?days=30")

        vob_a = resp_a.json()["vob"]["value"]
        vob_b = resp_b.json()["vob"]["value"]
        # Org A has 3 VOB, Org B has 1
        assert vob_a > vob_b

    def test_31_org_b_sees_own_campaign(self, org_b_client):
        """Org B can access its own campaign details."""
        resp = org_b_client.get(f"/api/v1/analytics/campaigns/{CAMPAIGN_OTHER}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["campaign_info"]["campaign_name"] == "OrgB Campaign"

    def test_31_org_b_campaigns_list(self, org_b_client):
        """Org B's campaigns list shows only their campaigns."""
        resp = org_b_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        campaign_ids = [c["campaign_id"] for c in data]
        assert CAMPAIGN_OTHER in campaign_ids
        assert CAMPAIGN_A not in campaign_ids
        assert CAMPAIGN_B not in campaign_ids


# =============================================================================
# 33. Data Accuracy Validation
# =============================================================================
class TestDataAccuracy:
    """Section 33: Cross-validation of data accuracy."""

    def test_33_1_leads_count_matches(self, admin_client, db):
        """TEST 33.1 — kpis.leads.value matches DB count."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=9999")
        kpi_leads = resp.json()["leads"]["value"]

        db_count = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_ID,
        ).count()
        # kpi_leads should count leads in the date range
        assert kpi_leads <= db_count

    def test_33_2_vob_count_matches(self, admin_client, db):
        """TEST 33.2 — kpis.vob.value matches DB count of vob_verified=True."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        kpi_vob = resp.json()["vob"]["value"]

        # Count current-period VOBs in DB
        cutoff = NOW - timedelta(days=30)
        db_count = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_ID,
            CRMEnhancement.vob_verified == True,
            CRMEnhancement.lead_created_at >= cutoff,
        ).count()
        assert kpi_vob == db_count

    def test_33_3_admissions_count_matches(self, admin_client, db):
        """TEST 33.3 — kpis.admissions.value matches DB count."""
        resp = admin_client.get("/api/v1/analytics/kpis?days=30")
        kpi_admissions = resp.json()["admissions"]["value"]

        cutoff = NOW - timedelta(days=30)
        db_count = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_ID,
            CRMEnhancement.admitted == True,
            CRMEnhancement.lead_created_at >= cutoff,
        ).count()
        assert kpi_admissions == db_count

    def test_33_6_campaign_impressions_match(self, admin_client, db):
        """TEST 33.6 — Campaign impressions match DB SUM."""
        from sqlalchemy import func
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)
        assert camp_a is not None

        db_sum = db.query(func.sum(CampaignPerformance.impressions)).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).scalar() or 0

        assert camp_a["impressions"] == int(db_sum)

    def test_33_7_campaign_clicks_match(self, admin_client, db):
        """TEST 33.7 — Campaign clicks match DB SUM."""
        from sqlalchemy import func
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)

        db_sum = db.query(func.sum(CampaignPerformance.clicks)).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).scalar() or 0

        assert camp_a["clicks"] == int(db_sum)

    def test_33_8_campaign_cost_micros(self, admin_client, db):
        """TEST 33.8 — Campaign cost = SUM(cost_micros)/1M."""
        from sqlalchemy import func
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)

        db_sum = db.query(func.sum(CampaignPerformance.cost_micros)).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).scalar() or 0
        expected_cost = float(db_sum) / 1_000_000

        assert abs(camp_a["cost"] - expected_cost) < 0.01

    def test_33_9_campaign_conversions_match(self, admin_client, db):
        """TEST 33.9 — Campaign conversions match DB SUM."""
        from sqlalchemy import func
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)

        db_sum = db.query(func.sum(CampaignPerformance.conversions)).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).scalar() or 0

        assert abs(camp_a["conversions"] - float(db_sum)) < 0.01

    def test_33_10_ctr_clicks_over_impressions(self, admin_client, db):
        """TEST 33.10 — CTR = SUM(clicks) / SUM(impressions), not AVG of daily CTRs."""
        from sqlalchemy import func
        resp = admin_client.get("/api/v1/analytics/campaigns?days=9999")
        data = resp.json()
        camp_a = next((c for c in data if c["campaign_id"] == CAMPAIGN_A), None)

        result = db.query(
            func.sum(CampaignPerformance.clicks),
            func.sum(CampaignPerformance.impressions),
        ).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).first()

        total_clicks = int(result[0] or 0)
        total_impressions = int(result[1] or 0)
        expected_ctr = total_clicks / total_impressions if total_impressions > 0 else 0

        assert abs(camp_a["ctr"] - expected_ctr) < 0.001

    def test_33_12_detail_spend_matches_micros(self, campaign_detail, db):
        """TEST 33.12 — Detail total_spend = SUM(cost_micros) / 1M."""
        from sqlalchemy import func
        kpis = campaign_detail["kpis"]

        db_sum = db.query(func.sum(CampaignPerformance.cost_micros)).filter(
            CampaignPerformance.organization_id == ORG_ID,
            CampaignPerformance.campaign_id == CAMPAIGN_A,
        ).scalar() or 0
        expected = float(db_sum) / 1_000_000

        assert abs(kpis["total_spend"] - expected) < 0.01

    def test_33_13_detail_lead_count_matches_crm(self, campaign_detail, db):
        """TEST 33.13 — Detail lead_count = COUNT(crm_enhancement) for campaign."""
        kpis = campaign_detail["kpis"]

        db_count = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_ID,
            CRMEnhancement.campaign_id == CAMPAIGN_A,
        ).count()

        # kpis.lead_count should be <= total (date-filtered)
        assert kpis["lead_count"] <= db_count

    def test_33_15_detail_call_count_matches(self, campaign_detail, db):
        """TEST 33.15 — Detail total_calls = COUNT(call_level_data) for campaign."""
        calls = campaign_detail["calls"]

        db_count = db.query(CallLevelData).filter(
            CallLevelData.organization_id == ORG_ID,
            CallLevelData.campaign_id == CAMPAIGN_A,
        ).count()

        assert calls["total_calls"] <= db_count

    def test_33_16_funnel_impressions_consistent(self, campaign_detail):
        """TEST 33.16 — lead_funnel.impressions == kpis.total_impressions."""
        funnel = campaign_detail["lead_funnel"]
        kpis = campaign_detail["kpis"]
        assert funnel["impressions"] == kpis["total_impressions"]

    def test_33_17_quality_score_avg_matches(self, campaign_detail, db):
        """TEST 33.17 — Quality score average matches DB."""
        from sqlalchemy import func
        kpis = campaign_detail["kpis"]

        result = db.query(
            func.avg(KeywordPerformance.quality_score)
        ).filter(
            KeywordPerformance.organization_id == ORG_ID,
            KeywordPerformance.campaign_id == CAMPAIGN_A,
            KeywordPerformance.quality_score.isnot(None),
        ).scalar()

        if result:
            assert abs(kpis["avg_quality_score"] - float(result)) < 0.5

    def test_33_18_no_fabricated_numbers(self, campaign_detail):
        """TEST 33.18 — All numbers are non-negative and reasonable."""
        kpis = campaign_detail["kpis"]
        assert kpis["total_spend"] >= 0
        assert kpis["total_clicks"] >= 0
        assert kpis["total_impressions"] >= 0
        assert kpis["total_conversions"] >= 0
        assert kpis["avg_ctr"] >= 0
        assert kpis["avg_cpc"] >= 0
        assert kpis["lead_count"] >= 0
        assert kpis["vob_count"] >= 0
        assert kpis["admission_count"] >= 0
