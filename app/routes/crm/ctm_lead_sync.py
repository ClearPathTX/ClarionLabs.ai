"""
CTM → CRM Lead Sync Webhook

Receives CTM call/form data and auto-creates or updates CRM leads.

Flow:
1. CTM fires webhook on call events (started, completed, post-processing, form)
2. Auth: per-org HMAC-SHA1 signature verified via verify_ctm_webhook_hmac
   (falls back to legacy global-secret auth for orgs not yet migrated)
3. Org resolution: from ctm_webhook_config.ctm_account_id lookup (HMAC path)
   or from ?org_id= query param (legacy path)
4. Tracking-number enrichment: look up source_label + campaign_label + facility
5. Normalize phone → HMAC hash → dedup against CRMEnhancement.contact_phone_hash
6. Match found → upsert (update last_activity_at, merge new fields, log note)
7. No match → create new CRMEnhancement via create_prospect_from_source()
   Initial status is hardcoded to 'open' — the legacy prospect/new/convert
   workflow has been retired; all intake lands at 'open'.
8. Apply routing rules → assign to rep
9. Fire workflow rules via evaluate_rules()

CTM webhook URL (configured in CTM dashboard — no query params needed):
    https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook
"""

import re
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.core.security import verify_ctm_webhook_hmac
from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
from app.db.session import get_db
from app.models.crm_models import CRMLead, CRMNote
from app.models.sqlalchemy_models import Organization, CTMTrackingNumberMapping
from app.services.audit_service import log_audit, get_client_ip, ACTION_UPDATE


router = APIRouter(tags=["CRM - CTM Prospect Sync"])


# ============================================================================
# CTM Disposition → CRM Disposition Mapping
# ============================================================================

