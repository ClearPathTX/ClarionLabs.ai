"""Derive and synchronize VOB record status from B.E.N. eligibility results.

Bridges the gap between Stedi eligibility data (BenEligibilityCheck) and the
CRM-side VOB workflow (CRMVOBRecord.status, lead.vob_status, lead.vob_verified).

Before this module existed, [vob.py auto-create] hardcoded status='sent' even
when eligibility came back Active/Inactive in the same request — VOBs sat
unclaimed forever. lead.vob_status used coverage_status vocabulary ("Active",
"Inactive") while vob_records.py used canonical vocabulary ("sent",
"pending_approval", "approved", "denied") — two write paths, two vocabularies,
one column.

All VOB status writes flow through this module to keep both columns in sync
and on the same vocabulary.
"""

from datetime import datetime
from typing import Optional, Tuple

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import BenEligibilityCheck


# Canonical VOB record status values. Must match the regex in
# vob_records.py VOBUpdate schema and the column comment on
# crm_vob_records.status.
VOB_STATUS_SENT = "sent"
VOB_STATUS_IN_PROGRESS = "in_progress"
VOB_STATUS_PENDING_APPROVAL = "pending_approval"
VOB_STATUS_APPROVED = "approved"
VOB_STATUS_APPROVED_WITH_FUNDS = "approved_with_funds"
VOB_STATUS_DENIED = "denied"
VOB_STATUS_EXPIRED = "expired"

VALID_VOB_STATUSES = frozenset({
    VOB_STATUS_SENT,
    VOB_STATUS_IN_PROGRESS,
    VOB_STATUS_PENDING_APPROVAL,
    VOB_STATUS_APPROVED,
    VOB_STATUS_APPROVED_WITH_FUNDS,
    VOB_STATUS_DENIED,
    VOB_STATUS_EXPIRED,
})

# Statuses that mean "coverage is confirmed verified" for the lead.
_VERIFIED_STATUSES = frozenset({VOB_STATUS_APPROVED, VOB_STATUS_APPROVED_WITH_FUNDS})


def derive_vob_status_from_eligibility(
    check: BenEligibilityCheck,
) -> Tuple[str, Optional[bool]]:
    """Map a completed BenEligibilityCheck to (vob_status, lead_vob_verified).

    Mapping (locked-in business rule — change requires migration + tests):

        check.status in (error, timeout)       -> in_progress   (biller manual lookup)
        is_active is True                       -> pending_approval (manager review)
        is_active is False                      -> denied        (Stedi says no coverage)
        coverage_status == 'Inactive'           -> denied        (defensive: is_active null but Inactive)
        else (Mixed / Unknown / None / null)    -> in_progress   (biller investigates)

    Rationale for skipping the biller's 'sent' inbox on confirmed-Active:
    when Stedi returns a clean Active response, the parser has already
    populated deductible / OOP / copay on both the check AND the auto-created
    VOB record. The biller's role on those is verification before manager sign-
    off, so we land at pending_approval and notify managers immediately.

    The lead's vob_verified boolean tracks "coverage confirmed active". It's
    True only when the derived status is approved/approved_with_funds — and
    derive() never returns those (manager-only). So derive() always returns
    None or False for vob_verified, never True. sync_lead_from_vob_status()
    is what flips vob_verified=True on the manual approval transition.
    """
    if check is None:
        return VOB_STATUS_IN_PROGRESS, None

    stedi_call_status = (check.status or "").lower()
    if stedi_call_status in ("error", "timeout"):
        return VOB_STATUS_IN_PROGRESS, False

    is_active = check.is_active
    coverage_status = (check.coverage_status or "").strip().lower()

    if is_active is True:
        return VOB_STATUS_PENDING_APPROVAL, None

    if is_active is False or coverage_status == "inactive":
        return VOB_STATUS_DENIED, False

    return VOB_STATUS_IN_PROGRESS, None


def sync_lead_from_vob_status(
    lead,
    new_vob_status: str,
    *,
    set_checked_at: bool = False,
) -> None:
    """Update lead.vob_status / vob_verified to match a VOB record transition.

    Centralized so the auto-create path, manual PATCH path, and backfill
    migration all write the same vocabulary on lead.vob_status (canonical VOB
    record status, not coverage_status). Prior to this, the auto-create path
    wrote 'Active' / 'Inactive' / 'checked' here, while manual PATCH wrote
    'approved' / 'denied' / etc. — same column, two vocabularies.

    set_checked_at: pass True from the auto-create path so the lead also gets
    a fresh vob_checked_at timestamp.
    """
    if lead is None:
        return

    if new_vob_status not in VALID_VOB_STATUSES:
        logger.warning(
            f"sync_lead_from_vob_status: refusing to write non-canonical "
            f"status {new_vob_status!r} to lead {getattr(lead, 'id', '?')}"
        )
        return

    lead.vob_status = new_vob_status

    if new_vob_status in _VERIFIED_STATUSES:
        lead.vob_verified = True
    elif new_vob_status == VOB_STATUS_DENIED:
        lead.vob_verified = False
    # in_progress / sent / pending_approval / expired: leave vob_verified
    # untouched — it reflects the last terminal decision.

    if set_checked_at:
        lead.vob_checked_at = datetime.utcnow()


