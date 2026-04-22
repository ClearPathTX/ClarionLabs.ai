"""
Internal infrastructure metrics endpoint for load testing observability.

Exposes DB pool, Redis, and Celery worker stats at GET /internal/metrics.
Gated behind ENABLE_INTERNAL_METRICS=true env var — router is only
registered in app/main.py when that flag is set.

Requires a valid API key (same as system-to-system auth) to prevent
unauthenticated access when the flag is enabled on staging/production.
"""
import asyncio
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends
from loguru import logger

from app.core.security import get_api_key, get_api_key_audited

router = APIRouter(prefix="/internal", tags=["internal"])

# ---------------------------------------------------------------------------
# Celery inspect cache (avoid slow RPC on every poll)
# ---------------------------------------------------------------------------
# worker-safe: 10s cache for a slow RPC; per-worker fragmentation at most
# doubles the Celery inspect call rate, still well within budget.
_celery_cache: dict[str, Any] = {"data": None, "ts": 0.0}
_celery_lock = threading.Lock()
_CELERY_CACHE_TTL = 10.0  # seconds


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

        workers = {}
        for worker_name in set(list(active.keys()) + list(reserved.keys())):
            workers[worker_name] = {
                "active": len(active.get(worker_name, [])),
                "reserved": len(reserved.get(worker_name, [])),
            }

        result = {
            "worker_count": len(workers),
            "total_active": sum(w["active"] for w in workers.values()),
            "total_reserved": sum(w["reserved"] for w in workers.values()),
            "workers": workers,
        }

        with _celery_lock:
            _celery_cache["data"] = result
            _celery_cache["ts"] = now
        return result
    except Exception as e:
        logger.debug(f"Celery inspect failed: {e}")
        return {
            "worker_count": 0,
            "total_active": 0,
            "total_reserved": 0,
            "workers": {},
            "error": str(e),
        }


# ---------------------------------------------------------------------------
# Metrics endpoint
# ---------------------------------------------------------------------------
@router.get("/metrics")
async def get_metrics(api_key: str = Depends(get_api_key_audited)) -> dict[str, Any]:
    """Return infrastructure metrics for load testing observability."""

    # --- DB Pool (in-memory counters, zero I/O) ---
    db_pool: dict[str, Any] = {}
    try:
        from app.db.session import engine

        pool = engine.pool
        checked_out = pool.checkedout()
        pool_size = pool.size()
        overflow = pool.overflow()
        max_overflow = pool._max_overflow  # type: ignore[attr-defined]
        total_capacity = pool_size + max_overflow
        exhaustion_pct = round((checked_out / total_capacity) * 100, 1) if total_capacity > 0 else 0.0

        db_pool = {
            "checked_out": checked_out,
            "checked_in": pool.checkedin(),
            "overflow": overflow,
            "pool_size": pool_size,
            "max_overflow": max_overflow,
            "pool_exhaustion_pct": exhaustion_pct,
        }
    except Exception as e:
        logger.debug(f"DB pool metrics failed: {e}")
        db_pool = {"error": str(e)}

    # --- Redis (filtered info sections) ---
    redis_stats: dict[str, Any] = {}
    try:
        from app.services.cache_service import get_redis_client

        client = get_redis_client()
        if client is not None:
            stats_info = client.info(section="stats")
            memory_info = client.info(section="memory")
            clients_info = client.info(section="clients")

            hits = stats_info.get("keyspace_hits", 0)
            misses = stats_info.get("keyspace_misses", 0)
            total = hits + misses
            hit_rate = round((hits / total) * 100, 1) if total > 0 else 0.0

            redis_stats = {
                "hit_rate_pct": hit_rate,
                "keyspace_hits": hits,
                "keyspace_misses": misses,
                "ops_per_sec": stats_info.get("instantaneous_ops_per_sec", 0),
                "used_memory": memory_info.get("used_memory", 0),
                "used_memory_human": memory_info.get("used_memory_human", "N/A"),
                "connected_clients": clients_info.get("connected_clients", 0),
                "evicted_keys": stats_info.get("evicted_keys", 0),
            }
        else:
            redis_stats = {"error": "Redis client unavailable"}
    except Exception as e:
        logger.debug(f"Redis metrics failed: {e}")
        redis_stats = {"error": str(e)}

    # --- Celery (threaded inspect with cache) ---
    celery_stats = await asyncio.to_thread(_fetch_celery_stats)

    return {
        "timestamp": time.time(),
        "db_pool": db_pool,
        "redis": redis_stats,
        "celery": celery_stats,
    }
