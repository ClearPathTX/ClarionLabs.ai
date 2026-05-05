"""
Trial Lifecycle Celery Tasks

Drives the trial dunning ladder: trialing -> grace_period -> trial_expired.

State transitions (`check_trial_expirations`, daily 8 AM UTC):
  - trialing      + trial_ends_at < now  -> grace_period (set grace_ends_at = trial_ends_at + 7d)
  - grace_period  + grace_ends_at < now  -> trial_expired

Reminder ladder:
  - 3 days before trial_ends_at  -> send_trial_reminders          (heads-up, "still have time")
  - 1 day  before trial_ends_at  -> send_dunning_reminders        (last call, "ends tomorrow")
  - On transition into grace     -> sent inline by check_trial_expirations
  - 3 days before grace_ends_at  -> send_dunning_reminders        (final warning, lockout in 3d)
  - On transition into expired   -> sent inline by check_trial_expirations

The dunning reminders run as a separate task from `send_trial_reminders` so
the day-3 heads-up and the urgent day-13 / final-warning paths can have
different cadences and easier kill-switches if copy needs adjusting.
"""
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import Organization, OrganizationMember, User
from app.core.access import GRACE_PERIOD_DAYS


def _resolve_owner(db, org: Organization) -> Optional[User]:
    """Return the active owner User for `org`, or None.

    All trial / grace / expiry emails go to the org owner. If a tenant has
    no active owner (pathological), we skip the email rather than guessing
    a recipient — the worker still flips the state.
    """
    member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.role == 'owner',
            OrganizationMember.status == 'active',
        )
        .first()
    )
    if not member:
        return None
    return db.query(User).filter(User.id == member.user_id).first()


def _owner_label(owner: User) -> str:
    return owner.first_name or owner.full_name or "there"


