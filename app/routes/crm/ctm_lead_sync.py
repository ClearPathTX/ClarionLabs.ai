"""
CTM → CRM Lead Sync Webhook

Receives CTM call data and auto-creates or updates CRM leads.

Flow:
1. CTM fires webhook on call events (answered, voicemail, completed, etc.)
2. We verify auth via verify_ctm_webhook (query param, header, or API key)
3. Org resolution via ?org_id= query param (configured per-org in CTM webhook URL)
4. Normalize phone → HMAC hash → dedup against CRMEnhancement.contact_phone_hash
5. Match found → update last_activity_at, sync disposition, log system note
6. No match → create new CRMEnhancement with lead_source='ctm'
7. Fire workflow rules via evaluate_rules()

CTM webhook URL format (configured in CTM dashboard):
    https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook?secret=<CTM_WEBHOOK_SECRET>&org_id=<ORG_ID>
"""

import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.core.security import verify_ctm_webhook
from app.core.pii_encryption import compute_pii_hash
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMLead, CRMNote
from app.models.sqlalchemy_models import Organization
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE


router = APIRouter(tags=["CRM - CTM Lead Sync"])


# ============================================================================
# CTM Disposition → CRM Disposition Mapping
# ============================================================================
# Maps CTM call outcomes to CRM picklist disposition values.
# Values on the left are CTM-standard; values on the right match the CRM
# picklist seeded in picklists.py.

CTM_DISPOSITION_MAP = {
    # CTM call status → CRM disposition
    "answered": "contacted",
    "completed": "contacted",
    "connected": "contacted",
    "voicemail": "left_voicemail",
    "left_voicemail": "left_voicemail",
    "missed": "no_answer",
    "no-answer": "no_answer",
    "no_answer": "no_answer",
    "busy": "no_answer",
    "failed": "no_answer",
    "hung_up": "no_answer",
    "wrong_number": "wrong_number",
    "not_interested": "not_interested",
    "callback": "callback_scheduled",
    "callback_scheduled": "callback_scheduled",
    "qualified": "qualified",
    "appointment_set": "appointment_set",
    "admitted": "admitted",
}


def _normalize_phone(phone: str) -> str:
    """
    Strip to digits, drop leading '1' for US numbers.
    Returns 10-digit string for US numbers.
    """
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def _get_redis_client():
    """Get Redis client for idempotency checks."""
    try:
        from app.services.cache_service import get_redis_client
        return get_redis_client()
    except Exception:
        return None


# ============================================================================
# WEBHOOK ENDPOINT
# ============================================================================

