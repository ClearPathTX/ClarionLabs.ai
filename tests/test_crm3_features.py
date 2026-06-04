"""
CRM3 Feature Tests — VOB 6-Stage Workflow, Biller Role, Disable Delete,
Refer Out, Pitch Notes, Prospect Intake Org Settings.

Validates the 12-item CRM Review Implementation Plan (docs/CRM3.md).
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-crm3-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-for-crm3")

import uuid
import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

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
    CRMEnhancement, CRMVOBRecord, CRMLeadNote, CRMPicklistValue,
    CRMLeadFile,
    CallLevelData, PowerDialerLead, AuditLog, CampaignPerformance,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck, BenPayer,
    CRMAccount, CRMContact, CRMLeadFollower,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router

# Neutralise ARRAY column defaults that break SQLite
BenEligibilityCheck.__table__.c.tags.default = None

# ── Minimal FastAPI app ───────────────────────────────────────────────────
app = FastAPI(title="CRM3 Test App")
app.include_router(crm_router)

# ── Tables required ─────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMVOBRecord.__table__,
    CRMLeadNote.__table__,
    CRMPicklistValue.__table__,
    CallLevelData.__table__,
    PowerDialerLead.__table__,
    AuditLog.__table__,
    CampaignPerformance.__table__,
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadFollower.__table__,
    CRMLeadFile.__table__,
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


@pytest.fixture
def biller_user(db_session, seed_orgs):
    """Create a biller-role user in Org A."""
    user = User(email="biller@orgalpha.com",
                hashed_password=get_password_hash("testpassword"),
                full_name="Biller User", is_active=True, role="user")
    db_session.add(user)
    db_session.flush()
    mem = OrganizationMember(id="mem-biller-001", organization_id=ORG_A_ID,
                             user_id=user.id, role="biller", status="active")
    db_session.add(mem)
    db_session.commit()
    return user


@pytest.fixture
def member_user(db_session, seed_orgs):
    """Create a member-role user in Org A."""
    user = User(email="member@orgalpha.com",
                hashed_password=get_password_hash("testpassword"),
                full_name="Member User", is_active=True, role="user")
    db_session.add(user)
    db_session.flush()
    mem = OrganizationMember(id="mem-member-001", organization_id=ORG_A_ID,
                             user_id=user.id, role="member", status="active")
    db_session.add(mem)
    db_session.commit()
    return user


def _make_client(db_session, user):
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
def client_biller(db_session, seed_users, biller_user):
    c = _make_client(db_session, biller_user)
    yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_member(db_session, seed_users, member_user):
    c = _make_client(db_session, member_user)
    yield c
    app.dependency_overrides.clear()


def _make_lead(db_session, org_id=ORG_A_ID, **overrides):
    defaults = dict(
        organization_id=org_id,
        lead_id=f"TEST-{os.urandom(6).hex()}",
        lead_source="google_ads",
        status="new",
        contact_name="Test Patient",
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


def _make_vob(db_session, lead_id, org_id=ORG_A_ID, **overrides):
    defaults = dict(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        lead_id=lead_id,
        status="sent",
        created_at=datetime.now(),
    )
    defaults.update(overrides)
    vob = CRMVOBRecord(**defaults)
    db_session.add(vob)
    db_session.flush()
    return vob


# ===========================================================================
# SECTION 1: VOB 6-Stage Workflow (CRM3 Item 3)
# ===========================================================================

class TestVOB6StageWorkflow:
    """Validate the 6-stage VOB status lifecycle."""

    def test_create_vob_with_sent_status(self, client_a, db_session):
        """Default status should be 'sent'."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/vobs", json={
            "insurance_provider": "Aetna",
            "member_id": "MEM123",
        })
        assert resp.status_code == 201
        assert resp.json()["status"] == "sent"

    def test_create_vob_rejects_old_working_status(self, client_a, db_session):
        """Old 'working' status should be rejected by validation."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/vobs", json={
            "status": "working",
        })
        assert resp.status_code == 422

    def test_create_vob_rejects_old_complete_status(self, client_a, db_session):
        """Old 'complete' status should be rejected by validation."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/vobs", json={
            "status": "complete",
        })
        assert resp.status_code == 422

    def test_update_vob_to_in_progress(self, client_a, db_session):
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="sent")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "in_progress",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "in_progress"

    def test_update_vob_to_pending_approval(self, client_a, db_session):
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="in_progress")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "pending_approval",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "pending_approval"

    def test_update_vob_to_approved(self, client_a, db_session):
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "approved",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"

    def test_update_vob_to_approved_with_funds(self, client_a, db_session):
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "approved_with_funds",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved_with_funds"

    def test_update_vob_to_denied(self, client_a, db_session):
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "denied",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "denied"

    def test_approved_syncs_lead_vob_verified(self, client_a, db_session):
        """Approving a VOB should set lead.vob_verified = True."""
        lead = _make_lead(db_session, vob_verified=False)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "approved",
        })
        db_session.refresh(lead)
        assert lead.vob_verified is True
        assert lead.vob_status == "approved"

    def test_denied_syncs_lead_vob_verified_false(self, client_a, db_session):
        """Denying a VOB should set lead.vob_verified = False."""
        lead = _make_lead(db_session, vob_verified=True)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        client_a.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "denied",
        })
        db_session.refresh(lead)
        assert lead.vob_verified is False
        assert lead.vob_status == "denied"

    def test_vob_queue_returns_new_statuses(self, client_a, db_session):
        """VOB queue should return records with 6-stage statuses."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id, status="sent")
        _make_vob(db_session, lead.id, status="in_progress")
        _make_vob(db_session, lead.id, status="approved_with_funds")
        db_session.commit()
        resp = client_a.get("/crm/vob-queue")
        assert resp.status_code == 200
        statuses = {item["status"] for item in resp.json()["vobs"]}
        assert "sent" in statuses
        assert "in_progress" in statuses
        assert "approved_with_funds" in statuses

    def test_vob_queue_filter_by_new_status(self, client_a, db_session):
        """Filter VOB queue by the new 'in_progress' status."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id, status="sent")
        _make_vob(db_session, lead.id, status="in_progress")
        db_session.commit()
        resp = client_a.get("/crm/vob-queue", params={"status": "in_progress"})
        assert resp.status_code == 200
        for item in resp.json()["vobs"]:
            assert item["status"] == "in_progress"


