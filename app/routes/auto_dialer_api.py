"""
Auto-Dialer API Routes.

Endpoints for:
- Starting/stopping/pausing the dialer
- Managing lead queue
- Twilio webhooks for call handling
- Rep dequeue functionality
- Statistics and monitoring
- Admin dashboard (per-rep session management)
- Lead assignment management
"""

import logging
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, HTTPException, Request, Form, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import func, Integer, text
from pydantic import BaseModel

from app.db.session import get_app_db, MarketingSessionLocal
from app.models.sqlalchemy_models import User, PowerDialerLead, RepDialerSessionDB
from app.models.auto_dialer_schemas import (
    DialerConfig,
    DialerLead,
    DialerState,
    DialerCall,
    Facility,
    FacilityRepAssignment,
    AssignRepToFacilityRequest,
    RemoveRepFromFacilityRequest,
    FacilitySelectionRequest,
    StartDialerRequest,
    PauseDialerRequest,
    AddLeadsRequest,
    DialerStatsResponse,
    TestCallRequest,
    BlockLeadRequest,
    LocalPresenceConfig,
    # Admin schemas
    RepSessionStatus,
    AdminDashboardResponse,
    LeadAssignmentRequest,
    LeadAssignmentResponse,
    UnassignLeadsRequest,
    UnassignLeadsResponse,
    FacilityLeadSummary,
)
from app.services.auto_dialer_service import (
    get_auto_dialer_service,
    get_rep_dialer_session_sync,
    get_service_for_call,
    RepDialerSessionManager,
    AutoDialerService,
)
from app.core.security import get_current_user, get_current_active_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auto-dialer", tags=["Auto-Dialer"])


# =============================================================================
# Dialer Control
# =============================================================================

@router.post("/start", response_model=DialerState)
async def start_dialer(request: StartDialerRequest):
    """
    Start the auto-dialer.

    Optionally provide leads and/or configuration.
    """
    service = get_auto_dialer_service()

    # Add leads if provided
    if request.leads:
        service.add_leads(request.leads)

    # Update config if provided
    if request.config:
        service.update_config(request.config)

    state = await service.start(request.config)
    return state


@router.post("/stop", response_model=DialerState)
async def stop_dialer():
    """Stop the auto-dialer completely."""
    service = get_auto_dialer_service()
    state = await service.stop()
    return state


@router.post("/pause", response_model=DialerState)
async def pause_dialer(request: PauseDialerRequest):
    """Pause or resume the auto-dialer."""
    service = get_auto_dialer_service()

    if request.paused:
        state = service.pause()
    else:
        state = service.resume()

    return state


# =============================================================================
# Test Mode Control
# =============================================================================

class TestModeRequest(BaseModel):
    """Request to enable/disable test mode."""
    enabled: bool
    phone_number: Optional[str] = None  # E.164 format, e.g., "+12392706650"
    transfer_number: Optional[str] = None  # E.164 format, e.g., "+18447079193"


class TestModeResponse(BaseModel):
    """Response with current test mode settings."""
    test_mode: bool
    test_phone_number: Optional[str] = None
    test_transfer_number: Optional[str] = None
    message: str


