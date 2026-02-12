"""
Test Suite 5: API Endpoints (activity_api.py)
Tests from activity.md Sections 5.1-5.14
"""
import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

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
# In-memory SQLite database for testing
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
# Redis fixture (DB 3 for isolation)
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
              is_active: bool = True, is_superuser: bool = False, last_login: datetime = None,
              facility_name: str = None, facility_npi: str = None, facility_phone: str = None,
              facility_address: str = None, facility_taxonomy: str = None, facility_tax_id: str = None) -> User:
    user = User(
        email=email, hashed_password="fakehash", full_name=full_name or email.split("@")[0],
        role=role, is_active=is_active, is_superuser=is_superuser, last_login=last_login,
        facility_name=facility_name, facility_npi=facility_npi, facility_phone=facility_phone,
        facility_address=facility_address, facility_taxonomy=facility_taxonomy, facility_tax_id=facility_tax_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int, status: str = "active", role: str = "admin"):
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
# FastAPI test app with dependency overrides
# =============================================================================
@pytest.fixture
def seed(db):
    make_org(db, ORG_A_ID, "Org A")
    make_org(db, ORG_B_ID, "Org B")

    admin = make_user(db, "admin@test.com", role="admin", full_name="Admin User", last_login=datetime.utcnow())
    regular = make_user(db, "regular@test.com", role="rep", full_name="Regular User")
    other = make_user(db, "other@test.com", role="admin", full_name="Other Org User")
    inactive_user = make_user(db, "inactive@test.com", role="rep", full_name="Inactive User")

    make_membership(db, ORG_A_ID, admin.id, status="active", role="admin")
    make_membership(db, ORG_A_ID, regular.id, status="active", role="member")
    make_membership(db, ORG_A_ID, inactive_user.id, status="inactive", role="member")
    make_membership(db, ORG_B_ID, other.id, status="active", role="admin")

    class S:
        pass
    s = S()
    s.admin = admin
    s.regular = regular
    s.other = other
    s.inactive_user = inactive_user
    return s


def _build_app(current_user, is_admin: bool = True):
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
        session = TestingSessionLocal()
        mem = session.query(OrganizationMember).filter(
            OrganizationMember.user_id == current_user.id,
            OrganizationMember.status == "active",
        ).first()
        org_id = mem.organization_id if mem else ORG_A_ID
        session.close()
        return TenantContext(
            organization=MagicMock(id=org_id), membership=MagicMock(),
            user=current_user, org_id=org_id, is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_current_admin_user] = override_admin_user
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


@pytest.fixture
def admin_client(seed):
    app = _build_app(seed.admin, is_admin=True)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def regular_client(seed):
    app = _build_app(seed.regular, is_admin=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def unauth_client(seed):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def fail_auth():
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Not authenticated")

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = fail_auth
    app.dependency_overrides[get_current_admin_user] = fail_auth
    app.dependency_overrides[get_tenant_context] = fail_auth
    with TestClient(app) as c:
        yield c


# ===========================================================================
# 5.1 GET /activity/online-users
# ===========================================================================
class TestOnlineUsers:

    def test_5_1_1_returns_online_users_for_admin(self, admin_client, redis_client, seed, db):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/home", "10.0.0.1")
        ActivityService.update_presence(seed.regular.id, "/leads", "10.0.0.2")
        resp = admin_client.get("/api/v1/activity/online-users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert len(data["users"]) == 2
        for u in data["users"]:
            for field in ("user_id", "email", "full_name", "last_seen", "current_page", "ip_address"):
                assert field in u

    def test_5_1_2_rejects_non_admin(self, regular_client):
        resp = regular_client.get("/api/v1/activity/online-users")
        assert resp.status_code == 403

    def test_5_1_3_rejects_unauthenticated(self, unauth_client):
        resp = unauth_client.get("/api/v1/activity/online-users")
        assert resp.status_code == 401

    def test_5_1_4_only_shows_same_org(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/home", "10.0.0.1")
        ActivityService.update_presence(seed.other.id, "/home", "10.0.0.3")
        resp = admin_client.get("/api/v1/activity/online-users")
        user_ids = [u["user_id"] for u in resp.json()["users"]]
        assert seed.admin.id in user_ids
        assert seed.other.id not in user_ids

    def test_5_1_5_excludes_inactive_members(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.inactive_user.id, "/home", "10.0.0.4")
        resp = admin_client.get("/api/v1/activity/online-users")
        user_ids = [u["user_id"] for u in resp.json()["users"]]
        assert seed.inactive_user.id not in user_ids

    def test_5_1_6_returns_empty_when_no_users_online(self, admin_client):
        resp = admin_client.get("/api/v1/activity/online-users")
        data = resp.json()
        assert data["count"] == 0
        assert data["users"] == []

    def test_5_1_7_response_matches_schema(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/home", "10.0.0.1")
        resp = admin_client.get("/api/v1/activity/online-users")
        data = resp.json()
        assert isinstance(data["count"], int)
        assert isinstance(data["users"], list)


# ===========================================================================
# 5.2 GET /activity/online-users/count
# ===========================================================================
class TestOnlineUserCount:

    def test_5_2_1_returns_count_for_authenticated(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/home", "10.0.0.1")
        resp = admin_client.get("/api/v1/activity/online-users/count")
        assert resp.status_code == 200
        assert resp.json()["count"] >= 1

    def test_5_2_2_rejects_unauthenticated(self, unauth_client):
        resp = unauth_client.get("/api/v1/activity/online-users/count")
        assert resp.status_code == 401

    def test_5_2_3_returns_zero_when_none_online(self, admin_client):
        resp = admin_client.get("/api/v1/activity/online-users/count")
        assert resp.json()["count"] == 0


# ===========================================================================
# 5.3 GET /activity/my-activity
# ===========================================================================
class TestMyActivity:

    def test_5_3_1_returns_own_activity(self, admin_client, db, seed):
        make_activity(db, seed.admin.id, endpoint="/api/chat")
        make_activity(db, seed.regular.id, endpoint="/api/leads")
        resp = admin_client.get("/api/v1/activity/my-activity")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["endpoint"] == "/api/chat"

    def test_5_3_2_default_days_7_limit_50(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(55):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=i % 6, hours=i))
        for i in range(5):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=15 + i))
        resp = admin_client.get("/api/v1/activity/my-activity")
        assert len(resp.json()) <= 50

    def test_5_3_3_days_parameter(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=1))
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=20))
        resp = admin_client.get("/api/v1/activity/my-activity?days=30")
        assert len(resp.json()) == 2

    def test_5_3_4_days_below_minimum(self, admin_client):
        assert admin_client.get("/api/v1/activity/my-activity?days=0").status_code == 422

    def test_5_3_5_days_above_maximum(self, admin_client):
        assert admin_client.get("/api/v1/activity/my-activity?days=91").status_code == 422

    def test_5_3_6_limit_parameter(self, admin_client, db, seed):
        for _ in range(10):
            make_activity(db, seed.admin.id)
        assert len(admin_client.get("/api/v1/activity/my-activity?limit=5").json()) == 5

    def test_5_3_7_limit_below_minimum(self, admin_client):
        assert admin_client.get("/api/v1/activity/my-activity?limit=0").status_code == 422

    def test_5_3_8_limit_above_maximum(self, admin_client):
        assert admin_client.get("/api/v1/activity/my-activity?limit=501").status_code == 422

    def test_5_3_9_empty_list_no_activity(self, admin_client):
        assert admin_client.get("/api/v1/activity/my-activity").json() == []

    def test_5_3_10_rejects_unauthenticated(self, unauth_client):
        assert unauth_client.get("/api/v1/activity/my-activity").status_code == 401

    def test_5_3_11_response_matches_schema(self, admin_client, db, seed):
        make_activity(db, seed.admin.id, resource_type="conversation", resource_id="42")
        item = admin_client.get("/api/v1/activity/my-activity").json()[0]
        for field in ("id", "user_id", "endpoint", "method", "status_code",
                      "response_time_ms", "ip_address", "resource_type", "resource_id", "created_at"):
            assert field in item


