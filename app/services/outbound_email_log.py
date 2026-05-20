"""OutboundEmailLog writer.

Single responsibility: persist one row per EmailService.send_email() attempt
so we can answer "did user X get the password-reset email at HH:MM" from
our own data, even when AWS_SES_CONFIGURATION_SET is unset and no SES SNS
events flow back.

Opens a short-lived session — safe to call from request handlers, Celery
tasks, and FastAPI BackgroundTasks. Failures are swallowed: an audit-write
failure must never block (or change the return value of) the underlying
email send. The send already happened; failing the log row instead would
flip a successful send into a reported failure, which is worse than
losing an audit entry.
"""
from __future__ import annotations

from typing import Optional

from loguru import logger
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import OutboundEmailLog


def log_email_attempt(
    *,
    to_email: str,
    subject: str,
    status: str,  # sent | failed | suppressed
    attempts: int,
    template_name: Optional[str] = None,
    error_message: Optional[str] = None,
    has_attachment: bool = False,
    body_sha256: Optional[str] = None,
    organization_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> None:
    """Insert one OutboundEmailLog row. Never raises."""
    db = SessionLocal()
    try:
        row = OutboundEmailLog(
            to_email=(to_email or "")[:320].lower(),
            subject=(subject or "")[:998],
            template_name=(template_name or None),
            status=status,
            attempts=attempts,
            error_message=error_message,
            has_attachment=has_attachment,
            body_sha256=body_sha256,
            organization_id=organization_id,
            user_id=user_id,
        )
        db.add(row)
        db.commit()
    except SQLAlchemyError as e:
        # Audit-write failures must not flip a successful send into a
        # failure-shaped result. Log and move on.
        db.rollback()
        logger.error(f"OutboundEmailLog insert failed for {to_email}: {e}")
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected OutboundEmailLog error for {to_email}: {e}")
    finally:
        db.close()