@router.post("/test-mode", response_model=TestModeResponse)
async def set_test_mode(request: TestModeRequest):
    """
    Enable or disable test mode.

    When enabled:
    - Only the specified phone number will be dialed
    - Calls will transfer to the specified transfer number
    - No other leads will be called

    Example request for Flagler test:
    {
        "enabled": true,
        "phone_number": "+12392706650",
        "transfer_number": "+18447079193"
    }
    """
    service = get_auto_dialer_service()
    config = service.get_config()

    config.test_mode = request.enabled

    if request.enabled:
        # Normalize phone numbers to E.164 format
        if request.phone_number:
            phone = request.phone_number.strip()
            digits = ''.join(c for c in phone if c.isdigit())
            if len(digits) == 10:
                config.test_phone_number = f"+1{digits}"
            elif len(digits) == 11 and digits.startswith('1'):
                config.test_phone_number = f"+{digits}"
            else:
                config.test_phone_number = f"+{digits}" if digits else None
        else:
            config.test_phone_number = None

        if request.transfer_number:
            transfer = request.transfer_number.strip()
            digits = ''.join(c for c in transfer if c.isdigit())
            if len(digits) == 10:
                config.test_transfer_number = f"+1{digits}"
            elif len(digits) == 11 and digits.startswith('1'):
                config.test_transfer_number = f"+{digits}"
            else:
                config.test_transfer_number = f"+{digits}" if digits else None
        else:
            config.test_transfer_number = None

        logger.info(
            f"[TEST MODE ENABLED] Phone: {config.test_phone_number}, "
            f"Transfer: {config.test_transfer_number}"
        )
        message = f"Test mode enabled. Only calling {config.test_phone_number}, transferring to {config.test_transfer_number}"
    else:
        config.test_phone_number = None
        config.test_transfer_number = None
        logger.info("[TEST MODE DISABLED] Normal dialing resumed")
        message = "Test mode disabled. Normal dialing resumed."

    service.update_config(config)

    return TestModeResponse(
        test_mode=config.test_mode,
        test_phone_number=config.test_phone_number,
        test_transfer_number=config.test_transfer_number,
        message=message
    )


@router.get("/test-mode", response_model=TestModeResponse)
async def get_test_mode():
    """Get current test mode settings."""
    service = get_auto_dialer_service()
    config = service.get_config()

    if config.test_mode:
        message = f"Test mode is ON. Only calling {config.test_phone_number}"
    else:
        message = "Test mode is OFF. Normal dialing."

    return TestModeResponse(
        test_mode=config.test_mode,
        test_phone_number=config.test_phone_number,
        test_transfer_number=config.test_transfer_number,
        message=message
    )


class RepAvailableRequest(BaseModel):
    available: bool


@router.post("/rep-available", response_model=DialerState)
async def set_rep_availability(request: RepAvailableRequest):
    """Set rep availability status (controls whether dialer makes calls)."""
    service = get_auto_dialer_service()
    service.set_rep_available(request.available)
    return service.get_state()


@router.get("/status", response_model=DialerState)
async def get_dialer_status():
    """Get current dialer status."""
    service = get_auto_dialer_service()
    return service.get_state()


@router.get("/debug")
async def get_dialer_debug():
    """Get debug info about dialing task."""
    service = get_auto_dialer_service()
    task_running = service._dialing_task is not None and not service._dialing_task.done()
    task_cancelled = service._dialing_task.cancelled() if service._dialing_task else False
    task_exception = None
    if service._dialing_task and service._dialing_task.done():
        try:
            service._dialing_task.exception()
        except Exception as e:
            task_exception = str(e)

    return {
        "status": service._state.status.value,
        "is_paused": service._state.is_paused,
        "rep_available": service._state.rep_available,
        "task_exists": service._dialing_task is not None,
        "task_running": task_running,
        "task_cancelled": task_cancelled,
        "task_exception": task_exception,
        "active_calls_count": len(service._active_calls),
        "agent_active_calls": {k: len(v) for k, v in service._agent_active_calls.items()}
    }


@router.get("/stats")
async def get_dialer_stats():
    """Get dialer statistics."""
    service = get_auto_dialer_service()
    return service.get_stats()


# =============================================================================
# Lead Queue Management
# =============================================================================

@router.post("/leads", response_model=dict)
async def add_leads(request: AddLeadsRequest):
    """Add leads to the dialing queue."""
    service = get_auto_dialer_service()
    added = service.add_leads(request.leads)
    return {"added": added, "total_queued": len(service.get_queue())}


@router.get("/leads", response_model=List[DialerLead])
async def get_queue():
    """Get all leads in the queue."""
    service = get_auto_dialer_service()
    return service.get_queue()


@router.delete("/leads", response_model=dict)
async def clear_queue():
    """Clear all leads from the queue."""
    service = get_auto_dialer_service()
    cleared = service.clear_queue()
    return {"cleared": cleared}


