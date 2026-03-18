"""
SaaS Auth Flow Integration Tests

Exercises the full authentication lifecycle against app/routes/saas_api.py:
  Register → Verify Email → Login → Profile → Refresh → Logout

Uses SQLite in-memory DB (same pattern as conftest.py) with mocked email
service and RLS activation.
"""

import os

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-saas-auth-e2e-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from fastapi import FastAPI
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# PostgreSQL type compatibility for SQLite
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


# Now safe to import app modules
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, RevokedToken,
    Conversation, Message, Notification, CampaignAlert,
    UserEmailPreference, MessageTemplate, LLMTokenUsage,
    AdGroupPerformance, FacilityService,
)
from app.models.activity_models import UserActivity, SecurityEvent
from app.models.saas_models import SaaSRefreshToken
from app.routes import saas_api
from app.core.saas_security import create_saas_access_token

# ---------------------------------------------------------------------------
# Tables required for SaaS auth tests
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    FacilityService.__table__,
    AdGroupPerformance.__table__,
    CampaignAlert.__table__,
    UserEmailPreference.__table__,
    Conversation.__table__,
    Message.__table__,
    Notification.__table__,
    MessageTemplate.__table__,
    LLMTokenUsage.__table__,
    UserActivity.__table__,
    SecurityEvent.__table__,
    SaaSRefreshToken.__table__,
]

# Minimal FastAPI app with only the SaaS router
_app = FastAPI(title="SaaS Auth E2E Test App")
_app.include_router(saas_api.router)

# ---------------------------------------------------------------------------
# Default registration payload
# ---------------------------------------------------------------------------
_REG_PAYLOAD = {
    "email": "testuser@example.com",
    "password": "SecurePass123!",
    "company_name": "Test Corp",
    "first_name": "Jane",
    "last_name": "Doe",
    "baa_accepted": False,
}