# ===========================================================================
# SECTION 2: Biller External User Role (CRM3 Item 5)
# ===========================================================================

class TestBillerRole:
    """Validate biller role restrictions."""

    def test_biller_can_list_vob_queue(self, client_biller, db_session):
        """Billers should be able to access VOB queue."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id)
        db_session.commit()
        resp = client_biller.get("/crm/vob-queue")
        assert resp.status_code == 200

    def test_biller_blocked_from_leads(self, client_biller, db_session):
        """Billers should be blocked from non-VOB endpoints."""
        _make_lead(db_session)
        db_session.commit()
        resp = client_biller.get("/crm/leads")
        assert resp.status_code == 403

    def test_biller_blocked_from_analytics(self, client_biller, db_session):
        """Billers should be blocked from analytics endpoints."""
        resp = client_biller.get("/crm/analytics/overview")
        assert resp.status_code == 403

    def test_biller_blocked_from_notes(self, client_biller, db_session):
        """Billers should be blocked from notes endpoints."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_biller.get(f"/crm/leads/{lead.id}/notes")
        assert resp.status_code == 403

    def test_biller_can_update_vob_to_in_progress(self, client_biller, db_session):
        """Billers can advance VOB from sent → in_progress."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="sent")
        db_session.commit()
        resp = client_biller.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "in_progress",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "in_progress"

    def test_biller_can_update_vob_to_pending_approval(self, client_biller, db_session):
        """Billers can advance VOB from in_progress → pending_approval."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="in_progress")
        db_session.commit()
        resp = client_biller.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "pending_approval",
        })
        assert resp.status_code == 200

    def test_biller_cannot_approve_vob(self, client_biller, db_session):
        """Billers cannot approve VOBs — manager-only action."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_biller.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "approved",
        })
        assert resp.status_code == 403

    def test_biller_cannot_deny_vob(self, client_biller, db_session):
        """Billers cannot deny VOBs — manager-only action."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_biller.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "denied",
        })
        assert resp.status_code == 403

    def test_biller_cannot_reopen_finalized_vob(self, client_biller, db_session):
        """Billers cannot reopen an approved/denied VOB."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="approved")
        db_session.commit()
        resp = client_biller.patch(f"/crm/leads/{lead.id}/vobs/{vob.id}", json={
            "status": "in_progress",
        })
        assert resp.status_code == 403

    def test_biller_cannot_delete_vob(self, client_biller, db_session):
        """Billers should not be able to delete VOB records."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id, status="sent")
        db_session.commit()
        resp = client_biller.delete(f"/crm/leads/{lead.id}/vobs/{vob.id}")
        assert resp.status_code == 403

    def test_biller_blocked_from_lead_files(self, client_biller, db_session):
        """Billers should be blocked from lead-level file endpoints."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_biller.get(f"/crm/leads/{lead.id}/files")
        assert resp.status_code == 403

    def test_biller_can_list_vob_files(self, client_biller, db_session):
        """Billers should be able to list files on VOB records."""
        lead = _make_lead(db_session)
        vob = _make_vob(db_session, lead.id)
        db_session.commit()
        resp = client_biller.get(f"/crm/leads/{lead.id}/vob-records/{vob.id}/files")
        assert resp.status_code == 200


# ===========================================================================
# SECTION 3: Disable Delete — Enforce Disposition (CRM3 Item 2)
# ===========================================================================

class TestDisableDelete:
    """Validate per-org disable_lead_delete setting."""

    def _set_org_setting(self, db_session, org_id, disable_delete):
        """Set the org's CRM settings via the ORM.

        Earlier revisions used raw SQL to dodge a Postgres JSONB-mutation
        gotcha. Tests run on SQLite (where the column is plain TEXT) so
        direct ORM assignment is fine — and avoids a SQLAlchemy 2.0 +
        SQLite parameter-binding issue with `text(...)` + a dict that
        was silently dropping the params (sqlite3.ProgrammingError:
        "current statement uses 2, 0 supplied").
        """
        org = db_session.query(Organization).filter(Organization.id == org_id).first()
        org.settings = {"crm": {"disable_lead_delete": disable_delete}}
        db_session.commit()
        db_session.expire_all()

    def test_delete_allowed_by_default(self, client_a, db_session, seed_orgs):
        """Delete should work when disable_lead_delete is not set."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200

    def test_delete_blocked_when_disabled(self, client_a, db_session, seed_orgs):
        """Delete should return 403 when org has disable_lead_delete=True."""
        self._set_org_setting(db_session, ORG_A_ID, True)
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 403
        assert "disposition" in resp.json()["detail"].lower()

    def test_bulk_delete_blocked_when_disabled(self, client_a, db_session, seed_orgs):
        """Bulk delete should also be blocked."""
        self._set_org_setting(db_session, ORG_A_ID, True)
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.request("DELETE", "/crm/leads/bulk", json={
            "lead_ids": [lead.id],
        })
        assert resp.status_code == 403

    def test_delete_re_enabled(self, client_a, db_session, seed_orgs):
        """Delete should work again after setting is turned off."""
        self._set_org_setting(db_session, ORG_A_ID, True)
        lead = _make_lead(db_session)
        db_session.commit()
        # Blocked
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 403
        # Re-enable
        self._set_org_setting(db_session, ORG_A_ID, False)
        resp = client_a.delete(f"/crm/leads/{lead.id}")
        assert resp.status_code == 200