# =============================================================================
# Configuration
# =============================================================================

@router.get("/config", response_model=DialerConfig)
async def get_config():
    """Get current dialer configuration."""
    service = get_auto_dialer_service()
    return service.get_config()


@router.put("/config", response_model=DialerConfig)
async def update_config(config: DialerConfig):
    """Update dialer configuration."""
    service = get_auto_dialer_service()
    return service.update_config(config)


# =============================================================================
# Test Calls
# =============================================================================

@router.post("/test-call", response_model=DialerCall)
async def make_test_call(request: TestCallRequest):
    """
    Make a single test call.

    Use this to test the system before running the full dialer.
    """
    service = get_auto_dialer_service()

    call = await service.make_test_call(
        to_phone=request.to_phone,
        from_phone=request.from_phone,
        message=request.message,
        transfer_to=request.transfer_to,
    )

    if not call:
        raise HTTPException(status_code=500, detail="Failed to place test call")

    return call


# =============================================================================
# Twilio Webhooks
# =============================================================================

@router.post("/webhook/answered")
async def webhook_call_answered(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),  # AMD result: human, machine_start, machine_end_beep, etc.
):
    """
    Twilio webhook: Called when outbound call is answered.

    With AMD enabled, checks AnsweredBy to determine if human or machine.
    Only transfers to rep if a HUMAN answered the call.
    """
    from twilio.twiml.voice_response import VoiceResponse

    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    logger.info(f"[AMD] Webhook: Call answered - {CallSid}, AnsweredBy: {AnsweredBy}")
    logger.info(f"[AMD] Active calls in memory: {list(service._active_calls.keys())}")

    # Check AMD result - only transfer if human answered
    if AnsweredBy and AnsweredBy != "human":
        # Machine/voicemail detected - hang up immediately, don't transfer
        logger.info(f"[AMD] Machine detected ({AnsweredBy}) for {CallSid} - hanging up, will retry later")

        # Update the call record to mark as no-answer (for retry logic)
        service.handle_call_status(
            call_sid=CallSid,
            status="no-answer",  # Treat machine as no-answer for retry
            duration=0,
        )

        # Return TwiML to hang up
        response = VoiceResponse()
        response.hangup()
        return Response(
            content=str(response),
            media_type="application/xml"
        )

    # Human answered (or AMD not available) - play message and transfer
    logger.info(f"[AMD] Human detected for {CallSid} - proceeding with transfer")
    twiml = service.handle_call_answered(CallSid)

    return Response(
        content=str(twiml),
        media_type="application/xml"
    )


@router.post("/webhook/status")
async def webhook_call_status(
    request: Request,
    CallSid: str = Form(...),
    CallStatus: str = Form(...),
    CallDuration: str = Form(None),
):
    """
    Twilio webhook: Call status update.

    Tracks call lifecycle: initiated, ringing, answered, completed, etc.
    """
    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    duration = int(CallDuration) if CallDuration else None

    logger.info(f"Webhook: Status update - {CallSid} -> {CallStatus}")

    service.handle_call_status(
        call_sid=CallSid,
        status=CallStatus,
        duration=duration,
    )

    return Response(content="", media_type="application/xml")


@router.post("/webhook/queue-wait")
async def webhook_queue_wait(request: Request):
    """
    Twilio webhook: Called while caller waits in queue.

    Returns TwiML with hold message and music.
    """
    service = get_auto_dialer_service()
    twiml = service.get_queue_wait_twiml()

    return Response(
        content=str(twiml),
        media_type="application/xml"
    )