def _extract_verification_token(client):
    """Extract verification token from the mocked email service's last call."""
    call_args = client._mock_email.send_verification_email.call_args
    return call_args.kwargs.get(
        "verification_token",
        call_args[1].get("verification_token") if len(call_args) > 1 else None,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def test_engine():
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
    yield engine


@pytest.fixture
def db_session(test_engine):
    """Yield a fresh DB session; clean up all rows after each test."""
    TestSession = sessionmaker(bind=test_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def client(db_session):
    """TestClient with DB override, mocked email service, and mocked RLS."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    _app.dependency_overrides[get_db] = _override_get_db

    with patch("app.routes.saas_api.email_service") as mock_email, \
         patch("app.routes.saas_api.activate_rls"):
        mock_email.send_verification_email = MagicMock()
        with TestClient(_app) as tc:
            tc._mock_email = mock_email
            yield tc

    _app.dependency_overrides.clear()


@pytest.fixture
def registered_user(client):
    """Register a user and return useful data for subsequent tests."""
    resp = client.post("/saas/register", json=_REG_PAYLOAD)
    assert resp.status_code == 201
    data = resp.json()
    # Capture the verification token passed to the email service
    call_args = client._mock_email.send_verification_email.call_args
    verification_token = call_args.kwargs.get(
        "verification_token",
        call_args[1].get("verification_token") if len(call_args) > 1 else None,
    )
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "user_id": data["user_id"],
        "email": _REG_PAYLOAD["email"],
        "password": _REG_PAYLOAD["password"],
        "verification_token": verification_token,
    }


# =========================================================================
# Happy Path
# =========================================================================
class TestAuthHappyPath:

    def test_register_success(self, client):
        resp = client.post("/saas/register", json=_REG_PAYLOAD)
        assert resp.status_code == 201
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert data["user_id"]
        # Verify email service was called
        client._mock_email.send_verification_email.assert_called_once()

    def test_verify_email(self, client, registered_user):
        token = registered_user["verification_token"]
        assert token is not None, "Verification token not captured from email mock"
        resp = client.post("/saas/verify-email", json={"token": token})
        assert resp.status_code == 200
        body = resp.json()
        assert body["verified"] is True

    def test_login_blocked_without_verification(self, client, registered_user):
        """Login should fail with 403 if email is not verified."""
        resp = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        })
        assert resp.status_code == 403
        assert "verify your email" in resp.json()["detail"].lower()

    def test_login_success(self, client, registered_user):
        # Must verify email before login
        client.post("/saas/verify-email", json={"token": registered_user["verification_token"]})
        resp = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["user_id"] == registered_user["user_id"]

    def test_get_profile(self, client, registered_user):
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {registered_user['access_token']}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["email"] == registered_user["email"]
        assert body["company_name"] == _REG_PAYLOAD["company_name"]
        assert body["subscription_tier"] == "free"

    def test_refresh_token(self, client, registered_user):
        resp = client.post("/saas/refresh", json={
            "refresh_token": registered_user["refresh_token"],
        })
        assert resp.status_code == 200
        data = resp.json()
        # New refresh token must differ (random); access token is a valid JWT
        assert data["refresh_token"] != registered_user["refresh_token"]
        assert data["access_token"]
        assert data["user_id"] == registered_user["user_id"]
        # Old refresh token should now be revoked
        resp2 = client.post("/saas/refresh", json={
            "refresh_token": registered_user["refresh_token"],
        })
        assert resp2.status_code == 401

    def test_full_lifecycle(self, client):
        # 1. Register
        reg = client.post("/saas/register", json=_REG_PAYLOAD)
        assert reg.status_code == 201
        reg_data = reg.json()
        access_token = reg_data["access_token"]
        refresh_token = reg_data["refresh_token"]

        # 2. Verify email
        call_args = client._mock_email.send_verification_email.call_args
        v_token = call_args.kwargs.get(
            "verification_token",
            call_args[1].get("verification_token") if len(call_args) > 1 else None,
        )
        verify_resp = client.post("/saas/verify-email", json={"token": v_token})
        assert verify_resp.status_code == 200

        # 3. Login
        login_resp = client.post("/saas/login", json={
            "email": _REG_PAYLOAD["email"],
            "password": _REG_PAYLOAD["password"],
        })
        assert login_resp.status_code == 200
        login_data = login_resp.json()

        # 4. Profile
        profile_resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {login_data['access_token']}"},
        )
        assert profile_resp.status_code == 200

        # 5. Refresh
        refresh_resp = client.post("/saas/refresh", json={
            "refresh_token": login_data["refresh_token"],
        })
        assert refresh_resp.status_code == 200
        new_tokens = refresh_resp.json()

        # 6. Logout
        logout_resp = client.post(
            "/saas/logout",
            headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
        )
        assert logout_resp.status_code == 200
        assert logout_resp.json()["tokens_revoked"] >= 1

        # 7. Old refresh token no longer works
        stale_refresh = client.post("/saas/refresh", json={
            "refresh_token": new_tokens["refresh_token"],
        })
        assert stale_refresh.status_code == 401


# =========================================================================
# Error Paths
# =========================================================================
class TestAuthErrorPaths:

    def test_register_duplicate_email(self, client, registered_user):
        resp = client.post("/saas/register", json=_REG_PAYLOAD)
        assert resp.status_code == 400
        assert "already registered" in resp.json()["detail"].lower()

    def test_register_invalid_payload(self, client):
        # Missing required fields
        resp = client.post("/saas/register", json={"email": "a@b.com"})
        assert resp.status_code == 422

    @pytest.mark.skip(reason="Email verification not yet enforced at login — see ClickUp 86e00ha5p")
    def test_login_unverified_email_rejected(self, client, registered_user):
        """Login with unverified email should return 403 (ticket scenario #8)."""
        resp = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        })
        assert resp.status_code == 403

    def test_login_wrong_password(self, client, registered_user):
        resp = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": "WrongPassword999!",
        })
        assert resp.status_code == 401

    def test_login_nonexistent_email(self, client):
        resp = client.post("/saas/login", json={
            "email": "nobody@nowhere.com",
            "password": "anything",
        })
        assert resp.status_code == 401

    def test_login_error_no_info_leakage(self, client, registered_user):
        """Wrong password and nonexistent email must return identical error responses
        to prevent email enumeration (ticket scenario #9)."""
        wrong_pw = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": "WrongPassword999!",
        })
        no_user = client.post("/saas/login", json={
            "email": "nobody@nowhere.com",
            "password": "anything",
        })
        assert wrong_pw.status_code == no_user.status_code == 401
        assert wrong_pw.json()["detail"] == no_user.json()["detail"]

    def test_login_inactive_user(self, client, db_session, registered_user):
        user = db_session.query(User).filter(
            User.email == registered_user["email"]
        ).first()
        user.is_active = False
        db_session.commit()

        resp = client.post("/saas/login", json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        })
        assert resp.status_code == 401
        assert "disabled" in resp.json()["detail"].lower()

    def test_refresh_with_invalid_token(self, client):
        resp = client.post("/saas/refresh", json={
            "refresh_token": "completely-bogus-token",
        })
        assert resp.status_code == 401

    def test_refresh_with_expired_token(self, client, db_session, registered_user):
        """Expired refresh token returns 401 (ticket scenario #12)."""
        # Set the refresh token's expiry to the past
        from app.core.saas_security import hash_refresh_token
        token_hash = hash_refresh_token(registered_user["refresh_token"])
        refresh_row = db_session.query(SaaSRefreshToken).filter(
            SaaSRefreshToken.token_hash == token_hash,
        ).first()
        assert refresh_row is not None, "Refresh token not found in DB"
        refresh_row.expires_at = datetime.utcnow() - timedelta(hours=1)
        db_session.commit()

        resp = client.post("/saas/refresh", json={
            "refresh_token": registered_user["refresh_token"],
        })
        assert resp.status_code == 401

    def test_verify_email_invalid_token(self, client):
        resp = client.post("/saas/verify-email", json={
            "token": "invalid-verification-token",
        })
        assert resp.status_code == 400


