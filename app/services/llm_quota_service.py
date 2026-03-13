"""
LLM Query Quota Service

Enforces per-user daily query limits and monthly token limits using Redis counters.
Limits are mapped to the organization's subscription tier (internal/professional/free).

Redis key schema:
  llm_quota:queries:user:{user_id}:{YYYY-MM-DD}  TTL: 25h  (daily query count)
  llm_quota:tokens:user:{user_id}:{YYYY-MM}       TTL: 32d  (monthly token count)

Graceful degradation: if Redis is unavailable, all requests are allowed through.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict

from fastapi import Depends, HTTPException, status
from loguru import logger

from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context
from app.services.cache_service import get_redis_client


class LLMQuotaService:

    QUERY_KEY_PREFIX = "llm_quota:queries:user:"
    TOKEN_KEY_PREFIX = "llm_quota:tokens:user:"

    @staticmethod
    def _daily_query_key(user_id: int) -> str:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return f"{LLMQuotaService.QUERY_KEY_PREFIX}{user_id}:{today}"

    @staticmethod
    def _monthly_token_key(user_id: int) -> str:
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        return f"{LLMQuotaService.TOKEN_KEY_PREFIX}{user_id}:{month}"

    @staticmethod
    def _tier_limits(tier: str) -> Dict:
        return settings.LLM_QUOTA_LIMITS.get(tier, settings.LLM_QUOTA_LIMITS["free"])

    @staticmethod
    def _seconds_until_midnight() -> int:
        now = datetime.now(timezone.utc)
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return int((midnight - now).total_seconds())

    @staticmethod
    def _seconds_until_next_month() -> int:
        now = datetime.now(timezone.utc)
        if now.month == 12:
            next_month = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            next_month = now.replace(month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
        return int((next_month - now).total_seconds())

    @staticmethod
    def check_quota(user_id: int, tier: str) -> None:
        """
        Check whether the user has remaining quota. Raises HTTP 429 if exceeded.
        Call this before firing a Claude API request.

        Args:
            user_id: Authenticated user's ID
            tier: Organization subscription tier (internal/professional/free)
        """
        limits = LLMQuotaService._tier_limits(tier)

        # Unlimited tier — skip all checks
        if limits["daily_queries"] is None:
            return

        client = get_redis_client()
        if not client:
            logger.warning("Redis unavailable — skipping LLM quota check")
            return

        try:
            # --- Daily query check ---
            daily_key = LLMQuotaService._daily_query_key(user_id)
            current_queries = int(client.get(daily_key) or 0)

            if current_queries >= limits["daily_queries"]:
                reset_in = LLMQuotaService._seconds_until_midnight()
                logger.warning(
                    f"Daily LLM quota exceeded: user={user_id} tier={tier} "
                    f"used={current_queries}/{limits['daily_queries']}"
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": "Daily LLM query quota exceeded",
                        "tier": tier,
                        "limit": limits["daily_queries"],
                        "used": current_queries,
                        "reset_in_seconds": reset_in,
                    },
                    headers={"Retry-After": str(reset_in)},
                )

            # --- Monthly token check ---
            if limits["monthly_tokens"] is not None:
                token_key = LLMQuotaService._monthly_token_key(user_id)
                current_tokens = int(client.get(token_key) or 0)

                if current_tokens >= limits["monthly_tokens"]:
                    reset_in = LLMQuotaService._seconds_until_next_month()
                    logger.warning(
                        f"Monthly token quota exceeded: user={user_id} tier={tier} "
                        f"used={current_tokens}/{limits['monthly_tokens']}"
                    )
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail={
                            "error": "Monthly token quota exceeded",
                            "tier": tier,
                            "limit": limits["monthly_tokens"],
                            "used": current_tokens,
                            "reset_in_seconds": reset_in,
                        },
                        headers={"Retry-After": str(reset_in)},
                    )

        except HTTPException:
            raise
        except Exception as e:
            logger.warning(f"LLM quota check failed (allowing through): {e}")

    @staticmethod
    def increment_query(user_id: int) -> None:
        """
        Increment the daily query counter for a user.
        Call this after a successful Claude API request.
        """
        client = get_redis_client()
        if not client:
            return

        try:
            key = LLMQuotaService._daily_query_key(user_id)
            client.incr(key)
            # Set TTL only on first increment (avoids resetting an existing TTL)
            if client.ttl(key) < 0:
                client.expire(key, 90_000)  # 25 hours — buffer past midnight
        except Exception as e:
            logger.warning(f"Failed to increment query quota for user {user_id}: {e}")

    @staticmethod
    def increment_tokens(user_id: int, token_count: int) -> None:
        """
        Increment the monthly token counter for a user.
        Call this after a successful Claude API response (when token count is known).

        Args:
            user_id: Authenticated user's ID
            token_count: Total tokens used (input + output)
        """
        if token_count <= 0:
            return

        client = get_redis_client()
        if not client:
            return

        try:
            key = LLMQuotaService._monthly_token_key(user_id)
            client.incrby(key, token_count)
            if client.ttl(key) < 0:
                client.expire(key, 32 * 86_400)  # 32 days — buffer past month end
        except Exception as e:
            logger.warning(f"Failed to increment token quota for user {user_id}: {e}")

    @staticmethod
    def get_status(user_id: int, tier: str) -> Dict:
        """
        Return current quota usage and limits for a user.
        Used by the GET /llm/quota endpoint.

        Args:
            user_id: Authenticated user's ID
            tier: Organization subscription tier

        Returns:
            Dict with daily_queries and monthly_tokens status
        """
        limits = LLMQuotaService._tier_limits(tier)
        client = get_redis_client()

        daily_used = 0
        monthly_used = 0

        if client:
            try:
                daily_used = int(client.get(LLMQuotaService._daily_query_key(user_id)) or 0)
                monthly_used = int(client.get(LLMQuotaService._monthly_token_key(user_id)) or 0)
            except Exception as e:
                logger.warning(f"Failed to read quota status for user {user_id}: {e}")

        daily_limit = limits["daily_queries"]
        token_limit = limits["monthly_tokens"]

        return {
            "tier": tier,
            "daily_queries": {
                "used": daily_used,
                "limit": daily_limit,
                "remaining": max(0, daily_limit - daily_used) if daily_limit is not None else None,
                "reset_in_seconds": LLMQuotaService._seconds_until_midnight(),
            },
            "monthly_tokens": {
                "used": monthly_used,
                "limit": token_limit,
                "remaining": max(0, token_limit - monthly_used) if token_limit is not None else None,
                "reset_in_seconds": LLMQuotaService._seconds_until_next_month(),
            },
        }


# =============================================================================
# FastAPI Dependency
# =============================================================================

async def check_llm_quota(
    ctx: TenantContext = Depends(get_tenant_context),
) -> None:
    """
    FastAPI dependency that enforces LLM quota limits before a request fires.

    Usage in routes:
        @router.post("/insights")
        async def generate_insight(
            ...
            _quota: None = Depends(check_llm_quota),
        ):
    """
    tier = ctx.organization.subscription_tier or "free"
    LLMQuotaService.check_quota(user_id=ctx.user.id, tier=tier)
