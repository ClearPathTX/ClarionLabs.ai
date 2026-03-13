"""
Test Suite: Meta Ads API Endpoints (meta_api.py)
Tests from MetaAdsTest1.md - Sections 1-8, 33, 35

Covers:
  1.x  Module load & config
  3.x  KPI endpoints
  4.x  Funnel endpoint
  5.x  Campaign list
  6.x  Top ads / efficiency
  7.x  Demographics
  8.x  Creative / landing page
  33.x Database model integrity
  35.x Error handling & edge cases
"""
import os

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-meta-ads-tests-minimum-32-chars!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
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

from sqlalchemy import BigInteger, Date, DateTime
from sqlalchemy.sql.expression import Cast

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# SQLite CAST(col AS DATE) problem:
#   SQLAlchemy's Cython str_to_date processor receives a datetime object
#   (already converted by the DateTime adapter) instead of a string, causing
#   "fromisoformat: argument must be str". The Cython extension bypasses
#   any Python-level result_processor monkey-patches.
#
#   Fix: Rewrite CAST(x AS DATE) → DATE(x) in SQLite.  SQLite's built-in
#   DATE() function returns a "YYYY-MM-DD" string which str_to_date handles.
@compiles(Cast, "sqlite")
def _compile_cast_date_sqlite(element, compiler, **kw):
    if isinstance(element.type, Date) and not isinstance(element.type, DateTime):
        inner = compiler.process(element.clause, **kw)
        return f"DATE({inner})"
    return compiler.visit_cast(element, **kw)

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    OrganizationMetaAdsAccount, MetaAdsCampaign, MetaAdsAdSet, MetaAdsAd,
    MetaAdsCreative, MetaAdsImage, MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics,
)
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.meta_api import router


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

ORG_A_ID = "org-a-0000-0000-000000000001"
ORG_B_ID = "org-b-0000-0000-000000000002"
ACCOUNT_ID = "act_123456789"


# =============================================================================
# Database fixtures
# =============================================================================
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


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
        email=email, hashed_password="fakehash", full_name=full_name or email.split("@")[0],
        role=role, is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int, role: str = "admin"):
    mem = OrganizationMember(id=str(uuid.uuid4()), organization_id=org_id, user_id=user_id, role=role, status="active")
    db.add(mem)
    db.commit()
    return mem


def make_account(db: Session, org_id: str, account_id: str = ACCOUNT_ID, name: str = "Test Account"):
    import uuid as _uuid
    acct = OrganizationMetaAdsAccount(
        id=str(_uuid.uuid4()), account_id=account_id, organization_id=org_id,
        account_name=name, is_active=True,
    )
    db.add(acct)
    db.commit()
    return acct


def make_campaign(db: Session, org_id: str, account_id: str = ACCOUNT_ID,
                  campaign_id: str = None, name: str = "Test Campaign",
                  status: str = "ACTIVE", objective: str = "LEAD_GENERATION"):
    cid = campaign_id or f"camp_{uuid.uuid4().hex[:8]}"
    camp = MetaAdsCampaign(
        campaign_id=cid, organization_id=org_id, account_id=account_id,
        name=name, status=status, objective=objective,
    )
    db.add(camp)
    db.commit()
    return camp


def make_ad(db: Session, org_id: str, account_id: str = ACCOUNT_ID,
            campaign_id: str = None, ad_id: str = None, name: str = "Test Ad",
            status: str = "ACTIVE"):
    aid = ad_id or f"ad_{uuid.uuid4().hex[:8]}"
    ad = MetaAdsAd(
        ad_id=aid, organization_id=org_id, account_id=account_id,
        campaign_id=campaign_id or "camp_default", name=name, status=status,
        effective_status=status,
    )
    db.add(ad)
    db.commit()
    return ad


def make_insight(db: Session, org_id: str, account_id: str = ACCOUNT_ID,
                 campaign_id: str = None, ad_id: str = None,
                 date_val: datetime = None, spend: float = 100.0,
                 impressions: int = 1000, clicks: int = 50,
                 reach: int = 800, actions: list = None):
    # Use datetime.now() to match route code's get_date_range (not utcnow)
    insight = MetaAdsInsightsDaily(
        organization_id=org_id, account_id=account_id,
        campaign_id=campaign_id or "camp_default",
        ad_id=ad_id,
        date=(date_val or datetime.now() - timedelta(hours=1)),
        spend=spend, impressions=impressions, clicks=clicks,
        reach=reach, frequency=1.25,
        actions=json.dumps(actions) if actions else None,
    )
    db.add(insight)
    db.commit()
    return insight


