"""
Tests for Cookie Policy & Consent endpoints.

Tests cover:
1. GET /legal/cookie-policy — returns markdown document
2. GET /legal/acceptance-required — includes cookie policy
3. POST /legal/cookie-consent — saves consent (unauthenticated)
4. POST /legal/cookie-consent — saves consent (authenticated, audit logged)
5. Necessary cookies always forced to True
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-cookie-consent-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import legal_api


app = FastAPI()
app.include_router(legal_api.router)


@pytest.fixture
def client():
    return TestClient(app)


# =========================================================================
# Test 1: GET /legal/cookie-policy returns document
# =========================================================================
def test_get_cookie_policy(client):
    resp = client.get("/legal/cookie-policy")
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Cookie Policy"
    assert data["version"] == "1.0"
    assert "cookie" in data["content"].lower()
    assert data["last_updated"] == "2026-03-23"


# =========================================================================
# Test 2: GET /legal/acceptance-required includes cookie policy
# =========================================================================
def test_acceptance_required_includes_cookie_policy(client):
    resp = client.get("/legal/acceptance-required")
    assert resp.status_code == 200
    data = resp.json()
    assert "cookie_policy" in data
    assert data["cookie_policy"]["version"] == "1.0"
    assert "cookie-policy" in data["cookie_policy"]["url"]


# =========================================================================
# Test 3: POST /legal/cookie-consent — unauthenticated
# =========================================================================
@patch("app.routes.legal_api._get_optional_user", return_value=None)
def test_cookie_consent_unauthenticated(mock_user, client):
    resp = client.post("/legal/cookie-consent", json={
        "necessary": True,
        "analytics": True,
        "marketing": False,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["necessary"] is True
    assert data["analytics"] is True
    assert data["marketing"] is False
    assert "consented_at" in data


# =========================================================================
# Test 4: POST /legal/cookie-consent — authenticated with audit
# =========================================================================
@patch("app.services.audit_service.log_audit")
@patch("app.routes.legal_api._get_optional_user")
def test_cookie_consent_authenticated(mock_user, mock_audit):
    from app.db.session import get_db

    # Mock user
    user = MagicMock()
    user.id = 42
    user.is_active = True
    mock_user.return_value = user

    # Mock DB session
    mock_db = MagicMock()
    mock_member = MagicMock()
    mock_member.organization_id = "org-123"
    mock_db.query.return_value.filter.return_value.first.return_value = mock_member

    def override_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_db

    client = TestClient(app)
    resp = client.post(
        "/legal/cookie-consent",
        json={"analytics": True, "marketing": True},
        headers={"Authorization": "Bearer fake-token"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["analytics"] is True
    assert data["marketing"] is True

    # Verify audit log was called
    mock_audit.assert_called_once()
    call_args = mock_audit.call_args
    assert call_args[0][2] == 42  # user_id
    assert call_args[0][3] == "create"  # action
    assert call_args[0][4] == "cookie_consent"  # resource_type

    app.dependency_overrides.clear()


# =========================================================================
# Test 5: Necessary cookies always forced to True
# =========================================================================
@patch("app.routes.legal_api._get_optional_user", return_value=None)
def test_necessary_always_true(mock_user, client):
    resp = client.post("/legal/cookie-consent", json={
        "necessary": False,  # Try to disable — should be forced True
        "analytics": False,
        "marketing": False,
    })
    assert resp.status_code == 200
    assert resp.json()["necessary"] is True


# =========================================================================
# Test 6: Existing legal endpoints still work
# =========================================================================
def test_terms_of_service_still_works(client):
    resp = client.get("/legal/terms-of-service")
    assert resp.status_code == 200
    assert resp.json()["title"] == "Terms of Service"


def test_privacy_policy_still_works(client):
    resp = client.get("/legal/privacy-policy")
    assert resp.status_code == 200
    assert resp.json()["title"] == "Privacy Policy"
