"""
Celery tasks for activity monitoring

Tasks:
- batch_insert_activities: Bulk insert queued activity logs
- cleanup_old_activities: Archive/delete old activity data
- generate_daily_report: Generate daily activity summary
"""
import json
import os
from datetime import datetime, timedelta
from typing import List, Dict, Any
from loguru import logger
import redis

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.activity_models import UserActivity, SecurityEvent
from app.services.activity_service import ActivityService


# Redis connection for activity queue
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
ACTIVITY_QUEUE_KEY = "activity_queue"


def get_redis_client():
    """Get Redis client with fallback"""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


redis_client = get_redis_client()


def queue_activity_for_batch_insert(activity_data: Dict[str, Any]) -> bool:
    """
    Queue an activity record for batch insertion.
    Called from middleware to avoid blocking requests.

    Args:
        activity_data: Activity data dictionary

    Returns:
        True if queued successfully
    """
    if not redis_client:
        return False

    try:
        redis_client.lpush(ACTIVITY_QUEUE_KEY, json.dumps(activity_data))
        return True
    except Exception as e:
        logger.warning(f"Failed to queue activity: {e}")
        return False


@celery_app.task(name='app.workers.activity_tasks.batch_insert_activities')
def batch_insert_activities(batch_size: int = 100) -> Dict[str, Any]:
    """
    Process queued activities and batch insert to database.

    This task runs every 30 seconds to collect queued activity logs
    and insert them in bulk for efficiency.

    Args:
        batch_size: Maximum number of activities to process per run

    Returns:
        Result dict with inserted count
    """
    if not redis_client:
        logger.warning("Redis unavailable, skipping batch insert")
        return {"status": "skipped", "reason": "redis_unavailable"}

    db = get_unscoped_session()

    try:
        # Pop items from queue
        activities = []
        for _ in range(batch_size):
            data = redis_client.rpop(ACTIVITY_QUEUE_KEY)
            if not data:
                break
            try:
                activities.append(json.loads(data))
            except json.JSONDecodeError:
                continue

        if not activities:
            return {"status": "success", "inserted": 0}

        # Batch insert
        inserted = ActivityService.batch_log_activities(db, activities)

        logger.info(f"Batch inserted {inserted} activity records")
        return {"status": "success", "inserted": inserted}

    except Exception as e:
        logger.error(f"Batch insert failed: {e}")
        return {"status": "error", "error": str(e)}

    finally:
        db.close()


@celery_app.task(name='app.workers.activity_tasks.cleanup_old_activities')
def cleanup_old_activities(retention_days: int = 90) -> Dict[str, Any]:
    """
    Clean up activity records older than retention period.

    This task runs weekly (Sunday 3 AM) to:
    1. Delete old user_activities records (default 90 days)
    2. Optionally archive to cold storage before deletion

    Args:
        retention_days: Number of days to retain (default 90)

    Returns:
        Result dict with deleted counts
    """
    logger.info(f"Starting activity cleanup (retention: {retention_days} days)")

    db = get_unscoped_session()

    try:
        # Calculate cutoff date
        cutoff_date = datetime.utcnow() - timedelta(days=retention_days)

        # Count records to delete
        to_delete = (
            db.query(UserActivity)
            .filter(UserActivity.created_at < cutoff_date)
            .count()
        )

        if to_delete == 0:
            logger.info("No old activities to clean up")
            return {"status": "success", "deleted": 0}

        logger.info(f"Found {to_delete} activities to delete (older than {cutoff_date})")

        # Delete in batches to avoid lock issues
        batch_size = 10000
        total_deleted = 0

        while total_deleted < to_delete:
            # Select IDs first, then delete — .limit().delete() is not supported
            ids_to_delete = [
                row[0]
                for row in db.query(UserActivity.id)
                .filter(UserActivity.created_at < cutoff_date)
                .limit(batch_size)
                .all()
            ]
            if not ids_to_delete:
                break

            deleted = (
                db.query(UserActivity)
                .filter(UserActivity.id.in_(ids_to_delete))
                .delete(synchronize_session=False)
            )
            db.commit()
            total_deleted += deleted

            if deleted < batch_size:
                break

            logger.info(f"Deleted batch: {total_deleted}/{to_delete}")

        logger.info(f"Activity cleanup complete: {total_deleted} records deleted")
        return {"status": "success", "deleted": total_deleted}

    except Exception as e:
        logger.error(f"Activity cleanup failed: {e}")
        db.rollback()
        return {"status": "error", "error": str(e)}

    finally:
        db.close()


