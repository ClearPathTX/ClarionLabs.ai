"""
CRM Leads API — Exhaustive Test Suite (CRMTEST.MD Sections 1-5)

Covers:
  1. Lead CRUD Endpoints (GET list, GET deleted, GET detail, POST create)
  2. Lead Lifecycle & Status Updates (PATCH)
  3. Bulk Operations (bulk-update, bulk-delete)
  4. Soft Delete & Restore
  5. Call History Endpoints
"""

import os

# Environment must be set BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-crm-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-for-crm")

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient

# ── PostgreSQL type compat for SQLite ──────────────────────────────────────
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ── App imports ────────────────────────────────────────────────────────────
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, RevokedToken,
    CRMEnhancement, CallLevelData, PowerDialerLead,
    AuditLog, CampaignPerformance,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck, BenPayer,
    CRMListView,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router

# ── Neutralise ARRAY column defaults that break SQLite ────────────────────
# SQLAlchemy treats None as "use column default", and default=[] produces a
# Python list that SQLite's TEXT driver cannot bind.  Removing the default
# makes these columns fall back to NULL, which is fine for test purposes.
BenEligibilityCheck.__table__.c.tags.default = None

# ── Minimal FastAPI app ───────────────────────────────────────────────────
app = FastAPI(title="CRM Test App")
app.include_router(crm_router)

# ── Tables required for CRM tests ────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CallLevelData.__table__,
    PowerDialerLead.__table__,
    AuditLog.__table__,
    CampaignPerformance.__table__,
    CRMListView.__table__,
    BenPayer.__table__,
    BenPatient.__table__,
    BenInsurancePolicy.__table__,
    BenEligibilityCheck.__table__,
]

# ── Constants ─────────────────────────────────────────────────────────────
ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


# ===========================================================================
# FIXTURES
# ===========================================================================

@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield engine


@pytest.fixture
def db_session(test_engine):
    """Fresh DB session per test; truncates all rows after each test."""
    TestSession = sessionmaker(bind=test_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed_orgs(db_session):
    org_a = Organization(id=ORG_A_ID, name="Org Alpha", slug="org-alpha",
                         industry="addiction_treatment", status="active")
    org_b = Organization(id=ORG_B_ID, name="Org Beta", slug="org-beta",
                         industry="healthcare", status="active")
    db_session.add_all([org_a, org_b])
    db_session.commit()
    return {"org_a": org_a, "org_b": org_b}


@pytest.fixture
def seed_users(db_session, seed_orgs):
    user_a = User(email="admin-a@orgalpha.com",
                  hashed_password=get_password_hash("testpassword"),
                  full_name="Admin Alpha", is_active=True, role="admin")
    user_b = User(email="admin-b@orgbeta.com",
                  hashed_password=get_password_hash("testpassword"),
                  full_name="Admin Beta", is_active=True, role="admin")
    db_session.add_all([user_a, user_b])
    db_session.flush()

    mem_a = OrganizationMember(id="mem-aaa-001", organization_id=ORG_A_ID,
                               user_id=user_a.id, role="admin", status="active")
    mem_b = OrganizationMember(id="mem-bbb-002", organization_id=ORG_B_ID,
                               user_id=user_b.id, role="admin", status="active")
    db_session.add_all([mem_a, mem_b])
    db_session.commit()
    return {"user_a": user_a, "user_b": user_b}


def _make_client(db_session, user):
    """Build an authenticated TestClient for *user*."""
    def _override():
        try:
            yield db_session
        finally:
            pass
    app.dependency_overrides[get_db] = _override
    token = create_access_token(data={"sub": user.id})
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


@pytest.fixture
def client_a(db_session, seed_users):
    c = _make_client(db_session, seed_users["user_a"])
    yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_b(db_session, seed_users):
    c = _make_client(db_session, seed_users["user_b"])
    yield c
    app.dependency_overrides.clear()


@pytest.fixture
def unauth_client(db_session):
    """TestClient with NO auth header."""
    def _override():
        try:
            yield db_session
        finally:
            pass
    app.dependency_overrides[get_db] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


# ── Helper: create leads directly in DB ───────────────────────────────────

def _make_lead(db_session, org_id=ORG_A_ID, **overrides):
    """Insert a CRMEnhancement row and return it."""
    defaults = dict(
        organization_id=org_id,
        lead_id=f"TEST-{os.urandom(6).hex()}",
        lead_source="google_ads",
        status="new",
        lead_created_at=datetime.now(),
        created_at=datetime.now(),
        updated_at=datetime.now(),
        is_deleted=False,
        lead_score=0,
        lead_status_flag="none",
    )
    defaults.update(overrides)
    lead = CRMEnhancement(**defaults)
    db_session.add(lead)
    db_session.flush()
    return lead


def _make_call(db_session, org_id=ORG_A_ID, **overrides):
    """Insert a CallLevelData row and return it."""
    defaults = dict(
        organization_id=org_id,
        gclid=None,
        caller_phone="5551234567",
        call_datetime=datetime.now(),
        call_duration_seconds=120,
        call_outcome="Answered",
    )
    defaults.update(overrides)
    call = CallLevelData(**defaults)
    db_session.add(call)
    db_session.flush()
    return call


# ===========================================================================
# SECTION 1: Lead CRUD Endpoints
# ===========================================================================

class TestGetLeads:
    """1.1 GET /crm/leads — Paginated Lead List"""

    # 1.1.1
    def test_default_request(self, client_a, db_session):
        for i in range(5):
            _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 5
        assert data["page"] == 1
        assert data["page_size"] == 50
        assert len(data["leads"]) == 5

    # 1.1.2
    def test_pagination_page_2(self, client_a, db_session):
        for i in range(15):
            _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"page": 2, "page_size": 10})
        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == 2
        assert data["page_size"] == 10
        assert len(data["leads"]) == 5  # 15 total, page 2 of 10 = 5 remaining
        assert data["total"] == 15

    # 1.1.3
    def test_pagination_beyond_total(self, client_a, db_session):
        _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"page": 9999})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["leads"]) == 0
        assert data["total"] == 1

    # 1.1.4
    def test_pagination_page_size_1(self, client_a, db_session):
        for _ in range(3):
            _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"page_size": 1})
        assert resp.status_code == 200
        assert len(resp.json()["leads"]) == 1

    # 1.1.5
    def test_pagination_page_size_500(self, client_a, db_session):
        _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"page_size": 500})
        assert resp.status_code == 200

    # 1.1.6
    def test_pagination_page_size_over_max(self, client_a):
        resp = client_a.get("/crm/leads", params={"page_size": 501})
        assert resp.status_code == 422

    # 1.1.7
    def test_pagination_page_zero(self, client_a):
        resp = client_a.get("/crm/leads", params={"page": 0})
        assert resp.status_code == 422

    # 1.1.8
    def test_pagination_page_negative(self, client_a):
        resp = client_a.get("/crm/leads", params={"page": -1})
        assert resp.status_code == 422

    # 1.1.9
    def test_filter_by_status(self, client_a, db_session):
        _make_lead(db_session, status="new")
        _make_lead(db_session, status="qualified")
        _make_lead(db_session, status="qualified")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"status": "new"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert all(l["status"] == "new" for l in data["leads"])

    # 1.1.10
    def test_filter_vob_verified_true(self, client_a, db_session):
        _make_lead(db_session, vob_verified=True)
        _make_lead(db_session, vob_verified=False)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"vob_verified": True})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.11
    def test_filter_vob_verified_false(self, client_a, db_session):
        _make_lead(db_session, vob_verified=True)
        _make_lead(db_session, vob_verified=False)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"vob_verified": False})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.12
    def test_filter_admitted_true(self, client_a, db_session):
        _make_lead(db_session, admitted=True)
        _make_lead(db_session, admitted=False)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"admitted": True})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.13
    def test_filter_campaign_id(self, client_a, db_session):
        _make_lead(db_session, campaign_id=12345)
        _make_lead(db_session, campaign_id=99999)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"campaign_id": 12345})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.14
    def test_filter_assigned_to(self, client_a, db_session, seed_users):
        uid = seed_users["user_a"].id
        _make_lead(db_session, assigned_to_user_id=uid)
        _make_lead(db_session, assigned_to_user_id=uid + 100)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"assigned_to": uid})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.15
    def test_filter_date_from(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 15))
        _make_lead(db_session, lead_created_at=datetime(2025, 12, 1))
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"date_from": "2026-01-01T00:00:00"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.16
    def test_filter_date_to(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 15))
        _make_lead(db_session, lead_created_at=datetime(2026, 2, 15))
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"date_to": "2026-01-31T23:59:59"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.17
    def test_filter_date_range(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2025, 12, 1))
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 15))
        _make_lead(db_session, lead_created_at=datetime(2026, 3, 1))
        db_session.commit()
        resp = client_a.get("/crm/leads", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.18
    def test_search_by_contact_name(self, client_a, db_session):
        _make_lead(db_session, contact_name="John Smith")
        _make_lead(db_session, contact_name="Jane Doe")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "John"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.19
    def test_search_by_contact_phone(self, client_a, db_session):
        _make_lead(db_session, contact_phone="5551234567")
        _make_lead(db_session, contact_phone="5559999999")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "5551234567"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.20
    def test_search_by_contact_email(self, client_a, db_session):
        _make_lead(db_session, contact_email="john@example.com")
        _make_lead(db_session, contact_email="jane@other.com")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "john@example.com"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.21
    def test_search_by_gclid(self, client_a, db_session):
        _make_lead(db_session, gclid="CjwKCA_unique_gclid_abc")
        _make_lead(db_session, gclid="CjwKCA_other_gclid")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "unique_gclid_abc"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.22
    def test_search_by_lead_id(self, client_a, db_session):
        lead = _make_lead(db_session, lead_id="MANUAL-abc123xyz")
        _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "MANUAL-abc123xyz"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.23
    def test_search_empty_string(self, client_a, db_session):
        _make_lead(db_session)
        _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": ""})
        assert resp.status_code == 200
        assert resp.json()["total"] == 2

    # 1.1.24
    def test_search_no_match(self, client_a, db_session):
        _make_lead(db_session)
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"search": "zzzzzzzzzzzzz"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 0

    # 1.1.25
    def test_combined_filters(self, client_a, db_session):
        _make_lead(db_session, status="new", vob_verified=False, contact_name="John Test")
        _make_lead(db_session, status="new", vob_verified=True, contact_name="John Other")
        _make_lead(db_session, status="qualified", vob_verified=False, contact_name="John Third")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={
            "status": "new", "vob_verified": False, "search": "John"
        })
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.26
    def test_sort_ascending(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 10))
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 1))
        db_session.commit()
        resp = client_a.get("/crm/leads", params={
            "sort_by": "lead_created_at", "sort_order": "asc"
        })
        assert resp.status_code == 200
        leads = resp.json()["leads"]
        assert len(leads) == 2
        # First lead should be the earlier date
        assert leads[0]["lead_created_at"] < leads[1]["lead_created_at"]

    # 1.1.27
    def test_sort_descending_default(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 1))
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 10))
        db_session.commit()
        resp = client_a.get("/crm/leads")
        assert resp.status_code == 200
        leads = resp.json()["leads"]
        # Default DESC: newer first
        assert leads[0]["lead_created_at"] >= leads[1]["lead_created_at"]

    # 1.1.28
    def test_sort_by_contact_name(self, client_a, db_session):
        _make_lead(db_session, contact_name="Zoe")
        _make_lead(db_session, contact_name="Alice")
        db_session.commit()
        resp = client_a.get("/crm/leads", params={
            "sort_by": "contact_name", "sort_order": "asc"
        })
        assert resp.status_code == 200
        leads = resp.json()["leads"]
        assert leads[0]["contact_name"] == "Alice"
        assert leads[1]["contact_name"] == "Zoe"

    # 1.1.29
    def test_soft_deleted_excluded(self, client_a, db_session):
        _make_lead(db_session)
        _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.get("/crm/leads")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    # 1.1.30
    def test_include_deleted(self, client_a, db_session):
        _make_lead(db_session)
        _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.get("/crm/leads", params={"include_deleted": True})
        assert resp.status_code == 200
        assert resp.json()["total"] == 2

    # 1.1.31
    def test_no_auth_token(self, unauth_client):
        resp = unauth_client.get("/crm/leads")
        assert resp.status_code == 401

    # 1.1.32
    def test_invalid_auth_token(self, db_session):
        def _override():
            try:
                yield db_session
            finally:
                pass
        app.dependency_overrides[get_db] = _override
        client = TestClient(app)
        client.headers.update({"Authorization": "Bearer invalid-garbage-token"})
        resp = client.get("/crm/leads")
        assert resp.status_code == 401
        app.dependency_overrides.clear()