def make_demographic(db: Session, org_id: str, account_id: str = ACCOUNT_ID,
                     campaign_id: str = None, age: str = "25-34",
                     gender: str = "male", spend: float = 50.0,
                     impressions: int = 500, clicks: int = 25,
                     date_val: datetime = None):
    # Use datetime.now() to match route code's get_date_range (not utcnow)
    demo = MetaAdsInsightsDemographics(
        organization_id=org_id, account_id=account_id,
        campaign_id=campaign_id or "camp_default",
        age=age, gender=gender,
        date=(date_val or datetime.now() - timedelta(hours=1)),
        spend=spend, impressions=impressions, clicks=clicks, reach=400,
    )
    db.add(demo)
    db.commit()
    return demo


# =============================================================================
# FastAPI test app with dependency overrides
# =============================================================================
@pytest.fixture
def seed(db):
    make_org(db, ORG_A_ID, "Org A")
    make_org(db, ORG_B_ID, "Org B")

    admin = make_user(db, "admin@test.com", role="admin", full_name="Admin User")
    rep = make_user(db, "rep@test.com", role="rep", full_name="Rep User")
    other = make_user(db, "other@test.com", role="admin", full_name="Other Org User")
    media_gen = make_user(db, "media@test.com", role="media_generator", full_name="Media User")

    make_membership(db, ORG_A_ID, admin.id, role="admin")
    make_membership(db, ORG_A_ID, rep.id, role="member")
    make_membership(db, ORG_A_ID, media_gen.id, role="member")
    make_membership(db, ORG_B_ID, other.id, role="admin")

    class S:
        pass
    s = S()
    s.admin = admin
    s.rep = rep
    s.other = other
    s.media_gen = media_gen
    return s