# ===========================================================================
# 5.4 GET /activity/user/{user_id}
# ===========================================================================
class TestUserActivityEndpoint:

    def test_5_4_1_admin_can_view_any_user(self, admin_client, db, seed):
        make_activity(db, seed.regular.id, endpoint="/api/leads")
        resp = admin_client.get(f"/api/v1/activity/user/{seed.regular.id}")
        assert resp.status_code == 200
        assert resp.json()[0]["endpoint"] == "/api/leads"

    def test_5_4_2_non_admin_rejected(self, regular_client, seed):
        assert regular_client.get(f"/api/v1/activity/user/{seed.admin.id}").status_code == 403

    def test_5_4_3_days_and_limit_params(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(30):
            make_activity(db, seed.regular.id, created_at=now - timedelta(days=i))
        assert len(admin_client.get(f"/api/v1/activity/user/{seed.regular.id}?days=14&limit=5").json()) <= 5

    def test_5_4_4_empty_list_no_activity(self, admin_client, seed):
        assert admin_client.get(f"/api/v1/activity/user/{seed.regular.id}").json() == []


# ===========================================================================
# 5.5 GET /activity/user/{user_id}/details
# ===========================================================================
class TestUserDetails:

    def _url(self, user_id):
        return f"/api/v1/activity/user/{user_id}/details"

    # --- Access control (5.5.1-5.5.5) ---
    def test_5_5_1_returns_comprehensive_profile(self, admin_client, db, seed):
        make_activity(db, seed.admin.id)
        resp = admin_client.get(self._url(seed.admin.id))
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == seed.admin.id
        assert data["email"] == "admin@test.com"

    def test_5_5_2_returns_404_for_other_org(self, admin_client, seed):
        resp = admin_client.get(self._url(seed.other.id))
        assert resp.status_code == 404

    def test_5_5_3_returns_404_for_nonexistent(self, admin_client):
        assert admin_client.get(self._url(999999)).status_code == 404

    def test_5_5_4_returns_404_for_inactive_member(self, admin_client, seed):
        assert admin_client.get(self._url(seed.inactive_user.id)).status_code == 404

    def test_5_5_5_non_admin_rejected(self, regular_client, seed):
        assert regular_client.get(self._url(seed.admin.id)).status_code == 403

    # --- Basic Info (5.5.6) ---
    def test_5_5_6_basic_info_fields(self, admin_client, db, seed):
        data = admin_client.get(self._url(seed.admin.id)).json()
        for field in ("id", "email", "full_name", "role", "is_active", "is_superuser", "created_at", "updated_at", "last_login"):
            assert field in data

    # --- Facility Info (5.5.7) ---
    def test_5_5_7_facility_info(self, db, seed):
        user = make_user(db, "facility@test.com", facility_name="Test Facility",
                         facility_npi="1234567890", facility_phone="555-1234",
                         facility_address="123 Main St", facility_taxonomy="324500000X",
                         facility_tax_id="12-3456789")
        make_membership(db, ORG_A_ID, user.id)
        app = _build_app(seed.admin, is_admin=True)
        with TestClient(app) as c:
            data = c.get(f"/api/v1/activity/user/{user.id}/details").json()
        assert data["facility_name"] == "Test Facility"
        assert data["facility_npi"] == "1234567890"

    # --- Activity Stats (5.5.8-5.5.12) ---
    def test_5_5_8_total_requests_all_time(self, admin_client, db, seed):
        for _ in range(10):
            make_activity(db, seed.admin.id)
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["total_requests_all_time"] == 10

    def test_5_5_9_total_requests_30_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(5):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=10))
        for _ in range(3):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=60))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["total_requests_30_days"] == 5

    def test_5_5_10_total_requests_7_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(4):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        for _ in range(2):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=20))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["total_requests_7_days"] == 4

    def test_5_5_11_total_requests_today(self, admin_client, db, seed):
        now = datetime.utcnow()
        today_start = now.replace(hour=1, minute=0, second=0)
        for _ in range(3):
            make_activity(db, seed.admin.id, created_at=today_start)
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=2))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["total_requests_today"] == 3

    def test_5_5_12_first_and_last_activity(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=50))
        make_activity(db, seed.admin.id, created_at=now - timedelta(hours=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["first_activity"] is not None
        assert data["last_activity"] is not None

    # --- Usage Patterns (5.5.13-5.5.16) ---
    def test_5_5_13_most_used_endpoints(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, endpoint="/api/chat", created_at=now - timedelta(days=5))
        for _ in range(5):
            make_activity(db, seed.admin.id, endpoint="/api/leads", created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        eps = data["most_used_endpoints"]
        assert len(eps) >= 2
        assert eps[0]["endpoint"] == "/api/chat"
        assert eps[0]["count"] == 10

    def test_5_5_14_peak_activity_hours(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(5):
            make_activity(db, seed.admin.id, created_at=now.replace(hour=9) - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert len(data["peak_activity_hours"]) >= 1
        assert "hour" in data["peak_activity_hours"][0]
        assert "count" in data["peak_activity_hours"][0]

    def test_5_5_15_avg_requests_per_day(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(30):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["avg_requests_per_day"] == 1.0  # 30 / 30

    def test_5_5_16_days_active(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(5):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=i * 2))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["days_active"] == 5

    # --- Browser/Device Detection (5.5.17-5.5.25) ---
    def test_5_5_17_browser_chrome(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 Chrome/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Chrome" in data["browsers_used"]

    def test_5_5_18_browser_firefox(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 Firefox/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Firefox" in data["browsers_used"]

    def test_5_5_19_browser_safari(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 Safari/537.36", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Safari" in data["browsers_used"]

    def test_5_5_20_browser_edge(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 Edge/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Edge" in data["browsers_used"]

    def test_5_5_21_device_windows(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 (Windows NT 10.0) Chrome/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Windows" in data["devices_used"]

    def test_5_5_22_device_mac(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 (Macintosh; Intel) Chrome/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Mac" in data["devices_used"]

    def test_5_5_23_device_iphone(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 (iPhone; CPU) Safari/604", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "iPhone" in data["devices_used"]

    def test_5_5_24_device_android(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 (Android 13) Chrome/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Android" in data["devices_used"]

    def test_5_5_25_device_linux(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, user_agent="Mozilla/5.0 (X11; Linux x86_64) Firefox/120", created_at=now - timedelta(days=1))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert "Linux" in data["devices_used"]

    # --- Security Info (5.5.26-5.5.36) ---
    def test_5_5_26_unique_ips_used(self, admin_client, db, seed):
        for i, ip in enumerate(["1.1.1.1", "2.2.2.2", "3.3.3.3"]):
            make_activity(db, seed.admin.id, ip_address=ip)
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["unique_ips_used"] == 3

    def test_5_5_27_recent_ips(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(15):
            make_activity(db, seed.admin.id, ip_address=f"10.0.0.{i}", created_at=now - timedelta(days=i))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert len(data["recent_ips"]) <= 10
        ip_entry = data["recent_ips"][0]
        assert "ip" in ip_entry
        assert "last_seen" in ip_entry
        assert "requests" in ip_entry

    def test_5_5_28_login_attempts_30_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(5):
            make_activity(db, seed.admin.id, endpoint="/auth/login", ip_address="10.0.0.1", created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["login_attempts_30_days"] >= 5

    def test_5_5_29_failed_login_attempts_30_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(3):
            make_security_event(db, user_id=seed.admin.id, event_type="failed_login", created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["failed_login_attempts_30_days"] == 3

    def test_5_5_30_security_events_count(self, admin_client, db, seed):
        for _ in range(7):
            make_security_event(db, user_id=seed.admin.id)
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["security_events_count"] == 7

    def test_5_5_31_security_events_by_type(self, admin_client, db, seed):
        for _ in range(3):
            make_security_event(db, user_id=seed.admin.id, event_type="failed_login")
        for _ in range(2):
            make_security_event(db, user_id=seed.admin.id, event_type="rate_limit_exceeded")
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["security_events_by_type"]["failed_login"] == 3
        assert data["security_events_by_type"]["rate_limit_exceeded"] == 2

    def test_5_5_32_unresolved_security_events_count(self, admin_client, db, seed):
        make_security_event(db, user_id=seed.admin.id, is_resolved=False)
        make_security_event(db, user_id=seed.admin.id, is_resolved=False)
        make_security_event(db, user_id=seed.admin.id, is_resolved=True)
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["unresolved_security_events_count"] == 2

    def test_5_5_33_critical_security_events_count(self, admin_client, db, seed):
        make_security_event(db, user_id=seed.admin.id, severity="critical")
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["critical_security_events_count"] == 1

    def test_5_5_34_high_security_events_count(self, admin_client, db, seed):
        for _ in range(3):
            make_security_event(db, user_id=seed.admin.id, severity="high")
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["high_security_events_count"] == 3

    def test_5_5_35_rate_limit_violations_30_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(2):
            make_security_event(db, user_id=seed.admin.id, event_type="rate_limit_exceeded", created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["rate_limit_violations_30_days"] == 2

    def test_5_5_36_recent_security_events(self, admin_client, db, seed):
        for i in range(15):
            make_security_event(db, user_id=seed.admin.id, created_at=datetime.utcnow() - timedelta(hours=i))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert len(data["recent_security_events"]) == 10
        evt = data["recent_security_events"][0]
        for field in ("id", "event_type", "severity", "ip_address", "is_resolved", "created_at"):
            assert field in evt

    # --- Session Info (5.5.37-5.5.38) ---
    def test_5_5_37_is_currently_online(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/dashboard", "10.0.0.1")
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["is_currently_online"] is True
        assert data["current_page"] is not None
        assert data["current_ip"] is not None

    def test_5_5_38_is_currently_offline(self, admin_client, seed):
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["is_currently_online"] is False
        assert data["current_page"] is None
        assert data["current_ip"] is None
        assert data["last_seen"] is None

    # --- Resource Usage (5.5.39-5.5.42) ---
    def test_5_5_39_conversations_count(self, admin_client, db, seed):
        for i in range(5):
            conv = Conversation(organization_id=ORG_A_ID, title=f"Conv {i}", user_id=seed.admin.id)
            db.add(conv)
        db.commit()
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["conversations_count"] == 5

    def test_5_5_40_recent_conversations(self, admin_client, db, seed):
        for i in range(25):
            conv = Conversation(organization_id=ORG_A_ID, title=f"Conv {i}", user_id=seed.admin.id)
            db.add(conv)
        db.commit()
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert len(data["recent_conversations"]) <= 20
        c = data["recent_conversations"][0]
        for field in ("id", "title", "created_at", "message_count"):
            assert field in c

    def test_5_5_41_last_message_preview_truncated(self, admin_client, db, seed):
        conv = Conversation(organization_id=ORG_A_ID, title="Test", user_id=seed.admin.id)
        db.add(conv)
        db.commit()
        db.refresh(conv)
        msg = Message(organization_id=ORG_A_ID, conversation_id=conv.id, role="user", content="A" * 200)
        db.add(msg)
        db.commit()
        data = admin_client.get(self._url(seed.admin.id)).json()
        preview = data["recent_conversations"][0]["last_message_preview"]
        assert len(preview) == 103  # 100 + "..."
        assert preview.endswith("...")

    def test_5_5_42_resources_accessed(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(10):
            make_activity(db, seed.admin.id, resource_type="conversation", resource_id=str(i), created_at=now - timedelta(days=5))
        for i in range(5):
            make_activity(db, seed.admin.id, resource_type="lead", resource_id=str(i), created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["resources_accessed"]["conversation"] == 10
        assert data["resources_accessed"]["lead"] == 5

    # --- Recent Activity (5.5.43) ---
    def test_5_5_43_recent_activity(self, admin_client, db, seed):
        for i in range(60):
            make_activity(db, seed.admin.id, created_at=datetime.utcnow() - timedelta(hours=i))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert len(data["recent_activity"]) == 50
        act = data["recent_activity"][0]
        for field in ("id", "endpoint", "method", "status_code", "response_time_ms", "ip_address", "created_at"):
            assert field in act

    # --- Performance Metrics (5.5.44-5.5.46) ---
    def test_5_5_44_avg_response_time_ms(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, response_time_ms=150, created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["avg_response_time_ms"] == 150.0

    def test_5_5_45_error_rate_percent(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(80):
            make_activity(db, seed.admin.id, status_code=200, created_at=now - timedelta(days=5))
        for _ in range(20):
            make_activity(db, seed.admin.id, status_code=500, created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["error_rate_percent"] == 20.0

    def test_5_5_46_error_and_success_counts(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(80):
            make_activity(db, seed.admin.id, status_code=200, created_at=now - timedelta(days=5))
        for _ in range(20):
            make_activity(db, seed.admin.id, status_code=400, created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["error_count_30_days"] == 20
        assert data["success_count_30_days"] == 80

    # --- Engagement Metrics (5.5.47-5.5.55) ---
    def test_5_5_47_activity_trend_increasing(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(50):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        for _ in range(30):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=10))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_trend"] == "increasing"

    def test_5_5_48_activity_trend_decreasing(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(20):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        for _ in range(50):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=10))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_trend"] == "decreasing"

    def test_5_5_49_activity_trend_stable(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(50):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        for _ in range(48):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=10))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_trend"] == "stable"

    def test_5_5_50_activity_trend_no_previous(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_trend"] == "increasing"
        assert data["activity_trend_percent"] == 100.0

    def test_5_5_51_activity_trend_no_activity(self, admin_client, seed):
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_trend"] == "stable"
        assert data["activity_trend_percent"] == 0.0

    def test_5_5_52_activity_rank(self, admin_client, db, seed):
        now = datetime.utcnow()
        # admin has less activity than regular
        for _ in range(5):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=5))
        for _ in range(20):
            make_activity(db, seed.regular.id, created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["activity_rank"] >= 1

    def test_5_5_53_total_users_count(self, admin_client, seed):
        data = admin_client.get(self._url(seed.admin.id)).json()
        # admin + regular are active members of org-A
        assert data["total_users_count"] == 2

    def test_5_5_54_days_since_last_active(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["days_since_last_active"] == 3

    def test_5_5_55_days_since_last_active_null(self, admin_client, seed):
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["days_since_last_active"] is None

    # --- HTTP Methods Breakdown (5.5.56) ---
    def test_5_5_56_http_methods_breakdown(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(50):
            make_activity(db, seed.admin.id, method="GET", created_at=now - timedelta(days=5))
        for _ in range(30):
            make_activity(db, seed.admin.id, method="POST", created_at=now - timedelta(days=5))
        for _ in range(10):
            make_activity(db, seed.admin.id, method="PUT", created_at=now - timedelta(days=5))
        data = admin_client.get(self._url(seed.admin.id)).json()
        assert data["http_methods_breakdown"]["GET"] == 50
        assert data["http_methods_breakdown"]["POST"] == 30
        assert data["http_methods_breakdown"]["PUT"] == 10


# ===========================================================================
# 5.6 GET /activity/users
# ===========================================================================
class TestAllUsers:

    def test_5_6_1_returns_all_users_in_org(self, admin_client, seed):
        resp = admin_client.get("/api/v1/activity/users")
        assert resp.status_code == 200
        data = resp.json()
        emails = [u["email"] for u in data]
        assert "admin@test.com" in emails
        assert "regular@test.com" in emails

    def test_5_6_2_user_fields(self, admin_client, seed):
        data = admin_client.get("/api/v1/activity/users").json()
        u = data[0]
        for field in ("id", "email", "full_name", "role", "is_active", "created_at",
                       "last_login", "is_online", "total_requests_7_days", "last_activity"):
            assert field in u

    def test_5_6_3_is_online_reflects_presence(self, admin_client, redis_client, seed):
        from app.services.activity_service import ActivityService
        ActivityService.update_presence(seed.admin.id, "/home", "10.0.0.1")
        data = admin_client.get("/api/v1/activity/users").json()
        user_map = {u["id"]: u for u in data}
        assert user_map[seed.admin.id]["is_online"] is True
        assert user_map[seed.regular.id]["is_online"] is False

    def test_5_6_4_total_requests_7_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(7):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        data = admin_client.get("/api/v1/activity/users").json()
        user_map = {u["id"]: u for u in data}
        assert user_map[seed.admin.id]["total_requests_7_days"] == 7

    def test_5_6_5_last_activity_timestamp(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(hours=2))
        data = admin_client.get("/api/v1/activity/users").json()
        user_map = {u["id"]: u for u in data}
        assert user_map[seed.admin.id]["last_activity"] is not None

    def test_5_6_6_only_same_org(self, admin_client, seed):
        data = admin_client.get("/api/v1/activity/users").json()
        emails = [u["email"] for u in data]
        assert "other@test.com" not in emails

    def test_5_6_7_only_active_members(self, admin_client, seed):
        data = admin_client.get("/api/v1/activity/users").json()
        emails = [u["email"] for u in data]
        assert "inactive@test.com" not in emails

    def test_5_6_8_ordered_by_last_login_desc(self, admin_client, seed):
        data = admin_client.get("/api/v1/activity/users").json()
        # admin has last_login set, regular does not
        assert data[0]["email"] == "admin@test.com"

    def test_5_6_9_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/users").status_code == 403

    def test_5_6_10_graceful_fallback_on_error(self, seed):
        """On DB error, returns fallback list with just the current admin user."""
        app = _build_app(seed.admin, is_admin=True)

        # Provide a session that yields but raises on query, so the endpoint
        # try/except inside the route handler actually catches the error.
        def broken_db():
            session = MagicMock()
            session.query.side_effect = Exception("DB down")
            yield session

        app.dependency_overrides[get_db] = broken_db
        with TestClient(app) as c:
            resp = c.get("/api/v1/activity/users")
        # The endpoint catches exceptions and returns fallback
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1


# ===========================================================================
# 5.7 GET /activity/analytics
# ===========================================================================
class TestActivityAnalytics:

    def test_5_7_1_returns_analytics_default_30_days(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=5))
        resp = admin_client.get("/api/v1/activity/analytics")
        assert resp.status_code == 200
        data = resp.json()
        assert data["period_days"] == 30

    def test_5_7_2_days_parameter(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=3))
        resp = admin_client.get("/api/v1/activity/analytics?days=7")
        assert resp.json()["period_days"] == 7

    def test_5_7_3_days_validation(self, admin_client):
        assert admin_client.get("/api/v1/activity/analytics?days=0").status_code == 422
        assert admin_client.get("/api/v1/activity/analytics?days=91").status_code == 422

    def test_5_7_4_total_requests(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert data["total_requests"] == 10

    def test_5_7_5_unique_users(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, created_at=now - timedelta(days=5))
        make_activity(db, seed.regular.id, created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert data["unique_users"] == 2

    def test_5_7_6_avg_response_time_ms(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(5):
            make_activity(db, seed.admin.id, response_time_ms=200, created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert data["avg_response_time_ms"] == 200.0

    def test_5_7_7_avg_response_time_null_no_data(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_activity(db, seed.admin.id, response_time_ms=None, created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert data["avg_response_time_ms"] is None

    def test_5_7_8_error_rate_percent(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(90):
            make_activity(db, seed.admin.id, status_code=200, created_at=now - timedelta(days=5))
        for _ in range(10):
            make_activity(db, seed.admin.id, status_code=500, created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert data["error_rate_percent"] == 10.0

    def test_5_7_9_daily_active_users(self, admin_client, db, seed):
        now = datetime.utcnow()
        for i in range(3):
            make_activity(db, seed.admin.id, created_at=now - timedelta(days=i))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert isinstance(data["daily_active_users"], list)
        if data["daily_active_users"]:
            dau = data["daily_active_users"][0]
            assert "date" in dau
            assert "count" in dau

    def test_5_7_10_top_endpoints(self, admin_client, db, seed):
        now = datetime.utcnow()
        for _ in range(10):
            make_activity(db, seed.admin.id, endpoint="/api/chat", created_at=now - timedelta(days=5))
        data = admin_client.get("/api/v1/activity/analytics").json()
        assert isinstance(data["top_endpoints"], list)
        if data["top_endpoints"]:
            ep = data["top_endpoints"][0]
            assert "endpoint" in ep
            assert "count" in ep

    def test_5_7_11_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/analytics").status_code == 403


# ===========================================================================
# 5.8 GET /activity/analytics/daily-stats
# ===========================================================================
class TestDailyStats:

    def test_5_8_1_returns_today_by_default(self, admin_client, redis_client):
        today = datetime.utcnow().strftime("%Y-%m-%d")
        redis_client.set(f"stats:daily:{today}:requests", "42")
        resp = admin_client.get("/api/v1/activity/analytics/daily-stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["date"] == today

    def test_5_8_2_custom_date_parameter(self, admin_client, redis_client):
        redis_client.set("stats:daily:2025-01-15:requests", "10")
        resp = admin_client.get("/api/v1/activity/analytics/daily-stats?date=2025-01-15")
        data = resp.json()
        assert data["date"] == "2025-01-15"

    def test_5_8_3_returns_zeros_no_data(self, admin_client):
        resp = admin_client.get("/api/v1/activity/analytics/daily-stats?date=2099-01-01")
        data = resp.json()
        assert data["requests"] == 0
        assert data["unique_users"] == 0

    def test_5_8_4_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/analytics/daily-stats").status_code == 403

    def test_5_8_5_data_from_redis(self, admin_client, redis_client):
        today = datetime.utcnow().strftime("%Y-%m-%d")
        redis_client.set(f"stats:daily:{today}:requests", "99")
        redis_client.sadd(f"stats:daily:{today}:unique_users", "1", "2", "3")
        data = admin_client.get("/api/v1/activity/analytics/daily-stats").json()
        assert data["requests"] == 99
        assert data["unique_users"] == 3


# ===========================================================================
# 5.9 GET /activity/security-events
# ===========================================================================
class TestSecurityEvents:

    def test_5_9_1_returns_events_default_filters(self, admin_client, db, seed):
        for _ in range(3):
            make_security_event(db)
        resp = admin_client.get("/api/v1/activity/security-events")
        assert resp.status_code == 200
        assert len(resp.json()) == 3

    def test_5_9_2_filter_by_event_type(self, admin_client, db, seed):
        make_security_event(db, event_type="failed_login")
        make_security_event(db, event_type="rate_limit_exceeded")
        data = admin_client.get("/api/v1/activity/security-events?event_type=failed_login").json()
        assert all(e["event_type"] == "failed_login" for e in data)

    def test_5_9_3_filter_by_severity(self, admin_client, db, seed):
        make_security_event(db, severity="critical")
        make_security_event(db, severity="low")
        data = admin_client.get("/api/v1/activity/security-events?severity=critical").json()
        assert all(e["severity"] == "critical" for e in data)

    def test_5_9_4_filter_by_is_resolved(self, admin_client, db, seed):
        make_security_event(db, is_resolved=False)
        make_security_event(db, is_resolved=True)
        data = admin_client.get("/api/v1/activity/security-events?is_resolved=false").json()
        assert all(not e["is_resolved"] for e in data)

    def test_5_9_5_filter_by_ip_address(self, admin_client, db, seed):
        make_security_event(db, ip_address="1.2.3.4")
        make_security_event(db, ip_address="5.6.7.8")
        data = admin_client.get("/api/v1/activity/security-events?ip_address=1.2.3.4").json()
        assert all(e["ip_address"] == "1.2.3.4" for e in data)

    def test_5_9_6_days_parameter(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_security_event(db, created_at=now - timedelta(days=5))
        make_security_event(db, created_at=now - timedelta(days=25))
        data = admin_client.get("/api/v1/activity/security-events?days=30").json()
        assert len(data) == 2

    def test_5_9_7_days_validation(self, admin_client):
        assert admin_client.get("/api/v1/activity/security-events?days=0").status_code == 422
        assert admin_client.get("/api/v1/activity/security-events?days=366").status_code == 422

    def test_5_9_8_limit_parameter(self, admin_client, db, seed):
        for _ in range(20):
            make_security_event(db)
        data = admin_client.get("/api/v1/activity/security-events?limit=10").json()
        assert len(data) == 10

    def test_5_9_9_offset_parameter(self, admin_client, db, seed):
        for i in range(20):
            make_security_event(db, ip_address=f"10.0.0.{i}")
        all_data = admin_client.get("/api/v1/activity/security-events?limit=20").json()
        paged_data = admin_client.get("/api/v1/activity/security-events?offset=10&limit=10").json()
        assert len(paged_data) == 10
        assert paged_data[0]["id"] == all_data[10]["id"]

    def test_5_9_10_scoped_to_org(self, admin_client, db, seed):
        make_security_event(db, org_id=ORG_A_ID)
        make_security_event(db, org_id=ORG_B_ID)
        data = admin_client.get("/api/v1/activity/security-events").json()
        assert len(data) == 1

    def test_5_9_11_multiple_filters_combined(self, admin_client, db, seed):
        make_security_event(db, severity="high", is_resolved=False, event_type="failed_login")
        make_security_event(db, severity="low", is_resolved=False, event_type="failed_login")
        make_security_event(db, severity="high", is_resolved=True, event_type="failed_login")
        data = admin_client.get("/api/v1/activity/security-events?severity=high&is_resolved=false&event_type=failed_login").json()
        assert len(data) == 1

    def test_5_9_12_response_matches_schema(self, admin_client, db, seed):
        make_security_event(db, description="Test event", user_agent="TestBrowser")
        data = admin_client.get("/api/v1/activity/security-events").json()
        evt = data[0]
        for field in ("id", "event_type", "severity", "ip_address", "is_resolved", "created_at"):
            assert field in evt

    def test_5_9_13_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/security-events").status_code == 403


# ===========================================================================
# 5.10 GET /activity/security-events/summary
# ===========================================================================
class TestSecuritySummary:

    def test_5_10_1_returns_summary_default_7_days(self, admin_client, db, seed):
        make_security_event(db)
        resp = admin_client.get("/api/v1/activity/security-events/summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["period_days"] == 7
        for field in ("total_events", "total_unresolved", "by_severity", "by_type", "unresolved_by_severity"):
            assert field in data

    def test_5_10_2_by_severity_counts(self, admin_client, db, seed):
        for _ in range(2):
            make_security_event(db, severity="critical")
        for _ in range(3):
            make_security_event(db, severity="high")
        data = admin_client.get("/api/v1/activity/security-events/summary").json()
        assert data["by_severity"]["critical"] == 2
        assert data["by_severity"]["high"] == 3

    def test_5_10_3_by_type_counts(self, admin_client, db, seed):
        for _ in range(4):
            make_security_event(db, event_type="failed_login")
        for _ in range(3):
            make_security_event(db, event_type="rate_limit_exceeded")
        data = admin_client.get("/api/v1/activity/security-events/summary").json()
        assert data["by_type"]["failed_login"] == 4
        assert data["by_type"]["rate_limit_exceeded"] == 3

    def test_5_10_4_unresolved_by_severity(self, admin_client, db, seed):
        make_security_event(db, severity="high", is_resolved=False)
        make_security_event(db, severity="high", is_resolved=False)
        make_security_event(db, severity="high", is_resolved=True)
        data = admin_client.get("/api/v1/activity/security-events/summary").json()
        assert data["unresolved_by_severity"].get("high", 0) == 2

    def test_5_10_5_days_parameter(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_security_event(db, created_at=now - timedelta(days=20))
        data = admin_client.get("/api/v1/activity/security-events/summary?days=30").json()
        assert data["period_days"] == 30
        assert data["total_events"] == 1

    def test_5_10_6_scoped_to_org(self, admin_client, db, seed):
        make_security_event(db, org_id=ORG_A_ID)
        make_security_event(db, org_id=ORG_B_ID)
        data = admin_client.get("/api/v1/activity/security-events/summary").json()
        assert data["total_events"] == 1

    def test_5_10_7_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/security-events/summary").status_code == 403


# ===========================================================================
# 5.11 GET /activity/security-events/unresolved
# ===========================================================================
class TestUnresolvedEvents:

    def test_5_11_1_returns_only_unresolved(self, admin_client, db, seed):
        make_security_event(db, is_resolved=False)
        make_security_event(db, is_resolved=False)
        make_security_event(db, is_resolved=False)
        make_security_event(db, is_resolved=True)
        make_security_event(db, is_resolved=True)
        data = admin_client.get("/api/v1/activity/security-events/unresolved").json()
        assert len(data) == 3

    def test_5_11_2_filter_by_severity(self, admin_client, db, seed):
        make_security_event(db, severity="critical", is_resolved=False)
        make_security_event(db, severity="low", is_resolved=False)
        data = admin_client.get("/api/v1/activity/security-events/unresolved?severity=critical").json()
        assert len(data) == 1
        assert data[0]["severity"] == "critical"

    def test_5_11_3_limit_parameter(self, admin_client, db, seed):
        for _ in range(10):
            make_security_event(db, is_resolved=False)
        data = admin_client.get("/api/v1/activity/security-events/unresolved?limit=5").json()
        assert len(data) == 5

    def test_5_11_4_limit_validation(self, admin_client):
        assert admin_client.get("/api/v1/activity/security-events/unresolved?limit=201").status_code == 422

    def test_5_11_5_scoped_to_org(self, admin_client, db, seed):
        make_security_event(db, org_id=ORG_A_ID, is_resolved=False)
        make_security_event(db, org_id=ORG_B_ID, is_resolved=False)
        data = admin_client.get("/api/v1/activity/security-events/unresolved").json()
        assert len(data) == 1

    def test_5_11_6_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/security-events/unresolved").status_code == 403


# ===========================================================================
# 5.12 POST /activity/security-events/{event_id}/resolve
# ===========================================================================
class TestResolveEvent:

    def test_5_12_1_resolves_unresolved_event(self, admin_client, db, seed):
        evt = make_security_event(db, is_resolved=False)
        resp = admin_client.post(f"/api/v1/activity/security-events/{evt.id}/resolve", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_resolved"] is True
        assert data["resolved_by"] == seed.admin.id
        assert data["resolved_at"] is not None

    def test_5_12_2_accepts_resolution_notes(self, admin_client, db, seed):
        evt = make_security_event(db, is_resolved=False)
        resp = admin_client.post(
            f"/api/v1/activity/security-events/{evt.id}/resolve",
            json={"resolution_notes": "False alarm"},
        )
        assert resp.json()["resolution_notes"] == "False alarm"

    def test_5_12_3_resolution_notes_optional(self, admin_client, db, seed):
        evt = make_security_event(db, is_resolved=False)
        resp = admin_client.post(f"/api/v1/activity/security-events/{evt.id}/resolve", json={})
        assert resp.status_code == 200

    def test_5_12_4_returns_404_nonexistent(self, admin_client, seed):
        resp = admin_client.post("/api/v1/activity/security-events/999999/resolve", json={})
        assert resp.status_code == 404

    def test_5_12_5_returns_404_different_org(self, admin_client, db, seed):
        evt = make_security_event(db, org_id=ORG_B_ID, is_resolved=False)
        resp = admin_client.post(f"/api/v1/activity/security-events/{evt.id}/resolve", json={})
        assert resp.status_code == 404

    def test_5_12_6_non_admin_rejected(self, regular_client, db, seed):
        evt = make_security_event(db, is_resolved=False)
        resp = regular_client.post(f"/api/v1/activity/security-events/{evt.id}/resolve", json={})
        assert resp.status_code == 403

    def test_5_12_7_resolving_already_resolved(self, admin_client, db, seed):
        evt = make_security_event(db, is_resolved=True)
        resp = admin_client.post(f"/api/v1/activity/security-events/{evt.id}/resolve", json={})
        assert resp.status_code == 200
        assert resp.json()["is_resolved"] is True


# ===========================================================================
# 5.13 GET /activity/security-events/top-ips
# ===========================================================================
class TestTopIPs:

    def test_5_13_1_returns_ips_sorted_by_count(self, admin_client, db, seed):
        for _ in range(5):
            make_security_event(db, ip_address="1.1.1.1")
        for _ in range(3):
            make_security_event(db, ip_address="2.2.2.2")
        data = admin_client.get("/api/v1/activity/security-events/top-ips").json()
        assert data[0]["ip_address"] == "1.1.1.1"
        assert data[0]["event_count"] == 5
        assert data[1]["ip_address"] == "2.2.2.2"
        assert data[1]["event_count"] == 3

    def test_5_13_2_days_parameter(self, admin_client, db, seed):
        now = datetime.utcnow()
        make_security_event(db, ip_address="1.1.1.1", created_at=now - timedelta(days=20))
        data = admin_client.get("/api/v1/activity/security-events/top-ips?days=30").json()
        assert len(data) == 1

    def test_5_13_3_limit_parameter(self, admin_client, db, seed):
        for i in range(10):
            make_security_event(db, ip_address=f"10.0.0.{i}")
        data = admin_client.get("/api/v1/activity/security-events/top-ips?limit=3").json()
        assert len(data) == 3

    def test_5_13_4_scoped_to_org(self, admin_client, db, seed):
        make_security_event(db, org_id=ORG_A_ID, ip_address="1.1.1.1")
        make_security_event(db, org_id=ORG_B_ID, ip_address="2.2.2.2")
        data = admin_client.get("/api/v1/activity/security-events/top-ips").json()
        ips = [d["ip_address"] for d in data]
        assert "1.1.1.1" in ips
        assert "2.2.2.2" not in ips

    def test_5_13_5_non_admin_rejected(self, regular_client):
        assert regular_client.get("/api/v1/activity/security-events/top-ips").status_code == 403


# ===========================================================================
# 5.14 POST /activity/security-events/unblock-ip
# ===========================================================================
class TestUnblockIP:

    def test_5_14_1_unblocks_blocked_ip(self, admin_client, redis_client, db, seed):
        redis_client.setex("blocked_ip:1.2.3.4", 900, json.dumps({"reason": "test"}))
        resp = admin_client.post("/api/v1/activity/security-events/unblock-ip?ip_address=1.2.3.4")
        assert resp.status_code == 200
        assert "1.2.3.4" in resp.json()["message"]
        assert "unblocked" in resp.json()["message"]

    def test_5_14_2_creates_admin_action_event(self, admin_client, redis_client, db, seed):
        redis_client.setex("blocked_ip:1.2.3.4", 900, json.dumps({"reason": "test"}))
        admin_client.post("/api/v1/activity/security-events/unblock-ip?ip_address=1.2.3.4")
        session = TestingSessionLocal()
        evt = session.query(SecurityEvent).filter(SecurityEvent.event_type == "admin_action").first()
        assert evt is not None
        assert evt.severity == "low"
        assert "admin@test.com" in evt.description
        session.close()

    def test_5_14_3_ip_address_required(self, admin_client):
        resp = admin_client.post("/api/v1/activity/security-events/unblock-ip")
        assert resp.status_code == 422

    def test_5_14_4_returns_500_when_redis_unavailable(self, admin_client, seed):
        with patch("app.services.security_service.SecurityService.unblock_ip", return_value=False):
            resp = admin_client.post("/api/v1/activity/security-events/unblock-ip?ip_address=1.2.3.4")
        assert resp.status_code == 500

    def test_5_14_5_clears_both_redis_keys(self, admin_client, redis_client, db, seed):
        redis_client.setex("blocked_ip:1.2.3.4", 900, json.dumps({"reason": "test"}))
        redis_client.setex("failed_login:1.2.3.4", 900, "5")
        admin_client.post("/api/v1/activity/security-events/unblock-ip?ip_address=1.2.3.4")
        assert redis_client.exists("blocked_ip:1.2.3.4") == 0
        assert redis_client.exists("failed_login:1.2.3.4") == 0

    def test_5_14_6_non_admin_rejected(self, regular_client):
        assert regular_client.post("/api/v1/activity/security-events/unblock-ip?ip_address=1.2.3.4").status_code == 403
