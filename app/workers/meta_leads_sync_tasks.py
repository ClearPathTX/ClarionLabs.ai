"""
Meta Lead Ads Sync Tasks

Periodic sync of leads from Meta Lead Ads API.
Replaces the EC2 cron job (scripts/cron/sync_meta_leads.sh) that was
lost when production moved to ECS Fargate.
"""
import os

import requests
from loguru import logger

from app.core.task_manager import celery_app
from app.core.config import settings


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
    default_retry_delay=60,
)
def sync_meta_leads(self, days_back: int = 3):
    """
    Sync leads from Meta Lead Ads API.

    Calls POST /meta-leads/sync-all to pull leads from all accessible
    forms over the last `days_back` days. Duplicates are automatically
    skipped by the endpoint.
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
            return {
                "status": "success",
                "synced": synced,
                "duplicates": duplicates,
                "errors": errors,
            }
        else:
            logger.error(
                f"Meta leads sync failed: HTTP {response.status_code} — "
                f"{response.text[:500]}"
            )
            raise self.retry(
                exc=Exception(f"HTTP {response.status_code}"),
            )

    except requests.RequestException as e:
        logger.error(f"Meta leads sync request failed: {e}")
        raise self.retry(exc=e)