# ===========================================================================
# SECTION 4: Refer Out (CRM3 Item 9)
# ===========================================================================

class TestReferOut:
    """Validate the refer-out endpoint."""

    def test_refer_out_success(self, client_a, db_session):
        """Should set referral fields and return 200."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/refer-out", json={
            "referral_org": "ClearPath TX",
            "representative": "John Doe",
            "note": "Not a fit for our facility",
            "reason": "Wrong insurance type",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_refer_out"] is True
        assert data["outbound_referral_org"] == "ClearPath TX"
        assert data["outbound_representative"] == "John Doe"

    def test_refer_out_sets_lead_fields(self, client_a, db_session):
        """Should update the lead record's referral fields."""
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.post(f"/crm/leads/{lead.id}/refer-out", json={
            "referral_org": "Sunrise Recovery",
        })
        db_session.refresh(lead)
        assert lead.is_refer_out is True
        assert lead.outbound_referral_org == "Sunrise Recovery"

    def test_refer_out_creates_system_note(self, client_a, db_session):
        """Should create a system note on the lead timeline."""
        lead = _make_lead(db_session)
        db_session.commit()
        client_a.post(f"/crm/leads/{lead.id}/refer-out", json={
            "referral_org": "Recovery Center",
        })
        notes = db_session.query(CRMLeadNote).filter(
            CRMLeadNote.lead_id == lead.id,
            CRMLeadNote.note_type == "system",
        ).all()
        assert len(notes) >= 1
        assert "Recovery Center" in notes[-1].content

    def test_refer_out_requires_referral_org(self, client_a, db_session):
        """Should reject without referral_org."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/refer-out", json={})
        assert resp.status_code == 422

    def test_refer_out_404_for_nonexistent_lead(self, client_a, db_session):
        """Should return 404 for nonexistent lead."""
        resp = client_a.post("/crm/leads/99999/refer-out", json={
            "referral_org": "Test",
        })
        assert resp.status_code in (403, 404)


# ===========================================================================
# SECTION 5: Pitch Notes (CRM3 Item 10)
# ===========================================================================

class TestPitchNotes:
    """Validate pitch note creation and recent endpoint."""

    def test_create_pitch_note(self, client_a, db_session):
        """Should create a note with type='pitch_note'."""
        lead = _make_lead(db_session)
        db_session.commit()
        resp = client_a.post(f"/crm/leads/{lead.id}/notes", json={
            "content": "Pitched the patient on our program. Very interested.",
            "note_type": "pitch_note",
            "metadata_json": {
                "pitch_outcome": "successful",
                "patient_interest_level": "high",
                "pitcher_name": "Admin Alpha",
            },
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["note_type"] == "pitch_note"

    def test_recent_pitch_notes_endpoint(self, client_a, db_session):
        """GET /crm/pitch-notes/recent should return recent pitch notes."""
        lead = _make_lead(db_session)
        db_session.commit()
        # Create a pitch note via API
        client_a.post(f"/crm/leads/{lead.id}/notes", json={
            "content": "Pitch note content",
            "note_type": "pitch_note",
            "metadata_json": {"pitch_outcome": "callback", "pitcher_name": "Admin"},
        })
        resp = client_a.get("/crm/pitch-notes/recent")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        assert any(n["pitch_outcome"] == "callback" for n in data["notes"])

    def test_recent_pitch_notes_empty(self, client_a, db_session):
        """Should return empty list when no pitch notes exist."""
        resp = client_a.get("/crm/pitch-notes/recent")
        assert resp.status_code == 200
        assert resp.json()["total"] == 0


# ===========================================================================
# SECTION 6: Prospect Intake — Org Settings (CRM3 Item 1)
# ===========================================================================

class TestProspectIntakeOrgSettings:
    """Validate that prospect intake respects org's skip_prospect_stage setting."""

    def test_default_status_is_new(self, db_session, seed_orgs):
        """All intake lands at 'new' (2026-06-01). The legacy prospect-inbox
        workflow + skip_prospect_stage branching was retired; _get_initial_status
        now returns a flat 'new' default regardless of org setting."""
        from app.services.crm_prospect_intake import _get_initial_status
        status = _get_initial_status(db_session, ORG_A_ID)
        assert status == "new"

    def test_status_is_new_regardless_of_skip_setting(self, db_session, seed_orgs):
        """skip_prospect_stage is no longer consulted — still 'new' either way."""
        from app.services.crm_prospect_intake import _get_initial_status
        org = db_session.query(Organization).filter(Organization.id == ORG_A_ID).first()
        org.settings = {"crm": {"skip_prospect_stage": True}}
        db_session.commit()
        status = _get_initial_status(db_session, ORG_A_ID)
        assert status == "new"

    def test_create_prospect_lands_at_new(self, db_session, seed_orgs):
        """Full integration: create_prospect_from_source lands leads at 'new'
        (2026-06-01 unified intake default), regardless of skip_prospect_stage
        which is no longer consulted."""
        from app.services.crm_prospect_intake import create_prospect_from_source

        lead, action = create_prospect_from_source(
            db=db_session,
            org_id=ORG_A_ID,
            contact_name="Test Patient",
            contact_phone="5551234567",
            lead_source="CTM Inbound Call",
            attribution_channel="ctm",
        )
        assert lead.status == "new"
        assert action == "created"

        # Same result with the (now-ignored) opt-in setting flipped.
        org = db_session.query(Organization).filter(Organization.id == ORG_A_ID).first()
        org.settings = {"crm": {"skip_prospect_stage": True}}
        db_session.commit()
        lead2, action2 = create_prospect_from_source(
            db=db_session,
            org_id=ORG_A_ID,
            contact_name="Other Patient",
            contact_phone="5559876543",
            lead_source="CTM Inbound Call",
            attribution_channel="ctm",
        )
        assert lead2.status == "new"
        assert action2 == "created"


