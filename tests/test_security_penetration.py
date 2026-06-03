"""
Security Penetration Test Suite — OWASP Top 10 Coverage

Automated security tests covering SQL injection, XSS, CSRF, JWT manipulation,
authorization bypass, IDOR, rate limiting, path traversal, SSRF, mass assignment,
token revocation, password strength, and session fixation.

Tests that FAIL indicate real security gaps that need code fixes.
No env vars, Docker, or database setup needed — runs fully self-contained.
"""
import os
import re
import uuid
import json
import html

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-security-pentest-minimum-32-chars!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
from jose import jwt as jose_jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger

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
    CRMEnhancement, CallLevelData, PowerDialerLead, LeadMessage,
    AuditLog,
)
from app.models.activity_models import UserActivity, SecurityEvent
from app.models.saas_models import SaaSRefreshToken
from app.routes import saas_api, auth_api, conversation_api, messenger_api
from app.routes.crm import router as crm_router
from app.routes.auto_dialer import router as auto_dialer_router
from app.core.tenant import TenantContext, get_tenant_context
from app.core.security import (
    create_access_token, get_password_hash, SECRET_KEY, ALGORITHM,
    decode_access_token, revoke_token, get_current_user, get_current_active_user,
)
from app.routes.crm.helpers import get_user_or_api_key
from app.core.saas_security import create_saas_access_token

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"
# Sentinel org used by audit_service for unauthenticated events (failed logins, etc.)
AUDIT_SENTINEL_ORG_ID = "00000000-0000-4000-a000-000000000001"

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
    CRMEnhancement.__table__,
    CallLevelData.__table__,
    PowerDialerLead.__table__,
    LeadMessage.__table__,
    AuditLog.__table__,
]

# Minimal FastAPI app with SaaS + Auth + CRM + Conversation + Messenger + Auto-Dialer routers
_app = FastAPI(title="Security Pentest App")
_app.include_router(saas_api.router)
_app.include_router(auth_api.router)
_app.include_router(crm_router)
_app.include_router(conversation_api.router)
_app.include_router(messenger_api.router)
_app.include_router(auto_dialer_router)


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


def _create_user(db_session, email, org_id, role="admin", password="SecurePass123!"):
    """Helper to create a user with org membership."""
    from app.core.pii_encryption import compute_pii_hash
    user = User(
        email=email,
        email_hash=compute_pii_hash(email, "email"),
        hashed_password=get_password_hash(password),
        full_name=f"User {email}",
        role=role,
        is_active=True,
        is_email_verified=True,
        user_type="saas",
    )
    db_session.add(user)
    db_session.flush()

    member = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        user_id=user.id,
        role=role,
        status="active",
    )
    db_session.add(member)
    db_session.flush()
    return user


@pytest.fixture
def seed_orgs(db_session):
    """Create two test organizations."""
    org_a = Organization(
        id=ORG_A_ID, name="Org Alpha", slug="org-alpha",
        industry="addiction_treatment", status="active",
    )
    org_b = Organization(
        id=ORG_B_ID, name="Org Beta", slug="org-beta",
        industry="addiction_treatment", status="active",
    )
    # Sentinel org required by audit_service for unauthenticated events (e.g. failed logins)
    audit_sentinel = Organization(
        id=AUDIT_SENTINEL_ORG_ID, name="Audit Sentinel", slug="audit-sentinel",
        industry="addiction_treatment", status="active",
    )
    db_session.add_all([org_a, org_b, audit_sentinel])
    db_session.commit()
    return org_a, org_b


@pytest.fixture
def seed_users(db_session, seed_orgs):
    """Create admin users for both orgs."""
    user_a = _create_user(db_session, "admin-a@alpha.com", ORG_A_ID)
    user_b = _create_user(db_session, "admin-b@beta.com", ORG_B_ID)
    db_session.commit()
    return user_a, user_b


@pytest.fixture
def client(db_session):
    """Unauthenticated TestClient with DB override."""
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


def _saas_auth_header(user_id: int, email: str) -> dict:
    """Create a valid SaaS Bearer token header."""
    token = create_saas_access_token(user_id=user_id, email=email)
    return {"Authorization": f"Bearer {token}"}


def _register_user(client, email="test@example.com"):
    """Register a user and return the response data."""
    resp = client.post("/saas/register", json={
        "email": email,
        "password": "SecurePass123!",
        "company_name": "Test Corp",
        "first_name": "Test",
        "last_name": "User",
        "baa_accepted": False,
    })
    assert resp.status_code == 201, f"Registration failed: {resp.text}"
    return resp.json()


def _extract_verification_token(client):
    """Extract verification token from the mocked email service's last call."""
    call_args = client._mock_email.send_verification_email.call_args
    return call_args.kwargs.get(
        "verification_token",
        call_args[1].get("verification_token") if len(call_args) > 1 else None,
    )


def _register_and_verify(client, email="test@example.com", password="SecurePass123!"):
    """Register a user, verify email, return response data."""
    data = _register_user(client, email)
    token = _extract_verification_token(client)
    if token:
        client.post("/saas/verify-email", json={"token": token})
    return data


