"""
Forward a newly-inserted Meta lead to a CallTrackingMetrics FormReactor URL.

Replaces the old Zapier email-forwarding path. Configured per-form via the
`meta_lead_forms` table (`ctm_receiver_url` + `forwarding_enabled`). Each
form points at its own CTM FormReactor endpoint.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx
from loguru import logger

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import MetaLeadForm, PowerDialerLead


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
    ok: bool,
    status_code: Optional[int],
    error: Optional[str],
) -> None:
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


@celery_app.task(
    name="app.workers.ctm_forward_tasks.forward_lead_to_ctm",
    bind=True,
    autoretry_for=(Exception,),
    max_retries=5,
    retry_backoff=30,
    retry_backoff_max=3600,
    retry_jitter=True,
)
def forward_lead_to_ctm(self, lead_id: int) -> dict:
    """
    POST a newly-inserted PowerDialerLead to the CTM FormReactor URL configured
    on its matching `meta_lead_forms` row. No-op if forwarding is disabled or
    no URL is set. Persists status + error on the form row.
    """
    db = SessionLocal()
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead:
            logger.warning(f"[ctm-forward] lead {lead_id} not found; skipping")
            return {"status": "skipped", "reason": "lead_missing"}

        if not lead.form_id:
            return {"status": "skipped", "reason": "no_form_id"}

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
            return {"status": "skipped", "reason": "form_not_registered"}

        if not form_row.forwarding_enabled or not form_row.ctm_receiver_url:
            return {"status": "skipped", "reason": "forwarding_disabled"}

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
                _record_forward_result(form_row, True, status_code, None)
                db.commit()
                logger.info(
                    f"[ctm-forward] OK lead={lead_id} form={lead.form_id} status={status_code}"
                )
                return {"status": "forwarded", "status_code": status_code}

            # Failure — either non-2xx OR CTM returned {"status":"error"} in body.
            _record_forward_result(form_row, False, status_code, error_msg or response.text[:500])
            db.commit()
            logger.warning(
                f"[ctm-forward] rejected lead={lead_id} form={lead.form_id} "
                f"status={status_code} body={response.text[:300]}"
            )
            # Raise so Celery autoretry triggers — transient 5xx will recover,
            # persistent validation errors will exhaust retries and stop.
            raise RuntimeError(error_msg or f"HTTP {status_code}: {response.text[:500]}")

        except httpx.HTTPError as http_err:
            _record_forward_result(form_row, False, status_code, f"network: {http_err}")
            db.commit()
            raise

    except Exception as e:
        logger.error(f"[ctm-forward] lead={lead_id} error: {e}")
        raise
    finally:
        db.close()
