"""
Data fetching cache for AI Analyst.

Provides a per-process TTL cache for expensive data-fetcher orchestrator methods.
Cache is NOT shared across workers — safe for Celery / multi-process deployments.

Usage:
    from app.llm.fetch_cache import cached_fetch, clear_cache

    # In a fetcher orchestrator method:
    key = make_cache_key("google", campaign_ids, customer_ids, start_date, end_date)
    hit = cached_fetch.get(key)
    if hit is not None:
        return hit
    ...
    cached_fetch[key] = result
"""

from cachetools import TTLCache
from loguru import logger

# 5-minute TTL, max 256 entries per process
_CACHE_TTL = 300  # seconds
_CACHE_MAXSIZE = 256

cached_fetch: TTLCache = TTLCache(maxsize=_CACHE_MAXSIZE, ttl=_CACHE_TTL)

# Simple hit/miss counters for observability
_hits = 0
_misses = 0


def make_cache_key(
    method_name: str,
    campaign_ids=None,
    customer_ids=None,
    account_ids=None,
    start_date=None,
    end_date=None,
    **extra,
) -> tuple:
    """
    Build a hashable cache key from fetch parameters.

    All arguments are normalised to tuples/frozensets so the key is hashable.
    """
    def _norm(val):
        if val is None:
            return None
        if isinstance(val, (list, set)):
            return tuple(sorted(val))
        return val

    extra_key = tuple(sorted((k, _norm(v)) for k, v in extra.items())) if extra else ()

    return (
        method_name,
        _norm(campaign_ids),
        _norm(customer_ids),
        _norm(account_ids),
        str(start_date),
        str(end_date),
        extra_key,
    )


def cache_get(key: tuple):
    """Look up a cache key. Returns the cached value or None."""
    global _hits, _misses
    val = cached_fetch.get(key)
    if val is not None:
        _hits += 1
        if _hits % 10 == 0:
            logger.debug(f"[FetchCache] hits={_hits} misses={_misses} size={len(cached_fetch)}")
        return val
    _misses += 1
    return None


def cache_set(key: tuple, value):
    """Store a value in the cache."""
    cached_fetch[key] = value


def clear_cache():
    """Manually invalidate all cached entries."""
    global _hits, _misses
    size = len(cached_fetch)
    cached_fetch.clear()
    logger.info(f"[FetchCache] cleared {size} entries (lifetime hits={_hits} misses={_misses})")
    _hits = 0
    _misses = 0


def cache_stats() -> dict:
    """Return current cache statistics."""
    return {
        "size": len(cached_fetch),
        "maxsize": _CACHE_MAXSIZE,
        "ttl_seconds": _CACHE_TTL,
        "hits": _hits,
        "misses": _misses,
    }
