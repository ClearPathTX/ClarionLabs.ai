"""
Data fetching cache for AI Analyst.

Provides a per-process TTL cache for expensive data-fetcher orchestrator methods.
Cache is NOT shared across workers — safe for Celery / multi-process deployments.

Smart invalidation:
    Celery workers call notify_data_written() after a successful data sync. This
    stamps a Redis key with the current timestamp. FastAPI workers check this key
    periodically (every _REDIS_CHECK_INTERVAL seconds) inside cache_get() and flush
    their in-process cache when they detect a write that happened after their last
    clear. This keeps all processes eventually consistent without requiring a shared
    cache layer.

Usage:
    from app.llm.fetch_cache import make_cache_key, cache_get, cache_set

    key = make_cache_key("google", campaign_ids, customer_ids, start_date, end_date)
    hit = cache_get(key)
    if hit is not None:
        return hit
    ...
    cache_set(key, result)
"""

import os
import threading
import time
from cachetools import TTLCache
from loguru import logger

# 5-minute TTL, max 256 entries per process
_CACHE_TTL = 300  # seconds
_CACHE_MAXSIZE = 256

cached_fetch: TTLCache = TTLCache(maxsize=_CACHE_MAXSIZE, ttl=_CACHE_TTL)

# Simple hit/miss counters for observability
_hits = 0
_misses = 0
_counter_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Smart invalidation via Redis
# ---------------------------------------------------------------------------
# Redis key written by data-sync workers after new data lands in the DB.
_REDIS_WRITE_KEY = "fetch_cache:last_data_write_at"

# Epoch timestamp when this process last cleared its cache due to a Redis
# signal. Compared against the Redis timestamp to detect new writes.
_process_cache_epoch: float = 0.0

# Rate-limit Redis checks: at most once per _REDIS_CHECK_INTERVAL seconds.
_last_redis_check: float = 0.0
_REDIS_CHECK_INTERVAL = 5.0  # seconds

_redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")


def _get_redis():
    """Return a Redis client, or None if unavailable (fail-open)."""
    try:
        import redis as _redis
        client = _redis.from_url(
            _redis_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        client.ping()
        return client
    except Exception:
        return None


def _check_redis_invalidation() -> None:
    """
    Poll Redis for a data-write signal. If a Celery worker has written new
    data since this process last cleared its in-process cache, flush it.
    Called inside cache_get() — rate-limited to once per _REDIS_CHECK_INTERVAL.
    """
    global _process_cache_epoch, _last_redis_check
    now = time.time()
    if now - _last_redis_check < _REDIS_CHECK_INTERVAL:
        return
    _last_redis_check = now

    r = _get_redis()
    if not r:
        return

    try:
        raw = r.get(_REDIS_WRITE_KEY)
        if raw is None:
            return
        last_write_ts = float(raw)
        if last_write_ts > _process_cache_epoch:
            size = len(cached_fetch)
            cached_fetch.clear()
            _process_cache_epoch = now
            logger.info(
                f"[FetchCache] Redis invalidation signal detected — "
                f"cleared {size} entries (data_write_ts={last_write_ts:.0f})"
            )
    except Exception as exc:
        logger.debug(f"[FetchCache] Redis check failed (non-fatal): {exc}")


def notify_data_written() -> None:
    """
    Signal that new data has been written to the DB.

    Call this from Celery tasks after a successful data sync. Every FastAPI
    worker will detect the signal on its next cache_get() call and flush its
    in-process cache, ensuring the next AI query returns fresh data.

    Fails silently if Redis is unavailable — the 5-minute TTL acts as the
    fallback expiry in that case.
    """
    r = _get_redis()
    if not r:
        logger.debug("[FetchCache] Redis unavailable — skipping data-write notification")
        return
    try:
        r.set(_REDIS_WRITE_KEY, str(time.time()))
        logger.info("[FetchCache] Data-write notification published to Redis")
    except Exception as exc:
        logger.warning(f"[FetchCache] Failed to publish data-write notification: {exc}")


# ---------------------------------------------------------------------------
# Cache key construction
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Cache operations
# ---------------------------------------------------------------------------

def cache_get(key: tuple):
    """
    Look up a cache key.

    Checks the Redis invalidation signal before consulting the in-process cache.
    Returns the cached value or None on a miss.
    """
    global _hits, _misses
    _check_redis_invalidation()
    val = cached_fetch.get(key)
    with _counter_lock:
        if val is not None:
            _hits += 1
            if _hits % 10 == 0:
                logger.debug(f"[FetchCache] hits={_hits} misses={_misses} size={len(cached_fetch)}")
        else:
            _misses += 1
    return val


def cache_set(key: tuple, value):
    """Store a value in the cache."""
    cached_fetch[key] = value


def clear_cache():
    """Manually invalidate all cached entries in this process."""
    global _hits, _misses, _process_cache_epoch
    size = len(cached_fetch)
    cached_fetch.clear()
    _process_cache_epoch = time.time()
    with _counter_lock:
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
        "process_cache_epoch": _process_cache_epoch,
    }