# ===========================================================================
# SECTION 7: CRM Config Endpoint (CRM3 Items 1, 2, 5)
# ===========================================================================

class TestCRMConfig:
    """Validate the GET /crm/config endpoint."""

    def test_config_returns_defaults(self, client_a, db_session):
        """Should return default config values."""
        resp = client_a.get("/crm/config")
        assert resp.status_code == 200
        data = resp.json()
        assert "skip_prospect_stage" in data
        assert "disable_lead_delete" in data
        assert "user_role" in data

    def test_config_returns_admin_role(self, client_a, db_session):
        """Admin user should get role='admin'."""
        resp = client_a.get("/crm/config")
        assert resp.json()["user_role"] == "admin"

    def test_config_returns_biller_role(self, client_biller, db_session):
        """Biller user should get role='biller'."""
        resp = client_biller.get("/crm/config")
        assert resp.json()["user_role"] == "biller"

    def test_config_reflects_org_settings(self, client_a, db_session, seed_orgs):
        """Config should reflect org-level CRM settings."""
        org = db_session.query(Organization).filter(Organization.id == ORG_A_ID).first()
        org.settings = {"crm": {"disable_lead_delete": True, "skip_prospect_stage": False}}
        db_session.commit()
        resp = client_a.get("/crm/config")
        data = resp.json()
        assert data["disable_lead_delete"] is True
        assert data["skip_prospect_stage"] is False


