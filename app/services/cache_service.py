"""
Cache Service - Redis-based caching for expensive queries.

Provides:
- Simple key-value caching with TTL
- Decorator for caching function results
- Cache invalidation by prefix/pattern
"""
import json
import hashlib
import functools
from typing import Optional, Any, Callable
from datetime import timedelta

import redis
from loguru import logger

from app.core.config import settings


# =============================================================================
# REDIS CONNECTION
# =============================================================================

_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> Optional[redis.Redis]:
    """Get or create Redis client singleton."""
    global _redis_client

    if _redis_client is not None:
        return _redis_client

    try:
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5,
            # 10s (was 5s) so clients ride through ElastiCache failover during
            # the Phase 1 cluster upgrade without raising. Dialer state lives
            # in Redis — shorter timeouts cause stop() / lease-check to fail.
            socket_timeout=10,
            # Auto-reconnect on dropped connection (prevents TimeoutError on
            # the first request after a failover)
            retry_on_timeout=True,
            health_check_interval=30,
        )
        # Test connection
        _redis_client.ping()
        logger.info("Redis cache connected successfully")
        return _redis_client
    except Exception as e:
        logger.warning(f"Redis connection failed, caching disabled: {e}")
        return None


# =============================================================================
# CACHE OPERATIONS
# =============================================================================

def cache_get(key: str) -> Optional[Any]:
    """Get value from cache."""
    client = get_redis_client()
    if not client:
        return None

    try:
        value = client.get(key)
        if value:
            return json.loads(value)
        return None
    except Exception as e:
        logger.warning(f"Cache get error for key {key}: {e}")
        return None


def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> bool:
    """Set value in cache with TTL (default 5 minutes)."""
    client = get_redis_client()
    if not client:
        return False

    try:
        serialized = json.dumps(value, default=str)
        client.setex(key, ttl_seconds, serialized)
        return True
    except Exception as e:
        logger.warning(f"Cache set error for key {key}: {e}")
        return False


def cache_delete(key: str) -> bool:
    """Delete a specific key from cache."""
    client = get_redis_client()
    if not client:
        return False

    try:
        client.delete(key)
        return True
    except Exception as e:
        logger.warning(f"Cache delete error for key {key}: {e}")
        return False


def cache_delete_pattern(pattern: str) -> int:
    """Delete all keys matching a pattern (e.g., 'analytics:*')."""
    client = get_redis_client()
    if not client:
        return 0

    try:
        keys = client.keys(pattern)
        if keys:
            return client.delete(*keys)
        return 0
    except Exception as e:
        logger.warning(f"Cache delete pattern error for {pattern}: {e}")
        return 0


# =============================================================================
# CACHE KEY GENERATION
# =============================================================================

def generate_cache_key(prefix: str, *args, **kwargs) -> str:
    """
    Generate a unique cache key from prefix and arguments.

    Example:
        generate_cache_key("analytics:overview", campaign_id=123, days=30)
        -> "analytics:overview:a1b2c3d4..."
    """
    # Create a stable string representation of args and kwargs
    key_parts = [str(arg) for arg in args]
    key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()) if v is not None)
    key_data = ":".join(key_parts)

    # Hash for consistent key length
    key_hash = hashlib.md5(key_data.encode()).hexdigest()[:12]

    return f"{prefix}:{key_hash}" if key_data else prefix


# =============================================================================
# CACHING DECORATOR
# =============================================================================

def cached(
    prefix: str,
    ttl_seconds: int = 300,
    key_builder: Optional[Callable] = None
):
    """
    Decorator to cache function results.

    Args:
        prefix: Cache key prefix (e.g., 'analytics:overview')
        ttl_seconds: Time to live in seconds (default 5 minutes)
        key_builder: Optional function to build cache key from args

    Example:
        @cached("analytics:overview", ttl_seconds=600)
        async def get_analytics_overview(campaign_id: int, days: int):
            # expensive query
            return result
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            # Build cache key
            if key_builder:
                cache_key = key_builder(*args, **kwargs)
            else:
                cache_key = generate_cache_key(prefix, *args, **kwargs)

            # Try to get from cache
            cached_value = cache_get(cache_key)
            if cached_value is not None:
                logger.debug(f"Cache HIT: {cache_key}")
                return cached_value

            # Cache miss - execute function
            logger.debug(f"Cache MISS: {cache_key}")
            result = await func(*args, **kwargs)

            # Store in cache
            cache_set(cache_key, result, ttl_seconds)

            return result

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            # Build cache key
            if key_builder:
                cache_key = key_builder(*args, **kwargs)
            else:
                cache_key = generate_cache_key(prefix, *args, **kwargs)

            # Try to get from cache
            cached_value = cache_get(cache_key)
            if cached_value is not None:
                logger.debug(f"Cache HIT: {cache_key}")
                return cached_value

            # Cache miss - execute function
            logger.debug(f"Cache MISS: {cache_key}")
            result = func(*args, **kwargs)

            # Store in cache
            cache_set(cache_key, result, ttl_seconds)

            return result

        # Return appropriate wrapper based on function type
        if asyncio_iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


def asyncio_iscoroutinefunction(func):
    """Check if function is a coroutine function."""
    import asyncio
    return asyncio.iscoroutinefunction(func)


# =============================================================================
# CACHE PREFIXES (Constants for consistency)
# =============================================================================

class CachePrefix:
    """Standard cache key prefixes for different data types."""

    # Analytics
    ANALYTICS_OVERVIEW = "analytics:overview"
    ANALYTICS_FUNNEL = "analytics:funnel"
    ANALYTICS_CAMPAIGNS = "analytics:campaigns"
    ANALYTICS_TIMESERIES = "analytics:timeseries"
    ANALYTICS_FACILITIES = "analytics:facilities"
    ANALYTICS_GEOGRAPHIC = "analytics:geographic"
    ANALYTICS_CALLS = "analytics:calls"
    ANALYTICS_QS_TRENDS = "analytics:qs_trends"
    ANALYTICS_LANDING_PAGES = "analytics:landing_pages"

    # CRM
    CRM_ANALYTICS = "crm:analytics"
    CRM_LEAD_STATS = "crm:lead_stats"

    # Meta Ads
    META_CAMPAIGNS = "meta:campaigns"
    META_ADSETS = "meta:adsets"
    META_ADS = "meta:ads"
    META_INSIGHTS = "meta:insights"

    # Dashboard
    DASHBOARD_KPI = "dashboard:kpi"
    DASHBOARD_CHARTS = "dashboard:charts"


# =============================================================================
# CACHE TTL CONSTANTS (in seconds)
# =============================================================================

class CacheTTL:
    """Standard TTL values for different data types."""

    SHORT = 60          # 1 minute - for rapidly changing data
    MEDIUM = 300        # 5 minutes - default for most queries
    LONG = 900          # 15 minutes - for expensive queries
    VERY_LONG = 3600    # 1 hour - for rarely changing data

    # Specific data types
    ANALYTICS = 600     # 10 minutes
    DASHBOARD = 300     # 5 minutes
    META_ADS = 900      # 15 minutes (external API data)
    FILTERS = 3600      # 1 hour (status lists, sources)
