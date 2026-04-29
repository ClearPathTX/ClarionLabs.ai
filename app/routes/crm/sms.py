"""
CRM SMS API — send SMS to leads from the CRM interface.

Messages are sent via Twilio and logged as activity notes on the lead.
Requires TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_SMS_FROM_NUMBER in env.
"""

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMLead, CRMNote
from app.models.sqlalchemy_models import User
from app.core.config import settings
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE


router = APIRouter(tags=["CRM - SMS"])


# =============================================================================
# SCHEMAS
# =============================================================================

class SMSSendRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1600)
    to_phone: Optional[str] = None  # If not provided, uses lead's contact_phone


class SMSSendResponse(BaseModel):
    success: bool
    message_sid: Optional[str] = None
    error: Optional[str] = None
    note_id: Optional[str] = None


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/leads/{lead_id}/sms", response_model=SMSSendResponse)
async def send_sms_to_lead(
    request: Request,
    lead_id: int = Path(...),
    sms_data: SMSSendRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Send an SMS to a lead and log it as an activity note."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    # Check Twilio config
    if not settings.TWILIO_ACCOUNT_SID or not settings.TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=503, detail="SMS service not configured (missing Twilio credentials)")
    if not settings.TWILIO_SMS_FROM_NUMBER:
        raise HTTPException(status_code=503, detail="SMS service not configured (missing TWILIO_SMS_FROM_NUMBER)")

    # Determine destination phone
    to_phone = sms_data.to_phone or lead.contact_phone
    if not to_phone:
        raise HTTPException(status_code=400, detail="No phone number available for this lead")

    # Clean phone number — ensure E.164 format
    clean_digits = ''.join(filter(str.isdigit, to_phone))
    if len(clean_digits) == 10:
        to_phone_e164 = f"+1{clean_digits}"
    elif len(clean_digits) == 11 and clean_digits.startswith('1'):
        to_phone_e164 = f"+{clean_digits}"
    else:
        to_phone_e164 = f"+{clean_digits}" if not to_phone.startswith('+') else to_phone

    # Send via Twilio
    try:
        from twilio.rest import Client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        message = client.messages.create(
            body=sms_data.message,
            from_=settings.TWILIO_SMS_FROM_NUMBER,
            to=to_phone_e164,
        )

        message_sid = message.sid
        logger.info(f"SMS sent to lead {lead_id}: SID={message_sid}")

    except ImportError:
        raise HTTPException(status_code=503, detail="Twilio library not installed")
    except Exception as e:
        logger.error(f"Failed to send SMS to lead {lead_id}: {e}")
        return SMSSendResponse(success=False, error=str(e))

    # Log as activity note on the lead
    note_id = str(uuid.uuid4())
    note = CRMNote(
        id=note_id,
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=f"📱 SMS sent: {sms_data.message}",
        note_type="system",
        metadata_json={
            "type": "sms_outbound",
            "message_sid": message_sid,
            "to_phone": to_phone_e164,
            "from_phone": settings.TWILIO_SMS_FROM_NUMBER,
        },
    )
    db.add(note)

    # Update lead activity
    lead.last_activity_at = datetime.utcnow()
    if user:
        lead.last_modified_by_user_id = user.id

    db.commit()

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "sms", resource_id=message_sid,
              ip_address=get_client_ip(request),
              changes={"lead_id": lead_id, "to": to_phone_e164})

    return SMSSendResponse(
        success=True,
        message_sid=message_sid,
        note_id=note_id,
    )


# =============================================================================
# INBOUND SMS WEBHOOK (Twilio)
# =============================================================================

def _validate_twilio_signature(request: Request, form_data: dict) -> bool:
    """Validate that the request actually came from Twilio using X-Twilio-Signature."""
    try:
        from twilio.request_validator import RequestValidator
        auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        if not auth_token:
            logger.warning("TWILIO_AUTH_TOKEN not set — skipping signature validation")
            return True  # Allow in dev if token not configured
        validator = RequestValidator(auth_token)
        signature = request.headers.get('X-Twilio-Signature', '')
        url = str(request.url)
        return validator.validate(url, form_data, signature)
    except ImportError:
        logger.warning("twilio package not installed — skipping signature validation")
        return True
    except Exception as e:
        logger.error(f"Twilio signature validation error: {e}")
        return False


@router.post("/sms/inbound")
async def receive_inbound_sms(
    request: Request,
    db: Session = Depends(get_crm_db),
):
    """
    Twilio webhook for incoming SMS replies.
    Matches sender phone to a CRM lead and logs the message as a note.
    Configure in Twilio console: POST https://api.clarionlabs.ai/crm/sms/inbound
    """
    try:
        form = await request.form()
        form_dict = {k: str(v) for k, v in form.items()}

        # Validate Twilio signature to prevent spoofing
        if not _validate_twilio_signature(request, form_dict):
            logger.warning("Inbound SMS rejected — invalid Twilio signature")
            raise HTTPException(status_code=403, detail="Invalid signature")

        from_number = form_dict.get('From', '')
        body = form_dict.get('Body', '')
        message_sid = form_dict.get('MessageSid', '')

        if not from_number or not body:
            return {"status": "ignored", "reason": "missing From or Body"}

        # Normalize phone for matching (strip +1 prefix, keep digits)
        digits = ''.join(c for c in from_number if c.isdigit())
        if len(digits) == 11 and digits.startswith('1'):
            digits = digits[1:]

        # Find lead by phone hash (preferred) or fallback to raw phone substring
        from sqlalchemy import or_
        if len(digits) < 10:
            logger.info(f"Inbound SMS from {from_number} — phone too short to match")
            return {"status": "ignored", "reason": "phone too short"}

        phone_hash = _hash_phone(digits)
        conditions = []
        if phone_hash:
            conditions.append(CRMLead.contact_phone_hash == phone_hash)
        conditions.append(CRMLead.contact_phone.contains(digits[-10:]))
        conditions.append(CRMLead.phone.contains(digits[-10:]))

        lead = db.query(CRMLead).filter(
            or_(*conditions),
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
        ).order_by(CRMLead.created_at.desc()).first()

        if not lead:
            logger.info(f"Inbound SMS from {from_number} — no matching lead found")
            return {"status": "no_match", "from": from_number}

        # Log as inbound note
        note_id = str(uuid.uuid4())
        note = CRMNote(
            id=note_id,
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=None,
            content=f"📱 Inbound SMS from {from_number}:\n\n{body}",
            note_type="call_note",
            metadata_json={"subtype": "sms_inbound", "from": from_number, "message_sid": message_sid},
        )
        db.add(note)
        lead.last_activity_at = datetime.now()
        db.commit()

        logger.info(f"Inbound SMS logged on lead {lead.id} from {from_number}")
        return {"status": "logged", "lead_id": lead.id, "note_id": note_id}

    except HTTPException:
        raise  # Let 403 etc. propagate as-is
    except Exception as e:
        logger.error(f"Inbound SMS webhook error: {e}")
        return {"status": "error", "detail": str(e)}


def _hash_phone(digits: str) -> Optional[str]:
    """Hash a phone number for lookup (matches the PII hash stored on leads)."""
    try:
        import hashlib
        key = getattr(settings, 'PII_HASH_KEY', '')
        if not key:
            return None
        return hashlib.sha256(f"{key}:{digits}".encode()).hexdigest()
    except Exception:
        return None