class TestGetDeletedLeads:
    """1.2 GET /crm/leads/deleted — Deleted Leads List"""

    # 1.2.1
    def test_default_request(self, client_a, db_session):
        _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        _make_lead(db_session, is_deleted=False)
        db_session.commit()
        resp = client_a.get("/crm/leads/deleted")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1

    # 1.2.2
    def test_no_deleted_leads(self, client_a, db_session):
        _make_lead(db_session, is_deleted=False)
        db_session.commit()
        resp = client_a.get("/crm/leads/deleted")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert len(data["leads"]) == 0

    # 1.2.3
    def test_pagination(self, client_a, db_session):
        for _ in range(7):
            _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.get("/crm/leads/deleted", params={"page": 1, "page_size": 5})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["leads"]) == 5
        assert data["total"] == 7

    # 1.2.4
    def test_page_size_over_100(self, client_a):
        resp = client_a.get("/crm/leads/deleted", params={"page_size": 101})
        assert resp.status_code == 422


class TestGetLeadById:
    """1.3 GET /crm/leads/{lead_id} — Lead Detail"""

    # 1.3.1
    def test_valid_lead_id(self, client_a, db_session):
        lead = _make_lead(db_session, contact_name="Test Lead")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == lead.id
        assert data["contact_name"] == "Test Lead"

    # 1.3.2
    def test_non_existent_lead(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/leads/999999")
        assert resp.status_code == 404

    # 1.3.3
    def test_deleted_lead_still_accessible(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["is_deleted"] is True

    # 1.3.4
    def test_legacy_name_mapping(self, client_a, db_session):
        lead = _make_lead(db_session, contact_name=None)
        lead.name = "Legacy Name"
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["contact_name"] == "Legacy Name"

    # 1.3.5
    def test_legacy_phone_mapping(self, client_a, db_session):
        lead = _make_lead(db_session, contact_phone=None)
        lead.phone = "5559876543"
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["contact_phone"] == "5559876543"

    # 1.3.6
    def test_power_dialer_enrichment_facebook_lead_id(self, client_a, db_session):
        pdl = PowerDialerLead(
            organization_id=ORG_A_ID,
            meta_lead_id="FB_LEAD_123",
            full_name="PD Full Name",
            phone_number="+15551112222",
            state="FL",
            facility_name="Maple Moon",
            sheet_name="test",
            dialer_status="new",
            is_duplicate=False,
            created_at=datetime.now(),
        )
        db_session.add(pdl)
        db_session.flush()
        lead = _make_lead(db_session, contact_name=None, facebook_lead_id="FB_LEAD_123")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["contact_name"] == "PD Full Name"
        assert data["facility_name"] == "Maple Moon"

    # 1.3.7
    def test_power_dialer_enrichment_phone_match(self, client_a, db_session):
        pdl = PowerDialerLead(
            organization_id=ORG_A_ID,
            full_name="Phone Match Name",
            phone_number="+15559998888",
            state="CA",
            sheet_name="test",
            dialer_status="new",
            is_duplicate=False,
            created_at=datetime.now(),
        )
        db_session.add(pdl)
        db_session.flush()
        lead = _make_lead(db_session, contact_name=None, contact_phone="5559998888")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["contact_name"] == "Phone Match Name"

    # 1.3.8
    def test_power_dialer_no_match(self, client_a, db_session):
        lead = _make_lead(db_session, contact_name=None, contact_phone=None)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["contact_name"] is None

    # 1.3.9
    def test_enrichment_no_overwrite(self, client_a, db_session):
        pdl = PowerDialerLead(
            organization_id=ORG_A_ID,
            meta_lead_id="FB_LEAD_456",
            full_name="Should Not Override",
            phone_number="+15551112222",
            sheet_name="test",
            dialer_status="new",
            is_duplicate=False,
            created_at=datetime.now(),
        )
        db_session.add(pdl)
        db_session.flush()
        lead = _make_lead(db_session, contact_name="Original Name",
                          facebook_lead_id="FB_LEAD_456")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        assert resp.json()["contact_name"] == "Original Name"


class TestCreateLead:
    """1.4 POST /crm/leads — Create New Lead"""

    # 1.4.1
    def test_minimal_payload(self, client_a):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"].startswith("MANUAL-")
        assert data["lead_source"] == "manual"

    # 1.4.2
    def test_full_payload(self, client_a):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "referral",
            "contact_name": "Jane Doe",
            "contact_phone": "5551234567",
            "contact_email": "jane@test.com",
            "contact_address": "123 Main St",
            "contact_city": "Miami",
            "contact_state": "FL",
            "contact_zip": "33101",
            "notes": "Test notes",
            "status": "qualified",
            "facility_name": "Maple Moon",
            "disposition": "Admitted",
            "lead_status_flag": "green",
            "is_hotlist": True,
            "hotlist_note": "VIP lead",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["contact_name"] == "Jane Doe"
        assert data["contact_state"] == "FL"
        assert data["status"] == "qualified"
        assert data["facility_name"] == "Maple Moon"
        assert data["lead_status_flag"] == "green"
        assert data["is_hotlist"] is True

    # 1.4.3
    def test_auto_generated_fields(self, client_a):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"].startswith("MANUAL-")
        assert len(data["lead_id"]) == len("MANUAL-") + 12  # 12 hex chars
        assert data["is_manual_entry"] is True
        assert data["lead_score"] == 0
        assert data["is_deleted"] is False

    # 1.4.4
    def test_lead_owner_defaults_to_current_user(self, client_a, seed_users):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_owner_user_id"] == seed_users["user_a"].id

    # 1.4.5
    def test_lead_owner_explicit_override(self, client_a):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual",
            "lead_owner_user_id": 5
        })
        assert resp.status_code == 200
        assert resp.json()["lead_owner_user_id"] == 5

    # 1.4.6
    def test_missing_required_field(self, client_a):
        resp = client_a.post("/crm/leads", json={})
        assert resp.status_code == 422

    # 1.4.7
    def test_default_status_new(self, client_a):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "new"

    # 1.4.8
    def test_custom_status(self, client_a):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual", "status": "qualified"
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "qualified"

    # 1.4.9
    def test_lead_status_flag_default(self, client_a):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        assert resp.json()["lead_status_flag"] == "none"

    # 1.4.10
    def test_lead_status_flag_options(self, client_a):
        for flag in ["red", "yellow", "green", "none"]:
            resp = client_a.post("/crm/leads", json={
                "lead_source": "manual", "lead_status_flag": flag
            })
            assert resp.status_code == 200
            assert resp.json()["lead_status_flag"] == flag

    # 1.4.11
    def test_duplicate_contact_allowed(self, client_a):
        for _ in range(2):
            resp = client_a.post("/crm/leads", json={
                "lead_source": "manual",
                "contact_phone": "5551111111",
                "contact_email": "dupe@test.com",
            })
            assert resp.status_code == 200

    # 1.4.12
    def test_special_characters_in_name(self, client_a):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual",
            "contact_name": "O'Brien-Jos\u00e9"
        })
        assert resp.status_code == 200
        assert "O'Brien" in resp.json()["contact_name"]

    # 1.4.13
    def test_very_long_notes(self, client_a):
        long_notes = "x" * 10_000
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual", "notes": long_notes
        })
        assert resp.status_code == 200
        assert resp.json()["notes"] == long_notes

    # 1.4.14
    def test_no_auth(self, unauth_client):
        resp = unauth_client.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 401


# ===========================================================================
# SECTION 2: Lead Lifecycle & Status Updates
# ===========================================================================

