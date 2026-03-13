"""
Tests for task 86e03kyt7 — Health check error categorization.

Verifies that GET /llm/health now distinguishes between:
  - Transient slowdowns  → status="degraded"  (timeout, rate_limited)
  - Real outages         → status="unhealthy" (auth_error, connection_error)
  - Success              → status="healthy"

Covers:
  A. validate_connection() unit tests — each Anthropic exception type
  B. health_check() route tests — end-to-end status + error_category + claude_api_connected
  C. Regression: existing healthy / degraded behavior unchanged
"""

import asyncio
import pytest
from unittest.mock import MagicMock, AsyncMock, patch

import anthropic
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.llm_api import router as llm_router
from app.core.security import get_current_active_user
from app.core.tenant import get_tenant_context
from app.db.session import get_db


# ---------------------------------------------------------------------------
# Shared test app (health check has no auth, so minimal setup needed)
# ---------------------------------------------------------------------------

def _build_client():
    app = FastAPI()
    app.include_router(llm_router, prefix="/api/v1")
    return TestClient(app)


# ---------------------------------------------------------------------------
# A. validate_connection() unit tests
#    Tests the async method in isolation — no HTTP layer involved.
# ---------------------------------------------------------------------------

class TestValidateConnection:
    """Unit tests for ClaudeService.validate_connection()."""

    @pytest.fixture
    def service(self):
        """
        Return a ClaudeService with a mocked sync client.
        Bypasses the singleton __new__ by using object.__new__ directly,
        so tests are isolated and don't need env vars.
        """
        from app.llm.llm_service import ClaudeService
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock()
        svc = object.__new__(ClaudeService)
        svc.client = mock_client
        svc.model = "claude-test"
        svc.max_tokens = 10
        svc.api_key = "test"
        return svc, mock_client

    def _run(self, coro):
        """Run a coroutine synchronously (pytest-asyncio not required)."""
        return asyncio.run(coro)

    def test_success_returns_healthy(self, service):
        svc, mock_client = service
        mock_client.messages.create.return_value = MagicMock()

        result = self._run(svc.validate_connection())

        assert result["status"] == "healthy"
        assert result["error_category"] is None

    def test_timeout_returns_degraded(self, service):
        svc, mock_client = service
        mock_client.messages.create.side_effect = anthropic.APITimeoutError(
            request=MagicMock()
        )

        result = self._run(svc.validate_connection())

        assert result["status"] == "degraded"
        assert result["error_category"] == "timeout"

    def test_rate_limit_returns_degraded(self, service):
        svc, mock_client = service
        mock_client.messages.create.side_effect = anthropic.RateLimitError(
            message="rate limited", response=MagicMock(), body={}
        )

        result = self._run(svc.validate_connection())

        assert result["status"] == "degraded"
        assert result["error_category"] == "rate_limited"

    def test_auth_error_returns_unhealthy(self, service):
        svc, mock_client = service
        mock_client.messages.create.side_effect = anthropic.AuthenticationError(
            message="invalid api key", response=MagicMock(), body={}
        )

        result = self._run(svc.validate_connection())

        assert result["status"] == "unhealthy"
        assert result["error_category"] == "auth_error"

    def test_connection_error_returns_unhealthy(self, service):
        svc, mock_client = service
        mock_client.messages.create.side_effect = anthropic.APIConnectionError(
            request=MagicMock()
        )

        result = self._run(svc.validate_connection())

        assert result["status"] == "unhealthy"
        assert result["error_category"] == "connection_error"

    def test_timeout_not_swallowed_by_connection_error(self, service):
        """
        Regression: APITimeoutError IS a subclass of APIConnectionError.
        Must be caught as 'timeout' (degraded), not 'connection_error' (unhealthy).
        """
        svc, mock_client = service
        mock_client.messages.create.side_effect = anthropic.APITimeoutError(
            request=MagicMock()
        )

        result = self._run(svc.validate_connection())

        # Must be degraded, NOT unhealthy
        assert result["status"] == "degraded"
        assert result["error_category"] == "timeout"

    def test_unexpected_exception_returns_unhealthy_unknown(self, service):
        svc, mock_client = service
        mock_client.messages.create.side_effect = RuntimeError("unexpected")

        result = self._run(svc.validate_connection())

        assert result["status"] == "unhealthy"
        assert result["error_category"] == "unknown"