# ===========================================================================
# SECTION 8: Notification Service — notify_managers (CRM3 Item 7)
# ===========================================================================

class TestNotifyManagers:
    """Validate the notify_managers helper function."""

    def test_notify_managers_sends_to_admins(self, db_session, seed_orgs, seed_users):
        """notify_managers should send to all admin/owner users in the org."""
        from app.services.crm_notification_service import notify_managers

        with patch("app.services.crm_notification_service.notify_crm_event") as mock_notify:
            notify_managers(
                db_session, ORG_A_ID, "vob_pending_approval",
                title="Test", message="Test message",
                extra_data={"lead_id": 1},
            )
            # Should have been called for the admin user in org A
            assert mock_notify.call_count >= 1
            call_args = mock_notify.call_args_list[0]
            assert call_args[1]["title"] == "Test"

    def test_notify_managers_skips_other_orgs(self, db_session, seed_orgs, seed_users):
        """notify_managers for org A should not notify org B admins."""
        from app.services.crm_notification_service import notify_managers

        with patch("app.services.crm_notification_service.notify_crm_event") as mock_notify:
            notify_managers(
                db_session, ORG_A_ID, "vob_in_progress",
                title="Test", message="Test",
            )
            # All calls should be for org A users only
            for call in mock_notify.call_args_list:
                # Second positional arg is org_id
                assert call[0][1] == ORG_A_ID


# ===========================================================================
# SECTION 9: VOB PDF Download (CRM3 Item 4a)
# ===========================================================================

class TestVOBPDFDownload:
    """Validate the VOB PDF download endpoint."""

    def test_vob_pdf_endpoint_exists(self, client_a, db_session):
        """GET /crm/vob-queue/{vob_id}/pdf should exist (may 404 for missing VOB)."""
        resp = client_a.get(f"/crm/vob-queue/{uuid.uuid4()}/pdf")
        # Should be 404 (not found) not 405 (method not allowed)
        assert resp.status_code in (404, 422)


# ===========================================================================
# SECTION 10: Admit Readiness with New VOB Statuses (CRM3 Item 3)
# ===========================================================================

class TestAdmitReadiness:
    """Verify admit readiness checks use new VOB statuses."""

    def test_approved_vob_satisfies_readiness(self, client_a, db_session):
        """VOB with status='approved' should satisfy the VOB readiness check."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id, status="approved")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/admit-readiness")
        assert resp.status_code == 200
        assert resp.json()["vob_complete"] is True

    def test_approved_with_funds_satisfies_readiness(self, client_a, db_session):
        """VOB with status='approved_with_funds' should also satisfy readiness."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id, status="approved_with_funds")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/admit-readiness")
        assert resp.status_code == 200
        assert resp.json()["vob_complete"] is True

    def test_pending_vob_does_not_satisfy_readiness(self, client_a, db_session):
        """VOB with status='pending_approval' should NOT satisfy readiness."""
        lead = _make_lead(db_session)
        _make_vob(db_session, lead.id, status="pending_approval")
        db_session.commit()
        resp = client_a.get(f"/crm/leads/{lead.id}/admit-readiness")
        assert resp.status_code == 200
        assert resp.json()["vob_complete"] is False
