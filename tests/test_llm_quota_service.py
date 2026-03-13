"""
Tests for LLMQuotaService — per-user daily query + monthly token quota enforcement.

Covers:
- check_quota: passes under limit, raises 429 at daily limit, raises 429 at monthly token limit
- check_quota: skips for unlimited (internal) tier
- check_quota: fails open when Redis is unavailable
- increment_query / increment_tokens: counters increment correctly
- get_status: returns correct used/limit/remaining values
- GET /llm/quota HTTP endpoint: wired correctly via FastAPI dependency
"""
import pytest
import fakeredis
from unittest.mock import patch, MagicMock

from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from app.services.llm_quota_service import LLMQuotaService, check_llm_quota
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.llm_api import router as llm_router


# =============================================================================
# Helpers
# =============================================================================

FREE_LIMITS = {"daily_queries": 100, "monthly_tokens": 500_000}
PRO_LIMITS = {"daily_queries": 1000, "monthly_tokens": 5_000_000}
INTERNAL_LIMITS = {"daily_queries": None, "monthly_tokens": None}

USER_ID = 42
ORG_ID = "org-test-0001"


def _fake_redis():
    client = fakeredis.FakeRedis(decode_responses=True)
    client.flushdb()
    return client


# =============================================================================
# Unit tests — LLMQuotaService static methods (no HTTP layer)
# =============================================================================

