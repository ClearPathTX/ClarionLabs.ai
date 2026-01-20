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

import uuid
from app.db.session import get_app_db, get_marketing_db, MarketingSessionLocal
from app.models.sqlalchemy_models import (
    User,
    PowerDialerLead,
    RepDialerSessionDB,
    FacilityRepAssignmentDB,
    Facility as FacilityDB,
    FacilityRep as FacilityRepDB,
)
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
    ResetLeadRequest,
    LocalPresenceConfig,
    # Admin schemas
    RepSessionStatus,
    AdminDashboardResponse,
    LeadAssignmentRequest,
    LeadAssignmentResponse,
    UnassignLeadsRequest,
    UnassignLeadsResponse,
    FacilityLeadSummary,
    # Facility management schemas
    FacilityRepInfo,
    FacilityCreateRequest,
    FacilityUpdateRequest,
    FacilityResponse,
    FacilityAssignRepsRequest,
    FacilityAssignRepsResponse,
    FacilityRemoveRepResponse,
)
from app.services.auto_dialer_service import (
    get_rep_dialer_session_sync,
    get_service_for_call,
    RepDialerSessionManager,
    AutoDialerService,
)
from app.core.security import get_current_user, get_current_active_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auto-dialer", tags=["Auto-Dialer"])


# =============================================================================
# LEGACY ROUTES REMOVED - Use /my/* endpoints instead
# =============================================================================
# The following legacy routes have been removed to enforce per-rep sessions:
# - POST /start -> Use POST /my/start (requires auth)
# - POST /stop -> Use POST /my/stop (requires auth)
# - POST /pause -> Use POST /my/pause (requires auth)
# - POST /rep-available -> Use POST /my/available (requires auth)
# - GET /status -> Use GET /my/status (requires auth)
# - GET /debug -> Use GET /my/debug (requires auth)
# - GET /stats -> Use GET /my/stats (requires auth)
# =============================================================================


class RepAvailableRequest(BaseModel):
    available: bool


class AgeGroupSelectionRequest(BaseModel):
    age_group: str  # 'new', 'recent', 'older', 'stale', 'all'


class LeadDecisionRequest(BaseModel):
    lead_id: str
    decision: str  # 'claim' or 'keep_in_dialer'


# =============================================================================
# LEGACY Lead Queue, Config, Test Call Routes REMOVED
# =============================================================================
# Use the /my/* authenticated endpoints instead:
# - POST /leads -> Use POST /my/leads (requires auth)
# - GET /leads -> Use GET /my/queue (requires auth)
# - DELETE /leads -> (removed - use admin endpoints)
# - GET /config -> Use GET /my/config (requires auth)
# - PUT /config -> Use PUT /my/config (requires auth)
# - POST /test-call -> Use POST /my/test-call (requires auth)
# =============================================================================


# =============================================================================
# Helper Functions
# =============================================================================

def get_dialer_service(rep_id: int) -> Optional[AutoDialerService]:
    """
    Get an existing dialer service for a rep without creating a new one.

    Used for checking service state (e.g., pending decisions) when we don't
    want to create a new session if one doesn't exist.
    """
    manager = RepDialerSessionManager.get_instance_sync()
    if rep_id in manager._sessions:
        return manager._sessions[rep_id]
    return None


async def _clear_active_calls_for_lead(service: AutoDialerService, lead_id: str):
    """
    Clear any active calls associated with a lead from the service's _active_calls dict.

    This is called after a rep makes a claim/keep decision to ensure the dialer
    doesn't get stuck waiting for a call that has already ended.
    """
    try:
        async with service._active_calls_lock:
            # Find and remove any calls for this lead
            calls_to_remove = []
            for call_sid, call_record in service._active_calls.items():
                if str(call_record.lead_id) == str(lead_id):
                    calls_to_remove.append(call_sid)

            for call_sid in calls_to_remove:
                del service._active_calls[call_sid]
                logger.info(f"Cleared active call {call_sid} for lead {lead_id} after decision")
    except Exception as e:
        logger.warning(f"Error clearing active calls for lead {lead_id}: {e}")


# =============================================================================
# Twilio Webhooks
# =============================================================================

