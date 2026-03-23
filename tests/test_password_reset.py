"""
Integration tests for the password reset flow:
  POST /auth/forgot-password → email → POST /auth/reset-password → login

Covers:
- Forgot password with valid and unknown email (both return 200)
- Reset with valid token updates password and invalidates sessions
- Login with new password succeeds; old password fails
- Reset with expired, invalid, or reused token is rejected
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core.security import (
    create_password_reset_token,
    decode_password_reset_token,
    SECRET_KEY,
    ALGORITHM,
)
from app.core.saas_security import get_password_hash, verify_password


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def client(db_session):
    """Unauthenticated TestClient with DB override."""
    from tests.conftest import app
    from app.db.session import get_db

    def _override():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def saas_user(db_session, seed_orgs):
    """Create a SaaS user with a known password and email_hash."""
    from app.models.sqlalchemy_models import User, OrganizationMember
    from app.core.pii_encryption import compute_pii_hash
    from tests.conftest import ORG_A_ID

    password = "OldPassword1!"
    user = User(
        email="reset-test@example.com",
        email_hash=compute_pii_hash("reset-test@example.com", "email"),
        hashed_password=get_password_hash(password),
        full_name="Reset Tester",
        first_name="Reset",
        last_name="Tester",
        is_active=True,
        is_email_verified=True,
        user_type="saas",
        role="admin",
    )
    db_session.add(user)
    db_session.flush()

    member = OrganizationMember(
        id="mem-reset-001",
        organization_id=ORG_A_ID,
        user_id=user.id,
        role="admin",
        status="active",
    )
    db_session.add(member)
    db_session.commit()

    return {"user": user, "password": password, "email": "reset-test@example.com"}


# ---------------------------------------------------------------------------
# POST /auth/forgot-password
# ---------------------------------------------------------------------------

class TestForgotPassword:
    """Tests for the forgot-password endpoint."""

    @patch("app.routes.auth_api.email_service")
    def test_returns_200_for_known_email(self, mock_email, client, saas_user):
        resp = client.post("/auth/forgot-password", json={"email": saas_user["email"]})
        assert resp.status_code == 200
        assert "reset link has been sent" in resp.json()["message"]

    @patch("app.routes.auth_api.email_service")
    def test_returns_200_for_unknown_email(self, mock_email, client, db_session, seed_orgs):
        resp = client.post("/auth/forgot-password", json={"email": "nobody@nowhere.com"})
        assert resp.status_code == 200
        assert "reset link has been sent" in resp.json()["message"]

    @patch("app.routes.auth_api.email_service")
    def test_sends_email_for_known_user(self, mock_email, client, saas_user):
        client.post("/auth/forgot-password", json={"email": saas_user["email"]})
        mock_email.send_password_reset_email.assert_called_once()
        call_kwargs = mock_email.send_password_reset_email.call_args
        assert call_kwargs[1]["to_email"] == saas_user["email"] or call_kwargs[0][0] == saas_user["email"]

    @patch("app.routes.auth_api.email_service")
    def test_does_not_send_email_for_unknown_user(self, mock_email, client, db_session, seed_orgs):
        client.post("/auth/forgot-password", json={"email": "nobody@nowhere.com"})
        mock_email.send_password_reset_email.assert_not_called()

    def test_rejects_invalid_email_format(self, client, db_session, seed_orgs):
        resp = client.post("/auth/forgot-password", json={"email": "not-an-email"})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# POST /auth/reset-password
# ---------------------------------------------------------------------------

class TestResetPassword:
    """Tests for the reset-password endpoint."""

    @patch("app.routes.auth_api.email_service")
    def test_reset_with_valid_token(self, mock_email, client, saas_user, db_session):
        user = saas_user["user"]
        token = create_password_reset_token(user.id, saas_user["email"])

        new_password = "NewSecurePass1!"
        resp = client.post("/auth/reset-password", json={
            "token": token,
            "new_password": new_password,
        })
        assert resp.status_code == 200
        assert "successfully" in resp.json()["message"]

        # Verify password was actually updated
        db_session.refresh(user)
        assert verify_password(new_password, user.hashed_password)

    @patch("app.routes.auth_api.email_service")
    def test_invalidates_sessions_after_reset(self, mock_email, client, saas_user, db_session):
        user = saas_user["user"]
        assert user.tokens_invalidated_at is None

        token = create_password_reset_token(user.id, saas_user["email"])
        client.post("/auth/reset-password", json={
            "token": token,
            "new_password": "NewSecurePass1!",
        })

        db_session.refresh(user)
        assert user.tokens_invalidated_at is not None

    @patch("app.routes.auth_api.email_service")
    def test_sends_password_changed_email(self, mock_email, client, saas_user):
        user = saas_user["user"]
        token = create_password_reset_token(user.id, saas_user["email"])

        client.post("/auth/reset-password", json={
            "token": token,
            "new_password": "NewSecurePass1!",
        })
        mock_email.send_password_changed_email.assert_called_once()

    def test_rejects_invalid_token(self, client, db_session, seed_orgs):
        resp = client.post("/auth/reset-password", json={
            "token": "totally-invalid-token",
            "new_password": "NewSecurePass1!",
        })
        assert resp.status_code == 400
        assert "Invalid or expired" in resp.json()["detail"]

    @patch("app.routes.auth_api.email_service")
    def test_rejects_expired_token(self, mock_email, client, saas_user):
        from jose import jwt as jose_jwt

        user = saas_user["user"]
        # Create a token that expired an hour ago
        expired_payload = {
            "sub": user.id,
            "email": saas_user["email"],
            "purpose": "password_reset",
            "exp": datetime.utcnow() - timedelta(hours=1),
            "iat": datetime.utcnow() - timedelta(hours=2),
        }
        expired_token = jose_jwt.encode(expired_payload, SECRET_KEY, algorithm=ALGORITHM)

        resp = client.post("/auth/reset-password", json={
            "token": expired_token,
            "new_password": "NewSecurePass1!",
        })
        assert resp.status_code == 400

    @patch("app.routes.auth_api.email_service")
    def test_rejects_reused_token_after_reset(self, mock_email, client, saas_user, db_session):
        """After a successful reset, the same token should be rejected."""
        user = saas_user["user"]
        token = create_password_reset_token(user.id, saas_user["email"])

        # First reset — should succeed
        resp1 = client.post("/auth/reset-password", json={
            "token": token,
            "new_password": "NewSecurePass1!",
        })
        assert resp1.status_code == 200

        # Second reset with same token — should fail (iat < tokens_invalidated_at)
        resp2 = client.post("/auth/reset-password", json={
            "token": token,
            "new_password": "AnotherPass1!",
        })
        assert resp2.status_code == 400

    def test_rejects_common_password(self, client, db_session, seed_orgs):
        """New password must pass the common-password check."""
        from jose import jwt as jose_jwt

        token_payload = {
            "sub": 999,
            "email": "x@x.com",
            "purpose": "password_reset",
            "exp": datetime.utcnow() + timedelta(hours=1),
            "iat": datetime.utcnow(),
        }
        token = jose_jwt.encode(token_payload, SECRET_KEY, algorithm=ALGORITHM)

        resp = client.post("/auth/reset-password", json={
            "token": token,
            "new_password": "password",  # common password
        })
        assert resp.status_code == 422  # Pydantic validation


# ---------------------------------------------------------------------------
# Full flow: forgot → reset → login with new password
# ---------------------------------------------------------------------------

class TestFullResetFlow:
    """End-to-end: request reset → use token → login with new password."""

    @patch("app.routes.auth_api.email_service")
    def test_full_flow(self, mock_email, client, saas_user, db_session):
        old_password = saas_user["password"]
        new_password = "BrandNewPass99!"
        email = saas_user["email"]

        # Step 1: Request reset
        resp = client.post("/auth/forgot-password", json={"email": email})
        assert resp.status_code == 200

        # Extract the token that was passed to the email service
        mock_email.send_password_reset_email.assert_called_once()
        call_args = mock_email.send_password_reset_email.call_args
        # Could be positional or keyword
        if call_args.kwargs.get("reset_token"):
            reset_token = call_args.kwargs["reset_token"]
        else:
            reset_token = call_args[0][2]  # 3rd positional arg

        # Step 2: Reset password
        resp = client.post("/auth/reset-password", json={
            "token": reset_token,
            "new_password": new_password,
        })
        assert resp.status_code == 200

        # Step 3: Login with NEW password succeeds
        resp = client.post("/saas/login", json={
            "email": email,
            "password": new_password,
        })
        assert resp.status_code == 200
        assert "access_token" in resp.json()

        # Step 4: Login with OLD password fails
        resp = client.post("/saas/login", json={
            "email": email,
            "password": old_password,
        })
        assert resp.status_code == 401
