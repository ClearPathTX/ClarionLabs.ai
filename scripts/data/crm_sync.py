"""
Celery task for automated CRM synchronization from call_level_data

This task runs periodically to keep crm_enhancement table up-to-date with
new calls from call_level_data.
"""

from celery import shared_task
from loguru import logger
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))

from scripts.sync_crm_from_calls import sync_calls_to_crm


@shared_task(name="sync_crm_data")
def sync_crm_data_task(org_id: str, backfill=False):
    """
    Celery task to sync CRM data from call_level_data.

    Args:
        org_id: Organization ID (required for multi-tenant isolation).
        backfill: If True, sync all calls. If False, only sync new calls (last 30 days).

    Returns:
        dict: Summary of sync operation
    """
    if not org_id:
        logger.error("CRM sync task requires org_id")
        return {"success": False, "error": "org_id is required"}

    try:
        logger.info(f"Starting CRM sync task (org_id={org_id}, backfill={backfill})...")

        synced_count = sync_calls_to_crm(org_id=org_id, backfill=backfill, dry_run=False)

        logger.success(f"CRM sync task completed! Synced {synced_count} records.")

        return {
            "success": True,
            "synced_count": synced_count,
            "mode": "backfill" if backfill else "incremental",
            "org_id": org_id,
        }

    except Exception as e:
        logger.error(f"CRM sync task failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@shared_task(name="daily_crm_sync")
def daily_crm_sync(org_id: str):
    """
    Daily CRM sync - syncs only new calls from last 30 days.
    Scheduled to run once per day per org.
    """
    return sync_crm_data_task(org_id=org_id, backfill=False)


@shared_task(name="full_crm_backfill")
def full_crm_backfill(org_id: str):
    """
    Full CRM backfill - syncs all historical calls.
    Run manually or when needed.
    """
    return sync_crm_data_task(org_id=org_id, backfill=True)
