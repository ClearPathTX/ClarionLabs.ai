"""
CRM Prospect Intake Service.

Single entry point for auto-creating CrmLead leads from all
inbound lead sources (CTM calls, Google Ads, Meta lead forms).

Every lead enters the CRM pipeline directly as status='new'.
"""

import uuid
from datetime import datetime
from typing import Optional, Tuple

from loguru import logger
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CrmLead,
    CRMLeadNote as CRMNote,
)
from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
from app.services.audit_service import log_audit, ACTION_CREATE

DEFAULT_PROSPECT_STATUS = "new"


def _get_initial_status(db: Session, org_id: str) -> str:
    """Return the initial lead status based on the org's CRM settings.

    Default: leads land as ``'prospect'`` so Meta/CTM auto-intake feeds the
    Prospects tab (the inbox). Orgs that opt into ``skip_prospect_stage=True``
    bypass the prospect stage and land directly in the pipeline as ``'new'``.
    """
    from app.models.sqlalchemy_models import Organization

    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            skip = (org.settings or {}).get("crm", {}).get("skip_prospect_stage", False)
            return "new" if skip else "prospect"
    except Exception as e:
        logger.warning(f"[PROSPECT-INTAKE] Failed to read org settings: {e}")
    return "prospect"


def create_prospect_from_source(
    db: Session,
    org_id: str,
    *,
    # Contact info — at least one of name/phone/email should be provided
    contact_name: Optional[str] = None,
    contact_phone: Optional[str] = None,
    contact_email: Optional[str] = None,
    contact_city: Optional[str] = None,
    contact_state: Optional[str] = None,
    contact_zip: Optional[str] = None,
    contact_address: Optional[str] = None,
    # Attribution (required)
    lead_source: str,
    attribution_channel: str,
    match_method: str = "none",
    # Source-specific identifiers
    gclid: Optional[str] = None,
    facebook_lead_id: Optional[str] = None,
    ctm_call_id: Optional[str] = None,
    campaign_id: Optional[str] = None,
    campaign_name: Optional[str] = None,
    ad_group_id: Optional[str] = None,
    # Optional metadata
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
    notes: Optional[str] = None,
    # Meta reverse-link
    meta_lead_record_id: Optional[int] = None,
    # Override the org's skip_prospect_stage setting — when set, this status is
    # used regardless of org config. Use 'prospect' to force a source into the
    # Prospects intake queue (e.g. CTM inbound calls).
    initial_status_override: Optional[str] = None,
) -> Tuple[CrmLead, str]:
    """Create a CRM prospect from an automated source, with cross-source dedup.

    Returns:
        (lead, action) where action is ``"created"`` or ``"deduped"``.
    """

    # ── Compute PII hashes ───────────────────────────────────────────────
    phone_hash = compute_crm_phone_hash(contact_phone)
    email_hash = compute_pii_hash(contact_email, "email") if contact_email else None
    name_hash = compute_pii_hash(contact_name, "name") if contact_name else None

    # ── Cross-source phone dedup ─────────────────────────────────────────
    if phone_hash:
        existing = db.query(CrmLead).filter(
            CrmLead.organization_id == org_id,
            CrmLead.contact_phone_hash == phone_hash,
            or_(CrmLead.is_deleted == False, CrmLead.is_deleted.is_(None)),
        ).first()

        if existing:
            existing.last_activity_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()

            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=existing.id,
                user_id=None,
                content=(
                    f"Duplicate contact from {lead_source} (phone match). "
                    f"Original source: {existing.lead_source or 'unknown'}."
                ),
                note_type="system",
            )
            db.add(note)

            logger.info(
                f"[PROSPECT-INTAKE] Deduped phone match for org {org_id}: "
                f"existing lead {existing.id}, new source={lead_source}"
            )
            return (existing, "deduped")

    # ── GCLID dedup (Google Ads) ─────────────────────────────────────────
    if gclid:
        existing = db.query(CrmLead).filter(
            CrmLead.organization_id == org_id,
            CrmLead.gclid == gclid,
            or_(CrmLead.is_deleted == False, CrmLead.is_deleted.is_(None)),
        ).first()

        if existing:
            existing.last_activity_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()

            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=existing.id,
                user_id=None,
                content=f"Duplicate GCLID match from {lead_source}.",
                note_type="system",
            )
            db.add(note)

            logger.info(
                f"[PROSPECT-INTAKE] Deduped GCLID match for org {org_id}: "
                f"existing lead {existing.id}, gclid={gclid}"
            )
            return (existing, "deduped")

    # ── Determine initial status from org settings ────────────────────────
    initial_status = initial_status_override or _get_initial_status(db, org_id)

    # ── Create new prospect ──────────────────────────────────────────────
    lead = CrmLead(
        organization_id=org_id,
        facility_id=facility_id,  # Phase 4 (4.3) — resolved upstream by ingest task
        lead_id=f"PROSPECT-{uuid.uuid4().hex[:12].upper()}",
        status=initial_status,
        lead_source=lead_source,
        attribution_channel=attribution_channel,
        match_method=match_method,
        is_manual_entry=False,
        # Contact
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_email=contact_email,
        contact_address=contact_address,
        contact_city=contact_city,
        contact_state=contact_state,
        contact_zip=contact_zip,
        # PII hashes
        contact_phone_hash=phone_hash,
        contact_email_hash=email_hash,
        contact_name_hash=name_hash,
        # Source-specific IDs
        gclid=gclid,
        facebook_lead_id=facebook_lead_id,
        ctm_call_id=ctm_call_id,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        ad_group_id=ad_group_id,
        # Metadata
        facility_name=facility_name,
        notes=notes,
        custom_fields={},
        # Timestamps
        lead_created_at=datetime.utcnow(),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        last_activity_at=datetime.utcnow(),
        # Defaults
        is_deleted=False,
        lead_score=0,
    )
    db.add(lead)
    db.flush()  # Get lead.id before commit

    # ── Meta reverse-link ────────────────────────────────────────────────
    if meta_lead_record_id:
        try:
            from app.models.sqlalchemy_models import OrganizationMetaLead
            meta_lead = db.query(OrganizationMetaLead).get(meta_lead_record_id)
            if meta_lead:
                meta_lead.crm_lead_id = lead.id
        except Exception as e:
            logger.warning(f"[PROSPECT-INTAKE] Failed to set meta reverse-link: {e}")

    # ── Workflow rules ───────────────────────────────────────────────────
    try:
        from app.services.crm_workflow_engine import evaluate_rules
        evaluate_rules(
            db=db, app_db=db, org_id=org_id, lead=lead,
            changed_fields={"status": initial_status},
            user_id=None,
        )
    except Exception as e:
        logger.warning(f"[PROSPECT-INTAKE] Workflow evaluation failed: {e}")

    # ── Audit log ────────────────────────────────────────────────────────
    try:
        log_audit(
            db, org_id, None, ACTION_CREATE, "crm_prospect",
            resource_id=str(lead.id),
            changes={"lead_source": lead_source, "attribution_channel": attribution_channel},
        )
    except Exception as e:
        logger.warning(f"[PROSPECT-INTAKE] Audit log failed: {e}")

    logger.info(
        f"[PROSPECT-INTAKE] Created prospect {lead.id} for org {org_id} "
        f"from {lead_source} (channel={attribution_channel})"
    )
    return (lead, "created")
