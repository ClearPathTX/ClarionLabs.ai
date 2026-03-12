"""
Test Suite 4: Middleware (ActivityTrackingMiddleware)
Tests from activity.md Section 4.1-4.7
"""
import asyncio
import json
import time
from datetime import datetime
from unittest.mock import patch, MagicMock

import pytest
import fakeredis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.testclient import TestClient
from fastapi import FastAPI

from app.middleware.activity_tracking import (
    ActivityTrackingMiddleware,
    EXCLUDED_ENDPOINTS,
    RATE_LIMITS,
)


# ---------------------------------------------------------------------------
# Redis fixture (uses DB 3 for isolation)
# ---------------------------------------------------------------------------
ACTIVITY_QUEUE_KEY = "activity_queue"


@pytest.fixture
def redis_client():
    """Fake Redis for middleware tests (no external dependency)."""
    client = fakeredis.FakeRedis(decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()


@pytest.fixture(autouse=True)
def _patch_all_redis(redis_client):
    """Patch all module-level redis_clients used by the middleware."""
    with patch("app.services.activity_service.redis_client", redis_client), \
         patch("app.services.security_service.redis_client", redis_client), \
         patch("app.workers.activity_tasks.redis_client", redis_client):
        yield


# ---------------------------------------------------------------------------
# Fake Auth Middleware (sets request.state.user_id from header)
# ---------------------------------------------------------------------------
class FakeAuthMiddleware(BaseHTTPMiddleware):
    """Sets request.state.user_id from X-Test-User-Id header."""

    async def dispatch(self, request, call_next):
        user_id = request.headers.get("x-test-user-id")
        if user_id:
            request.state.user_id = int(user_id)
        return await call_next(request)


# ---------------------------------------------------------------------------
# Test app factory
# ---------------------------------------------------------------------------
def create_test_app():
    """Build a minimal FastAPI app with test routes and middleware."""
    app = FastAPI()

    # Add middleware (order matters: last added = outermost = runs first)
    app.add_middleware(ActivityTrackingMiddleware)  # Inner
    app.add_middleware(FakeAuthMiddleware)          # Outer (runs first)

    # Excluded endpoints
    @app.get("/")
    async def root():
        return {"status": "ok"}

    @app.get("/health")
    async def health():
        return {"status": "healthy"}

    @app.get("/docs")
    async def docs_page():
        return {"status": "docs"}

    @app.get("/docs/something")
    async def docs_sub():
        return {"status": "docs_sub"}

    @app.get("/redoc")
    async def redoc_page():
        return {"status": "redoc"}

    @app.get("/openapi.json")
    async def openapi_json():
        return {"status": "openapi"}

    @app.get("/favicon.ico")
    async def favicon():
        return {"status": "favicon"}

    @app.get("/static/file.js")
    async def static_file():
        return {"status": "static"}

    # API and auth endpoints
    @app.get("/api/v1/test")
    async def api_test():
        return {"status": "ok"}

    @app.post("/api/v1/test")
    async def api_test_post():
        return {"status": "ok"}

    @app.post("/auth/login")
    async def auth_login():
        return {"status": "ok"}

    @app.post("/auth/register")
    async def auth_register():
        return {"status": "ok"}

    @app.post("/auth/forgot-password")
    async def auth_forgot_password():
        return {"status": "ok"}

    @app.post("/auto-dialer/webhook/status")
    async def webhook_status():
        return {"status": "ok"}

    @app.get("/some-other-path")
    async def other_path():
        return {"status": "ok"}

    # Resource endpoints for extraction tests
    @app.get("/conversations/{conv_id}")
    async def get_conversation(conv_id: str):
        return {"id": conv_id}

    @app.get("/conversations")
    async def list_conversations():
        return {"items": []}

    @app.get("/crm/leads/{lead_id}")
    async def get_lead(lead_id: str):
        return {"id": lead_id}

    @app.get("/campaigns/{campaign_id}/details")
    async def get_campaign(campaign_id: str):
        return {"id": campaign_id}

    @app.get("/tasks/{task_id}")
    async def get_task(task_id: str):
        return {"id": task_id}

    @app.get("/websites/{website_id}")
    async def get_website(website_id: str):
        return {"id": website_id}

    @app.get("/recommendations/{rec_id}")
    async def get_recommendation(rec_id: str):
        return {"id": rec_id}

    # Slow endpoint for response time test
    @app.get("/api/v1/slow")
    async def slow():
        await asyncio.sleep(0.1)
        return {"status": "ok"}

    return app


@pytest.fixture
def test_app():
    return create_test_app()


@pytest.fixture
def client(test_app):
    with TestClient(test_app) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_queued_activities(rc):
    """Get all activities from the Redis queue without removing them."""
    items = []
    length = rc.llen(ACTIVITY_QUEUE_KEY)
    for i in range(length):
        data = rc.lindex(ACTIVITY_QUEUE_KEY, i)
        if data:
            items.append(json.loads(data))
    return items


def pop_queued_activities(rc):
    """Pop all activities from the Redis queue."""
    items = []
    while True:
        data = rc.rpop(ACTIVITY_QUEUE_KEY)
        if not data:
            break
        items.append(json.loads(data))
    return items


def get_queue_length(rc):
    """Get the length of the activity queue."""
    return rc.llen(ACTIVITY_QUEUE_KEY)


# ===========================================================================
# 4.1 Endpoint Exclusion
# ===========================================================================
class TestEndpointExclusion:
    """Tests 4.1.1-4.1.9"""

    def test_4_1_1_root_excluded(self, client, redis_client):
        """Excluded endpoint '/' passes through without activity tracking."""
        resp = client.get("/")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_2_health_excluded(self, client, redis_client):
        """Excluded endpoint '/health' passes through untracked."""
        resp = client.get("/health")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_3_docs_excluded(self, client, redis_client):
        """Excluded endpoint '/docs' passes through untracked."""
        resp = client.get("/docs")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_4_redoc_excluded(self, client, redis_client):
        """Excluded endpoint '/redoc' passes through untracked."""
        resp = client.get("/redoc")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_5_openapi_excluded(self, client, redis_client):
        """Excluded endpoint '/openapi.json' passes through untracked."""
        resp = client.get("/openapi.json")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_6_favicon_excluded(self, client, redis_client):
        """Excluded endpoint '/favicon.ico' passes through untracked."""
        resp = client.get("/favicon.ico")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_7_docs_subpath_excluded(self, client, redis_client):
        """Paths starting with '/docs' are excluded."""
        resp = client.get("/docs/something")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_8_static_excluded(self, client, redis_client):
        """Paths starting with '/static' are excluded."""
        resp = client.get("/static/file.js")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 0

    def test_4_1_9_api_tracked(self, client, redis_client):
        """Non-excluded endpoint '/api/v1/test' IS tracked."""
        resp = client.get("/api/v1/test")
        assert resp.status_code == 200
        assert get_queue_length(redis_client) == 1
        activities = pop_queued_activities(redis_client)
        assert len(activities) == 1
        assert activities[0]["endpoint"] == "/api/v1/test"


# ===========================================================================
# 4.2 IP Extraction
# ===========================================================================
class TestIPExtraction:
    """Tests 4.2.1-4.2.5: Test _get_client_ip method directly."""

    def _make_middleware(self):
        return ActivityTrackingMiddleware(app=MagicMock())

    def _fake_request(self, headers=None, client_host=None):
        """Create a fake request object for direct method testing."""

        class FakeClient:
            def __init__(self, host):
                self.host = host

        class FakeRequest:
            def __init__(self, hdrs, cli):
                self.headers = hdrs or {}
                self.client = FakeClient(cli) if cli else None

        return FakeRequest(headers or {}, client_host)

    def test_4_2_1_x_forwarded_for(self):
        """Extracts IP from X-Forwarded-For header (first in chain)."""
        mw = self._make_middleware()
        request = self._fake_request(
            headers={"x-forwarded-for": "1.2.3.4, 5.6.7.8"}
        )
        assert mw._get_client_ip(request) == "1.2.3.4"

    def test_4_2_2_x_real_ip(self):
        """Extracts IP from X-Real-IP header when no X-Forwarded-For."""
        mw = self._make_middleware()
        request = self._fake_request(headers={"x-real-ip": "1.2.3.4"})
        assert mw._get_client_ip(request) == "1.2.3.4"

    def test_4_2_3_client_host_fallback(self):
        """Falls back to request.client.host."""
        mw = self._make_middleware()
        request = self._fake_request(client_host="10.0.0.1")
        assert mw._get_client_ip(request) == "10.0.0.1"

    def test_4_2_4_unknown_no_client(self):
        """Returns 'unknown' when no client info available."""
        mw = self._make_middleware()
        request = self._fake_request()
        assert mw._get_client_ip(request) == "unknown"

    def test_4_2_5_forwarded_for_priority(self):
        """X-Forwarded-For takes priority over X-Real-IP."""
        mw = self._make_middleware()
        request = self._fake_request(
            headers={
                "x-forwarded-for": "1.1.1.1",
                "x-real-ip": "2.2.2.2",
            },
            client_host="3.3.3.3",
        )
        assert mw._get_client_ip(request) == "1.1.1.1"


# ===========================================================================
# 4.3 IP Blocking Enforcement
# ===========================================================================
class TestIPBlockingEnforcement:
    """Tests 4.3.1-4.3.3"""

    def test_4_3_1_blocked_ip_returns_403_on_auth_endpoints(self, client):
        """Blocked IP receives 403 on auth endpoints (login, register, forgot-password)."""
        with patch(
            "app.middleware.activity_tracking.is_ip_blocked",
            return_value=(True, "too_many_failed_logins"),
        ):
            resp = client.post("/auth/login")
        assert resp.status_code == 403
        assert resp.json()["detail"] == "Access denied: too_many_failed_logins"

    def test_4_3_2_blocked_ip_passes_on_non_auth_endpoints(self, client):
        """Blocked IP is NOT blocked on non-auth endpoints (shared office tolerance)."""
        with patch(
            "app.middleware.activity_tracking.is_ip_blocked",
            return_value=(True, "too_many_failed_logins"),
        ):
            resp = client.get("/api/v1/test")
        # Should pass through — IP blocking only applies to auth endpoints
        assert resp.status_code == 200

    def test_4_3_3_blocked_ip_includes_reason(self, client):
        """Blocked IP rejection includes the reason string."""
        with patch(
            "app.middleware.activity_tracking.is_ip_blocked",
            return_value=(True, "custom_block_reason"),
        ):
            resp = client.post("/auth/login")
        assert resp.status_code == 403
        assert "custom_block_reason" in resp.json()["detail"]

    def test_4_3_4_non_blocked_ip_passes_auth(self, client):
        """Non-blocked IP passes through auth endpoints."""
        resp = client.get("/api/v1/test")
        assert resp.status_code == 200


# ===========================================================================
# 4.4 Rate Limiting Enforcement
# ===========================================================================
class TestRateLimitingEnforcement:
    """Tests 4.4.1-4.4.7"""

    def test_4_4_1_login_rate_limit(self, client):
        """Login rate limit: 5 per minute."""
        for i in range(5):
            resp = client.post("/auth/login")
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 6th should be rate limited
        resp = client.post("/auth/login")
        assert resp.status_code == 429
        body = resp.json()
        assert "Too many login attempts" in body["detail"]
        assert body["retry_after_seconds"] == 60
        assert resp.headers.get("Retry-After") == "60"

    def test_4_4_2_register_rate_limit(self, client):
        """Register rate limit: 3 per minute."""
        for i in range(3):
            resp = client.post("/auth/register")
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 4th should be rate limited
        resp = client.post("/auth/register")
        assert resp.status_code == 429
        body = resp.json()
        assert "Too many registration attempts" in body["detail"]
        assert body["retry_after_seconds"] == 60
        assert resp.headers.get("Retry-After") == "60"

    def test_4_4_3_authenticated_api_rate_limit(self, client):
        """Authenticated API rate limit: 100 per min."""
        headers = {"X-Test-User-Id": "1"}
        for i in range(100):
            resp = client.get("/api/v1/test", headers=headers)
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 101st should be rate limited
        resp = client.get("/api/v1/test", headers=headers)
        assert resp.status_code == 429
        body = resp.json()
        assert "Too many requests" in body["detail"]
        assert body["retry_after_seconds"] == 60

    def test_4_4_4_unauthenticated_api_rate_limit(self, client):
        """Unauthenticated API rate limit: 30 per min."""
        for i in range(30):
            resp = client.get("/api/v1/test")
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 31st should be rate limited
        resp = client.get("/api/v1/test")
        assert resp.status_code == 429

    def test_4_4_5_authenticated_user_based_identifier(self, client):
        """Authenticated uses user-based identifier (separate counters)."""
        # Send 100 requests as user 1 (hits limit)
        headers_u1 = {"X-Test-User-Id": "1"}
        for i in range(100):
            resp = client.get("/api/v1/test", headers=headers_u1)
            assert resp.status_code == 200

        # User 2 should still succeed (separate counter: user:2 vs user:1)
        headers_u2 = {"X-Test-User-Id": "2"}
        resp = client.get("/api/v1/test", headers=headers_u2)
        assert resp.status_code == 200

    def test_4_4_6_unauthenticated_ip_based_identifier(self, client):
        """Unauthenticated uses IP-based identifier (separate counters)."""
        # Send 30 requests from IP A
        for i in range(30):
            resp = client.get(
                "/api/v1/test",
                headers={"X-Forwarded-For": "10.0.0.1"},
            )
            assert resp.status_code == 200

        # IP B should still succeed
        resp = client.get(
            "/api/v1/test",
            headers={"X-Forwarded-For": "10.0.0.2"},
        )
        assert resp.status_code == 200

    def test_4_4_7_non_api_auth_not_rate_limited(self, client):
        """Non-API/auth endpoints are NOT rate limited."""
        for i in range(200):
            resp = client.get("/some-other-path")
            assert resp.status_code == 200, f"Request {i+1} should succeed"

    def test_4_4_8_forgot_password_rate_limit(self, client):
        """Forgot password rate limit: 3 per 15 min per email."""
        payload = json.dumps({"email": "test@example.com"})
        headers = {"Content-Type": "application/json"}

        for i in range(3):
            resp = client.post("/auth/forgot-password", content=payload, headers=headers)
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 4th should be rate limited
        resp = client.post("/auth/forgot-password", content=payload, headers=headers)
        assert resp.status_code == 429
        body = resp.json()
        assert "Too many password reset requests" in body["detail"]
        assert body["retry_after_seconds"] == 900
        assert resp.headers.get("Retry-After") == "900"

    def test_4_4_9_forgot_password_different_emails_separate_limits(self, client):
        """Different emails have separate forgot-password rate limits."""
        headers = {"Content-Type": "application/json"}

        # Exhaust limit for email A
        for i in range(3):
            resp = client.post(
                "/auth/forgot-password",
                content=json.dumps({"email": "a@example.com"}),
                headers=headers,
            )
            assert resp.status_code == 200

        # Email A should be rate limited
        resp = client.post(
            "/auth/forgot-password",
            content=json.dumps({"email": "a@example.com"}),
            headers=headers,
        )
        assert resp.status_code == 429

        # Email B should still work
        resp = client.post(
            "/auth/forgot-password",
            content=json.dumps({"email": "b@example.com"}),
            headers=headers,
        )
        assert resp.status_code == 200

    def test_4_4_10_webhook_rate_limit(self, client):
        """Webhook rate limit: 60 per minute per IP."""
        for i in range(60):
            resp = client.post("/auto-dialer/webhook/status")
            assert resp.status_code == 200, f"Request {i+1} should succeed"

        # 61st should be rate limited
        resp = client.post("/auto-dialer/webhook/status")
        assert resp.status_code == 429
        body = resp.json()
        assert "Too many webhook requests" in body["detail"]
        assert resp.headers.get("Retry-After") == "60"

    def test_4_4_11_retry_after_header_on_429(self, client):
        """All 429 responses include Retry-After HTTP header."""
        # Exhaust login rate limit
        for _ in range(5):
            client.post("/auth/login")

        resp = client.post("/auth/login")
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers


# ===========================================================================
# 4.5 Activity Queuing
# ===========================================================================
class TestActivityQueuing:
    """Tests 4.5.1-4.5.4"""

    def test_4_5_1_activity_data_queued(self, client, redis_client):
        """Activity data queued to Redis with all expected fields."""
        resp = client.get(
            "/api/v1/test",
            headers={
                "X-Test-User-Id": "42",
                "User-Agent": "TestBrowser/1.0",
            },
        )
        assert resp.status_code == 200

        activities = pop_queued_activities(redis_client)
        assert len(activities) == 1
        act = activities[0]
        assert act["user_id"] == 42
        assert act["endpoint"] == "/api/v1/test"
        assert act["method"] == "GET"
        assert act["status_code"] == 200
        assert "response_time_ms" in act
        assert isinstance(act["response_time_ms"], int)
        assert act["ip_address"] is not None
        assert act["user_agent"] == "TestBrowser/1.0"

    def test_4_5_2_response_time_calculated(self, client, redis_client):
        """Response time is calculated correctly (~100ms)."""
        resp = client.get("/api/v1/slow")
        assert resp.status_code == 200

        activities = pop_queued_activities(redis_client)
        assert len(activities) == 1
        # Should be approximately 100ms (allow generous range for CI)
        rt = activities[0]["response_time_ms"]
        assert 50 <= rt <= 1000, f"Response time {rt}ms not in expected range"

    def test_4_5_3_user_agent_truncated(self, client, redis_client):
        """User-Agent truncated to 500 chars."""
        long_ua = "A" * 600
        resp = client.get(
            "/api/v1/test",
            headers={"User-Agent": long_ua},
        )
        assert resp.status_code == 200

        activities = pop_queued_activities(redis_client)
        assert len(activities) == 1
        assert len(activities[0]["user_agent"]) == 500

    def test_4_5_4_queue_failure_doesnt_break_request(self, client):
        """Queue failure doesn't break the request."""
        with patch(
            "app.middleware.activity_tracking.queue_activity_for_batch_insert",
            side_effect=Exception("Redis down!"),
        ):
            resp = client.get("/api/v1/test")
        assert resp.status_code == 200


# ===========================================================================
# 4.6 Resource Extraction
# ===========================================================================
class TestResourceExtraction:
    """Tests 4.6.1-4.6.10: Test _extract_resource_info method directly."""

    def _mw(self):
        return ActivityTrackingMiddleware(app=MagicMock())

    def test_4_6_1_conversation_resource(self):
        """Extracts conversation resource."""
        rtype, rid = self._mw()._extract_resource_info("/conversations/123")
        assert rtype == "conversation"
        assert rid == "123"

    def test_4_6_2_lead_resource(self):
        """Extracts lead resource from /crm/leads/456."""
        rtype, rid = self._mw()._extract_resource_info("/crm/leads/456")
        assert rtype == "lead"
        assert rid == "456"

    def test_4_6_3_campaign_resource(self):
        """Extracts campaign resource from /campaigns/789/details."""
        rtype, rid = self._mw()._extract_resource_info("/campaigns/789/details")
        assert rtype == "campaign"
        assert rid == "789"

    def test_4_6_4_task_resource(self):
        """Extracts task resource."""
        rtype, rid = self._mw()._extract_resource_info("/tasks/101")
        assert rtype == "task"
        assert rid == "101"

    def test_4_6_5_website_resource(self):
        """Extracts website resource."""
        rtype, rid = self._mw()._extract_resource_info("/websites/202")
        assert rtype == "website"
        assert rid == "202"

    def test_4_6_6_recommendation_resource(self):
        """Extracts recommendation resource."""
        rtype, rid = self._mw()._extract_resource_info("/recommendations/303")
        assert rtype == "recommendation"
        assert rid == "303"

    def test_4_6_7_uuid_resource_id(self):
        """UUID resource IDs are accepted."""
        uuid = "550e8400-e29b-41d4-a716-446655440000"
        rtype, rid = self._mw()._extract_resource_info(f"/conversations/{uuid}")
        assert rtype == "conversation"
        assert rid == uuid

    def test_4_6_8_non_resource_path(self):
        """Non-resource path returns None."""
        rtype, rid = self._mw()._extract_resource_info("/auth/login")
        assert rtype is None
        assert rid is None

    def test_4_6_9_path_without_id(self):
        """Path without ID after resource keyword returns None."""
        rtype, rid = self._mw()._extract_resource_info("/conversations")
        assert rtype is None
        assert rid is None

    def test_4_6_10_non_numeric_non_uuid_id(self):
        """Non-numeric, non-UUID ID returns None."""
        rtype, rid = self._mw()._extract_resource_info("/conversations/abc")
        assert rtype is None
        assert rid is None


# ===========================================================================
# 4.7 Presence & Stats Updates
# ===========================================================================
class TestPresenceAndStats:
    """Tests 4.7.1-4.7.5"""

    def test_4_7_1_presence_updated_authenticated(self, client, redis_client):
        """Presence updated for authenticated users."""
        resp = client.get(
            "/api/v1/test",
            headers={"X-Test-User-Id": "1"},
        )
        assert resp.status_code == 200

        # Check presence key exists
        presence_data = redis_client.get("presence:1")
        assert presence_data is not None
        data = json.loads(presence_data)
        assert data["user_id"] == 1

    def test_4_7_2_presence_not_updated_unauthenticated(self, client, redis_client):
        """Presence NOT updated for unauthenticated requests."""
        resp = client.get("/api/v1/test")
        assert resp.status_code == 200

        # No presence keys should exist
        keys = redis_client.keys("presence:*")
        assert len(keys) == 0

    def test_4_7_3_daily_stats_incremented(self, client, redis_client):
        """Daily stats incremented on every tracked request."""
        today = datetime.utcnow().strftime("%Y-%m-%d")

        for _ in range(5):
            client.get("/api/v1/test")

        count = redis_client.get(f"stats:daily:{today}:requests")
        assert count is not None
        assert int(count) == 5

    def test_4_7_4_unique_user_tracked_authenticated(self, client, redis_client):
        """Unique user tracked for authenticated request."""
        today = datetime.utcnow().strftime("%Y-%m-%d")

        client.get("/api/v1/test", headers={"X-Test-User-Id": "1"})

        members = redis_client.smembers(f"stats:daily:{today}:unique_users")
        assert "1" in members

    def test_4_7_5_unique_user_not_tracked_unauthenticated(self, client, redis_client):
        """Unique user NOT tracked for unauthenticated request."""
        today = datetime.utcnow().strftime("%Y-%m-%d")

        client.get("/api/v1/test")

        count = redis_client.scard(f"stats:daily:{today}:unique_users")
        assert count == 0
