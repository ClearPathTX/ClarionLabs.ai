"""Email suppression list helpers.

Two responsibilities:
  1. is_suppressed(email): consulted by EmailService.send_email() before every
     outbound message. Single indexed lookup; opens a fresh session because
     EmailService is not request-scoped (used from request handlers, Celery
     tasks, and FastAPI BackgroundTasks).
  2. add_suppression(...): called by the SES webhook when a permanent bounce
     or complaint comes in. Idempotent on the unique (email) index.

Suppression is global (no organization_id) — SES treats us as one sending
account and we do not partition reputation per tenant.
"""
from __future__ import annotations

from typing import Literal, Optional
from uuid import uuid4

from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import EmailSuppression

SuppressionReason = Literal["hard_bounce", "complaint", "manual"]


def is_suppressed(email: str) -> bool:
    """Return True if the address is on the suppression list.

    Opens a short-lived session — safe to call from anywhere (request handler,
    Celery task, BackgroundTasks). Returns False on lookup failure rather than
    raising, so a transient DB hiccup never blocks email sending.
    """
    if not email:
        return False
    normalized = email.strip().lower()
    db = SessionLocal()
    try:
        return db.query(EmailSuppression).filter(EmailSuppression.email == normalized).first() is not None
    except Exception as e:
        logger.error(f"is_suppressed lookup failed for {email}: {e}")
        return False
    finally:
        db.close()


def add_suppression(
    db: Session,
    email: str,
    reason: SuppressionReason,
    source_event_id: Optional[str] = None,
) -> EmailSuppression:
    """Insert (or return existing) suppression row for an address.

    Idempotent: if the address is already suppressed, returns the existing row
    without raising. Caller is responsible for committing the surrounding
    transaction.
    """
    normalized = email.strip().lower()
    existing = db.query(EmailSuppression).filter(EmailSuppression.email == normalized).first()
    if existing:
        return existing

    row = EmailSuppression(
        id=str(uuid4()),
        email=normalized,
        reason=reason,
        source_event_id=source_event_id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        # Race: another transaction inserted the same address between our read
        # and our flush. Roll back this insert and return the now-visible row.
        db.rollback()
        return db.query(EmailSuppression).filter(EmailSuppression.email == normalized).one()
    logger.info(f"Email suppression added: {normalized} (reason={reason})")
    return row
