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

    Per-org workflow choice (2026-05-19): user-promoted VOBs always land in
    'sent' so the biller works the queue end-to-end. The biller decides when
    to move it to pending_approval (manager review) or denied.

        check.status in (error, timeout)       -> in_progress   (Stedi failed; biller manual lookup)
        is_active is False                      -> denied        (Stedi explicitly says no coverage)
        coverage_status == 'Inactive'           -> denied        (defensive: is_active null but Inactive)
        everything else                         -> sent          (biller works it)

    The lead's vob_verified boolean still tracks "coverage confirmed active"
    and is only flipped True on a manager-driven transition to approved /
    approved_with_funds via sync_lead_from_vob_status(). derive() never
    returns those terminal statuses — they're a manual decision.
    """
    if check is None:
        return VOB_STATUS_SENT, None

    stedi_call_status = (check.status or "").lower()
    if stedi_call_status in ("error", "timeout"):
        return VOB_STATUS_IN_PROGRESS, False

    is_active = check.is_active
    coverage_status = (check.coverage_status or "").strip().lower()

    if is_active is False or coverage_status == "inactive":
        return VOB_STATUS_DENIED, False

    return VOB_STATUS_SENT, None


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

    # Resolve manager ids once so we can dedup the assigned-rep ping
    # against admin/owner members (they'll already be hit by notify_managers).
    manager_ids: set = set()
    try:
        manager_ids = {
            row.user_id
            for row in db.query(OrganizationMember.user_id)
            .filter(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.status == "active",
                OrganizationMember.role.in_(["admin", "owner"]),
            )
            .all()
        }
    except Exception as mgr_lookup_err:
        logger.warning(f"VOB notif: manager lookup failed for org {org_id}: {mgr_lookup_err}")

    assigned_user = getattr(lead, "assigned_to_user_id", None) if lead else None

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
                force_email=True,
            )

        elif new_status == VOB_STATUS_IN_PROGRESS:
            notify_managers(
                db, org_id, "vob_in_progress",
                title=f"VOB In Progress: {lead_name}",
                message=f"Biller has started working on VOB for {lead_name}{facility_suffix}",
                extra_data=extra,
                force_email=True,
            )

        elif new_status == VOB_STATUS_PENDING_APPROVAL:
            title = f"VOB Ready for Approval: {lead_name}"
            message = f"VOB for {lead_name}{facility_suffix} is ready for manager review"
            notify_managers(
                db, org_id, "vob_pending_approval",
                title=title, message=message, extra_data=extra,
                force_email=True,
            )
            if assigned_user and assigned_user not in manager_ids:
                notify_crm_event(
                    db, org_id, "vob_pending_approval", assigned_user,
                    title=title, message=message, extra_data=extra,
                )

        elif new_status in (VOB_STATUS_APPROVED, VOB_STATUS_APPROVED_WITH_FUNDS):
            label = "Approved with Funds" if new_status == VOB_STATUS_APPROVED_WITH_FUNDS else "Approved"
            title = f"VOB {label}: {lead_name}"
            message = f"VOB for {lead_name}{facility_suffix} has been {label.lower()}"
            notify_managers(
                db, org_id, "vob_approved",
                title=title, message=message, extra_data=extra,
                force_email=True,
            )
            if assigned_user and assigned_user not in manager_ids:
                notify_crm_event(
                    db, org_id, "vob_approved", assigned_user,
                    title=title, message=message, extra_data=extra,
                )

        elif new_status == VOB_STATUS_DENIED:
            title = f"VOB Denied: {lead_name}"
            message = f"VOB for {lead_name}{facility_suffix} has been denied"
            notify_managers(
                db, org_id, "vob_denied",
                title=title, message=message, extra_data=extra,
                force_email=True,
            )
            if assigned_user and assigned_user not in manager_ids:
                notify_crm_event(
                    db, org_id, "vob_denied", assigned_user,
                    title=title, message=message, extra_data=extra,
                )

        elif new_status == VOB_STATUS_EXPIRED:
            # Managers-only per product spec — the rep doesn't need a ping for
            # an expired/aged-out VOB, the manager decides whether to re-run.
            notify_managers(
                db, org_id, "vob_expired",
                title=f"VOB Expired: {lead_name}",
                message=f"VOB for {lead_name}{facility_suffix} has expired",
                extra_data=extra,
                force_email=True,
            )
    except Exception as e:
        logger.warning(f"VOB notification dispatch failed: {e}")

    # Facility inbox — fires for EVERY VOB status transition.
    _send_facility_vob_email(db, lead, vob, old_status, new_status, org_id)


_VOB_STATUS_LABELS = {
    VOB_STATUS_SENT: "Sent",
    VOB_STATUS_IN_PROGRESS: "In Progress",
    VOB_STATUS_PENDING_APPROVAL: "Pending Approval",
    VOB_STATUS_APPROVED: "Approved",
    VOB_STATUS_APPROVED_WITH_FUNDS: "Approved with Funds",
    VOB_STATUS_DENIED: "Denied",
    VOB_STATUS_EXPIRED: "Expired",
}


def _send_facility_vob_email(db, lead, vob, old_status: Optional[str], new_status: str, org_id: str) -> None:
    """Send a VOB status update to the facility's contact inbox.

    Routes to the per-facility entry in org.settings.crm.facility_contact_emails
    when configured, otherwise falls back to crm.facility_contact_email. Skips
    silently if neither is set. Non-blocking — never raises.
    """
    try:
        from app.models.sqlalchemy_models import Organization
        from app.services.crm_email_template_service import _resolve_facility_contact_email
        from app.services.email_service import email_service
        from app.core.config import settings

        if not org_id:
            return
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            return
        org_settings = (org.settings or {}) if org else {}
        facility_name = getattr(lead, "facility_name", None) if lead is not None else None
        recipient = _resolve_facility_contact_email(org_settings, facility_name)
        if not recipient:
            logger.debug(
                f"VOB facility email: no facility_contact_email configured for org {org_id} "
                f"(facility={facility_name}) — skipping {new_status} notification"
            )
            return

        lead_id = getattr(lead, "id", None) if lead is not None else None
        lead_name = (getattr(lead, "contact_name", None) if lead is not None else None) or f"Prospect #{lead_id}"
        facility_suffix = f" — {facility_name}" if facility_name else ""
        status_label = _VOB_STATUS_LABELS.get(new_status, new_status.replace("_", " ").title())

        base = (settings.FRONTEND_URL or "https://www.clarionlabs.ai").rstrip("/")
        link = f"{base}/saas/crm/vob-dashboard?vob={vob.id}" if getattr(vob, "id", None) else f"{base}/saas/crm/vob-dashboard"

        subject = f"VOB {status_label}: {lead_name}{facility_suffix}"
        body_html = (
            f"<p>The VOB for <strong>{lead_name}</strong>"
            f"{(' at <strong>' + facility_name + '</strong>') if facility_name else ''}"
            f" has changed status to <strong>{status_label}</strong>.</p>"
            f"<p><a href=\"{link}\">View VOB in the CRM</a></p>"
            f"<hr/><p style=\"font-size:11px;color:#999\">Sent via ClarionLabs CRM</p>"
        )
        body_text = (
            f"VOB for {lead_name}{facility_suffix} is now {status_label}.\n"
            f"View: {link}"
        )

        email_service.send_email(
            to_email=recipient,
            subject=subject,
            body_html=body_html,
            body_text=body_text,
            template_name=f"vob_status_{new_status}",
            organization_id=org_id,
        )
        logger.info(f"Facility VOB email sent to {recipient} for vob {getattr(vob, 'id', '?')}: {new_status}")
    except Exception as e:
        logger.warning(f"Facility VOB email failed for vob {getattr(vob, 'id', '?')}: {e}")
