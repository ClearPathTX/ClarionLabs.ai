"""
Tests for task 86e03kv52 — POST /insights/smart missing response_model.

Verifies that the endpoint now:
  1. Declares response_model=GoogleSmartInsightResponse on the route
  2. Returns schema-conforming JSON for normal insight responses
  3. Returns schema-conforming JSON for clarification responses
  4. Strips internal-only keys (e.g. 'error') that are not in the schema
  5. Strips internal ParsedQuery fields not present in ParsedQueryResponse
  6. Always includes a timestamp
  7. Still enforces the media_generator role block (regression)
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-insights-smart-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.llm_api import router as llm_router
from app.core.security import get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.llm.schemas import GoogleSmartInsightResponse
from app.services.llm_quota_service import check_llm_quota

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_ID = "org-test-0000-0000-000000000099"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_user(role: str = "admin") -> MagicMock:
    user = MagicMock()
    user.id = 1
    user.role = role
    user.user_type = "saas"
    user.timezone = "America/New_York"
    return user


def _build_app(role: str = "admin") -> FastAPI:
    """Minimal FastAPI app with all deps overridden."""
    app = FastAPI()
    app.include_router(llm_router, prefix="/api/v1")

    user = _mock_user(role=role)
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
        organization=MagicMock(id=ORG_ID, subscription_tier="pro"),
        membership=MagicMock(),
        user=user,
        org_id=ORG_ID,
        is_platform_admin=False,
    )
    app.dependency_overrides[check_llm_quota] = lambda: None
    return app


def _post(mock_return: dict, role: str = "admin") -> tuple:
    """
    POST /api/v1/llm/insights/smart with a controlled generator return value.
    Returns (status_code, response_json).
    """
    with (
        patch("app.services.rate_limit_service.RateLimiter.check_rate_limit", return_value=(True, 1, 60)),
        patch("app.routes.llm_api.InsightsGenerator") as MockGen,
    ):
        instance = MockGen.return_value
        instance.generate_google_insight_smart = AsyncMock(return_value=mock_return)

        client = TestClient(_build_app(role=role))
        resp = client.post(
            "/api/v1/llm/insights/smart",
            json={"message": "How are my campaigns doing?"},
        )
        return resp.status_code, resp.json()


# ---------------------------------------------------------------------------
# Test class
# ---------------------------------------------------------------------------

class TestInsightsSmartResponseModel:
    """Task 86e03kv52 — response_model enforcement on POST /insights/smart."""

    # ------------------------------------------------------------------
    # 1. Static route registration check
    # ------------------------------------------------------------------

    def test_route_has_response_model_declared(self):
        """
        Regression test for the bug itself: the route decorator must declare
        response_model=GoogleSmartInsightResponse.
        """
        from fastapi.routing import APIRoute

        app = FastAPI()
        app.include_router(llm_router, prefix="/api/v1")

        smart_route = next(
            (
                r for r in app.routes
                if isinstance(r, APIRoute)
                and r.path == "/api/v1/llm/insights/smart"
                and "POST" in r.methods
            ),
            None,
        )

        assert smart_route is not None, "Route /api/v1/llm/insights/smart POST not found"
        assert smart_route.response_model is not None, (
            "response_model not declared on /insights/smart — "
            "this is the bug from task 86e03kv52"
        )
        assert smart_route.response_model is GoogleSmartInsightResponse, (
            f"Expected response_model=GoogleSmartInsightResponse, "
            f"got {smart_route.response_model}"
        )

    # ------------------------------------------------------------------
    # 2. Normal insight response
    # ------------------------------------------------------------------

    def test_normal_insight_response_returns_200(self):
        status, _ = _post({
            "response": "Your campaigns spent $20,871 last month.",
            "needs_clarification": False,
            "clarification": None,
            "data_summary": {"total_cost": 20871.25, "conversions": 6},
            "parsed_query": None,
            "timestamp": "2026-03-12T10:00:00",
        })
        assert status == 200

    def test_normal_insight_response_has_required_fields(self):
        _, data = _post({
            "response": "Your campaigns spent $20,871 last month.",
            "needs_clarification": False,
            "clarification": None,
            "data_summary": {"total_cost": 20871.25, "conversions": 6},
            "parsed_query": None,
            "timestamp": "2026-03-12T10:00:00",
        })
        assert data["response"] == "Your campaigns spent $20,871 last month."
        assert data["needs_clarification"] is False
        assert data["clarification"] is None
        assert data["data_summary"]["total_cost"] == 20871.25
        assert "timestamp" in data

    def test_normal_insight_response_with_parsed_query(self):
        _, data = _post({
            "response": "Here are your insights.",
            "needs_clarification": False,
            "clarification": None,
            "data_summary": None,
            "parsed_query": {
                "raw_query": "How are my campaigns doing?",
                "facilities": ["Wellness Haven"],
                "account_ids": ["3362544966"],
                "metrics": ["performance"],
                "intent": "performance",
                "confidence": 0.95,
                "parse_method": "claude",
            },
            "timestamp": "2026-03-12T10:00:00",
        })
        pq = data["parsed_query"]
        assert pq is not None
        assert pq["raw_query"] == "How are my campaigns doing?"
        assert pq["facilities"] == ["Wellness Haven"]
        assert pq["confidence"] == 0.95

    # ------------------------------------------------------------------
    # 3. Clarification response
    # ------------------------------------------------------------------

    def test_clarification_response_shape(self):
        _, data = _post({
            "response": None,
            "needs_clarification": True,
            "clarification": {
                "type": "facility",
                "question": "Which facility would you like to analyze?",
                "options": [
                    {"value": "wellness_haven", "label": "Wellness Haven"},
                    {"value": "all", "label": "All campaigns"},
                ],
                "allow_custom": True,
                "partial_understanding": {
                    "raw_query": "How are campaigns doing?",
                    "facilities": [],
                    "account_ids": [],
                    "metrics": [],
                    "intent": "performance",
                    "confidence": 0.4,
                    "parse_method": "claude",
                },
            },
            "data_summary": None,
            "parsed_query": None,
            "timestamp": "2026-03-12T10:00:00",
        })
        assert data["needs_clarification"] is True
        assert data["response"] is None
        assert data["clarification"]["type"] == "facility"
        assert len(data["clarification"]["options"]) == 2

    # ------------------------------------------------------------------
    # 4. Extra key stripping
    # ------------------------------------------------------------------

    def test_extra_error_key_stripped_from_response(self):
        """
        The internal 'error' key (e.g. 'no_accounts_connected') is returned
        by some code paths but is NOT in GoogleSmartInsightResponse.
        FastAPI must strip it — it must not appear in the HTTP response.
        """
        _, data = _post({
            "response": "No Google Ads accounts are connected to your organization.",
            "needs_clarification": False,
            "error": "no_accounts_connected",   # internal — must be stripped
            "data_summary": None,
            "timestamp": "2026-03-12T10:00:00",
        })
        assert "error" not in data, (
            "'error' key leaked through response_model — "
            "Pydantic should strip extra fields"
        )
        assert data["response"].startswith("No Google Ads accounts")

    def test_parsed_query_internal_keys_stripped(self):
        """
        ParsedQuery.to_dict() includes keys not in ParsedQueryResponse
        (include_demographics, ambiguity, parse_log_id, etc.).
        These must be dropped by response_model validation.
        """
        _, data = _post({
            "response": "Here are your insights.",
            "needs_clarification": False,
            "clarification": None,
            "data_summary": None,
            "parsed_query": {
                "raw_query": "How are campaigns doing?",
                "facilities": ["Wellness Haven"],
                "account_ids": [],
                "metrics": [],
                "intent": "performance",
                "confidence": 0.9,
                "parse_method": "claude",
                # Internal fields from ParsedQuery.to_dict() — must be stripped:
                "include_demographics": False,
                "include_creatives": False,
                "include_ads": False,
                "ambiguity": None,
                "suggested_clarification": None,
                "suggested_options": [],
                "parse_log_id": "abc-123-def-456",
            },
            "timestamp": "2026-03-12T10:00:00",
        })
        pq = data["parsed_query"]
        assert pq is not None
        assert pq["raw_query"] == "How are campaigns doing?"
        # These must not leak out
        assert "include_demographics" not in pq
        assert "include_creatives" not in pq
        assert "include_ads" not in pq
        assert "ambiguity" not in pq
        assert "parse_log_id" not in pq
        assert "suggested_options" not in pq

    # ------------------------------------------------------------------
    # 5. Timestamp always present
    # ------------------------------------------------------------------

    def test_timestamp_always_present_in_response(self):
        _, data = _post({
            "response": "Some insight.",
            "needs_clarification": False,
            "data_summary": None,
            "timestamp": "2026-03-12T15:30:00",
        })
        assert "timestamp" in data
        assert data["timestamp"] is not None

    # ------------------------------------------------------------------
    # 6. Role enforcement (regression)
    # ------------------------------------------------------------------

    def test_media_generator_role_blocked_with_403(self):
        """
        media_generator users must still receive 403 — this logic
        runs before the generator is called, so response_model does not
        interfere with it.
        """
        with patch("app.services.rate_limit_service.RateLimiter.check_rate_limit", return_value=(True, 1, 60)):
            client = TestClient(_build_app(role="media_generator"))
            resp = client.post(
                "/api/v1/llm/insights/smart",
                json={"message": "How are my campaigns doing?"},
            )
        assert resp.status_code == 403