# =========================================================================
# Security
# =========================================================================
class TestAuthSecurity:

    def test_profile_without_auth(self, client):
        resp = client.get("/saas/profile")
        assert resp.status_code == 403

    def test_profile_with_expired_token(self, client, registered_user):
        expired_token = create_saas_access_token(
            user_id=int(registered_user["user_id"]),
            email=registered_user["email"],
            expires_delta=timedelta(minutes=-1),
        )
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert resp.status_code == 401

    def test_refresh_token_rotation(self, client, registered_user):
        # Use the refresh token once
        first = client.post("/saas/refresh", json={
            "refresh_token": registered_user["refresh_token"],
        })
        assert first.status_code == 200
        # Attempt to reuse the original (now-revoked) refresh token
        second = client.post("/saas/refresh", json={
            "refresh_token": registered_user["refresh_token"],
        })
        assert second.status_code == 401

    def test_profile_with_invalidated_token(self, client, db_session, registered_user):
        """Access token issued before tokens_invalidated_at is rejected."""
        user = db_session.query(User).filter(
            User.email == registered_user["email"]
        ).first()
        user.tokens_invalidated_at = datetime.utcnow() + timedelta(seconds=1)
        db_session.commit()

        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {registered_user['access_token']}"},
        )
        assert resp.status_code == 401
        assert "invalidated" in resp.json()["detail"].lower()

    def test_sql_injection_in_email(self, client):
        """SQL injection in email field is rejected by Pydantic validation."""
        payload = {
            **_REG_PAYLOAD,
            "email": "'; DROP TABLE users; --",
        }
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_xss_in_company_name(self, client):
        """XSS payload in company_name is stored as-is (no execution context in JSON API)."""
        xss_payload = '<script>alert("xss")</script>'
        payload = {
            **_REG_PAYLOAD,
            "email": "xss-test@example.com",
            "company_name": xss_payload,
        }
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201
        # Verify the value is stored literally, not stripped or mangled
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        assert profile.json()["company_name"] == xss_payload

    def test_logout_revokes_all_tokens(self, client):
        # Register to get first set of tokens
        reg = client.post("/saas/register", json=_REG_PAYLOAD)
        assert reg.status_code == 201
        reg_data = reg.json()

        # Verify email before login
        vtoken = _extract_verification_token(client)
        client.post("/saas/verify-email", json={"token": vtoken})

        # Login again to create a second refresh token
        login = client.post("/saas/login", json={
            "email": _REG_PAYLOAD["email"],
            "password": _REG_PAYLOAD["password"],
        })
        assert login.status_code == 200
        login_data = login.json()

        # Logout (revokes ALL refresh tokens)
        logout = client.post(
            "/saas/logout",
            headers={"Authorization": f"Bearer {login_data['access_token']}"},
        )
        assert logout.status_code == 200
        assert logout.json()["tokens_revoked"] >= 2

        # Both refresh tokens should now be invalid
        r1 = client.post("/saas/refresh", json={
            "refresh_token": reg_data["refresh_token"],
        })
        assert r1.status_code == 401

        r2 = client.post("/saas/refresh", json={
            "refresh_token": login_data["refresh_token"],
        })
        assert r2.status_code == 401