def dispatch_vob_status_change_notifications(
    db: Session,
    vob,
    lead,
    old_status: Optional[str],
    new_status: str,
    org_id: str,
) -> None:
    """Fire the correct CRM notifications for a VOB status transition.

    Extracted from vob_records.py:482-554 so the auto-create path in vob.py
    and the manual PATCH path emit the same notifications. Failures are
    logged and swallowed — notification delivery must never block a commit.

    No-op if old_status == new_status.
    """
    if old_status == new_status:
        return

    try:
        from app.services.crm_notification_service import notify_crm_event, notify_managers, notify_billers
        from app.models.sqlalchemy_models import OrganizationMember
    except Exception as imp_err:
        logger.warning(f"VOB notification import failed: {imp_err}")
        return

    lead_id = getattr(lead, "id", None) if lead is not None else None
    lead_name = (
        (getattr(lead, "contact_name", None) or f"Prospect #{lead_id}")
        if lead is not None
        else f"Prospect #{lead_id}"
    )
    facility_suffix = f" — {vob.facility_name}" if vob.facility_name else ""
    vob_id = vob.id
    extra = {"lead_id": lead_id, "vob_id": vob_id, "vob_status": new_status}

    try:
        if new_status == VOB_STATUS_SENT:
            # Notify all org billers (falls back to managers if none exist).
            # Previous behavior only notified vob.pulled_by_user_id — the rep
            # who already ran the VOB — which never reached the actual biller
            # responsible for working the queue.
            notify_billers(
                db, org_id, "vob_sent",
                title=f"VOB Request Assigned: {lead_name}",
                message=f"New VOB request for {lead_name}{facility_suffix}",
                extra_data=extra,
            )

        elif new_status == VOB_STATUS_IN_PROGRESS:
            notify_managers(
                db, org_id, "vob_in_progress",
                title=f"VOB In Progress: {lead_name}",
                message=f"Biller has started working on VOB for {lead_name}{facility_suffix}",
                extra_data=extra,
            )

        elif new_status == VOB_STATUS_PENDING_APPROVAL:
            notify_managers(
                db, org_id, "vob_pending_approval",
                title=f"VOB Ready for Approval: {lead_name}",
                message=f"VOB for {lead_name}{facility_suffix} is ready for manager review",
                extra_data=extra,
            )
            assigned_user = getattr(lead, "assigned_to_user_id", None) if lead else None
            if assigned_user:
                manager_ids = {
                    m.user_id
                    for m in db.query(OrganizationMember.user_id)
                    .filter(
                        OrganizationMember.organization_id == org_id,
                        OrganizationMember.status == "active",
                        OrganizationMember.role.in_(["admin", "owner"]),
                    )
                    .all()
                }
                if assigned_user not in manager_ids:
                    notify_crm_event(
                        db, org_id, "vob_pending_approval", assigned_user,
                        title=f"VOB Ready for Approval: {lead_name}",
                        message=f"VOB for {lead_name}{facility_suffix} is ready for manager review",
                        extra_data=extra,
                    )

        elif new_status in (VOB_STATUS_APPROVED, VOB_STATUS_APPROVED_WITH_FUNDS):
            target = getattr(lead, "assigned_to_user_id", None) if lead else None
            if target:
                label = "Approved with Funds" if new_status == VOB_STATUS_APPROVED_WITH_FUNDS else "Approved"
                notify_crm_event(
                    db, org_id, "vob_approved", target,
                    title=f"VOB {label}: {lead_name}",
                    message=f"VOB for {lead_name}{facility_suffix} has been {label.lower()}",
                    extra_data=extra,
                )

        elif new_status == VOB_STATUS_DENIED:
            target = getattr(lead, "assigned_to_user_id", None) if lead else None
            if target:
                notify_crm_event(
                    db, org_id, "vob_denied", target,
                    title=f"VOB Denied: {lead_name}",
                    message=f"VOB for {lead_name}{facility_suffix} has been denied",
                    extra_data=extra,
                )
    except Exception as e:
        logger.warning(f"VOB notification dispatch failed: {e}")