@celery_app.task(name="check_trial_expirations", bind=True, max_retries=2)
def check_trial_expirations(self):
    """
    Daily state-machine task: advance trial / grace state as deadlines pass.

    Two phases run independently — an org transitions through both during
    the same tick is impossible because grace_ends_at is set 7 days out from
    trial_ends_at, but each phase is a separate query so the second phase
    catches orgs that were flipped to grace_period on a previous tick.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        moved_to_grace = 0
        moved_to_expired = 0

        # ── Phase 1: trialing -> grace_period ─────────────────────────────
        trial_ended = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'trialing',
                Organization.trial_ends_at < now,
            )
            .all()
        )

        for org in trial_ended:
            org.subscription_status = 'grace_period'
            org.grace_ends_at = (org.trial_ends_at or now) + timedelta(days=GRACE_PERIOD_DAYS)
            moved_to_grace += 1
            logger.info(
                f"Trial ended for org {org.id} ({org.name}) — "
                f"entered grace_period, locks {org.grace_ends_at.isoformat()}"
            )

            try:
                owner = _resolve_owner(db, org)
                if owner:
                    from app.services.email_service import email_service
                    email_service.send_grace_started_email(
                        to_email=owner.email,
                        user_name=_owner_label(owner),
                        org_name=org.name,
                        grace_days=GRACE_PERIOD_DAYS,
                    )
            except Exception as e:
                logger.error(f"Failed to send grace_started email for org {org.id}: {e}")

        # ── Phase 2: grace_period -> trial_expired ────────────────────────
        grace_ended = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'grace_period',
                Organization.grace_ends_at < now,
            )
            .all()
        )

        for org in grace_ended:
            org.subscription_status = 'trial_expired'
            moved_to_expired += 1
            logger.info(f"Grace period ended for org {org.id} ({org.name}) — locked")

            try:
                owner = _resolve_owner(db, org)
                if owner:
                    from app.services.email_service import email_service
                    email_service.send_trial_expired_email(
                        to_email=owner.email,
                        user_name=_owner_label(owner),
                        org_name=org.name,
                    )
            except Exception as e:
                logger.error(f"Failed to send trial_expired email for org {org.id}: {e}")

        db.commit()
        logger.info(
            f"Trial state machine: {moved_to_grace} -> grace_period, "
            f"{moved_to_expired} -> trial_expired"
        )
        return {
            "moved_to_grace": moved_to_grace,
            "moved_to_expired": moved_to_expired,
        }

    except Exception as e:
        logger.error(f"check_trial_expirations failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()


@celery_app.task(name="send_trial_reminders", bind=True, max_retries=2)
def send_trial_reminders(self):
    """
    Daily heads-up email at ~3 days before trial expiry.

    Day-1 reminders moved to `send_dunning_reminders` so the urgent paths
    (day-1, day-4-of-grace) share copy + cadence and can be tuned together.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()

        # ~3-day window centered on +3d (between 2.5d and 3.5d from now)
        three_day_start = now + timedelta(days=2, hours=12)
        three_day_end = now + timedelta(days=3, hours=12)

        candidates = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'trialing',
                Organization.trial_ends_at.between(three_day_start, three_day_end),
            )
            .all()
        )

        sent = 0
        for org in candidates:
            days_left = max(1, int((org.trial_ends_at - now).total_seconds() / 86400))
            try:
                owner = _resolve_owner(db, org)
                if not owner:
                    continue
                from app.services.email_service import email_service
                email_service.send_trial_expiring_email(
                    to_email=owner.email,
                    user_name=_owner_label(owner),
                    org_name=org.name,
                    days_remaining=days_left,
                )
                sent += 1
            except Exception as e:
                logger.error(f"Failed to send trial reminder for org {org.id}: {e}")

        logger.info(f"Sent {sent} trial heads-up reminders")
        return {"reminders_sent": sent}

    except Exception as e:
        logger.error(f"send_trial_reminders failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()


@celery_app.task(name="send_dunning_reminders", bind=True, max_retries=2)
def send_dunning_reminders(self):
    """
    Daily urgent dunning emails on the two pinch points before lockout:

      - 1 day before trial_ends_at  ("trial ending tomorrow")
      - 3 days before grace_ends_at ("final warning — 3 days until lockout")

    Each match window is a 24-hour band centered on the target so a single
    daily run covers the full day regardless of when the org's
    `trial_ends_at` / `grace_ends_at` falls within UTC.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()

        # Day-13 of trial: trial_ends_at within (now + 12h, now + 36h)
        one_day_start = now + timedelta(hours=12)
        one_day_end = now + timedelta(days=1, hours=12)

        # Day-4 of grace: grace_ends_at within (now + 60h, now + 84h)
        three_day_start = now + timedelta(days=2, hours=12)
        three_day_end = now + timedelta(days=3, hours=12)

        trial_last_call = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'trialing',
                Organization.trial_ends_at.between(one_day_start, one_day_end),
            )
            .all()
        )

        grace_final_warning = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'grace_period',
                Organization.grace_ends_at.between(three_day_start, three_day_end),
            )
            .all()
        )

        sent = 0
        for org in trial_last_call:
            try:
                owner = _resolve_owner(db, org)
                if not owner:
                    continue
                from app.services.email_service import email_service
                email_service.send_trial_ending_tomorrow_email(
                    to_email=owner.email,
                    user_name=_owner_label(owner),
                    org_name=org.name,
                )
                sent += 1
            except Exception as e:
                logger.error(f"Failed to send trial-ending-tomorrow email for org {org.id}: {e}")

        for org in grace_final_warning:
            days_left = max(
                1,
                int((org.grace_ends_at - now).total_seconds() / 86400),
            )
            try:
                owner = _resolve_owner(db, org)
                if not owner:
                    continue
                from app.services.email_service import email_service
                email_service.send_grace_final_warning_email(
                    to_email=owner.email,
                    user_name=_owner_label(owner),
                    org_name=org.name,
                    days_remaining=days_left,
                )
                sent += 1
            except Exception as e:
                logger.error(f"Failed to send grace final-warning email for org {org.id}: {e}")

        logger.info(
            f"Sent {sent} dunning reminders ("
            f"{len(trial_last_call)} trial day-13, "
            f"{len(grace_final_warning)} grace day-4)"
        )
        return {"reminders_sent": sent}

    except Exception as e:
        logger.error(f"send_dunning_reminders failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()
