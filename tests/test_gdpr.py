"""
Tests for GDPR/CCPA Data Export & Deletion endpoints and services.

Tests cover:
1. Data export — real service, verify JSON structure matches actual DB data
2. Delete account with grace period — real sole-owner check (second owner added)
3. Cancel deletion — real flow
4. Sole owner block — real check_sole_owner, no mock
5. Anonymization — real anonymize_user through endpoint, verify DB state
6. Admin override (cancel/extend/execute_now)
7. Password re-authentication failure
8. GDPR service — check_sole_owner (direct)
9. GDPR service — anonymize_user (direct)
10. GDPR service — purge_user (direct, real cleanup)
11. GDPR service — export_user_data (direct, real queries)
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-gdpr-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("DELETION_GRACE_PERIOD_DAYS", "30")

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# SQLite type compatibility
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

from sqlalchemy import BigInteger

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, Conversation, Message,
    Notification, CampaignAlert, UserEmailPreference, AuditLog,
    RevokedToken, FacilityService, Task, DirectMessage,
    ProspectorFolder, ProspectorCustomColumn, ProspectorSearch,
)
from app.core.security import create_access_token, get_password_hash

from app.routes import auth_api

app = FastAPI(title="GDPR Test App")
app.include_router(auth_api.router)

ORG_ID = "00000000-0000-4000-a000-gdpr00000001"

# All tables needed for real GDPR service tests (ordered by FK dependencies)
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    FacilityService.__table__,
    Conversation.__table__,
    Message.__table__,
    CampaignAlert.__table__,
    Notification.__table__,
    UserEmailPreference.__table__,
    AuditLog.__table__,
    Task.__table__,
    DirectMessage.__table__,
    ProspectorFolder.__table__,
    ProspectorCustomColumn.__table__,
    ProspectorSearch.__table__,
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
def seed_data(db_session):
    """Create org, user (sole owner), and related data for export/purge testing."""
    org = Organization(id=ORG_ID, name="GDPR Test Org", slug="gdpr-test", status="active")
    db_session.add(org)
    db_session.commit()

    user = User(
        email="gdpr-user@test.com",
        hashed_password=get_password_hash("correctpassword"),
        full_name="GDPR Test User",
        first_name="GDPR",
        last_name="User",
        company_name="Test Corp",
        is_active=True,
        role="admin",
    )
    db_session.add(user)
    db_session.flush()

    membership = OrganizationMember(
        id="mem-gdpr-001",
        organization_id=ORG_ID,
        user_id=user.id,
        role="owner",
        status="active",
    )
    db_session.add(membership)

    # Conversation + message
    conv = Conversation(id=1, user_id=user.id, title="Test Conv", organization_id=ORG_ID)
    db_session.add(conv)
    db_session.flush()
    msg = Message(id=1, conversation_id=conv.id, organization_id=ORG_ID, role="user", content="Hello test")
    db_session.add(msg)

    # Notification
    notif = Notification(
        id=1, user_id=user.id, organization_id=ORG_ID,
        title="Test Notif", message="Notif body", notification_type="system",
    )
    db_session.add(notif)

    # Task
    task = Task(
        id=1, user_id=user.id, organization_id=ORG_ID,
        task_text="Review campaign", status="inbox",
    )
    db_session.add(task)

    # Audit log entry
    audit = AuditLog(
        organization_id=ORG_ID, user_id=user.id,
        action="view", resource_type="dashboard",
    )
    db_session.add(audit)

    db_session.commit()
    return {"user": user, "org": org, "membership": membership}


@pytest.fixture
def seed_with_second_owner(db_session, seed_data):
    """Add a second owner so deletion isn't blocked by sole-owner check."""
    user2 = User(
        email="owner2@test.com",
        hashed_password=get_password_hash("pass12345678"),
        full_name="Second Owner",
        is_active=True,
        role="admin",
    )
    db_session.add(user2)
    db_session.flush()

    mem2 = OrganizationMember(
        id="mem-gdpr-002",
        organization_id=ORG_ID,
        user_id=user2.id,
        role="owner",
        status="active",
    )
    db_session.add(mem2)
    db_session.commit()
    return {**seed_data, "user2": user2, "membership2": mem2}


