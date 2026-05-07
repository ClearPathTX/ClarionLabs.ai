"""
Trial Lifecycle Celery Tasks

Drives the trial dunning ladder: trialing -> grace_period -> trial_expired.

State transitions (`check_trial_expirations`, daily 8 AM UTC):
  - trialing      + trial_ends_at < now  -> grace_period (set grace_ends_at = trial_ends_at + 7d)
  - grace_period  + grace_ends_at < now  -> trial_expired

Reminder ladder:
  - 3 days before trial_ends_at  -> send_trial_reminders          (heads-up, "still have time")
  - 1 day  before trial_ends_at  -> send_dunning_reminders        (last call, "ends tomorrow")
  - On transition into grace     -> sent post-commit by check_trial_expirations
  - 3 days before grace_ends_at  -> send_dunning_reminders        (final warning, lockout in 3d)
  - On transition into expired   -> sent post-commit by check_trial_expirations

The dunning reminders run as a separate task from `send_trial_reminders` so
the day-3 heads-up and the urgent day-13 / final-warning paths can have
different cadences and easier kill-switches if copy needs adjusting.

State machine ordering: each tick stages all transitions in memory, commits
the batch in one shot, then dispatches emails. If an email send fails the
state stays correct; if a commit fails no emails go out, so a retry never
double-sends. (Sending inline before the commit was the original pattern
and could double-fire emails on rollback — fixed 2026-05-07.)

Idempotency: `send_dunning_reminders` writes `trial_ending_tomorrow_email_at`
or `grace_final_warning_email_at` per org and skips orgs whose last send
sits within the last 20 hours. So a manual run + scheduled tick on the
same UTC day cannot duplicate the email.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from loguru import logger
from sqlalchemy import or_

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import Organization, OrganizationMember, User
from app.core.access import GRACE_PERIOD_DAYS

# Window inside which a recent dunning send blocks a re-send. 20 hours is
# wide enough to absorb a manual run + scheduled tick on the same calendar
# day, and tight enough that the next day's run still fires for orgs whose
# previous send was just over 24h ago.
_DUNNING_DEDUP_HOURS = 20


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

    Two phases run independently — a single org never transitions through
    both during the same tick because grace_ends_at is set 7 days out from
    trial_ends_at, but each phase runs as a separate query so the second
    phase catches orgs that were flipped to grace_period on a previous tick.

    Ordering: stage all transitions in memory + collect emails to send,
    commit the batch, *then* dispatch emails. Sending inline before the
    commit (the original pattern) meant that a rollback on a later iteration
    could leave orgs with emails-already-sent but state-not-updated, which
    would re-trigger duplicate emails on the next tick.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        moved_to_grace = 0
        moved_to_expired = 0
        # (org_id, owner_email, owner_label, org_name) — payloads built
        # against the in-memory state and frozen *before* commit so the
        # post-commit dispatch loop never re-reads from `db`.
        grace_started_payloads: List[Tuple[str, str, str, str]] = []
        trial_expired_payloads: List[Tuple[str, str, str, str]] = []

        # ── Surface pathological orgs (subscription_status='trialing' with
        # NULL trial_ends_at). The Phase 1 query filter `trial_ends_at < now`
        # silently excludes NULLs (SQL standard), so these orgs would sit in
        # `trialing` forever without anyone noticing. Log them so an operator
        # can patch the data.
        null_trial = (
            db.query(Organization.id, Organization.name)
            .filter(
                Organization.subscription_status == 'trialing',
                Organization.trial_ends_at.is_(None),
            )
            .all()
        )
        if null_trial:
            ids = ", ".join(f"{r.id} ({r.name})" for r in null_trial)
            logger.warning(
                f"check_trial_expirations: {len(null_trial)} trialing org(s) "
                f"have NULL trial_ends_at and will never transition: {ids}"
            )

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
            owner = _resolve_owner(db, org)
            if owner:
                grace_started_payloads.append(
                    (org.id, owner.email, _owner_label(owner), org.name)
                )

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
            owner = _resolve_owner(db, org)
            if owner:
                trial_expired_payloads.append(
                    (org.id, owner.email, _owner_label(owner), org.name)
                )

        db.commit()

    except Exception as e:
        logger.error(f"check_trial_expirations failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()

    # ── Post-commit email dispatch ────────────────────────────────────────
    # Run after the transaction closes so an email failure cannot roll back
    # a state transition (and a rolled-back transaction cannot leave behind
    # orphan emails). Imports are lazy so the worker module stays cheap to
    # import in a celery context.
    from app.services.email_service import email_service

    for org_id, to_email, user_name, org_name in grace_started_payloads:
        try:
            email_service.send_grace_started_email(
                to_email=to_email,
                user_name=user_name,
                org_name=org_name,
                grace_days=GRACE_PERIOD_DAYS,
            )
        except Exception as e:
            logger.error(f"Failed to send grace_started email for org {org_id}: {e}")

    for org_id, to_email, user_name, org_name in trial_expired_payloads:
        try:
            email_service.send_trial_expired_email(
                to_email=to_email,
                user_name=user_name,
                org_name=org_name,
            )
        except Exception as e:
            logger.error(f"Failed to send trial_expired email for org {org_id}: {e}")

    logger.info(
        f"Trial state machine: {moved_to_grace} -> grace_period, "
        f"{moved_to_expired} -> trial_expired"
    )
    return {
        "moved_to_grace": moved_to_grace,
        "moved_to_expired": moved_to_expired,
    }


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

    Per-email idempotency comes from `trial_ending_tomorrow_email_at` and
    `grace_final_warning_email_at` on Organization: an org whose timestamp
    sits within the last 20 hours is skipped, so a manual run + scheduled
    tick on the same UTC day cannot duplicate-send. The timestamp is
    written + committed *before* the email goes out so a rollback on a
    later org cannot leave a sent email behind.
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        dedup_threshold = now - timedelta(hours=_DUNNING_DEDUP_HOURS)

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
                or_(
                    Organization.trial_ending_tomorrow_email_at.is_(None),
                    Organization.trial_ending_tomorrow_email_at < dedup_threshold,
                ),
            )
            .all()
        )

        grace_final_warning = (
            db.query(Organization)
            .filter(
                Organization.subscription_status == 'grace_period',
                Organization.grace_ends_at.between(three_day_start, three_day_end),
                or_(
                    Organization.grace_final_warning_email_at.is_(None),
                    Organization.grace_final_warning_email_at < dedup_threshold,
                ),
            )
            .all()
        )

        # (org_id, owner_email, owner_label, org_name, days_left_or_None)
        # Built before commit so the post-commit dispatch loop is self-contained.
        trial_payloads: List[Tuple[str, str, str, str, Optional[int]]] = []
        for org in trial_last_call:
            owner = _resolve_owner(db, org)
            if not owner:
                continue
            org.trial_ending_tomorrow_email_at = now
            trial_payloads.append(
                (org.id, owner.email, _owner_label(owner), org.name, None)
            )

        grace_payloads: List[Tuple[str, str, str, str, Optional[int]]] = []
        for org in grace_final_warning:
            owner = _resolve_owner(db, org)
            if not owner:
                continue
            org.grace_final_warning_email_at = now
            days_left = max(
                1,
                int((org.grace_ends_at - now).total_seconds() / 86400),
            )
            grace_payloads.append(
                (org.id, owner.email, _owner_label(owner), org.name, days_left)
            )

        db.commit()

    except Exception as e:
        logger.error(f"send_dunning_reminders failed: {e}", exc_info=True)
        db.rollback()
        raise self.retry(exc=e, countdown=60)
    finally:
        db.close()

    # ── Post-commit dispatch ──────────────────────────────────────────────
    from app.services.email_service import email_service

    sent = 0
    for org_id, to_email, user_name, org_name, _days in trial_payloads:
        try:
            email_service.send_trial_ending_tomorrow_email(
                to_email=to_email,
                user_name=user_name,
                org_name=org_name,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Failed to send trial-ending-tomorrow email for org {org_id}: {e}")

    for org_id, to_email, user_name, org_name, days_left in grace_payloads:
        try:
            email_service.send_grace_final_warning_email(
                to_email=to_email,
                user_name=user_name,
                org_name=org_name,
                days_remaining=days_left,
            )
            sent += 1
        except Exception as e:
            logger.error(f"Failed to send grace final-warning email for org {org_id}: {e}")

    logger.info(
        f"Sent {sent} dunning reminders ("
        f"{len(trial_payloads)} trial day-13, "
        f"{len(grace_payloads)} grace day-4)"
    )
    return {"reminders_sent": sent}