# =====================================================================
# 1. SQL Injection Tests
# =====================================================================
class TestSQLInjection:
    """SQL injection attempts on login, registration, and query parameters."""

    SQLI_PAYLOADS = [
        "' OR '1'='1",
        "' OR '1'='1' --",
        "'; DROP TABLE users; --",
        "' UNION SELECT * FROM users --",
        "1; DELETE FROM organizations --",
        "admin'--",
        "' OR 1=1#",
        "') OR ('1'='1",
        "1' AND SLEEP(5)--",
        "' OR EXTRACTVALUE(1,CONCAT(0x7e,(SELECT version())))--",
    ]

    def test_sqli_in_login_email(self, client, seed_users):
        """SQL injection in login email field should be rejected."""
        for payload in self.SQLI_PAYLOADS:
            resp = client.post("/saas/login", json={
                "email": payload,
                "password": "anything",
            })
            # Should get 422 (validation) or 401 (auth failure), never 200
            assert resp.status_code in (401, 422), (
                f"SQLi payload returned unexpected {resp.status_code} in email: {payload}"
            )

    def test_sqli_in_login_password(self, client, seed_users):
        """SQL injection in password field should not bypass auth."""
        for payload in self.SQLI_PAYLOADS:
            resp = client.post("/saas/login", json={
                "email": "admin-a@alpha.com",
                "password": payload,
            })
            assert resp.status_code == 401, (
                f"SQLi payload in password returned {resp.status_code}: {payload}"
            )

    def test_sqli_in_registration_email(self, client, seed_orgs):
        """SQL injection in registration email should be rejected by Pydantic EmailStr."""
        for payload in self.SQLI_PAYLOADS:
            resp = client.post("/saas/register", json={
                "email": payload,
                "password": "SecurePass123!",
                "company_name": "Test Corp",
                "first_name": "Test",
                "last_name": "User",
                "baa_accepted": False,
            })
            assert resp.status_code == 422, (
                f"SQLi payload accepted in registration email: {payload}"
            )

    def test_sqli_in_company_name_stored_safely(self, client, seed_orgs):
        """SQL injection in company_name should be HTML-escaped (not executed)."""
        sqli = "'; DROP TABLE users; --"
        resp = client.post("/saas/register", json={
            "email": "sqli-company@example.com",
            "password": "SecurePass123!",
            "company_name": sqli,
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        # Verify value was stored (escaped or literal) — not executed as SQL
        stored = profile.json()["company_name"]
        assert stored is not None and len(stored) > 0, (
            "Company name was silently dropped — possible SQL error"
        )

    def test_sqli_in_password_does_not_bypass_auth(self, client, seed_users):
        """Classic auth bypass payload should not grant access."""
        resp = client.post("/saas/login", json={
            "email": "admin-a@alpha.com",
            "password": "' OR '1'='1' --",
        })
        assert resp.status_code == 401
        assert "access_token" not in resp.text, (
            "SQLi auth bypass: token returned with injection payload"
        )


# =====================================================================
# 2. XSS Injection Tests
# =====================================================================
class TestXSSInjection:
    """XSS payload injection in text input fields."""

    def test_xss_in_company_name_is_escaped(self, client, seed_orgs):
        """XSS in company_name should be HTML-escaped by the sanitize_free_text validator."""
        xss = '<script>alert("xss")</script>'
        resp = client.post("/saas/register", json={
            "email": "xss-company@example.com",
            "password": "SecurePass123!",
            "company_name": xss,
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        stored = profile.json()["company_name"]
        # The validator uses html.escape(), so <script> becomes &lt;script&gt;
        assert "<script>" not in stored, (
            f"XSS payload stored unescaped: {stored}"
        )
        assert stored == html.escape(xss, quote=True), (
            f"Expected HTML-escaped value, got: {stored}"
        )

    def test_xss_in_first_name_is_escaped(self, client, seed_orgs):
        """XSS in first_name should be HTML-escaped."""
        xss = '<img src=x onerror=alert(1)>'
        resp = client.post("/saas/register", json={
            "email": "xss-fname@example.com",
            "password": "SecurePass123!",
            "company_name": "Test Corp",
            "first_name": xss,
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        # first_name is constructed as "first last" in full_name
        # but the stored value in the profile should be escaped
        body = profile.text
        assert "<img" not in body, (
            f"XSS payload reflected unescaped in profile response"
        )

    def test_xss_in_last_name_is_escaped(self, client, seed_orgs):
        """XSS in last_name should be HTML-escaped."""
        xss = '"><svg onload=alert(document.cookie)>'
        resp = client.post("/saas/register", json={
            "email": "xss-lname@example.com",
            "password": "SecurePass123!",
            "company_name": "Test Corp",
            "first_name": "Test",
            "last_name": xss,
            "baa_accepted": False,
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        body = profile.text
        assert "<svg" not in body, "XSS payload reflected unescaped in profile"

    def test_error_responses_no_xss_reflection(self, client):
        """Error responses should not reflect user input unescaped."""
        xss = '<script>alert(1)</script>'
        resp = client.post("/saas/login", json={
            "email": "test@example.com",
            "password": xss,
        })
        assert resp.status_code == 401
        assert "<script>" not in resp.text, (
            "XSS payload reflected in error response body"
        )

    def test_json_content_type_prevents_browser_xss(self, client, seed_orgs):
        """All API responses must use application/json content type."""
        data = _register_user(client, "xss-ctype@example.com")
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {data['access_token']}"},
        )
        assert profile.status_code == 200
        content_type = profile.headers.get("content-type", "")
        assert "application/json" in content_type, (
            f"Response content-type is '{content_type}', not application/json — "
            "browsers may render stored XSS payloads"
        )


# =====================================================================
# 3. CSRF Protection Tests
# =====================================================================
class TestCSRFProtection:
    """CSRF protection validation for state-changing endpoints."""

    def test_no_session_cookies_set_on_login(self, client, seed_orgs):
        """API should use Bearer token auth, not cookie-based sessions."""
        data = _register_and_verify(client, "csrf-test@example.com")
        login = client.post("/saas/login", json={
            "email": "csrf-test@example.com",
            "password": "SecurePass123!",
        })
        assert login.status_code == 200
        cookies = login.cookies
        session_cookie_names = {"session", "sessionid", "JSESSIONID", "sid"}
        for name in session_cookie_names:
            assert name not in cookies, (
                f"Session cookie '{name}' set on login — vulnerable to CSRF"
            )

    def test_password_change_requires_auth(self, client, seed_orgs):
        """Password change without Authorization header must be rejected."""
        resp = client.put("/saas/profile/password", json={
            "current_password": "SecurePass123!",
            "new_password": "NewSecurePass456!",
        })
        assert resp.status_code in (401, 403), (
            f"Password change without auth returned {resp.status_code} — CSRF vulnerability"
        )

    def test_logout_requires_auth(self, client):
        """Logout without Authorization header must be rejected."""
        resp = client.post("/saas/logout")
        assert resp.status_code in (401, 403), (
            f"Logout without auth returned {resp.status_code}"
        )

    def test_settings_update_requires_auth(self, client):
        """Settings update without Authorization header must be rejected."""
        resp = client.put("/saas/settings", json={"settings": {"theme": "dark"}})
        assert resp.status_code in (401, 403), (
            f"Settings update without auth returned {resp.status_code}"
        )


# =====================================================================
# 4. JWT Token Manipulation Tests
# =====================================================================
class TestJWTManipulation:
    """JWT token security: expired, malformed, wrong key, algorithm confusion."""

    def test_expired_token_rejected(self, client, seed_users):
        """Expired JWT should return 401."""
        user_a = seed_users[0]
        expired_token = create_saas_access_token(
            user_id=user_a.id,
            email=user_a.email,
            expires_delta=timedelta(minutes=-5),
        )
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert resp.status_code == 401

    def test_malformed_token_rejected(self, client):
        """Malformed JWT strings should return 401/403."""
        malformed_tokens = [
            "not-a-jwt",
            "header.payload",
            "header.payload.signature.extra",
            "eyJhbGciOiJIUzI1NiJ9.INVALID.INVALID",
            "",
            "null",
            "undefined",
            "true",
            "12345",
        ]
        for token in malformed_tokens:
            resp = client.get(
                "/saas/profile",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code in (401, 403), (
                f"Malformed token accepted: '{token}'"
            )

    def test_wrong_secret_key_rejected(self, client, seed_users):
        """JWT signed with wrong key should be rejected."""
        user_a = seed_users[0]
        payload = {
            "sub": user_a.id,
            "email": user_a.email,
            "type": "saas_access",
            "exp": datetime.utcnow() + timedelta(hours=1),
            "iat": datetime.utcnow(),
        }
        wrong_key_token = jose_jwt.encode(payload, "wrong-secret-key-that-is-not-real", algorithm="HS256")
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {wrong_key_token}"},
        )
        assert resp.status_code == 401

    def test_algorithm_none_attack(self, client, seed_users):
        """JWT with alg=none should be rejected (algorithm confusion attack)."""
        user_a = seed_users[0]
        import base64
        header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b'=')
        payload_data = {
            "sub": user_a.id,
            "email": user_a.email,
            "type": "saas_access",
            "exp": (datetime.utcnow() + timedelta(hours=1)).timestamp(),
            "iat": datetime.utcnow().timestamp(),
        }
        payload = base64.urlsafe_b64encode(
            json.dumps(payload_data).encode()
        ).rstrip(b'=')
        none_token = f"{header.decode()}.{payload.decode()}."

        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {none_token}"},
        )
        assert resp.status_code in (401, 403), (
            "JWT with alg=none was accepted — critical vulnerability"
        )

    def test_algorithm_confusion_hs384(self, client, seed_users):
        """JWT signed with HS384 should be rejected (only HS256 accepted)."""
        user_a = seed_users[0]
        payload = {
            "sub": user_a.id,
            "email": user_a.email,
            "type": "saas_access",
            "exp": datetime.utcnow() + timedelta(hours=1),
            "iat": datetime.utcnow(),
        }
        confused_token = jose_jwt.encode(payload, SECRET_KEY, algorithm="HS384")
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {confused_token}"},
        )
        assert resp.status_code == 401, (
            "JWT with HS384 algorithm was accepted — should only allow HS256"
        )

    def test_tampered_sub_claim_rejected(self, client, seed_users):
        """Re-encoding a token with modified sub and a different key must fail."""
        user_a, user_b = seed_users
        token_a = create_saas_access_token(user_id=user_a.id, email=user_a.email)
        payload = jose_jwt.decode(
            token_a, SECRET_KEY, algorithms=["HS256"],
            options={"verify_exp": False, "verify_sub": False}
        )
        payload["sub"] = user_b.id
        tampered_token = jose_jwt.encode(payload, "attacker-key", algorithm="HS256")

        resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {tampered_token}"},
        )
        assert resp.status_code == 401

    def test_missing_auth_header(self, client):
        """Request without Authorization header should return 401/403."""
        resp = client.get("/saas/profile")
        assert resp.status_code in (401, 403)

    def test_bearer_prefix_required(self, client, seed_users):
        """Token without 'Bearer' prefix should be rejected."""
        user_a = seed_users[0]
        token = create_saas_access_token(user_id=user_a.id, email=user_a.email)
        resp = client.get(
            "/saas/profile",
            headers={"Authorization": token},  # Missing "Bearer " prefix
        )
        assert resp.status_code in (401, 403)


# =====================================================================
# 5. Authorization Bypass Tests
# =====================================================================
class TestAuthorizationBypass:
    """Test that users cannot access other users' resources."""

    def test_profile_returns_only_own_data(self, client, seed_users):
        """User A's token should only return User A's profile data."""
        user_a, user_b = seed_users
        headers_a = _saas_auth_header(user_a.id, user_a.email)
        headers_b = _saas_auth_header(user_b.id, user_b.email)

        profile_a = client.get("/saas/profile", headers=headers_a)
        profile_b = client.get("/saas/profile", headers=headers_b)

        assert profile_a.status_code == 200
        assert profile_b.status_code == 200
        assert profile_a.json()["email"] == user_a.email
        assert profile_b.json()["email"] == user_b.email
        assert profile_a.json()["email"] != profile_b.json()["email"]

    def test_inactive_user_cannot_authenticate(self, client, db_session, seed_users):
        """Deactivated user's token should be rejected."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        user_a.is_active = False
        db_session.commit()

        resp = client.get("/saas/profile", headers=headers)
        assert resp.status_code in (400, 401), (
            f"Inactive user got status {resp.status_code}, expected 400 or 401"
        )

    def test_extra_fields_in_registration_are_ignored(self, client, seed_orgs):
        """Pydantic model should ignore fields not in SaaSRegisterRequest schema."""
        resp = client.post("/saas/register", json={
            "email": "escalation@example.com",
            "password": "SecurePass123!",
            "company_name": "Test Corp",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
            # These fields are NOT in SaaSRegisterRequest — must be ignored
            "role": "admin",
            "is_superuser": True,
            "user_type": "internal",
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        data = profile.json()
        # Profile should show default values, not the injected ones
        # subscription_tier should be "free" (default for new users), not overridden
        assert data["subscription_tier"] == "free", (
            f"subscription_tier was '{data['subscription_tier']}' — mass assignment vulnerability"
        )


# =====================================================================
# 6. IDOR (Insecure Direct Object Reference) Tests
# =====================================================================
class TestIDOR:
    """Test that users cannot access resources by guessing/enumerating IDs."""

    def test_x_organization_id_header_cannot_switch_orgs(self, client, seed_users):
        """Setting X-Organization-Id to another org's ID should not return their data."""
        user_a, user_b = seed_users
        headers = _saas_auth_header(user_a.id, user_a.email)
        headers["X-Organization-Id"] = ORG_B_ID  # Try to access org B

        resp = client.get("/saas/settings", headers=headers)
        # Should either return user_a's org settings or reject with 403
        if resp.status_code == 200:
            # Verify returned data belongs to org A, not org B
            data = resp.json()
            returned_org = data.get("organization_id") or data.get("org_id") or ""
            assert returned_org != ORG_B_ID, (
                f"X-Organization-Id header allowed switching to org B — returned org_id={returned_org}"
            )
        else:
            assert resp.status_code in (400, 403, 404), (
                f"X-Organization-Id header switching returned {resp.status_code}"
            )

    def test_connection_test_with_invalid_service(self, client, seed_users):
        """Connection test with non-existent service should return 404/422, not crash."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        resp = client.post("/saas/connections/nonexistent-service/test", headers=headers)
        assert resp.status_code in (400, 404, 422), (
            f"Non-existent service connection test returned {resp.status_code}"
        )

    def test_connection_delete_with_invalid_service(self, client, seed_users):
        """Deleting a non-existent service connection should return 404/422."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        resp = client.delete("/saas/connections/fake-service", headers=headers)
        assert resp.status_code in (400, 404, 422), (
            f"Non-existent service deletion returned {resp.status_code}"
        )


# =====================================================================
# 7. Rate Limiting Tests
# =====================================================================
class TestRateLimiting:
    """Test rate limiting / account lockout on authentication endpoints."""

    def test_failed_logins_return_consistent_errors(self, client, seed_users):
        """Multiple failed logins should all return 401 (or 429 if rate-limited)."""
        statuses = []
        for i in range(10):
            resp = client.post("/saas/login", json={
                "email": "admin-a@alpha.com",
                "password": f"WrongPassword{i}!",
            })
            statuses.append(resp.status_code)

        # Every response should be either 401 (rejected) or 429 (rate limited)
        for i, status in enumerate(statuses):
            assert status in (401, 429), (
                f"Attempt {i+1}: expected 401 or 429, got {status}"
            )

    def test_successful_login_after_failed_attempts(self, client, seed_users):
        """After failed attempts, correct password should still work
        (unless account is locked, which should return a clear error)."""
        # 5 failed attempts
        for i in range(5):
            client.post("/saas/login", json={
                "email": "admin-a@alpha.com",
                "password": f"WrongPassword{i}!",
            })

        # Try correct password
        resp = client.post("/saas/login", json={
            "email": "admin-a@alpha.com",
            "password": "SecurePass123!",
        })
        # Should either succeed (200) or be locked out (423/429) — NOT 401 (wrong password)
        assert resp.status_code in (200, 423, 429), (
            f"Login after failed attempts returned {resp.status_code} — "
            f"expected 200 (success), 423 (locked), or 429 (rate limited)"
        )


# =====================================================================
# 8. SSRF (Server-Side Request Forgery) Tests
# =====================================================================
class TestSSRF:
    """Test SSRF protection on URL/webhook input fields."""

    @pytest.mark.xfail(
        reason="KNOWN SSRF FINDING: CTM endpoint makes outbound requests to user-supplied URLs. "
               "Returns 504 when given internal addresses like http://localhost:6379/. "
               "Fix: validate/block internal IPs before making outbound requests.",
        strict=False,
    )
    def test_ctm_connection_rejects_internal_urls(self, client, seed_users):
        """CTM connection should not make outbound requests to internal URLs.

        A 504/500 response indicates the endpoint attempted to connect to the
        user-supplied URL — this is a real SSRF vulnerability that allows
        scanning internal services (Redis, metadata endpoints, etc.).
        """
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        internal_urls = [
            "http://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://localhost:6379/",
        ]
        for url in internal_urls:
            resp = client.post(
                "/saas/connections/ctm",
                headers=headers,
                json={
                    "api_key": "test-key",
                    "api_secret": "test-secret",
                    "account_id": "12345",
                    "webhook_url": url,
                },
            )
            # Should return 400/422 (rejected), NOT 504/500 (attempted connection)
            assert resp.status_code in (400, 422), (
                f"SSRF: CTM endpoint returned {resp.status_code} for {url} — "
                f"endpoint made outbound request to internal address"
            )

    def test_meta_ads_token_with_internal_url(self, client, seed_users):
        """Meta ads token endpoint should not fetch internal URLs."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        resp = client.post(
            "/saas/connections/meta-ads/token",
            headers=headers,
            json={
                "access_token": "http://169.254.169.254/latest/meta-data/",
                "account_id": "act_123",
            },
        )
        # Should reject the URL-shaped token, not fetch it
        assert resp.status_code != 200, (
            "Meta ads token endpoint accepted an internal URL as access_token — "
            "possible SSRF or missing token format validation"
        )


# =====================================================================
# 9. Mass Assignment Tests
# =====================================================================
class TestMassAssignment:
    """Test that extra fields in requests are ignored by Pydantic models."""

    def test_settings_endpoint_only_accepts_settings_field(self, client, seed_users):
        """PUT /saas/settings only accepts {settings: dict} — other fields ignored."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        resp = client.put(
            "/saas/settings",
            headers=headers,
            json={
                "settings": {"theme": "dark"},
                # These fields are NOT in UpdateSettingsRequest
                "subscription_tier": "enterprise",
                "stripe_customer_id": "cus_evil",
                "is_superuser": True,
            },
        )
        # Verify settings were updated but dangerous fields were not
        profile = client.get("/saas/profile", headers=headers)
        assert profile.status_code == 200
        data = profile.json()
        assert data["subscription_tier"] != "enterprise", (
            "Mass assignment: subscription_tier changed via settings endpoint"
        )

    def test_registration_ignores_extra_fields(self, client, seed_orgs):
        """Registration Pydantic model should strip unknown fields."""
        resp = client.post("/saas/register", json={
            "email": "mass-assign@example.com",
            "password": "SecurePass123!",
            "company_name": "Test Corp",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
            # Fields NOT in SaaSRegisterRequest — must be ignored
            "subscription_tier": "enterprise",
            "is_superuser": True,
            "role": "clearpath_employee",
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        data = profile.json()
        assert data["subscription_tier"] == "free", (
            f"Mass assignment: subscription_tier is '{data['subscription_tier']}' instead of 'free'"
        )


# =====================================================================
# 10. Token Revocation Tests
# =====================================================================
class TestTokenRevocation:
    """Test that revoked/logged-out tokens cannot be reused."""

    def test_refresh_token_rejected_after_logout(self, client, seed_orgs):
        """Refresh token should be rejected after logout."""
        data = _register_user(client, "revoke-refresh@example.com")

        logout = client.post(
            "/saas/logout",
            headers={"Authorization": f"Bearer {data['access_token']}"},
        )
        assert logout.status_code == 200

        refresh = client.post("/saas/refresh", json={
            "refresh_token": data["refresh_token"],
        })
        assert refresh.status_code == 401, (
            "Revoked refresh token was accepted after logout"
        )

    def test_refresh_token_single_use(self, client, seed_orgs):
        """Refresh tokens should be single-use (rotation)."""
        data = _register_user(client, "rotation-test@example.com")
        original_refresh = data["refresh_token"]

        first = client.post("/saas/refresh", json={"refresh_token": original_refresh})
        assert first.status_code == 200

        second = client.post("/saas/refresh", json={"refresh_token": original_refresh})
        assert second.status_code == 401, (
            "Refresh token was reused — token rotation not enforced"
        )

    def test_token_rejected_after_password_change(self, client, db_session, seed_users):
        """Tokens issued before password change should be rejected."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        user_a.tokens_invalidated_at = datetime.utcnow() + timedelta(seconds=1)
        db_session.commit()

        resp = client.get("/saas/profile", headers=headers)
        assert resp.status_code == 401, (
            "Token issued before password change was accepted"
        )

    def test_logout_revokes_all_refresh_tokens(self, client, seed_orgs):
        """Logout should revoke ALL refresh tokens for the user."""
        data = _register_and_verify(client, "revoke-all@example.com")

        # Login again to create a second refresh token
        login = client.post("/saas/login", json={
            "email": "revoke-all@example.com",
            "password": "SecurePass123!",
        })
        assert login.status_code == 200
        login_data = login.json()

        # Logout
        logout = client.post(
            "/saas/logout",
            headers={"Authorization": f"Bearer {login_data['access_token']}"},
        )
        assert logout.status_code == 200
        assert logout.json()["tokens_revoked"] >= 2, (
            f"Expected >= 2 tokens revoked, got {logout.json()['tokens_revoked']}"
        )

        # Both refresh tokens should be invalid
        r1 = client.post("/saas/refresh", json={"refresh_token": data["refresh_token"]})
        r2 = client.post("/saas/refresh", json={"refresh_token": login_data["refresh_token"]})
        assert r1.status_code == 401, "Original refresh token still valid after logout"
        assert r2.status_code == 401, "Login refresh token still valid after logout"


# =====================================================================
# 11. Password Strength Tests
# =====================================================================
class TestPasswordStrength:
    """Test password validation and strength requirements."""

    def test_short_password_rejected(self, client, seed_orgs):
        """Passwords shorter than 8 characters should be rejected (Pydantic min_length=8)."""
        resp = client.post("/saas/register", json={
            "email": "weak-pw@example.com",
            "password": "Ab1!xyz",  # 7 chars
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422, (
            f"7-char password accepted: status={resp.status_code}"
        )

    def test_empty_password_rejected(self, client, seed_orgs):
        """Empty password should be rejected."""
        resp = client.post("/saas/register", json={
            "email": "empty-pw@example.com",
            "password": "",
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422

    def test_password_over_max_length_rejected(self, client, seed_orgs):
        """Passwords over 128 characters should be rejected (Pydantic max_length=128)."""
        long_pw = "A" * 129 + "1!"
        resp = client.post("/saas/register", json={
            "email": "long-pw@example.com",
            "password": long_pw,
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422, (
            f"131-char password accepted despite max_length=128: status={resp.status_code}"
        )

    def test_unicode_password_works(self, client, seed_orgs):
        """Unicode passwords should be accepted and usable for login."""
        unicode_pw = "Sécürê_Pässwörd_123!"
        resp = client.post("/saas/register", json={
            "email": "unicode-pw@example.com",
            "password": unicode_pw,
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 201

        # Verify email before login
        vtoken = _extract_verification_token(client)
        if vtoken:
            client.post("/saas/verify-email", json={"token": vtoken})

        login = client.post("/saas/login", json={
            "email": "unicode-pw@example.com",
            "password": unicode_pw,
        })
        assert login.status_code == 200, (
            "Unicode password accepted at registration but rejected at login"
        )

    def test_password_not_in_response(self, client, seed_orgs):
        """Password and hash should never appear in API responses."""
        data = _register_user(client, "pw-leak@example.com")

        # Check registration response
        reg_text = json.dumps(data)
        assert "SecurePass123!" not in reg_text, "Password in registration response"
        assert "$2b$" not in reg_text, "Password hash in registration response"

        # Check profile response
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {data['access_token']}"},
        )
        assert profile.status_code == 200
        profile_text = profile.text
        assert "hashed_password" not in profile_text, (
            "hashed_password field exposed in profile response"
        )

    def test_null_byte_in_password_rejected(self, client, seed_orgs):
        """Null bytes in password should be rejected by field_validator."""
        resp = client.post("/saas/register", json={
            "email": "nullpw@example.com",
            "password": "Secure\x00Pass123!",
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422, (
            "Password with null byte was accepted"
        )


# =====================================================================
# 12. Session Fixation Tests
# =====================================================================
class TestSessionFixation:
    """Test that tokens are regenerated on authentication state changes."""

    def test_each_login_generates_unique_refresh_token(self, client, seed_orgs):
        """Each login must generate a unique refresh token (cryptographically random)."""
        _register_and_verify(client, "fixation-test@example.com")

        refresh_tokens = set()
        for _ in range(3):
            login = client.post("/saas/login", json={
                "email": "fixation-test@example.com",
                "password": "SecurePass123!",
            })
            assert login.status_code == 200
            refresh_tokens.add(login.json()["refresh_token"])

        assert len(refresh_tokens) == 3, (
            f"Expected 3 unique refresh tokens, got {len(refresh_tokens)} — session fixation risk"
        )

    def test_tokens_have_required_claims(self, client, seed_orgs):
        """Access tokens must include sub, type, exp, iat claims."""
        data = _register_user(client, "claims-test@example.com")
        token = data["access_token"]

        payload = jose_jwt.decode(
            token, SECRET_KEY, algorithms=["HS256"],
            options={"verify_sub": False}
        )
        assert "sub" in payload, "Token missing sub claim"
        assert "exp" in payload, "Token missing exp claim"
        assert "iat" in payload, "Token missing iat claim"
        assert payload.get("type") == "saas_access", (
            f"Token type is '{payload.get('type')}', expected 'saas_access'"
        )


# =====================================================================
# 13. Information Leakage Tests
# =====================================================================
class TestInformationLeakage:
    """Test that error responses don't leak sensitive information."""

    def test_login_error_no_user_enumeration(self, client, seed_users):
        """Wrong password and nonexistent email must return identical errors
        to prevent email enumeration."""
        wrong_pw = client.post("/saas/login", json={
            "email": "admin-a@alpha.com",
            "password": "WrongPassword999!",
        })
        no_user = client.post("/saas/login", json={
            "email": "nonexistent@nowhere.com",
            "password": "anything",
        })
        assert wrong_pw.status_code == 401
        assert no_user.status_code == 401
        assert wrong_pw.json()["detail"] == no_user.json()["detail"], (
            f"Login error differs: wrong-pw='{wrong_pw.json()['detail']}' vs "
            f"no-user='{no_user.json()['detail']}' — enables email enumeration"
        )

    def test_error_responses_no_stack_trace(self, client):
        """Error responses should not contain stack traces or internal paths."""
        resp = client.post("/saas/login", json={
            "email": "test@example.com",
            "password": "wrong",
        })
        body = resp.text
        assert "Traceback" not in body, "Stack trace in error response"
        assert "site-packages" not in body, "Python path in error response"

    def test_error_responses_no_orm_leak(self, client):
        """Error responses should not expose ORM/database internals."""
        resp = client.post("/saas/login", json={
            "email": "test@example.com",
            "password": "test",
        })
        body = resp.text.lower()
        assert "sqlalchemy" not in body, "SQLAlchemy reference in error response"
        assert "psycopg2" not in body, "psycopg2 reference in error response"

    def test_no_debug_headers(self, client):
        """Response headers should not contain debug information."""
        resp = client.get("/saas/profile")
        assert "X-Debug" not in resp.headers, "X-Debug header present"
        assert "X-Powered-By" not in resp.headers, "X-Powered-By header present"


# =====================================================================
# 14. Path Traversal Tests (API level)
# =====================================================================
class TestPathTraversal:
    """Path traversal attempts on API endpoints."""

    def test_traversal_in_service_path_param(self, client, seed_users):
        """Path traversal in /connections/{service}/test should be rejected."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        traversal_payloads = [
            "../../etc/passwd",
            "..\\..\\windows\\system32",
            "%2e%2e%2f%2e%2e%2f",
            "....//....//etc/passwd",
        ]

        for payload in traversal_payloads:
            resp = client.post(
                f"/saas/connections/{payload}/test",
                headers=headers,
            )
            assert resp.status_code in (400, 404, 405, 422), (
                f"Path traversal payload returned {resp.status_code}: {payload}"
            )

    def test_traversal_in_delete_service(self, client, seed_users):
        """Path traversal in DELETE /connections/{service} should be rejected."""
        user_a = seed_users[0]
        headers = _saas_auth_header(user_a.id, user_a.email)

        resp = client.delete("/saas/connections/../../admin", headers=headers)
        assert resp.status_code in (400, 404, 405, 422), (
            f"Path traversal in DELETE returned {resp.status_code}"
        )


# =====================================================================
# 15. Static Analysis: Security Anti-Patterns
# =====================================================================
class TestSecurityAntiPatterns:
    """Static analysis for common security anti-patterns in source code."""

    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _read_source(self, rel_path: str) -> str:
        full_path = os.path.join(self._PROJECT_ROOT, rel_path)
        if not os.path.exists(full_path):
            pytest.skip(f"File not found: {rel_path}")
        with open(full_path, "r", encoding="utf-8") as f:
            return f.read()

    def test_no_hardcoded_secrets(self):
        """security.py should not contain hardcoded secret keys."""
        source = self._read_source("app/core/security.py")
        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.search(r'SECRET_KEY\s*=\s*["\'][a-zA-Z0-9]{20,}["\']', stripped):
                if "_DEFAULT_INSECURE_KEY" not in stripped and "test" not in stripped.lower():
                    pytest.fail(
                        f"Line {i}: Possible hardcoded secret: {stripped[:80]}"
                    )

    def test_no_debug_mode(self):
        """Production code should not have debug=True flags."""
        source = self._read_source("app/main.py")
        assert 'debug=True' not in source, "FastAPI app created with debug=True"

    def test_password_hashing_uses_bcrypt(self):
        """Password hashing must use bcrypt, not weak algorithms."""
        source = self._read_source("app/core/security.py")
        assert "bcrypt" in source, "Password hashing does not use bcrypt"
        assert "md5" not in source.lower(), "MD5 found in security module"

    def test_jwt_algorithm_is_hs256(self):
        """JWT must use HS256 algorithm constant, not 'none'."""
        for filepath in ["app/core/security.py", "app/core/saas_security.py"]:
            source = self._read_source(filepath)
            assert 'ALGORITHM = "HS256"' in source, (
                f"{filepath}: ALGORITHM constant not set to HS256"
            )
            assert 'algorithm="none"' not in source, (
                f"{filepath}: JWT allows 'none' algorithm — critical vulnerability"
            )

    def test_rls_reset_on_connection_return(self):
        """Database session must RESET ROLE when returning connections to pool."""
        source = self._read_source("app/db/session.py")
        assert "RESET ROLE" in source, (
            "Database session does not RESET ROLE — RLS leakage between requests"
        )

    def test_registration_sanitizes_free_text(self):
        """SaaS registration model must sanitize free-text fields."""
        source = self._read_source("app/routes/saas_api.py")
        assert "html.escape" in source, (
            "Registration model does not use html.escape for XSS prevention"
        )
        assert "sanitize_free_text" in source, (
            "Registration model missing sanitize_free_text validator"
        )


# =====================================================================
# 16. Input Validation Edge Cases
# =====================================================================
class TestInputValidation:
    """Test edge cases in input validation."""

    def test_null_bytes_in_email_rejected(self, client, seed_orgs):
        """Null bytes in email should be rejected by Pydantic EmailStr."""
        resp = client.post("/saas/register", json={
            "email": "test\x00@example.com",
            "password": "SecurePass123!",
            "company_name": "Test",
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code in (400, 422), (
            f"Null byte in email accepted: status={resp.status_code}"
        )

    def test_oversized_company_name_rejected(self, client, seed_orgs):
        """Company name over max_length=255 should be rejected."""
        huge_name = "A" * 256
        resp = client.post("/saas/register", json={
            "email": "oversize@example.com",
            "password": "SecurePass123!",
            "company_name": huge_name,
            "first_name": "Test",
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422, (
            f"256-char company_name accepted despite max_length=255: status={resp.status_code}"
        )

    def test_email_header_injection_rejected(self, client, seed_orgs):
        """Email addresses with CRLF injection should be rejected by EmailStr."""
        malicious_emails = [
            "test@example.com\r\nBCC: attacker@evil.com",
            "test@example.com\nSubject: Phishing",
        ]
        for email in malicious_emails:
            resp = client.post("/saas/register", json={
                "email": email,
                "password": "SecurePass123!",
                "company_name": "Test",
                "first_name": "Test",
                "last_name": "User",
                "baa_accepted": False,
            })
            assert resp.status_code == 422, (
                f"Email header injection accepted: {repr(email[:40])}"
            )

    def test_special_characters_stored_safely(self, client, seed_orgs):
        """Special characters in names should be HTML-escaped and stored."""
        resp = client.post("/saas/register", json={
            "email": "special-chars@example.com",
            "password": "SecurePass123!",
            "company_name": "O'Brien & Associates <LLC>",
            "first_name": "José",
            "last_name": "García-López",
            "baa_accepted": False,
        })
        assert resp.status_code == 201
        token = resp.json()["access_token"]
        profile = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile.status_code == 200
        # The < and > should be HTML-escaped, ' and & should also be escaped
        stored_company = profile.json()["company_name"]
        assert "<LLC>" not in stored_company, (
            "Angle brackets in company_name not HTML-escaped"
        )
        assert "&lt;LLC&gt;" in stored_company, (
            f"Expected HTML-escaped company name, got: {stored_company}"
        )

    def test_first_name_max_length_enforced(self, client, seed_orgs):
        """First name over max_length=100 should be rejected."""
        resp = client.post("/saas/register", json={
            "email": "longname@example.com",
            "password": "SecurePass123!",
            "company_name": "Test",
            "first_name": "A" * 101,
            "last_name": "User",
            "baa_accepted": False,
        })
        assert resp.status_code == 422, (
            f"101-char first_name accepted despite max_length=100: status={resp.status_code}"
        )


# =====================================================================
# Helper: Authenticated client with tenant context for CRM/Conversation/Messenger
# =====================================================================

def _make_tenant_context(user, org, db_session):
    """Build a TenantContext for dependency override."""
    member = db_session.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
    ).first()
    return TenantContext(
        organization=org,
        membership=member,
        user=user,
        org_id=org.id,
        is_platform_admin=False,
    )


def _build_tenant_client(db_session, user, org):
    """Build an authenticated TestClient with all auth dependencies overridden for the given user/org."""
    ctx = _make_tenant_context(user, org, db_session)

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    _app.dependency_overrides[get_db] = _override_get_db
    _app.dependency_overrides[get_tenant_context] = lambda: ctx
    _app.dependency_overrides[get_current_user] = lambda: user
    _app.dependency_overrides[get_current_active_user] = lambda: user
    _app.dependency_overrides[get_user_or_api_key] = lambda: user

    return ctx


@pytest.fixture
def tenant_client_a(db_session, seed_users):
    """Authenticated TestClient for User A (Org A) with tenant context."""
    user_a, _ = seed_users
    org_a = db_session.query(Organization).get(ORG_A_ID)
    _build_tenant_client(db_session, user_a, org_a)

    with patch("app.routes.saas_api.email_service") as mock_email, \
         patch("app.routes.saas_api.activate_rls"), \
         patch("app.routes.messenger_api.get_mac_mini_fleet_manager"):
        mock_email.send_verification_email = MagicMock()
        with TestClient(_app) as tc:
            tc._user = user_a
            yield tc

    _app.dependency_overrides.clear()


@pytest.fixture
def tenant_client_b(db_session, seed_users):
    """Authenticated TestClient for User B (Org B) with tenant context."""
    _, user_b = seed_users
    org_b = db_session.query(Organization).get(ORG_B_ID)
    _build_tenant_client(db_session, user_b, org_b)

    with patch("app.routes.saas_api.email_service") as mock_email, \
         patch("app.routes.saas_api.activate_rls"), \
         patch("app.routes.messenger_api.get_mac_mini_fleet_manager"):
        mock_email.send_verification_email = MagicMock()
        with TestClient(_app) as tc:
            tc._user = user_b
            yield tc

    _app.dependency_overrides.clear()


# =====================================================================
# 17. CRM Lead IDOR Tests
# =====================================================================
class TestCRMIDOR:
    """Verify CRM lead endpoints enforce tenant isolation — Org A cannot access Org B's leads."""

    def _create_lead(self, db_session, org_id, contact_name="Test Lead", phone="555-0001"):
        """Create a CRM lead in the given org."""
        lead = CRMEnhancement(
            organization_id=org_id,
            lead_id=f"LEAD-{uuid.uuid4().hex[:8]}",
            contact_name=contact_name,
            contact_phone=phone,
            status="new",
        )
        db_session.add(lead)
        db_session.commit()
        return lead

    def test_user_a_cannot_see_org_b_lead_by_id(self, db_session, tenant_client_a, seed_users):
        """User A requests Org B's lead by ID — should get 404, not the lead."""
        lead_b = self._create_lead(db_session, ORG_B_ID, "Secret Lead B")
        resp = tenant_client_a.get(
            f"/crm/leads/{lead_b.id}",
        )
        assert resp.status_code == 404, (
            f"Org A user accessed Org B's lead (ID {lead_b.id}): got {resp.status_code}"
        )

    def test_user_a_leads_list_excludes_org_b(self, db_session, tenant_client_a, seed_users):
        """Lead listing for User A should not contain Org B's leads."""
        self._create_lead(db_session, ORG_A_ID, "Alpha Lead")
        lead_b = self._create_lead(db_session, ORG_B_ID, "Beta Lead Secret")
        resp = tenant_client_a.get(
            "/crm/leads",
        )
        assert resp.status_code == 200
        body = resp.json()
        lead_ids = [lead["id"] for lead in body["leads"]]
        assert lead_b.id not in lead_ids, (
            f"Org B lead ID {lead_b.id} appeared in Org A's lead listing"
        )

    def test_user_b_cannot_delete_org_a_lead(self, db_session, tenant_client_b, seed_users):
        """User B attempts to delete Org A's lead — should get 404."""
        lead_a = self._create_lead(db_session, ORG_A_ID, "Alpha Lead to Delete")
        resp = tenant_client_b.delete(
            f"/crm/leads/{lead_a.id}",
        )
        assert resp.status_code == 404, (
            f"Org B user deleted Org A's lead: got {resp.status_code}"
        )
        # Verify lead still exists
        lead = db_session.query(CRMEnhancement).get(lead_a.id)
        assert lead is not None, "Lead was actually deleted by cross-tenant request"

    def test_user_b_cannot_update_org_a_lead_status(self, db_session, tenant_client_b, seed_users):
        """User B attempts to update Org A's lead — should get 404."""
        lead_a = self._create_lead(db_session, ORG_A_ID, "Alpha Lead")
        resp = tenant_client_b.patch(
            f"/crm/leads/{lead_a.id}/status",
            json={"status": "qualified"},
        )
        assert resp.status_code == 404, (
            f"Org B user updated Org A's lead status: got {resp.status_code}"
        )

    def test_search_does_not_leak_cross_tenant_data(self, db_session, tenant_client_a, seed_users):
        """Searching from Org A should not return Org B leads even with matching terms."""
        self._create_lead(db_session, ORG_A_ID, "Confidential Alpha Patient", "555-8888")
        self._create_lead(db_session, ORG_B_ID, "Confidential Beta Patient", "555-9999")
        resp = tenant_client_a.get(
            "/crm/leads?search=Confidential",
        )
        assert resp.status_code == 200
        body = resp.json()
        names = [lead.get("contact_name") for lead in body["leads"]]
        # Org A's matching lead MUST appear (proves the search actually works)
        assert "Confidential Alpha Patient" in names, (
            f"Org A's own lead missing from search results: {names}"
        )
        # Org B's matching lead MUST NOT appear
        assert "Confidential Beta Patient" not in names, (
            "Cross-tenant lead appeared in search results"
        )


# =====================================================================
# 18. Conversation IDOR Tests
# =====================================================================
class TestConversationIDOR:
    """Verify AI analyst conversation endpoints enforce user + org isolation."""

    def _create_conversation(self, db_session, user_id, org_id, title="Test Convo"):
        """Create a conversation owned by a specific user."""
        convo = Conversation(
            title=title,
            user_id=user_id,
            organization_id=org_id,
            is_pinned=False,
            is_archived=False,
        )
        db_session.add(convo)
        db_session.commit()
        return convo

    def test_user_b_cannot_read_user_a_conversation(self, db_session, tenant_client_b, seed_users):
        """User B requests User A's conversation by ID — should get 404."""
        user_a, _ = seed_users
        convo_a = self._create_conversation(db_session, user_a.id, ORG_A_ID, "Private Analysis")
        resp = tenant_client_b.get(
            f"/conversations/{convo_a.id}",
        )
        assert resp.status_code == 404, (
            f"User B accessed User A's conversation (ID {convo_a.id}): got {resp.status_code}"
        )

    def test_user_b_cannot_delete_user_a_conversation(self, db_session, tenant_client_b, seed_users):
        """User B attempts to delete User A's conversation — should get 404."""
        user_a, _ = seed_users
        convo_a = self._create_conversation(db_session, user_a.id, ORG_A_ID, "Important Convo")
        resp = tenant_client_b.delete(
            f"/conversations/{convo_a.id}",
        )
        assert resp.status_code == 404, (
            f"User B deleted User A's conversation: got {resp.status_code}"
        )
        # Verify still exists
        convo = db_session.query(Conversation).get(convo_a.id)
        assert convo is not None, "Conversation deleted by cross-tenant request"

    def test_user_a_listing_excludes_other_user_conversations(self, db_session, tenant_client_a, seed_users):
        """User A's conversation list should not include User B's conversations."""
        user_a, user_b = seed_users
        convo_a = self._create_conversation(db_session, user_a.id, ORG_A_ID, "Alpha Convo")
        convo_b = self._create_conversation(db_session, user_b.id, ORG_B_ID, "Beta Secret Convo")
        resp = tenant_client_a.get(
            "/conversations",
        )
        assert resp.status_code == 200
        body = resp.json()
        items = body if isinstance(body, list) else body.get("conversations", [])
        convo_ids = [c["id"] for c in items if isinstance(c, dict)]
        # User A's own conversation MUST appear (proves listing works)
        assert convo_a.id in convo_ids, (
            f"User A's own conversation ID {convo_a.id} missing from listing: {convo_ids}"
        )
        # User B's conversation MUST NOT appear
        assert convo_b.id not in convo_ids, (
            f"User B's conversation ID {convo_b.id} appeared in User A's listing"
        )

    def test_user_b_cannot_add_message_to_user_a_conversation(self, db_session, tenant_client_b, seed_users):
        """User B attempts to post a message in User A's conversation — should get 404."""
        user_a, _ = seed_users
        convo_a = self._create_conversation(db_session, user_a.id, ORG_A_ID, "Sealed Convo")
        resp = tenant_client_b.post(
            f"/conversations/{convo_a.id}/messages",
            json={"role": "user", "content": "Injected message from Org B"},
        )
        assert resp.status_code == 404, (
            f"User B added message to User A's conversation: got {resp.status_code}"
        )


# =====================================================================
# 19. Messenger IDOR Tests
# =====================================================================
class TestMessengerIDOR:
    """Verify messenger SMS endpoints enforce org isolation on lead messages."""

    def _create_lead_with_message(self, db_session, org_id, name="Test Lead", phone="+15550001234"):
        """Create a PowerDialerLead with a message in the given org."""
        lead = PowerDialerLead(
            organization_id=org_id,
            full_name=name,
            phone_number=phone,
            sheet_name="test-sheet",
            facility_name="Test Facility",
            dialer_status="new",
        )
        db_session.add(lead)
        db_session.flush()

        msg = LeadMessage(
            organization_id=org_id,
            lead_id=lead.id,
            direction="inbound",
            content=f"Confidential message from {name}",
            message_provider="mac_mini",
        )
        db_session.add(msg)
        db_session.commit()
        return lead

    def test_user_a_cannot_read_org_b_lead_messages(self, db_session, tenant_client_a, seed_users):
        """User A requests messages for Org B's lead — should get 404."""
        lead_b = self._create_lead_with_message(db_session, ORG_B_ID, "Beta Patient")
        resp = tenant_client_a.get(
            f"/messenger/conversations/{lead_b.id}/messages",
        )
        assert resp.status_code == 404, (
            f"Org A user read Org B's lead messages (lead ID {lead_b.id}): got {resp.status_code}"
        )

    def test_user_b_cannot_send_message_to_org_a_lead(self, db_session, tenant_client_b, seed_users):
        """User B attempts to send a message to Org A's lead — should get 404."""
        lead_a = self._create_lead_with_message(db_session, ORG_A_ID, "Alpha Patient")
        resp = tenant_client_b.post(
            f"/messenger/conversations/{lead_a.id}/send",
            json={"content": "Unauthorized message from Org B"},
        )
        assert resp.status_code == 404, (
            f"Org B user sent message to Org A's lead: got {resp.status_code}"
        )

    def test_messenger_listing_excludes_cross_tenant_leads(self, db_session, tenant_client_a, seed_users):
        """Messenger conversation list for Org A should not include Org B leads."""
        lead_a = self._create_lead_with_message(db_session, ORG_A_ID, "Alpha Lead", "+15550001111")
        lead_b = self._create_lead_with_message(db_session, ORG_B_ID, "Beta Lead Secret", "+15550002222")
        resp = tenant_client_a.get(
            "/messenger/conversations",
        )
        assert resp.status_code == 200
        body = resp.json()
        # Response is ConversationListResponse: conversations[].lead.id
        conversations = body.get("conversations", [])
        lead_ids = [c["lead"]["id"] for c in conversations]
        # Org A's own lead MUST appear (proves listing works)
        assert lead_a.id in lead_ids, (
            f"Org A's own lead ID {lead_a.id} missing from messenger listing: {lead_ids}"
        )
        # Org B's lead MUST NOT appear
        assert lead_b.id not in lead_ids, (
            f"Org B lead ID {lead_b.id} appeared in Org A's messenger listing"
        )

    def test_mark_read_cross_tenant_rejected(self, db_session, tenant_client_b, seed_users):
        """User B attempts to mark Org A's lead messages as read — should get 404."""
        lead_a = self._create_lead_with_message(db_session, ORG_A_ID, "Alpha Patient")
        resp = tenant_client_b.post(
            f"/messenger/conversations/{lead_a.id}/read",
        )
        assert resp.status_code == 404, (
            f"Org B marked Org A's messages as read: got {resp.status_code}"
        )


# =====================================================================
# 20. CRM Search/Sort Injection Tests
# =====================================================================
class TestCRMSearchInjection:
    """Verify CRM search and sort parameters are safe from injection."""

    SQLI_SEARCH_PAYLOADS = [
        "' OR '1'='1",
        "'; DROP TABLE crm_enhancement; --",
        "' UNION SELECT * FROM users --",
        "1' AND SLEEP(5)--",
        "%' OR 1=1 --",
        "test%'; DELETE FROM crm_enhancement; --",
    ]

    def test_search_sqli_payloads_do_not_crash(self, tenant_client_a, seed_users):
        """SQL injection in CRM search param should return 200 with empty/safe results, never 500."""
        for payload in self.SQLI_SEARCH_PAYLOADS:
            resp = tenant_client_a.get(
                f"/crm/leads?search={payload}",
                )
            assert resp.status_code == 200, (
                f"CRM search crashed with SQLi payload: {payload!r} → status {resp.status_code}"
            )

    def test_sort_by_injection_rejected(self, tenant_client_a, seed_users):
        """Malicious sort_by values should be ignored (fallback to default), not cause errors."""
        malicious_sorts = [
            "id; DROP TABLE users",
            "1 OR 1=1",
            "CASE WHEN 1=1 THEN id ELSE status END",
            "../../../etc/passwd",
            "status; SELECT pg_sleep(5)",
        ]
        for payload in malicious_sorts:
            resp = tenant_client_a.get(
                f"/crm/leads?sort_by={payload}",
                )
            assert resp.status_code == 200, (
                f"CRM sort_by injection caused error: {payload!r} → status {resp.status_code}"
            )

    def test_page_size_boundary(self, tenant_client_a, seed_users):
        """Extreme page_size values should be rejected by FastAPI Query(le=500) validation."""
        resp = tenant_client_a.get(
            "/crm/leads?page_size=999999",
        )
        assert resp.status_code == 422, (
            f"Extreme page_size (999999) was not rejected: got {resp.status_code}"
        )


# =====================================================================
# 21. Conversation Search Injection Tests
# =====================================================================
class TestConversationSearchInjection:
    """Verify conversation search parameters are safe from injection."""

    def test_search_sqli_payloads_do_not_crash(self, tenant_client_a, seed_users):
        """SQL injection in conversation search should not cause errors."""
        payloads = [
            "' OR '1'='1",
            "'; DROP TABLE conversations; --",
            "' UNION SELECT * FROM users --",
            "%' OR 1=1 --",
        ]
        for payload in payloads:
            resp = tenant_client_a.get(
                f"/conversations?search={payload}",
                )
            assert resp.status_code == 200, (
                f"Conversation search crashed with SQLi: {payload!r} → status {resp.status_code}"
            )

    def test_message_search_sqli_payloads(self, tenant_client_a, seed_users):
        """SQL injection in message search endpoint should return 200 with safe results."""
        payloads = [
            "' OR '1'='1",
            "'; DROP TABLE messages; --",
        ]
        for payload in payloads:
            resp = tenant_client_a.get(
                f"/conversations/search/messages?query={payload}",
            )
            assert resp.status_code == 200, (
                f"Message search crashed with SQLi: {payload!r} → status {resp.status_code}"
            )


# =====================================================================
# 22. Auto-Dialer Webhook Authentication Tests
# =====================================================================
class TestWebhookAuth:
    """
    Verify Twilio/CTM webhook endpoints validate request authenticity.

    Twilio provides X-Twilio-Signature header validation via RequestValidator.
    Without it, anyone who discovers the webhook URLs can forge requests to
    manipulate call routing, mark calls as answered/completed, and change
    rep availability state.

    See: https://www.twilio.com/docs/usage/security#validating-requests
    """

    # All webhook endpoints that should require signature validation.
    # Form data mimics what Twilio would send — these are completely forged payloads
    # from an "attacker" with no Twilio credentials.
    TWILIO_WEBHOOK_ENDPOINTS = [
        ("/auto-dialer/webhook/answered", {"CallSid": "CA_fake_sid_001", "AnsweredBy": "human"}),
        ("/auto-dialer/webhook/status", {"CallSid": "CA_fake_sid_002", "CallStatus": "completed", "CallDuration": "30"}),
        ("/auto-dialer/webhook/queue-wait", {}),
        ("/auto-dialer/webhook/inbound", {"CallSid": "CA_fake_sid_003", "From": "+15551234567", "To": "+15559876543"}),
        ("/auto-dialer/webhook/inbound-status", {"DialCallStatus": "completed", "CallSid": "CA_fake_sid_004"}),
        ("/auto-dialer/webhook/rep-dequeue", {}),
        ("/auto-dialer/webhook/rep-dial-status", {"CallSid": "CA_fake_sid_005", "CallStatus": "completed"}),
        ("/auto-dialer/webhook/enqueue-status", {"QueueResult": "bridged", "QueueSid": "QU_fake"}),
        ("/auto-dialer/webhook/transfer-complete", {"DialCallStatus": "completed", "DialCallSid": "CA_fake_006"}),
        ("/auto-dialer/webhook/dial-status", {"CallSid": "CA_fake_sid_007", "DialCallStatus": "completed"}),
    ]

    @pytest.fixture
    def webhook_client(self, db_session):
        """TestClient with Redis/service mocks so webhooks execute without infrastructure."""
        def _override_get_db():
            try:
                yield db_session
            finally:
                pass

        _app.dependency_overrides[get_db] = _override_get_db

        mock_store = MagicMock()
        mock_store.get_active_call.return_value = None
        mock_store.is_timeout_handled.return_value = False

        with patch("app.routes.saas_api.email_service") as mock_email, \
             patch("app.routes.saas_api.activate_rls"), \
             patch("app.routes.messenger_api.get_mac_mini_fleet_manager"), \
             patch("app.routes.auto_dialer.webhooks.get_service_for_call", return_value=None), \
             patch("app.routes.auto_dialer.webhooks.get_call_from_redis", return_value=None), \
             patch("app.services.dialer_redis_store.get_dialer_store", return_value=mock_store), \
             patch("app.services.auto_dialer_service.RepDialerSessionManager") as mock_manager:
            mock_manager.get_instance_sync.return_value.get_all_sessions.return_value = {}
            mock_email.send_verification_email = MagicMock()
            with TestClient(_app) as tc:
                yield tc

        _app.dependency_overrides.clear()

    @pytest.mark.xfail(
        reason="KNOWN FINDING: Twilio webhooks accept requests without X-Twilio-Signature validation. "
               "An attacker who discovers the webhook URLs can forge status updates, manipulate call "
               "routing, and change rep availability state. Fix: add Twilio RequestValidator middleware "
               "that validates X-Twilio-Signature using TWILIO_AUTH_TOKEN.",
        strict=False,
    )
    def test_webhooks_reject_unsigned_requests(self, webhook_client, seed_orgs):
        """Twilio webhook endpoints should reject requests without a valid X-Twilio-Signature."""
        rejected_count = 0
        for path, form_data in self.TWILIO_WEBHOOK_ENDPOINTS:
            resp = webhook_client.post(path, data=form_data)
            if resp.status_code in (401, 403):
                rejected_count += 1

        assert rejected_count == len(self.TWILIO_WEBHOOK_ENDPOINTS), (
            f"Only {rejected_count}/{len(self.TWILIO_WEBHOOK_ENDPOINTS)} webhook endpoints "
            f"rejected unsigned requests. All should return 401/403 without X-Twilio-Signature."
        )

    @pytest.mark.xfail(
        reason="KNOWN FINDING: Twilio webhooks accept requests with a forged X-Twilio-Signature. "
               "No RequestValidator is configured to verify signatures against TWILIO_AUTH_TOKEN.",
        strict=False,
    )
    def test_webhooks_reject_forged_signature(self, webhook_client, seed_orgs):
        """Twilio webhooks should reject requests with an invalid/forged X-Twilio-Signature."""
        forged_headers = {"X-Twilio-Signature": "forged_signature_value_abc123"}
        rejected_count = 0
        for path, form_data in self.TWILIO_WEBHOOK_ENDPOINTS:
            resp = webhook_client.post(path, data=form_data, headers=forged_headers)
            if resp.status_code in (401, 403):
                rejected_count += 1

        assert rejected_count == len(self.TWILIO_WEBHOOK_ENDPOINTS), (
            f"Only {rejected_count}/{len(self.TWILIO_WEBHOOK_ENDPOINTS)} webhook endpoints "
            f"rejected forged X-Twilio-Signature. All should validate against TWILIO_AUTH_TOKEN."
        )

    @pytest.mark.xfail(
        reason="KNOWN FINDING: CTM webhook at /auto-dialer/webhook/ctm-call-start accepts "
               "unauthenticated requests. An attacker could forge CTM call-start events to inject "
               "caller names into the system. Fix: validate CTM_WEBHOOK_SECRET on inbound requests.",
        strict=False,
    )
    def test_ctm_webhook_rejects_unauthenticated(self, webhook_client, seed_orgs):
        """CTM webhook should reject requests without proper authentication."""
        with patch("app.routes.auto_dialer.webhooks.match_transfer", return_value=None):
            resp = webhook_client.post(
                "/auto-dialer/webhook/ctm-call-start",
                json={"id": "fake_ctm_call_123", "caller_number": "+15551234567"},
            )
        assert resp.status_code in (401, 403), (
            f"CTM webhook accepted unauthenticated request: got {resp.status_code}. "
            f"Response: {resp.json()}"
        )

    def test_twilio_request_validator_not_imported(self):
        """
        Static analysis: verify that no webhook handler imports Twilio's RequestValidator.

        This test documents the absence of signature validation at the code level.
        It will START FAILING (which is good!) once the fix is implemented.
        """
        import inspect
        from app.routes.auto_dialer import webhooks

        source = inspect.getsource(webhooks)
        assert "RequestValidator" not in source, (
            "RequestValidator is referenced in webhooks.py — "
            "update this test if signature validation has been implemented"
        )

    def test_twilio_auth_token_available_in_config(self):
        """Verify TWILIO_AUTH_TOKEN is configured — it exists but isn't used for webhook validation."""
        from app.core.config import settings
        # The auth token config field exists (used for making outbound calls)
        assert hasattr(settings, "TWILIO_AUTH_TOKEN"), (
            "TWILIO_AUTH_TOKEN not found in settings — needed for RequestValidator"
        )

    @pytest.mark.xfail(
        reason="KNOWN FINDING: All webhook endpoints currently accept unauthenticated requests. "
               "Will pass once Twilio RequestValidator / CTM auth is implemented.",
        strict=False,
    )
    def test_webhook_endpoints_require_authentication(self, webhook_client, seed_orgs):
        """Webhook endpoints should reject unauthenticated requests with 401/403."""
        unprotected = []
        for path, form_data in self.TWILIO_WEBHOOK_ENDPOINTS:
            resp = webhook_client.post(path, data=form_data)
            if resp.status_code not in (401, 403):
                unprotected.append((path, resp.status_code))

        assert len(unprotected) == 0, (
            f"{len(unprotected)}/{len(self.TWILIO_WEBHOOK_ENDPOINTS)} webhook endpoints "
            f"accept unauthenticated requests: "
            + ", ".join(f"{p} ({s})" for p, s in unprotected)
        )
