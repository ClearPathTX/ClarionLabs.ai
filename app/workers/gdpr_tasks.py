"""
GDPR/CCPA Deletion Celery Tasks

Handles automated purge of expired deletion requests and reminder emails:
- process_pending_deletions: Daily purge of users past their grace period
- send_deletion_reminders: Daily reminders to users nearing deletion
"""
from datetime import datetime, timedelta

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import User


@celery_app.task(name="process_pending_deletions", bind=True, max_retries=2)
def process_pending_deletions(self):
    """
    Daily task: purge users whose deletion grace period has expired.

    Runs at 2:30 AM UTC via Celery Beat.
    """
    db = SessionLocal()
    try:
        expired_users = db.query(User).filter(
            User.deletion_status == 'pending',
            User.deletion_scheduled_for <= datetime.utcnow(),
        ).all()

        if not expired_users:
            logger.info("No expired deletion requests found")
            return {"purged_count": 0}

        from app.services import gdpr_service
        from app.services.audit_service import log_audit, ACTION_DELETE

        purged = 0
        for user in expired_users:
            try:
                user_id = user.id
                logger.info(f"Purging user {user_id} (deletion scheduled for {user.deletion_scheduled_for})")

                summary = gdpr_service.purge_user(db, user)
                log_audit(db, "system", None, ACTION_DELETE, "user_purge_automated",
                          resource_id=str(user_id), changes={"summary": summary})
                db.commit()
                purged += 1

                logger.info(f"User {user_id} purged successfully")
            except Exception as e:
                db.rollback()
                logger.error(f"Failed to purge user {user.id}: {e}")

        logger.info(f"Processed pending deletions: {purged}/{len(expired_users)} purged")
        return {"purged_count": purged, "total_expired": len(expired_users)}

    except Exception as e:
        logger.error(f"process_pending_deletions failed: {e}")
        raise self.retry(exc=e, countdown=300)
    finally:
        db.close()


@celery_app.task(name="send_deletion_reminders", bind=True, max_retries=2)
def send_deletion_reminders(self):
    """
    Daily task: send reminder emails to users whose deletion is within 7 days.

    Runs at 9:00 AM UTC via Celery Beat.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        reminder_cutoff = now + timedelta(days=7)

        users_nearing_deletion = db.query(User).filter(
            User.deletion_status == 'pending',
            User.deletion_scheduled_for > now,
            User.deletion_scheduled_for <= reminder_cutoff,
        ).all()

        if not users_nearing_deletion:
            logger.info("No deletion reminders to send")
            return {"reminders_sent": 0}

        from app.services.email_service import email_service

        sent = 0
        for user in users_nearing_deletion:
            try:
                days_remaining = (user.deletion_scheduled_for - now).days
                if days_remaining < 1:
                    days_remaining = 1

                email_service.send_deletion_reminder_email(
                    to_email=user.email,
                    user_name=user.first_name or user.full_name or "there",
                    days_remaining=days_remaining,
                )
                sent += 1
                logger.info(f"Sent deletion reminder to user {user.id} ({days_remaining} days remaining)")
            except Exception as e:
                logger.error(f"Failed to send deletion reminder to user {user.id}: {e}")

        logger.info(f"Sent {sent}/{len(users_nearing_deletion)} deletion reminders")
        return {"reminders_sent": sent}

    except Exception as e:
        logger.error(f"send_deletion_reminders failed: {e}")
        raise self.retry(exc=e, countdown=300)
    finally:
        db.close()
