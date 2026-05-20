"""Per-org sender resolution (R4 groundwork).

Returns (from_email, from_name, reply_to) for a given organization, falling
back to the env-level FROM_EMAIL / FROM_NAME when no verified override
exists. Caller passes the resolved tuple to EmailService.

Verified-only gate: we ONLY return the org override when
verification_status='verified'. Otherwise SES will reject the send (unverified
identity → 554 Message rejected: Email address is not verified), so it's
safer to silently fall back to the global default until DKIM/domain
verification is complete.
"""
from __future__ import annotations

from typing import Optional, Tuple

from loguru import logger

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import OrganizationEmailSettings


def _defaults() -> Tuple[str, str, Optional[str]]:
    return settings.FROM_EMAIL, settings.FROM_NAME, None


def get_org_sender(organization_id: Optional[str]) -> Tuple[str, str, Optional[str]]:
    """Returns (from_email, from_name, reply_to_email or None).

    Behavior:
      * organization_id None or unknown  → env defaults
      * org row exists but not verified  → env defaults (with a debug log)
      * org row exists + verified        → org's from_email + from_name
        and optional reply_to_email
    """
    if not organization_id:
        return _defaults()

    db = SessionLocal()
    try:
        row = db.query(OrganizationEmailSettings).filter(
            OrganizationEmailSettings.organization_id == organization_id,
        ).first()
        if row is None:
            return _defaults()
        if row.verification_status != "verified":
            logger.debug(
                f"Org {organization_id} email settings exist but verification_status="
                f"{row.verification_status!r}; using env defaults"
            )
            return _defaults()
        return row.from_email, row.from_name, row.reply_to_email
    except Exception as e:
        logger.warning(f"get_org_sender lookup failed for org={organization_id}: {e}")
        return _defaults()
    finally:
        db.close()
