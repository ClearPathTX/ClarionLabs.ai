"""
CRM Pre-Screen Records — Test Suite

Tests:
  1. Create pre-screen (draft)
  2. List pre-screens for a lead
  3. Update pre-screen fields
  4. Cannot edit finalized (cleared) pre-screen
  5. Send to clinical → status=in_review + notification dispatched
  6. Clear pre-screen → status=cleared + lead assessment_status updated
  7. Cannot clear an already-cleared pre-screen
  8. Invalid suicide_risk_level rejected
  9. 404 for nonexistent pre-screen
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-prescreen-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-prescreen")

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
    User, Organization, OrganizationMember, AuditLog,
    CRMEnhancement, CRMLeadNote, CRMPreScreenRecord, Notification,
    CRMAccount, CRMContact, Task,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router

# ── Minimal FastAPI app ──────────────────────────────────────────────────
app = FastAPI(title="Pre-Screen Test App")
app.include_router(crm_router)

# ── Tables ───────────────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadNote.__table__,
    CRMPreScreenRecord.__table__,
    Task.__table__,
    Notification.__table__,
    AuditLog.__table__,
]

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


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
    db.add_all([admin, clinical])
    db.flush()

    db.add_all([
        OrganizationMember(id="mem-admin", organization_id=ORG_ID, user_id=admin.id, role="admin", status="active"),
        OrganizationMember(id="mem-clin", organization_id=ORG_ID, user_id=clinical.id, role="member", status="active"),
    ])
    db.flush()

    lead = CRMEnhancement(
        organization_id=ORG_ID, status="contacted", lead_source="test",
        lead_id="PS-001", contact_name="Jane Doe",
    )
    db.add(lead)
    db.commit()
    return {"admin": admin, "clinical": clinical, "lead": lead}


@pytest.fixture
def client(db, seed):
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


# ── Tests ────────────────────────────────────────────────────────────────

def test_create_pre_screen(client, seed):
    """POST creates a draft pre-screen."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/pre-screens",
        json={"substance_history": "Alcohol 5yr", "suicide_risk_level": "low"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "draft"
    assert data["substance_history"] == "Alcohol 5yr"
    assert data["suicide_risk_level"] == "low"
    assert data["lead_id"] == seed["lead"].id


def test_list_pre_screens(client, seed):
    """GET returns all pre-screens for a lead."""
    # Create two
    client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={"clinical_notes": "First"})
    client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={"clinical_notes": "Second"})
    resp = client.get(f"/crm/leads/{seed['lead'].id}/pre-screens")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2


def test_update_pre_screen(client, seed):
    """PATCH updates fields on a pre-screen."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    resp = client.patch(
        f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}",
        json={"mental_health_history": "Bipolar II", "status": "submitted"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["mental_health_history"] == "Bipolar II"
    assert data["status"] == "submitted"


def test_cannot_edit_cleared_pre_screen(client, seed, db):
    """PATCH returns 400 on finalized (cleared) pre-screen."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    # Manually set to cleared
    ps = db.query(CRMPreScreenRecord).filter(CRMPreScreenRecord.id == ps_id).first()
    ps.status = "cleared"
    db.commit()

    resp = client.patch(
        f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}",
        json={"clinical_notes": "attempt"},
    )
    assert resp.status_code == 400
    assert "finalized" in resp.json()["detail"].lower()


@patch("app.services.crm_notification_service.notify_crm_event")
def test_send_to_clinical(mock_notify, client, seed):
    """send-to-clinical sets in_review and fires notification."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}/send-to-clinical",
        json={"assigned_clinical_user_id": seed["clinical"].id},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "in_review"
    assert data["assigned_clinical_user_id"] == seed["clinical"].id
    mock_notify.assert_called_once()
    call_args = mock_notify.call_args
    assert call_args[1]["title"] == "Clinical Review Requested" or call_args[0][2] == "clinical_review"


@patch("app.services.crm_notification_service.notify_crm_event")
def test_clear_pre_screen(mock_notify, client, seed, db):
    """clear sets status=cleared, updates lead assessment_status, fires notification."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    # Must be in_review before clearing (status workflow enforcement)
    ps = db.query(CRMPreScreenRecord).filter(CRMPreScreenRecord.id == ps_id).first()
    ps.status = "in_review"
    db.commit()

    # Assign lead to user so notification fires
    lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == seed["lead"].id).first()
    lead.assigned_to_user_id = seed["admin"].id
    db.commit()

    resp = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}/clear")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "cleared"
    assert data["cleared_at"] is not None

    # Check lead assessment updated
    db.refresh(lead)
    assert lead.assessment_status == "completed"

    mock_notify.assert_called_once()


def test_cannot_clear_already_cleared(client, seed, db):
    """clear returns 400 on already-cleared pre-screen."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    ps = db.query(CRMPreScreenRecord).filter(CRMPreScreenRecord.id == ps_id).first()
    ps.status = "cleared"
    db.commit()

    resp = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}/clear")
    assert resp.status_code == 400


def test_cannot_clear_draft_pre_screen(client, seed):
    """clear returns 400 on draft pre-screen (must go through in_review first)."""
    create = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens", json={})
    ps_id = create.json()["id"]

    resp = client.post(f"/crm/leads/{seed['lead'].id}/pre-screens/{ps_id}/clear")
    assert resp.status_code == 400
    assert "draft" in resp.json()["detail"].lower()


def test_invalid_risk_level_rejected(client, seed):
    """POST with invalid suicide_risk_level returns 422."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/pre-screens",
        json={"suicide_risk_level": "extreme"},
    )
    assert resp.status_code == 422


def test_404_nonexistent_prescreen(client, seed):
    """PATCH returns 404 for nonexistent pre-screen ID."""
    resp = client.patch(
        f"/crm/leads/{seed['lead'].id}/pre-screens/nonexistent-uuid",
        json={"clinical_notes": "test"},
    )
    assert resp.status_code == 404
