"""
Auto-Dialer Rep Management and Utility Endpoints.

Endpoints for:
- Rep listing and management
- Rep dequeue functionality
- Twilio phone number listing
- Audio file serving
- Google Sheets import
"""

import logging
import uuid
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, HTTPException, Request, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.db.session import get_db
from app.models.sqlalchemy_models import User, PowerDialerLead, OrganizationMember
from app.core.security import get_current_user, validate_path_segment
from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Auto-Dialer - Reps"])


# =============================================================================
# Pydantic Models
# =============================================================================

class RepResponse(BaseModel):
    """Rep user info for account assignment."""
    id: int
    email: str
    full_name: Optional[str]
    role: str

    class Config:
        from_attributes = True


class SheetsImportRequest(BaseModel):
    """Request to import leads from Google Sheets."""
    sheet_id: str
    range: str = "A:B"  # Default to columns A (phone) and B (name)


# =============================================================================
# Rep Management Endpoints
# =============================================================================

@router.get("/reps", response_model=List[RepResponse])
async def list_reps(
    limit: int = Query(100, ge=1, le=500, description="Maximum reps to return"),
    offset: int = Query(0, ge=0, description="Number of reps to skip"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all users with rep or rep_admin role with pagination.

    These are the sales reps that can be assigned to accounts.
    James (rep_admin) can select which rep handles which facility.
    """
    org_user_ids = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == ctx.org_id,
        OrganizationMember.status == 'active',
    )
    reps = db.query(User).filter(
        User.role.in_(['rep', 'rep_admin']),
        User.is_active == True,
        User.id.in_(org_user_ids),
    ).offset(offset).limit(limit).all()

    return [
        RepResponse(
            id=rep.id,
            email=rep.email,
            full_name=rep.full_name,
            role=rep.role
        )
        for rep in reps
    ]


# =============================================================================
# Rep Dequeue
# =============================================================================

@router.post("/dequeue")
async def dequeue_for_rep(request: Request):
    """
    Endpoint for rep to connect to queued caller.

    Rep's phone/browser calls this to pick up the next caller in queue.
    Note: This is a Twilio webhook, no auth required.
    """
    from app.services.auto_dialer_service import RepDialerSessionManager

    # Get any active session for dequeue (queue is shared)
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()

    if sessions:
        session = list(sessions.values())[0]
        twiml = session.dequeue_call()
    else:
        # Fallback TwiML if no sessions
        from twilio.twiml.voice_response import VoiceResponse
        twiml = VoiceResponse()
        twiml.say("No active dialer session found.", voice="Polly.Matthew")

    return Response(
        content=str(twiml),
        media_type="application/xml"
    )


@router.get("/rep/connect-url")
async def get_rep_connect_url():
    """
    Get the URL that a rep should call to connect to the queue.

    This is used by the UI to show the rep how to connect.
    """
    from app.core.config import settings

    return {
        "dequeue_url": f"{settings.TWILIO_WEBHOOK_BASE_URL}/api/v1/auto-dialer/dequeue",
        "instructions": "Call this URL from Twilio Client or configure as phone webhook"
    }


# =============================================================================
# Twilio Phone Numbers
# =============================================================================

@router.get("/twilio/phone-numbers")
async def list_twilio_phone_numbers():
    """
    List all phone numbers available in your Twilio account.

    Returns numbers with their capabilities (voice, SMS, MMS).
    Note: HIPAA-eligible numbers are from HIPAA-enabled Twilio accounts.
    """
    from twilio.rest import Client
    from app.core.config import settings

    if not settings.TWILIO_ACCOUNT_SID or not settings.TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=400, detail="Twilio credentials not configured")

    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        # Fetch all incoming phone numbers
        incoming_numbers = client.incoming_phone_numbers.list()

        numbers = []
        for num in incoming_numbers:
            numbers.append({
                "phone_number": num.phone_number,
                "friendly_name": num.friendly_name,
                "sid": num.sid,
                "capabilities": {
                    "voice": num.capabilities.get("voice", False),
                    "sms": num.capabilities.get("sms", False),
                    "mms": num.capabilities.get("mms", False),
                    "fax": num.capabilities.get("fax", False),
                },
                "status": num.status,
                "date_created": str(num.date_created) if num.date_created else None,
            })

        return {
            "count": len(numbers),
            "account_sid": settings.TWILIO_ACCOUNT_SID[:10] + "...",
            "numbers": numbers,
            "hipaa_note": "To use HIPAA-eligible numbers, ensure your Twilio account has a signed BAA and is configured for HIPAA compliance."
        }
    except Exception as e:
        logger.error(f"Error fetching Twilio phone numbers: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch phone numbers: {str(e)}")


# =============================================================================
# Audio Serving (Twilio Callback - No Auth)
# =============================================================================

@router.get("/audio/{message_hash}")
async def get_audio(message_hash: str):
    """
    Serve cached ElevenLabs audio for Twilio to play.

    This is a Twilio callback - no authentication required.
    Audio is cached per-message, not per-session.
    """
    from app.services.auto_dialer_service import RepDialerSessionManager

    # Use the session manager to find any active session that might have the audio
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()

    # Try each session's cache
    for session in sessions.values():
        config = session.get_config()
        audio_bytes = session.get_cached_audio(config.transfer_message)
        if audio_bytes:
            return Response(
                content=audio_bytes,
                media_type="audio/basic",
                headers={
                    "Content-Disposition": "inline",
                    "Cache-Control": "public, max-age=3600",
                }
            )

    raise HTTPException(status_code=404, detail="Audio not found")


# =============================================================================
# Import from External Sources
# =============================================================================

@router.post("/import/sheets")
async def import_from_sheets(
    request: SheetsImportRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Import leads from a Google Sheet.

    Expects phone numbers in column A and optional names in column B.
    Requires authentication.
    """
    import httpx
    from app.core.config import settings
    from app.services.auto_dialer_service import get_rep_dialer_session_sync
    from app.models.auto_dialer_schemas import DialerLead

    # Get the current user's dialer session
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    try:
        # Use Google Sheets API to fetch data
        api_key = settings.GOOGLE_SHEETS_API_KEY
        if not api_key:
            raise HTTPException(status_code=400, detail="Google Sheets API key not configured")

        validate_path_segment(request.sheet_id, "sheet_id")
        validate_path_segment(request.range, "range", pattern=r"^[a-zA-Z0-9:!_\- ]+$")
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{request.sheet_id}/values/{request.range}"
        params = {"key": api_key}

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)

            if response.status_code != 200:
                logger.error(f"Google Sheets API error: {response.text}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Failed to fetch Google Sheet: {response.json().get('error', {}).get('message', 'Unknown error')}"
                )

            data = response.json()
            rows = data.get("values", [])

            if not rows:
                raise HTTPException(status_code=400, detail="No data found in sheet")

            # Convert rows to leads
            leads = []
            for idx, row in enumerate(rows):
                if not row or not row[0]:
                    continue

                phone = row[0].strip()
                # Skip header row if it looks like a header
                if phone.lower() in ['phone', 'phone number', 'number', 'tel', 'telephone']:
                    continue

                # Format phone number
                phone_digits = ''.join(filter(str.isdigit, phone))
                if len(phone_digits) == 10:
                    phone_formatted = f"+1{phone_digits}"
                elif len(phone_digits) == 11 and phone_digits.startswith('1'):
                    phone_formatted = f"+{phone_digits}"
                else:
                    phone_formatted = f"+1{phone_digits}"  # Assume US

                name = row[1].strip() if len(row) > 1 else None

                leads.append(DialerLead(
                    id=f"sheets-{request.sheet_id[:8]}-{idx}",
                    phone_number=phone_formatted,
                    name=name if name else None,
                    source="google_sheets",
                ))

            if not leads:
                raise HTTPException(status_code=400, detail="No valid phone numbers found in sheet")

            # Add leads to queue
            added = service.add_leads(leads)

            return {
                "added": added,
                "total_queued": len(service.get_queue()),
                "source": f"Google Sheet: {request.sheet_id[:8]}..."
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error importing from Google Sheets: {e}")
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")
