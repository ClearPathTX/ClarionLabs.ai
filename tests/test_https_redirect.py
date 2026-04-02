"""
Tests for HTTPS Redirect Middleware.

Tests cover:
1. HTTP requests are redirected to HTTPS in production
2. HTTPS requests pass through normally in production
3. No redirect in non-production environments
4. Redirect preserves path and query string
5. Missing X-Forwarded-Proto defaults to HTTPS (no redirect)
"""
import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middleware.https_redirect import HTTPSRedirectMiddleware


def _make_app():
    app = FastAPI()
    app.add_middleware(HTTPSRedirectMiddleware)

    @app.get("/test")
    async def test_endpoint():
        return {"ok": True}

    @app.get("/path/with/segments")
    async def nested_endpoint():
        return {"ok": True}

    return app


# =========================================================================
# Test 1: HTTP redirected to HTTPS in production
# =========================================================================
def test_http_redirected_in_production():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "production"
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/test",
            headers={"X-Forwarded-Proto": "http"},
            follow_redirects=False,
        )
        assert resp.status_code == 301
        assert resp.headers["location"].startswith("https://")
        assert "/test" in resp.headers["location"]


# =========================================================================
# Test 2: HTTPS passes through in production
# =========================================================================
def test_https_passes_through_in_production():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "production"
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/test",
            headers={"X-Forwarded-Proto": "https"},
        )
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


# =========================================================================
# Test 3: No redirect in development
# =========================================================================
def test_no_redirect_in_development():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "development"
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/test",
            headers={"X-Forwarded-Proto": "http"},
        )
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


# =========================================================================
# Test 4: No redirect in staging
# =========================================================================
def test_no_redirect_in_staging():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "staging"
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/test",
            headers={"X-Forwarded-Proto": "http"},
        )
        assert resp.status_code == 200


# =========================================================================
# Test 5: Redirect preserves path and query string
# =========================================================================
def test_redirect_preserves_path_and_query():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "production"
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/path/with/segments?foo=bar&baz=1",
            headers={"X-Forwarded-Proto": "http"},
            follow_redirects=False,
        )
        assert resp.status_code == 301
        location = resp.headers["location"]
        assert "https://" in location
        assert "/path/with/segments" in location
        assert "foo=bar" in location
        assert "baz=1" in location


# =========================================================================
# Test 6: Missing header defaults to HTTPS (no redirect)
# =========================================================================
def test_missing_forwarded_proto_no_redirect():
    app = _make_app()
    with patch("app.middleware.https_redirect.settings") as mock:
        mock.ENVIRONMENT = "production"
        client = TestClient(app, raise_server_exceptions=False)
        # No X-Forwarded-Proto header at all
        resp = client.get("/test")
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
