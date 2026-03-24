"""
Tests for CSRF Protection Middleware.

Tests cover:
1. Requests without X-Requested-With header are blocked
2. Requests with valid X-Requested-With header pass
3. Requests from disallowed origins are blocked
4. Requests from allowed origins pass
5. Exempt paths bypass all CSRF checks
6. GET requests are not affected
7. Missing origin with valid X-Requested-With passes (server-to-server)
8. Referer header used as fallback when Origin is absent
9. CSRF can be disabled via config
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-csrf-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.middleware.csrf_protection import CSRFProtectionMiddleware


def _make_app(csrf_enabled=True, allowed_origins=None, exempt_paths=""):
    """Create a minimal FastAPI app with CSRF middleware for testing."""
    app = FastAPI()
    app.add_middleware(CSRFProtectionMiddleware)

    @app.get("/test-get")
    async def test_get():
        return {"ok": True}

    @app.post("/test-post")
    async def test_post():
        return {"ok": True}

    @app.put("/test-put")
    async def test_put():
        return {"ok": True}

    @app.delete("/test-delete")
    async def test_delete():
        return {"ok": True}

    @app.patch("/test-patch")
    async def test_patch():
        return {"ok": True}

    # Exempt endpoints
    @app.post("/auth/login")
    async def auth_login():
        return {"ok": True}

    @app.post("/saas/register")
    async def saas_register():
        return {"ok": True}

    @app.post("/saas/login")
    async def saas_login():
        return {"ok": True}

    @app.post("/salesforce/webhook")
    async def sf_webhook():
        return {"ok": True}

    @app.post("/meta-leads-webhook/receive")
    async def meta_webhook():
        return {"ok": True}

    if allowed_origins is None:
        allowed_origins = ["http://localhost:5173", "https://www.clarionlabs.ai"]

    # Patch settings for each test
    app.state.test_patches = {
        "csrf_enabled": csrf_enabled,
        "allowed_origins": allowed_origins,
        "exempt_paths": exempt_paths,
    }

    return app


@pytest.fixture
def app():
    return _make_app()


@pytest.fixture
def client(app):
    with patch("app.middleware.csrf_protection.settings") as mock_settings:
        mock_settings.CSRF_ENABLED = True
        mock_settings.CSRF_EXEMPT_PATHS = ""
        mock_settings.get_allowed_origins = ["http://localhost:5173", "https://www.clarionlabs.ai"]
        yield TestClient(app, raise_server_exceptions=False)


# =========================================================================
# Test 1: POST without X-Requested-With is blocked
# =========================================================================
def test_post_without_custom_header_blocked(client):
    resp = client.post("/test-post", json={"data": "test"})
    assert resp.status_code == 403
    assert "X-Requested-With" in resp.json()["detail"]


# =========================================================================
# Test 2: POST with valid X-Requested-With passes
# =========================================================================
def test_post_with_custom_header_passes(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


# =========================================================================
# Test 3: PUT and DELETE also require X-Requested-With
# =========================================================================
def test_put_without_header_blocked(client):
    resp = client.put("/test-put", json={"data": "test"})
    assert resp.status_code == 403


def test_delete_without_header_blocked(client):
    resp = client.delete("/test-delete")
    assert resp.status_code == 403


def test_patch_without_header_blocked(client):
    resp = client.patch("/test-patch", json={"data": "test"})
    assert resp.status_code == 403


# =========================================================================
# Test 4: GET requests are not affected
# =========================================================================
def test_get_not_affected(client):
    resp = client.get("/test-get")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


# =========================================================================
# Test 5: Disallowed origin is blocked
# =========================================================================
def test_disallowed_origin_blocked(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://evil-attacker.com",
        },
    )
    assert resp.status_code == 403
    assert "Origin not allowed" in resp.json()["detail"]


# =========================================================================
# Test 6: Allowed origin passes
# =========================================================================
def test_allowed_origin_passes(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://www.clarionlabs.ai",
        },
    )
    assert resp.status_code == 200


# =========================================================================
# Test 7: No origin + valid X-Requested-With passes (server-to-server)
# =========================================================================
def test_no_origin_with_header_passes(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert resp.status_code == 200


# =========================================================================
# Test 8: Exempt paths bypass CSRF
# =========================================================================
def test_exempt_auth_login(client):
    resp = client.post("/auth/login", json={"email": "a@b.com", "password": "x"})
    assert resp.status_code == 200


def test_exempt_saas_register(client):
    resp = client.post("/saas/register", json={"email": "a@b.com"})
    assert resp.status_code == 200


def test_exempt_saas_login(client):
    resp = client.post("/saas/login", json={"email": "a@b.com"})
    assert resp.status_code == 200


def test_exempt_salesforce_webhook(client):
    resp = client.post("/salesforce/webhook", json={"event": "test"})
    assert resp.status_code == 200


def test_exempt_meta_leads_webhook(client):
    resp = client.post("/meta-leads-webhook/receive", json={"event": "test"})
    assert resp.status_code == 200


# =========================================================================
# Test 9: Referer header fallback
# =========================================================================
def test_referer_fallback_allowed(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://www.clarionlabs.ai/dashboard",
        },
    )
    assert resp.status_code == 200


def test_referer_fallback_blocked(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://evil-site.com/attack",
        },
    )
    assert resp.status_code == 403


# =========================================================================
# Test 10: CSRF disabled via config
# =========================================================================
def test_csrf_disabled_allows_all():
    app = _make_app(csrf_enabled=False)

    with patch("app.middleware.csrf_protection.settings") as mock_settings:
        mock_settings.CSRF_ENABLED = False
        mock_settings.CSRF_EXEMPT_PATHS = ""
        mock_settings.get_allowed_origins = []

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/test-post",
            json={"data": "test"},
            headers={"Origin": "https://evil.com"},
            # No X-Requested-With header
        )
        assert resp.status_code == 200


# =========================================================================
# Test 11: Wildcard origin allows all
# =========================================================================
def test_wildcard_origin_allows_all():
    app = _make_app()

    with patch("app.middleware.csrf_protection.settings") as mock_settings:
        mock_settings.CSRF_ENABLED = True
        mock_settings.CSRF_EXEMPT_PATHS = ""
        mock_settings.get_allowed_origins = ["*"]

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/test-post",
            json={"data": "test"},
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "https://any-origin.com",
            },
        )
        assert resp.status_code == 200


# =========================================================================
# Test 12: Custom exempt paths from config
# =========================================================================
def test_custom_exempt_path():
    app = _make_app()

    @app.post("/custom/webhook")
    async def custom_hook():
        return {"ok": True}

    with patch("app.middleware.csrf_protection.settings") as mock_settings:
        mock_settings.CSRF_ENABLED = True
        mock_settings.CSRF_EXEMPT_PATHS = "/custom/webhook,/another/path"
        mock_settings.get_allowed_origins = ["http://localhost:5173"]

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post("/custom/webhook", json={"data": "test"})
        assert resp.status_code == 200


# =========================================================================
# Test 13: X-Requested-With is case-insensitive
# =========================================================================
def test_header_case_insensitive(client):
    resp = client.post(
        "/test-post",
        json={"data": "test"},
        headers={"x-requested-with": "xmlhttprequest"},
    )
    assert resp.status_code == 200
