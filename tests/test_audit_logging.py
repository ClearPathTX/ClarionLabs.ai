"""
Tests for HIPAA audit logging — auth events, admin actions, PHI access.

Verifies that audit entries are created for login success/failure,
profile updates, password changes, and PHI access.
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-audit-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger

# Type compatibility for SQLite
@compiles(JSONB, "sqlite")
def _jsonb(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint(type_, compiler, **kw):
    return "INTEGER"

import json as _json
_orig_bind = ARRAY.bind_processor
_orig_result = ARRAY.result_processor

def _array_bind(self, dialect):
    if dialect.name == "sqlite":
        return lambda v: _json.dumps(v) if v is not None else None
    return _orig_bind(self, dialect) if _orig_bind else None

def _array_result(self, dialect, coltype):
    if dialect.name == "sqlite":
        return lambda v: _json.loads(v) if v is not None else None
    return _orig_result(self, dialect, coltype) if _orig_result else None

ARRAY.bind_processor = _array_bind
ARRAY.result_processor = _array_result

from app.db.session import Base
from app.models.sqlalchemy_models import User, AuditLog, Organization, OrganizationMember
from app.services.audit_service import (
    log_audit, ACTION_LOGIN_SUCCESS, ACTION_LOGIN_FAILURE,
    ACTION_VIEW, ACTION_UPDATE, ACTION_CREATE,
)

ORG_ID = "00000000-0000-4000-a000-audit0000001"


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    tables = [
        Organization.__table__,
        User.__table__,
        OrganizationMember.__table__,
        AuditLog.__table__,
    ]
    Base.metadata.create_all(bind=eng, tables=tables)
    yield eng


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()

    # Clean up before each test
    session.query(AuditLog).delete()
    session.commit()

    yield session
    session.rollback()
    session.close()


@pytest.fixture
def test_org(db):
    org = db.query(Organization).filter(Organization.id == ORG_ID).first()
    if not org:
        org = Organization(
            id=ORG_ID,
            name="Audit Test Org",
            slug="audit-test",
            subscription_tier="free",
            subscription_status="active",
            status="active",
        )
        db.add(org)
        db.commit()
    return org


@pytest.fixture
def test_user(db, test_org):
    from app.core.security import get_password_hash
    user = db.query(User).filter(User.email_hash == "audit_test_hash").first()
    if not user:
        user = User(
            email="audit@test.com",
            hashed_password=get_password_hash("TestPass123"),
            full_name="Audit Tester",
            is_active=True,
            email_hash="audit_test_hash",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


class TestLoginAudit:
    """Test that login success/failure creates audit entries."""

    def test_login_success_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_LOGIN_SUCCESS, "auth",
            ip_address="192.168.1.1",
            changes={"user_type": "internal", "method": "password"},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.action == "login_success",
            AuditLog.user_id == test_user.id,
        ).first()

        assert entry is not None
        assert entry.organization_id == ORG_ID
        assert entry.resource_type == "auth"
        assert entry.ip_address == "192.168.1.1"
        assert entry.changes["user_type"] == "internal"

    def test_login_failure_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_LOGIN_FAILURE, "auth",
            ip_address="10.0.0.1",
            changes={"email": "***"},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.action == "login_failure",
            AuditLog.user_id == test_user.id,
        ).first()

        assert entry is not None
        assert entry.ip_address == "10.0.0.1"
        assert entry.changes["email"] == "***"

    def test_login_failure_user_not_found(self, db, test_org):
        # In production, org_id='system' is used for unknown-user failures.
        # In tests, FK constraints require a valid org_id, so we use ORG_ID.
        log_audit(
            db, ORG_ID, None, ACTION_LOGIN_FAILURE, "auth",
            ip_address="1.2.3.4",
            changes={"email": "***"},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.action == "login_failure",
            AuditLog.user_id.is_(None),
        ).first()

        assert entry is not None
        assert entry.ip_address == "1.2.3.4"


class TestProfileAudit:
    """Test profile update and password change audit."""

    def test_profile_update_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_UPDATE, "user_profile",
            resource_id=str(test_user.id),
            ip_address="192.168.1.1",
            changes={"full_name": "***"},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.action == "update",
            AuditLog.resource_type == "user_profile",
        ).first()

        assert entry is not None
        assert entry.resource_id == str(test_user.id)

    def test_password_change_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_UPDATE, "password_change",
            resource_id=str(test_user.id),
            ip_address="192.168.1.1",
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.resource_type == "password_change",
        ).first()

        assert entry is not None
        assert entry.user_id == test_user.id


class TestPHIAccessAudit:
    """Test that PHI access creates audit entries."""

    def test_lead_view_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_VIEW, "lead",
            resource_id="12345",
            ip_address="192.168.1.1",
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.action == "view",
            AuditLog.resource_type == "lead",
        ).first()

        assert entry is not None
        assert entry.resource_id == "12345"

    def test_lead_list_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_VIEW, "lead_list",
            ip_address="192.168.1.1",
            changes={"status": "new", "page": 1, "results": 42},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.resource_type == "lead_list",
        ).first()

        assert entry is not None
        assert entry.changes["results"] == 42

    def test_call_records_view_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_VIEW, "call_records",
            resource_id="999",
            ip_address="192.168.1.1",
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.resource_type == "call_records",
        ).first()

        assert entry is not None
        assert entry.resource_id == "999"


class TestAdminActionAudit:
    """Test admin action audit entries."""

    def test_member_role_change_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_UPDATE, "member_role",
            resource_id="member-123",
            ip_address="192.168.1.1",
            changes={"old_role": "member", "new_role": "admin", "target_user_id": 42},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.resource_type == "member_role",
        ).first()

        assert entry is not None
        assert entry.changes["old_role"] == "member"
        assert entry.changes["new_role"] == "admin"

    def test_facility_create_audit(self, db, test_user):
        log_audit(
            db, ORG_ID, test_user.id, ACTION_CREATE, "facility",
            ip_address="192.168.1.1",
            changes={"name": "New Facility"},
        )
        db.commit()

        entry = db.query(AuditLog).filter(
            AuditLog.resource_type == "facility",
        ).first()

        assert entry is not None
        assert entry.action == "create"


class TestAuditServiceResilience:
    """Test that audit logging never blocks operations."""

    def test_audit_failure_is_non_blocking(self, db, test_user):
        """If audit logging fails, it should not raise."""
        with patch.object(db, 'add', side_effect=Exception("DB error")):
            # Should not raise
            log_audit(
                db, ORG_ID, test_user.id, ACTION_VIEW, "lead",
                resource_id="999",
            )
