"""
Input Validation & Injection Attack Tests

Tests that SaaS auth endpoints (/saas/register, /saas/login, /saas/profile)
properly validate inputs, sanitize outputs, and enforce security requirements.

Tests that FAIL indicate real security gaps that need code fixes.
No env vars, Docker, or database setup needed — runs fully self-contained.

SQLite vs PostgreSQL Limitation
-------------------------------
These tests run against SQLite in-memory, not PostgreSQL. SQLite does not
support PostgreSQL-specific types (JSONB, ARRAY) or operators (->, ->>,
@>, ::cast). SQL injection payloads that exploit those Postgres-specific
features will not trigger on SQLite and may pass here while being
exploitable in production. Tests marked with '# PostgreSQL-only' in their
docstring can only catch real issues when run against a Postgres instance.

The type shims below (JSONB→TEXT, ARRAY→TEXT, BigInteger→INTEGER) allow
the ORM models to load, but do not replicate Postgres query semantics.
"""
import os

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-input-validation-tests-minimum-32-chars!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import time
from unittest.mock import patch, MagicMock

import pytest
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
    User, Organization, OrganizationMember,
)
from app.models.saas_models import SaaSRefreshToken
from app.routes.saas_api import router as saas_router

# ---------------------------------------------------------------------------
# Tables needed for SaaS auth flow
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    SaaSRefreshToken.__table__,
]