def _make_client(db_session, user):
    """Helper to create an authenticated TestClient."""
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
# Test 1: Export data — real service, real DB queries
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_export_data_real(mock_audit, db_session, seed_data):
    """Export endpoint calls real gdpr_service.export_user_data against the test DB."""
    client = _make_client(db_session, seed_data["user"])
    resp = client.get("/auth/export-data")
    assert resp.status_code == 200

    data = resp.json()
    # Profile comes from real DB
    assert data["profile"]["email"] == "gdpr-user@test.com"
    assert data["profile"]["full_name"] == "GDPR Test User"
    assert data["profile"]["first_name"] == "GDPR"
    # Conversations come from real DB
    assert len(data["conversations"]) == 1
    assert data["conversations"][0]["title"] == "Test Conv"
    assert len(data["conversations"][0]["messages"]) == 1
    assert data["conversations"][0]["messages"][0]["content"] == "Hello test"
    # Notifications come from real DB
    assert len(data["notifications"]) == 1
    assert data["notifications"][0]["title"] == "Test Notif"
    # Tasks come from real DB
    assert len(data["tasks"]) == 1
    assert data["tasks"][0]["task_text"] == "Review campaign"
    # Org memberships come from real DB
    assert len(data["organization_memberships"]) == 1
    assert data["organization_memberships"][0]["organization_name"] == "GDPR Test Org"
    assert data["organization_memberships"][0]["role"] == "owner"
    # Audit log summary
    assert len(data["audit_log_summary"]) >= 1
    app.dependency_overrides.clear()


# =========================================================================
# Test 2: Delete account with grace period (real sole-owner check, second owner present)
# =========================================================================
@patch("app.services.email_service.EmailService.send_deletion_requested_email", return_value=True)
@patch("app.services.audit_service.log_audit")
def test_delete_account_grace_period(mock_audit, mock_email, db_session, seed_with_second_owner):
    """With a second owner, deletion should succeed and set pending status."""
    client = _make_client(db_session, seed_with_second_owner["user"])
    resp = client.post("/auth/delete-account", json={
        "password": "correctpassword",
        "reason": "Testing GDPR",
    })
    assert resp.status_code == 200

    data = resp.json()
    assert "deletion_scheduled_for" in data
    assert data["grace_period_days"] == 30

    db_session.refresh(seed_with_second_owner["user"])
    assert seed_with_second_owner["user"].deletion_status == "pending"
    assert seed_with_second_owner["user"].deletion_scheduled_for is not None

    mock_email.assert_called_once()
    app.dependency_overrides.clear()


# =========================================================================
# Test 3: Cancel deletion
# =========================================================================
@patch("app.services.email_service.EmailService.send_deletion_cancelled_email", return_value=True)
@patch("app.services.audit_service.log_audit")
def test_cancel_deletion(mock_audit, mock_email, db_session, seed_data):
    user = seed_data["user"]
    user.deletion_requested_at = datetime.utcnow()
    user.deletion_scheduled_for = datetime.utcnow() + timedelta(days=30)
    user.deletion_status = "pending"
    db_session.commit()

    client = _make_client(db_session, user)
    resp = client.post("/auth/cancel-deletion")

    assert resp.status_code == 200
    assert "active again" in resp.json()["message"]

    db_session.refresh(user)
    assert user.deletion_status == "cancelled"
    assert user.deletion_scheduled_for is None
    assert user.deletion_requested_at is None

    mock_email.assert_called_once()
    app.dependency_overrides.clear()


# =========================================================================
# Test 4: Sole owner block — real check_sole_owner, no mock
# =========================================================================
def test_sole_owner_blocks_deletion(db_session, seed_data):
    """User is sole owner in seed_data — real check_sole_owner should block."""
    client = _make_client(db_session, seed_data["user"])
    resp = client.post("/auth/delete-account", json={
        "password": "correctpassword",
    })
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "sole owner" in str(detail).lower()
    app.dependency_overrides.clear()


