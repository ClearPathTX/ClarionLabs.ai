"""
Rate Limiting Service - Redis-based API rate limiting.

Provides:
- Per-endpoint rate limiting with configurable windows
- User-based and IP-based limiting
- Decorator for easy application to routes
- Graceful degradation when Redis unavailable
"""
import functools
from typing import Optional, Callable
from datetime import datetime

from fastapi import HTTPException, Request, status
from loguru import logger

from app.services.cache_service import get_redis_client


# =============================================================================
# RATE LIMIT CONFIGURATION
# =============================================================================

class RateLimitConfig:
    """Rate limit configurations for different endpoint types."""

    # Format: (max_requests, window_seconds)

    # AI/ML endpoints - expensive, limit strictly
    AI_ANALYTICS = (30, 60)        # 30 requests per minute
    AI_GENERATION = (10, 60)       # 10 requests per minute
    LLM_QUERY = (20, 60)           # 20 requests per minute

    # Media generation - resource intensive
    IMAGE_GENERATION = (5, 60)     # 5 requests per minute
    VIDEO_GENERATION = (2, 60)     # 2 requests per minute

    # External API calls
    META_API = (60, 60)            # 60 requests per minute
    GOOGLE_API = (60, 60)          # 60 requests per minute

    # Standard CRUD operations
    STANDARD = (100, 60)           # 100 requests per minute

    # Read-heavy endpoints
    READ_HEAVY = (200, 60)         # 200 requests per minute

    # Authentication
    LOGIN = (10, 60)               # 10 attempts per minute
    REGISTER = (5, 60)             # 5 registrations per minute


# =============================================================================
# RATE LIMITER CLASS
# =============================================================================

class RateLimiter:
    """Redis-based rate limiter."""

    KEY_PREFIX = "ratelimit:"

    @staticmethod
    def _get_key(identifier: str, endpoint: str) -> str:
        """Generate Redis key for rate limit tracking."""
        # Clean endpoint for key
        clean_endpoint = endpoint.replace("/", ":").strip(":")
        return f"{RateLimiter.KEY_PREFIX}{clean_endpoint}:{identifier}"

    @staticmethod
    def check_rate_limit(
        identifier: str,
        endpoint: str,
        max_requests: int,
        window_seconds: int,
    ) -> tuple[bool, int, int]:
        """
        Check if request is within rate limit.

        Args:
            identifier: User ID or IP address
            endpoint: API endpoint path
            max_requests: Maximum requests allowed in window
            window_seconds: Time window in seconds

        Returns:
            Tuple of (is_allowed, current_count, seconds_until_reset)
        """
        client = get_redis_client()

        # Graceful degradation - allow if Redis unavailable
        if not client:
            return True, 0, 0

        key = RateLimiter._get_key(identifier, endpoint)

        try:
            # Get current count
            current = client.get(key)

            if current is None:
                # First request - set counter with expiry
                client.setex(key, window_seconds, 1)
                return True, 1, window_seconds

            current_count = int(current)

            # Get TTL for reset time
            ttl = client.ttl(key)
            if ttl < 0:
                ttl = window_seconds

            if current_count >= max_requests:
                # Rate limit exceeded
                return False, current_count, ttl

            # Increment counter
            new_count = client.incr(key)
            return True, new_count, ttl

        except Exception as e:
            logger.warning(f"Rate limit check failed: {e}")
            # Allow on error
            return True, 0, 0

    @staticmethod
    def get_remaining(
        identifier: str,
        endpoint: str,
        max_requests: int,
    ) -> int:
        """Get remaining requests for identifier."""
        client = get_redis_client()
        if not client:
            return max_requests

        key = RateLimiter._get_key(identifier, endpoint)

        try:
            current = client.get(key)
            if current is None:
                return max_requests
            return max(0, max_requests - int(current))
        except Exception:
            return max_requests


# =============================================================================
# RATE LIMIT DEPENDENCY
# =============================================================================

def rate_limit(
    max_requests: int = 100,
    window_seconds: int = 60,
    key_func: Optional[Callable] = None,
):
    """
    FastAPI dependency for rate limiting.

    Args:
        max_requests: Maximum requests allowed in window
        window_seconds: Time window in seconds
        key_func: Optional function to extract identifier from request
                  Default: uses user ID if authenticated, else IP

    Usage:
        @router.get("/expensive-endpoint")
        async def endpoint(
            request: Request,
            _: None = Depends(rate_limit(10, 60))
        ):
            ...
    """
    async def dependency(request: Request):
        # Determine identifier
        if key_func:
            identifier = key_func(request)
        else:
            # Default: use user ID if available, else IP
            user = getattr(request.state, "user", None)
            if user and hasattr(user, "id"):
                identifier = f"user:{user.id}"
            else:
                identifier = f"ip:{request.client.host if request.client else 'unknown'}"

        # Get endpoint path
        endpoint = request.url.path

        # Check rate limit
        is_allowed, current_count, reset_seconds = RateLimiter.check_rate_limit(
            identifier=identifier,
            endpoint=endpoint,
            max_requests=max_requests,
            window_seconds=window_seconds,
        )

        if not is_allowed:
            logger.warning(
                f"Rate limit exceeded: {identifier} on {endpoint} "
                f"({current_count}/{max_requests})"
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": max_requests,
                    "window_seconds": window_seconds,
                    "retry_after": reset_seconds,
                },
                headers={"Retry-After": str(reset_seconds)}
            )

        return None

    return dependency


# =============================================================================
# DECORATOR FOR SYNC/ASYNC FUNCTIONS
# =============================================================================

def rate_limited(
    max_requests: int = 100,
    window_seconds: int = 60,
):
    """
    Decorator for rate limiting functions (for non-FastAPI use cases).

    Args:
        max_requests: Maximum requests allowed in window
        window_seconds: Time window in seconds

    Usage:
        @rate_limited(10, 60)
        async def expensive_operation(user_id: int):
            ...
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            # Try to extract identifier from args
            identifier = str(kwargs.get("user_id", kwargs.get("ip", "default")))
            endpoint = func.__name__

            is_allowed, count, reset = RateLimiter.check_rate_limit(
                identifier, endpoint, max_requests, window_seconds
            )

            if not is_allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded. Retry in {reset} seconds.",
                    headers={"Retry-After": str(reset)}
                )

            return await func(*args, **kwargs)

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            identifier = str(kwargs.get("user_id", kwargs.get("ip", "default")))
            endpoint = func.__name__

            is_allowed, count, reset = RateLimiter.check_rate_limit(
                identifier, endpoint, max_requests, window_seconds
            )

            if not is_allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded. Retry in {reset} seconds.",
                    headers={"Retry-After": str(reset)}
                )

            return func(*args, **kwargs)

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def rate_limit_ai() -> Callable:
    """Rate limit for AI/analytics endpoints."""
    return rate_limit(*RateLimitConfig.AI_ANALYTICS)


def rate_limit_generation() -> Callable:
    """Rate limit for content generation endpoints."""
    return rate_limit(*RateLimitConfig.AI_GENERATION)


def rate_limit_media() -> Callable:
    """Rate limit for media generation endpoints."""
    return rate_limit(*RateLimitConfig.IMAGE_GENERATION)


def rate_limit_standard() -> Callable:
    """Standard rate limit for CRUD endpoints."""
    return rate_limit(*RateLimitConfig.STANDARD)