@router.post("/webhook/intro")
async def webhook_call_intro(
    request: Request,
    CallSid: str = Form(...),
):
    """
    NEW ENDPOINT: Plays voice intro message FIRST (for iPhone screening).

    Flow:
    1. Call answered → This webhook fires BEFORE AMD
    2. Play intro message: "This is [Facility]. We're calling about your recent Facebook submission."
    3. iPhone screening hears this and may let call through to user
    4. Use <Gather> to listen for human response (speech or keypress)
    5. Redirect to AMD webhook for human/machine detection

    This helps bypass iPhone spam screening by identifying caller upfront.
    """
    from twilio.twiml.voice_response import VoiceResponse, Gather

    # Find the service that owns this call
    service = get_service_for_call(CallSid)

    if service is None:
        logger.warning(f"[INTRO] Call {CallSid} not found in any session - returning hangup")
        response = VoiceResponse()
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    logger.info(f"[INTRO] Webhook: Call answered - {CallSid}, playing intro message")

    # Get lead info for dynamic message
    call_record = service._active_calls.get(CallSid)
    facility_name = "our office"  # Default

    if call_record:
        lead = service._lead_lookup.get(call_record.lead_id)
        if lead and hasattr(lead, 'account_name') and lead.account_name:
            facility_name = lead.account_name
        elif hasattr(call_record, 'account_name') and call_record.account_name:
            facility_name = call_record.account_name
    else:
        # Race condition: check call_history
        for hist_call in reversed(service._call_history[-20:]):
            if hist_call.call_sid == CallSid:
                call_record = hist_call
                lead = service._lead_lookup.get(call_record.lead_id)
                if lead and hasattr(lead, 'account_name') and lead.account_name:
                    facility_name = lead.account_name
                elif hasattr(call_record, 'account_name') and call_record.account_name:
                    facility_name = call_record.account_name
                break

    # Build dynamic intro message
    intro_message = service._voice_intro_message.format(facility_name=facility_name)

    # Create TwiML response
    response = VoiceResponse()

    # LAYER 1: Play intro message for iPhone screening (5-8 seconds)
    # This plays BEFORE AMD, so screening hears who's calling
    response.say(
        intro_message,
        voice="Polly.Joanna",
        language="en-US"
    )

    # Brief pause
    response.pause(length=1)

    # Use <Gather> to detect human response (speech or keypress)
    # This helps differentiate humans from machines
    # If human responds, we skip AMD and go straight to transfer
    gather = Gather(
        input="speech dtmf",
        timeout=2,
        speech_timeout="auto",
        action=f"{settings.TWILIO_WEBHOOK_BASE_URL or 'http://localhost:8000'}/auto-dialer/webhook/gather-response",
        method="POST"
    )
    gather.say(
        "If you're interested, press 1 or say yes.",
        voice="Polly.Joanna",
        language="en-US"
    )
    response.append(gather)

    # If no response (timeout), redirect to AMD for machine detection
    webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"
    response.redirect(
        f"{webhook_base}/auto-dialer/webhook/answered?intro_played=true",
        method="POST"
    )

    logger.info(f"[INTRO] Played intro for {CallSid}: '{intro_message}'")

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/gather-response")
async def webhook_gather_response(
    request: Request,
    CallSid: str = Form(...),
    SpeechResult: str = Form(None),
    Digits: str = Form(None),
):
    """
    Handle human response from intro Gather.

    If human responded to intro (pressed 1 or said yes), transfer immediately.
    Otherwise, fall through to AMD.
    """
    from twilio.twiml.voice_response import VoiceResponse

    service = get_service_for_call(CallSid)

    if service is None:
        logger.warning(f"[GATHER] Call {CallSid} not found - returning hangup")
        response = VoiceResponse()
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    logger.info(f"[GATHER] Response received - CallSid: {CallSid}, Speech: {SpeechResult}, Digits: {Digits}")

    # Check if human responded positively
    human_responded = False
    if Digits == "1":
        human_responded = True
        logger.info(f"[GATHER] Human pressed 1 - treating as human answer")
    elif SpeechResult:
        # Check for affirmative responses
        affirmative_words = ["yes", "yeah", "yep", "sure", "okay", "ok", "interested"]
        if any(word in SpeechResult.lower() for word in affirmative_words):
            human_responded = True
            logger.info(f"[GATHER] Human said '{SpeechResult}' - treating as human answer")

    if human_responded:
        # Human confirmed interest - skip AMD and go straight to transfer
        twiml = service.handle_call_answered(CallSid, play_intro=False)  # Skip intro, already played
        return Response(content=str(twiml), media_type="application/xml")
    else:
        # No clear response - redirect to AMD for detection
        webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"
        response = VoiceResponse()
        response.redirect(
            f"{webhook_base}/auto-dialer/webhook/answered?intro_played=true",
            method="POST"
        )
        return Response(content=str(response), media_type="application/xml")