# =========================================================================
# Test 5: Anonymization — real anonymize_user through endpoint, verify DB
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_anonymize_user_endpoint(mock_audit, db_session, seed_with_second_owner):
    """With second owner present, anonymize_only=True should replace PII in DB."""
    user = seed_with_second_owner["user"]
    original_email = user.email

    client = _make_client(db_session, user)
    resp = client.post("/auth/delete-account", json={
        "password": "correctpassword",
        "anonymize_only": True,
    })
    assert resp.status_code == 200
    assert "anonymized" in resp.json()["message"].lower()

    db_session.refresh(user)
    assert user.email == "[DELETED]"
    assert user.email != original_email
    assert user.full_name == "[DELETED]"
    assert user.first_name == "[DELETED]"
    assert user.last_name == "[DELETED]"
    assert user.company_name == "[DELETED]"
    assert user.email_hash is None
    assert user.is_active is False
    assert user.deletion_status == "anonymized"
    app.dependency_overrides.clear()


# =========================================================================
# Test 6: Admin override — cancel
# =========================================================================
@patch("app.services.email_service.EmailService.send_deletion_cancelled_email", return_value=True)
@patch("app.services.audit_service.log_audit")
def test_admin_override_cancel(mock_audit, mock_email, db_session, seed_data):
    user = seed_data["user"]
    user.deletion_status = "pending"
    user.deletion_scheduled_for = datetime.utcnow() + timedelta(days=10)
    db_session.commit()

    client = _make_client(db_session, user)
    resp = client.post(f"/auth/admin/deletion-override/{user.id}", json={
        "action": "cancel",
        "reason": "Admin override test",
    })

    assert resp.status_code == 200
    db_session.refresh(user)
    assert user.deletion_status == "cancelled"
    assert user.is_active is True
    assert user.deletion_scheduled_for is None
    app.dependency_overrides.clear()


# =========================================================================
# Test 7: Admin override — extend
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_admin_override_extend(mock_audit, db_session, seed_data):
    user = seed_data["user"]
    original_date = datetime.utcnow() + timedelta(days=10)
    user.deletion_status = "pending"
    user.deletion_scheduled_for = original_date
    db_session.commit()

    client = _make_client(db_session, user)
    resp = client.post(f"/auth/admin/deletion-override/{user.id}", json={
        "action": "extend",
        "extend_days": 15,
        "reason": "Need more time",
    })

    assert resp.status_code == 200
    db_session.refresh(user)
    # Extended by 15 days from the original 10-day-out date
    assert user.deletion_scheduled_for > original_date
    app.dependency_overrides.clear()


# =========================================================================
# Test 8: Password re-authentication failure
# =========================================================================
def test_wrong_password_blocks_deletion(db_session, seed_data):
    client = _make_client(db_session, seed_data["user"])
    resp = client.post("/auth/delete-account", json={
        "password": "wrongpassword",
    })
    assert resp.status_code == 400
    assert "password" in resp.json()["detail"].lower()
    app.dependency_overrides.clear()


# =========================================================================
# Test 9: GDPR service — check_sole_owner (direct)
# =========================================================================
def test_check_sole_owner_direct(db_session, seed_data):
    from app.services import gdpr_service

    # Sole owner — should return the org
    result = gdpr_service.check_sole_owner(db_session, seed_data["user"])
    assert len(result) == 1
    assert result[0]["org_id"] == ORG_ID
    assert result[0]["org_name"] == "GDPR Test Org"


def test_check_sole_owner_with_second_owner(db_session, seed_with_second_owner):
    from app.services import gdpr_service

    # Two owners — should return empty (not sole owner)
    result = gdpr_service.check_sole_owner(db_session, seed_with_second_owner["user"])
    assert len(result) == 0


# =========================================================================
# Test 10: GDPR service — anonymize_user (direct)
# =========================================================================
def test_anonymize_user_direct(db_session, seed_data):
    from app.services import gdpr_service

    user = seed_data["user"]
    old_password = user.hashed_password

    gdpr_service.anonymize_user(db_session, user)
    db_session.commit()

    db_session.refresh(user)
    assert user.email == "[DELETED]"
    assert user.full_name == "[DELETED]"
    assert user.first_name == "[DELETED]"
    assert user.last_name == "[DELETED]"
    assert user.company_name == "[DELETED]"
    assert user.email_hash is None
    assert user.is_active is False
    assert user.deletion_status == "anonymized"
    assert user.tokens_invalidated_at is not None
    # Password was randomized — can't log in
    assert user.hashed_password != old_password