CTM_DISPOSITION_MAP = {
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
    """Strip to digits, drop leading '1' for US numbers."""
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


def _find_existing_call_note(
    db: Session,
    org_id: str,
    lead_id: int,
    ctm_call_id: str,
    now: datetime,
):
    """Return a recent (≤10 min old) system note on this lead that was written
    for this ``ctm_call_id``, or ``None``. Used to collapse CTM follow-up
    webhooks (in progress → completed → post_processing) into a single
    timeline entry.

    The match runs in Python rather than via a JSON path operator so the
    helper works identically on Postgres (prod) and SQLite (tests) without
    dialect-specific code. The candidate scan is bounded by the
    ``(lead_id, created_at)`` index and the 10-minute window — a single lead
    realistically has 0-3 system notes in that range.
    """
    if not ctm_call_id:
        return None
    candidates = (
        db.query(CRMNote)
        .filter(
            CRMNote.organization_id == org_id,
            CRMNote.lead_id == lead_id,
            CRMNote.note_type == "system",
            CRMNote.created_at >= now - timedelta(minutes=10),
        )
        .order_by(CRMNote.created_at.desc())
        .limit(20)
        .all()
    )
    for note in candidates:
        md = note.metadata_json
        if isinstance(md, str):
            # Some drivers hand back a JSON-encoded string instead of decoding
            # to dict (SQLite + older SQLAlchemy combinations). Decode lazily.
            try:
                import json as _json
                md = _json.loads(md)
            except Exception:
                continue
        if isinstance(md, dict) and md.get("ctm_call_id") == ctm_call_id:
            return note
    return None


def _enrich_from_tracking_number(
    db: Session,
    org_id: str,
    payload: dict,
) -> dict:
    """
    Look up tracking number mapping and return enrichment fields.
    Returns a dict with source_label, campaign_label, facility_id (all optional).
    """
    tracking_number_id = str(payload.get("tracking_number_id", "") or payload.get("tracking_id", "") or "")
    tracking_number = payload.get("tracking_number", "") or payload.get("called_number", "")

    if not tracking_number_id and not tracking_number:
        return {}

    # Try by ID first, then by phone number
    mapping = None
    if tracking_number_id:
        mapping = db.query(CTMTrackingNumberMapping).filter(
            CTMTrackingNumberMapping.organization_id == org_id,
            CTMTrackingNumberMapping.ctm_tracking_number_id == tracking_number_id,
            CTMTrackingNumberMapping.is_active == True,
        ).first()

    if not mapping and tracking_number:
        normalized = _normalize_phone(tracking_number)
        if len(normalized) >= 10:
            mapping = db.query(CTMTrackingNumberMapping).filter(
                CTMTrackingNumberMapping.organization_id == org_id,
                CTMTrackingNumberMapping.phone_number.contains(normalized[-10:]),
                CTMTrackingNumberMapping.is_active == True,
            ).first()

    if not mapping:
        return {"tracking_number_id": tracking_number_id}

    return {
        "tracking_number_id": tracking_number_id,
        "source_label": mapping.source_label,
        "campaign_label": mapping.campaign_label,
        "facility_id": mapping.facility_id,
        "facility_name": None,  # Could resolve from facility_id if needed
    }


# ============================================================================
# WEBHOOK ENDPOINT
# ============================================================================

@router.post("/ctm-lead-sync/webhook")
async def ctm_lead_sync_webhook(
    request: Request,
    org_id: str = Depends(verify_ctm_webhook_hmac),
    db: Session = Depends(get_db),
):
    """
    Receive CTM call/form data and create/update CRM leads.

    Auth is handled by verify_ctm_webhook_hmac which:
    - HMAC path: resolves org from payload's account_id via ctm_webhook_config
    - Legacy path: reads org from ?org_id= query param with global secret
    """
    try:
        # ── Parse CTM payload (JSON or form-encoded) ────────────────────
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            payload = await request.json()
        else:
            form = await request.form()
            payload = dict(form)

        ctm_call_id = str(payload.get("id", "") or payload.get("callid", "") or "")
        caller_number = payload.get("caller_number", "") or payload.get("caller", "")
        caller_name = payload.get("caller_name", "") or payload.get("name", "")
        call_status = str(payload.get("call_status", "") or payload.get("status", "")).lower().strip()
        tracking_source = payload.get("tracking_source", "") or payload.get("source", "")
        call_duration = payload.get("duration", None) or payload.get("talk_time", None)
        transcript = payload.get("transcript", None) or payload.get("transcription", None)
        direction = str(payload.get("direction", "") or "").lower().strip()

        logger.info(
            f"[CTM-LEAD-SYNC] Received: ctm_call_id={ctm_call_id}, "
            f"caller={caller_number}, status={call_status}, "
            f"direction={direction or '(unset)'}, org={org_id}"
        )

        if not caller_number:
            logger.warning(
                f"[CTM-LEAD-SYNC] Skipped (no_caller_number): "
                f"ctm_call_id={ctm_call_id}, org={org_id}, status={call_status}"
            )
            return {"status": "ok", "action": "skipped", "reason": "no_caller_number", "ctm_call_id": ctm_call_id}

        # ── Direction gate ──────────────────────────────────────────────
        # Only inbound-side events count as lead intake. A rep dialing out
        # via CTM was already working an existing record — creating a new
        # lead for the outbound call duplicates the record (and shows the
        # rep's own dialing as fresh inquiries on the leads tab). 2026-05-29
        # audit found 26 of 36 recent "CTM Inbound Call" leads were actually
        # outbound dials. CTM payload `direction` values:
        #   inbound       — phone call into a tracking number  → accept
        #   msg_inbound   — SMS received                       → accept
        #   form          — web form submission                → accept
        #   outbound      — rep dialing out                    → reject
        #   msg_outbound  — outbound SMS                       → reject
        # If direction is empty/unset (older CTM accounts or unusual webhook
        # configs), we DO accept so we don't silently drop real intake from
        # orgs that haven't enabled the field. Logged for monitoring.
        ACCEPTED_DIRECTIONS = {"inbound", "msg_inbound", "form"}
        REJECTED_DIRECTIONS = {"outbound", "msg_outbound"}
        if direction in REJECTED_DIRECTIONS:
            logger.info(
                f"[CTM-LEAD-SYNC] Skipped (direction={direction}): "
                f"ctm_call_id={ctm_call_id}, caller={caller_number}"
            )
            return {
                "status": "ok",
                "action": "skipped",
                "reason": f"direction_{direction}",
                "ctm_call_id": ctm_call_id,
            }
        if direction and direction not in ACCEPTED_DIRECTIONS:
            # Unknown direction value — log loudly but accept. Beats
            # dropping a real lead because CTM added a new direction code.
            logger.warning(
                f"[CTM-LEAD-SYNC] Unknown direction='{direction}' "
                f"(ctm_call_id={ctm_call_id}); accepting as intake"
            )

        # ── Validate organization exists ────────────────────────────────
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=400, detail=f"Organization {org_id} not found")

        # ── Tracking-number enrichment ──────────────────────────────────
        enrichment = _enrich_from_tracking_number(db, org_id, payload)
        source_label = enrichment.get("source_label")
        campaign_label = enrichment.get("campaign_label")
        facility_id = enrichment.get("facility_id")
        tracking_number_id = enrichment.get("tracking_number_id")

        # Override tracking_source with mapped source_label if available
        if source_label:
            tracking_source = source_label

        # ── Redis idempotency ───────────────────────────────────────────
        # Use longer TTL (600s) to allow upserts from follow-up webhooks
        # but still prevent true duplicates within a short window.
        # We use NX only for the first webhook; follow-ups with same callid
        # but different data (transcript, duration) should upsert.
        redis_client = _get_redis_client()
        is_followup = False
        if redis_client and ctm_call_id:
            dedup_key = f"ctm_leadsync:{ctm_call_id}"
            try:
                if not redis_client.set(dedup_key, "1", ex=600, nx=True):
                    # Key exists — this is either a duplicate or a follow-up webhook
                    # Allow through if payload has new data (transcript, duration)
                    if transcript or (call_status in ("completed", "post_processing")):
                        is_followup = True
                        logger.info(f"[CTM-LEAD-SYNC] Follow-up webhook for callid={ctm_call_id}")
                    else:
                        logger.info(
                            f"[CTM-LEAD-SYNC] Skipped (duplicate within 600s): "
                            f"ctm_call_id={ctm_call_id}, caller={caller_number}, status={call_status}"
                        )
                        return {"status": "ok", "action": "skipped", "reason": "duplicate", "ctm_call_id": ctm_call_id}
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Redis dedup failed: {e}")

        # ── Normalize phone + compute hash for dedup ────────────────────
        normalized_phone = _normalize_phone(caller_number)
        if len(normalized_phone) < 10:
            logger.warning(
                f"[CTM-LEAD-SYNC] Skipped (invalid_phone): "
                f"ctm_call_id={ctm_call_id}, raw_caller={caller_number}, normalized={normalized_phone}"
            )
            return {"status": "ok", "action": "skipped", "reason": "invalid_phone", "ctm_call_id": ctm_call_id}

        phone_hash = compute_crm_phone_hash(normalized_phone)

        # ── Map CTM disposition ─────────────────────────────────────────
        crm_disposition = CTM_DISPOSITION_MAP.get(call_status)

        # ── Dedup: find existing lead by phone hash ─────────────────────
        existing_lead = None
        if phone_hash:
            existing_lead = db.query(CRMLead).filter(
                CRMLead.organization_id == org_id,
                CRMLead.contact_phone_hash == phone_hash,
                CRMLead.is_deleted != True,
            ).first()

        now = datetime.utcnow()

        if existing_lead:
            # ── UPSERT existing lead ───────────────────────────────────
            existing_lead.last_activity_at = now
            existing_lead.updated_at = now

            if crm_disposition and not existing_lead.disposition:
                existing_lead.disposition = crm_disposition

            if ctm_call_id:
                existing_lead.ctm_call_id = ctm_call_id

            # Upsert transcript if this is a follow-up webhook
            if transcript and hasattr(existing_lead, "call_note"):
                existing_lead.call_note = transcript

            # Upsert enrichment fields from tracking number
            if source_label and not existing_lead.lead_source:
                existing_lead.lead_source = source_label
            if campaign_label and not existing_lead.campaign_name:
                existing_lead.campaign_name = campaign_label

            # Build the call summary note. CTM fires multiple webhooks per call
            # ("in progress" → "completed" → "post_processing" within seconds),
            # so we look up an existing system note for this ctm_call_id on
            # this lead and UPDATE it instead of inserting duplicates. The
            # call_id is stored in metadata_json so we can find it later for
            # tracing and audit.
            note_content = (
                f"📞 CTM call received — status: {call_status or 'unknown'}"
                f"{f', duration: {call_duration}s' if call_duration else ''}"
                f"{f', source: {tracking_source}' if tracking_source else ''}"
            )

            existing_note = _find_existing_call_note(
                db, org_id, existing_lead.id, ctm_call_id, now
            )

            if existing_note is not None:
                existing_note.content = note_content
                existing_note.updated_at = now
                md = dict(existing_note.metadata_json or {})
                md.update({
                    "ctm_call_id": ctm_call_id,
                    "last_webhook_status": call_status,
                    "is_followup": True,
                    "source": tracking_source,
                    "duration_seconds": call_duration,
                })
                existing_note.metadata_json = md
                logger.info(
                    f"[CTM-LEAD-SYNC] Updated existing call note {existing_note.id} "
                    f"for ctm_call_id={ctm_call_id} (lead {existing_lead.id})"
                )
            else:
                note = CRMNote(
                    id=str(uuid.uuid4()),
                    organization_id=org_id,
                    lead_id=existing_lead.id,
                    user_id=None,
                    content=note_content,
                    note_type="system",
                    metadata_json=({
                        "ctm_call_id": ctm_call_id,
                        "last_webhook_status": call_status,
                        "is_followup": is_followup,
                        "source": tracking_source,
                        "duration_seconds": call_duration,
                    } if ctm_call_id else None),
                )
                db.add(note)

            # Fire workflow rules
            changed_fields = {"last_activity_at": now}
            if crm_disposition:
                changed_fields["disposition"] = crm_disposition

            try:
                from app.services.crm_workflow_engine import evaluate_rules
                evaluate_rules(db, db, org_id, existing_lead, changed_fields, user_id=None)
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Workflow eval failed: {e}")

            log_audit(
                db, org_id, None, ACTION_UPDATE, "CRMLead",
                resource_id=str(existing_lead.id),
                ip_address=get_client_ip(request),
                changes={"source": "ctm_webhook", "ctm_call_id": ctm_call_id, "is_followup": is_followup},
            )

            db.commit()

            logger.info(f"[CTM-LEAD-SYNC] Updated lead {existing_lead.id} for {normalized_phone}")
            return {
                "status": "ok",
                "action": "updated",
                "lead_id": existing_lead.id,
                "disposition": crm_disposition,
                "is_followup": is_followup,
            }

        else:
            # ── No matching lead — auto-create via prospect intake ──────
            # CTM inbound calls land directly in the leads list as
            # status='open'. The legacy 'prospect' / 'new' / Prospects-tab
            # workflow has been retired; all intake sources land at 'open'
            # and reps work them from the unified leads tab.
            from app.services.crm_prospect_intake import create_prospect_from_source

            lead, action = create_prospect_from_source(
                db=db,
                org_id=org_id,
                contact_name=caller_name or None,
                contact_phone=caller_number,
                lead_source=source_label or "CTM Inbound Call",
                attribution_channel="ctm",
                match_method="phone",
                ctm_call_id=ctm_call_id,
                campaign_name=campaign_label,
                facility_name=None,
                notes=(
                    f"Auto-created from CTM call. "
                    f"Status: {call_status or 'unknown'}, "
                    f"Source: {tracking_source or 'unknown'}"
                ),
                # 2026-05-29 (Flagler): inbound CTM calls land at "Open".
                # An untouched intake is "Open" — the rep hasn't worked it
                # yet. Reps move it to "Needs F/U" once they've attempted
                # contact. Prior history: pending_vob (too far along) →
                # needs_followup (still wrong: implied rep had worked it) →
                # open (correct: fresh untouched intake).
                initial_status_override="open",
            )

            # Stamp the call note on the new prospect so its activity timeline
            # starts with the CTM call, and so follow-up webhooks for the same
            # call_id collapse onto this note via _find_existing_call_note
            # instead of writing a second entry. Without this, the first
            # webhook silently created the lead but no note, then follow-up
            # webhooks (which hit the upsert path) wrote the first visible
            # timeline entry — making the create event invisible on the
            # activity tab.
            if action == "created":
                db.add(CRMNote(
                    id=str(uuid.uuid4()),
                    organization_id=org_id,
                    lead_id=lead.id,
                    user_id=None,
                    content=(
                        f"📞 CTM call received — status: {call_status or 'unknown'}"
                        f"{f', duration: {call_duration}s' if call_duration else ''}"
                        f"{f', source: {tracking_source}' if tracking_source else ''}"
                    ),
                    note_type="system",
                    metadata_json=({
                        "ctm_call_id": ctm_call_id,
                        "last_webhook_status": call_status,
                        "is_followup": False,
                        "source": tracking_source,
                        "duration_seconds": call_duration,
                    } if ctm_call_id else None),
                ))

            # ── Apply routing rules ─────────────────────────────────────
            try:
                from app.services.ctm_routing_service import apply_routing_rules
                assigned_user_id = apply_routing_rules(
                    db, org_id,
                    tracking_number_id=tracking_number_id,
                    source_label=source_label,
                    facility_id=facility_id,
                )
                if assigned_user_id:
                    lead.assigned_to_user_id = assigned_user_id
                    logger.info(
                        f"[CTM-LEAD-SYNC] Routed prospect {lead.id} to user {assigned_user_id}"
                    )
            except Exception as e:
                logger.warning(f"[CTM-LEAD-SYNC] Routing failed: {e}")

            db.commit()

            logger.info(
                f"[CTM-LEAD-SYNC] {action} lead {lead.id} (status={lead.status}) for "
                f"{normalized_phone} in org {org_id}"
            )
            # Include the mapped disposition for symmetry with the upsert path
            # — callers (CTM dashboard, log scrapers, tests) get the same
            # response shape regardless of whether this webhook created or
            # updated a lead.
            return {
                "status": "ok",
                "action": action,
                "lead_id": lead.id,
                "disposition": crm_disposition,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CTM-LEAD-SYNC] Unhandled error: {e}", exc_info=True)
        db.rollback()
        return {"status": "error", "message": str(e)}