@router.post("/webhook/inbound")
async def webhook_inbound_call(
    request: Request,
    CallSid: str = Form(None),
    From: str = Form(None),
    To: str = Form(None),
):
    """
    Twilio webhook: Handle inbound calls to any of our Twilio numbers.

    When a lead calls back one of our numbers, this forwards the call
    to the configured rep phone number.
    """
    from twilio.twiml.voice_response import VoiceResponse, Dial

    import sys
    service = get_auto_dialer_service()

    sys.stderr.write(f"[INBOUND] Call from {From} to {To} (CallSid: {CallSid})\n")
    sys.stderr.flush()
    logger.info(f"Inbound call received: {From} -> {To} (CallSid: {CallSid})")

    # Get the rep phone number from config
    rep_number = service._config.rep_phone_number or "+18447079193"
    sys.stderr.write(f"[INBOUND] Forwarding to rep: {rep_number}\n")
    sys.stderr.flush()

    response = VoiceResponse()

    # Play a brief message
    response.say(
        "Thank you for calling back. Please hold while we connect you.",
        voice="Polly.Matthew"
    )

    # Dial the rep
    dial = Dial(
        caller_id=To,  # Use the Twilio number they called as caller ID
        timeout=30,
        action="/auto-dialer/webhook/inbound-status"
    )
    dial.number(rep_number)
    response.append(dial)

    logger.info(f"Forwarding inbound call from {From} to rep {rep_number}")

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/inbound-status")
async def webhook_inbound_status(
    request: Request,
    DialCallStatus: str = Form(None),
    CallSid: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
):
    """
    Twilio webhook: Called after inbound call dial completes.

    Handles cases where rep doesn't answer.
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    sys.stderr.write(f"[INBOUND-STATUS] DialCallStatus={DialCallStatus}, CallSid={CallSid}, DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Inbound call status: {DialCallStatus} (CallSid: {CallSid})")

    response = VoiceResponse()

    # Only show "not available" message for actual failures
    if DialCallStatus in ["no-answer", "busy", "failed", "canceled"]:
        response.say(
            "We're sorry, no one is available to take your call right now. "
            "Please try again later or leave a message after the beep.",
            voice="Polly.Matthew"
        )
        # Optionally record a voicemail
        response.record(
            max_length=120,
            transcribe=False,
            play_beep=True
        )

    return Response(
        content=str(response),
        media_type="application/xml"
    )


# =============================================================================
# Rep Dequeue
# =============================================================================

@router.post("/dequeue")
async def dequeue_for_rep(request: Request):
    """
    Endpoint for rep to connect to queued caller.

    Rep's phone/browser calls this to pick up the next caller in queue.
    """
    service = get_auto_dialer_service()
    twiml = service.dequeue_call()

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
        "dequeue_url": f"{settings.API_BASE_URL}/api/v1/auto-dialer/dequeue",
        "instructions": "Call this URL from Twilio Client or configure as phone webhook"
    }


# =============================================================================
# Import from External Sources
# =============================================================================

from pydantic import BaseModel

class SheetsImportRequest(BaseModel):
    """Request to import leads from Google Sheets."""
    sheet_id: str
    range: str = "A:B"  # Default to columns A (phone) and B (name)


@router.post("/import/sheets")
async def import_from_sheets(request: SheetsImportRequest):
    """
    Import leads from a Google Sheet.

    Expects phone numbers in column A and optional names in column B.
    """
    import httpx
    from app.core.config import settings

    service = get_auto_dialer_service()

    try:
        # Use Google Sheets API to fetch data
        api_key = settings.GOOGLE_SHEETS_API_KEY
        if not api_key:
            raise HTTPException(status_code=400, detail="Google Sheets API key not configured")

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


# =============================================================================
# Call History
# =============================================================================

@router.get("/calls", response_model=List[DialerCall])
async def get_recent_calls(limit: int = 50):
    """Get recent call history."""
    service = get_auto_dialer_service()
    return service.get_recent_calls(limit)


# =============================================================================
# Audio Serving (ElevenLabs)
# =============================================================================

@router.get("/audio/{message_hash}")
async def get_audio(message_hash: str):
    """
    Serve cached ElevenLabs audio for Twilio to play.

    The audio is generated when placing the call and cached.
    """
    service = get_auto_dialer_service()
    config = service.get_config()

    # Generate/retrieve audio for the current message (uses settings.ELEVENLABS_VOICE_ID)
    audio_bytes = service.get_cached_audio(config.transfer_message)

    if not audio_bytes:
        raise HTTPException(status_code=404, detail="Audio not found or generation failed")

    return Response(
        content=audio_bytes,
        media_type="audio/basic",  # ulaw format
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "public, max-age=3600",
        }
    )


# =============================================================================
# Block/DNC Lead Management
# =============================================================================

@router.post("/block")
async def block_lead(request: BlockLeadRequest):
    """
    Block a lead - add to DNC list, never call again.

    Use this when:
    - Rep successfully contacts a person (auto-blocked after 30s+ call)
    - Rep manually clicks "Block" or "Opt-Out" button
    """
    service = get_auto_dialer_service()
    success = service.block_lead(request.lead_id, request.reason)

    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")

    return {"success": True, "message": f"Lead blocked (reason: {request.reason})"}


@router.delete("/block/{phone_number}")
async def unblock_lead(phone_number: str):
    """Remove a phone number from the block/DNC list."""
    service = get_auto_dialer_service()

    # Format phone number
    if not phone_number.startswith("+"):
        digits = ''.join(filter(str.isdigit, phone_number))
        if len(digits) == 10:
            phone_number = f"+1{digits}"
        elif len(digits) == 11 and digits.startswith("1"):
            phone_number = f"+{digits}"

    success = service.unblock_lead(phone_number)

    if not success:
        raise HTTPException(status_code=404, detail="Phone number not in block list")

    return {"success": True, "message": f"Phone {phone_number} unblocked"}


@router.get("/blocked")
async def get_blocked_numbers():
    """Get all blocked/DNC phone numbers."""
    service = get_auto_dialer_service()
    blocked = service.get_blocked_numbers()
    return {
        "count": len(blocked),
        "blocked_numbers": [
            {"phone": phone, "reason": reason}
            for phone, reason in blocked.items()
        ]
    }


# =============================================================================
# Scheduled Retries
# =============================================================================

@router.get("/scheduled", response_model=List[DialerLead])
async def get_scheduled_leads():
    """Get all leads scheduled for retry."""
    service = get_auto_dialer_service()
    return service.get_scheduled_leads()


# =============================================================================
# Local Presence Configuration
# =============================================================================

@router.put("/local-presence")
async def update_local_presence(config: LocalPresenceConfig):
    """
    Update local presence (area code matching) configuration.

    Example:
    {
        "area_code_numbers": {
            "239": "+19541234567",
            "954": "+19549876543",
            "305": "+13051234567"
        },
        "default_from_number": "+19543028437",
        "enable_local_presence": true
    }
    """
    service = get_auto_dialer_service()
    current_config = service.get_config()

    current_config.area_code_numbers = config.area_code_numbers
    current_config.default_from_number = config.default_from_number
    current_config.enable_local_presence = config.enable_local_presence

    updated = service.update_config(current_config)

    return {
        "success": True,
        "message": f"Local presence configured with {len(config.area_code_numbers)} area code mappings",
        "config": {
            "area_code_numbers": updated.area_code_numbers,
            "default_from_number": updated.default_from_number,
            "enable_local_presence": updated.enable_local_presence,
        }
    }


@router.get("/local-presence")
async def get_local_presence():
    """Get current local presence configuration."""
    service = get_auto_dialer_service()
    config = service.get_config()

    return {
        "area_code_numbers": config.area_code_numbers,
        "default_from_number": config.default_from_number,
        "enable_local_presence": config.enable_local_presence,
        "from_numbers": config.from_numbers,
    }


# =============================================================================
# Rep Management - Fetch reps from database for account assignment
# =============================================================================

class RepResponse(BaseModel):
    """Rep user info for account assignment."""
    id: int
    email: str
    full_name: Optional[str]
    role: str

    class Config:
        from_attributes = True


@router.get("/reps", response_model=List[RepResponse])
async def list_reps(db: Session = Depends(get_app_db)):
    """
    Get all users with rep or rep_admin role.

    These are the sales reps that can be assigned to accounts.
    James (rep_admin) can select which rep handles which facility.
    """
    reps = db.query(User).filter(
        User.role.in_(['rep', 'rep_admin']),
        User.is_active == True
    ).all()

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
# Facility Management (Facilities come from power_dialer_leads)
# =============================================================================

@router.get("/facilities", response_model=List[Facility])
async def get_all_facilities():
    """
    Get all facilities with their lead counts and assigned reps.
    Facility names come from power_dialer_leads.facility_name.
    """
    service = get_auto_dialer_service()
    return service.get_all_facilities()


@router.post("/facilities/assign-rep")
async def assign_rep_to_facility(request: AssignRepToFacilityRequest):
    """
    Assign a rep to a facility.
    The rep will be able to handle leads from this facility.
    """
    service = get_auto_dialer_service()
    success = service.assign_rep_to_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id,
        rep_name=request.rep_name
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to assign rep to facility")
    return {"success": True, "message": f"Rep assigned to {request.facility_name}"}


@router.post("/facilities/remove-rep")
async def remove_rep_from_facility(request: RemoveRepFromFacilityRequest):
    """Remove a rep from a facility."""
    service = get_auto_dialer_service()
    success = service.remove_rep_from_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to remove rep from facility")
    return {"success": True, "message": f"Rep removed from {request.facility_name}"}


@router.get("/facilities/stats")
async def get_facility_stats():
    """Get statistics about facilities and their leads."""
    service = get_auto_dialer_service()
    return service.get_facility_stats()


@router.get("/reps/{rep_id}/facilities")
async def get_facilities_for_rep(rep_id: int):
    """Get all facilities assigned to a specific rep."""
    service = get_auto_dialer_service()
    return {"facilities": service.get_facilities_for_rep(rep_id)}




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
# Admin Dashboard & Lead Assignment (Per-Rep Sessions)
# =============================================================================

async def require_rep_admin(current_user: User = Depends(get_current_active_user)) -> User:
    """
    Dependency to require rep_admin role.

    Rep admins can:
    - View all reps' session status
    - Assign leads to reps
    - Control other reps' dialers
    """
    if current_user.role != 'rep_admin':
        raise HTTPException(
            status_code=403,
            detail="Rep admin access required"
        )
    return current_user


@router.get("/admin/reps/status", response_model=AdminDashboardResponse)
async def get_all_reps_status(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """
    Get status of all rep dialer sessions for admin dashboard.

    Returns:
    - List of all reps with their session status
    - Whether they're logged in, dialer active, available, on call
    - Total active calls across all reps
    """
    # Get all rep users from app database
    reps = db.query(User).filter(
        User.role.in_(['rep', 'rep_admin']),
        User.is_active == True
    ).all()

    # Get session manager for live status
    manager = await RepDialerSessionManager.get_instance()
    live_sessions = {s['rep_id']: s for s in manager.get_all_sessions_status()}

    # Get persisted sessions from marketing database
    with MarketingSessionLocal() as mkt_db:
        persisted_sessions = mkt_db.query(RepDialerSessionDB).all()
        persisted_map = {s.rep_id: s for s in persisted_sessions}

    rep_statuses = []
    total_active = 0

    for rep in reps:
        # Check live session first, then persisted
        live = live_sessions.get(rep.id)
        persisted = persisted_map.get(rep.id)

        if live:
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status=live.get('status', 'stopped'),
                is_available=live.get('is_available', False),
                active_calls=live.get('active_calls', 0),
                completed_today=live.get('completed_today', 0),
                transferred_today=live.get('transferred_today', 0),
                no_answers_today=live.get('no_answers_today', 0),
            )
            total_active += live.get('active_calls', 0)
        elif persisted:
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status=persisted.status,
                is_available=persisted.is_available,
                active_calls=persisted.active_calls,
                completed_today=persisted.completed_today,
                transferred_today=persisted.transferred_today,
                no_answers_today=persisted.no_answers_today,
            )
        else:
            # No session exists yet for this rep
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status='stopped',
                is_available=False,
                active_calls=0,
            )

        rep_statuses.append(status)

    return AdminDashboardResponse(
        reps=rep_statuses,
        total_active_calls=total_active,
    )


@router.post("/admin/leads/assign", response_model=LeadAssignmentResponse)
async def assign_leads_to_rep(
    request: LeadAssignmentRequest,
    current_user: User = Depends(require_rep_admin),
):
    """
    Assign leads to a specific rep.

    Can assign:
    - Individual leads by ID list
    - All leads from a facility (by facility_name)

    Options:
    - overwrite_existing=False: Only assign unassigned leads (default)
    - overwrite_existing=True: Reassign even if already assigned to another rep
    """
    with MarketingSessionLocal() as db:
        query = db.query(PowerDialerLead)

        if request.lead_ids:
            # Individual lead assignment
            query = query.filter(PowerDialerLead.id.in_(request.lead_ids))
        elif request.facility_name:
            # Bulk facility assignment
            query = query.filter(PowerDialerLead.facility_name == request.facility_name)
        else:
            raise HTTPException(
                status_code=400,
                detail="Must provide either lead_ids or facility_name"
            )

        # Filter by assignment status if not overwriting
        if not request.overwrite_existing:
            query = query.filter(PowerDialerLead.assigned_rep_id == None)

        # Update leads
        leads = query.all()
        assigned_count = 0
        skipped_count = 0

        for lead in leads:
            if lead.assigned_rep_id is not None and not request.overwrite_existing:
                skipped_count += 1
            else:
                lead.assigned_rep_id = request.rep_id
                assigned_count += 1

        db.commit()

        logger.info(f"Admin {current_user.email} assigned {assigned_count} leads to rep {request.rep_id}")

        return LeadAssignmentResponse(
            assigned_count=assigned_count,
            skipped_count=skipped_count,
        )


@router.post("/admin/leads/unassign", response_model=UnassignLeadsResponse)
async def unassign_leads(
    request: UnassignLeadsRequest,
    current_user: User = Depends(require_rep_admin),
):
    """
    Unassign leads (set assigned_rep_id to NULL).

    Can unassign:
    - Individual leads by ID list
    - All leads from a facility
    - All leads assigned to a specific rep
    """
    with MarketingSessionLocal() as db:
        query = db.query(PowerDialerLead)

        if request.lead_ids:
            query = query.filter(PowerDialerLead.id.in_(request.lead_ids))
        elif request.facility_name:
            query = query.filter(PowerDialerLead.facility_name == request.facility_name)
        elif request.rep_id:
            query = query.filter(PowerDialerLead.assigned_rep_id == request.rep_id)
        else:
            raise HTTPException(
                status_code=400,
                detail="Must provide lead_ids, facility_name, or rep_id"
            )

        # Only update assigned leads
        query = query.filter(PowerDialerLead.assigned_rep_id != None)

        leads = query.all()
        unassigned_count = len(leads)

        for lead in leads:
            lead.assigned_rep_id = None

        db.commit()

        logger.info(f"Admin {current_user.email} unassigned {unassigned_count} leads")

        return UnassignLeadsResponse(unassigned_count=unassigned_count)


@router.get("/admin/leads/unassigned", response_model=List[FacilityLeadSummary])
async def get_unassigned_leads_summary(
    current_user: User = Depends(require_rep_admin),
):
    """
    Get summary of unassigned leads by facility.

    Returns count of unassigned leads per facility for assignment UI.
    """
    with MarketingSessionLocal() as db:
        # Group unassigned leads by facility
        results = db.query(
            PowerDialerLead.facility_name,
            func.count(PowerDialerLead.id).label('count')
        ).filter(
            PowerDialerLead.assigned_rep_id == None,
            PowerDialerLead.dialer_status.in_(['pending', 'retry_scheduled']),
        ).group_by(
            PowerDialerLead.facility_name
        ).all()

        return [
            FacilityLeadSummary(
                facility_name=row.facility_name or "Unknown",
                unassigned_count=row.count,
            )
            for row in results
        ]


@router.get("/admin/leads/by-rep/{rep_id}", response_model=List[FacilityLeadSummary])
async def get_rep_lead_summary(
    rep_id: int,
    current_user: User = Depends(require_rep_admin),
):
    """
    Get summary of leads assigned to a specific rep, grouped by facility.
    """
    with MarketingSessionLocal() as db:
        results = db.query(
            PowerDialerLead.facility_name,
            func.count(PowerDialerLead.id).label('count')
        ).filter(
            PowerDialerLead.assigned_rep_id == rep_id,
            PowerDialerLead.dialer_status.in_(['pending', 'retry_scheduled']),
        ).group_by(
            PowerDialerLead.facility_name
        ).all()

        return [
            FacilityLeadSummary(
                facility_name=row.facility_name or "Unknown",
                unassigned_count=row.count,  # Reusing field for count
            )
            for row in results
        ]


# =============================================================================
# Per-Rep Session Endpoints (JWT-authenticated)
# =============================================================================

@router.post("/my/start", response_model=DialerState)
async def start_my_dialer(
    request: StartDialerRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Start the dialer for the current authenticated rep.

    Each rep has their own independent dialer session.
    """
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    if request.leads:
        session.add_leads(request.leads)

    if request.config:
        session.update_config(request.config)

    state = await session.start(request.config)
    return state


