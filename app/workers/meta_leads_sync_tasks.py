"""
Meta Lead Ads Sync Tasks

Periodic sync of leads from Meta Lead Ads API.
Replaces the EC2 cron job (scripts/cron/sync_meta_leads.sh) that was
lost when production moved to ECS Fargate.
"""
import os
import time

import redis
import requests
from loguru import logger

from app.core.task_manager import celery_app
from app.core.config import settings

# Redis heartbeat — read by meta_sync_health_tasks.check_meta_sync_health
_REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

def _get_redis():
    try:
        client = redis.from_url(_REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _write_heartbeat(status: str, synced: int = 0):
    """Write sync heartbeat to Redis for health monitoring."""
    r = _get_redis()
    if r:
        try:
            r.set("meta_sync:last_run_at", str(int(time.time())))
            r.set("meta_sync:last_run_synced", str(synced))
            r.set("meta_sync:last_run_status", status)
        except Exception:
            pass


# Internal service token (user_id=1, type=internal, expires Jan 2027)
# Same token that was used by the EC2 cron job
_SYNC_TOKEN = os.environ.get(
    "META_LEADS_SYNC_TOKEN",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxIiwidHlwZSI6ImludGVybmFsIiwiZXhwIjoxODAyNDUzNDQ4LCJpYXQiOjE3NzA5MTc0NDgsImp0aSI6ImNhZDMwY2ZjLTA5MGItNDVjYy04M2EyLTk3NWZmNTdjMWY0OSJ9"
    ".-ecmaL_OAw3GIBe8_qXf7-EYNsRLf030XNOHlvQdw9k",
)

# API base URL — use internal ALB in ECS, fallback to public URL
_API_BASE = os.environ.get("API_BASE_URL", "https://api.clarionlabs.ai")


@celery_app.task(
    name="app.workers.meta_leads_sync_tasks.sync_meta_leads",
    bind=True,
    max_retries=2,
    default_retry_delay=180,
)
def sync_meta_leads(self, days_back: int = 3):
    """
    Sync leads from Meta Lead Ads API.

    Calls POST /meta-leads/sync-all to pull leads from all accessible
    forms over the last `days_back` days. Duplicates are automatically
    skipped by the endpoint.

    Rate limit handling: On HTTP 429 (Meta rate limit), retries with
    exponential backoff (3 min, 6 min) to allow the rate limit to clear.
    """
    url = f"{_API_BASE}/meta-leads/sync-all"
    logger.info(f"Starting Meta leads sync (last {days_back} days) → {url}")

    try:
        response = requests.post(
            url,
            json={"days_back": days_back, "dry_run": False},
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {_SYNC_TOKEN}",
            },
            timeout=300,
        )

        if response.status_code == 200:
            data = response.json()
            synced = data.get("total_synced", 0)
            duplicates = data.get("total_duplicates_skipped", 0)
            errors = data.get("total_errors", 0)
            logger.info(
                f"Meta leads sync complete: {synced} synced, "
                f"{duplicates} duplicates, {errors} errors"
            )

            _write_heartbeat("success", synced)

            # Notify AI Analyst cache that new data has landed so FastAPI
            # workers flush their in-process caches on the next query.
            if synced > 0:
                try:
                    from app.llm.fetch_cache import notify_data_written
                    notify_data_written()
                except Exception as exc:
                    logger.debug(f"[FetchCache] notify_data_written failed (non-fatal): {exc}")

            return {
                "status": "success",
                "synced": synced,
                "duplicates": duplicates,
                "errors": errors,
            }

        elif response.status_code == 429:
            # Meta API rate limit — use exponential backoff
            backoff = 180 * (2 ** self.request.retries)  # 180s, 360s
            logger.warning(
                f"Meta leads sync rate limited (HTTP 429). "
                f"Retry {self.request.retries + 1}/{self.max_retries} in {backoff}s"
            )
            _write_heartbeat("rate_limited")
            raise self.retry(
                exc=Exception("Meta API rate limit (HTTP 429)"),
                countdown=backoff,
            )

        else:
            logger.error(
                f"Meta leads sync failed: HTTP {response.status_code} — "
                f"{response.text[:500]}"
            )
            _write_heartbeat("error")
            raise self.retry(
                exc=Exception(f"HTTP {response.status_code}"),
            )

    except requests.RequestException as e:
        logger.error(f"Meta leads sync request failed: {e}")
        _write_heartbeat("error")
        raise self.retry(exc=e)
