"""
Forward a newly-inserted Meta lead to a CallTrackingMetrics FormReactor URL.

Replaces the old Zapier email-forwarding path. Configured per-form via the
`meta_lead_forms` table (`ctm_receiver_url` + `forwarding_enabled`). Each
form points at its own CTM FormReactor endpoint.

Per-lead state lives on `power_dialer_leads` (`ctm_forward_status` etc.) so the
monitoring UI can show whether each individual lead reached CTM. Aggregate
state on `meta_lead_forms` continues to be updated for the form-level summary.
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx
from loguru import logger

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import MetaLeadForm, PowerDialerLead


# Hard caps for the bulk-resync path. Surfaced in API errors so the UI can
# nudge the operator to narrow the date range instead of silently truncating.
BULK_RESYNC_MAX_LEADS = 5000
BULK_RESYNC_MAX_DAYS = 90
BULK_RESYNC_LOCK_TTL_SECONDS = 60 * 60  # 1 hour


def _split_name(full_name: Optional[str]) -> Dict[str, str]:
    if not full_name:
        return {"first_name": "", "last_name": ""}
    parts = [p for p in full_name.strip().split() if p]
    if not parts:
        return {"first_name": "", "last_name": ""}
    if len(parts) == 1:
        return {"first_name": parts[0], "last_name": ""}
    return {"first_name": parts[0], "last_name": " ".join(parts[1:])}


def _format_phone_for_ctm(phone: Optional[str]) -> str:
    """
    Normalize a phone to CTM's expected E.164-with-plus format for US numbers,
    e.g. "+17029606350". CTM's docs show `phone_number=+18005555555`, so we
    prepend `+1` to 10-digit numbers and keep 11-digit numbers prefixed with `+`.
    """
    if not phone:
        return ""
    digits = "".join(c for c in phone if c.isdigit())
    if not digits:
        return ""
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return digits  # non-US / unknown format — pass through


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(x) for x in value)
    return str(value)


def build_ctm_formreactor_payload(lead: PowerDialerLead) -> List[Tuple[str, str]]:
    """
    Build the application/x-www-form-urlencoded body for a CTM FormReactor POST.

    CTM's docs require form-encoded input with bracketed keys:
      phone_number=+1XXXXXXXXXX
      custom_fields[key1]=value1
      custom_fields[key2]=value2
      paid_attribution[campaign_id]=...

    Returned as a list of (key, value) tuples (httpx accepts this shape for
    form-encoded bodies), preserving order and allowing repeated keys if ever
    needed.
    """
    name_parts = _split_name(lead.full_name)
    responses = dict(lead.form_responses or {})

    email = ""
    for key in ("email", "email_address", "work_email", "e_mail"):
        if responses.get(key):
            email = str(responses.pop(key))
            break

    fields: List[Tuple[str, str]] = []

    # --- Standard top-level fields CTM recognizes directly ---
    fields.append(("phone_number", _format_phone_for_ctm(lead.phone_number)))
    fields.append(("caller_name", lead.full_name or ""))
    if name_parts["first_name"]:
        fields.append(("first_name", name_parts["first_name"]))
    if name_parts["last_name"]:
        fields.append(("last_name", name_parts["last_name"]))
    if email:
        fields.append(("email", email))

    # --- Attribution (shown to CTM's tracking pipeline, mirrors Google Ads shape) ---
    if lead.campaign_id:
        fields.append(("paid_attribution[campaign_id]", _stringify(lead.campaign_id)))
    if lead.ad_id:
        fields.append(("paid_attribution[creative_id]", _stringify(lead.ad_id)))
    if lead.form_id:
        fields.append(("paid_attribution[form_id]", _stringify(lead.form_id)))

    # --- Custom fields (each reactor defines its own schema; we send whatever
    # the Meta form captured so any matching names on the reactor get populated) ---
    standard_custom = {
        "state": lead.state,
        "meta_id": lead.meta_lead_id,
        "meta_lead_id": lead.meta_lead_id,
        "form_name": lead.form_name,
        "ad_name": lead.ad_name,
        "campaign_name": lead.campaign_name,
        "facility": lead.facility_name,
    }
    for k, v in standard_custom.items():
        if v:
            fields.append((f"custom_fields[{k}]", _stringify(v)))

    for k, v in responses.items():
        if v is None or v == "":
            continue
        fields.append((f"custom_fields[{k}]", _stringify(v)))

    return fields


def _ctm_response_ok(status_code: int, body_text: str) -> tuple[bool, Optional[str]]:
    """
    Interpret a CTM FormReactor response.

    CTM returns HTTP 200 even when it rejects the submission — the real signal
    is in the JSON body's `status` field (e.g. {"status":"error","text":"..."}).
    Returns (ok, error_msg). error_msg is None on success.
    """
    if status_code < 200 or status_code >= 300:
        return False, f"HTTP {status_code}: {body_text[:500]}"
    try:
        import json as _json
        parsed = _json.loads(body_text) if body_text else {}
    except Exception:
        # If CTM returns a non-JSON 2xx, accept it rather than failing loudly.
        return True, None
    if isinstance(parsed, dict):
        status = str(parsed.get("status", "")).lower()
        if status in ("success", "ok", "accepted"):
            return True, None
        if status and status != "success":
            reason = parsed.get("text") or parsed.get("message") or parsed.get("error") or body_text[:500]
            return False, f"CTM rejected: {reason}"
    # No recognizable status field — treat 2xx as success.
    return True, None


def _record_forward_result(
    form_row: MetaLeadForm,
    lead_row: Optional[PowerDialerLead],
    ok: bool,
    status_code: Optional[int],
    error: Optional[str],
) -> None:
    """Update both the form aggregate row and the per-lead row in one place."""
    now = datetime.utcnow()
    form_row.last_forward_status_code = status_code
    if ok:
        form_row.last_forwarded_at = now
        form_row.last_forward_error = None
        form_row.forward_error_count = 0
    else:
        form_row.last_forward_error = (error or "")[:2000]
        form_row.forward_error_count = (form_row.forward_error_count or 0) + 1
    form_row.updated_at = now

    if lead_row is not None:
        lead_row.ctm_last_status_code = status_code
        lead_row.ctm_last_attempt_at = now
        lead_row.ctm_attempt_count = (lead_row.ctm_attempt_count or 0) + 1
        if ok:
            lead_row.ctm_forward_status = 'success'
            lead_row.ctm_forwarded_at = now
            lead_row.ctm_last_error = None
        else:
            lead_row.ctm_forward_status = 'failed'
            lead_row.ctm_last_error = (error or "")[:2000]


@celery_app.task(
    name="app.workers.ctm_forward_tasks.forward_lead_to_ctm",
    bind=True,
    autoretry_for=(Exception,),
    max_retries=5,
    retry_backoff=30,
    retry_backoff_max=3600,
    retry_jitter=True,
)
def forward_lead_to_ctm(self, lead_id: int, force: bool = False) -> dict:
    """
    POST a PowerDialerLead to the CTM FormReactor URL configured on its
    matching `meta_lead_forms` row. No-op if forwarding is disabled or no URL
    is set. Persists status + error on both the form row and the lead row.

    `force=True` re-fires the lead even if already marked `success`. Manual
    retries from the monitoring UI use this; the on-creation path leaves it
    `False`.
    """
    db = SessionLocal()
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead:
            logger.warning(f"[ctm-forward] lead {lead_id} not found; skipping")
            return {"status": "skipped", "reason": "lead_missing"}

        if not lead.form_id:
            return {"status": "skipped", "reason": "no_form_id"}

        # Idempotency: don't re-forward an already-synced lead unless caller asks.
        if not force and lead.ctm_forward_status == 'success':
            return {"status": "skipped", "reason": "already_synced"}

        form_row = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == lead.organization_id,
                MetaLeadForm.form_id == lead.form_id,
            )
            .first()
        )

        if not form_row:
            logger.info(
                f"[ctm-forward] no meta_lead_forms row for org={lead.organization_id} "
                f"form={lead.form_id}; skipping"
            )
            lead.ctm_forward_status = 'skipped'
            lead.ctm_last_error = 'form_not_registered'
            lead.ctm_last_attempt_at = datetime.utcnow()
            db.commit()
            return {"status": "skipped", "reason": "form_not_registered"}

        if not form_row.forwarding_enabled or not form_row.ctm_receiver_url:
            lead.ctm_forward_status = 'skipped'
            lead.ctm_last_error = 'forwarding_disabled' if not form_row.forwarding_enabled else 'no_url'
            lead.ctm_last_attempt_at = datetime.utcnow()
            db.commit()
            return {"status": "skipped", "reason": "forwarding_disabled"}

        # Mark in-flight so the UI can render a "Pending" badge while the POST runs.
        lead.ctm_forward_status = 'queued'
        lead.ctm_last_attempt_at = datetime.utcnow()
        db.commit()

        # CTM FormReactor expects application/x-www-form-urlencoded with
        # bracketed keys: custom_fields[k]=v, paid_attribution[k]=v. We build
        # the body ourselves via urlencode so httpx can't re-interpret it.
        payload = build_ctm_formreactor_payload(lead)
        body = urlencode(payload)

        status_code: Optional[int] = None
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(
                    form_row.ctm_receiver_url,
                    content=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            status_code = response.status_code
            ok, error_msg = _ctm_response_ok(status_code, response.text or "")
            if ok:
                _record_forward_result(form_row, lead, True, status_code, None)
                db.commit()
                logger.info(
                    f"[ctm-forward] OK lead={lead_id} form={lead.form_id} status={status_code}"
                )
                return {"status": "forwarded", "status_code": status_code}

            # Failure — either non-2xx OR CTM returned {"status":"error"} in body.
            _record_forward_result(form_row, lead, False, status_code, error_msg or response.text[:500])
            db.commit()
            logger.warning(
                f"[ctm-forward] rejected lead={lead_id} form={lead.form_id} "
                f"status={status_code} body={response.text[:300]}"
            )
            # Raise so Celery autoretry triggers — transient 5xx will recover,
            # persistent validation errors will exhaust retries and stop.
            raise RuntimeError(error_msg or f"HTTP {status_code}: {response.text[:500]}")

        except httpx.HTTPError as http_err:
            _record_forward_result(form_row, lead, False, status_code, f"network: {http_err}")
            db.commit()
            raise

    except Exception as e:
        logger.error(f"[ctm-forward] lead={lead_id} error: {e}")
        raise
    finally:
        db.close()


# =============================================================================
# Bulk re-sync (manual sync from the monitoring UI)
# =============================================================================


def _resync_lock_key(form_id: str) -> str:
    return f"ctm_resync_lock:{form_id}"


def acquire_bulk_resync_lock(form_id: str) -> bool:
    """Return True if we acquired the per-form bulk-resync lock."""
    from app.services.cache_service import get_redis_client

    client = get_redis_client()
    if client is None:
        # If Redis is down we'd rather not block ops on a safety lock.
        return True
    return bool(client.set(_resync_lock_key(form_id), "1", nx=True, ex=BULK_RESYNC_LOCK_TTL_SECONDS))


def release_bulk_resync_lock(form_id: str) -> None:
    from app.services.cache_service import get_redis_client

    client = get_redis_client()
    if client is None:
        return
    try:
        client.delete(_resync_lock_key(form_id))
    except Exception:
        # Lock will expire naturally via TTL.
        pass


@celery_app.task(
    name="app.workers.ctm_forward_tasks.bulk_resync_form",
    bind=True,
)
def bulk_resync_form(
    self,
    form_id: str,
    organization_id: str,
    start_iso: str,
    end_iso: str,
    only_failed: bool = True,
    force: bool = False,
    override_disabled: bool = False,
    requested_by_user_id: Optional[int] = None,
) -> dict:
    """
    Re-fire CTM forwarding for every PowerDialerLead in (form_id, date range).
    Driver task for the manual-sync button. Splits the work into individual
    `forward_lead_to_ctm` invocations (each with its own retry policy) staggered
    50ms apart so we don't hammer CTM.

    Caller (the API route) is responsible for validating range bounds and
    acquiring the Redis lock. This task releases the lock when it finishes.
    """
    db = SessionLocal()
    try:
        start = datetime.fromisoformat(start_iso)
        end = datetime.fromisoformat(end_iso)

        form_row = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == organization_id,
                MetaLeadForm.form_id == form_id,
            )
            .first()
        )
        if not form_row:
            logger.warning(f"[ctm-bulk-resync] form {form_id} not found")
            return {"queued": 0, "skipped_already_synced": 0, "error": "form_not_found"}

        if not form_row.forwarding_enabled and not override_disabled:
            return {
                "queued": 0,
                "skipped_already_synced": 0,
                "error": "forwarding_disabled",
            }

        if not form_row.ctm_receiver_url:
            return {"queued": 0, "skipped_already_synced": 0, "error": "no_url"}

        q = (
            db.query(PowerDialerLead)
            .filter(
                PowerDialerLead.organization_id == organization_id,
                PowerDialerLead.form_id == form_id,
                PowerDialerLead.created_at >= start,
                PowerDialerLead.created_at <= end,
            )
        )
        if only_failed:
            # NULL = pre-feature, treat as never-tried; failed = explicit failure.
            q = q.filter(
                (PowerDialerLead.ctm_forward_status.is_(None))
                | (PowerDialerLead.ctm_forward_status.in_(['failed', 'queued', 'skipped']))
            )

        leads = q.order_by(PowerDialerLead.created_at.asc()).all()
        if len(leads) > BULK_RESYNC_MAX_LEADS:
            return {
                "queued": 0,
                "skipped_already_synced": 0,
                "error": f"too_many_leads:{len(leads)}",
            }

        skipped_already = 0
        queued = 0
        for i, lead in enumerate(leads):
            if not force and lead.ctm_forward_status == 'success':
                skipped_already += 1
                continue
            # Mark as queued upfront so the UI updates immediately.
            lead.ctm_forward_status = 'queued'
            forward_lead_to_ctm.apply_async(
                kwargs={"lead_id": lead.id, "force": force},
                # Celery countdown accepts floats — int() would truncate the
                # first 20 leads to 0s and dispatch them in a single burst.
                countdown=i * 0.05,  # 50ms stagger -> 20 leads/sec
            )
            queued += 1
        db.commit()

        logger.info(
            f"[ctm-bulk-resync] form={form_id} requested_by={requested_by_user_id} "
            f"queued={queued} skipped_already_synced={skipped_already} "
            f"range=[{start_iso},{end_iso}] only_failed={only_failed} force={force}"
        )
        return {"queued": queued, "skipped_already_synced": skipped_already}

    finally:
        db.close()
        release_bulk_resync_lock(form_id)