class TestUpdateLeadStatus:
    """2.1 PATCH /crm/leads/{lead_id}/status — Update Lead"""

    # 2.1.1
    def test_update_status(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"status": "qualified"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "qualified"

    # 2.1.2
    def test_update_contact_info(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={
            "contact_name": "Jane",
            "contact_phone": "5551234567",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["contact_name"] == "Jane"
        assert data["contact_phone"] == "5551234567"

    # 2.1.3
    def test_update_vob_verified(self, client_a, db_session):
        lead = _make_lead(db_session, vob_verified=False)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"vob_verified": True})
        assert resp.status_code == 200
        assert resp.json()["vob_verified"] is True

    # 2.1.4
    def test_update_admitted(self, client_a, db_session):
        lead = _make_lead(db_session, admitted=False)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"admitted": True})
        assert resp.status_code == 200
        assert resp.json()["admitted"] is True

    # 2.1.5
    def test_update_assignment(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"assigned_to_user_id": 2})
        assert resp.status_code == 200
        assert resp.json()["assigned_to_user_id"] == 2

    # 2.1.6
    def test_update_follow_up(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={
            "next_follow_up_at": "2026-03-01T10:00:00",
            "follow_up_notes": "Call back",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["follow_up_notes"] == "Call back"
        assert "2026-03-01" in data["next_follow_up_at"]

    # 2.1.7
    def test_update_notes(self, client_a, db_session):
        lead = _make_lead(db_session, notes="Old note")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"notes": "New note content"})
        assert resp.status_code == 200
        assert resp.json()["notes"] == "New note content"

    # 2.1.8
    def test_update_rate(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"rate": 500.00})
        assert resp.status_code == 200
        assert resp.json()["rate"] == 500.00

    # 2.1.9
    def test_update_disposition(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"disposition": "Admitted"})
        assert resp.status_code == 200
        assert resp.json()["disposition"] == "Admitted"

    # 2.1.10
    def test_update_facility(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={
            "facility_id": 3, "facility_name": "Maple Moon",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["facility_id"] == 3
        assert data["facility_name"] == "Maple Moon"

    # 2.1.12
    def test_update_lead_status_flag(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"lead_status_flag": "red"})
        assert resp.status_code == 200
        assert resp.json()["lead_status_flag"] == "red"

    # 2.1.13
    def test_update_hotlist(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={
            "is_hotlist": True, "hotlist_note": "High priority",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_hotlist"] is True
        assert data["hotlist_note"] == "High priority"

    # 2.1.20
    def test_custom_fields_set(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"custom_fields": {"a": 1, "b": 2}})
        assert resp.status_code == 200
        cf = resp.json()["custom_fields"]
        if isinstance(cf, str):
            import json as _json
            cf = _json.loads(cf)
        assert cf.get("a") == 1
        assert cf.get("b") == 2

    # 2.1.21
    def test_custom_fields_override_key(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"custom_fields": {"a": 99}})
        assert resp.status_code == 200
        cf = resp.json()["custom_fields"]
        if isinstance(cf, str):
            import json as _json
            cf = _json.loads(cf)
        assert cf.get("a") == 99

    # 2.1.22
    def test_empty_body(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        old_updated = lead.updated_at
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={})
        assert resp.status_code == 200

    # 2.1.23
    def test_non_existent_lead(self, client_a, db_session):
        db_session.commit()
        resp = client_a.patch("/crm/leads/999999/status",
                              json={"status": "new"})
        assert resp.status_code == 404

    # 2.1.24
    def test_update_deleted_lead_blocked(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"status": "qualified"})
        assert resp.status_code == 400
        assert "deleted" in resp.json()["detail"].lower()

    # 2.1.25
    def test_multiple_fields_at_once(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status", json={
            "status": "qualified",
            "vob_verified": True,
            "admitted": True,
            "contact_name": "Bulk Update",
            "contact_phone": "5550001111",
            "contact_email": "bulk@test.com",
            "disposition": "Admitted",
            "facility_name": "Test Facility",
            "rate": 750.00,
            "notes": "Updated everything",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "qualified"
        assert data["vob_verified"] is True
        assert data["admitted"] is True
        assert data["contact_name"] == "Bulk Update"
        assert data["rate"] == 750.00

    # 2.1.26
    def test_update_call_note(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"call_note": "Spoke to patient..."})
        assert resp.status_code == 200
        assert resp.json()["call_note"] == "Spoke to patient..."


# ===========================================================================
# SECTION 3: Bulk Operations
# ===========================================================================

class TestBulkUpdate:
    """3.1 POST /crm/leads/bulk-update"""

    # 3.1.1
    def test_update_status_for_5_leads(self, client_a, db_session):
        leads = [_make_lead(db_session) for _ in range(5)]
        db_session.commit()
        ids = [l.id for l in leads]
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": ids,
            "updates": {"status": "qualified"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated_count"] == 5
        assert data["failed_ids"] == []

    # 3.1.2
    def test_update_vob_verified(self, client_a, db_session):
        leads = [_make_lead(db_session) for _ in range(2)]
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [l.id for l in leads],
            "updates": {"vob_verified": True},
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 2

    # 3.1.3
    def test_update_admitted(self, client_a, db_session):
        leads = [_make_lead(db_session) for _ in range(2)]
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [l.id for l in leads],
            "updates": {"admitted": True},
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 2

    # 3.1.4
    def test_update_assigned_to(self, client_a, db_session):
        leads = [_make_lead(db_session) for _ in range(2)]
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [l.id for l in leads],
            "updates": {"assigned_to_user_id": 3},
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 2

    # 3.1.5
    def test_add_note(self, client_a, db_session):
        lead = _make_lead(db_session, notes=None)
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [lead.id],
            "updates": {"add_note": "Follow up needed"},
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 1
        # Verify note was appended
        detail = client_a.get(f"/crm/leads/{lead.id}")
        assert "Follow up needed" in detail.json()["notes"]

    # 3.1.6
    def test_add_note_existing_notes(self, client_a, db_session):
        lead = _make_lead(db_session, notes="Old note")
        db_session.commit()
        client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [lead.id],
            "updates": {"add_note": "New note"},
        })
        detail = client_a.get(f"/crm/leads/{lead.id}")
        notes = detail.json()["notes"]
        assert "Old note" in notes
        assert "New note" in notes

    # 3.1.7
    def test_add_note_null_notes(self, client_a, db_session):
        lead = _make_lead(db_session, notes=None)
        db_session.commit()
        client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [lead.id],
            "updates": {"add_note": "First note"},
        })
        detail = client_a.get(f"/crm/leads/{lead.id}")
        assert "First note" in detail.json()["notes"]

    # 3.1.9
    def test_over_100_leads_rejected(self, client_a, db_session):
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": list(range(1, 102)),
            "updates": {"status": "new"},
        })
        # Pydantic max_length=100 on lead_ids returns 422 before handler runs
        assert resp.status_code in (400, 422)

    # 3.1.10
    def test_zero_leads_rejected(self, client_a, db_session):
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [],
            "updates": {"status": "new"},
        })
        assert resp.status_code == 400

    # 3.1.11
    def test_mixed_valid_invalid_ids(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [lead.id, 999999],
            "updates": {"status": "new"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated_count"] == 1
        assert 999999 in data["failed_ids"]

    # 3.1.12
    def test_deleted_leads_skipped(self, client_a, db_session):
        active = _make_lead(db_session)
        deleted = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [active.id, deleted.id],
            "updates": {"status": "qualified"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated_count"] == 1
        assert deleted.id in data["failed_ids"]

    # 3.1.13
    def test_all_ids_invalid(self, client_a, db_session):
        db_session.commit()
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [999998, 999999],
            "updates": {"status": "new"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated_count"] == 0
        assert len(data["failed_ids"]) == 2


class TestBulkDelete:
    """3.2 DELETE /crm/leads/bulk — Bulk Soft Delete"""

    # 3.2.1
    def test_delete_3_leads(self, client_a, db_session):
        leads = [_make_lead(db_session) for _ in range(3)]
        db_session.commit()
        resp = client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": [l.id for l in leads],
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 3

    # 3.2.2
    def test_verify_soft_delete_fields(self, client_a, db_session, seed_users):
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": [lead.id],
        })
        detail = client_a.get(f"/crm/leads/{lead.id}")
        assert detail.status_code == 200
        data = detail.json()
        assert data["is_deleted"] is True
        assert data["deleted_at"] is not None

    # 3.2.3
    def test_over_100_rejected(self, client_a, db_session):
        db_session.commit()
        resp = client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": list(range(1, 102)),
        })
        # Pydantic max_length=100 on lead_ids returns 422 before handler runs
        assert resp.status_code in (400, 422)

    # 3.2.4
    def test_already_deleted_skipped(self, client_a, db_session):
        active = _make_lead(db_session)
        deleted = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": [active.id, deleted.id],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated_count"] == 1
        assert deleted.id in data["failed_ids"]

    # 3.2.5
    def test_all_already_deleted(self, client_a, db_session):
        d1 = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        d2 = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": [d1.id, d2.id],
        })
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 0


# ===========================================================================
# SECTION 4: Soft Delete & Restore
# ===========================================================================