@router.post("/my/stop", response_model=DialerState)
async def stop_my_dialer(
    current_user: User = Depends(get_current_active_user),
):
    """Stop the current rep's dialer."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    state = await session.stop()
    return state


@router.post("/my/pause", response_model=DialerState)
async def pause_my_dialer(
    request: PauseDialerRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Pause or resume the current rep's dialer."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    if request.paused:
        state = await session.pause()
    else:
        state = await session.resume()

    return state


@router.post("/my/available", response_model=DialerState)
async def set_my_availability(
    request: RepAvailableRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Set current rep's availability status."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    await session.set_rep_available(request.available)
    return session.get_state()


@router.get("/my/status", response_model=DialerState)
async def get_my_dialer_status(
    current_user: User = Depends(get_current_active_user),
):
    """Get current rep's dialer status."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.get_state()


@router.get("/my/leads")
async def get_my_assigned_leads(
    current_user: User = Depends(get_current_active_user),
    status: Optional[str] = None,
    facility: Optional[str] = None,
    limit: int = 100,
):
    """
    Get leads assigned to the current rep.

    Shows combined view of all assigned facilities.
    """
    with MarketingSessionLocal() as db:
        query = db.query(PowerDialerLead).filter(
            PowerDialerLead.assigned_rep_id == current_user.id
        )

        if status:
            query = query.filter(PowerDialerLead.dialer_status == status)

        if facility:
            query = query.filter(PowerDialerLead.facility_name == facility)

        leads = query.limit(limit).all()

        return [
            {
                "id": lead.id,
                "phone": lead.phone,
                "first_name": lead.first_name,
                "last_name": lead.last_name,
                "facility_name": lead.facility_name,
                "dialer_status": lead.dialer_status,
                "call_attempts": lead.call_attempts,
                "last_call_at": lead.last_call_at,
            }
            for lead in leads
        ]


@router.get("/my/facilities")
async def get_my_facilities(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get list of facilities with leads assigned to current rep.
    """
    with MarketingSessionLocal() as db:
        results = db.query(
            PowerDialerLead.facility_name,
            func.count(PowerDialerLead.id).label('total'),
            func.sum(
                func.cast(PowerDialerLead.dialer_status == 'pending', Integer)
            ).label('pending'),
        ).filter(
            PowerDialerLead.assigned_rep_id == current_user.id
        ).group_by(
            PowerDialerLead.facility_name
        ).all()

        return [
            {
                "facility_name": row.facility_name or "Unknown",
                "total_leads": row.total,
                "pending_leads": row.pending or 0,
            }
            for row in results
        ]