# ---------------------------------------------------------------------------
# B. health_check() route tests
#    Tests the full HTTP response — status, error_category, claude_api_connected.
# ---------------------------------------------------------------------------

class TestHealthCheckRoute:
    """End-to-end tests for GET /api/v1/llm/health."""

    def _get(self, validate_return: dict) -> dict:
        """
        Patch ClaudeService so validate_connection returns the given dict,
        then call GET /llm/health and return the JSON response.
        """
        with patch("app.routes.llm_api.ClaudeService") as MockClaude:
            instance = MockClaude.return_value
            instance.validate_connection = AsyncMock(return_value=validate_return)
            instance.model = "claude-test"

            client = _build_client()
            resp = client.get("/api/v1/llm/health")
            assert resp.status_code == 200
            return resp.json()

    # --- healthy ---

    def test_healthy_status_and_connected(self):
        data = self._get({"status": "healthy", "error_category": None})
        assert data["status"] == "healthy"
        assert data["claude_api_connected"] is True
        assert data["error_category"] is None

    def test_healthy_includes_model(self):
        data = self._get({"status": "healthy", "error_category": None})
        assert data["model"] == "claude-test"

    def test_healthy_includes_timestamp(self):
        data = self._get({"status": "healthy", "error_category": None})
        assert "timestamp" in data

    # --- degraded (transient) ---

    def test_timeout_yields_degraded_not_connected(self):
        data = self._get({"status": "degraded", "error_category": "timeout"})
        assert data["status"] == "degraded"
        assert data["claude_api_connected"] is False
        assert data["error_category"] == "timeout"

    def test_rate_limited_yields_degraded_not_connected(self):
        data = self._get({"status": "degraded", "error_category": "rate_limited"})
        assert data["status"] == "degraded"
        assert data["claude_api_connected"] is False
        assert data["error_category"] == "rate_limited"

    # --- unhealthy (real outage) ---

    def test_auth_error_yields_unhealthy_not_connected(self):
        data = self._get({"status": "unhealthy", "error_category": "auth_error"})
        assert data["status"] == "unhealthy"
        assert data["claude_api_connected"] is False
        assert data["error_category"] == "auth_error"

    def test_connection_error_yields_unhealthy_not_connected(self):
        data = self._get({"status": "unhealthy", "error_category": "connection_error"})
        assert data["status"] == "unhealthy"
        assert data["claude_api_connected"] is False
        assert data["error_category"] == "connection_error"

    # --- service init failure (ClaudeService() itself raises) ---

    def test_service_init_failure_yields_unhealthy_unknown(self):
        with patch("app.routes.llm_api.ClaudeService") as MockClaude:
            MockClaude.side_effect = ValueError("ANTHROPIC_API_KEY must be set")

            client = _build_client()
            resp = client.get("/api/v1/llm/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "unhealthy"
            assert data["claude_api_connected"] is False
            assert data["model"] == "unknown"
            assert data["error_category"] == "unknown"

    # --- claude_api_connected is derived correctly ---

    def test_only_healthy_sets_connected_true(self):
        """claude_api_connected must be True only for status=healthy."""
        for status, category in [
            ("degraded", "timeout"),
            ("degraded", "rate_limited"),
            ("unhealthy", "auth_error"),
            ("unhealthy", "connection_error"),
            ("unhealthy", "unknown"),
        ]:
            data = self._get({"status": status, "error_category": category})
            assert data["claude_api_connected"] is False, (
                f"Expected claude_api_connected=False for status={status!r}"
            )
