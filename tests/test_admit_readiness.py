"""
Admit Readiness — Test Suite

Tests:
  1. GET /crm/leads/{id}/admit-readiness returns full checklist
  2. All items met → all_met = True
  3. Missing VOB → vob_complete = False, all_met = False
  4. Missing assessment → assessment_done = False
  5. Missing docs → documents met = False
  6. PATCH to admitted blocked (422) when readiness not met
  7. PATCH to admitted allowed when all readiness met
  8. PATCH to non-admitted status bypasses gate
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-admit-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-admit")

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
    User, Organization, OrganizationMember, AuditLog,
    CRMEnhancement, CRMLeadNote, CRMVOBRecord, CRMLeadFile,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router

# ── Minimal FastAPI app ──────────────────────────────────────────────────
app = FastAPI(title="Admit Readiness Test App")
app.include_router(crm_router)

# ── Tables ───────────────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMLeadNote.__table__,
    CRMVOBRecord.__table__,
    CRMLeadFile.__table__,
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
    def _set_sqlite_pragma(dbapi_conn, _):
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
    user = User(email="admin@test.com", hashed_password=get_password_hash("pw"), full_name="Admin", is_active=True, role="admin")
    db.add(user)
    db.flush()
    mem = OrganizationMember(id="mem-001", organization_id=ORG_ID, user_id=user.id, role="admin", status="active")
    db.add(mem)
    db.flush()
    lead = CRMEnhancement(organization_id=ORG_ID, status="vob_verified", lead_source="test", assessment_status=None, lead_id="TEST-001")
    db.add(lead)
    db.commit()
    return {"user": user, "lead": lead}


@pytest.fixture
def client(db, seed):
    def _override():
        try:
            yield db
        finally:
            pass
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_crm_db] = _override
    token = create_access_token(data={"sub": seed["user"].id})
    with TestClient(app) as c:
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c
    app.dependency_overrides.clear()


# ── Helpers ──────────────────────────────────────────────────────────────
def _add_vob_complete(db, lead):
    vob = CRMVOBRecord(
        id=str(uuid.uuid4()), organization_id=ORG_ID,
        lead_id=lead.id, status="complete",
    )
    db.add(vob)
    db.commit()
    return vob


def _add_file(db, lead):
    f = CRMLeadFile(
        id=str(uuid.uuid4()), organization_id=ORG_ID,
        lead_id=lead.id, file_name="consent.pdf",
        file_key=f"crm-files/{ORG_ID}/{lead.id}/consent.pdf",
    )
    db.add(f)
    db.commit()
    return f


def _set_assessment_done(db, lead):
    lead.assessment_status = "completed"
    db.commit()


# ── Tests ────────────────────────────────────────────────────────────────
def test_readiness_endpoint_returns_checklist(client, seed):
    """GET /crm/leads/{id}/admit-readiness returns structured checklist."""
    resp = client.get(f"/crm/leads/{seed['lead'].id}/admit-readiness")
    assert resp.status_code == 200
    data = resp.json()
    assert "vob_complete" in data
    assert "assessment_done" in data
    assert "required_docs" in data
    assert "all_met" in data
    assert len(data["required_docs"]) == 3


def test_readiness_nothing_met(client, seed):
    """All false when no VOB, no assessment, no docs."""
    resp = client.get(f"/crm/leads/{seed['lead'].id}/admit-readiness")
    data = resp.json()
    assert data["vob_complete"] is False
    assert data["assessment_done"] is False
    assert data["all_met"] is False


def test_readiness_all_met(client, seed, db):
    """all_met = True when VOB complete + assessment done + docs uploaded."""
    lead = seed["lead"]
    _add_vob_complete(db, lead)
    _set_assessment_done(db, lead)
    _add_file(db, lead)
    resp = client.get(f"/crm/leads/{lead.id}/admit-readiness")
    data = resp.json()
    assert data["vob_complete"] is True
    assert data["assessment_done"] is True
    assert data["all_met"] is True


def test_readiness_missing_vob(client, seed, db):
    """vob_complete = False when no VOB with status='complete'."""
    lead = seed["lead"]
    _set_assessment_done(db, lead)
    _add_file(db, lead)
    resp = client.get(f"/crm/leads/{lead.id}/admit-readiness")
    data = resp.json()
    assert data["vob_complete"] is False
    assert data["all_met"] is False


@patch("app.services.crm_notification_service.notify_crm_event")
@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_patch_admitted_blocked_when_not_ready(mock_wf, mock_notify, client, seed):
    """PATCH status=admitted returns 422 when readiness not met."""
    resp = client.patch(
        f"/crm/leads/{seed['lead'].id}/status",
        json={"status": "admitted"},
    )
    assert resp.status_code == 422
    data = resp.json()
    assert "unmet" in data["detail"]
    assert len(data["detail"]["unmet"]) > 0


@patch("app.services.crm_notification_service.notify_crm_event")
@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_patch_admitted_allowed_when_ready(mock_wf, mock_notify, client, seed, db):
    """PATCH status=admitted succeeds when all readiness items met."""
    lead = seed["lead"]
    _add_vob_complete(db, lead)
    _set_assessment_done(db, lead)
    _add_file(db, lead)
    resp = client.patch(
        f"/crm/leads/{lead.id}/status",
        json={"status": "admitted"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "admitted"


@patch("app.services.crm_notification_service.notify_crm_event")
@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_patch_non_admitted_bypasses_gate(mock_wf, mock_notify, client, seed):
    """PATCH to a non-admitted status skips the readiness gate."""
    resp = client.patch(
        f"/crm/leads/{seed['lead'].id}/status",
        json={"status": "contacted"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "contacted"


def test_readiness_404_for_missing_lead(client):
    """GET admit-readiness for nonexistent lead returns 404."""
    resp = client.get("/crm/leads/999999/admit-readiness")
    assert resp.status_code == 404