# ---------------------------------------------------------------------------
# Minimal FastAPI app with only the SaaS router
# ---------------------------------------------------------------------------
app = FastAPI(title="Input Validation Test App")
app.include_router(saas_router)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
# NOTE: These fixtures are intentionally independent from tests/conftest.py.
# conftest.py creates fixtures for tenant isolation tests (conversation, notification,
# activity routes). This file creates its own minimal FastAPI app with only the SaaS
# router and its own DB session/auth fixtures. The Organization model fields, User
# model fields, and token generation are compatible with conftest.py — both use the
# same SQLAlchemy models and create_access_token from app.core.security.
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
    """TestClient with DB override and mocked email + RLS."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db

    with patch("app.routes.saas_api.email_service") as mock_email, \
         patch("app.routes.saas_api.activate_rls"):
        mock_email.send_verification_email = MagicMock()
        with TestClient(app) as tc:
            yield tc

    app.dependency_overrides.clear()


def _register_payload(
    email="user@example.com",
    password="SecurePass123!",
    company_name="Test Corp",
    first_name="Test",
    last_name="User",
):
    return {
        "email": email,
        "password": password,
        "company_name": company_name,
        "first_name": first_name,
        "last_name": last_name,
    }


@pytest.fixture
def registered_user(client):
    """Register a user and return (payload, response)."""
    payload = _register_payload()
    resp = client.post("/saas/register", json=payload)
    assert resp.status_code == 201
    return payload, resp


# =====================================================================
# 1. SQL Injection Tests
# =====================================================================
class TestSQLInjection:
    """Verify SQL injection payloads are blocked by Pydantic EmailStr
    or safely handled by SQLAlchemy ORM parameterized queries."""

    def test_sqli_register_email(self, client):
        """EmailStr rejects classic DROP TABLE payload."""
        payload = _register_payload(email="'; DROP TABLE users; --")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_sqli_login_email(self, client):
        """EmailStr rejects OR 1=1 bypass payload."""
        resp = client.post("/saas/login", json={
            "email": "' OR 1=1 --@evil.com",
            "password": "anything",
        })
        assert resp.status_code == 422

    def test_sqli_union_in_email(self, client):
        """EmailStr rejects UNION SELECT payload."""
        payload = _register_payload(email="' UNION SELECT * FROM users --")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_sqli_company_name(self, client, db_session):
        """SQLi in free-text company_name is safely parameterized by ORM."""
        sqli = "'; DROP TABLE users; --"
        payload = _register_payload(company_name=sqli)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

        # Verify DB is intact — users table still exists with the new user
        user = db_session.query(User).filter(User.email == "user@example.com").first()
        assert user is not None
        assert user.company_name == sqli

    def test_sqli_first_name(self, client, db_session):
        """Bobby Tables in first_name is safely parameterized by ORM."""
        sqli = "Robert'); DROP TABLE users;--"
        payload = _register_payload(first_name=sqli)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

        # DB intact and user functional
        user = db_session.query(User).filter(User.email == "user@example.com").first()
        assert user is not None
        assert user.first_name == sqli

        login_resp = client.post("/saas/login", json={
            "email": "user@example.com",
            "password": "SecurePass123!",
        })
        assert login_resp.status_code == 200

    def test_sqli_password(self, client):
        """SQLi as password is hashed by bcrypt, not executed."""
        sqli_pw = "' OR '1'='1'; DROP TABLE users; --"
        payload = _register_payload(password=sqli_pw)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

        login_resp = client.post("/saas/login", json={
            "email": "user@example.com",
            "password": sqli_pw,
        })
        assert login_resp.status_code == 200

    def test_sqli_login_bypass(self, client, registered_user):
        """SQLi as password on a real user returns 401, not bypass."""
        resp = client.post("/saas/login", json={
            "email": "user@example.com",
            "password": "' OR 1=1 --",
        })
        assert resp.status_code == 401


# =====================================================================
# 2. XSS Payload Tests
# =====================================================================
class TestXSSPayloads:
    """Verify XSS payloads in free-text fields are either rejected at
    input or HTML-escaped in API responses. Raw HTML should never be
    returned in JSON responses — defense-in-depth for PHI system."""

    def _register_and_get_profile(self, client, **overrides):
        """Helper: register with overrides, login, fetch profile.
        Returns (reg_status_code, profile_dict_or_None)."""
        payload = _register_payload(**overrides)
        reg_resp = client.post("/saas/register", json=payload)

        if reg_resp.status_code == 422:
            # Input rejected — acceptable XSS defense
            return 422, None

        assert reg_resp.status_code == 201
        token = reg_resp.json()["access_token"]

        profile_resp = client.get(
            "/saas/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert profile_resp.status_code == 200
        return 201, profile_resp.json()

    def test_xss_script_in_company(self, client):
        """<script> tag in company_name must be rejected or escaped."""
        xss = "<script>alert('xss')</script>"
        status, profile = self._register_and_get_profile(client, company_name=xss)
        if status == 422:
            return  # Rejected at input — pass
        assert "<" not in profile["company_name"], \
            f"Raw HTML returned in company_name: {profile['company_name']}"

    def test_xss_event_handler_first_name(self, client):
        """Event handler payload in first_name must be rejected or escaped."""
        xss = '<img onerror=alert(1) src=x>'
        status, profile = self._register_and_get_profile(client, first_name=xss)
        if status == 422:
            return
        assert "<" not in profile["first_name"], \
            f"Raw HTML returned in first_name: {profile['first_name']}"

    def test_xss_js_uri_last_name(self, client):
        """javascript: URI in last_name must be rejected or sanitized."""
        xss = "javascript:alert(document.cookie)"
        status, profile = self._register_and_get_profile(client, last_name=xss)
        if status == 422:
            return
        assert not profile["last_name"].startswith("javascript:"), \
            f"javascript: URI returned in last_name: {profile['last_name']}"

    def test_xss_svg_in_company(self, client):
        """SVG onload payload must be rejected or escaped."""
        xss = "<svg onload=alert(1)>"
        status, profile = self._register_and_get_profile(client, company_name=xss)
        if status == 422:
            return
        assert "<" not in profile["company_name"], \
            f"Raw HTML returned in company_name: {profile['company_name']}"

    def test_xss_encoded_first_name(self, client):
        """HTML entities should not be decoded back to executable HTML."""
        encoded = "&lt;script&gt;alert(1)&lt;/script&gt;"
        status, profile = self._register_and_get_profile(client, first_name=encoded)
        if status == 422:
            return
        # Must NOT decode entities back to raw HTML
        assert "<script>" not in profile["first_name"], \
            "HTML entities decoded to raw HTML on output"

    def test_xss_nested_tags_company(self, client):
        """Nested script evasion must be rejected or escaped."""
        xss = "<scr<script>ipt>alert(1)</scr</script>ipt>"
        status, profile = self._register_and_get_profile(client, company_name=xss)
        if status == 422:
            return
        assert "<" not in profile["company_name"], \
            f"Raw HTML returned in company_name: {profile['company_name']}"


# =====================================================================
# 3. Password Validation Tests
# =====================================================================
class TestPasswordValidation:
    """Test password strength enforcement. Healthcare SaaS requires
    min length, max length (bcrypt DoS prevention), and basic strength."""

    def test_password_too_short(self, client):
        """7-char password rejected by min_length=8."""
        payload = _register_payload(password="Short1!")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_password_min_length_accepted(self, client):
        """8-char password is accepted."""
        payload = _register_payload(password="Exact8!!")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

    def test_password_empty(self, client):
        """Empty password rejected."""
        payload = _register_payload(password="")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_password_max_length(self, client):
        """Passwords over 128 chars should be rejected to prevent bcrypt DoS."""
        long_pw = "A" * 129
        payload = _register_payload(password=long_pw, email="longpw@example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422, \
            "Password over 128 chars accepted — no max_length validation"

    def test_password_1mb_rejected(self, client):
        """1MB password should be rejected, not silently truncated by bcrypt."""
        long_pw = "A" * (1024 * 1024)
        payload = _register_payload(password=long_pw, email="megapw@example.com")
        start = time.time()
        resp = client.post("/saas/register", json=payload)
        elapsed = time.time() - start
        assert elapsed < 5.0, f"Extremely long password took {elapsed:.1f}s"
        assert resp.status_code == 422, \
            "1MB password accepted — no max_length validation"

    def test_bcrypt_72byte_truncation(self, client):
        """Passwords differing only after byte 72 must not both authenticate.
        bcrypt silently truncates at 72 bytes — the app should pre-hash
        or enforce max_length to prevent this."""
        pw_a = "A" * 72 + "BBBBBBBB"  # 80 chars
        pw_b = "A" * 72 + "CCCCCCCC"  # 80 chars, different after byte 72

        payload = _register_payload(password=pw_a, email="trunctest@example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

        # Login with pw_b (different password!) should FAIL
        login_resp = client.post("/saas/login", json={
            "email": "trunctest@example.com",
            "password": pw_b,
        })
        assert login_resp.status_code == 401, \
            "Login succeeded with different password — bcrypt 72-byte truncation not mitigated"

    def test_common_password_rejected(self, client):
        """Common passwords like 'password' should be rejected."""
        payload = _register_payload(password="password", email="weak@example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422, \
            "Common password 'password' accepted — no password strength check"

    def test_unicode_password(self, client):
        """Unicode password accepted and login succeeds."""
        unicode_pw = "P\u00e4ssw\u00f6rd\u2603\u2764\ufe0f"  # Pässwörd☃❤️
        payload = _register_payload(password=unicode_pw, email="unicode@example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

        login_resp = client.post("/saas/login", json={
            "email": "unicode@example.com",
            "password": unicode_pw,
        })
        assert login_resp.status_code == 200

    def test_password_null_bytes(self, client):
        """Null bytes in passwords should be rejected — they cause
        bcrypt truncation at the null byte position."""
        null_pw = "Pass\x00word123!"
        payload = _register_payload(password=null_pw, email="null@example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422, \
            "Password with null bytes accepted — risk of bcrypt truncation at null"


# =====================================================================
# 4. Email Validation Tests
# =====================================================================
class TestEmailValidation:
    """Test Pydantic EmailStr validation and error message safety."""

    @pytest.mark.parametrize("email", [
        "user@example.com",
        "user+tag@example.com",
        "user@sub.domain.com",
    ])
    def test_valid_email_formats(self, client, email):
        """Standard valid email formats are accepted."""
        payload = _register_payload(email=email)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 201

    def test_invalid_email_no_at(self, client):
        """Missing @ sign rejected."""
        payload = _register_payload(email="notanemail")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_invalid_email_no_domain(self, client):
        """Missing domain rejected."""
        payload = _register_payload(email="user@")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_invalid_email_no_local(self, client):
        """Missing local part rejected."""
        payload = _register_payload(email="@domain.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_invalid_email_spaces(self, client):
        """Spaces in email rejected."""
        payload = _register_payload(email="user @example.com")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_email_over_254_chars(self, client):
        """RFC 5321 limits emails to 254 chars. Longer must be rejected."""
        # Build an email just over 254 chars
        long_local = "a" * 245
        long_email = f"{long_local}@test.com"  # 254 chars
        assert len(long_email) > 254
        payload = _register_payload(email=long_email)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_extremely_long_email(self, client):
        """10000-char email rejected by EmailStr validation."""
        long_email = "a" * 9990 + "@test.com"
        payload = _register_payload(email=long_email)
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422

    def test_email_error_no_leak(self, client):
        """Invalid email error contains no stack traces or file paths."""
        payload = _register_payload(email="notanemail")
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 422
        body = resp.text
        assert "Traceback" not in body
        assert "site-packages" not in body


# =====================================================================
# 5. Information Leakage Tests
# =====================================================================
class TestInformationLeakage:
    """Verify error responses don't leak internal details or enable
    user enumeration."""

    def test_wrong_password_generic_msg(self, client, registered_user):
        """Wrong password returns generic error, not 'wrong password'."""
        resp = client.post("/saas/login", json={
            "email": "user@example.com",
            "password": "WrongPassword123!",
        })
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Invalid email or password"

    def test_nonexistent_email_generic_msg(self, client):
        """Nonexistent email returns same generic error."""
        resp = client.post("/saas/login", json={
            "email": "nobody@example.com",
            "password": "SomePassword123!",
        })
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Invalid email or password"

    def test_error_messages_identical(self, client, registered_user):
        """Wrong-password and nonexistent-email responses are structurally identical.
        Prevents user enumeration via response diffing."""
        wrong_pw = client.post("/saas/login", json={
            "email": "user@example.com",
            "password": "WrongPassword123!",
        })
        no_user = client.post("/saas/login", json={
            "email": "nobody@example.com",
            "password": "SomePassword123!",
        })

        assert wrong_pw.status_code == no_user.status_code
        assert wrong_pw.json().keys() == no_user.json().keys()
        assert wrong_pw.json()["detail"] == no_user.json()["detail"]

    def test_duplicate_register_no_leak(self, client, registered_user):
        """Duplicate registration error doesn't leak password hash, token, or user ID."""
        payload = _register_payload()
        resp = client.post("/saas/register", json=payload)
        assert resp.status_code == 400

        body = resp.text.lower()
        assert "hash" not in body
        assert "bcrypt" not in body
        # User ID should not appear in error
        original_user_id = registered_user[1].json()["user_id"]
        assert original_user_id not in resp.text

    def test_validation_error_no_trace(self, client):
        """Malformed JSON returns 422 without Python traceback or module paths."""
        resp = client.post(
            "/saas/register",
            content="not valid json {{{",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 422
        body = resp.text
        assert "Traceback" not in body
        assert "File \"/" not in body
        assert "site-packages" not in body
