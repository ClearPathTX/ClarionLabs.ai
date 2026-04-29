"""
Phase 6 — Integration Tests

End-to-end flows that exercise multiple phases working together:

  1. CTM webhook → lead created → VOB added → pre-screen → cleared → admit-readiness passes → admitted
  2. @mention in note → notification dispatched to mentioned user
  3. Pitch note validation blocks bad metadata, allows good metadata
  4. Workflow rule fires send_email_blast on status change
  5. Pre-admit gate blocks admission without readiness, allows after
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-integration-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-integration")
os.environ["CTM_WEBHOOK_VALIDATION_ENABLED"] = "false"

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

# ── PostgreSQL type compat for SQLite ─────────────────────────────────────
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ── App imports ───────────────────────────────────────────────────────────
from app.db.session import Base, get_db
from app.db.crm_session import get_crm_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, AuditLog, Notification,
    CRMEnhancement, CRMLeadNote, CRMVOBRecord, CRMLeadFile,
    CRMPreScreenRecord, CRMWorkflowRule, CRMTeamGroup, CRMTeamGroupMember,
    CRMAccount, CRMContact, CRMNotificationPref, Task,
)
from app.core.security import create_access_token, get_password_hash, verify_ctm_webhook
from app.routes.crm import router as crm_router

# ── Minimal FastAPI app ──────────────────────────────────────────────────
app = FastAPI(title="Integration Test App")
app.include_router(crm_router)

# ── Tables (superset of all CRM tables) ──────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadNote.__table__,
    CRMVOBRecord.__table__,
    CRMLeadFile.__table__,
    CRMPreScreenRecord.__table__,
    CRMWorkflowRule.__table__,
    CRMTeamGroup.__table__,
    CRMTeamGroupMember.__table__,
    CRMNotificationPref.__table__,
    Task.__table__,
    Notification.__table__,
    AuditLog.__table__,
]

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


# ── Fixtures ─────────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    Base.metadata.create_all(bind=eng, tables=_TEST_TABLES)
    return eng


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for t in reversed(_TEST_TABLES):
        session.execute(t.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed(db):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org", industry="healthcare", status="active")
    db.add(org)
    db.flush()

    admin = User(email="admin@test.com", hashed_password=get_password_hash("pw"), full_name="Admin User", is_active=True, role="admin")
    clinical = User(email="clinical@test.com", hashed_password=get_password_hash("pw"), full_name="Clinical Reviewer", is_active=True, role="member")
    closer = User(email="closer@test.com", hashed_password=get_password_hash("pw"), full_name="Closer Rep", is_active=True, role="member")
    db.add_all([admin, clinical, closer])
    db.flush()

    db.add_all([
        OrganizationMember(id="mem-admin", organization_id=ORG_ID, user_id=admin.id, role="admin", status="active"),
        OrganizationMember(id="mem-clin", organization_id=ORG_ID, user_id=clinical.id, role="member", status="active"),
        OrganizationMember(id="mem-closer", organization_id=ORG_ID, user_id=closer.id, role="member", status="active"),
    ])

    # Team group for mention test
    group = CRMTeamGroup(organization_id=ORG_ID, name="Closers", created_by_user_id=admin.id, is_active=True)
    db.add(group)
    db.flush()
    db.add(CRMTeamGroupMember(group_id=group.id, user_id=closer.id))

    db.commit()
    return {"admin": admin, "clinical": clinical, "closer": closer, "group": group}


@pytest.fixture
def auth_client(db, seed):
    """Authenticated as admin."""
    def _override():
        try:
            yield db
        finally:
            pass
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_crm_db] = _override
    token = create_access_token(data={"sub": seed["admin"].id})
    with TestClient(app) as c:
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def ctm_client(db, seed):
    """Unauthenticated client for CTM webhook (bypasses CTM auth)."""
    def _override():
        try:
            yield db
        finally:
            pass
    async def _skip_ctm():
        return "test-bypass"

    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_crm_db] = _override
    app.dependency_overrides[verify_ctm_webhook] = _skip_ctm
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# =============================================================================
# TEST 1: Full admissions pipeline
# CTM webhook → lead → VOB → pre-screen → cleared → readiness check → admitted
# =============================================================================

@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_full_admissions_pipeline(mock_wf, mock_redis, ctm_client, auth_client, db, seed):
    """End-to-end: CTM call creates lead, then manual steps bring it to admitted."""

    # Step 1: CTM webhook creates lead
    resp = ctm_client.post(
        "/crm/ctm-lead-sync/webhook",
        params={"org_id": ORG_ID},
        json={
            "id": "ctm-e2e-001",
            "caller_number": "+15559876543",
            "caller_name": "Integration Patient",
            "call_status": "answered",
        },
    )
    assert resp.status_code == 200
    lead_id = resp.json()["lead_id"]

    # Step 2: Check lead exists and is not yet admittable
    readiness = auth_client.get(f"/crm/leads/{lead_id}/admit-readiness")
    assert readiness.status_code == 200
    assert readiness.json()["all_met"] is False

    # Step 3: Add VOB record and mark complete
    vob = CRMVOBRecord(
        id=str(uuid.uuid4()), organization_id=ORG_ID,
        lead_id=lead_id, status="complete", insurance_provider="Blue Cross",
    )
    db.add(vob)
    db.commit()

    # Step 4: Create pre-screen
    ps_resp = auth_client.post(
        f"/crm/leads/{lead_id}/pre-screens",
        json={"substance_history": "Opioid 3yr", "suicide_risk_level": "low"},
    )
    assert ps_resp.status_code == 201
    ps_id = ps_resp.json()["id"]

    # Step 5: Send pre-screen to clinical
    with patch("app.services.crm_notification_service.notify_crm_event"):
        send_resp = auth_client.post(
            f"/crm/leads/{lead_id}/pre-screens/{ps_id}/send-to-clinical",
            json={"assigned_clinical_user_id": seed["clinical"].id},
        )
    assert send_resp.status_code == 200
    assert send_resp.json()["status"] == "in_review"

    # Step 6: Clinical clears pre-screen → assessment_status = completed
    with patch("app.services.crm_notification_service.notify_crm_event"):
        clear_resp = auth_client.post(f"/crm/leads/{lead_id}/pre-screens/{ps_id}/clear")
    assert clear_resp.status_code == 200

    # Step 7: Upload a document
    doc = CRMLeadFile(
        id=str(uuid.uuid4()), organization_id=ORG_ID,
        lead_id=lead_id, file_name="consent.pdf",
        file_key=f"crm-files/{ORG_ID}/{lead_id}/consent.pdf",
    )
    db.add(doc)
    db.commit()

    # Step 8: Readiness should now pass
    readiness2 = auth_client.get(f"/crm/leads/{lead_id}/admit-readiness")
    assert readiness2.json()["all_met"] is True

    # Step 9: Set status to admitted — should succeed
    with patch("app.services.crm_notification_service.notify_crm_event"):
        admit_resp = auth_client.patch(
            f"/crm/leads/{lead_id}/status",
            json={"status": "admitted"},
        )
    assert admit_resp.status_code == 200
    assert admit_resp.json()["status"] == "admitted"


# =============================================================================
# TEST 2: @mention in note → notification created
# =============================================================================

def test_mention_creates_notification(auth_client, db, seed):
    """Posting a note with @mention dispatches in-app notification."""

    # Create a lead first
    lead = CRMEnhancement(
        organization_id=ORG_ID, status="new", lead_id="MENTION-001",
        lead_source="test", contact_name="Mention Test Lead",
    )
    db.add(lead)
    db.commit()

    # Post note with @mention of the closer user
    resp = auth_client.post(
        f"/crm/leads/{lead.id}/notes",
        json={
            "content": f"@Closer.Rep please follow up on this lead",
            "note_type": "comment",
        },
    )
    assert resp.status_code == 201

    # Verify notification was created for the closer
    notifs = db.query(Notification).filter(
        Notification.user_id == seed["closer"].id,
        Notification.notification_type == "crm_mention",
    ).all()
    assert len(notifs) >= 1
    assert "mention" in notifs[0].notification_type.lower()


# =============================================================================
# TEST 3: Pitch note validation in context of full note flow
# =============================================================================

def test_pitch_note_integration(auth_client, db):
    """Pitch notes blocked without metadata, allowed with it, other types unaffected."""

    lead = CRMEnhancement(
        organization_id=ORG_ID, status="contacted", lead_id="PITCH-E2E",
        lead_source="test",
    )
    db.add(lead)
    db.commit()

    # Bad pitch note → 422
    bad = auth_client.post(
        f"/crm/leads/{lead.id}/notes",
        json={"content": "Pitched IOP", "note_type": "pitch_note"},
    )
    assert bad.status_code == 422

    # Good pitch note → 201
    good = auth_client.post(
        f"/crm/leads/{lead.id}/notes",
        json={
            "content": "Pitched residential",
            "note_type": "pitch_note",
            "metadata_json": {
                "outcome": "interested",
                "treatment_discussed": "30-day residential",
                "objections": "insurance concern",
            },
        },
    )
    assert good.status_code == 201

    # Regular comment → 201 (no metadata required)
    comment = auth_client.post(
        f"/crm/leads/{lead.id}/notes",
        json={"content": "Just a comment", "note_type": "comment"},
    )
    assert comment.status_code == 201


# =============================================================================
# TEST 4: Workflow rule fires email blast on status change
# =============================================================================

@patch("app.services.email_service.email_service")
def test_workflow_email_blast_on_status_change(mock_email, auth_client, db, seed):
    """A workflow rule with send_email_blast fires when lead status changes."""
    mock_email.send_bulk_email.return_value = {"success": 1, "failed": 0, "failed_emails": []}

    # Create workflow rule
    rule = CRMWorkflowRule(
        id=str(uuid.uuid4()),
        organization_id=ORG_ID,
        name="Notify on VOB Verified",
        is_active=True,
        trigger_field="status",
        trigger_operator="equals",
        trigger_value="vob_verified",
        action_type="send_email_blast",
        action_config={
            "recipient_emails": ["billing@test.com"],
            "subject": "VOB verified: {lead_name}",
            "body": "Lead {lead_name} at {facility} is now VOB verified.",
        },
    )
    db.add(rule)

    lead = CRMEnhancement(
        organization_id=ORG_ID, status="contacted", lead_id="WF-E2E",
        lead_source="test", contact_name="Workflow Patient",
        facility_name="Maple Moon Recovery",
    )
    db.add(lead)
    db.commit()

    # Change status → triggers workflow
    with patch("app.services.crm_notification_service.notify_crm_event"):
        resp = auth_client.patch(
            f"/crm/leads/{lead.id}/status",
            json={"status": "vob_verified"},
        )
    assert resp.status_code == 200

    mock_email.send_bulk_email.assert_called_once()
    call_args = mock_email.send_bulk_email.call_args
    recipients = call_args[0][0]
    subject = call_args[0][1]
    body_text = call_args[0][3]
    assert "billing@test.com" in recipients
    assert "Workflow Patient" in subject
    assert "Maple Moon Recovery" in body_text


# =============================================================================
# TEST 5: Pre-admit gate blocks then allows
# =============================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.crm_notification_service.notify_crm_event")
def test_pre_admit_gate_blocks_then_allows(mock_notify, mock_wf, auth_client, db, seed):
    """Admission blocked without readiness, allowed after all items met."""

    lead = CRMEnhancement(
        organization_id=ORG_ID, status="vob_verified", lead_id="GATE-E2E",
        lead_source="test", contact_name="Gate Patient",
    )
    db.add(lead)
    db.commit()

    # Attempt admit → 422
    resp1 = auth_client.patch(f"/crm/leads/{lead.id}/status", json={"status": "admitted"})
    assert resp1.status_code == 422
    unmet = resp1.json()["detail"]["unmet"]
    assert len(unmet) == 3  # VOB, assessment, docs all missing

    # Add VOB
    db.add(CRMVOBRecord(id=str(uuid.uuid4()), organization_id=ORG_ID, lead_id=lead.id, status="complete"))
    # Set assessment
    lead.assessment_status = "completed"
    # Add file
    db.add(CRMLeadFile(id=str(uuid.uuid4()), organization_id=ORG_ID, lead_id=lead.id, file_name="doc.pdf", file_key="k"))
    db.commit()

    # Attempt admit again → 200
    resp2 = auth_client.patch(f"/crm/leads/{lead.id}/status", json={"status": "admitted"})
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "admitted"
