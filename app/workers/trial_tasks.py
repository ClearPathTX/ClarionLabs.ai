"""
Trial Expiration Celery Tasks

Handles automatic trial status updates and reminder emails:
- check_trial_expirations: Daily scan to mark expired trials
- send_trial_reminders: Daily emails to orgs nearing expiry
"""
from datetime import datetime, timedelta

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import Organization, OrganizationMember, User


@celery_app.task(name="check_trial_expirations", bind=True, max_retries=2)
def check_trial_expirations(self):
    """
    Daily task: find orgs with expired trials and update their status.

    Runs at 8 AM UTC via Celery Beat.
    """
    db = SessionLocal()
    try:
        expired_orgs = db.query(Organization).filter(
            Organization.subscription_status == 'trialing',
            Organization.trial_ends_at < datetime.utcnow(),
        ).all()

        if not expired_orgs:
            logger.info("No expired trials found")
            return {"expired_count": 0}

        count = 0
        for org in expired_orgs:
            org.subscription_status = 'trial_expired'
            count += 1
            logger.info(f"Trial expired for org {org.id} ({org.name})")

            # Send expiration email to org owner
            try:
                owner_member = db.query(OrganizationMember).filter(
                    OrganizationMember.organization_id == org.id,
                    OrganizationMember.role == 'owner',
                    OrganizationMember.status == 'active',
                ).first()
                if owner_member:
                    owner = db.query(User).filter(User.id == owner_member.user_id).first()
                    if owner:
                        from app.services.email_service import email_service
                        email_service.send_trial_expired_email(
                            to_email=owner.email,
                            user_name=owner.first_name or owner.full_name or "there",
                            org_name=org.name,
                        )
            except Exception as e:
                logger.error(f"Failed to send trial expiry email for org {org.id}: {e}")

        db.commit()
        logger.info(f"Marked {count} orgs as trial_expired")
        return {"expired_count": count}

    except Exception as e:
        logger.error(f"check_trial_expirations failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()


@celery_app.task(name="send_trial_reminders", bind=True, max_retries=2)
def send_trial_reminders(self):
    """
    Daily task: send reminder emails to orgs whose trial is about to expire.

    Sends at 3 days remaining and 1 day remaining.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()

        # Find orgs expiring in ~3 days (between 2.5 and 3.5 days from now)
        three_day_start = now + timedelta(days=2, hours=12)
        three_day_end = now + timedelta(days=3, hours=12)

        # Find orgs expiring in ~1 day (between 0.5 and 1.5 days from now)
        one_day_start = now + timedelta(hours=12)
        one_day_end = now + timedelta(days=1, hours=12)

        reminder_orgs_3d = db.query(Organization).filter(
            Organization.subscription_status == 'trialing',
            Organization.trial_ends_at.between(three_day_start, three_day_end),
        ).all()

        reminder_orgs_1d = db.query(Organization).filter(
            Organization.subscription_status == 'trialing',
            Organization.trial_ends_at.between(one_day_start, one_day_end),
        ).all()

        sent_count = 0
        for org in reminder_orgs_3d + reminder_orgs_1d:
            days_left = max(1, int((org.trial_ends_at - now).total_seconds() / 86400))
            try:
                owner_member = db.query(OrganizationMember).filter(
                    OrganizationMember.organization_id == org.id,
                    OrganizationMember.role == 'owner',
                    OrganizationMember.status == 'active',
                ).first()
                if owner_member:
                    owner = db.query(User).filter(User.id == owner_member.user_id).first()
                    if owner:
                        from app.services.email_service import email_service
                        email_service.send_trial_expiring_email(
                            to_email=owner.email,
                            user_name=owner.first_name or owner.full_name or "there",
                            org_name=org.name,
                            days_remaining=days_left,
                        )
                        sent_count += 1
            except Exception as e:
                logger.error(f"Failed to send trial reminder for org {org.id}: {e}")

        logger.info(f"Sent {sent_count} trial reminder emails")
        return {"reminders_sent": sent_count}

    except Exception as e:
        logger.error(f"send_trial_reminders failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()
