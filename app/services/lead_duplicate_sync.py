"""
Cross-Facility Lead Duplicate Sync

When a lead's status changes to a terminal state (do_not_call, contacted, claimed,
invalid, blocked), propagate that status to ALL other leads with the same phone number
across all facilities. This prevents the same person from being called by multiple
facilities after they've already been contacted, blocked, or claimed.
"""

from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import PowerDialerLead


# Statuses that should propagate to duplicates across all facilities
TERMINAL_STATUSES = frozenset({
    'do_not_call',
    'contacted',
    'claimed',
    'invalid',
})


def sync_lead_status_to_duplicates(
    db: Session,
    lead_id: int,
    phone_number: str,
    new_status: str,
    reason: Optional[str] = None,
    source_facility: Optional[str] = None,
) -> int:
    """
    Propagate a terminal lead status to all other leads with the same phone number.

    Only propagates for statuses in TERMINAL_STATUSES. Skips leads that are already
    in a terminal status themselves (won't downgrade a 'claimed' lead to 'contacted').

    Args:
        db: SQLAlchemy session (caller is responsible for commit)
        lead_id: The lead that triggered the status change
        phone_number: Phone number to match duplicates on
        new_status: The new dialer_status being set
        reason: Optional reason string (e.g., 'contacted', 'claimed', 'invalid_number')
        source_facility: Optional facility name for logging

    Returns:
        Number of duplicate leads updated
    """
    if new_status not in TERMINAL_STATUSES:
        return 0

    if not phone_number:
        return 0

    try:
        # Find all other leads with the same phone via hash (NOT already terminal)
        from app.core.pii_encryption import compute_pii_hash
        phone_hash = compute_pii_hash(phone_number, "phone")
        duplicates = db.query(PowerDialerLead).filter(
            and_(
                PowerDialerLead.phone_number_hash == phone_hash,
                PowerDialerLead.id != lead_id,
                PowerDialerLead.dialer_status.notin_(TERMINAL_STATUSES),
            )
        ).all()

        if not duplicates:
            return 0

        updated_count = 0
        now = datetime.utcnow()

        for dup in duplicates:
            dup.dialer_status = new_status
            dup.blocked_at = now
            dup.blocked_reason = f"cross_facility_sync:{reason or new_status}"
            dup.is_duplicate = True
            dup.duplicate_of_id = lead_id
            dup.updated_at = now
            updated_count += 1

            logger.info(
                f"Cross-facility sync: Lead {dup.id} ({dup.facility_name}) "
                f"→ {new_status} (synced from lead {lead_id}"
                f"{f' in {source_facility}' if source_facility else ''})"
            )

        logger.info(
            f"Cross-facility sync complete: {updated_count} duplicates of "
            f"phone {phone_number[-4:]} updated to '{new_status}' "
            f"(triggered by lead {lead_id})"
        )

        return updated_count

    except Exception as e:
        logger.error(
            f"Cross-facility sync failed for lead {lead_id} "
            f"(phone {phone_number[-4:]}): {e}"
        )
        return 0


def sync_lead_status_to_duplicates_standalone(
    lead_id: int,
    phone_number: str,
    new_status: str,
    reason: Optional[str] = None,
    source_facility: Optional[str] = None,
) -> int:
    """
    Standalone version that creates its own DB session.
    Use this from the auto_dialer_service where we don't have a request-scoped session.
    """
    from app.db.session import get_unscoped_session

    if new_status not in TERMINAL_STATUSES:
        return 0

    db = get_unscoped_session()
    try:
        count = sync_lead_status_to_duplicates(
            db=db,
            lead_id=lead_id,
            phone_number=phone_number,
            new_status=new_status,
            reason=reason,
            source_facility=source_facility,
        )
        db.commit()
        return count
    except Exception as e:
        db.rollback()
        logger.error(f"Standalone cross-facility sync failed: {e}")
        return 0
    finally:
        db.close()
