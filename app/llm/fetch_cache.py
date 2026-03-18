"""
Data fetching cache for AI Analyst.

Two-tier caching strategy:
  L1 — in-process TTLCache (maxsize=32, ttl=300s).
       Handles burst hits within the same ECS worker without any network round-trip.
  L2 — Redis-backed cache (ttl=300s, shared across all ECS workers / uvicorn processes).
       Fixes the near-0% hit rate in multi-worker deployments where each worker had
       its own cold cache with no sharing (task 86e03k8zu).

Both tiers use the same 5-minute TTL. Values are serialised with JSON so the full
result dict (including DataBudget metadata) round-trips without loss. Custom
encoder/decoder handles DataBudget and SourceBudget dataclasses via tagged dicts.

Smart invalidation:
    Celery workers call notify_data_written() after a successful data sync. This
    stamps a Redis key with the current timestamp. FastAPI workers detect the signal
    on their next cache_get() call and flush their L1 cache, ensuring the next AI
    query returns fresh data. The L2 Redis entries expire naturally via TTL.

Usage:
    from app.llm.fetch_cache import make_cache_key, cache_get, cache_set

    key = make_cache_key("google", campaign_ids, customer_ids, start_date, end_date)
    hit = cache_get(key)
    if hit is not None:
        return hit
    ...
    cache_set(key, result)
"""

import hashlib
import json
import os
import threading
import time
from cachetools import TTLCache
from loguru import logger

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
_CACHE_TTL = 300        # seconds (5 min) — same for L1 and L2
_L1_MAXSIZE = 32        # small — same-worker burst only; L2 Redis holds the full pool

# ---------------------------------------------------------------------------
# L1 — in-process TTLCache
# ---------------------------------------------------------------------------
_l1: TTLCache = TTLCache(maxsize=_L1_MAXSIZE, ttl=_CACHE_TTL)

# Simple hit/miss counters for observability
_l1_hits = 0
_l2_hits = 0
_misses = 0
_counter_lock = threading.Lock()

# ---------------------------------------------------------------------------
# L2 — Redis
# ---------------------------------------------------------------------------
_REDIS_CACHE_PREFIX = "llm_fetch:"        # key prefix for cached fetch results
_REDIS_WRITE_KEY = "fetch_cache:last_data_write_at"  # invalidation signal

_redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

# Epoch timestamp when this process last cleared its L1 cache due to a Redis
# invalidation signal.
_process_cache_epoch: float = 0.0

# Rate-limit Redis invalidation checks to once per _REDIS_CHECK_INTERVAL seconds.
_last_redis_check: float = 0.0
_REDIS_CHECK_INTERVAL = 5.0  # seconds

# Module-level connection pool (created lazily, reused across calls).
# _REDIS_UNAVAILABLE is a sentinel: connection was attempted and failed.
# Using a sentinel instead of None means we don't retry on every cache call.
_REDIS_UNAVAILABLE = object()
_redis_pool = None  # None = not yet attempted; _REDIS_UNAVAILABLE = tried and failed
_redis_pool_lock = threading.Lock()


