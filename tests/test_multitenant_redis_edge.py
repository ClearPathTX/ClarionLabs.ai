"""
Test Suites 18-20: Multi-Tenancy, Redis Degradation, Edge Cases
Tests from activity.md Sections 18, 19, 20 (backend-relevant)
"""
import json
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock
import uuid

import pytest
import fakeredis
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# PostgreSQL type compatibility for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.activity_models import UserActivity, SecurityEvent, EventSeverity, SecurityEventType
from app.models.sqlalchemy_models import User, Organization, OrganizationMember, Conversation, Message
from app.core.security import get_current_user, get_current_admin_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.activity_api import router

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    Conversation.__table__,
    Message.__table__,
    UserActivity.__table__,
    SecurityEvent.__table__,
]


# =============================================================================
# In-memory SQLite database
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_A_ID = "org-a-0000-0000-000000000001"
ORG_B_ID = "org-b-0000-0000-000000000002"


# =============================================================================
# Redis fixture
# =============================================================================
@pytest.fixture
def redis_client():
    client = fakeredis.FakeRedis(decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()


@pytest.fixture(autouse=True)
def _patch_redis(redis_client):
    with patch("app.services.activity_service.redis_client", redis_client), \
         patch("app.services.security_service.redis_client", redis_client):
        yield


# =============================================================================
# Database fixtures
# =============================================================================
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# =============================================================================
# Seed data helpers
# =============================================================================
def make_org(db: Session, org_id: str, name: str = "Test Org"):
    org = Organization(id=org_id, name=name, slug=name.lower().replace(" ", "-"))
    db.add(org)
    db.commit()
    return org


def make_user(db: Session, email: str, role: str = "admin", full_name: str = None,
              is_active: bool = True) -> User:
    user = User(
        email=email, hashed_password="fakehash", full_name=full_name or email.split("@")[0],
        role=role, is_active=is_active, is_superuser=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int, role: str = "admin", status: str = "active"):
    mem = OrganizationMember(id=str(uuid.uuid4()), organization_id=org_id, user_id=user_id, role=role, status=status)
    db.add(mem)
    db.commit()
    return mem


def make_activity(db: Session, user_id: int, org_id: str = ORG_A_ID, **kwargs):
    defaults = dict(organization_id=org_id, user_id=user_id, endpoint="/api/v1/test", method="GET",
                    status_code=200, response_time_ms=100, ip_address="10.0.0.1", created_at=datetime.utcnow())
    defaults.update(kwargs)
    act = UserActivity(**defaults)
    db.add(act)
    db.commit()
    db.refresh(act)
    return act


def make_security_event(db: Session, org_id: str = ORG_A_ID, **kwargs):
    defaults = dict(organization_id=org_id, event_type="failed_login", severity="medium",
                    ip_address="10.0.0.1", is_resolved=False, created_at=datetime.utcnow())
    defaults.update(kwargs)
    evt = SecurityEvent(**defaults)
    db.add(evt)
    db.commit()
    db.refresh(evt)
    return evt


# =============================================================================
# App builder
# =============================================================================
def _build_app(current_user, org_id: str, is_admin: bool = True):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def override_current_user():
        return current_user

    def override_admin_user():
        if not is_admin:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Not enough permissions")
        return current_user

    def override_tenant():
        return TenantContext(
            organization=MagicMock(id=org_id), membership=MagicMock(),
            user=current_user, org_id=org_id, is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_current_admin_user] = override_admin_user
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


# =============================================================================
# Multi-org seed fixture
# =============================================================================
@pytest.fixture
def multi_org(db):
    make_org(db, ORG_A_ID, "Org A")
    make_org(db, ORG_B_ID, "Org B")

    admin_a = make_user(db, "admin-a@test.com", role="admin", full_name="Admin A")
    user_a = make_user(db, "user-a@test.com", role="rep", full_name="User A")
    admin_b = make_user(db, "admin-b@test.com", role="admin", full_name="Admin B")
    user_b = make_user(db, "user-b@test.com", role="rep", full_name="User B")

    make_membership(db, ORG_A_ID, admin_a.id, role="admin")
    make_membership(db, ORG_A_ID, user_a.id, role="member")
    make_membership(db, ORG_B_ID, admin_b.id, role="admin")
    make_membership(db, ORG_B_ID, user_b.id, role="member")

    class S:
        pass
    s = S()
    s.admin_a = admin_a
    s.user_a = user_a
    s.admin_b = admin_b
    s.user_b = user_b
    return s


# ===========================================================================
# 18. MULTI-TENANCY & ORGANIZATION SCOPING
# ===========================================================================
class TestMultiTenancy:

    def test_18_1_online_users_scoped_to_org(self, multi_org, redis_client):
        """Only org-A users returned for org-A admin."""
        # Put both orgs' users online via active_users set + presence:{id} keys
        for user in [multi_org.admin_a, multi_org.user_a, multi_org.admin_b, multi_org.user_b]:
            redis_client.sadd("active_users", str(user.id))
            redis_client.set(f"presence:{user.id}", json.dumps({
                "user_id": user.id, "last_seen": datetime.utcnow().isoformat(),
                "current_page": "/dashboard", "ip_address": "10.0.0.1",
            }))

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/online-users")
        assert resp.status_code == 200
        data = resp.json()
        user_ids = [u["user_id"] for u in data["users"]]
        assert multi_org.admin_a.id in user_ids
        assert multi_org.user_a.id in user_ids
        assert multi_org.admin_b.id not in user_ids
        assert multi_org.user_b.id not in user_ids

    def test_18_2_user_details_scoped_to_org(self, multi_org, db):
        """Admin of org-A requesting org-B user → 404."""
        make_activity(db, multi_org.user_b.id, org_id=ORG_B_ID)

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_b.id}/details")
        assert resp.status_code == 404

    def test_18_3_all_users_scoped_to_org(self, multi_org):
        """Admin of org-A sees only org-A members."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/users")
        assert resp.status_code == 200
        data = resp.json()
        emails = [u["email"] for u in data]
        assert "admin-a@test.com" in emails
        assert "user-a@test.com" in emails
        assert "admin-b@test.com" not in emails
        assert "user-b@test.com" not in emails

    def test_18_4_security_events_scoped_to_org(self, multi_org, db):
        """Only current org's security events returned."""
        make_security_event(db, org_id=ORG_A_ID, ip_address="1.1.1.1")
        make_security_event(db, org_id=ORG_A_ID, ip_address="1.1.1.2")
        make_security_event(db, org_id=ORG_B_ID, ip_address="2.2.2.1")

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/security-events")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        ips = [e["ip_address"] for e in data]
        assert "2.2.2.1" not in ips

    def test_18_5_security_summary_scoped_to_org(self, multi_org, db):
        """Security summary counts only current org."""
        make_security_event(db, org_id=ORG_A_ID)
        make_security_event(db, org_id=ORG_A_ID, severity="high")
        make_security_event(db, org_id=ORG_B_ID)
        make_security_event(db, org_id=ORG_B_ID)
        make_security_event(db, org_id=ORG_B_ID)

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/security-events/summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_events"] == 2

    def test_18_6_unresolved_events_scoped_to_org(self, multi_org, db):
        """Unresolved events only from current org."""
        make_security_event(db, org_id=ORG_A_ID, is_resolved=False)
        make_security_event(db, org_id=ORG_B_ID, is_resolved=False)
        make_security_event(db, org_id=ORG_B_ID, is_resolved=False)

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/security-events/unresolved")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1

    def test_18_7_resolve_event_enforces_org_scope(self, multi_org, db):
        """Admin of org-A cannot resolve org-B's event."""
        evt_b = make_security_event(db, org_id=ORG_B_ID, is_resolved=False)

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.post(f"/api/v1/activity/security-events/{evt_b.id}/resolve",
                          json={"notes": "Resolved"})
        assert resp.status_code == 404

    def test_18_8_top_offending_ips_scoped_to_org(self, multi_org, db):
        """Top IPs only from current org."""
        for _ in range(3):
            make_security_event(db, org_id=ORG_A_ID, ip_address="1.1.1.1")
        for _ in range(5):
            make_security_event(db, org_id=ORG_B_ID, ip_address="2.2.2.2")

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/security-events/top-ips")
        assert resp.status_code == 200
        data = resp.json()
        ips = [entry["ip_address"] for entry in data]
        assert "1.1.1.1" in ips
        assert "2.2.2.2" not in ips

    def test_18_9_unblock_ip_creates_event_in_correct_org(self, multi_org, redis_client, db):
        """Unblock IP creates admin_action event with correct organization_id."""
        redis_client.setex("blocked_ip:9.9.9.9", 3600, "blocked")

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.post("/api/v1/activity/security-events/unblock-ip", params={"ip_address": "9.9.9.9"})
        assert resp.status_code == 200

        session = TestingSessionLocal()
        evt = session.query(SecurityEvent).filter(
            SecurityEvent.event_type == "admin_action"
        ).first()
        session.close()
        assert evt is not None
        assert evt.organization_id == ORG_A_ID