def _build_app(current_user, org_id: str = ORG_A_ID):
    app = FastAPI()
    app.include_router(router)

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def override_current_user():
        return current_user

    def override_tenant():
        return TenantContext(
            organization=MagicMock(id=org_id), membership=MagicMock(),
            user=current_user, org_id=org_id, is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


@pytest.fixture
def admin_client(seed):
    app = _build_app(seed.admin)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def other_client(seed):
    """Client for other org — should never see Org A data."""
    app = _build_app(seed.other, org_id=ORG_B_ID)
    with TestClient(app) as c:
        yield c


# ===========================================================================
# 1.x Module Load & Config
# ===========================================================================
class TestModuleLoad:

    def test_1_1_meta_router_registered(self):
        """Meta API router exists and has endpoints."""
        assert router is not None
        assert len(router.routes) > 0

    def test_1_2_prefix_is_meta(self):
        """Router prefix is /meta."""
        assert router.prefix == "/meta"

    def test_1_4_accounts_endpoint_exists(self, admin_client):
        """GET /meta/accounts is reachable (not 404)."""
        resp = admin_client.get("/meta/accounts")
        assert resp.status_code != 404

    def test_1_5_kpis_endpoint_exists(self, admin_client):
        """GET /meta/kpis is reachable (not 404)."""
        resp = admin_client.get("/meta/kpis")
        assert resp.status_code != 404


# ===========================================================================
# 3.x KPI Endpoints
# ===========================================================================
class TestKPIs:

    def test_3_1_returns_all_kpi_fields(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=200, impressions=5000, clicks=100, reach=4000,
                     actions=[{"action_type": "lead", "value": "5"}])
        resp = admin_client.get("/meta/kpis?days=30")
        assert resp.status_code == 200
        data = resp.json()
        for field in ("spend", "leads", "cpl", "impressions", "clicks", "ctr", "reach", "frequency"):
            assert field in data, f"Missing KPI field: {field}"

    def test_3_2_kpi_value_delta_trend(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=100, impressions=1000, clicks=50,
                     actions=[{"action_type": "lead", "value": "3"}])
        data = admin_client.get("/meta/kpis?days=30").json()
        assert "value" in data["spend"]
        assert "delta" in data["spend"]
        assert "trend" in data["spend"]

    def test_3_3_days_parameter(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        now = datetime.utcnow()
        make_insight(db, ORG_A_ID, date_val=now - timedelta(days=5), spend=100)
        make_insight(db, ORG_A_ID, date_val=now - timedelta(days=20), spend=200)
        data7 = admin_client.get("/meta/kpis?days=7").json()
        data30 = admin_client.get("/meta/kpis?days=30").json()
        assert data30["spend"]["value"] >= data7["spend"]["value"]

    def test_3_5_zero_leads_cpl_not_infinity(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=500, impressions=1000, clicks=50, actions=[])
        data = admin_client.get("/meta/kpis?days=30").json()
        cpl_val = data["cpl"]["value"]
        assert cpl_val == 0 or cpl_val is None or cpl_val == float('inf') is False

    def test_3_6_zero_impressions_ctr_not_infinity(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=0, impressions=0, clicks=0)
        data = admin_client.get("/meta/kpis?days=30").json()
        assert data["ctr"]["value"] == 0

    def test_3_7_empty_account_returns_zeros(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/kpis?days=30").json()
        assert data["spend"]["value"] == 0
        assert data["leads"]["value"] == 0

    def test_3_8_org_isolation(self, admin_client, other_client, db, seed):
        make_account(db, ORG_A_ID)
        make_account(db, ORG_B_ID, account_id="act_other")
        make_insight(db, ORG_A_ID, spend=500)
        make_insight(db, ORG_B_ID, account_id="act_other", spend=999)
        data_a = admin_client.get("/meta/kpis?days=30").json()
        data_b = other_client.get("/meta/kpis?days=30").json()
        assert data_a["spend"]["value"] == 500
        assert data_b["spend"]["value"] == 999


# ===========================================================================
# 4.x Funnel Endpoint
# ===========================================================================
class TestFunnel:

    def test_4_1_funnel_fields(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, impressions=10000, clicks=500,
                     actions=[{"action_type": "lead", "value": "10"}])
        resp = admin_client.get("/meta/funnel?days=30")
        assert resp.status_code == 200
        data = resp.json()
        for field in ("impressions", "clicks", "leads"):
            assert field in data

    def test_4_2_funnel_empty(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/funnel?days=30").json()
        assert data["impressions"] == 0
        assert data["clicks"] == 0
        assert data["leads"] == 0


# ===========================================================================
# 5.x Campaigns List
# ===========================================================================
class TestCampaigns:

    def test_5_1_returns_campaigns(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        camp = make_campaign(db, ORG_A_ID, campaign_id="camp_001", name="Lead Gen Alpha")
        make_insight(db, ORG_A_ID, campaign_id="camp_001", spend=100,
                     actions=[{"action_type": "lead", "value": "5"}])
        resp = admin_client.get("/meta/campaigns?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["campaign_name"] == "Lead Gen Alpha"

    def test_5_2_campaign_fields(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_campaign(db, ORG_A_ID, campaign_id="camp_002")
        make_insight(db, ORG_A_ID, campaign_id="camp_002", spend=200)
        data = admin_client.get("/meta/campaigns?days=30").json()
        camp = data[0]
        for field in ("campaign_id", "campaign_name", "status", "spend", "impressions",
                      "clicks", "leads", "cpl", "ctr"):
            assert field in camp, f"Missing field: {field}"

    def test_5_3_campaigns_scoped_to_org(self, admin_client, other_client, db, seed):
        make_account(db, ORG_A_ID)
        make_account(db, ORG_B_ID, account_id="act_other")
        make_campaign(db, ORG_A_ID, campaign_id="camp_a")
        make_campaign(db, ORG_B_ID, account_id="act_other", campaign_id="camp_b")
        make_insight(db, ORG_A_ID, campaign_id="camp_a", spend=100)
        make_insight(db, ORG_B_ID, account_id="act_other", campaign_id="camp_b", spend=200)
        data_a = admin_client.get("/meta/campaigns?days=30").json()
        data_b = other_client.get("/meta/campaigns?days=30").json()
        ids_a = [c["campaign_id"] for c in data_a]
        ids_b = [c["campaign_id"] for c in data_b]
        assert "camp_a" in ids_a
        assert "camp_b" not in ids_a
        assert "camp_b" in ids_b
        assert "camp_a" not in ids_b

    def test_5_4_empty_campaigns(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/campaigns?days=30").json()
        assert data == []


# ===========================================================================
# 6.x Top Ads
# ===========================================================================
class TestTopAds:

    def test_6_1_top_ads_by_leads(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        camp = make_campaign(db, ORG_A_ID, campaign_id="camp_top")
        ad1 = make_ad(db, ORG_A_ID, campaign_id="camp_top", ad_id="ad_high", name="High Leads Ad")
        ad2 = make_ad(db, ORG_A_ID, campaign_id="camp_top", ad_id="ad_low", name="Low Leads Ad")
        make_insight(db, ORG_A_ID, campaign_id="camp_top", ad_id="ad_high", spend=200,
                     actions=[{"action_type": "lead", "value": "10"}])
        make_insight(db, ORG_A_ID, campaign_id="camp_top", ad_id="ad_low", spend=100,
                     actions=[{"action_type": "lead", "value": "2"}])
        resp = admin_client.get("/meta/ads/top/leads?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["leads"] >= data[-1]["leads"]

    def test_6_2_top_ads_by_efficiency(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_campaign(db, ORG_A_ID, campaign_id="camp_eff")
        make_ad(db, ORG_A_ID, campaign_id="camp_eff", ad_id="ad_cheap")
        make_ad(db, ORG_A_ID, campaign_id="camp_eff", ad_id="ad_expensive")
        make_insight(db, ORG_A_ID, campaign_id="camp_eff", ad_id="ad_cheap", spend=50,
                     actions=[{"action_type": "lead", "value": "5"}])
        make_insight(db, ORG_A_ID, campaign_id="camp_eff", ad_id="ad_expensive", spend=500,
                     actions=[{"action_type": "lead", "value": "5"}])
        resp = admin_client.get("/meta/ads/top/efficiency?days=30")
        assert resp.status_code == 200
        data = resp.json()
        if len(data) >= 2:
            assert data[0]["cpl"] <= data[1]["cpl"]


# ===========================================================================
# 7.x Demographics
# ===========================================================================
class TestDemographics:

    def test_7_1_age_demographics(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_demographic(db, ORG_A_ID, age="25-34", gender="male", spend=100, impressions=1000, clicks=50)
        make_demographic(db, ORG_A_ID, age="35-44", gender="female", spend=150, impressions=1200, clicks=60)
        resp = admin_client.get("/meta/demographics/age?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        segments = [d["segment"] for d in data]
        assert "25-34" in segments

    def test_7_2_gender_demographics(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_demographic(db, ORG_A_ID, age="25-34", gender="male", spend=100)
        make_demographic(db, ORG_A_ID, age="25-34", gender="female", spend=150)
        resp = admin_client.get("/meta/demographics/gender?days=30")
        assert resp.status_code == 200
        data = resp.json()
        segments = [d["segment"] for d in data]
        assert "male" in segments or "Male" in segments

    def test_7_3_age_gender_heatmap(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_demographic(db, ORG_A_ID, age="25-34", gender="male", spend=100, clicks=10)
        make_demographic(db, ORG_A_ID, age="25-34", gender="female", spend=200, clicks=20)
        resp = admin_client.get("/meta/demographics/age-gender-heatmap?days=30")
        assert resp.status_code == 200
        data = resp.json()
        if data:
            assert "age_group" in data[0]
            assert "male_cpl" in data[0]
            assert "female_cpl" in data[0]

    def test_7_5_demographics_scoped_to_org(self, admin_client, other_client, db, seed):
        make_account(db, ORG_A_ID)
        make_account(db, ORG_B_ID, account_id="act_other")
        make_demographic(db, ORG_A_ID, age="18-24", spend=100)
        make_demographic(db, ORG_B_ID, account_id="act_other", age="55-64", spend=200)
        data_a = admin_client.get("/meta/demographics/age?days=30").json()
        data_b = other_client.get("/meta/demographics/age?days=30").json()
        segments_a = [d["segment"] for d in data_a]
        segments_b = [d["segment"] for d in data_b]
        assert "18-24" in segments_a
        assert "55-64" not in segments_a

    def test_7_6_empty_demographics(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/demographics/age?days=30").json()
        assert data == []


# ===========================================================================
# 33.x Database Model Integrity
# ===========================================================================
class TestDatabaseModels:

    def test_33_1_meta_ads_account_has_org_id(self):
        cols = [c.name for c in OrganizationMetaAdsAccount.__table__.columns]
        assert "organization_id" in cols

    def test_33_2_meta_ads_campaign_has_org_id(self):
        cols = [c.name for c in MetaAdsCampaign.__table__.columns]
        assert "organization_id" in cols

    def test_33_3_meta_ads_ad_has_org_id(self):
        cols = [c.name for c in MetaAdsAd.__table__.columns]
        assert "organization_id" in cols

    def test_33_4_meta_ads_insights_has_org_id(self):
        cols = [c.name for c in MetaAdsInsightsDaily.__table__.columns]
        assert "organization_id" in cols

    def test_33_5_meta_ads_demographics_has_org_id(self):
        cols = [c.name for c in MetaAdsInsightsDemographics.__table__.columns]
        assert "organization_id" in cols

    def test_33_23_effective_status_indexed(self):
        """MetaAdsAd.effective_status should have an index."""
        col = MetaAdsAd.__table__.columns["effective_status"]
        assert col.index is True, "effective_status should be indexed"

    def test_33_24_updated_at_indexed(self):
        """MetaAdsAd.updated_at should have an index."""
        col = MetaAdsAd.__table__.columns["updated_at"]
        assert col.index is True, "updated_at should be indexed"

    def test_33_6_org_id_indexed_on_accounts(self):
        col = OrganizationMetaAdsAccount.__table__.columns["organization_id"]
        assert col.index is True

    def test_33_7_id_is_primary_key(self):
        assert OrganizationMetaAdsAccount.__table__.columns["id"].primary_key

    def test_33_8_campaign_id_is_primary_key(self):
        assert MetaAdsCampaign.__table__.columns["campaign_id"].primary_key

    def test_33_9_ad_id_is_primary_key(self):
        assert MetaAdsAd.__table__.columns["ad_id"].primary_key


# ===========================================================================
# 35.x Error Handling & Edge Cases
# ===========================================================================
class TestErrorHandling:

    def test_35_6_empty_account_no_crash(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        resp = admin_client.get("/meta/kpis?days=30")
        assert resp.status_code == 200

    def test_35_7_no_campaigns_returns_empty(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        resp = admin_client.get("/meta/campaigns?days=30")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_35_10_zero_leads_cpl_safe(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=500, impressions=1000, clicks=50, actions=[])
        data = admin_client.get("/meta/kpis?days=30").json()
        cpl = data["cpl"]["value"]
        assert isinstance(cpl, (int, float))
        assert cpl >= 0

    def test_35_11_zero_impressions_ctr_safe(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        make_insight(db, ORG_A_ID, spend=0, impressions=0, clicks=0)
        data = admin_client.get("/meta/kpis?days=30").json()
        assert data["ctr"]["value"] == 0

    def test_35_12_large_date_range(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        resp = admin_client.get("/meta/kpis?days=365")
        assert resp.status_code == 200

    def test_35_18_invalid_json_body(self, admin_client):
        """Malformed requests get 422."""
        resp = admin_client.get("/meta/kpis?days=abc")
        assert resp.status_code == 422

    def test_35_20_negative_days(self, admin_client):
        resp = admin_client.get("/meta/kpis?days=-7")
        assert resp.status_code == 422

    def test_35_21_zero_days(self, admin_client):
        resp = admin_client.get("/meta/kpis?days=0")
        assert resp.status_code == 422


# ===========================================================================
# Timeseries
# ===========================================================================
class TestTimeseries:

    def test_timeseries_returns_data(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        now = datetime.utcnow()
        for i in range(5):
            make_insight(db, ORG_A_ID, date_val=now - timedelta(days=i), spend=100 + i * 10)
        resp = admin_client.get("/meta/timeseries?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        point = data[0]
        for field in ("date", "spend", "leads", "impressions", "clicks", "cpl"):
            assert field in point

    def test_timeseries_empty(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/timeseries?days=30").json()
        assert data == []

    def test_timeseries_scoped_to_org(self, admin_client, other_client, db, seed):
        make_account(db, ORG_A_ID)
        make_account(db, ORG_B_ID, account_id="act_other")
        make_insight(db, ORG_A_ID, spend=100)
        make_insight(db, ORG_B_ID, account_id="act_other", spend=200)
        data_a = admin_client.get("/meta/timeseries?days=30").json()
        data_b = other_client.get("/meta/timeseries?days=30").json()
        if data_a:
            assert data_a[0]["spend"] == 100
        if data_b:
            assert data_b[0]["spend"] == 200


# ===========================================================================
# Accounts
# ===========================================================================
class TestAccounts:

    def test_accounts_returns_list(self, admin_client, db, seed):
        make_account(db, ORG_A_ID, name="Account Alpha")
        resp = admin_client.get("/meta/accounts")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["name"] == "Account Alpha"

    def test_accounts_fields(self, admin_client, db, seed):
        make_account(db, ORG_A_ID)
        data = admin_client.get("/meta/accounts").json()
        acct = data[0]
        for field in ("account_id", "name"):
            assert field in acct

    def test_accounts_scoped_to_org(self, admin_client, other_client, db, seed):
        make_account(db, ORG_A_ID, name="Org A Account")
        make_account(db, ORG_B_ID, account_id="act_other", name="Org B Account")
        data_a = admin_client.get("/meta/accounts").json()
        data_b = other_client.get("/meta/accounts").json()
        names_a = [a["name"] for a in data_a]
        names_b = [a["name"] for a in data_b]
        assert "Org A Account" in names_a
        assert "Org B Account" not in names_a
        assert "Org B Account" in names_b

    def test_accounts_empty(self, admin_client, db, seed):
        data = admin_client.get("/meta/accounts").json()
        assert data == []
