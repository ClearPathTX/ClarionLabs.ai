"""
Pitch Note Validation — Test Suite

Tests:
  1. Pitch note with pitcher_name → 201
  2. Pitch note with full metadata → 201
  3. Pitch note missing pitcher_name → 422
  4. Pitch note with no metadata_json at all → 422
  5. Non-pitch note types skip validation → 201
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pitch-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-pitch")

import pytest
from unittest.mock import patch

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
    CRMEnhancement, CRMLeadNote, CRMAccount, CRMContact,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router

# ── Minimal FastAPI app ──────────────────────────────────────────────────
app = FastAPI(title="Pitch Note Test App")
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
    user = User(email="admin@test.com", hashed_password=get_password_hash("pw"), full_name="Admin", is_active=True, role="admin")
    db.add(user)
    db.flush()
    mem = OrganizationMember(id="mem-001", organization_id=ORG_ID, user_id=user.id, role="admin", status="active")
    db.add(mem)
    db.flush()
    lead = CRMEnhancement(organization_id=ORG_ID, status="contacted", lead_source="test", lead_id="PITCH-001")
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


# ── Tests ────────────────────────────────────────────────────────────────

def test_pitch_note_with_pitcher_name(client, seed):
    """Pitch note with pitcher_name (minimum required) → 201."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/notes",
        json={
            "content": "Pitched residential treatment",
            "note_type": "pitch_note",
            "metadata_json": {
                "pitcher_name": "John Smith",
            },
        },
    )
    assert resp.status_code == 201
    assert resp.json()["note_type"] == "pitch_note"


def test_pitch_note_full_metadata(client, seed):
    """Pitch note with all Salesforce-parity fields → 201."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/notes",
        json={
            "content": "Full pitch note",
            "note_type": "pitch_note",
            "metadata_json": {
                "pitcher_name": "Jane Doe",
                "pitched_facility": "Wellness Haven",
                "primary_objection": "Price / Cost",
                "secondary_objection": "Location / Distance",
                "objection_explanation": "Client concerned about out-of-network costs",
                "ec_involved": True,
                "ec_supportive": "Yes",
                "ec_not_contacted_reason": "",
                "oon_explained": True,
            },
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["note_type"] == "pitch_note"
    assert data["metadata_json"]["pitcher_name"] == "Jane Doe"
    assert data["metadata_json"]["pitched_facility"] == "Wellness Haven"


def test_pitch_note_missing_pitcher_name(client, seed):
    """Pitch note without pitcher_name → 422."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/notes",
        json={
            "content": "Pitched treatment",
            "note_type": "pitch_note",
            "metadata_json": {
                "pitched_facility": "Some Facility",
                "primary_objection": "Cost",
            },
        },
    )
    assert resp.status_code == 422
    assert "pitcher_name" in resp.json()["detail"]


def test_pitch_note_no_metadata_at_all(client, seed):
    """Pitch note with no metadata_json → 422."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/notes",
        json={
            "content": "Pitched treatment",
            "note_type": "pitch_note",
        },
    )
    assert resp.status_code == 422
    assert "pitcher_name" in resp.json()["detail"]


def test_non_pitch_note_skips_validation(client, seed):
    """Regular comment notes don't require pitch metadata → 201."""
    resp = client.post(
        f"/crm/leads/{seed['lead'].id}/notes",
        json={
            "content": "Just a regular comment",
            "note_type": "comment",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["note_type"] == "comment"