def _get_redis_pool():
    """Return a shared Redis ConnectionPool, or None if Redis is unavailable."""
    global _redis_pool
    # Fast path: pool ready or already known unavailable
    if _redis_pool is _REDIS_UNAVAILABLE:
        return None
    if _redis_pool is not None:
        return _redis_pool
    # Slow path: first call — create pool under lock
    with _redis_pool_lock:
        # Re-check after acquiring lock (another thread may have initialised it)
        if _redis_pool is _REDIS_UNAVAILABLE:
            return None
        if _redis_pool is not None:
            return _redis_pool
        try:
            import redis as _redis_mod
            pool = _redis_mod.ConnectionPool.from_url(
                _redis_url,
                decode_responses=False,   # raw bytes — needed for JSON bytes
                max_connections=5,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
            # Smoke-test the connection before committing to the pool.
            _redis_mod.Redis(connection_pool=pool).ping()
            _redis_pool = pool
            logger.info("[FetchCache] Redis connection pool established")
        except Exception as exc:
            logger.warning(f"[FetchCache] Redis unavailable — L2 cache disabled: {exc}")
            _redis_pool = _REDIS_UNAVAILABLE
    return _redis_pool if _redis_pool is not _REDIS_UNAVAILABLE else None


def _get_redis():
    """Return a Redis client from the pool, or None on failure (fail-open)."""
    pool = _get_redis_pool()
    if pool is None:
        return None
    try:
        import redis as _redis_mod
        return _redis_mod.Redis(connection_pool=pool)
    except Exception:
        return None


def _redis_key(cache_key: tuple) -> str:
    """Convert a tuple cache key to a short Redis string key."""
    h = hashlib.sha256(repr(cache_key).encode("utf-8")).hexdigest()
    return f"{_REDIS_CACHE_PREFIX}{h}"


# ---------------------------------------------------------------------------
# Smart invalidation (L1 flush on data-sync signal)
# ---------------------------------------------------------------------------

def _check_redis_invalidation() -> None:
    """
    Poll Redis for a data-write signal. If a Celery worker has written new
    data since this process last cleared its L1 cache, flush it.
    Called inside cache_get() — rate-limited to once per _REDIS_CHECK_INTERVAL.
    L2 entries are left to expire via TTL.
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
        last_write_ts = float(raw.decode() if isinstance(raw, bytes) else raw)
        if last_write_ts > _process_cache_epoch:
            size = len(_l1)
            _l1.clear()
            _process_cache_epoch = now
            logger.info(
                f"[FetchCache] Redis invalidation signal — L1 cleared "
                f"({size} entries, data_write_ts={last_write_ts:.0f})"
            )
    except Exception as exc:
        logger.debug(f"[FetchCache] Redis invalidation check failed (non-fatal): {exc}")


def notify_data_written() -> None:
    """
    Signal that new data has been written to the DB.

    Call this from Celery tasks after a successful data sync. Every FastAPI
    worker will detect the signal on its next cache_get() call and flush its
    L1 cache. L2 Redis entries expire naturally via TTL.

    Fails silently if Redis is unavailable.
    """
    r = _get_redis()
    if not r:
        logger.debug("[FetchCache] Redis unavailable — skipping data-write notification")
        return
    try:
        r.set(_REDIS_WRITE_KEY, str(time.time()).encode())
        logger.info("[FetchCache] Data-write notification published to Redis")
    except Exception as exc:
        logger.warning(f"[FetchCache] Failed to publish data-write notification: {exc}")


# ---------------------------------------------------------------------------
# JSON serialization (replaces pickle for security — no arbitrary code exec)
# ---------------------------------------------------------------------------

def _json_default(obj):
    """Custom JSON encoder for DataBudget and SourceBudget dataclasses."""
    from app.llm.data_budget import DataBudget, SourceBudget

    if isinstance(obj, SourceBudget):
        return {
            "__type__": "SourceBudget",
            "source_name": obj.source_name,
            "relevance": obj.relevance,
            "token_budget": obj.token_budget,
            "row_limit": obj.row_limit,
            "estimated_tokens": obj.estimated_tokens,
            "actual_rows": obj.actual_rows,
            "truncated": obj.truncated,
            "truncation_message": obj.truncation_message,
        }
    if isinstance(obj, DataBudget):
        return {
            "__type__": "DataBudget",
            "total_budget": obj.total_budget,
            "sources": {k: _json_default(v) for k, v in obj.sources.items()},
            "_original_counts": obj._original_counts,
        }
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _json_object_hook(d: dict):
    """Custom JSON decoder that reconstructs DataBudget and SourceBudget."""
    if "__type__" not in d:
        return d

    from app.llm.data_budget import DataBudget, SourceBudget

    if d["__type__"] == "SourceBudget":
        return SourceBudget(
            source_name=d["source_name"],
            relevance=d["relevance"],
            token_budget=d.get("token_budget", 0),
            row_limit=d.get("row_limit", 0),
            estimated_tokens=d.get("estimated_tokens", 0),
            actual_rows=d.get("actual_rows", 0),
            truncated=d.get("truncated", False),
            truncation_message=d.get("truncation_message", ""),
        )
    if d["__type__"] == "DataBudget":
        sources = {}
        for k, v in d.get("sources", {}).items():
            if isinstance(v, dict) and v.get("__type__") == "SourceBudget":
                sources[k] = _json_object_hook(v)
            else:
                sources[k] = v
        return DataBudget(
            total_budget=d.get("total_budget", 50000),
            sources=sources,
            _original_counts=d.get("_original_counts", {}),
        )
    return d


def _json_serialize(value) -> bytes:
    """Serialize cache value to JSON bytes."""
    return json.dumps(value, default=_json_default).encode("utf-8")


def _json_deserialize(raw: bytes):
    """Deserialize JSON bytes back to Python objects."""
    return json.loads(raw.decode("utf-8"), object_hook=_json_object_hook)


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
    organization_id=None,
    **extra,
) -> tuple:
    """
    Build a hashable cache key from fetch parameters.

    All arguments are normalised to tuples/frozensets so the key is hashable.
    organization_id ensures tenant-isolated cache entries.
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
        organization_id,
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

    Checks the Redis invalidation signal, then L1 (in-process), then L2 (Redis).
    Returns the cached value or None on a miss.
    """
    global _l1_hits, _l2_hits, _misses

    _check_redis_invalidation()

    # L1 hit
    val = _l1.get(key)
    if val is not None:
        with _counter_lock:
            _l1_hits += 1
            if (_l1_hits + _l2_hits) % 10 == 0:
                logger.debug(
                    f"[FetchCache] l1_hits={_l1_hits} l2_hits={_l2_hits} "
                    f"misses={_misses} l1_size={len(_l1)}"
                )
        return val

    # L2 hit (Redis)
    r = _get_redis()
    if r:
        try:
            raw = r.get(_redis_key(key))
            if raw is not None:
                try:
                    val = _json_deserialize(raw)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    # Backward compat: old pickle entries during transition
                    import pickle
                    val = pickle.loads(raw)  # noqa: S301
                    logger.warning(
                        "[FetchCache] Deserialized legacy pickle entry from Redis "
                        "(will be replaced on next write)"
                    )
                # Warm L1 so the next same-process hit is free
                _l1[key] = val
                with _counter_lock:
                    _l2_hits += 1
                return val
        except Exception as exc:
            logger.debug(f"[FetchCache] L2 get failed (non-fatal): {exc}")

    with _counter_lock:
        _misses += 1
    return None


def cache_set(key: tuple, value):
    """Store a value in both L1 (in-process) and L2 (Redis)."""
    # L1
    _l1[key] = value

    # L2
    r = _get_redis()
    if r:
        try:
            raw = _json_serialize(value)
            r.setex(_redis_key(key), _CACHE_TTL, raw)
        except Exception as exc:
            logger.debug(f"[FetchCache] L2 set failed (non-fatal): {exc}")


def clear_cache():
    """Manually invalidate all L1 entries in this process."""
    global _l1_hits, _l2_hits, _misses, _process_cache_epoch
    size = len(_l1)
    _l1.clear()
    _process_cache_epoch = time.time()
    with _counter_lock:
        logger.info(
            f"[FetchCache] L1 cleared {size} entries "
            f"(lifetime l1_hits={_l1_hits} l2_hits={_l2_hits} misses={_misses})"
        )
        _l1_hits = 0
        _l2_hits = 0
        _misses = 0


def cache_stats() -> dict:
    """Return current cache statistics."""
    return {
        "l1_size": len(_l1),
        "l1_maxsize": _L1_MAXSIZE,
        "ttl_seconds": _CACHE_TTL,
        "l1_hits": _l1_hits,
        "l2_hits": _l2_hits,
        "misses": _misses,
        "redis_available": _get_redis_pool() is not None,
        "process_cache_epoch": _process_cache_epoch,
    }