class TestSoftDelete:
    """4.1 DELETE /crm/leads/{lead_id} — Single Soft Delete"""

    # 4.1.1
    def test_delete_existing_lead(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["message"] == "Lead deleted successfully"
        assert data["lead_id"] == lead.id

    # 4.1.2
    def test_verify_soft_delete_fields(self, client_a, db_session, seed_users):
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.delete(f"/crm/leads/{lead.id}")
        detail = client_a.get(f"/crm/leads/{lead.id}")
        data = detail.json()
        assert data["is_deleted"] is True
        assert data["deleted_at"] is not None

    # 4.1.3
    def test_delete_non_existent(self, client_a, db_session):
        db_session.commit()
        resp = client_a.delete("/crm/leads/999999")
        assert resp.status_code == 404

    # 4.1.4
    def test_delete_already_deleted(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 400
        assert "already deleted" in resp.json()["detail"].lower()

    # 4.1.5
    def test_deleted_excluded_from_list(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.delete(f"/crm/leads/{lead.id}")
        resp = client_a.get("/crm/leads")
        assert resp.status_code == 200
        ids = [l["id"] for l in resp.json()["leads"]]
        assert lead.id not in ids

    # 4.1.6
    def test_deleted_in_deleted_list(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.delete(f"/crm/leads/{lead.id}")
        resp = client_a.get("/crm/leads/deleted")
        assert resp.status_code == 200
        ids = [l["id"] for l in resp.json()["leads"]]
        assert lead.id in ids


class TestRestoreLead:
    """4.2 POST /crm/leads/{lead_id}/restore — Restore Lead"""

    # 4.2.1
    def test_restore_deleted_lead(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now(),
                          deleted_by_user_id=1)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/restore")
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_deleted"] is False

    # 4.2.2
    def test_verify_restore_fields(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now(),
                          deleted_by_user_id=1)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/restore")
        data = resp.json()
        assert data["is_deleted"] is False
        assert data["deleted_at"] is None

    # 4.2.3
    def test_restored_back_in_list(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=True, deleted_at=datetime.now())
        db_session.commit()
        client_a.post(f"/crm/leads/{lead.id}/restore")
        resp = client_a.get("/crm/leads")
        ids = [l["id"] for l in resp.json()["leads"]]
        assert lead.id in ids

    # 4.2.4
    def test_restore_non_existent(self, client_a, db_session):
        db_session.commit()
        resp = client_a.post("/crm/leads/999999/restore")
        assert resp.status_code == 404

    # 4.2.5
    def test_restore_non_deleted_lead(self, client_a, db_session):
        lead = _make_lead(db_session, is_deleted=False)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/restore")
        assert resp.status_code == 400
        assert "not deleted" in resp.json()["detail"].lower()

    # 4.2.6
    def test_full_lifecycle(self, client_a, db_session):
        # Create
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        lead_id = resp.json()["id"]

        # Delete
        resp = client_a.delete(f"/crm/leads/{lead_id}")
        assert resp.status_code == 200

        # Verify deleted
        resp = client_a.get(f"/crm/leads/{lead_id}")
        assert resp.json()["is_deleted"] is True

        # Restore
        resp = client_a.post(f"/crm/leads/{lead_id}/restore")
        assert resp.status_code == 200
        assert resp.json()["is_deleted"] is False

        # Update
        resp = client_a.patch(f"/crm/leads/{lead_id}/status",
                              json={"status": "qualified"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "qualified"


# ===========================================================================
# SECTION 5: Call History Endpoints
# ===========================================================================

class TestLeadCalls:
    """5.1 GET /crm/leads/{lead_id}/calls — Calls for a Lead"""

    # 5.1.1
    def test_lead_with_matching_calls(self, client_a, db_session):
        gclid = "CjwKCA_test_gclid_123"
        lead = _make_lead(db_session, gclid=gclid)
        _make_call(db_session, gclid=gclid)
        _make_call(db_session, gclid=gclid)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/calls")
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    # 5.1.2
    def test_lead_no_gclid(self, client_a, db_session):
        lead = _make_lead(db_session, gclid=None)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/calls")
        assert resp.status_code == 200
        assert resp.json() == []

    # 5.1.3
    def test_lead_gclid_no_calls(self, client_a, db_session):
        lead = _make_lead(db_session, gclid="orphan_gclid_no_calls")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/calls")
        assert resp.status_code == 200
        assert resp.json() == []

    # 5.1.4
    def test_multiple_calls_same_gclid(self, client_a, db_session):
        gclid = "CjwKCA_multi_call_gclid"
        lead = _make_lead(db_session, gclid=gclid)
        for i in range(3):
            _make_call(db_session, gclid=gclid,
                       call_datetime=datetime(2026, 1, i + 1))
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/calls")
        assert resp.status_code == 200
        calls = resp.json()
        assert len(calls) == 3
        # Should be newest first
        assert calls[0]["call_datetime"] >= calls[1]["call_datetime"]

    # 5.1.5
    def test_non_existent_lead(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/leads/999999/calls")
        assert resp.status_code == 404

    # 5.1.6
    def test_call_fields_present(self, client_a, db_session):
        gclid = "CjwKCA_fields_test"
        lead = _make_lead(db_session, gclid=gclid)
        _make_call(db_session, gclid=gclid, caller_phone="5559876543",
                   call_duration_seconds=180, call_outcome="Answered",
                   campaign_id=12345)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/calls")
        assert resp.status_code == 200
        call = resp.json()[0]
        assert "call_id" in call
        assert "gclid" in call
        assert "caller_phone" in call
        assert "call_datetime" in call
        assert "call_duration_seconds" in call
        assert "call_outcome" in call
        assert "campaign_id" in call


# ===========================================================================
# CROSS-CUTTING: Org Isolation
# ===========================================================================

class TestOrgIsolation:
    """Verify leads from Org B are not visible to Org A and vice-versa."""

    def test_leads_isolated_between_orgs(self, client_a, client_b, db_session):
        _make_lead(db_session, org_id=ORG_A_ID, contact_name="Alpha Lead")
        _make_lead(db_session, org_id=ORG_B_ID, contact_name="Beta Lead")
        db_session.commit()

        resp_a = client_a.get("/crm/leads")
        resp_b = client_b.get("/crm/leads")

        names_a = [l["contact_name"] for l in resp_a.json()["leads"]]
        names_b = [l["contact_name"] for l in resp_b.json()["leads"]]

        assert "Alpha Lead" in names_a
        assert "Beta Lead" not in names_a
        assert "Beta Lead" in names_b
        assert "Alpha Lead" not in names_b

    def test_cannot_access_other_org_lead_by_id(self, client_a, client_b, db_session):
        lead_b = _make_lead(db_session, org_id=ORG_B_ID)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead_b.id}")
        # 403 (not 404) — explicit cross-org denial; matches notes/tasks/sms
        assert resp.status_code == 403

    def test_cannot_delete_other_org_lead(self, client_a, db_session):
        lead_b = _make_lead(db_session, org_id=ORG_B_ID)
        db_session.commit()
        resp = client_a.delete(f"/crm/leads/{lead_b.id}")
        assert resp.status_code == 403

    def test_cannot_update_other_org_lead(self, client_a, db_session):
        lead_b = _make_lead(db_session, org_id=ORG_B_ID)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead_b.id}/status",
                              json={"status": "qualified"})
        assert resp.status_code == 403


# ===========================================================================
# SECTION 5.2: GET /crm/calls — All Calls List
# ===========================================================================

class TestGetCalls:
    """5.2 GET /crm/calls"""

    # 5.2.1
    def test_default_request(self, client_a, db_session):
        for _ in range(3):
            _make_call(db_session)
        db_session.commit()
        resp = client_a.get("/crm/calls")
        assert resp.status_code == 200
        assert len(resp.json()) == 3

    # 5.2.2
    def test_filter_by_call_outcome(self, client_a, db_session):
        _make_call(db_session, call_outcome="Answered")
        _make_call(db_session, call_outcome="Voicemail")
        db_session.commit()
        resp = client_a.get("/crm/calls", params={"call_outcome": "Answered"})
        assert resp.status_code == 200
        data = resp.json()
        assert all(c["call_outcome"] == "Answered" for c in data)

    # 5.2.3
    def test_filter_by_campaign_id(self, client_a, db_session):
        _make_call(db_session, campaign_id=12345)
        _make_call(db_session, campaign_id=99999)
        db_session.commit()
        resp = client_a.get("/crm/calls", params={"campaign_id": 12345})
        assert resp.status_code == 200
        assert all(c["campaign_id"] == 12345 for c in resp.json())

    # 5.2.4
    def test_filter_by_date_range(self, client_a, db_session):
        _make_call(db_session, call_datetime=datetime(2026, 1, 15))
        _make_call(db_session, call_datetime=datetime(2026, 3, 15))
        db_session.commit()
        resp = client_a.get("/crm/calls", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    # 5.2.5
    def test_custom_limit(self, client_a, db_session):
        for _ in range(10):
            _make_call(db_session)
        db_session.commit()
        resp = client_a.get("/crm/calls", params={"limit": 5})
        assert resp.status_code == 200
        assert len(resp.json()) <= 5

    # 5.2.6
    def test_limit_over_500(self, client_a):
        resp = client_a.get("/crm/calls", params={"limit": 501})
        assert resp.status_code == 422

    # 5.2.7
    def test_limit_zero(self, client_a):
        resp = client_a.get("/crm/calls", params={"limit": 0})
        assert resp.status_code == 422

    # 5.2.8
    def test_no_calls_exist(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/calls")
        assert resp.status_code == 200
        assert resp.json() == []


# ===========================================================================
# SECTION 5.3: GET /crm/calls/{call_id} — Call Detail
# ===========================================================================

class TestGetCallById:
    """5.3 GET /crm/calls/{call_id}"""

    # 5.3.1
    def test_valid_call_id(self, client_a, db_session):
        call = _make_call(db_session, transcript="Hello world")
        db_session.commit()
        resp = client_a.get(f"/crm/calls/{call.call_id}")
        assert resp.status_code == 200
        assert resp.json()["call_id"] == call.call_id

    # 5.3.2
    def test_non_existent_call_id(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/calls/999999")
        assert resp.status_code == 404

    # 5.3.3
    def test_call_with_long_transcript(self, client_a, db_session):
        long_text = "A" * 10000
        call = _make_call(db_session, transcript=long_text)
        db_session.commit()
        resp = client_a.get(f"/crm/calls/{call.call_id}")
        assert resp.status_code == 200
        assert len(resp.json()["transcript"]) == 10000

    # 5.3.4
    def test_call_with_no_transcript(self, client_a, db_session):
        call = _make_call(db_session, transcript=None)
        db_session.commit()
        resp = client_a.get(f"/crm/calls/{call.call_id}")
        assert resp.status_code == 200
        assert resp.json()["transcript"] is None


# ===========================================================================
# SECTION 6: CRM Analytics Endpoints
# ===========================================================================

# ── Helper: create campaign performance rows ──────────────────────────────

def _make_campaign(db_session, org_id=ORG_A_ID, **overrides):
    """Insert a CampaignPerformance row."""
    defaults = dict(
        organization_id=org_id,
        campaign_id=1001,
        campaign_name="Test Campaign",
        campaign_status="ENABLED",
        impressions=1000,
        clicks=100,
        cost_micros=5_000_000,
        conversions=10.0,
        click_through_rate=10.0,
        conversion_rate=10.0,
        roas=2.5,
        date=datetime(2026, 1, 15),
    )
    defaults.update(overrides)
    row = CampaignPerformance(**defaults)
    db_session.add(row)
    db_session.flush()
    return row


class TestAnalyticsOverview:
    """6.1 GET /crm/analytics/overview"""

    # 6.1.1
    def test_default_request(self, client_a, db_session):
        _make_lead(db_session, status="new")
        _make_lead(db_session, status="qualified", vob_verified=True)
        _make_lead(db_session, status="admitted", admitted=True, vob_verified=True)
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_leads"] == 3
        assert data["vob_verified_count"] == 2
        assert data["admitted_count"] == 1
        assert "vob_rate" in data
        assert "admission_rate" in data
        assert "leads_by_status" in data
        assert "leads_by_source" in data
        assert "recent_activity_count" in data

    # 6.1.2
    def test_with_date_range(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 15))
        _make_lead(db_session, lead_created_at=datetime(2026, 3, 15))
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200
        assert resp.json()["total_leads"] == 1

    # 6.1.3
    def test_no_leads(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_leads"] == 0

    # 6.1.4
    def test_division_by_zero_protection(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert data["vob_rate"] == 0
        assert data["admission_rate"] == 0

    # 6.1.5
    def test_recent_activity_count(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime.now())
        _make_lead(db_session, lead_created_at=datetime.now() - timedelta(days=30))
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        assert resp.status_code == 200
        assert resp.json()["recent_activity_count"] >= 1

    # 6.1.6
    def test_leads_by_status_grouping(self, client_a, db_session):
        _make_lead(db_session, status="new")
        _make_lead(db_session, status="new")
        _make_lead(db_session, status="qualified")
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        data = resp.json()
        assert data["leads_by_status"]["new"] == 2
        assert data["leads_by_status"]["qualified"] == 1

    # 6.1.7
    def test_leads_by_source_grouping(self, client_a, db_session):
        _make_lead(db_session, lead_source="google_ads")
        _make_lead(db_session, lead_source="manual")
        _make_lead(db_session, lead_source="google_ads")
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        data = resp.json()
        assert data["leads_by_source"]["google_ads"] == 2
        assert data["leads_by_source"]["manual"] == 1

    # 6.1.8
    def test_null_status_excluded(self, client_a, db_session):
        _make_lead(db_session, status=None, lead_source=None)
        _make_lead(db_session, status="new", lead_source="manual")
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        data = resp.json()
        assert None not in data["leads_by_status"]
        assert "null" not in data["leads_by_status"]


class TestAnalyticsFunnel:
    """6.2 GET /crm/analytics/funnel"""

    # 6.2.1
    def test_full_funnel(self, client_a, db_session):
        _make_lead(db_session, status="New Lead")
        _make_lead(db_session, status="qualified")
        _make_lead(db_session, status="qualified", vob_verified=True)
        _make_lead(db_session, status="admitted", vob_verified=True, admitted=True)
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_leads"] == 4
        assert "contacted" in data
        assert "vob_verified" in data
        assert "admitted" in data
        assert "conversion_rates" in data

    # 6.2.2
    def test_funnel_percentages(self, client_a, db_session):
        # 4 leads: 1 "New Lead" (not contacted), 3 contacted, 2 vob, 1 admitted
        _make_lead(db_session, status="New Lead")
        _make_lead(db_session, status="qualified", vob_verified=True, admitted=True)
        _make_lead(db_session, status="contacted", vob_verified=True)
        _make_lead(db_session, status="contacted")
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel")
        data = resp.json()
        assert data["total_leads"] == 4
        assert data["contacted"] == 3
        assert data["vob_verified"] == 2
        assert data["admitted"] == 1

    # 6.2.3
    def test_no_leads(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_leads"] == 0
        assert data["contacted"] == 0
        assert data["vob_verified"] == 0
        assert data["admitted"] == 0

    # 6.2.4
    def test_zero_contacted(self, client_a, db_session):
        _make_lead(db_session, status="New Lead")
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel")
        data = resp.json()
        assert data["contacted"] == 0
        assert data["conversion_rates"]["contact_to_vob"] == 0

    # 6.2.5
    def test_zero_vob_verified(self, client_a, db_session):
        _make_lead(db_session, status="contacted", vob_verified=False)
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel")
        data = resp.json()
        assert data["vob_verified"] == 0
        assert data["conversion_rates"]["vob_to_admit"] == 0

    # 6.2.6
    def test_date_range_filter(self, client_a, db_session):
        _make_lead(db_session, lead_created_at=datetime(2026, 1, 15), status="qualified")
        _make_lead(db_session, lead_created_at=datetime(2026, 3, 15), status="qualified")
        db_session.commit()
        resp = client_a.get("/crm/analytics/funnel", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200
        assert resp.json()["total_leads"] == 1


class TestAnalyticsCampaigns:
    """6.3 GET /crm/analytics/campaigns"""

    # 6.3.1
    def test_default_request(self, client_a, db_session):
        _make_campaign(db_session)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        camp = data[0]
        assert "campaign_id" in camp
        assert "impressions" in camp
        assert "clicks" in camp
        assert "cost" in camp
        assert "conversions" in camp
        assert "ctr" in camp
        assert "conversion_rate" in camp

    # 6.3.2
    def test_filter_by_days(self, client_a, db_session):
        _make_campaign(db_session, date=datetime.now() - timedelta(days=5))
        _make_campaign(db_session, campaign_id=2002, date=datetime.now() - timedelta(days=60))
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns", params={"days": 30})
        assert resp.status_code == 200

    # 6.3.3
    def test_filter_by_date_range(self, client_a, db_session):
        _make_campaign(db_session, date=datetime(2026, 1, 15))
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    # 6.3.4
    def test_filter_by_campaign_ids(self, client_a, db_session):
        _make_campaign(db_session, campaign_id=123)
        _make_campaign(db_session, campaign_id=456)
        _make_campaign(db_session, campaign_id=789)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns", params={"campaign_ids": "123,456"})
        assert resp.status_code == 200
        ids = [c["campaign_id"] for c in resp.json()]
        assert 789 not in ids

    # 6.3.5
    def test_sorted_by_cost_desc(self, client_a, db_session):
        _make_campaign(db_session, campaign_id=1, cost_micros=1_000_000)
        _make_campaign(db_session, campaign_id=2, cost_micros=10_000_000)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        data = resp.json()
        if len(data) >= 2:
            assert data[0]["cost"] >= data[1]["cost"]

    # 6.3.6
    def test_zero_impressions(self, client_a, db_session):
        _make_campaign(db_session, impressions=0, clicks=0)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        camp = resp.json()[0]
        assert camp["ctr"] == 0

    # 6.3.7
    def test_zero_clicks(self, client_a, db_session):
        _make_campaign(db_session, clicks=0, conversions=0.0)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        camp = resp.json()[0]
        assert camp["conversion_rate"] == 0

    # 6.3.8
    def test_zero_conversions(self, client_a, db_session):
        _make_campaign(db_session, conversions=0.0)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        camp = resp.json()[0]
        assert camp["cost_per_conversion"] is None

    # 6.3.9
    def test_cost_micros_conversion(self, client_a, db_session):
        _make_campaign(db_session, cost_micros=5_000_000)
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        assert resp.json()[0]["cost"] == 5.0

    # 6.3.10
    def test_no_campaign_data(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/campaigns")
        assert resp.status_code == 200
        assert resp.json() == []


class TestCallAnalytics:
    """6.4 GET /crm/analytics/call-analytics"""

    # 6.4.1
    def test_duration_by_campaign(self, client_a, db_session):
        camp = _make_campaign(db_session, campaign_id=5001)
        _make_call(db_session, campaign_id=5001, call_duration_seconds=120)
        _make_call(db_session, campaign_id=5001, call_duration_seconds=180)
        db_session.commit()
        resp = client_a.get("/crm/analytics/call-analytics")
        assert resp.status_code == 200
        data = resp.json()
        assert "duration_by_campaign" in data
        assert "answer_rate_by_hour" in data
        assert "duration_admission_correlation" in data

    # 6.4.4
    def test_no_calls(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/call-analytics")
        assert resp.status_code == 200
        data = resp.json()
        assert data["duration_by_campaign"] == []
        assert data["answer_rate_by_hour"] == []
        assert data["duration_admission_correlation"] == []

    # 6.4.5
    def test_date_range_filter(self, client_a, db_session):
        camp = _make_campaign(db_session, campaign_id=5002)
        _make_call(db_session, campaign_id=5002, call_datetime=datetime(2026, 1, 15))
        db_session.commit()
        resp = client_a.get("/crm/analytics/call-analytics", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200


class TestGeographicAnalytics:
    """6.5 GET /crm/analytics/geographic"""

    # 6.5.1
    def test_state_analytics(self, client_a, db_session):
        _make_call(db_session, state="FL", call_duration_seconds=60)
        _make_call(db_session, state="FL", call_duration_seconds=120)
        _make_call(db_session, state="CA", call_duration_seconds=90)
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic")
        assert resp.status_code == 200
        data = resp.json()
        assert "states" in data
        assert "top_cities" in data
        assert "total_states" in data

    # 6.5.2
    def test_city_analytics(self, client_a, db_session):
        _make_call(db_session, state="FL", city="Miami", call_duration_seconds=60)
        _make_call(db_session, state="FL", city="Tampa", call_duration_seconds=120)
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic")
        data = resp.json()
        assert len(data["top_cities"]) >= 1

    # 6.5.3
    def test_state_name_mapping(self, client_a, db_session):
        _make_call(db_session, state="FL", call_duration_seconds=60)
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic")
        states = resp.json()["states"]
        fl_state = next((s for s in states if s["state"] == "FL"), None)
        assert fl_state is not None
        assert fl_state["state_name"] == "Florida"

    # 6.5.4
    def test_no_geographic_data(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic")
        assert resp.status_code == 200
        data = resp.json()
        assert data["states"] == []
        assert data["top_cities"] == []

    # 6.5.5
    def test_date_range_filter(self, client_a, db_session):
        _make_call(db_session, state="FL", call_datetime=datetime(2026, 1, 15))
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic", params={
            "date_from": "2026-01-01T00:00:00",
            "date_to": "2026-01-31T23:59:59",
        })
        assert resp.status_code == 200


# ===========================================================================
# SECTION 7: Filter Endpoints
# ===========================================================================

class TestFilterEndpoints:
    """7.x GET /crm/filters/*"""

    # 7.1
    def test_get_statuses(self, client_a, db_session):
        _make_lead(db_session, status="new")
        _make_lead(db_session, status="qualified")
        db_session.commit()
        resp = client_a.get("/crm/filters/statuses")
        assert resp.status_code == 200
        data = resp.json()
        assert "new" in data
        assert "qualified" in data

    # 7.2
    def test_get_sources(self, client_a, db_session):
        _make_lead(db_session, lead_source="google_ads")
        _make_lead(db_session, lead_source="manual")
        db_session.commit()
        resp = client_a.get("/crm/filters/sources")
        assert resp.status_code == 200
        data = resp.json()
        assert "google_ads" in data
        assert "manual" in data

    # 7.3
    def test_get_call_outcomes(self, client_a, db_session):
        _make_call(db_session, call_outcome="Answered")
        _make_call(db_session, call_outcome="Voicemail")
        db_session.commit()
        resp = client_a.get("/crm/filters/call-outcomes")
        assert resp.status_code == 200
        data = resp.json()
        assert "Answered" in data
        assert "Voicemail" in data

    # 7.4
    def test_no_data_statuses(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/filters/statuses")
        assert resp.status_code == 200
        assert resp.json() == []

    # 7.5
    def test_no_data_sources(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/filters/sources")
        assert resp.status_code == 200
        assert resp.json() == []

    # 7.6
    def test_no_data_outcomes(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/filters/call-outcomes")
        assert resp.status_code == 200
        assert resp.json() == []


# ===========================================================================
# SECTION 8: VOB / B.E.N. Eligibility
# ===========================================================================

# ── Helper: create B.E.N. test data ──────────────────────────────────────

def _make_ben_patient(db_session, org_id=ORG_A_ID, **overrides):
    import uuid
    from datetime import date
    defaults = dict(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        first_name="John",
        last_name="Doe",
        date_of_birth=date(1990, 1, 15),
        gender="M",
        phone="5551234567",
    )
    defaults.update(overrides)
    patient = BenPatient(**defaults)
    db_session.add(patient)
    db_session.flush()
    return patient


def _make_ben_payer(db_session, **overrides):
    defaults = dict(
        id="AETNA",
        name="Aetna",
    )
    defaults.update(overrides)
    payer = BenPayer(**defaults)
    db_session.add(payer)
    db_session.flush()
    return payer


def _make_ben_policy(db_session, patient_id, org_id=ORG_A_ID, **overrides):
    import uuid
    defaults = dict(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=patient_id,
        payer_name="Aetna",
        member_id="MEM123",
    )
    defaults.update(overrides)
    policy = BenInsurancePolicy(**defaults)
    db_session.add(policy)
    db_session.flush()
    return policy


def _make_ben_check(db_session, patient_id, policy_id, org_id=ORG_A_ID, **overrides):
    import uuid
    defaults = dict(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=patient_id,
        policy_id=policy_id,
        status="success",
        is_active=True,
        coverage_status="Active",
        plan_name="Aetna PPO",
        plan_type="PPO",
        ind_deductible_total=1000.0,
        ind_deductible_remaining=500.0,
        ind_oop_max=5000.0,
        ind_oop_remaining=3000.0,
        copay_amount=25.0,
        coinsurance_percent=20,
        mh_copay=30.0,
        mh_inpatient_days_remaining=30,
        sa_copay=30.0,
        sa_detox_days_remaining=14,
        residential_days_remaining=28,
        prior_auth_required=True,
        prior_auth_phone="8001234567",
        response_received_at=datetime.now(),
        # Override ARRAY/JSONB defaults that SQLite can't handle
        tags=None,
        payer_contact_info=None,
        subscriber_address=None,
    )
    defaults.update(overrides)
    check = BenEligibilityCheck(**defaults)
    db_session.add(check)
    db_session.flush()
    return check


class TestBenEligibility:
    """8.1 GET /crm/leads/{lead_id}/ben-eligibility"""

    # 8.1.1
    def test_lead_with_linked_patient(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        check = _make_ben_check(db_session, patient.id, policy.id)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_eligibility"] is True
        assert data["coverage_status"] == "Active"
        assert data["plan_name"] == "Aetna PPO"

    # 8.1.2
    def test_lead_phone_match(self, client_a, db_session):
        patient = _make_ben_patient(db_session, phone="5559876543")
        policy = _make_ben_policy(db_session, patient.id)
        check = _make_ben_check(db_session, patient.id, policy.id)
        lead = _make_lead(db_session, contact_phone="5559876543")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_eligibility"] is True

    # 8.1.4
    def test_no_patient_match(self, client_a, db_session):
        lead = _make_lead(db_session, contact_phone="0000000000")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        assert resp.json()["has_eligibility"] is False

    # 8.1.5
    def test_patient_no_eligibility_check(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_eligibility"] is False
        assert data["total_checks"] == 0

    # 8.1.6
    def test_patient_with_failed_check_only(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        _make_ben_check(db_session, patient.id, policy.id, status="error", is_active=False)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        assert resp.json()["has_eligibility"] is False

    # 8.1.7
    def test_multiple_checks_latest_returned(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        _make_ben_check(db_session, patient.id, policy.id,
                        plan_name="Old Plan",
                        response_received_at=datetime(2026, 1, 1))
        _make_ben_check(db_session, patient.id, policy.id,
                        plan_name="Latest Plan",
                        response_received_at=datetime(2026, 2, 1))
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        assert resp.json()["plan_name"] == "Latest Plan"

    # 8.1.8
    def test_insurance_policy_lookup(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id,
                                  member_id="MEM999", group_number="GRP555")
        check = _make_ben_check(db_session, patient.id, policy.id)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        data = resp.json()
        assert data["member_id"] == "MEM999"

    # 8.1.10
    def test_non_existent_lead(self, client_a, db_session):
        db_session.commit()
        resp = client_a.get("/crm/leads/999999/ben-eligibility")
        assert resp.status_code == 404

    # 8.1.11
    def test_lead_with_no_phone(self, client_a, db_session):
        lead = _make_lead(db_session, contact_phone=None)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        assert resp.status_code == 200
        assert resp.json()["has_eligibility"] is False

    # 8.1.13
    def test_eligibility_fields_accuracy(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        check = _make_ben_check(db_session, patient.id, policy.id,
                                ind_deductible_remaining=500.0,
                                ind_oop_remaining=3000.0,
                                copay_amount=25.0,
                                coinsurance_percent=20)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        data = resp.json()
        assert data["ind_deductible_remaining"] == 500.0
        assert data["ind_oop_remaining"] == 3000.0
        assert data["copay_amount"] == 25.0
        assert data["coinsurance_percent"] == 20.0

    # 8.1.14
    def test_mh_sa_fields(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        check = _make_ben_check(db_session, patient.id, policy.id,
                                mh_copay=30.0,
                                mh_inpatient_days_remaining=30,
                                sa_copay=30.0,
                                sa_detox_days_remaining=14,
                                residential_days_remaining=28)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        data = resp.json()
        assert data["mh_copay"] == 30.0
        assert data["mh_inpatient_days_remaining"] == 30
        assert data["sa_copay"] == 30.0
        assert data["sa_detox_days_remaining"] == 14
        assert data["residential_days_remaining"] == 28

    # 8.1.15
    def test_prior_auth_fields(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        check = _make_ben_check(db_session, patient.id, policy.id,
                                prior_auth_required=True,
                                prior_auth_phone="8001234567")
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        data = resp.json()
        assert data["prior_auth_required"] is True
        assert data["prior_auth_phone"] == "8001234567"

    # 8.1.16
    def test_total_checks_count(self, client_a, db_session):
        patient = _make_ben_patient(db_session)
        policy = _make_ben_policy(db_session, patient.id)
        _make_ben_check(db_session, patient.id, policy.id, status="success")
        _make_ben_check(db_session, patient.id, policy.id, status="success")
        _make_ben_check(db_session, patient.id, policy.id, status="error", is_active=False)
        lead = _make_lead(db_session, ben_patient_id=patient.id)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/ben-eligibility")
        data = resp.json()
        assert data["total_checks"] == 3


class TestRunVobCheck:
    """8.2 POST /crm/leads/{lead_id}/run-vob-check"""

    # 8.2.7
    def test_invalid_date_of_birth_format(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/run-vob-check", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "01/15/1990",
            "payer_id": "AETNA",
            "payer_name": "Aetna",
            "member_id": "MEM123",
        })
        assert resp.status_code == 400
        assert "date_of_birth" in resp.json()["detail"].lower()

    # 8.2.12
    def test_non_existent_lead(self, client_a, db_session):
        db_session.commit()
        resp = client_a.post("/crm/leads/999999/run-vob-check", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
            "payer_id": "AETNA",
            "payer_name": "Aetna",
            "member_id": "MEM123",
        })
        assert resp.status_code == 404

    # 8.2.14
    def test_missing_required_fields(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/run-vob-check", json={
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 422

    # 8.2.1 + 8.2.2 + 8.2.6 — Successful VOB check with mocked Stedi
    def test_successful_vob_check_mocked(self, client_a, db_session):
        lead = _make_lead(db_session, contact_phone="5551234567")
        db_session.commit()
        mock_response = ({}, {})
        mock_parsed = {
            "status": "success",
            "is_active": True,
            "coverage_status": "Active",
            "plan_name": "Aetna PPO",
            "plan_type": "PPO",
            "ind_deductible_remaining": 500.0,
            "ind_oop_remaining": 3000.0,
            "copay_amount": 25.0,
            "coinsurance_percent": 20,
            "prior_auth_required": False,
            "payer_name_from_response": "Aetna Inc",
        }
        with patch("app.services.stedi_service.stedi_service") as mock_stedi:
            mock_stedi.check_eligibility = _async_return(mock_response)
            mock_stedi.parse_response.return_value = mock_parsed
            resp = client_a.post(f"/crm/leads/{lead.id}/run-vob-check", json={
                "first_name": "John",
                "last_name": "Doe",
                "date_of_birth": "1990-01-15",
                "gender": "M",
                "payer_id": "AETNA",
                "payer_name": "Aetna",
                "member_id": "MEM123",
            })
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["is_active"] is True
        assert data["coverage_status"] == "Active"

    # 8.2.13 — Stedi API failure
    def test_stedi_api_failure(self, client_a, db_session):
        lead = _make_lead(db_session, contact_phone="5551234567")
        db_session.commit()
        with patch("app.services.stedi_service.stedi_service") as mock_stedi:
            mock_stedi.check_eligibility = _async_raise(Exception("Stedi timeout"))
            resp = client_a.post(f"/crm/leads/{lead.id}/run-vob-check", json={
                "first_name": "John",
                "last_name": "Doe",
                "date_of_birth": "1990-01-15",
                "payer_id": "AETNA",
                "payer_name": "Aetna",
                "member_id": "MEM123",
            })
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert data["error_message"] is not None


# ── Async mock helpers ────────────────────────────────────────────────────

def _async_return(value):
    """Return an async function that returns *value*."""
    async def _inner(*args, **kwargs):
        return value
    return _inner


def _async_raise(exc):
    """Return an async function that raises *exc*."""
    async def _inner(*args, **kwargs):
        raise exc
    return _inner


# ===========================================================================
# SECTION 17: Cross-Cutting / Edge Cases
# ===========================================================================

class TestAuthEdgeCases:
    """17.1 Authentication & Authorization"""

    # 17.1.1
    def test_crm_endpoints_require_auth(self, unauth_client, db_session):
        db_session.commit()
        endpoints = [
            ("GET", "/crm/leads"),
            ("GET", "/crm/leads/deleted"),
            ("POST", "/crm/leads"),
            ("GET", "/crm/analytics/overview"),
            ("GET", "/crm/analytics/funnel"),
            ("GET", "/crm/filters/statuses"),
        ]
        for method, path in endpoints:
            resp = unauth_client.request(method, path)
            assert resp.status_code == 401, f"{method} {path} should be 401, got {resp.status_code}"

    # 17.1.2
    def test_expired_jwt(self, db_session, seed_users):
        user = seed_users["user_a"]
        def _override():
            try:
                yield db_session
            finally:
                pass
        app.dependency_overrides[get_db] = _override
        token = create_access_token(data={"sub": user.id}, expires_delta=timedelta(seconds=-1))
        client = TestClient(app)
        client.headers.update({"Authorization": f"Bearer {token}"})
        resp = client.get("/crm/leads")
        assert resp.status_code == 401
        app.dependency_overrides.clear()

    # 17.1.3
    def test_malformed_jwt(self, db_session, seed_users):
        def _override():
            try:
                yield db_session
            finally:
                pass
        app.dependency_overrides[get_db] = _override
        client = TestClient(app)
        client.headers.update({"Authorization": "Bearer not.a.valid.token"})
        resp = client.get("/crm/leads")
        assert resp.status_code == 401
        app.dependency_overrides.clear()


class TestDataIntegrity:
    """17.2 Data Integrity"""

    # 17.2.4
    def test_unicode_handling(self, client_a, db_session):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual",
            "contact_name": "José O'Brien 日本語 🎉",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "José" in data["contact_name"]
        assert "O'Brien" in data["contact_name"]

    # 17.2.5
    def test_very_long_field_values(self, client_a, db_session):
        long_notes = "X" * 50000
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual",
            "notes": long_notes,
        })
        assert resp.status_code == 200
        lead_id = resp.json()["id"]
        detail = client_a.get(f"/crm/leads/{lead_id}").json()
        assert len(detail["notes"]) == 50000

    # 17.2.6
    def test_null_vs_empty_string(self, client_a, db_session):
        lead = _make_lead(db_session, notes="original")
        db_session.commit()
        # Set to empty string
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"notes": ""})
        assert resp.status_code == 200
        assert resp.json()["notes"] == ""

    # 17.2.7
    def test_numeric_precision(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"deductible": 1234.56, "copay": 25.99})
        assert resp.status_code == 200
        data = resp.json()
        assert data["deductible"] == 1234.56
        assert data["copay"] == 25.99

    # 17.2.8
    def test_jsonb_custom_fields(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        complex_fields = {"nested": {"a": [1, 2, 3]}, "key": "value with 'quotes'"}
        resp = client_a.patch(f"/crm/leads/{lead.id}/status",
                              json={"custom_fields": complex_fields})
        assert resp.status_code == 200
        cf = resp.json()["custom_fields"]
        if isinstance(cf, str):
            import json as _json
            cf = _json.loads(cf)
        assert cf["key"] == "value with 'quotes'"


class TestErrorHandling:
    """17.4 Error Handling"""

    # 17.4.7
    def test_malformed_request_body(self, client_a):
        resp = client_a.post("/crm/leads", content=b"not json",
                             headers={"Content-Type": "application/json"})
        assert resp.status_code == 422

    # 17.4.8
    def test_sql_injection_attempt(self, client_a, db_session):
        _make_lead(db_session, contact_name="Normal Lead")
        db_session.commit()
        resp = client_a.get("/crm/leads",
                            params={"search": "'; DROP TABLE crm_enhancement; --"})
        assert resp.status_code == 200

    # 17.4.9
    def test_xss_in_lead_fields(self, client_a, db_session):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual",
            "notes": "<script>alert('xss')</script>",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "<script>" in data["notes"]


class TestEndToEndFlows:
    """17.5 Integration End-to-End Flows (subset)"""

    # 17.5.7
    def test_delete_restore_update_cycle(self, client_a, db_session):
        resp = client_a.post("/crm/leads", json={"lead_source": "manual"})
        assert resp.status_code == 200
        lead_id = resp.json()["id"]

        # Delete
        resp = client_a.delete(f"/crm/leads/{lead_id}")
        assert resp.status_code == 200

        # Restore
        resp = client_a.post(f"/crm/leads/{lead_id}/restore")
        assert resp.status_code == 200
        assert resp.json()["is_deleted"] is False

        # Update
        resp = client_a.patch(f"/crm/leads/{lead_id}/status",
                              json={"status": "qualified"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "qualified"

    # 17.5.9
    def test_analytics_reflect_changes(self, client_a, db_session):
        for _ in range(5):
            _make_lead(db_session, status="new")
        for _ in range(3):
            _make_lead(db_session, status="admitted", admitted=True)
        db_session.commit()
        resp = client_a.get("/crm/analytics/overview")
        data = resp.json()
        assert data["total_leads"] == 8
        assert data["admitted_count"] == 3

    # 17.5.10
    def test_geographic_analytics_after_calls(self, client_a, db_session):
        _make_call(db_session, state="FL", call_duration_seconds=120)
        _make_call(db_session, state="CA", call_duration_seconds=90)
        db_session.commit()
        resp = client_a.get("/crm/analytics/geographic")
        data = resp.json()
        state_codes = [s["state"] for s in data["states"]]
        assert "FL" in state_codes
        assert "CA" in state_codes


# ===========================================================================
# SECTION 18: Facility JSONB Flags (Multi-Org)
# ===========================================================================

class TestFacilityJsonbFlags:
    """18. facility_vob_flags / facility_admit_alerts JSONB merge behavior."""

    # 18.1 — Set facility_vob_flags via JSONB
    def test_set_facility_vob_flags(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_vob_flags": {"maple_moon": True, "nectar": False}},
        )
        assert resp.status_code == 200
        flags = resp.json()["facility_vob_flags"]
        if isinstance(flags, str):
            import json as _json
            flags = _json.loads(flags)
        assert flags["maple_moon"] is True
        assert flags["nectar"] is False

    # 18.2 — JSONB merge preserves existing keys
    def test_facility_vob_flags_merge(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()

        # First update: set maple_moon
        client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_vob_flags": {"maple_moon": True}},
        )
        # Second update: set nectar (should not overwrite maple_moon)
        resp = client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_vob_flags": {"nectar": True}},
        )
        assert resp.status_code == 200
        flags = resp.json()["facility_vob_flags"]
        if isinstance(flags, str):
            import json as _json
            flags = _json.loads(flags)
        assert flags.get("maple_moon") is True
        assert flags.get("nectar") is True

    # 18.3 — Set facility_admit_alerts via JSONB
    def test_set_facility_admit_alerts(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_admit_alerts": {"west_hollywood": True}},
        )
        assert resp.status_code == 200
        alerts = resp.json()["facility_admit_alerts"]
        if isinstance(alerts, str):
            import json as _json
            alerts = _json.loads(alerts)
        assert alerts["west_hollywood"] is True

    # 18.4 — Admit alerts JSONB merge
    def test_facility_admit_alerts_merge(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()

        client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_admit_alerts": {"maple_moon": True}},
        )
        resp = client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"facility_admit_alerts": {"mindfree": True}},
        )
        assert resp.status_code == 200
        alerts = resp.json()["facility_admit_alerts"]
        if isinstance(alerts, str):
            import json as _json
            alerts = _json.loads(alerts)
        assert alerts.get("maple_moon") is True
        assert alerts.get("mindfree") is True

    # 18.5 — Legacy boolean fields still work via dynamic setattr
    def test_legacy_boolean_fields_still_work(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.patch(
            f"/crm/leads/{lead.id}/status",
            json={"live_vob_maple_moon": True},
        )
        assert resp.status_code == 200
        assert resp.json()["live_vob_maple_moon"] is True


# ===========================================================================
# SECTION 19: Data Completeness Indicators
# ===========================================================================

class TestDataCompleteness:
    """19. data_completeness on lead detail endpoint."""

    # 19.1 — Empty lead has low completeness
    def test_empty_lead_completeness(self, client_a, db_session):
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc is not None
        assert dc["has_gclid"] is False
        assert dc["has_campaign_match"] is False
        assert dc["has_contact_info"] is False
        assert dc["completeness_score"] == 0

    # 19.2 — Lead with gclid + campaign has partial completeness
    def test_partial_completeness(self, client_a, db_session):
        lead = _make_lead(db_session, gclid="CL123abc", campaign_id=999)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc["has_gclid"] is True
        assert dc["has_campaign_match"] is True
        assert dc["completeness_score"] >= 2

    # 19.3 — Lead with contact info
    def test_contact_info_completeness(self, client_a, db_session):
        lead = _make_lead(db_session, contact_name="John Doe", contact_phone="5551234567")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc["has_contact_info"] is True

    # 19.4 — Lead with SF match (ben_patient_id)
    def test_sf_match_completeness(self, client_a, db_session):
        lead = _make_lead(db_session, ben_patient_id="abc-123-def")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc["has_sf_lead_match"] is True

    # 19.5 — Lead with call data (GCLID match)
    def test_call_data_completeness(self, client_a, db_session):
        gclid = "CL-test-call-match"
        lead = _make_lead(db_session, gclid=gclid)
        _make_call(db_session, gclid=gclid)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc["has_call_data"] is True

    # 19.6 — Full completeness (all 5 indicators)
    def test_full_completeness(self, client_a, db_session):
        gclid = "CL-full-complete"
        lead = _make_lead(
            db_session,
            gclid=gclid,
            campaign_id=42,
            ben_patient_id="pat-xyz",
            contact_name="Jane",
            contact_phone="5559876543",
        )
        _make_call(db_session, gclid=gclid)
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200
        dc = resp.json()["data_completeness"]
        assert dc["completeness_score"] == 5

    # 19.7 — List endpoint has completeness_score
    def test_list_completeness_score(self, client_a, db_session):
        _make_lead(db_session, gclid="CL-list", campaign_id=10)
        db_session.commit()
        resp = client_a.get("/crm/leads")
        assert resp.status_code == 200
        leads = resp.json()["leads"]
        assert len(leads) > 0
        assert leads[0]["completeness_score"] is not None


# ===========================================================================
# SECTION 20: Patient Inquiry Fields + My Leads Dashboard (migration 115)
# ===========================================================================


class TestPatientInquiryFields:
    """New lead-create flow must persist qualifying_factors + how_did_you_hear + labels."""

    def test_create_with_qualifying_factors(self, client_a, db_session):
        payload = {
            "lead_source": "website",
            "contact_name": "Test Patient",
            "contact_phone": "5551230000",
            "qualifying_factors": ["calling_for_self", "wants_inpatient"],
            "how_did_you_hear": "friend recommended",
        }
        resp = client_a.post("/crm/leads", json=payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["qualifying_factors"] == ["calling_for_self", "wants_inpatient"]
        assert body["how_did_you_hear"] == "friend recommended"

    def test_qualifying_factors_default_empty(self, client_a, db_session):
        resp = client_a.post("/crm/leads", json={
            "lead_source": "manual", "contact_name": "Plain", "contact_phone": "5551230001",
        })
        assert resp.status_code == 200
        assert resp.json().get("qualifying_factors") in ([], None)


class TestMyLeadsDashboard:
    """GET /crm/leads/my must return bucketed counts + page of leads."""

    def test_empty_returns_zero_counts(self, client_a):
        resp = client_a.get("/crm/leads/my")
        assert resp.status_code == 200
        body = resp.json()
        assert body["buckets"]["total"] == 0
        assert body["leads"] == []

    def test_buckets_no_activity_and_overdue(self, client_a, db_session, seed_users):
        user_a = seed_users["user_a"]
        # no_activity: no last_activity_at, no next_follow_up_at
        _make_lead(db_session, lead_owner_user_id=user_a.id)
        # overdue: next_follow_up_at in the past
        _make_lead(
            db_session,
            lead_owner_user_id=user_a.id,
            next_follow_up_at=datetime.now() - timedelta(days=2),
        )
        # upcoming: future follow-up (but within the year filter)
        _make_lead(
            db_session,
            lead_owner_user_id=user_a.id,
            next_follow_up_at=datetime.now() + timedelta(days=5),
        )
        db_session.commit()

        resp = client_a.get("/crm/leads/my", params={"created": "year"})
        assert resp.status_code == 200, resp.text
        b = resp.json()["buckets"]
        assert b["total"] == 3
        assert b["no_activity"] == 1
        assert b["overdue"] == 1
        assert b["upcoming"] == 1

    def test_bucket_filter_returns_only_that_bucket(self, client_a, db_session, seed_users):
        user_a = seed_users["user_a"]
        _make_lead(db_session, lead_owner_user_id=user_a.id)  # no_activity
        _make_lead(
            db_session,
            lead_owner_user_id=user_a.id,
            next_follow_up_at=datetime.now() - timedelta(days=1),
        )  # overdue
        db_session.commit()

        resp = client_a.get("/crm/leads/my", params={"bucket": "overdue", "created": "year"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert len(body["leads"]) == 1

    def test_owner_scope_me_excludes_other_users_leads(self, client_a, db_session, seed_users):
        _make_lead(db_session)  # no owner → should NOT appear for owner=me
        db_session.commit()
        resp = client_a.get("/crm/leads/my", params={"owner": "me"})
        assert resp.status_code == 200
        assert resp.json()["buckets"]["total"] == 0

    def test_invalid_bucket_returns_400(self, client_a):
        resp = client_a.get("/crm/leads/my", params={"bucket": "bogus"})
        assert resp.status_code == 400


class TestBulkLeadLabel:
    """POST /crm/leads/bulk/assign-label adds a label to many leads."""

    def test_assign_label_to_multiple(self, client_a, db_session):
        ids = [_make_lead(db_session).id for _ in range(3)]
        db_session.commit()
        resp = client_a.post(
            "/crm/leads/bulk/assign-label",
            json={"lead_ids": ids, "tag": "VIP"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["updated_count"] == 3

        for lid in ids:
            lead = db_session.query(CRMEnhancement).filter(CRMEnhancement.id == lid).first()
            assert "VIP" in (lead.labels or [])

    def test_label_not_duplicated(self, client_a, db_session):
        lead = _make_lead(db_session, labels=["VIP"])
        db_session.commit()
        resp = client_a.post(
            "/crm/leads/bulk/assign-label",
            json={"lead_ids": [lead.id], "tag": "VIP"},
        )
        assert resp.status_code == 200
        assert resp.json()["updated_count"] == 0  # already had it


class TestBulkLeadEmail:
    """POST /crm/leads/bulk/send-email stubs — queued = those with email."""

    def test_queue_counts_only_leads_with_email(self, client_a, db_session):
        with_email = _make_lead(db_session, contact_email="a@example.com")
        without_email = _make_lead(db_session, contact_email=None)
        db_session.commit()
        resp = client_a.post(
            "/crm/leads/bulk/send-email",
            json={
                "lead_ids": [with_email.id, without_email.id],
                "subject": "Follow up",
                "body": "Hello",
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["queued_count"] == 1
        assert body["skipped_no_email"] == 1


# ===========================================================================
# SECTION 21: Saved List Views CRUD
# ===========================================================================


class TestListViews:
    """GET/POST/PATCH/DELETE /crm/list-views"""

    def test_list_empty(self, client_a):
        resp = client_a.get("/crm/list-views")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_create_and_list(self, client_a):
        payload = {
            "name": "My Test View",
            "filter_json": {"status": "new"},
            "column_config": ["name", "phone", "status"],
        }
        resp = client_a.post("/crm/list-views", json=payload)
        assert resp.status_code == 200, resp.text
        view = resp.json()
        assert view["name"] == "My Test View"
        assert view["filter_json"]["status"] == "new"

        # List should return it
        resp2 = client_a.get("/crm/list-views")
        assert len(resp2.json()) == 1

    def test_update_view(self, client_a):
        resp = client_a.post("/crm/list-views", json={"name": "v1", "filter_json": {}})
        view_id = resp.json()["id"]

        resp2 = client_a.patch(f"/crm/list-views/{view_id}", json={"name": "v1-renamed"})
        assert resp2.status_code == 200
        assert resp2.json()["name"] == "v1-renamed"

    def test_delete_view(self, client_a):
        resp = client_a.post("/crm/list-views", json={"name": "deleteme", "filter_json": {}})
        view_id = resp.json()["id"]

        resp2 = client_a.delete(f"/crm/list-views/{view_id}")
        assert resp2.status_code == 200

        # Should be gone
        resp3 = client_a.get("/crm/list-views")
        assert len(resp3.json()) == 0

    def test_cross_org_cannot_update(self, client_a, client_b):
        resp = client_a.post("/crm/list-views", json={"name": "a-view", "filter_json": {}})
        view_id = resp.json()["id"]

        resp2 = client_b.patch(f"/crm/list-views/{view_id}", json={"name": "hijack"})
        assert resp2.status_code == 403


# ===========================================================================
# SECTION 22: Lead CSV Import
# ===========================================================================


class TestLeadCSVImport:
    """POST /crm/leads/import"""

    def test_import_basic_csv(self, client_a, db_session):
        csv_content = "Name,Phone,Email,Status\nJohn Doe,5551234567,john@example.com,new\nJane Smith,5559876543,,contacted"
        import io
        resp = client_a.post(
            "/crm/leads/import",
            files={"file": ("leads.csv", io.BytesIO(csv_content.encode()), "text/csv")},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["created"] == 2
        assert body["errors"] == []

    def test_import_skips_rows_without_contact_info(self, client_a, db_session):
        csv_content = "Name,Phone,Email\n,,\nGood Lead,5551111111,"
        import io
        resp = client_a.post(
            "/crm/leads/import",
            files={"file": ("leads.csv", io.BytesIO(csv_content.encode()), "text/csv")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["created"] == 1
        assert len(body["errors"]) == 1  # row 2 skipped

    def test_import_with_extra_columns(self, client_a, db_session):
        csv_content = "Full Name,Phone Number,City,State,How Did You Hear\nTest User,5550001111,Miami,FL,Google Search"
        import io
        resp = client_a.post(
            "/crm/leads/import",
            files={"file": ("leads.csv", io.BytesIO(csv_content.encode()), "text/csv")},
        )
        assert resp.status_code == 200
        assert resp.json()["created"] == 1