class TestCheckQuota:

    def test_passes_when_under_daily_limit(self):
        client = _fake_redis()
        # Set counter to limit - 1
        key = LLMQuotaService._daily_query_key(USER_ID)
        client.set(key, FREE_LIMITS["daily_queries"] - 1)

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            # Should not raise
            LLMQuotaService.check_quota(USER_ID, "free")

    def test_raises_429_at_daily_limit(self):
        from fastapi import HTTPException
        client = _fake_redis()
        key = LLMQuotaService._daily_query_key(USER_ID)
        client.set(key, FREE_LIMITS["daily_queries"])  # exactly at limit

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            with pytest.raises(HTTPException) as exc_info:
                LLMQuotaService.check_quota(USER_ID, "free")

        assert exc_info.value.status_code == 429
        assert exc_info.value.detail["error"] == "Daily LLM query quota exceeded"
        assert exc_info.value.detail["limit"] == FREE_LIMITS["daily_queries"]

    def test_raises_429_at_monthly_token_limit(self):
        from fastapi import HTTPException
        client = _fake_redis()
        # Daily queries under limit
        daily_key = LLMQuotaService._daily_query_key(USER_ID)
        client.set(daily_key, 0)
        # Monthly tokens at limit
        token_key = LLMQuotaService._monthly_token_key(USER_ID)
        client.set(token_key, FREE_LIMITS["monthly_tokens"])

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            with pytest.raises(HTTPException) as exc_info:
                LLMQuotaService.check_quota(USER_ID, "free")

        assert exc_info.value.status_code == 429
        assert exc_info.value.detail["error"] == "Monthly token quota exceeded"

    def test_internal_tier_skips_all_checks(self):
        """Internal tier (unlimited) should never hit Redis at all."""
        client = _fake_redis()
        # Fill both counters beyond any reasonable limit
        daily_key = LLMQuotaService._daily_query_key(USER_ID)
        token_key = LLMQuotaService._monthly_token_key(USER_ID)
        client.set(daily_key, 999_999)
        client.set(token_key, 999_999_999)

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            # Should not raise despite huge counters
            LLMQuotaService.check_quota(USER_ID, "internal")

    def test_fails_open_when_redis_unavailable(self):
        """If Redis is down, request should be allowed through."""
        with patch("app.services.llm_quota_service.get_redis_client", return_value=None), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            # Should not raise
            LLMQuotaService.check_quota(USER_ID, "free")

    def test_fails_open_on_redis_exception(self):
        """If Redis raises an unexpected error, request is allowed through."""
        bad_client = MagicMock()
        bad_client.get.side_effect = RuntimeError("connection reset")

        with patch("app.services.llm_quota_service.get_redis_client", return_value=bad_client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            LLMQuotaService.check_quota(USER_ID, "free")  # must not raise


class TestIncrementQuery:

    def test_increments_counter(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client):
            LLMQuotaService.increment_query(USER_ID)
            LLMQuotaService.increment_query(USER_ID)

        key = LLMQuotaService._daily_query_key(USER_ID)
        assert int(client.get(key)) == 2

    def test_sets_ttl_on_first_increment(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client):
            LLMQuotaService.increment_query(USER_ID)

        key = LLMQuotaService._daily_query_key(USER_ID)
        ttl = client.ttl(key)
        assert ttl > 0, "TTL should be set after first increment"
        assert ttl <= 90_000

    def test_noop_when_redis_unavailable(self):
        with patch("app.services.llm_quota_service.get_redis_client", return_value=None):
            LLMQuotaService.increment_query(USER_ID)  # must not raise


class TestIncrementTokens:

    def test_increments_by_token_count(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client):
            LLMQuotaService.increment_tokens(USER_ID, 1000)
            LLMQuotaService.increment_tokens(USER_ID, 500)

        key = LLMQuotaService._monthly_token_key(USER_ID)
        assert int(client.get(key)) == 1500

    def test_sets_ttl_on_first_increment(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client):
            LLMQuotaService.increment_tokens(USER_ID, 100)

        key = LLMQuotaService._monthly_token_key(USER_ID)
        ttl = client.ttl(key)
        assert ttl > 0
        assert ttl <= 32 * 86_400

    def test_skips_zero_or_negative_tokens(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client):
            LLMQuotaService.increment_tokens(USER_ID, 0)
            LLMQuotaService.increment_tokens(USER_ID, -5)

        key = LLMQuotaService._monthly_token_key(USER_ID)
        assert client.get(key) is None  # nothing written

    def test_noop_when_redis_unavailable(self):
        with patch("app.services.llm_quota_service.get_redis_client", return_value=None):
            LLMQuotaService.increment_tokens(USER_ID, 500)  # must not raise


class TestGetStatus:

    def test_returns_correct_used_and_remaining(self):
        client = _fake_redis()
        daily_key = LLMQuotaService._daily_query_key(USER_ID)
        token_key = LLMQuotaService._monthly_token_key(USER_ID)
        client.set(daily_key, 10)
        client.set(token_key, 50_000)

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            status = LLMQuotaService.get_status(USER_ID, "free")

        assert status["tier"] == "free"
        assert status["daily_queries"]["used"] == 10
        assert status["daily_queries"]["limit"] == FREE_LIMITS["daily_queries"]
        assert status["daily_queries"]["remaining"] == FREE_LIMITS["daily_queries"] - 10
        assert status["monthly_tokens"]["used"] == 50_000
        assert status["monthly_tokens"]["remaining"] == FREE_LIMITS["monthly_tokens"] - 50_000

    def test_remaining_never_negative(self):
        """If somehow over limit, remaining clamps to 0."""
        client = _fake_redis()
        daily_key = LLMQuotaService._daily_query_key(USER_ID)
        client.set(daily_key, FREE_LIMITS["daily_queries"] + 999)  # over limit

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            status = LLMQuotaService.get_status(USER_ID, "free")

        assert status["daily_queries"]["remaining"] == 0

    def test_unlimited_tier_returns_none_for_limit_and_remaining(self):
        client = _fake_redis()
        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            status = LLMQuotaService.get_status(USER_ID, "internal")

        assert status["daily_queries"]["limit"] is None
        assert status["daily_queries"]["remaining"] is None
        assert status["monthly_tokens"]["limit"] is None
        assert status["monthly_tokens"]["remaining"] is None

    def test_zeros_when_redis_unavailable(self):
        with patch("app.services.llm_quota_service.get_redis_client", return_value=None), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            status = LLMQuotaService.get_status(USER_ID, "free")

        assert status["daily_queries"]["used"] == 0
        assert status["monthly_tokens"]["used"] == 0


# =============================================================================
# Integration tests — GET /llm/quota HTTP endpoint
# =============================================================================

def _build_quota_app(tier: str = "free", user_id: int = USER_ID):
    """Build a minimal FastAPI app with just the /llm/quota endpoint."""
    app = FastAPI()
    app.include_router(llm_router)

    mock_org = MagicMock()
    mock_org.subscription_tier = tier
    mock_org.id = ORG_ID
    mock_org.status = "active"
    mock_user = MagicMock()
    mock_user.id = user_id

    def override_tenant():
        return TenantContext(
            organization=mock_org,
            membership=MagicMock(),
            user=mock_user,
            org_id=ORG_ID,
            is_platform_admin=False,
        )

    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


class TestQuotaEndpoint:

    def test_get_quota_returns_200(self):
        client = _fake_redis()
        app = _build_quota_app(tier="free")

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            with TestClient(app) as c:
                resp = c.get("/llm/quota")

        assert resp.status_code == 200
        data = resp.json()
        assert data["tier"] == "free"
        assert "daily_queries" in data
        assert "monthly_tokens" in data

    def test_get_quota_reflects_increments(self):
        """After incrementing, GET /llm/quota shows updated counts."""
        client = _fake_redis()
        app = _build_quota_app(tier="professional")

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            LLMQuotaService.increment_query(USER_ID)
            LLMQuotaService.increment_query(USER_ID)
            LLMQuotaService.increment_tokens(USER_ID, 2000)

            with TestClient(app) as c:
                resp = c.get("/llm/quota")

        assert resp.status_code == 200
        data = resp.json()
        assert data["daily_queries"]["used"] == 2
        assert data["daily_queries"]["limit"] == PRO_LIMITS["daily_queries"]
        assert data["monthly_tokens"]["used"] == 2000

    def test_get_quota_unlimited_tier(self):
        """Internal tier returns null limits."""
        client = _fake_redis()
        app = _build_quota_app(tier="internal")

        with patch("app.services.llm_quota_service.get_redis_client", return_value=client), \
             patch("app.core.config.settings.LLM_QUOTA_LIMITS",
                   {"free": FREE_LIMITS, "professional": PRO_LIMITS, "internal": INTERNAL_LIMITS}):
            with TestClient(app) as c:
                resp = c.get("/llm/quota")

        assert resp.status_code == 200
        data = resp.json()
        assert data["daily_queries"]["limit"] is None
        assert data["monthly_tokens"]["limit"] is None