# ===========================================================================
# 19. REDIS GRACEFUL DEGRADATION
# ===========================================================================
class TestRedisDegradation:

    def test_19_1_service_init_when_redis_unavailable(self):
        """Services don't crash when redis_client is None."""
        from app.services.activity_service import ActivityService
        from app.services.security_service import SecurityService
        # Patching redis_client to None — no crash on import or method calls
        with patch("app.services.activity_service.redis_client", None):
            result = ActivityService.get_online_users()
        assert result == []

    def test_19_2_presence_returns_empty_when_redis_down(self):
        """get_online_users returns [] when Redis unavailable."""
        from app.services.activity_service import ActivityService
        with patch("app.services.activity_service.redis_client", None):
            result = ActivityService.get_online_users()
        assert result == []

    def test_19_3_rate_limiting_fails_open_when_redis_down(self, multi_org):
        """Requests pass through when Redis is unavailable (fail-open)."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with patch("app.services.activity_service.redis_client", None), \
             patch("app.services.security_service.redis_client", None):
            with TestClient(app) as c:
                resp = c.get("/api/v1/activity/users")
        assert resp.status_code == 200

    def test_19_4_ip_blocking_fails_open_when_redis_down(self):
        """is_ip_blocked returns False when Redis unavailable."""
        from app.services.security_service import SecurityService
        with patch("app.services.security_service.redis_client", None):
            is_blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
        assert is_blocked is False

    def test_19_5_daily_stats_return_zeros_when_redis_down(self):
        """get_daily_stats returns zeros when Redis unavailable."""
        from app.services.activity_service import ActivityService
        with patch("app.services.activity_service.redis_client", None):
            stats = ActivityService.get_daily_stats()
        assert stats["requests"] == 0
        assert stats["unique_users"] == 0

    def test_19_6_activity_queuing_silently_fails(self):
        """queue_activity_for_batch_insert returns False when Redis down."""
        from app.workers.activity_tasks import queue_activity_for_batch_insert
        with patch("app.workers.activity_tasks.redis_client", None):
            result = queue_activity_for_batch_insert({"endpoint": "/test", "method": "GET"})
        assert result is False

    def test_19_7_failed_login_tracking_degrades_gracefully(self):
        """record_failed_login returns safe defaults when Redis down."""
        from app.services.security_service import SecurityService
        with patch("app.services.security_service.redis_client", None):
            count, locked = SecurityService.record_failed_login("1.2.3.4")
        assert count == 1
        assert locked is False


# ===========================================================================
# 20. EDGE CASES & ERROR HANDLING (backend-relevant)
# ===========================================================================
class TestEdgeCases:

    def test_20_6_user_with_no_activity(self, multi_org, db):
        """User details for user with zero activity records — all stats 0/null."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_requests_all_time"] == 0
        assert data["total_requests_30_days"] == 0
        assert data["total_requests_7_days"] == 0
        assert data["total_requests_today"] == 0
        assert data["first_activity"] is None
        assert data["last_activity"] is None

    def test_20_7_user_with_no_conversations(self, multi_org, db):
        """User with no conversations — count 0, empty list."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversations_count"] == 0
        assert data["recent_conversations"] == []

    def test_20_8_user_with_no_security_events(self, multi_org, db):
        """User with no security events — all security counts 0."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["security_events_count"] == 0
        assert data["recent_security_events"] == []

    def test_20_16_activity_trend_zero_previous_period(self, multi_org, db):
        """10 requests this week, 0 last week → trend=increasing, 100%."""
        for i in range(10):
            make_activity(db, multi_org.user_a.id, org_id=ORG_A_ID,
                          created_at=datetime.utcnow() - timedelta(days=i % 6))

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["activity_trend"] == "increasing"
        assert data["activity_trend_percent"] == 100.0

    def test_20_17_avg_response_time_null_when_no_timing(self, multi_org, db):
        """No response_time_ms data → avg_response_time_ms is null."""
        make_activity(db, multi_org.user_a.id, org_id=ORG_A_ID, response_time_ms=None)
        make_activity(db, multi_org.user_a.id, org_id=ORG_A_ID, response_time_ms=None)

        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["avg_response_time_ms"] is None

    def test_20_18_error_rate_zero_when_no_requests(self, multi_org, db):
        """User with 0 requests in 30 days → error_rate_percent=0.0."""
        app = _build_app(multi_org.admin_a, ORG_A_ID)
        with TestClient(app) as c:
            resp = c.get(f"/api/v1/activity/user/{multi_org.user_a.id}/details")
        assert resp.status_code == 200
        data = resp.json()
        assert data["error_rate_percent"] == 0.0