@router.post("/webhook/answered")
async def webhook_call_answered(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),  # AMD result: human, machine_start, machine_end_beep, etc.
    intro_played: str = Form(None),  # NEW: Flag from intro redirect
):
    """
    Twilio webhook: Called when outbound call is answered.

    Two flows:
    1. WITH INTRO: intro webhook → gather → this endpoint (intro_played=true)
    2. WITHOUT INTRO (legacy): AMD → this endpoint (AnsweredBy present)

    With AMD enabled, checks AnsweredBy to determine if human or machine.
    Only transfers to rep if a HUMAN answered the call.
    """
    from twilio.twiml.voice_response import VoiceResponse

    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    logger.info(f"[AMD] Webhook: Call answered - {CallSid}, AnsweredBy: {AnsweredBy}, intro_played: {intro_played}")

    # Handle case where call is not found (already ended or session closed)
    if service is None:
        logger.warning(f"[AMD] Call {CallSid} not found in any session - returning hangup")
        response = VoiceResponse()
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    logger.info(f"[AMD] Active calls in memory: {list(service._active_calls.keys())}")

    # If intro was played and redirected here, AnsweredBy will be None
    # In this case, we need to manually trigger AMD or assume human
    if intro_played == "true" and AnsweredBy is None:
        # Intro was played, no AMD result yet
        # Assume human answered (since intro played and call still active)
        logger.info(f"[AMD] Intro played, no AMD - assuming human for {CallSid}")
        AnsweredBy = "human"

    # Check AMD result - only hang up on DEFINITIVE machine detections
    # Possible AnsweredBy values: human, machine_start, machine_end_beep, machine_end_silence, fax, unknown, None
    # Only hang up on definitive machine/fax detections
    # Treat "unknown" and None as potential humans (proceed with call)
    machine_detected = AnsweredBy in ["machine_start", "machine_end_beep", "machine_end_silence", "fax"]

    if machine_detected:
        # Machine/voicemail detected - hang up immediately, don't transfer
        logger.info(f"[AMD] Machine detected ({AnsweredBy}) for {CallSid} - hanging up, will retry later")

        # CRITICAL: Clear any decision flags BEFORE marking as no-answer
        # This prevents the dialer from getting stuck if decision was set earlier
        service.clear_pending_decision()
        service._state.rep_available = True

        # Update the call record to mark as no-answer (for retry logic)
        await service.handle_call_status(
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

    # Human answered (or AMD uncertain/not available) - play message and transfer
    logger.info(f"[AMD] Human/Unknown detected ({AnsweredBy}) for {CallSid} - proceeding with transfer")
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

    # Handle case where call is not found (already ended or session closed)
    if service is None:
        logger.warning(f"Webhook: Call {CallSid} not found in any session - ignoring status {CallStatus}")
        return Response(content="", media_type="application/xml")

    await service.handle_call_status(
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
    # Get any active session for queue wait TwiML (it's the same across sessions)
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()

    if sessions:
        session = list(sessions.values())[0]
        twiml = session.get_queue_wait_twiml()
    else:
        # Fallback TwiML if no sessions
        from twilio.twiml.voice_response import VoiceResponse
        twiml = VoiceResponse()
        twiml.say("Please hold while we connect you.", voice="Polly.Matthew")
        twiml.play(url="http://com.twilio.sounds.music.s3.amazonaws.com/MARKOVICHAMP-B9.mp3")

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

    sys.stderr.write(f"[INBOUND] Call from {From} to {To} (CallSid: {CallSid})\n")
    sys.stderr.flush()
    logger.info(f"Inbound call received: {From} -> {To} (CallSid: {CallSid})")

    # Get any active session for the rep phone number
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()

    rep_number = "+18447079193"  # Default
    if sessions:
        session = list(sessions.values())[0]
        rep_number = session._config.rep_phone_number or rep_number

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
    Note: This is a Twilio webhook, no auth required.
    """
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
async def import_from_sheets(
    request: SheetsImportRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Import leads from a Google Sheet.

    Expects phone numbers in column A and optional names in column B.
    Requires authentication.
    """
    import httpx
    from app.core.config import settings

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
# LEGACY Routes Removed - Use /my/* authenticated endpoints
# =============================================================================
# - GET /calls -> Use GET /my/calls
# - POST /block -> Use POST /my/block
# - DELETE /block/{phone} -> Use DELETE /my/block/{phone}
# - GET /blocked -> Use GET /my/blocked
# - GET /scheduled -> Use GET /my/scheduled (TODO)
# - PUT /local-presence -> Use PUT /my/config
# - GET /local-presence -> Use GET /my/config
# =============================================================================


# =============================================================================
# Audio Serving (Twilio Callback - No Auth)
# =============================================================================
# NOTE: This is called by Twilio to play audio during calls.
# Audio is stored in a shared cache, so any session can serve it.

@router.get("/audio/{message_hash}")
async def get_audio(message_hash: str):
    """
    Serve cached ElevenLabs audio for Twilio to play.

    This is a Twilio callback - no authentication required.
    Audio is cached per-message, not per-session.
    """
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
async def get_all_facilities(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get all facilities with their lead counts and assigned reps.
    Facility names come from power_dialer_leads.facility_name.
    """
    # Use the current user's session (facility data is shared across sessions)
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return service.get_all_facilities()


@router.post("/facilities/assign-rep")
async def assign_rep_to_facility(
    request: AssignRepToFacilityRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Assign a rep to a facility.
    The rep will be able to handle leads from this facility.
    """
    # Use the current user's session (facility assignments are shared)
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    success = service.assign_rep_to_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id,
        rep_name=request.rep_name
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to assign rep to facility")
    return {"success": True, "message": f"Rep assigned to {request.facility_name}"}


@router.post("/facilities/remove-rep")
async def remove_rep_from_facility(
    request: RemoveRepFromFacilityRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Remove a rep from a facility."""
    # Use the current user's session (facility assignments are shared)
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    success = service.remove_rep_from_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to remove rep from facility")
    return {"success": True, "message": f"Rep removed from {request.facility_name}"}


@router.get("/facilities/stats")
async def get_facility_stats(
    current_user: User = Depends(get_current_active_user),
):
    """Get statistics about facilities and their leads."""
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return service.get_facility_stats()


@router.get("/reps/{rep_id}/facilities")
async def get_facilities_for_rep(
    rep_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """Get all facilities assigned to a specific rep."""
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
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

    try:
        state = await session.start(request.config)
        return state
    except ValueError as e:
        # Handle "no facilities assigned" error
        if "no facilities assigned" in str(e).lower():
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "NO_FACILITIES_ASSIGNED",
                    "message": str(e),
                    "suggestion": "Please contact your administrator to assign facilities to your account."
                }
            )
        raise HTTPException(status_code=500, detail=str(e))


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


# =============================================================================
# Per-Rep Session Endpoints - Call History, Config, Queue, Test Calls, Block
# =============================================================================

@router.get("/my/calls", response_model=List[DialerCall])
async def get_my_recent_calls(
    current_user: User = Depends(get_current_active_user),
    limit: int = 50,
):
    """Get recent call history for the current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.get_recent_calls(limit)


@router.get("/my/config", response_model=DialerConfig)
async def get_my_config(
    current_user: User = Depends(get_current_active_user),
):
    """Get dialer configuration for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.get_config()


@router.put("/my/config", response_model=DialerConfig)
async def update_my_config(
    config: DialerConfig,
    current_user: User = Depends(get_current_active_user),
):
    """Update dialer configuration for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.update_config(config)


@router.get("/my/queue", response_model=List[DialerLead])
async def get_my_queue(
    current_user: User = Depends(get_current_active_user),
):
    """Get all leads currently in the rep's dialing queue."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.get_queue()


@router.post("/my/queue", response_model=dict)
async def add_to_my_queue(
    request: AddLeadsRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Add leads to the current rep's dialing queue."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    added = session.add_leads(request.leads)
    return {"added": added, "total_queued": len(session.get_queue())}


@router.post("/my/test-call", response_model=DialerCall)
async def make_my_test_call(
    request: TestCallRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Make a single test call from current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    call = await session.make_test_call(
        to_phone=request.to_phone,
        from_phone=request.from_phone,
        message=request.message,
        transfer_to=request.transfer_to,
    )

    if not call:
        raise HTTPException(status_code=500, detail="Failed to place test call")

    return call


@router.post("/my/block")
async def block_my_lead(
    request: BlockLeadRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Block a lead from current rep's session - add to DNC list."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    success = session.block_lead(request.lead_id, request.reason)

    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")

    return {"success": True, "message": f"Lead blocked (reason: {request.reason})"}


@router.delete("/my/block/{phone_number}")
async def unblock_my_lead(
    phone_number: str,
    current_user: User = Depends(get_current_active_user),
):
    """Remove a phone number from the current rep's block/DNC list."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    # Format phone number
    if not phone_number.startswith("+"):
        digits = ''.join(filter(str.isdigit, phone_number))
        if len(digits) == 10:
            phone_number = f"+1{digits}"
        elif len(digits) == 11 and digits.startswith("1"):
            phone_number = f"+{digits}"

    success = session.unblock_lead(phone_number)

    if not success:
        raise HTTPException(status_code=404, detail="Phone number not in block list")

    return {"success": True, "message": f"Phone {phone_number} unblocked"}


@router.post("/my/reset-lead")
async def reset_my_lead(
    request: ResetLeadRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Reset a lead's attempts to 0 and clear retry scheduling.

    This allows a lead to be called again immediately, bypassing any
    scheduled retry time. Useful for:
    - Testing specific leads
    - Giving leads a fresh start after manual review
    - Retrying leads that had temporary issues

    The reset will:
    - Set attempts = 0
    - Set dialer_status = 'new'
    - Clear next_retry_at
    - Clear last_outcome
    """
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )

    success = session.reset_lead(request.lead_id)

    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")

    return {"success": True, "message": f"Lead {request.lead_id} reset successfully"}


@router.get("/my/blocked")
async def get_my_blocked_numbers(
    current_user: User = Depends(get_current_active_user),
):
    """Get all blocked/DNC phone numbers for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    blocked = session.get_blocked_numbers()
    return {
        "count": len(blocked),
        "blocked_numbers": [
            {"phone": phone, "reason": reason}
            for phone, reason in blocked.items()
        ]
    }


@router.get("/my/stats")
async def get_my_dialer_stats(
    current_user: User = Depends(get_current_active_user),
):
    """Get dialer statistics for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    return session.get_stats()


@router.get("/my/debug")
async def get_my_dialer_debug(
    current_user: User = Depends(get_current_active_user),
):
    """Get debug info about current rep's dialing task."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
    )
    task_running = session._dialing_task is not None and not session._dialing_task.done()
    task_cancelled = session._dialing_task.cancelled() if session._dialing_task else False
    task_exception = None
    if session._dialing_task and session._dialing_task.done():
        try:
            session._dialing_task.exception()
        except Exception as e:
            task_exception = str(e)

    return {
        "rep_id": current_user.id,
        "status": session._state.status.value,
        "is_paused": session._state.is_paused,
        "rep_available": session._state.rep_available,
        "task_exists": session._dialing_task is not None,
        "task_running": task_running,
        "task_cancelled": task_cancelled,
        "task_exception": task_exception,
        "active_calls_count": len(session._active_calls),
        "current_call_sid": session._current_call_sid
    }


# =============================================================================
# Per-Rep Age Group Selection & Lead Decision Endpoints
# =============================================================================

@router.post("/my/age-group")
async def set_age_group_selection(
    request: AgeGroupSelectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Set the rep's selected age group for dialing."""
    from app.config.agent_cadences import VALID_AGE_GROUPS

    if request.age_group not in VALID_AGE_GROUPS:
        raise HTTPException(status_code=400, detail=f"Invalid age group. Must be one of: {VALID_AGE_GROUPS}")

    service = get_dialer_service(current_user.id)
    if service:
        service.set_age_group_selection(request.age_group)

    # Also persist to database
    session = db.query(RepDialerSessionDB).filter(RepDialerSessionDB.rep_id == current_user.id).first()
    if session:
        session.selected_age_group = request.age_group
        db.commit()

    return {"status": "ok", "age_group": request.age_group}


@router.get("/my/age-group")
async def get_age_group_selection(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db)
):
    """Get the rep's current age group selection."""
    session = db.query(RepDialerSessionDB).filter(RepDialerSessionDB.rep_id == current_user.id).first()
    age_group = session.selected_age_group if session else "all"
    return {"age_group": age_group}


@router.get("/my/age-group-stats")
async def get_age_group_stats(
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
):
    """Get lead counts per age group for the rep's assigned facilities."""
    from app.config.agent_cadences import AGE_GROUP_CONFIGS
    from datetime import datetime, timedelta
    from sqlalchemy import func, and_

    # Get rep's assigned facilities from FacilityRepAssignmentDB
    # NOTE: FacilityRepAssignmentDB is in the marketing database, not app database
    assignments = marketing_db.query(FacilityRepAssignmentDB).filter(
        FacilityRepAssignmentDB.rep_id == current_user.id,
        FacilityRepAssignmentDB.is_active == True
    ).all()
    facility_names = [a.facility_name for a in assignments]

    if not facility_names:
        stats = {group: 0 for group in AGE_GROUP_CONFIGS.keys()}
        stats["all"] = 0
        return {"stats": stats, "total": 0}

    now = datetime.utcnow()
    stats = {}
    total = 0

    # Use created_time if available, otherwise treat as current time (0 hours old = new)
    # This matches frontend logic: if (!lead.created_time) return { hours: 0, display: '—' }
    effective_created = func.coalesce(PowerDialerLead.created_time, now)

    # Query leads by facility assignment (consistent with frontend age calculation)
    for group_id, config in AGE_GROUP_CONFIGS.items():
        min_age = timedelta(hours=config["age_min_hours"])
        max_age = timedelta(hours=config["age_max_hours"]) if config["age_max_hours"] != float('inf') else timedelta(days=365*10)

        min_created = now - max_age
        max_created = now - min_age

        count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            and_(
                PowerDialerLead.facility_name.in_(facility_names),
                PowerDialerLead.keep_in_dialer == True,
                effective_created >= min_created,
                effective_created < max_created
            )
        ).scalar() or 0

        stats[group_id] = count
        total += count

    # Calculate "all" count directly (total leads in assigned facilities)
    all_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
        and_(
            PowerDialerLead.facility_name.in_(facility_names),
            PowerDialerLead.keep_in_dialer == True
        )
    ).scalar() or 0
    stats["all"] = all_count

    return {"stats": stats, "total": all_count}


@router.post("/my/lead-decision")
async def submit_lead_decision(
    request: LeadDecisionRequest,
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db)
):
    """Submit decision to claim or keep lead in dialer after connected call."""
    from datetime import datetime

    if request.decision not in ['claim', 'keep_in_dialer']:
        raise HTTPException(status_code=400, detail="Decision must be 'claim' or 'keep_in_dialer'")

    lead = marketing_db.query(PowerDialerLead).filter(PowerDialerLead.id == int(request.lead_id)).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    service = get_dialer_service(current_user.id)

    if request.decision == 'claim':
        lead.claimed_at = datetime.utcnow()
        lead.claimed_by_rep_id = current_user.id
        lead.claim_reason = 'connected'
        lead.keep_in_dialer = False
        lead.dialer_status = 'claimed'
        lead.blocked_at = datetime.utcnow()
        lead.blocked_reason = 'claimed'
        if service:
            service.clear_pending_decision()
            # CRITICAL: Also set rep available and clear active calls
            # This ensures the dialer can proceed after claiming
            service._state.rep_available = True
            # Clear any lingering active calls for this lead
            import asyncio
            asyncio.create_task(_clear_active_calls_for_lead(service, request.lead_id))
    else:  # keep_in_dialer
        lead.keep_in_dialer = True
        lead.last_connected_rep_id = current_user.id
        lead.dialer_status = 'scheduled'  # ← Changed from 'retry' to 'scheduled'
        lead.dial_attempts = (lead.dial_attempts or 0) + 1

        if service:
            service.clear_pending_decision()
            # CRITICAL: Also set rep available and clear active calls
            service._state.rep_available = True
            import asyncio
            asyncio.create_task(_clear_active_calls_for_lead(service, request.lead_id))

            # NEW: Schedule retry for this lead
            # Convert DB model to DialerLead for retry scheduling
            from app.services.auto_dialer_service import DialerLead
            dialer_lead = DialerLead(
                id=str(lead.id),
                phone_number=lead.phone_number,
                name=lead.full_name or '',
                status=lead.dialer_status,
                created_at=lead.created_at or datetime.utcnow(),
                attempts=lead.dial_attempts or 0,
                last_outcome=lead.last_outcome or 'no_answer',
                account_id=str(lead.account_id) if lead.account_id else None,
                account_name=lead.facility_name,
            )
            service._schedule_retry(dialer_lead)
            logger.info(
                f"Rep clicked 'Keep in Dialer' for lead {lead.id} ({lead.phone_number}) - "
                f"scheduled for retry"
            )

    marketing_db.commit()

    return {"status": "ok", "decision": request.decision, "lead_id": request.lead_id}


@router.get("/my/pending-decision")
async def get_pending_decision(
    current_user: User = Depends(get_current_user)
):
    """Check if there's a pending lead decision needed."""
    service = get_dialer_service(current_user.id)
    if service and service.is_awaiting_decision():
        return {
            "pending": True,
            "lead_id": service.get_pending_decision_lead_id()
        }
    return {"pending": False}


# =============================================================================
# FACILITY MANAGEMENT ENDPOINTS (Admin CRUD)
# =============================================================================

def _get_facility_lead_stats(db: Session, facility_name: str) -> dict:
    """Helper to get lead stats for a facility from marketing database."""
    try:
        with MarketingSessionLocal() as mkt_db:
            total = mkt_db.query(func.count(PowerDialerLead.id)).filter(
                PowerDialerLead.facility_name == facility_name
            ).scalar() or 0

            pending = mkt_db.query(func.count(PowerDialerLead.id)).filter(
                PowerDialerLead.facility_name == facility_name,
                PowerDialerLead.dialer_status.in_(['pending', 'new', 'retry', 'retry_scheduled'])
            ).scalar() or 0

            return {"total_leads": total, "pending_leads": pending}
    except Exception as e:
        logger.warning(f"Could not fetch lead stats for facility {facility_name}: {e}")
        return {"total_leads": 0, "pending_leads": 0}


def _build_facility_response(
    facility: FacilityDB,
    db: Session,
    include_stats: bool = True
) -> FacilityResponse:
    """Helper to build a FacilityResponse from a facility model."""
    # Get assigned reps with user info
    assigned_reps = []
    for assignment in facility.rep_assignments:
        if assignment.is_active:
            # Try to get user info from app database
            user = db.query(User).filter(User.id == assignment.rep_id).first()
            assigned_reps.append(FacilityRepInfo(
                rep_id=assignment.rep_id,
                rep_name=user.full_name if user else None,
                rep_email=user.email if user else None,
                assigned_at=assignment.assigned_at,
                assigned_by=assignment.assigned_by,
                is_active=assignment.is_active
            ))

    # Get lead stats if requested
    stats = {"total_leads": 0, "pending_leads": 0}
    if include_stats:
        stats = _get_facility_lead_stats(db, facility.name)

    return FacilityResponse(
        id=facility.id,
        name=facility.name,
        transfer_number=facility.transfer_number,
        npi=facility.npi,
        is_active=facility.is_active,
        created_at=facility.created_at,
        updated_at=facility.updated_at,
        created_by=facility.created_by,
        total_leads=stats["total_leads"],
        pending_leads=stats["pending_leads"],
        assigned_reps_count=len(assigned_reps),
        assigned_reps=assigned_reps
    )


@router.get("/facilities/all", response_model=List[FacilityResponse])
async def list_all_facilities(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
    include_inactive: bool = False,
):
    """
    List all facilities with their stats and assigned reps.

    Requires rep_admin role.

    Args:
        include_inactive: If True, include inactive facilities
    """
    query = db.query(FacilityDB)
    if not include_inactive:
        query = query.filter(FacilityDB.is_active == True)

    facilities = query.order_by(FacilityDB.name).all()

    return [_build_facility_response(f, db, include_stats=True) for f in facilities]


@router.post("/facilities/create", response_model=FacilityResponse)
async def create_facility(
    request: FacilityCreateRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """
    Create a new facility.

    Requires rep_admin role.
    """
    # Check if facility with same name already exists
    existing = db.query(FacilityDB).filter(FacilityDB.name == request.name).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Facility with name '{request.name}' already exists"
        )

    # Create new facility
    facility = FacilityDB(
        id=str(uuid.uuid4()),
        name=request.name,
        transfer_number=request.transfer_number,
        npi=request.npi,
        is_active=request.is_active,
        created_by=current_user.id,
    )

    db.add(facility)
    db.commit()
    db.refresh(facility)

    logger.info(f"Facility '{facility.name}' created by user {current_user.id}")

    return _build_facility_response(facility, db, include_stats=False)


@router.put("/facilities/{facility_id}", response_model=FacilityResponse)
async def update_facility(
    facility_id: str,
    request: FacilityUpdateRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """
    Update a facility.

    Requires rep_admin role.
    """
    facility = db.query(FacilityDB).filter(FacilityDB.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    # Check for name conflict if renaming
    if request.name and request.name != facility.name:
        existing = db.query(FacilityDB).filter(
            FacilityDB.name == request.name,
            FacilityDB.id != facility_id
        ).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Facility with name '{request.name}' already exists"
            )
        facility.name = request.name

    # Update other fields if provided
    if request.transfer_number is not None:
        facility.transfer_number = request.transfer_number

    if request.npi is not None:
        facility.npi = request.npi

    if request.is_active is not None:
        facility.is_active = request.is_active

    db.commit()
    db.refresh(facility)

    logger.info(f"Facility '{facility.name}' (ID: {facility_id}) updated by user {current_user.id}")

    return _build_facility_response(facility, db, include_stats=True)


@router.post("/facilities/{facility_id}/assign-reps", response_model=FacilityAssignRepsResponse)
async def assign_reps_to_facility(
    facility_id: str,
    request: FacilityAssignRepsRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """
    Assign reps to a facility.

    Requires rep_admin role.

    This creates FacilityRep entries linking reps to the facility.
    If a rep is already assigned, they are skipped (counted in already_assigned_count).

    Also syncs to the legacy FacilityRepAssignmentDB table (in marketing_db) which is
    used by power_dialer_leads_api.py for lead filtering.
    """
    facility = db.query(FacilityDB).filter(FacilityDB.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    assigned_count = 0
    already_assigned_count = 0
    assigned_rep_info = []  # Track (rep_id, rep_name) for legacy table sync

    for rep_id in request.rep_ids:
        # Check if user exists and has appropriate role
        user = db.query(User).filter(User.id == rep_id).first()
        if not user:
            logger.warning(f"User {rep_id} not found when assigning to facility {facility_id}")
            continue

        if user.role not in ['rep', 'rep_admin']:
            logger.warning(f"User {rep_id} has role '{user.role}', not rep or rep_admin")
            continue

        # Check if already assigned
        existing = db.query(FacilityRepDB).filter(
            FacilityRepDB.facility_id == facility_id,
            FacilityRepDB.rep_id == rep_id
        ).first()

        if existing:
            # Reactivate if was deactivated
            if not existing.is_active:
                existing.is_active = True
                existing.assigned_at = datetime.utcnow()
                existing.assigned_by = current_user.id
                assigned_count += 1
                assigned_rep_info.append((rep_id, user.full_name or user.email))
            else:
                already_assigned_count += 1
        else:
            # Create new assignment
            assignment = FacilityRepDB(
                facility_id=facility_id,
                rep_id=rep_id,
                assigned_by=current_user.id,
                is_active=True
            )
            db.add(assignment)
            assigned_count += 1
            assigned_rep_info.append((rep_id, user.full_name or user.email))

    db.commit()

    # Sync to legacy FacilityRepAssignmentDB table (in marketing_db)
    # This table is used by power_dialer_leads_api.py for lead filtering
    if assigned_rep_info:
        try:
            with MarketingSessionLocal() as mkt_db:
                for rep_id, rep_name in assigned_rep_info:
                    # Check if record exists
                    existing_legacy = mkt_db.query(FacilityRepAssignmentDB).filter(
                        FacilityRepAssignmentDB.facility_name == facility.name,
                        FacilityRepAssignmentDB.rep_id == rep_id
                    ).first()

                    if existing_legacy:
                        # Reactivate if was deactivated
                        existing_legacy.is_active = True
                        existing_legacy.rep_name = rep_name
                        existing_legacy.updated_at = datetime.utcnow()
                    else:
                        # Create new assignment
                        legacy_assignment = FacilityRepAssignmentDB(
                            facility_name=facility.name,
                            rep_id=rep_id,
                            rep_name=rep_name,
                            is_active=True
                        )
                        mkt_db.add(legacy_assignment)

                mkt_db.commit()
                logger.info(f"Synced {len(assigned_rep_info)} rep assignments to legacy FacilityRepAssignmentDB")
        except Exception as e:
            logger.error(f"Failed to sync to legacy FacilityRepAssignmentDB: {e}")
            # Don't fail the request - the primary FacilityRep table was updated successfully

    logger.info(
        f"Assigned {assigned_count} reps to facility '{facility.name}' "
        f"({already_assigned_count} already assigned) by user {current_user.id}"
    )

    return FacilityAssignRepsResponse(
        facility_id=facility_id,
        facility_name=facility.name,
        assigned_count=assigned_count,
        already_assigned_count=already_assigned_count,
        rep_ids=request.rep_ids
    )


@router.get("/facilities/{facility_id}/reps", response_model=List[FacilityRepInfo])
async def get_facility_reps(
    facility_id: str,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
    include_inactive: bool = False,
):
    """
    Get all reps assigned to a facility.

    Requires rep_admin role.
    """
    facility = db.query(FacilityDB).filter(FacilityDB.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    reps = []
    for assignment in facility.rep_assignments:
        if not include_inactive and not assignment.is_active:
            continue

        user = db.query(User).filter(User.id == assignment.rep_id).first()
        reps.append(FacilityRepInfo(
            rep_id=assignment.rep_id,
            rep_name=user.full_name if user else None,
            rep_email=user.email if user else None,
            assigned_at=assignment.assigned_at,
            assigned_by=assignment.assigned_by,
            is_active=assignment.is_active
        ))

    return reps


@router.delete("/facilities/{facility_id}/reps/{rep_id}", response_model=FacilityRemoveRepResponse)
async def remove_rep_from_facility(
    facility_id: str,
    rep_id: int,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """
    Remove a rep from a facility.

    Requires rep_admin role.

    This soft-deletes the assignment by setting is_active=False.

    Also syncs to the legacy FacilityRepAssignmentDB table (in marketing_db) which is
    used by power_dialer_leads_api.py for lead filtering.
    """
    facility = db.query(FacilityDB).filter(FacilityDB.id == facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    assignment = db.query(FacilityRepDB).filter(
        FacilityRepDB.facility_id == facility_id,
        FacilityRepDB.rep_id == rep_id
    ).first()

    if not assignment:
        raise HTTPException(
            status_code=404,
            detail=f"Rep {rep_id} is not assigned to this facility"
        )

    if not assignment.is_active:
        return FacilityRemoveRepResponse(
            facility_id=facility_id,
            rep_id=rep_id,
            success=True,
            message="Rep was already removed from this facility"
        )

    # Soft delete - set is_active to False
    assignment.is_active = False
    db.commit()

    # Sync to legacy FacilityRepAssignmentDB table (in marketing_db)
    # This table is used by power_dialer_leads_api.py for lead filtering
    try:
        with MarketingSessionLocal() as mkt_db:
            existing_legacy = mkt_db.query(FacilityRepAssignmentDB).filter(
                FacilityRepAssignmentDB.facility_name == facility.name,
                FacilityRepAssignmentDB.rep_id == rep_id
            ).first()

            if existing_legacy:
                existing_legacy.is_active = False
                existing_legacy.updated_at = datetime.utcnow()
                mkt_db.commit()
                logger.info(f"Deactivated rep {rep_id} in legacy FacilityRepAssignmentDB for facility '{facility.name}'")
    except Exception as e:
        logger.error(f"Failed to sync removal to legacy FacilityRepAssignmentDB: {e}")
        # Don't fail the request - the primary FacilityRep table was updated successfully

    logger.info(
        f"Removed rep {rep_id} from facility '{facility.name}' "
        f"(ID: {facility_id}) by user {current_user.id}"
    )

    return FacilityRemoveRepResponse(
        facility_id=facility_id,
        rep_id=rep_id,
        success=True,
        message=f"Rep successfully removed from facility '{facility.name}'"
    )
