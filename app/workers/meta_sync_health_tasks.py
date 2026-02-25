"""
Celery tasks for Meta leads sync health monitoring.

Monitors the meta_leads_sync_tasks.sync_meta_leads Celery Beat task that
runs every 60 seconds to pull leads from Meta Lead Ads. If the sync has
not run successfully within STALE_THRESHOLD_MINUTES, alerts org admins
via in-app notifications with 6-hour dedup.

The sync task writes a Redis heartbeat key (meta_sync:last_run_at) on every
successful run. This task reads that key to determine health status.
"""

import os
from datetime import datetime, timedelta
from typing import Optional

import redis
from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    Notification,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# Alert if sync hasn't run successfully in this many minutes (should run every 1 min)
STALE_THRESHOLD_MINUTES = int(os.getenv("META_SYNC_STALE_THRESHOLD_MINUTES", "5"))
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

REDIS_KEY_LAST_RUN = "meta_sync:last_run_at"
REDIS_KEY_LAST_SYNCED = "meta_sync:last_run_synced"
REDIS_KEY_LAST_STATUS = "meta_sync:last_run_status"


# ---------------------------------------------------------------------------
# Redis helpers
# ---------------------------------------------------------------------------
def _get_redis():
    """Get Redis client with graceful fallback."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _get_last_run_ts(r) -> Optional[datetime]:
    """Read last successful sync timestamp from Redis."""
    val = r.get(REDIS_KEY_LAST_RUN)
    if val:
        return datetime.utcfromtimestamp(int(val))
    return None


# ---------------------------------------------------------------------------
# Notification helpers
# ---------------------------------------------------------------------------
def _get_org_admin_user_ids(org_id: str, db) -> list:
    """Get user IDs for org owners and admins."""
    members = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == "active",
        OrganizationMember.role.in_(["owner", "admin"]),
    ).all()
    return [m.user_id for m in members]


def _has_recent_notification(db, user_id: int, notification_type: str, hours: int = 6) -> bool:
    """Check if user already received this notification type recently (dedup)."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    existing = db.query(Notification.id).filter(
        Notification.user_id == user_id,
        Notification.notification_type == notification_type,
        Notification.created_at >= cutoff,
    ).first()
    return existing is not None


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------
@celery_app.task(name="app.workers.meta_sync_health_tasks.check_meta_sync_health")
def check_meta_sync_health():
    """
    Periodic Meta leads sync health check (every 15 minutes).

    1. Read meta_sync:last_run_at from Redis (written by sync_meta_leads on success)
    2. If older than STALE_THRESHOLD_MINUTES, the sync task has stalled
    3. Alert org admins via in-app notification (6-hour dedup)
    """
    r = _get_redis()
    if not r:
        logger.warning("Redis unavailable, skipping Meta sync health check")
        return {"status": "skipped", "reason": "redis_unavailable"}

    last_run = _get_last_run_ts(r)
    now = datetime.utcnow()

    if last_run is None:
        # No heartbeat yet — could be a fresh deployment or Redis was cleared
        logger.info("Meta sync health: no heartbeat recorded yet (fresh deployment?)")
        return {"status": "no_data"}

    stale_minutes = (now - last_run).total_seconds() / 60
    last_synced = r.get(REDIS_KEY_LAST_SYNCED) or "unknown"
    last_status = r.get(REDIS_KEY_LAST_STATUS) or "unknown"

    logger.info(
        f"Meta sync health: last run {stale_minutes:.1f}m ago "
        f"(status={last_status}, synced={last_synced})"
    )

    if stale_minutes < STALE_THRESHOLD_MINUTES:
        return {
            "status": "healthy",
            "last_run_at": last_run.isoformat(),
            "stale_minutes": round(stale_minutes, 1),
            "last_synced": last_synced,
        }

    # ------------------------------------------------------------------
    # STALE — sync task has stopped running
    # ------------------------------------------------------------------
    logger.warning(
        f"Meta leads sync stalled: no successful run in {stale_minutes:.1f} minutes "
        f"(threshold: {STALE_THRESHOLD_MINUTES}m). Last run: {last_run.isoformat()}"
    )

    _notify_admins(stale_minutes, last_run, last_synced)

    return {
        "status": "stale",
        "last_run_at": last_run.isoformat(),
        "stale_minutes": round(stale_minutes, 1),
        "last_synced": last_synced,
    }


def _notify_admins(stale_minutes: float, last_run: datetime, last_synced: str):
    """Create in-app notifications for org admins about stalled sync."""
    db = SessionLocal()
    try:
        orgs = db.query(Organization).filter(
            Organization.subscription_status == "active"
        ).all()

        severity = "warning" if stale_minutes < 30 else "critical"

        notified = 0
        for org in orgs:
            admin_ids = _get_org_admin_user_ids(org.id, db)
            for uid in admin_ids:
                if _has_recent_notification(db, uid, "meta_sync_health", hours=6):
                    continue

                notification = Notification(
                    organization_id=org.id,
                    user_id=uid,
                    title="Meta Leads Sync Alert",
                    message=(
                        f"Meta leads sync has not run in {int(stale_minutes)} minutes "
                        f"(last run: {last_run.strftime('%b %d %H:%M UTC')}, "
                        f"last synced: {last_synced} leads). "
                        f"New leads may be delayed. Check Celery worker health."
                    ),
                    notification_type="meta_sync_health",
                    severity=severity,
                    extra_data={
                        "stale_minutes": round(stale_minutes, 1),
                        "last_run_at": last_run.isoformat(),
                        "last_synced": last_synced,
                    },
                )
                db.add(notification)
                notified += 1

        db.commit()
        logger.info(f"Meta sync health: notified {notified} admins across {len(orgs)} orgs")

    except Exception as e:
        db.rollback()
        logger.error(f"Meta sync health notification failed: {e}")
        raise
    finally:
        db.close()
