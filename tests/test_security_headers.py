"""
Tests for security headers middleware and OWASP hardening.

Verifies that:
- All OWASP-recommended security headers are present on API responses
- Request body size limits reject oversized payloads
- CORS uses explicit methods/headers (not wildcards)
"""

import pytest
from unittest.mock import patch, MagicMock
from starlette.testclient import TestClient


@pytest.fixture
def client():
    """Create a test client with mocked database and Redis."""
    with patch("app.db.session.SessionLocal") as mock_session_cls, \
         patch("app.core.config.settings") as mock_settings:
        mock_settings.get_allowed_origins = ["http://localhost:5173"]
        mock_settings.REDIS_URL = "redis://localhost:6379/0"
        mock_settings.APP_VERSION = "test"
        mock_settings.SENTRY_DSN = None
        mock_settings.ENVIRONMENT = "test"
        mock_settings.DATABASE_URL = "sqlite://"

        mock_db = MagicMock()
        mock_session_cls.return_value = mock_db

        from app.main import app
        yield TestClient(app, raise_server_exceptions=False)


class TestSecurityHeaders:
    """Verify all OWASP security headers are present on responses."""

    EXPECTED_HEADERS = {
        "x-frame-options": "DENY",
        "x-content-type-options": "nosniff",
        "x-xss-protection": "1; mode=block",
        "referrer-policy": "strict-origin-when-cross-origin",
        "strict-transport-security": "max-age=31536000; includeSubDomains; preload",
        "permissions-policy": "camera=(), microphone=(self), geolocation=(), payment=(self)",
    }

    def test_security_headers_on_root(self, client):
        """Root endpoint should have all security headers."""
        response = client.get("/")
        for header, expected_value in self.EXPECTED_HEADERS.items():
            assert header in response.headers, f"Missing header: {header}"
            assert response.headers[header] == expected_value, (
                f"Header {header}: expected '{expected_value}', "
                f"got '{response.headers[header]}'"
            )

    def test_security_headers_on_health(self, client):
        """Health check endpoint should also have security headers."""
        response = client.get("/health")
        for header in self.EXPECTED_HEADERS:
            assert header in response.headers, f"Missing header on /health: {header}"

    def test_x_frame_options_is_deny_not_sameorigin(self, client):
        """X-Frame-Options must be DENY, not SAMEORIGIN."""
        response = client.get("/")
        assert response.headers["x-frame-options"] == "DENY"


class TestRequestBodyLimit:
    """Verify oversized request bodies are rejected."""

    def test_oversized_body_rejected(self, client):
        """Requests with Content-Length > 10 MB should return 413."""
        response = client.post(
            "/",
            content=b"x",
            headers={"content-length": str(11 * 1024 * 1024)},
        )
        assert response.status_code == 413
        assert response.json()["detail"] == "Request body too large"

    def test_normal_body_accepted(self, client):
        """Requests under the limit should pass through normally."""
        response = client.get("/")
        assert response.status_code == 200


class TestCORSConfiguration:
    """Verify CORS is configured with explicit methods, not wildcards."""

    def test_cors_preflight_allows_explicit_methods(self, client):
        """OPTIONS preflight should list explicit methods, not '*'."""
        response = client.options(
            "/",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            },
        )
        # CORS preflight should succeed
        allow_methods = response.headers.get("access-control-allow-methods", "")
        assert "*" not in allow_methods, "CORS allow_methods should not be wildcard"

    def test_cors_preflight_allows_explicit_headers(self, client):
        """OPTIONS preflight should list explicit headers, not '*'."""
        response = client.options(
            "/",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        allow_headers = response.headers.get("access-control-allow-headers", "")
        assert "*" not in allow_headers, "CORS allow_headers should not be wildcard"
