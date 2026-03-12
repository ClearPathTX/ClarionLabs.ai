"""
Test Suite: SaaS Meta Ads Geographic Demographics Endpoints
Covers the 4 new endpoints added to saas_meta_api.py:
  - GET /saas/meta/demographics/states
  - GET /saas/meta/demographics/cities
  - GET /saas/meta/demographics/cities-by-radius
  - GET /saas/meta/demographics/dma

Tests:
  - Happy path: correct data returned
  - Response shape: all required fields present
  - Empty state: no data → returns []
  - Org isolation: Org B cannot see Org A's data
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-saas-meta-geo-tests-minimum-32-chars!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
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
    MetaAdsAdSet, MetaAdsInsightsDaily,
)
from app.core.saas_security import get_current_saas_user
from app.routes.saas_meta_api import router

# Only create the tables this test uses — avoids the meta_ads_creatives →
# meta_ads_videos FK resolution failure (meta_ads_videos has no model class).
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    MetaAdsAdSet.__table__,
    MetaAdsInsightsDaily.__table__,
]

# =============================================================================
# In-memory SQLite DB
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=OFF")  # OFF: no FK constraints in SQLite test
    cursor.close()

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_A = "org-geo-a-000-0000-000000000001"
ORG_B = "org-geo-b-000-0000-000000000002"
ACCOUNT_ID = "act_111111111"

# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# =============================================================================
# Seed helpers
# =============================================================================

def make_org(db: Session, org_id: str, name: str = "Test Org"):
    org = Organization(id=org_id, name=name, slug=name.lower().replace(" ", "-"))
    db.add(org)
    db.commit()
    return org


def make_user(db: Session, email: str) -> User:
    user = User(
        email=email, hashed_password="fakehash",
        full_name=email.split("@")[0], role="admin", is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int):
    mem = OrganizationMember(
        id=str(uuid.uuid4()), organization_id=org_id,
        user_id=user_id, role="admin", status="active",
    )
    db.add(mem)
    db.commit()
    return mem


def make_adset(db: Session, org_id: str, adset_id: str, targeting: dict,
               account_id: str = ACCOUNT_ID, campaign_id: str = "camp_001"):
    adset = MetaAdsAdSet(
        adset_id=adset_id, organization_id=org_id,
        account_id=account_id, campaign_id=campaign_id,
        name=f"AdSet {adset_id}", status="ACTIVE",
        targeting=targeting,
    )
    db.add(adset)
    db.commit()
    return adset


def make_insight(db: Session, org_id: str, adset_id: str, spend: float = 100.0,
                 impressions: int = 1000, leads: int = 3,
                 account_id: str = ACCOUNT_ID, campaign_id: str = "camp_001"):
    actions = [{"action_type": "lead", "value": str(leads)}] if leads else []
    insight = MetaAdsInsightsDaily(
        organization_id=org_id, account_id=account_id,
        campaign_id=campaign_id, adset_id=adset_id,
        date=datetime.now() - timedelta(hours=1),
        spend=spend, impressions=impressions, clicks=50, reach=800,
        actions=actions,
    )
    db.add(insight)
    db.commit()
    return insight


# =============================================================================
# App builder — overrides get_db + get_current_saas_user
# =============================================================================

def _build_app(user: User):
    app = FastAPI()
    app.include_router(router)

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def override_saas_user():
        return user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_saas_user] = override_saas_user
    return app


@pytest.fixture
def seed(db):
    make_org(db, ORG_A, "Org Alpha")
    make_org(db, ORG_B, "Org Beta")
    user_a = make_user(db, "user_a@test.com")
    user_b = make_user(db, "user_b@test.com")
    make_membership(db, ORG_A, user_a.id)
    make_membership(db, ORG_B, user_b.id)

    class S:
        pass
    s = S()
    s.user_a = user_a
    s.user_b = user_b
    return s


@pytest.fixture
def client_a(seed):
    app = _build_app(seed.user_a)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client_b(seed):
    app = _build_app(seed.user_b)
    with TestClient(app) as c:
        yield c


# =============================================================================
# Targeting payloads
# =============================================================================

# California + Florida via region targeting
STATE_TARGETING = {
    "geo_locations": {
        "regions": [
            {"name": "California"},
            {"name": "Florida"},
        ]
    }
}

# Holmdel, NJ — present in both CITY_COORDS and CITY_STATE_TO_DMA
CITY_TARGETING_HOLMDEL = {
    "geo_locations": {
        "cities": [
            {"name": "Holmdel", "region": "New Jersey", "radius": 10}
        ]
    }
}

# Two cities with different radius values for radius-band test
CITY_TARGETING_MULTI_RADIUS = {
    "geo_locations": {
        "cities": [
            {"name": "Holmdel", "region": "New Jersey", "radius": 0},    # Exact (0 mi)
            {"name": "Bakersfield", "region": "California", "radius": 20},  # 11–25 mi
        ]
    }
}


# =============================================================================
# 1.x  /demographics/states
# =============================================================================
class TestStates:

    def test_states_200_with_data(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_s1", STATE_TARGETING)
        make_insight(db, ORG_A, "adset_s1", spend=200, leads=4)
        resp = client_a.get("/saas/meta/demographics/states?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1

    def test_states_response_shape(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_s2", STATE_TARGETING)
        make_insight(db, ORG_A, "adset_s2", spend=150, leads=2)
        data = client_a.get("/saas/meta/demographics/states?days=30").json()
        assert len(data) >= 1
        s = data[0]
        for field in ("state_code", "state_name", "leads", "spend", "cpl", "impressions", "percentage"):
            assert field in s, f"Missing field: {field}"

    def test_states_correct_state_returned(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_s3", STATE_TARGETING)
        make_insight(db, ORG_A, "adset_s3", spend=100, leads=3)
        data = client_a.get("/saas/meta/demographics/states?days=30").json()
        codes = [s["state_code"] for s in data]
        assert "CA" in codes
        assert "FL" in codes

    def test_states_sorted_by_leads_desc(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_s4", STATE_TARGETING)
        make_insight(db, ORG_A, "adset_s4", spend=200, leads=10)
        data = client_a.get("/saas/meta/demographics/states?days=30").json()
        if len(data) >= 2:
            assert data[0]["leads"] >= data[1]["leads"]

    def test_states_empty_returns_list(self, client_a, db, seed):
        data = client_a.get("/saas/meta/demographics/states?days=30").json()
        assert data == []

    def test_states_org_isolation(self, client_a, client_b, db, seed):
        make_adset(db, ORG_A, "adset_a_s", STATE_TARGETING)
        make_insight(db, ORG_A, "adset_a_s", spend=500, leads=5)
        # Org B has no adsets → should return []
        data_b = client_b.get("/saas/meta/demographics/states?days=30").json()
        assert data_b == []
        # Org A should see its data
        data_a = client_a.get("/saas/meta/demographics/states?days=30").json()
        assert len(data_a) >= 1

    def test_states_historical_fallback(self, client_a, db, seed):
        """No data in last 7 days → fallback to all-time data still returns results."""
        make_adset(db, ORG_A, "adset_s5", STATE_TARGETING)
        old_date = datetime.now() - timedelta(days=60)
        insight = MetaAdsInsightsDaily(
            organization_id=ORG_A, account_id=ACCOUNT_ID,
            campaign_id="camp_001", adset_id="adset_s5",
            date=old_date, spend=100, impressions=1000, clicks=50, reach=800,
            actions=[{"action_type": "lead", "value": "3"}],
        )
        db.add(insight)
        db.commit()
        data = client_a.get("/saas/meta/demographics/states?days=7").json()
        assert len(data) >= 1  # fallback to all-time


# =============================================================================
# 2.x  /demographics/cities
# =============================================================================
class TestCities:

    def test_cities_200_with_data(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_c1", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_c1", spend=150, leads=3)
        resp = client_a.get("/saas/meta/demographics/cities?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1

    def test_cities_response_shape(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_c2", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_c2", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/cities?days=30").json()
        assert len(data) >= 1
        city = data[0]
        for field in ("city_name", "state", "state_code", "lat", "lng", "leads", "spend", "cpl", "impressions"):
            assert field in city, f"Missing field: {field}"

    def test_cities_correct_city_returned(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_c3", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_c3", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/cities?days=30").json()
        names = [c["city_name"] for c in data]
        assert "Holmdel" in names

    def test_cities_has_coordinates(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_c4", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_c4", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/cities?days=30").json()
        city = next((c for c in data if c["city_name"] == "Holmdel"), None)
        if city:
            assert city["lat"] is not None
            assert city["lng"] is not None
            assert isinstance(city["lat"], float)
            assert isinstance(city["lng"], float)

    def test_cities_empty_returns_list(self, client_a, db, seed):
        data = client_a.get("/saas/meta/demographics/cities?days=30").json()
        assert data == []

    def test_cities_org_isolation(self, client_a, client_b, db, seed):
        make_adset(db, ORG_A, "adset_c_a", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_c_a", spend=100, leads=2)
        data_b = client_b.get("/saas/meta/demographics/cities?days=30").json()
        assert data_b == []
        data_a = client_a.get("/saas/meta/demographics/cities?days=30").json()
        assert len(data_a) >= 1


# =============================================================================
# 3.x  /demographics/cities-by-radius
# =============================================================================
class TestRadiusBands:

    def test_radius_200_with_data(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_r1", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_r1", spend=100, leads=3)
        resp = client_a.get("/saas/meta/demographics/cities-by-radius?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1

    def test_radius_response_shape(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_r2", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_r2", spend=100, leads=3)
        data = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        assert len(data) >= 1
        band = data[0]
        for field in ("band", "band_min", "city_count", "leads", "spend", "cpl", "impressions", "percentage"):
            assert field in band, f"Missing field: {field}"

    def test_radius_multiple_bands(self, client_a, db, seed):
        """Cities with radius=0 and radius=20 should land in different bands."""
        make_adset(db, ORG_A, "adset_r3", CITY_TARGETING_MULTI_RADIUS)
        make_insight(db, ORG_A, "adset_r3", spend=200, leads=4)
        data = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        band_labels = [b["band"] for b in data]
        assert "Exact (0 mi)" in band_labels
        assert "11\u201325 mi" in band_labels  # "11–25 mi"

    def test_radius_sorted_by_band_min(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_r4", CITY_TARGETING_MULTI_RADIUS)
        make_insight(db, ORG_A, "adset_r4", spend=200, leads=4)
        data = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        if len(data) >= 2:
            assert data[0]["band_min"] <= data[1]["band_min"]

    def test_radius_empty_returns_list(self, client_a, db, seed):
        data = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        assert data == []

    def test_radius_org_isolation(self, client_a, client_b, db, seed):
        make_adset(db, ORG_A, "adset_r_a", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_r_a", spend=100, leads=2)
        data_b = client_b.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        assert data_b == []
        data_a = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        assert len(data_a) >= 1

    def test_radius_percentage_sums_to_100(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_r5", CITY_TARGETING_MULTI_RADIUS)
        make_insight(db, ORG_A, "adset_r5", spend=200, leads=4)
        data = client_a.get("/saas/meta/demographics/cities-by-radius?days=30").json()
        if data:
            total_pct = sum(b["percentage"] for b in data)
            assert abs(total_pct - 100.0) < 1.0  # within 1% due to rounding


# =============================================================================
# 4.x  /demographics/dma
# =============================================================================
class TestDMA:

    def test_dma_200_with_data(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_d1", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_d1", spend=100, leads=3)
        resp = client_a.get("/saas/meta/demographics/dma?days=30")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1

    def test_dma_response_shape(self, client_a, db, seed):
        make_adset(db, ORG_A, "adset_d2", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_d2", spend=100, leads=3)
        data = client_a.get("/saas/meta/demographics/dma?days=30").json()
        assert len(data) >= 1
        dma = data[0]
        for field in ("dma_name", "dma_code", "city_count", "leads", "spend", "cpl", "impressions", "percentage", "is_estimated"):
            assert field in dma, f"Missing field: {field}"

    def test_dma_is_estimated_true(self, client_a, db, seed):
        """DMA results are always labeled as estimated."""
        make_adset(db, ORG_A, "adset_d3", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_d3", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/dma?days=30").json()
        for d in data:
            assert d["is_estimated"] is True

    def test_dma_correct_dma_for_holmdel(self, client_a, db, seed):
        """Holmdel, NJ should map to DMA 501 (New York)."""
        make_adset(db, ORG_A, "adset_d4", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_d4", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/dma?days=30").json()
        dma_codes = [d["dma_code"] for d in data]
        assert 501 in dma_codes  # New York DMA

    def test_dma_empty_returns_list(self, client_a, db, seed):
        data = client_a.get("/saas/meta/demographics/dma?days=30").json()
        assert data == []

    def test_dma_org_isolation(self, client_a, client_b, db, seed):
        make_adset(db, ORG_A, "adset_d_a", CITY_TARGETING_HOLMDEL)
        make_insight(db, ORG_A, "adset_d_a", spend=100, leads=2)
        data_b = client_b.get("/saas/meta/demographics/dma?days=30").json()
        assert data_b == []
        data_a = client_a.get("/saas/meta/demographics/dma?days=30").json()
        assert len(data_a) >= 1

    def test_dma_unmapped_city_grouped_as_other(self, client_a, db, seed):
        """Cities not in CITY_STATE_TO_DMA should be grouped as 'Other / Unmapped'."""
        unknown_targeting = {
            "geo_locations": {
                "cities": [
                    {"name": "Smallville", "region": "Kansas", "radius": 5}
                ]
            }
        }
        make_adset(db, ORG_A, "adset_d5", unknown_targeting)
        make_insight(db, ORG_A, "adset_d5", spend=100, leads=2)
        data = client_a.get("/saas/meta/demographics/dma?days=30").json()
        # "Smallville" is not in CITY_STATE_TO_DMA, maps to (0, 'Other / Unmapped')
        dma_names = [d["dma_name"] for d in data]
        assert "Other / Unmapped" in dma_names
