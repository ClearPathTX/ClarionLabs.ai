"""
Test: Dead Endpoint Cleanup (Task 86e03k73j)

Verifies that:
1. The 4 removed endpoints return 404 (not 200/422/403 as they previously would)
2. The 5 live endpoints are still registered and reachable (return non-404)
3. The route table matches exactly — no dead routes, all live routes present
4. Removed schemas are gone from app.llm.schemas
5. Kept schemas are still importable
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-dead-endpoint-cleanup-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.llm_api import router as llm_router


# ---------------------------------------------------------------------------
# Minimal app — no DB, no auth overrides needed.
# We only need to verify routing: does the path exist or not.
# Dead routes return 404 before any auth/DB logic runs.
# Live routes return 401/422 (auth missing) — anything except 404.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(llm_router, prefix="/api/v1")
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


# ---------------------------------------------------------------------------
# SECTION 1 — Dead endpoints must return 404
# ---------------------------------------------------------------------------
class TestDeadEndpointsReturn404:
    """Removed endpoints must no longer exist — any hit returns 404."""

    def test_insights_stream_is_gone(self, client):
        """POST /llm/insights/stream was removed — must be 404."""
        resp = client.post("/api/v1/llm/insights/stream", json={"message": "test"})
        assert resp.status_code == 404, (
            f"Expected 404 for removed /insights/stream, got {resp.status_code}"
        )

    def test_analyze_campaign_is_gone(self, client):
        """POST /llm/analyze/campaign was removed — must be 404."""
        resp = client.post("/api/v1/llm/analyze/campaign", json={"campaign_id": 1})
        assert resp.status_code == 404, (
            f"Expected 404 for removed /analyze/campaign, got {resp.status_code}"
        )

    def test_analyze_keywords_is_gone(self, client):
        """POST /llm/analyze/keywords was removed — must be 404."""
        resp = client.post("/api/v1/llm/analyze/keywords", json={})
        assert resp.status_code == 404, (
            f"Expected 404 for removed /analyze/keywords, got {resp.status_code}"
        )

    def test_compare_is_gone(self, client):
        """POST /llm/compare was removed — must be 404."""
        resp = client.post("/api/v1/llm/compare", json={"comparison_type": "time_period"})
        assert resp.status_code == 404, (
            f"Expected 404 for removed /compare, got {resp.status_code}"
        )


# ---------------------------------------------------------------------------
# SECTION 2 — Live endpoints must still be reachable (non-404)
# ---------------------------------------------------------------------------
class TestLiveEndpointsStillExist:
    """
    Active endpoints must still be registered.
    Without auth they return 401/422 — anything except 404 confirms
    the route exists and our cleanup didn't accidentally nuke a live endpoint.
    """

    def test_health_endpoint_alive(self, client):
        """GET /llm/health — no auth needed, should return 200."""
        resp = client.get("/api/v1/llm/health")
        assert resp.status_code != 404, "GET /llm/health should still exist"

    def test_insights_endpoint_alive(self, client):
        """POST /llm/insights — still registered (returns 401/422, not 404)."""
        resp = client.post("/api/v1/llm/insights", json={"message": "test"})
        assert resp.status_code != 404, "POST /llm/insights should still exist"

    def test_insights_smart_endpoint_alive(self, client):
        """POST /llm/insights/smart — still registered."""
        resp = client.post("/api/v1/llm/insights/smart", json={"message": "test"})
        assert resp.status_code != 404, "POST /llm/insights/smart should still exist"

    def test_insights_smart_stream_endpoint_alive(self, client):
        """POST /llm/insights/smart/stream — still registered."""
        resp = client.post("/api/v1/llm/insights/smart/stream", json={"message": "test"})
        assert resp.status_code != 404, "POST /llm/insights/smart/stream should still exist"

    def test_chat_endpoint_alive(self, client):
        """POST /llm/chat — still registered."""
        resp = client.post("/api/v1/llm/chat", params={"message": "test"})
        assert resp.status_code != 404, "POST /llm/chat should still exist"

    def test_chat_stream_endpoint_alive(self, client):
        """POST /llm/chat/stream — still registered."""
        resp = client.post("/api/v1/llm/chat/stream", params={"message": "test"})
        assert resp.status_code != 404, "POST /llm/chat/stream should still exist"


# ---------------------------------------------------------------------------
# SECTION 3 — Route table integrity check
# ---------------------------------------------------------------------------
class TestRouteTableIntegrity:
    """The router's route table must have exactly the right paths."""

    EXPECTED_LIVE = {
        "/llm/health",
        "/llm/insights",
        "/llm/insights/smart",
        "/llm/insights/smart/stream",
        "/llm/chat",
        "/llm/chat/stream",
    }

    MUST_BE_ABSENT = {
        "/llm/insights/stream",
        "/llm/analyze/campaign",
        "/llm/analyze/keywords",
        "/llm/compare",
    }

    def _get_paths(self):
        return {r.path for r in llm_router.routes}

    def test_all_live_routes_registered(self):
        paths = self._get_paths()
        for path in self.EXPECTED_LIVE:
            assert path in paths, f"Live route {path} is missing from router"

    def test_no_dead_routes_registered(self):
        paths = self._get_paths()
        for path in self.MUST_BE_ABSENT:
            assert path not in paths, f"Dead route {path} is still registered"


# ---------------------------------------------------------------------------
# SECTION 4 — Schema cleanup verification
# ---------------------------------------------------------------------------
class TestSchemaCleanup:
    """Removed schemas must be gone; kept schemas must still import."""

    def test_stream_insight_request_removed(self):
        """StreamInsightRequest was tied to /insights/stream — must be gone."""
        try:
            from app.llm.schemas import StreamInsightRequest  # noqa: F401
            pytest.fail("StreamInsightRequest should have been removed from schemas.py")
        except ImportError:
            pass  # expected

    def test_campaign_analysis_request_removed(self):
        """CampaignAnalysisRequest was tied to /analyze/campaign — must be gone."""
        try:
            from app.llm.schemas import CampaignAnalysisRequest  # noqa: F401
            pytest.fail("CampaignAnalysisRequest should have been removed from schemas.py")
        except ImportError:
            pass  # expected

    def test_keyword_analysis_request_removed(self):
        """KeywordAnalysisRequest was tied to /analyze/keywords — must be gone."""
        try:
            from app.llm.schemas import KeywordAnalysisRequest  # noqa: F401
            pytest.fail("KeywordAnalysisRequest should have been removed from schemas.py")
        except ImportError:
            pass  # expected

    def test_comparison_request_removed(self):
        """ComparisonRequest was tied to /compare — must be gone."""
        try:
            from app.llm.schemas import ComparisonRequest  # noqa: F401
            pytest.fail("ComparisonRequest should have been removed from schemas.py")
        except ImportError:
            pass  # expected

    def test_insight_request_still_present(self):
        """/llm/insights still uses InsightRequest — must remain."""
        from app.llm.schemas import InsightRequest  # noqa: F401

    def test_insight_response_still_present(self):
        """/llm/insights still uses InsightResponse — must remain."""
        from app.llm.schemas import InsightResponse  # noqa: F401

    def test_smart_schemas_still_present(self):
        """Smart query parser schemas must remain intact."""
        from app.llm.schemas import (  # noqa: F401
            GoogleSmartInsightRequest,
            GoogleSmartInsightResponse,
        )
