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
def sync_crm_data_task(backfill=False):
    """
    Celery task to sync CRM data from call_level_data

    Args:
        backfill: If True, sync all calls. If False, only sync new calls (last 30 days).

    Returns:
        dict: Summary of sync operation
    """
    try:
        logger.info(f"Starting CRM sync task (backfill={backfill})...")

        synced_count = sync_calls_to_crm(backfill=backfill, dry_run=False)

        logger.success(f"CRM sync task completed! Synced {synced_count} records.")

        return {
            "success": True,
            "synced_count": synced_count,
            "mode": "backfill" if backfill else "incremental"
        }

    except Exception as e:
        logger.error(f"CRM sync task failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@shared_task(name="daily_crm_sync")
def daily_crm_sync():
    """
    Daily CRM sync - syncs only new calls from last 30 days
    Scheduled to run once per day
    """
    return sync_crm_data_task(backfill=False)


@shared_task(name="full_crm_backfill")
def full_crm_backfill():
    """
    Full CRM backfill - syncs all historical calls
    Run manually or when needed
    """
    return sync_crm_data_task(backfill=True)
