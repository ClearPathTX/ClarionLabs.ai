"""
Prometheus metrics endpoint — ``GET /metrics``.

Serves the default Prometheus text exposition format.  Before rendering,
the handler refreshes infrastructure gauges (DB pool, Redis, Celery) so
that they reflect the current state, not stale values.

Gated behind ``ENABLE_INTERNAL_METRICS=true`` — the router is only
registered in ``app/main.py`` when that flag is set.

Requires a valid API key to prevent unauthenticated access.  Configure
the Prometheus scrape job with ``authorization.credentials`` set to the
same API key used for system-to-system auth.
"""

import asyncio
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from loguru import logger
from prometheus_client import Gauge, generate_latest, CONTENT_TYPE_LATEST

from app.core.security import get_api_key, get_api_key_audited

router = APIRouter(tags=["metrics"])

# ---------------------------------------------------------------------------
# Infrastructure gauges (updated on each /metrics scrape)
# ---------------------------------------------------------------------------
# DB pool
DB_CHECKED_OUT = Gauge("db_pool_checked_out", "DB connections currently checked out")
DB_CHECKED_IN = Gauge("db_pool_checked_in", "DB connections currently checked in")
DB_POOL_SIZE = Gauge("db_pool_size", "DB connection pool size")
DB_OVERFLOW = Gauge("db_pool_overflow", "DB connection pool overflow count")
DB_EXHAUSTION_PCT = Gauge("db_pool_exhaustion_pct", "DB pool exhaustion percentage")

# Redis
REDIS_HIT_RATE = Gauge("redis_hit_rate_pct", "Redis cache hit rate percentage")
REDIS_OPS_SEC = Gauge("redis_ops_per_sec", "Redis instantaneous ops/sec")
REDIS_MEMORY = Gauge("redis_used_memory_bytes", "Redis used memory in bytes")
REDIS_CLIENTS = Gauge("redis_connected_clients", "Redis connected client count")

# Celery
CELERY_WORKERS = Gauge("celery_worker_count", "Number of online Celery workers")
CELERY_ACTIVE = Gauge("celery_active_tasks", "Celery tasks currently executing")
CELERY_RESERVED = Gauge("celery_reserved_tasks", "Celery tasks reserved (prefetched)")

# ---------------------------------------------------------------------------
# Celery inspect cache (same pattern as internal_metrics_api.py)
# ---------------------------------------------------------------------------
# worker-safe: 10s cache for slow Celery inspect RPC; fragmentation is fine.
_celery_cache: dict[str, Any] = {"data": None, "ts": 0.0}
_celery_lock = threading.Lock()
_CELERY_CACHE_TTL = 10.0


def _fetch_celery_stats() -> dict[str, Any]:
    """Synchronous Celery inspect — runs in a thread via asyncio.to_thread."""
    try:
        from app.workers.celery_app import celery_app

        now = time.monotonic()
        with _celery_lock:
            if _celery_cache["data"] is not None and (now - _celery_cache["ts"]) < _CELERY_CACHE_TTL:
                return _celery_cache["data"]

        inspector = celery_app.control.inspect(timeout=3)
        active = inspector.active() or {}
        reserved = inspector.reserved() or {}

        worker_count = len(set(list(active.keys()) + list(reserved.keys())))
        total_active = sum(len(v) for v in active.values())
        total_reserved = sum(len(v) for v in reserved.values())

        result = {
            "worker_count": worker_count,
            "total_active": total_active,
            "total_reserved": total_reserved,
        }

        with _celery_lock:
            _celery_cache["data"] = result
            _celery_cache["ts"] = now
        return result
    except Exception as e:
        logger.debug(f"Celery inspect failed (prometheus): {e}")
        return {"worker_count": 0, "total_active": 0, "total_reserved": 0}


# ---------------------------------------------------------------------------
# Redis INFO cache (avoid 3x INFO calls on every scrape)
# ---------------------------------------------------------------------------
# worker-safe: 10s cache for Redis INFO; fragmentation is fine.
_redis_cache: dict[str, Any] = {"data": None, "ts": 0.0}
_redis_lock = threading.Lock()
_REDIS_CACHE_TTL = 10.0


# ---------------------------------------------------------------------------
# Refresh helpers
# ---------------------------------------------------------------------------
def _refresh_db_gauges() -> None:
    try:
        from app.db.session import engine

        pool = engine.pool
        checked_out = pool.checkedout()
        pool_size = pool.size()
        max_overflow = pool._max_overflow  # type: ignore[attr-defined]
        total_capacity = pool_size + max_overflow

        DB_CHECKED_OUT.set(checked_out)
        DB_CHECKED_IN.set(pool.checkedin())
        DB_POOL_SIZE.set(pool_size)
        DB_OVERFLOW.set(pool.overflow())
        DB_EXHAUSTION_PCT.set(
            round((checked_out / total_capacity) * 100, 1) if total_capacity > 0 else 0.0
        )
    except Exception as e:
        logger.debug(f"DB pool gauge refresh failed: {e}")


def _fetch_redis_info() -> dict[str, Any] | None:
    """Fetch Redis INFO with TTL cache to avoid redundant calls."""
    now = time.monotonic()
    with _redis_lock:
        if _redis_cache["data"] is not None and (now - _redis_cache["ts"]) < _REDIS_CACHE_TTL:
            return _redis_cache["data"]

    try:
        from app.services.cache_service import get_redis_client

        client = get_redis_client()
        if client is None:
            return None

        data = {
            "stats": client.info(section="stats"),
            "memory": client.info(section="memory"),
            "clients": client.info(section="clients"),
        }

        with _redis_lock:
            _redis_cache["data"] = data
            _redis_cache["ts"] = time.monotonic()
        return data
    except Exception as e:
        logger.debug(f"Redis INFO fetch failed: {e}")
        return None


def _refresh_redis_gauges() -> None:
    data = _fetch_redis_info()
    if data is None:
        return

    try:
        stats_info = data["stats"]
        memory_info = data["memory"]
        clients_info = data["clients"]

        hits = stats_info.get("keyspace_hits", 0)
        misses = stats_info.get("keyspace_misses", 0)
        total = hits + misses

        REDIS_HIT_RATE.set(round((hits / total) * 100, 1) if total > 0 else 0.0)
        REDIS_OPS_SEC.set(stats_info.get("instantaneous_ops_per_sec", 0))
        REDIS_MEMORY.set(memory_info.get("used_memory", 0))
        REDIS_CLIENTS.set(clients_info.get("connected_clients", 0))
    except Exception as e:
        logger.debug(f"Redis gauge refresh failed: {e}")


def _refresh_celery_gauges(stats: dict[str, Any]) -> None:
    CELERY_WORKERS.set(stats.get("worker_count", 0))
    CELERY_ACTIVE.set(stats.get("total_active", 0))
    CELERY_RESERVED.set(stats.get("total_reserved", 0))


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------
@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics(api_key: str = Depends(get_api_key_audited)) -> Response:
    """Expose all Prometheus metrics in text exposition format."""
    _refresh_db_gauges()
    _refresh_redis_gauges()

    celery_stats = await asyncio.to_thread(_fetch_celery_stats)
    _refresh_celery_gauges(celery_stats)

    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