# =========================================================================
# Test 11: GDPR service — export_user_data (direct, real queries)
# =========================================================================
def test_export_user_data_direct(db_session, seed_data):
    from app.services import gdpr_service

    data = gdpr_service.export_user_data(db_session, seed_data["user"])

    # All expected sections present
    assert "export_generated_at" in data
    assert "profile" in data
    assert "organization_memberships" in data
    assert "conversations" in data
    assert "notifications" in data
    assert "campaign_alerts" in data
    assert "email_preferences" in data
    assert "tasks" in data
    assert "facility_services" in data
    assert "prospector_folders" in data
    assert "prospector_custom_columns" in data
    assert "prospector_searches" in data
    assert "direct_messages_sent" in data
    assert "direct_messages_received" in data
    assert "audit_log_summary" in data

    # Verify actual data, not mocked data
    assert data["profile"]["email"] == "gdpr-user@test.com"
    assert data["profile"]["company_name"] == "Test Corp"
    assert len(data["conversations"]) == 1
    assert data["conversations"][0]["messages"][0]["content"] == "Hello test"
    assert len(data["notifications"]) == 1
    assert len(data["tasks"]) == 1
    assert data["tasks"][0]["task_text"] == "Review campaign"
    assert len(data["audit_log_summary"]) >= 1


# =========================================================================
# Test 12: GDPR service — purge_user (direct, real cleanup)
# =========================================================================
def test_purge_user_direct(db_session, seed_with_second_owner):
    """Purge user and verify: audit_log user_id NULLed, user row deleted, cascade cleanup."""
    from app.services import gdpr_service

    user = seed_with_second_owner["user"]
    user_id = user.id

    # Verify data exists before purge
    assert db_session.query(Conversation).filter(Conversation.user_id == user_id).count() == 1
    assert db_session.query(AuditLog).filter(AuditLog.user_id == user_id).count() >= 1
    assert db_session.query(Notification).filter(Notification.user_id == user_id).count() == 1

    summary = gdpr_service.purge_user(db_session, user)
    db_session.commit()

    # User row deleted
    assert db_session.query(User).filter(User.id == user_id).first() is None

    # AuditLog rows preserved but user_id NULLed (HIPAA — cannot delete)
    audit_rows = db_session.query(AuditLog).filter(
        AuditLog.organization_id == ORG_ID,
        AuditLog.resource_type == "dashboard",
    ).all()
    for row in audit_rows:
        assert row.user_id is None

    # CASCADE-deleted tables should be empty for this user
    assert db_session.query(Conversation).filter(Conversation.user_id == user_id).count() == 0
    assert db_session.query(Notification).filter(Notification.user_id == user_id).count() == 0
    assert db_session.query(Task).filter(Task.user_id == user_id).count() == 0

    # Summary should report tables cleaned
    assert "audit_log" in summary["tables_cleaned"]
    assert summary["rows_nulled"]["audit_log"] >= 1


# =========================================================================
# Test 13: Admin override — execute_now (real purge)
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_admin_override_execute_now(mock_audit, db_session, seed_with_second_owner):
    """Admin execute_now triggers real purge — user should be gone from DB."""
    user = seed_with_second_owner["user"]
    user_id = user.id

    # Use second owner as the admin making the request
    admin = seed_with_second_owner["user2"]
    client = _make_client(db_session, admin)

    resp = client.post(f"/auth/admin/deletion-override/{user_id}", json={
        "action": "execute_now",
        "reason": "Immediate purge requested",
    })

    assert resp.status_code == 200
    assert "permanently deleted" in resp.json()["message"]

    # Verify user is actually gone
    assert db_session.query(User).filter(User.id == user_id).first() is None
    app.dependency_overrides.clear()


# =========================================================================
# Test 14: Cancel deletion when no pending deletion — should 400
# =========================================================================
@patch("app.services.audit_service.log_audit")
def test_cancel_deletion_when_not_pending(mock_audit, db_session, seed_data):
    """Cancel should fail if there's no pending deletion."""
    client = _make_client(db_session, seed_data["user"])
    resp = client.post("/auth/cancel-deletion")
    assert resp.status_code == 400
    assert "no pending" in resp.json()["detail"].lower()
    app.dependency_overrides.clear()
