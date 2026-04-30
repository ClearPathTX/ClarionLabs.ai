"""Tests for the /preferences endpoints (Phase 2 settings refactor).

Covers:
1. GET creates a default row on first read
2. GET returns persisted values on subsequent reads
3. PATCH partial update only changes specified fields
4. PATCH rejects invalid digest_frequency, default_date_range, export_format,
   locale, and quiet_hours shapes (422)
5. PATCH rejects unknown fields (forbidden by Pydantic model_config)
6. User A's GET never returns User B's row (per-user isolation)
7. Empty PATCH body returns current row unchanged
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-prefs-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger


# ---------------------------------------------------------------------------
# SQLite type compatibility (matches the existing pattern in test_gdpr.py)
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, UserPreferences, RevokedToken,
    AuditLog,
)
from app.core.security import create_access_token, get_password_hash

from app.routes import user_preferences_api

app = FastAPI(title="UserPreferences Test App")
app.include_router(user_preferences_api.router)

ORG_ID = "00000000-0000-4000-a000-prefs0000001"
ORG_ID_B = "00000000-0000-4000-a000-prefs0000002"

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    UserPreferences.__table__,
    AuditLog.__table__,
]


@pytest.fixture
def db_session():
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
    TestSession = sessionmaker(bind=engine)
    session = TestSession()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def seed_users(db_session):
    """Two orgs, one user in each."""
    org_a = Organization(id=ORG_ID, name="Prefs Org A", slug="prefs-a", status="active")
    org_b = Organization(id=ORG_ID_B, name="Prefs Org B", slug="prefs-b", status="active")
    db_session.add_all([org_a, org_b])
    db_session.commit()

    user_a = User(
        email="prefs-a@test.com",
        hashed_password=get_password_hash("correctpassword"),
        full_name="Prefs A",
        is_active=True,
        role="admin",
    )
    user_b = User(
        email="prefs-b@test.com",
        hashed_password=get_password_hash("correctpassword"),
        full_name="Prefs B",
        is_active=True,
        role="admin",
    )
    db_session.add_all([user_a, user_b])
    db_session.flush()

    db_session.add_all([
        OrganizationMember(id="mem-a", organization_id=ORG_ID, user_id=user_a.id,
                           role="owner", status="active"),
        OrganizationMember(id="mem-b", organization_id=ORG_ID_B, user_id=user_b.id,
                           role="owner", status="active"),
    ])
    db_session.commit()
    return {"a": user_a, "b": user_b}


def _make_client(db_session, user):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": user.id})
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


# =========================================================================
# Test 1: GET creates a default row on first read
# =========================================================================
def test_get_creates_default_row(db_session, seed_users):
    user = seed_users["a"]
    assert db_session.query(UserPreferences).filter_by(user_id=user.id).count() == 0

    client = _make_client(db_session, user)
    resp = client.get("/preferences/")
    assert resp.status_code == 200, resp.text

    body = resp.json()
    assert body["locale"] == "en-US"
    assert body["reduced_motion"] is False
    assert body["default_date_range"] == "30"
    assert body["auto_refresh"] is False
    assert body["export_format"] == "csv"
    assert body["digest_frequency"] == "weekly"
    assert body["muted_notification_types"] == []
    assert body["quiet_hours"] is None

    # Row was actually persisted, not just synthesized
    assert db_session.query(UserPreferences).filter_by(user_id=user.id).count() == 1
    app.dependency_overrides.clear()


# =========================================================================
# Test 2: GET returns persisted values
# =========================================================================
def test_get_returns_persisted(db_session, seed_users):
    user = seed_users["a"]
    db_session.add(UserPreferences(
        user_id=user.id, organization_id=ORG_ID,
        locale="en-US", reduced_motion=True, default_date_range="90",
        auto_refresh=True, export_format="json", digest_frequency="daily",
        muted_notification_types=["info"],
    ))
    db_session.commit()

    client = _make_client(db_session, user)
    resp = client.get("/preferences/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reduced_motion"] is True
    assert body["default_date_range"] == "90"
    assert body["export_format"] == "json"
    assert body["digest_frequency"] == "daily"
    assert body["muted_notification_types"] == ["info"]
    app.dependency_overrides.clear()


# =========================================================================
# Test 3: PATCH partial update — only specified fields change
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_patch_partial_update(mock_audit, db_session, seed_users):
    user = seed_users["a"]
    client = _make_client(db_session, user)

    # First GET seeds defaults
    client.get("/preferences/")

    resp = client.patch("/preferences/", json={"default_date_range": "90"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["default_date_range"] == "90"
    # Other fields untouched
    assert body["export_format"] == "csv"
    assert body["auto_refresh"] is False
    assert body["reduced_motion"] is False
    app.dependency_overrides.clear()


# =========================================================================
# Test 4: PATCH rejects invalid values (422)
# =========================================================================
@pytest.mark.parametrize("payload", [
    {"digest_frequency": "hourly"},
    {"default_date_range": "42"},
    {"export_format": "yaml"},
    {"locale": "english"},
    {"quiet_hours": {"start": "25:00", "end": "07:00", "timezone": "UTC"}},
    {"quiet_hours": {"start": "22:00", "end": "07:00", "timezone": "Mars/Olympus"}},
    {"muted_notification_types": [123, "info"]},  # non-string element
])
def test_patch_rejects_invalid(payload, db_session, seed_users):
    user = seed_users["a"]
    client = _make_client(db_session, user)
    client.get("/preferences/")  # seed defaults
    resp = client.patch("/preferences/", json=payload)
    assert resp.status_code == 422, f"expected 422 for {payload}, got {resp.status_code}: {resp.text}"
    app.dependency_overrides.clear()


# =========================================================================
# Test 5: PATCH rejects unknown fields (extra=forbid)
# =========================================================================
def test_patch_rejects_unknown_field(db_session, seed_users):
    user = seed_users["a"]
    client = _make_client(db_session, user)
    client.get("/preferences/")
    resp = client.patch("/preferences/", json={"theme": "light"})
    assert resp.status_code == 422
    app.dependency_overrides.clear()


# =========================================================================
# Test 6: User A's GET never returns User B's row
# =========================================================================
def test_users_isolated(db_session, seed_users):
    # Seed both users with different prefs
    db_session.add(UserPreferences(
        user_id=seed_users["a"].id, organization_id=ORG_ID,
        default_date_range="7",
    ))
    db_session.add(UserPreferences(
        user_id=seed_users["b"].id, organization_id=ORG_ID_B,
        default_date_range="365",
    ))
    db_session.commit()

    client_a = _make_client(db_session, seed_users["a"])
    resp_a = client_a.get("/preferences/")
    assert resp_a.status_code == 200
    assert resp_a.json()["default_date_range"] == "7"
    app.dependency_overrides.clear()

    client_b = _make_client(db_session, seed_users["b"])
    resp_b = client_b.get("/preferences/")
    assert resp_b.status_code == 200
    assert resp_b.json()["default_date_range"] == "365"
    app.dependency_overrides.clear()


# =========================================================================
# Test 7: Empty PATCH body returns current row unchanged
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_empty_patch_is_noop(mock_audit, db_session, seed_users):
    user = seed_users["a"]
    client = _make_client(db_session, user)
    client.get("/preferences/")  # seed defaults
    resp = client.patch("/preferences/", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["default_date_range"] == "30"
    # Audit log shouldn't have been called for a no-op
    mock_audit.assert_not_called()
    app.dependency_overrides.clear()


# =========================================================================
# Test 8: PATCH valid quiet_hours round-trips
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_patch_quiet_hours(mock_audit, db_session, seed_users):
    user = seed_users["a"]
    client = _make_client(db_session, user)
    client.get("/preferences/")
    qh = {"start": "22:00", "end": "07:00", "timezone": "America/New_York"}
    resp = client.patch("/preferences/", json={"quiet_hours": qh})
    assert resp.status_code == 200, resp.text
    assert resp.json()["quiet_hours"] == qh
    app.dependency_overrides.clear()
