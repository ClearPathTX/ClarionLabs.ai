"""
Tests for security vulnerability fixes:
- SSRF protection (validate_url_safe, validate_path_segment)
- Twilio webhook signature verification
- CTM webhook authentication
"""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from fastapi import HTTPException
from starlette.testclient import TestClient


# =============================================================================
# SSRF Protection Tests
# =============================================================================

class TestValidateUrlSafe:
    """Test SSRF protection via validate_url_safe()."""

    def test_rejects_non_http_schemes(self):
        from app.core.security import validate_url_safe

        for scheme in ["file:///etc/passwd", "ftp://internal.server", "gopher://localhost"]:
            with pytest.raises(HTTPException) as exc_info:
                validate_url_safe(scheme)
            assert exc_info.value.status_code == 400
            assert "scheme" in exc_info.value.detail.lower() or "not allowed" in exc_info.value.detail.lower()

    def test_rejects_no_hostname(self):
        from app.core.security import validate_url_safe

        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://")
        assert exc_info.value.status_code == 400

    @patch("app.core.security.socket.getaddrinfo")
    def test_rejects_localhost(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("127.0.0.1", 0)),
        ]
        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://localhost:6379/")
        assert exc_info.value.status_code == 400
        assert "blocked" in exc_info.value.detail.lower()

    @patch("app.core.security.socket.getaddrinfo")
    def test_rejects_private_10_range(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("10.0.0.1", 0)),
        ]
        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://internal.service/")
        assert exc_info.value.status_code == 400

    @patch("app.core.security.socket.getaddrinfo")
    def test_rejects_private_172_range(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("172.16.0.1", 0)),
        ]
        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://internal.service/")
        assert exc_info.value.status_code == 400

    @patch("app.core.security.socket.getaddrinfo")
    def test_rejects_private_192_range(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("192.168.1.1", 0)),
        ]
        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://internal.service/")
        assert exc_info.value.status_code == 400

    @patch("app.core.security.socket.getaddrinfo")
    def test_rejects_aws_metadata(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("169.254.169.254", 0)),
        ]
        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://169.254.169.254/latest/meta-data/")
        assert exc_info.value.status_code == 400

    @patch("app.core.security.socket.getaddrinfo")
    def test_allows_public_urls(self, mock_dns):
        from app.core.security import validate_url_safe

        mock_dns.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 0)),
        ]
        result = validate_url_safe("https://example.com/page")
        assert result == "https://example.com/page"

    def test_rejects_unresolvable_hostname(self):
        from app.core.security import validate_url_safe

        with pytest.raises(HTTPException) as exc_info:
            validate_url_safe("http://this-domain-does-not-exist-xyz123.invalid/")
        assert exc_info.value.status_code == 400
        assert "resolve" in exc_info.value.detail.lower()


class TestValidatePathSegment:
    """Test path segment validation for URL interpolation safety."""

    def test_allows_alphanumeric(self):
        from app.core.security import validate_path_segment

        assert validate_path_segment("12345", "account_id") == "12345"
        assert validate_path_segment("abc-def_123", "account_id") == "abc-def_123"

    def test_rejects_path_traversal(self):
        from app.core.security import validate_path_segment

        with pytest.raises(HTTPException) as exc_info:
            validate_path_segment("../../../etc/passwd", "account_id")
        assert exc_info.value.status_code == 400

    def test_rejects_url_special_chars(self):
        from app.core.security import validate_path_segment

        for bad_value in ["id?key=val", "id#fragment", "id/path", "id%2f.."]:
            with pytest.raises(HTTPException):
                validate_path_segment(bad_value, "field")

    def test_custom_pattern(self):
        from app.core.security import validate_path_segment

        # Google Sheets range pattern allows colons and exclamation marks
        result = validate_path_segment("Sheet1!A1:B10", "range", pattern=r"^[a-zA-Z0-9:!_\- ]+$")
        assert result == "Sheet1!A1:B10"


# =============================================================================
# Twilio Webhook Signature Verification Tests
# =============================================================================