@celery_app.task(name='app.workers.activity_tasks.cleanup_old_security_events')
def cleanup_old_security_events(retention_days: int = 365) -> Dict[str, Any]:
    """
    Clean up resolved security events older than retention period.

    Security events have longer retention (1 year default) for compliance.
    Only resolved events are deleted.

    Args:
        retention_days: Number of days to retain (default 365)

    Returns:
        Result dict with deleted counts
    """
    logger.info(f"Starting security event cleanup (retention: {retention_days} days)")

    db = get_unscoped_session()

    try:
        cutoff_date = datetime.utcnow() - timedelta(days=retention_days)

        # Only delete resolved events
        deleted = (
            db.query(SecurityEvent)
            .filter(
                SecurityEvent.created_at < cutoff_date,
                SecurityEvent.is_resolved == True,
            )
            .delete(synchronize_session=False)
        )
        db.commit()

        logger.info(f"Security event cleanup complete: {deleted} records deleted")
        return {"status": "success", "deleted": deleted}

    except Exception as e:
        logger.error(f"Security event cleanup failed: {e}")
        db.rollback()
        return {"status": "error", "error": str(e)}

    finally:
        db.close()


@celery_app.task(name='app.workers.activity_tasks.generate_daily_report')
def generate_daily_report() -> Dict[str, Any]:
    """
    Generate daily activity and security report.

    This task runs daily at 1 AM to:
    1. Summarize previous day's activity
    2. Count security events
    3. Log the report (can be extended to send emails)

    Returns:
        Daily report dict
    """
    logger.info("Generating daily activity report")

    db = get_unscoped_session()

    try:
        yesterday = datetime.utcnow() - timedelta(days=1)
        yesterday_start = yesterday.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_end = yesterday_start + timedelta(days=1)

        # Activity stats
        total_requests = (
            db.query(UserActivity)
            .filter(
                UserActivity.created_at >= yesterday_start,
                UserActivity.created_at < yesterday_end,
            )
            .count()
        )

        unique_users = (
            db.query(UserActivity.user_id)
            .filter(
                UserActivity.created_at >= yesterday_start,
                UserActivity.created_at < yesterday_end,
                UserActivity.user_id.isnot(None),
            )
            .distinct()
            .count()
        )

        # Security stats
        security_events = (
            db.query(SecurityEvent)
            .filter(
                SecurityEvent.created_at >= yesterday_start,
                SecurityEvent.created_at < yesterday_end,
            )
            .count()
        )

        high_severity_events = (
            db.query(SecurityEvent)
            .filter(
                SecurityEvent.created_at >= yesterday_start,
                SecurityEvent.created_at < yesterday_end,
                SecurityEvent.severity.in_(['high', 'critical']),
            )
            .count()
        )

        report = {
            "date": yesterday_start.strftime("%Y-%m-%d"),
            "activity": {
                "total_requests": total_requests,
                "unique_users": unique_users,
            },
            "security": {
                "total_events": security_events,
                "high_severity": high_severity_events,
            },
            "generated_at": datetime.utcnow().isoformat(),
        }

        logger.info(f"Daily report for {report['date']}: {total_requests} requests, {unique_users} users, {security_events} security events")

        return report

    except Exception as e:
        logger.error(f"Daily report generation failed: {e}")
        return {"status": "error", "error": str(e)}

    finally:
        db.close()
