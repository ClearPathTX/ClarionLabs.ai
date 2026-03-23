"""
GDPR/CCPA Deletion Celery Tasks

Handles reminder emails for users with pending deletion requests:
- send_deletion_reminders: Daily reminders to users nearing deletion

Note: Actual data purge task is not yet implemented — deletion strategy is
still being finalized. Only the request tracking and reminder flow is active.
"""
from datetime import datetime, timedelta

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import User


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