"""
CRM Notification Celery Tasks — periodic checks for overdue tasks and stale leads.

Scheduled via celery beat in celery_app.py.
"""

from datetime import datetime, date, timedelta

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import Task, CRMEnhancement, User, OrganizationMember
from app.services.crm_notification_service import notify_crm_event
from app.services.cache_service import get_redis_client
from sqlalchemy import or_

# Redis TTL for per-entity notification dedup keys (23 hours so one notification per day).
_NOTIFY_TTL = 23 * 60 * 60


def _already_notified(redis_client, key: str) -> bool:
    """Return True if this key was set in Redis, meaning we already notified today."""
    if redis_client is None:
        return False
    try:
        return bool(redis_client.get(key))
    except Exception:
        return False


def _mark_notified(redis_client, key: str) -> None:
    """Set the dedup key with a 23-hour TTL. Silently ignores Redis errors."""
    if redis_client is None:
        return
    try:
        redis_client.setex(key, _NOTIFY_TTL, "1")
    except Exception:
        pass


@celery_app.task(name="check_crm_overdue_tasks")
def check_crm_overdue_tasks():
    """Check for overdue tasks and notify assignees. Runs hourly."""
    db = SessionLocal()
    redis = get_redis_client()
    try:
        today = date.today()

        overdue_tasks = (
            db.query(Task)
            .filter(
                Task.is_deleted == False,
                Task.status != 'done',
                Task.due_date < today,
                Task.assignee_id.isnot(None),
            )
            .all()
        )

        notified = skipped = 0
        for task in overdue_tasks:
            dedup_key = f"crm:task_overdue_notified:{task.id}"
            if _already_notified(redis, dedup_key):
                skipped += 1
                continue

            notify_crm_event(
                db, task.organization_id,
                event_type="task_overdue",
                target_user_id=task.assignee_id,
                title="Overdue Task",
                message=f"Task '{task.task_text[:80]}' was due {task.due_date}",
                extra_data={"task_id": task.id, "lead_id": task.lead_id, "contact_id": task.contact_id},
            )
            _mark_notified(redis, dedup_key)
            notified += 1

        if notified:
            db.commit()
        logger.info(f"check_crm_overdue_tasks: notified={notified} skipped={skipped}")

    except Exception as e:
        logger.error(f"check_crm_overdue_tasks failed: {e}")
        db.rollback()
    finally:
        db.close()


@celery_app.task(name="check_crm_stale_leads")
def check_crm_stale_leads():
    """Check for leads with no activity in 7+ days and notify owners. Runs daily at 7 AM."""
    db = SessionLocal()
    redis = get_redis_client()
    try:
        stale_cutoff = datetime.utcnow() - timedelta(days=7)

        stale_leads = (
            db.query(CRMEnhancement)
            .filter(
                or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
                CRMEnhancement.status.notin_(['admitted', 'disqualified', 'closed_lost']),
                CRMEnhancement.assigned_to_user_id.isnot(None),
                or_(
                    CRMEnhancement.last_activity_at < stale_cutoff,
                    CRMEnhancement.last_activity_at.is_(None),
                ),
            )
            .limit(500)  # cap per run
            .all()
        )

        notified = skipped = 0
        for lead in stale_leads:
            dedup_key = f"crm:stale_notified:{lead.id}"
            if _already_notified(redis, dedup_key):
                skipped += 1
                continue

            name = lead.contact_name or lead.patient_name or f"Lead #{lead.id}"
            days_stale = (datetime.utcnow() - lead.last_activity_at).days if lead.last_activity_at else "7+"

            notify_crm_event(
                db, lead.organization_id,
                event_type="no_activity",
                target_user_id=lead.assigned_to_user_id,
                title="Stale Lead",
                message=f"No activity on {name} for {days_stale} days",
                extra_data={"lead_id": lead.id},
            )
            _mark_notified(redis, dedup_key)
            notified += 1

        if notified:
            db.commit()
        logger.info(f"check_crm_stale_leads: notified={notified} skipped={skipped}")

    except Exception as e:
        logger.error(f"check_crm_stale_leads failed: {e}")
        db.rollback()
    finally:
        db.close()
