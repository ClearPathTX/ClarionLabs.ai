"""
Onboarding Email Drip Sequence

Daily Celery Beat task that sends onboarding emails to new SaaS orgs
over their first 10 days:
  Day 0: Welcome (sent inline during registration, not here)
  Day 1: Connect platforms
  Day 3: Invite team
  Day 5: First insights ready
  Day 7: Power features
  Day 10: Check-in

State tracked in org.settings.onboarding.emails_sent (JSONB).
Days 12/14 handled by trial_tasks.py trial reminder emails.
"""
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy.orm import attributes

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.services.cache_service import get_redis_client
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    OrganizationOAuthConnection,
    DataSyncJob,
    User,
)

# Drip schedule: day_number -> email method name on EmailService
DRIP_SCHEDULE = {
    1: "send_connect_platforms_email",
    3: "send_invite_team_email",
    5: "send_first_insights_email",
    7: "send_power_features_email",
    10: "send_checkin_email",
}

# Emails that need org_name as a parameter
NEEDS_ORG_NAME = {"send_invite_team_email", "send_checkin_email"}


def _should_skip(day: int, org, db) -> bool:
    """Check skip conditions for a specific drip day."""
    if day == 1:
        # Skip if org already has a connected platform
        has_connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org.id,
            OrganizationOAuthConnection.is_connected.is_(True),
        ).first()
        if has_connection:
            logger.debug(f"Org {org.id}: skipping Day 1 (platform already connected)")
            return True

    elif day == 5:
        # Skip if no completed sync jobs — insights aren't ready yet
        has_sync = db.query(DataSyncJob).filter(
            DataSyncJob.organization_id == org.id,
            DataSyncJob.status == "completed",
        ).first()
        if not has_sync:
            logger.debug(f"Org {org.id}: skipping Day 5 (no completed sync)")
            return True

    elif day == 10:
        # Skip internal orgs (subscription_tier == 'internal')
        if getattr(org, "subscription_tier", None) == "internal":
            logger.debug(f"Org {org.id}: skipping Day 10 (internal org)")
            return True

    return False


def _get_org_owner(db, org_id: str):
    """Find the owner user for an org. Returns (user, member) or (None, None)."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.role == "owner",
        OrganizationMember.status == "active",
    ).first()
    if not member:
        return None, None
    user = db.query(User).filter(User.id == member.user_id).first()
    return user, member


@celery_app.task(name="process_onboarding_drip_emails", bind=True, max_retries=2)
def process_onboarding_drip_emails(self):
    """
    Daily task: send onboarding drip emails to orgs in their first 10 days.

    Runs at 9 AM UTC via Celery Beat.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        cutoff = now - timedelta(days=11)

        # Find orgs created within the last 11 days that are trialing or active
        orgs = db.query(Organization).filter(
            Organization.subscription_status.in_(["trialing", "active"]),
            Organization.created_at >= cutoff,
        ).all()

        if not orgs:
            logger.info("No orgs eligible for onboarding drip emails")
            return {"emails_sent": 0, "orgs_checked": 0}

        from app.services.email_service import email_service

        sent_count = 0
        for org in orgs:
            try:
                day = (now - org.created_at).days
                if day not in DRIP_SCHEDULE:
                    continue

                # Check if already sent (durable record, lives in org.settings)
                org_settings = org.settings or {}
                onboarding = org_settings.get("onboarding", {})
                emails_sent = onboarding.get("emails_sent", {})
                day_key = f"day_{day}"

                if day_key in emails_sent:
                    continue

                # Check skip conditions
                if _should_skip(day, org, db):
                    continue

                # Concurrency guard (R5): the JSONB check above is the durable
                # "did we send" record, but it's updated AFTER the send. Two
                # workers (or a Celery retry inside max_retries window) can both
                # see day_key absent and both fire the email. Claim a Redis
                # lock BEFORE the send so retries within the 25h window short-
                # circuit. Lock auto-expires so a real crash mid-send doesn't
                # permanently wedge tomorrow's cycle.
                drip_lock_key = f"onboarding_drip:{org.id}:{day_key}"
                redis_client = get_redis_client()
                if redis_client is not None:
                    try:
                        # SET NX EX is the atomic claim — only one caller wins.
                        # 25h covers the daily beat cadence with slop.
                        acquired = redis_client.set(drip_lock_key, "1", nx=True, ex=90_000)
                        if not acquired:
                            logger.info(
                                f"Org {org.id}: {day_key} drip already in flight "
                                "(another worker holds the lock); skipping"
                            )
                            continue
                    except Exception as e:
                        # Fail open — Redis hiccup must not block onboarding mail.
                        logger.warning(f"drip lock claim failed for {drip_lock_key}: {e}")

                # Find org owner
                owner, _ = _get_org_owner(db, org.id)
                if not owner:
                    logger.warning(f"Org {org.id}: no owner found, skipping drip email")
                    continue

                # Send the email
                method_name = DRIP_SCHEDULE[day]
                send_method = getattr(email_service, method_name)

                kwargs = {
                    "to_email": owner.email,
                    "user_name": owner.first_name or owner.full_name or "there",
                }
                if method_name in NEEDS_ORG_NAME:
                    kwargs["org_name"] = org.name or "your organization"

                success = send_method(**kwargs)

                if success:
                    # Update emails_sent in org settings
                    emails_sent[day_key] = now.isoformat()
                    onboarding["emails_sent"] = emails_sent
                    org_settings["onboarding"] = onboarding
                    org.settings = org_settings
                    # Force SQLAlchemy to detect JSONB mutation
                    attributes.flag_modified(org, "settings")
                    db.commit()
                    sent_count += 1
                    logger.info(
                        f"Sent Day {day} onboarding email ({method_name}) "
                        f"to {owner.email} for org {org.id}"
                    )

            except Exception as e:
                logger.error(f"Failed to process drip email for org {org.id}: {e}")
                db.rollback()

        logger.info(f"Onboarding drip: sent {sent_count} emails, checked {len(orgs)} orgs")
        return {"emails_sent": sent_count, "orgs_checked": len(orgs)}

    except Exception as e:
        logger.error(f"process_onboarding_drip_emails failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()