"""
Forward a newly-inserted Meta lead to a CallTrackingMetrics FormReactor URL.

Replaces the old Zapier email-forwarding path. Configured per-form via the
`meta_lead_forms` table (`ctm_receiver_url` + `forwarding_enabled`). Each
form points at its own CTM FormReactor endpoint.
"""
from datetime import datetime
from typing import Any, Dict, Optional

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


def build_ctm_formreactor_payload(lead: PowerDialerLead) -> Dict[str, Any]:
    """
    Build the JSON body for a CTM FormReactor POST.

    Standard fields go to CTM's documented keys (phone_number, country_code,
    caller_name, email). Everything else from the Meta form payload is passed
    through as custom fields so tracking-source / insurance rules on the CTM
    side still see the data they expect.
    """
    name_parts = _split_name(lead.full_name)
    email = None
    responses = dict(lead.form_responses or {})

    for key in ("email", "email_address", "work_email", "e_mail"):
        if responses.get(key):
            email = responses.pop(key)
            break

    payload: Dict[str, Any] = {
        "phone_number": lead.phone_number or "",
        "country_code": "US",
        "caller_name": lead.full_name or "",
        "first_name": name_parts["first_name"],
        "last_name": name_parts["last_name"],
        "email": email or "",
        "state": lead.state or "",
        "meta_lead_id": lead.meta_lead_id or "",
        "form_id": lead.form_id or "",
        "form_name": lead.form_name or "",
        "ad_id": lead.ad_id or "",
        "ad_name": lead.ad_name or "",
        "campaign_id": lead.campaign_id or "",
        "campaign_name": lead.campaign_name or "",
        "facility": lead.facility_name or "",
    }

    for k, v in responses.items():
        if k in payload:
            continue
        if isinstance(v, (list, tuple)):
            payload[k] = ", ".join(str(x) for x in v)
        else:
            payload[k] = v

    return payload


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

        payload = build_ctm_formreactor_payload(lead)

        status_code: Optional[int] = None
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(
                    form_row.ctm_receiver_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
            status_code = response.status_code
            ok = 200 <= response.status_code < 300
            if ok:
                _record_forward_result(form_row, True, status_code, None)
                db.commit()
                logger.info(
                    f"[ctm-forward] OK lead={lead_id} form={lead.form_id} status={status_code}"
                )
                return {"status": "forwarded", "status_code": status_code}

            error_text = f"HTTP {status_code}: {response.text[:500]}"
            _record_forward_result(form_row, False, status_code, error_text)
            db.commit()
            logger.warning(
                f"[ctm-forward] non-2xx lead={lead_id} form={lead.form_id} "
                f"status={status_code} body={response.text[:300]}"
            )
            # Raise so Celery autoretry triggers — transient 5xx will recover,
            # persistent 4xx will exhaust retries and stop.
            raise RuntimeError(error_text)

        except httpx.HTTPError as http_err:
            _record_forward_result(form_row, False, status_code, f"network: {http_err}")
            db.commit()
            raise

    except Exception as e:
        logger.error(f"[ctm-forward] lead={lead_id} error: {e}")
        raise
    finally:
        db.close()
