"""
Tests for the Audit Trail API endpoints.

Verifies query, export, and summary endpoints return correct data.
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-audit-api-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock, AsyncMock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger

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

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import User, AuditLog, Organization, OrganizationMember
from app.core.security import get_password_hash, create_access_token
from app.routes import audit_api

ORG_ID = "00000000-0000-4000-a000-auditapi0001"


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


@pytest.fixture(scope="module")
def SessionFactory(engine):
    return sessionmaker(bind=engine)


@pytest.fixture(scope="module")
def seed_data(SessionFactory):
    """Seed org, user, member, and some audit entries."""
    db = SessionFactory()

    org = Organization(
        id=ORG_ID, name="Audit API Test", slug="audit-api-test",
        subscription_tier="free", subscription_status="active", status="active",
    )
    db.add(org)

    user = User(
        email="auditadmin@test.com",
        hashed_password=get_password_hash("TestPass123"),
        full_name="Audit Admin",
        is_active=True,
        user_type="saas",
        email_hash="audit_api_admin_hash",
    )
    db.add(user)
    db.flush()

    member = OrganizationMember(
        id="mem-audit-admin",
        organization_id=ORG_ID,
        user_id=user.id,
        role="owner",
        status="active",
    )
    db.add(member)

    # Add some audit entries
    now = datetime.utcnow()
    for i in range(5):
        db.add(AuditLog(
            organization_id=ORG_ID,
            user_id=user.id,
            action="login_success" if i % 2 == 0 else "view",
            resource_type="auth" if i % 2 == 0 else "lead",
            resource_id=str(i),
            ip_address="192.168.1.1",
            created_at=now - timedelta(hours=i),
        ))

    db.commit()
    yield {"user": user, "org": org}
    db.close()


@pytest.fixture
def db_session(SessionFactory):
    session = SessionFactory()
    yield session
    session.close()


@pytest.fixture
def client(SessionFactory, seed_data):
    app = FastAPI()
    app.include_router(audit_api.router, prefix="/saas/admin")

    Session = SessionFactory

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # Mock the require_admin_role dependency to return a proper TenantContext
    from app.core.feature_gate import require_admin_role

    async def mock_admin_role():
        ctx = MagicMock()
        ctx.org_id = ORG_ID
        ctx.organization = MagicMock()
        ctx.organization.id = ORG_ID
        ctx.user = MagicMock()
        ctx.user.id = seed_data["user"].id
        ctx.membership = MagicMock()
        ctx.membership.role = "owner"
        return ctx

    app.dependency_overrides[require_admin_role] = mock_admin_role

    return TestClient(app)


class TestAuditLogsEndpoint:
    def test_get_audit_logs(self, client):
        now = datetime.utcnow()
        date_from = (now - timedelta(days=1)).isoformat()
        date_to = (now + timedelta(hours=1)).isoformat()

        response = client.get(f"/saas/admin/audit/logs?date_from={date_from}&date_to={date_to}")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "total" in data
        assert data["total"] >= 5
        assert len(data["items"]) <= 50

    def test_filter_by_action(self, client):
        now = datetime.utcnow()
        date_from = (now - timedelta(days=1)).isoformat()
        date_to = (now + timedelta(hours=1)).isoformat()

        response = client.get(f"/saas/admin/audit/logs?date_from={date_from}&date_to={date_to}&action=view")
        assert response.status_code == 200
        data = response.json()
        for item in data["items"]:
            assert item["action"] == "view"

    def test_requires_date_params(self, client):
        response = client.get("/saas/admin/audit/logs")
        assert response.status_code == 422


class TestAuditSummaryEndpoint:
    def test_get_summary(self, client):
        now = datetime.utcnow()
        date_from = (now - timedelta(days=1)).isoformat()
        date_to = (now + timedelta(hours=1)).isoformat()

        response = client.get(f"/saas/admin/audit/logs/summary?date_from={date_from}&date_to={date_to}")
        assert response.status_code == 200
        data = response.json()
        assert "total_events" in data
        assert "by_action" in data
        assert "by_resource_type" in data
        assert "top_users" in data
        assert data["total_events"] >= 5


class TestAuditExportEndpoint:
    def test_export_csv(self, client):
        now = datetime.utcnow()
        date_from = (now - timedelta(days=1)).isoformat()
        date_to = (now + timedelta(hours=1)).isoformat()

        response = client.get(f"/saas/admin/audit/logs/export?date_from={date_from}&date_to={date_to}&format=csv")
        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]
        assert "ID" in response.text  # CSV header

    def test_export_json(self, client):
        now = datetime.utcnow()
        date_from = (now - timedelta(days=1)).isoformat()
        date_to = (now + timedelta(hours=1)).isoformat()

        response = client.get(f"/saas/admin/audit/logs/export?date_from={date_from}&date_to={date_to}&format=json")
        assert response.status_code == 200
        assert "application/json" in response.headers["content-type"]
        data = response.json()
        assert isinstance(data, list)
