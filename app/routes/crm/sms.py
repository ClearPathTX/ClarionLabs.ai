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

from .helpers import get_user_or_api_key, get_org_id_for_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMEnhancement, CRMLeadNote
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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Send an SMS to a lead and log it as an activity note."""
    org_id = get_org_id_for_user(user, db)

    # Verify lead exists and belongs to org
    lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if org_id and lead.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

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
    note = CRMLeadNote(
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