class TestTwilioWebhookAuth:
    """Test Twilio webhook signature verification."""

    @patch("app.core.security.settings")
    def test_skips_when_validation_disabled(self, mock_settings):
        """When TWILIO_WEBHOOK_VALIDATION_ENABLED is false, validation should be skipped."""
        import asyncio
        from app.core.security import verify_twilio_signature

        mock_settings.TWILIO_WEBHOOK_VALIDATION_ENABLED = False
        mock_request = MagicMock()

        result = asyncio.get_event_loop().run_until_complete(
            verify_twilio_signature(mock_request)
        )
        assert result is None

    @patch("app.core.security.settings")
    def test_skips_when_no_auth_token(self, mock_settings):
        """When TWILIO_AUTH_TOKEN is not set, validation should be skipped."""
        import asyncio
        from app.core.security import verify_twilio_signature

        mock_settings.TWILIO_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.TWILIO_AUTH_TOKEN = None
        mock_request = MagicMock()

        result = asyncio.get_event_loop().run_until_complete(
            verify_twilio_signature(mock_request)
        )
        assert result is None

    @patch("app.core.security.settings")
    def test_rejects_missing_signature(self, mock_settings):
        """Requests without X-Twilio-Signature should be rejected."""
        import asyncio
        from app.core.security import verify_twilio_signature

        mock_settings.TWILIO_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.TWILIO_AUTH_TOKEN = "test_auth_token"
        mock_request = MagicMock()
        mock_request.headers = {}

        with pytest.raises(HTTPException) as exc_info:
            asyncio.get_event_loop().run_until_complete(
                verify_twilio_signature(mock_request)
            )
        assert exc_info.value.status_code == 403
        assert "Missing" in exc_info.value.detail

    @patch("app.core.security.settings")
    def test_rejects_forged_signature(self, mock_settings):
        """Requests with an invalid X-Twilio-Signature should be rejected."""
        import asyncio
        from app.core.security import verify_twilio_signature

        mock_settings.TWILIO_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.TWILIO_AUTH_TOKEN = "test_auth_token"
        mock_settings.TWILIO_WEBHOOK_BASE_URL = "https://api.clarionlabs.ai"

        mock_request = MagicMock()
        mock_request.headers = {"X-Twilio-Signature": "forged_signature_value"}
        mock_request.url.path = "/auto-dialer/webhook/answered"
        mock_request.url.query = ""
        mock_request.method = "POST"

        # Mock form() to return empty dict
        async def mock_form():
            return {}
        mock_request.form = mock_form

        with pytest.raises(HTTPException) as exc_info:
            asyncio.get_event_loop().run_until_complete(
                verify_twilio_signature(mock_request)
            )
        assert exc_info.value.status_code == 403
        assert "Invalid" in exc_info.value.detail

    @patch("app.core.security.settings")
    def test_accepts_valid_signature(self, mock_settings):
        """Requests with a valid Twilio signature should be accepted."""
        import asyncio
        from twilio.request_validator import RequestValidator
        from app.core.security import verify_twilio_signature

        auth_token = "test_auth_token_12345"
        mock_settings.TWILIO_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.TWILIO_AUTH_TOKEN = auth_token
        mock_settings.TWILIO_WEBHOOK_BASE_URL = "https://api.clarionlabs.ai"

        # Generate a real valid signature
        validator = RequestValidator(auth_token)
        url = "https://api.clarionlabs.ai/auto-dialer/webhook/status"
        params = {"CallSid": "CA123", "CallStatus": "completed"}
        valid_sig = validator.compute_signature(url, params)

        mock_request = MagicMock()
        mock_request.headers = {"X-Twilio-Signature": valid_sig}
        mock_request.url.path = "/auto-dialer/webhook/status"
        mock_request.url.query = ""
        mock_request.method = "POST"

        async def mock_form():
            return params
        mock_request.form = mock_form

        # Should not raise
        result = asyncio.get_event_loop().run_until_complete(
            verify_twilio_signature(mock_request)
        )
        assert result is None


# =============================================================================
# CTM Webhook Authentication Tests
# =============================================================================

class TestCTMWebhookAuth:
    """Test CTM webhook authentication."""

    @patch("app.core.security.settings")
    def test_skips_when_validation_disabled(self, mock_settings):
        """When CTM_WEBHOOK_VALIDATION_ENABLED is false, validation should be skipped."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = False

        result = asyncio.get_event_loop().run_until_complete(
            verify_ctm_webhook(secret=None, webhook_secret=None, x_api_key=None)
        )
        assert result == "validation-disabled"

    @patch("app.core.security.settings")
    def test_skips_when_no_secret_configured(self, mock_settings):
        """When CTM_WEBHOOK_SECRET is not set, validation should be skipped."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = None

        result = asyncio.get_event_loop().run_until_complete(
            verify_ctm_webhook(secret=None, webhook_secret=None, x_api_key=None)
        )
        assert result == "dev-mode-no-secret"

    @patch("app.core.security.settings")
    def test_rejects_no_auth(self, mock_settings):
        """Requests with no authentication should be rejected."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = "test_ctm_secret"
        mock_settings.API_KEY = "test_api_key"

        with pytest.raises(HTTPException) as exc_info:
            asyncio.get_event_loop().run_until_complete(
                verify_ctm_webhook(secret=None, webhook_secret=None, x_api_key=None)
            )
        assert exc_info.value.status_code == 403

    @patch("app.core.security.settings")
    def test_accepts_query_param_secret(self, mock_settings):
        """Requests with valid ?secret= query param should be accepted."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = "test_ctm_secret"

        result = asyncio.get_event_loop().run_until_complete(
            verify_ctm_webhook(secret="test_ctm_secret", webhook_secret=None, x_api_key=None)
        )
        assert result == "test_ctm_secret"

    @patch("app.core.security.settings")
    def test_accepts_header_secret(self, mock_settings):
        """Requests with valid X-CTM-Webhook-Secret header should be accepted."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = "test_ctm_secret"

        result = asyncio.get_event_loop().run_until_complete(
            verify_ctm_webhook(secret=None, webhook_secret="test_ctm_secret", x_api_key=None)
        )
        assert result == "test_ctm_secret"

    @patch("app.core.security.settings")
    def test_accepts_api_key_fallback(self, mock_settings):
        """Requests with valid X-API-Key should be accepted as fallback."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = "test_ctm_secret"
        mock_settings.API_KEY = "test_api_key"

        result = asyncio.get_event_loop().run_until_complete(
            verify_ctm_webhook(secret=None, webhook_secret=None, x_api_key="test_api_key")
        )
        assert result == "test_api_key"

    @patch("app.core.security.settings")
    def test_rejects_wrong_secret(self, mock_settings):
        """Requests with wrong secret should be rejected."""
        import asyncio
        from app.core.security import verify_ctm_webhook

        mock_settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
        mock_settings.CTM_WEBHOOK_SECRET = "correct_secret"
        mock_settings.API_KEY = "test_api_key"

        with pytest.raises(HTTPException) as exc_info:
            asyncio.get_event_loop().run_until_complete(
                verify_ctm_webhook(secret="wrong_secret", webhook_secret=None, x_api_key=None)
            )
        assert exc_info.value.status_code == 403