@router.post("/ctm-lead-sync/webhook")
async def ctm_lead_sync_webhook(
    request: Request,
    org_id: str = Query(..., description="Organization ID (configured in CTM webhook URL)"),
    _auth: str = Depends(verify_ctm_webhook),
    app_db: Session = Depends(get_db),
    crm_db: Session = Depends(get_crm_db),
):
    """
    Receive CTM call data and create/update CRM leads.

    The CTM webhook URL is configured per-org in the CTM dashboard:
        .../crm/ctm-lead-sync/webhook?secret=<SECRET>&org_id=<ORG_ID>

    Accepts JSON or form-encoded payloads from CTM.
    """
    try:
        # ── Parse CTM payload (JSON or form-encoded) ────────────────────
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            payload = await request.json()
        else:
            form = await request.form()
            payload = dict(form)

        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "") or payload.get("caller", "")
        caller_name = payload.get("caller_name", "") or payload.get("name", "")
        call_status = str(payload.get("call_status", "") or payload.get("status", "")).lower().strip()
        tracking_source = payload.get("tracking_source", "") or payload.get("source", "")
        call_duration = payload.get("duration", None) or payload.get("talk_time", None)

        logger.info(
            f"[CTM-LEAD-SYNC] Received: ctm_call_id={ctm_call_id}, "
            f"caller={caller_number}, status={call_status}, org={org_id}"
        )

        if not caller_number:
            return {"status": "ok", "action": "skipped", "reason": "no_caller_number"}

        # ── Validate organization exists ────────────────────────────────
        org = app_db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=400, detail=f"Organization {org_id} not found")

        # ── Redis idempotency ───────────────────────────────────────────
        redis_client = _get_redis_client()
        if redis_client and ctm_call_id:
            dedup_key = f"ctm_leadsync:{ctm_call_id}"
            try:
                if not redis_client.set(dedup_key, "1", ex=120, nx=True):
                    logger.info(f"[CTM-LEAD-SYNC] Duplicate: ctm_call_id={ctm_call_id}")
                    return {"status": "ok", "action": "skipped", "reason": "duplicate"}
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Redis dedup failed: {e}")

        # ── Normalize phone + compute hash for dedup ────────────────────
        normalized_phone = _normalize_phone(caller_number)
        if len(normalized_phone) < 10:
            return {"status": "ok", "action": "skipped", "reason": "invalid_phone"}

        phone_hash = compute_pii_hash(normalized_phone, "phone")

        # ── Map CTM disposition ─────────────────────────────────────────
        crm_disposition = CTM_DISPOSITION_MAP.get(call_status)

        # ── Dedup: find existing lead by phone hash ─────────────────────
        existing_lead = None
        if phone_hash:
            existing_lead = crm_db.query(CRMLead).filter(
                CRMLead.organization_id == org_id,
                CRMLead.contact_phone_hash == phone_hash,
                CRMLead.is_deleted != True,
            ).first()

        now = datetime.now()

        if existing_lead:
            # ── UPDATE existing lead ────────────────────────────────────
            existing_lead.last_activity_at = now
            existing_lead.updated_at = now

            if crm_disposition and not existing_lead.disposition:
                existing_lead.disposition = crm_disposition

            if ctm_call_id:
                existing_lead.ctm_call_id = ctm_call_id

            # Log system note for the call
            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=existing_lead.id,
                user_id=None,
                content=(
                    f"📞 CTM call received — status: {call_status or 'unknown'}"
                    f"{f', duration: {call_duration}s' if call_duration else ''}"
                    f"{f', source: {tracking_source}' if tracking_source else ''}"
                ),
                note_type="system",
            )
            crm_db.add(note)

            # Fire workflow rules
            changed_fields = {"last_activity_at": now}
            if crm_disposition:
                changed_fields["disposition"] = crm_disposition

            try:
                from app.services.crm_workflow_engine import evaluate_rules
                evaluate_rules(crm_db, app_db, org_id, existing_lead, changed_fields, user_id=None)
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Workflow eval failed: {e}")

            log_audit(
                crm_db, org_id, None, ACTION_UPDATE, "CRMLead",
                resource_id=str(existing_lead.id),
                ip_address=get_client_ip(request),
                changes={"source": "ctm_webhook", "ctm_call_id": ctm_call_id},
            )

            crm_db.commit()

            logger.info(f"[CTM-LEAD-SYNC] Updated lead {existing_lead.id} for {normalized_phone}")
            return {
                "status": "ok",
                "action": "updated",
                "lead_id": existing_lead.id,
                "disposition": crm_disposition,
            }

        else:
            # ── CREATE new lead ─────────────────────────────────────────
            lead_id_str = f"CTM-{uuid.uuid4().hex[:12].upper()}"

            # Compute name hash if available
            name_hash = compute_pii_hash(caller_name, "name") if caller_name else None

            new_lead = CRMLead(
                organization_id=org_id,
                lead_id=lead_id_str,
                lead_source="ctm",
                status="new",
                contact_name=caller_name or None,
                contact_phone=caller_number,
                contact_phone_hash=phone_hash,
                contact_name_hash=name_hash,
                disposition=crm_disposition,
                ctm_call_id=ctm_call_id or None,
                is_manual_entry=False,
                created_by_user_id=None,
                lead_created_at=now,
                created_at=now,
                updated_at=now,
                is_deleted=False,
                lead_score=0,
                lead_status_flag="none",
                last_activity_at=now,
            )
            crm_db.add(new_lead)
            crm_db.flush()  # Get ID for note + workflow

            # Log system note
            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=new_lead.id,
                user_id=None,
                content=(
                    f"📞 Lead auto-created from CTM call"
                    f" — status: {call_status or 'unknown'}"
                    f"{f', duration: {call_duration}s' if call_duration else ''}"
                    f"{f', source: {tracking_source}' if tracking_source else ''}"
                ),
                note_type="system",
            )
            crm_db.add(note)

            # Fire workflow rules on new lead
            changed_fields = {
                "status": "new",
                "lead_source": "ctm",
            }
            if crm_disposition:
                changed_fields["disposition"] = crm_disposition

            try:
                from app.services.crm_workflow_engine import evaluate_rules
                evaluate_rules(crm_db, app_db, org_id, new_lead, changed_fields, user_id=None)
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Workflow eval failed: {e}")

            log_audit(
                crm_db, org_id, None, ACTION_CREATE, "CRMLead",
                resource_id=str(new_lead.id),
                ip_address=get_client_ip(request),
                changes={"source": "ctm_webhook", "ctm_call_id": ctm_call_id},
            )

            crm_db.commit()

            logger.info(f"[CTM-LEAD-SYNC] Created lead {new_lead.id} for {normalized_phone}")
            return {
                "status": "ok",
                "action": "created",
                "lead_id": new_lead.id,
                "lead_id_str": lead_id_str,
                "disposition": crm_disposition,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CTM-LEAD-SYNC] Unhandled error: {e}", exc_info=True)
        crm_db.rollback()
        return {"status": "error", "message": str(e)}
