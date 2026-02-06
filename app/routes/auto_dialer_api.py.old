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
from fastapi import APIRouter, HTTPException, Request, Form, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import func, Integer, text, or_, and_
from pydantic import BaseModel, Field

import uuid
from app.db.session import get_app_db, get_marketing_db, MarketingSessionLocal
from app.models.sqlalchemy_models import (
    User,
    PowerDialerLead,
    RepDialerSessionDB,
    FacilityRepAssignmentDB,
    Facility as FacilityDB,
    FacilityRep as FacilityRepDB,
    CTMTransferCorrelation,
)
from app.models.auto_dialer_schemas import (
    DialerConfig,
    DialerLead,
    DialerState,
    DialerCall,
    CallOutcome,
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
    FacilityResponse,
    FacilityAssignRepsRequest,
    FacilityAssignRepsResponse,
    FacilityRemoveRepResponse,
    # CTM schemas
    UpdateRepCTMRequest,
    CTMCorrelationLookupRequest,
    CTMCorrelationLookupResponse,
    CTMCorrelationCompleteRequest,
)
from app.services.auto_dialer_service import (
    get_rep_dialer_session_sync,
    get_service_for_call,
    RepDialerSessionManager,
    AutoDialerService,
)
from app.services import salesforce_service
from app.services.oauth_token_service import TokenRefreshError
from app.core.security import get_current_user, get_current_active_user, verify_ctm_webhook
from app.core.config import settings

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
    # Salesforce integration fields (all optional)
    salesforce_status: Optional[str] = None  # Selected Lead status from Salesforce picklist
    call_notes: Optional[str] = Field(None, max_length=5000)  # General call notes (appended to SF Lead.Description)
    call_log_notes: Optional[str] = Field(None, max_length=5000)  # Activity log notes (created as SF Task)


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

@router.post("/webhook/answered")
async def webhook_call_answered(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),  # AMD result: human, machine_start, machine_end_beep, etc.
):
    """
    Twilio webhook: Called after SYNC AMD completes detection.

    With sync AMD (Enable mode, 2.5s timeout), this fires after AMD decides
    whether the answerer is human or machine.
    - If human: Transfer to rep immediately
    - If machine: Mark as voicemail, hang up, and schedule retry
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    logger.info(f"[AMD] Webhook: Call answered - {CallSid}, AnsweredBy: {AnsweredBy}")

    # Handle case where call is not found (already ended or session closed)
    if service is None:
        logger.warning(f"[AMD] Call {CallSid} not found in any session - returning hangup")
        response = VoiceResponse()
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    logger.info(f"[AMD] Active calls in memory: {list(service._active_calls.keys())}")

    # Check AMD result - only hang up on DEFINITIVE machine detections
    # Possible AnsweredBy values: human, machine_start, machine_end_beep, machine_end_silence, fax, unknown, None
    # Only hang up on definitive machine/fax detections
    # Treat "unknown" and None as potential humans (proceed with call)
    machine_detected = AnsweredBy in ["machine_start", "machine_end_beep", "machine_end_silence", "fax"]

    if machine_detected:
        # Machine/voicemail detected - hang up immediately, don't transfer
        logger.info(f"[AMD] Machine detected ({AnsweredBy}) for {CallSid} - hanging up, will retry later")
        sys.stderr.write(f"[AMD] Machine/voicemail detected ({AnsweredBy}) for {CallSid}\n")
        sys.stderr.flush()

        # Update call record so UI shows "voicemail" instead of generic status
        call_record = service._active_calls.get(CallSid)
        if call_record:
            call_record.status = "voicemail"
            call_record.was_transferred = False
            sys.stderr.write(f"[AMD] Updated call status to 'voicemail' for UI\n")
            sys.stderr.flush()

        # Let handle_call_status handle cleanup (rep_available, clear_pending_decision)
        # Pass "voicemail" so the lead's last_outcome is correctly set to VOICEMAIL
        # and the frontend displays the correct status
        await service.handle_call_status(
            call_sid=CallSid,
            status="voicemail",
            duration=0,
        )

        # Return TwiML to hang up
        response = VoiceResponse()
        response.hangup()
        return Response(
            content=str(response),
            media_type="application/xml"
        )

    # Human answered (or AMD uncertain) - INSTANT transfer to rep
    logger.info(f"[AMD] Human/Unknown detected ({AnsweredBy}) for {CallSid} - INSTANT TRANSFER")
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
async def webhook_queue_wait(request: Request, facility: str = ""):
    """
    Twilio webhook: Called while caller waits in queue.

    FAST TRANSFER MODE: Quick message then silence while transferring.

    Args:
        facility: URL-encoded facility name (unused in fast mode)
    """
    from twilio.twiml.voice_response import VoiceResponse

    response = VoiceResponse()

    # Quick transfer message - keep it SHORT for speed
    response.say("Hello, transferring.", voice="Polly.Joanna")

    # Silence while waiting for bridge (rep to answer)
    # Using multiple pauses to keep connection alive for up to 2 minutes
    # The bridge will interrupt this as soon as rep answers
    for _ in range(24):  # 24 x 5 seconds = 2 minutes max wait
        response.pause(length=5)

    return Response(
        content=str(response),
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
# Parallel Transfer Webhooks (Enqueue-based transfer system)
# =============================================================================

@router.post("/webhook/rep-dequeue")
async def webhook_rep_dequeue(request: Request, queue: str = ""):
    """
    Twilio webhook: Called when rep/CTM answers their phone.

    Connects them to the lead waiting in the specified queue.
    This is part of the parallel transfer system - the rep answers
    and is immediately connected to the queued lead.
    """
    from twilio.twiml.voice_response import VoiceResponse, Dial
    import urllib.parse
    import sys

    queue_name = urllib.parse.unquote(queue) if queue else ""

    sys.stderr.write(f"[REP-DEQUEUE] Rep answered, connecting to queue: {queue_name}\n")
    sys.stderr.flush()
    logger.info(f"Rep answered, connecting to queue: {queue_name}")

    response = VoiceResponse()

    # Connect rep to the queue - this bridges them with the waiting lead
    # The dial.queue() method connects the rep to the named queue where the lead is waiting
    dial = Dial()
    dial.queue(queue_name)
    response.append(dial)

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/rep-dial-status")
async def webhook_rep_dial_status(
    request: Request,
    original_sid: str = "",
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    CallDuration: str = Form(None),
):
    """
    Twilio webhook: Status updates for the rep dial leg.

    Tracks if rep answered, busy, no-answer, etc.
    If rep didn't answer, we may need to handle the queued lead
    (they'll eventually timeout from the queue).
    """
    import sys

    sys.stderr.write(f"[REP-DIAL-STATUS] Rep call {CallSid} -> {CallStatus} "
                     f"(original lead call: {original_sid}, duration: {CallDuration})\n")
    sys.stderr.flush()
    logger.info(f"Rep dial status: {CallStatus} for rep call {CallSid}, original call {original_sid}")

    # If rep didn't answer (no-answer, busy, failed), the lead is still in queue
    # They'll hear hold music until the queue times out
    # We could optionally hang up the queued lead here, but letting queue timeout
    # is simpler and the lead can hang up if they don't want to wait
    if CallStatus in ["no-answer", "busy", "failed"]:
        logger.warning(f"Rep did not answer ({CallStatus}) for original call {original_sid}")
        # TODO: Could optionally end the queued lead's call here
        # For now, let the queue wait timeout handle it

    return Response(content="", media_type="application/xml")


@router.post("/webhook/enqueue-status")
async def webhook_enqueue_status(
    request: Request,
    call_sid: str = "",
    QueueResult: str = Form(None),
    QueueSid: str = Form(None),
    QueueTime: str = Form(None),
):
    """
    Twilio webhook: Called when the Enqueue action completes.

    QueueResult values:
    - 'bridged': Lead was connected to rep (success!)
    - 'queue-full': Queue was full
    - 'hangup': Lead hung up while waiting
    - 'leave': Lead left via <Leave> or timeout
    - 'error': System error
    """
    import sys

    sys.stderr.write(f"[ENQUEUE-STATUS] Call {call_sid} enqueue result: {QueueResult} "
                     f"(queue: {QueueSid}, wait time: {QueueTime}s)\n")
    sys.stderr.flush()
    logger.info(f"Enqueue status: call {call_sid} result={QueueResult}, wait_time={QueueTime}s")

    if QueueResult == "bridged":
        logger.info(f"Lead call {call_sid} successfully bridged to rep after {QueueTime}s wait")
    elif QueueResult == "hangup":
        logger.info(f"Lead call {call_sid} hung up while waiting in queue (waited {QueueTime}s)")
    elif QueueResult == "leave":
        logger.info(f"Lead call {call_sid} left queue (timeout or leave) after {QueueTime}s")
    else:
        logger.warning(f"Lead call {call_sid} enqueue failed: {QueueResult}")

    return Response(content="", media_type="application/xml")


# =============================================================================
# Dial Status Webhook (for detecting if rep actually answered)
# =============================================================================

@router.post("/webhook/dial-status")
async def webhook_dial_status(
    request: Request,
    CallSid: str = Form(...),
    DialCallStatus: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
):
    """
    Twilio webhook: Called when the Dial (transfer to rep) completes.

    This webhook tells us whether the rep actually answered the transfer call.
    This is critical for iPhone screening detection - if the lead's phone
    screening answered but the rep never got connected, we need to retry.

    DialCallStatus values:
    - 'completed': Rep answered and conversation happened
    - 'no-answer': Rep didn't pick up (30s timeout)
    - 'busy': Rep line busy
    - 'canceled': Lead hung up before rep answered (iPhone screening!)
    - 'failed': Technical failure
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    sys.stderr.write(f"[DIAL-STATUS] CallSid={CallSid}, DialCallStatus={DialCallStatus}, "
                     f"DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Dial status callback: CallSid={CallSid}, DialCallStatus={DialCallStatus}, Duration={DialCallDuration}")

    # Find the service that owns this call
    service = get_service_for_call(CallSid)

    if service is None:
        logger.warning(f"[DIAL-STATUS] No service found for call {CallSid}")
        return Response(content="", status_code=200)

    # Get the call record
    call_record = service._active_calls.get(CallSid)
    if not call_record:
        # Check call history
        for hist_call in reversed(service._call_history[-20:]):
            if hist_call.call_sid == CallSid:
                call_record = hist_call
                break

    if not call_record:
        logger.warning(f"[DIAL-STATUS] Call {CallSid} not found in active calls or history")
        return Response(content="", status_code=200)

    # Parse duration
    duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0

    if DialCallStatus == "completed" and duration > 0:
        # Rep actually answered and spoke to lead!
        call_record.rep_connected = True
        call_record.rep_connected_at = datetime.utcnow()
        logger.info(f"[DIAL-STATUS] Rep CONNECTED for call {CallSid} - duration={duration}s")
        sys.stderr.write(f"[DIAL-STATUS] ✅ Rep connected for {CallSid}, duration={duration}s\n")
        sys.stderr.flush()

    elif DialCallStatus in ["no-answer", "busy", "canceled", "failed"]:
        # Rep never answered - this is iPhone screening or rep unavailable
        call_record.rep_connected = False
        logger.warning(f"[DIAL-STATUS] Rep NOT connected for call {CallSid} - status={DialCallStatus}")
        sys.stderr.write(f"[DIAL-STATUS] ❌ Rep NOT connected for {CallSid}, status={DialCallStatus}\n")
        sys.stderr.flush()

        # CRITICAL: Clear awaiting_decision since rep never connected
        # This allows the dialer to proceed without waiting forever
        service.clear_pending_decision()
        service._state.rep_available = True

        # Schedule retry for this lead immediately
        lead = service._lead_lookup.get(call_record.lead_id)
        if lead:
            lead.last_outcome = CallOutcome.SCREENING
            lead.status = 'new'  # Reset status so it can be picked up again
            service._schedule_retry(lead)
            logger.info(f"[DIAL-STATUS] Scheduled retry for lead {lead.id} (phone: {lead.phone_number}) - rep never connected")
            sys.stderr.write(f"[DIAL-STATUS] 📅 Scheduled retry for lead {lead.id}\n")
            sys.stderr.flush()
        else:
            logger.warning(f"[DIAL-STATUS] Lead not found for call {CallSid} (lead_id: {call_record.lead_id})")

    # Return empty response (Twilio doesn't expect TwiML here)
    return Response(content="", status_code=200)


# =============================================================================
# Transfer Complete (Dial action for direct caller ID transfer)
# =============================================================================

@router.post("/webhook/transfer-complete")
async def webhook_transfer_complete(
    request: Request,
    call_sid: str = "",
    DialCallStatus: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
):
    """
    Twilio webhook: Called when the <Dial> to CTM completes (action URL).

    This fires after the direct transfer call ends. The lead's call is still
    active at this point, so we return TwiML (hangup) to end it.

    DialCallStatus values:
    - 'completed': CTM answered and call happened
    - 'no-answer': CTM didn't pick up
    - 'busy': CTM line busy
    - 'canceled': Lead hung up before CTM answered
    - 'failed': Technical failure
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    sys.stderr.write(f"[TRANSFER-COMPLETE] call_sid={call_sid}, DialCallStatus={DialCallStatus}, "
                     f"DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Transfer complete: call_sid={call_sid}, status={DialCallStatus}, duration={DialCallDuration}")

    service = get_service_for_call(call_sid)

    if service:
        call_record = service._active_calls.get(call_sid)
        if not call_record:
            for hist_call in reversed(service._call_history[-20:]):
                if hist_call.call_sid == call_sid:
                    call_record = hist_call
                    break

        if call_record:
            duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0

            if DialCallStatus == "completed" and duration > 0:
                call_record.rep_connected = True
                call_record.rep_connected_at = datetime.utcnow()
                sys.stderr.write(f"[TRANSFER-COMPLETE] Rep connected for {call_sid}, duration={duration}s\n")
                sys.stderr.flush()

            elif DialCallStatus in ["no-answer", "busy", "canceled", "failed"]:
                call_record.rep_connected = False
                sys.stderr.write(f"[TRANSFER-COMPLETE] Rep NOT connected for {call_sid}, status={DialCallStatus}\n")
                sys.stderr.flush()

                service.clear_pending_decision()
                service._state.rep_available = True

                lead = service._lead_lookup.get(call_record.lead_id)
                if lead:
                    lead.last_outcome = CallOutcome.SCREENING
                    lead.status = 'new'
                    service._schedule_retry(lead)
                    sys.stderr.write(f"[TRANSFER-COMPLETE] Scheduled retry for lead {lead.id}\n")
                    sys.stderr.flush()

    # Hang up the lead's call since the transfer is done
    response = VoiceResponse()
    response.hangup()
    return Response(content=str(response), media_type="application/xml")


# =============================================================================
# CTM Webhook - Update lead name on incoming call
# =============================================================================

@router.post("/webhook/ctm-call-start")
async def webhook_ctm_call_start(request: Request):
    """
    CTM webhook: Fired at the beginning of a call to our tracking number.

    Matches the incoming call to a pending transfer and updates the CTM
    call record with the lead's real name.
    """
    import sys
    import json as _json
    from app.services.ctm_service import match_transfer, update_ctm_call

    try:
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            payload = await request.json()
        else:
            form = await request.form()
            payload = dict(form)

        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "")

        sys.stderr.write(
            f"[CTM-WEBHOOK] Received: ctm_call_id={ctm_call_id}, "
            f"caller_number={caller_number}\n"
        )
        sys.stderr.flush()

        if not ctm_call_id or not caller_number:
            return {"status": "ok", "matched": False, "reason": "missing_fields"}

        transfer = match_transfer(caller_number)
        if not transfer:
            return {"status": "ok", "matched": False, "reason": "no_match"}

        success = await update_ctm_call(
            ctm_call_id=ctm_call_id,
            caller_name=transfer.lead_name,
            lead_state=transfer.lead_state,
            facility=transfer.facility,
        )

        return {
            "status": "ok",
            "matched": True,
            "updated": success,
            "lead_name": transfer.lead_name,
        }

    except Exception as e:
        logger.error(f"[CTM-WEBHOOK] Error: {e}")
        return {"status": "error", "message": str(e)}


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
    if current_user.role not in ('rep_admin', 'admin'):
        raise HTTPException(
            status_code=403,
            detail="Rep admin or admin access required"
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
                ctm_queue_number=persisted.ctm_queue_number if persisted else None,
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
                ctm_queue_number=persisted.ctm_queue_number,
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


@router.put("/admin/reps/{rep_id}/ctm-number")
async def update_rep_ctm_number(
    rep_id: int,
    request: UpdateRepCTMRequest,
    current_user: User = Depends(require_rep_admin),
):
    """
    Update a rep's dedicated CTM queue number. Admin only.

    When set, the dialer will route transferred calls to this CTM tracking
    number instead of the facility transfer number. This ensures the call
    appears in the correct rep's CTM softphone.
    """
    with MarketingSessionLocal() as mkt_db:
        session = mkt_db.query(RepDialerSessionDB).filter(
            RepDialerSessionDB.rep_id == rep_id
        ).first()
        if not session:
            raise HTTPException(status_code=404, detail="Rep session not found. Rep must start their dialer at least once first.")
        session.ctm_queue_number = request.ctm_queue_number
        mkt_db.commit()

    # Also update live session if running (without creating a new one)
    try:
        manager = await RepDialerSessionManager.get_instance()
        if rep_id in manager._sessions:
            service = manager._sessions[rep_id]
            service._ctm_queue_number = request.ctm_queue_number
            service._config.ctm_queue_number = request.ctm_queue_number
            logger.info(f"Updated live session CTM number for rep {rep_id}: {request.ctm_queue_number}")
    except Exception as e:
        logger.warning(f"Could not update live session CTM number for rep {rep_id}: {e}")

    return {"status": "ok", "rep_id": rep_id, "ctm_queue_number": request.ctm_queue_number}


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
                "salesforce_lead_id": lead.salesforce_lead_id,
                "salesforce_instance_url": lead.salesforce_instance_url,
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


@router.get("/my/history")
async def get_my_call_history(
    current_user: User = Depends(get_current_active_user),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    outcome: Optional[str] = Query(None, description="Filter by last_outcome"),
):
    """
    Get call history for the current rep — leads assigned to them
    that have been dialed (attempts > 0), ordered by most recently called.
    """
    from app.config.agent_cadences import get_age_group_for_lead, get_max_attempts_for_age_group
    from app.models.power_dialer_schemas import PowerDialerLeadResponse

    with MarketingSessionLocal() as db:
        # Primary filter: leads this rep actually dialed (last_connected_rep_id is
        # stamped at call time).  For historical leads dialed before this field was
        # populated, fall back to the rep's assigned facilities.
        from app.db.session import AppSessionLocal
        with AppSessionLocal() as app_db:
            assignments = app_db.query(FacilityRepAssignmentDB.facility_name).filter(
                FacilityRepAssignmentDB.rep_id == current_user.id,
                FacilityRepAssignmentDB.is_active == True
            ).all()
            assigned_facilities = [a.facility_name for a in assignments]

        rep_filter = PowerDialerLead.last_connected_rep_id == current_user.id
        if assigned_facilities:
            rep_filter = or_(
                rep_filter,
                and_(
                    PowerDialerLead.last_connected_rep_id.is_(None),
                    PowerDialerLead.facility_name.in_(assigned_facilities),
                )
            )

        query = db.query(PowerDialerLead).filter(
            PowerDialerLead.attempts > 0,
            PowerDialerLead.is_duplicate == False,
            rep_filter,
        )

        # Optional filters
        if outcome:
            query = query.filter(PowerDialerLead.last_outcome == outcome)

        # Get total count
        total = query.count()

        # Get paginated results, most recently called first
        leads = query.order_by(
            PowerDialerLead.last_call_at.desc().nullslast()
        ).offset(offset).limit(limit).all()

        # Build response with dynamic max_attempts
        now = datetime.utcnow()
        results = []
        for lead in leads:
            response = PowerDialerLeadResponse.model_validate(lead)
            # Compute dynamic max_attempts based on lead age
            effective_created = lead.created_time or lead.created_at
            if effective_created is None:
                age_hours = 9999.0
            else:
                if hasattr(effective_created, 'tzinfo') and effective_created.tzinfo is not None:
                    effective_created = effective_created.replace(tzinfo=None)
                age_hours = (now - effective_created).total_seconds() / 3600
            age_group = get_age_group_for_lead(age_hours)
            response.max_attempts = get_max_attempts_for_age_group(age_group)
            results.append(response)

        return {
            "leads": results,
            "total": total,
            "limit": limit,
            "offset": offset,
        }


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


@router.get("/my/salesforce-lead-statuses")
async def get_salesforce_lead_statuses(
    current_user: User = Depends(get_current_user)
):
    """
    Fetch available Lead Status picklist values from Salesforce.

    Returns empty list if Salesforce is not configured or if fetch fails.
    Frontend should cache these values for the session.
    """
    try:
        # Check if Salesforce JWT is configured
        if not salesforce_service.is_salesforce_configured():
            return {"statuses": [], "connected": False}

        # Get access token via JWT Bearer flow
        try:
            access_token, instance_url = await salesforce_service.get_salesforce_access_token()
        except salesforce_service.SalesforceAPIError as e:
            logger.warning(f"Failed to get Salesforce token: {e}")
            return {"statuses": [], "connected": False}

        # Fetch picklist values
        statuses = await salesforce_service.get_lead_status_picklist(
            access_token, instance_url
        )

        return {"statuses": statuses, "connected": True}

    except Exception as e:
        logger.error(f"Error fetching Salesforce lead statuses: {e}")
        return {"statuses": [], "connected": False}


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
        # NOTE: Do NOT clear pending decision, set rep_available, or clear active calls here.
        # The call may still be in progress. Those cleanups happen naturally when
        # the Twilio call ends via handle_call_status webhook.
        # Claiming only updates the lead's DB record.
    else:  # keep_in_dialer
        lead.keep_in_dialer = True
        lead.last_connected_rep_id = current_user.id
        lead.dialer_status = 'scheduled'  # ← Changed from 'retry' to 'scheduled'
        # Note: Don't increment attempts here - the attempt was already counted when the call was placed

        if service:
            service.clear_pending_decision()
            # CRITICAL: Also set rep available and clear active calls
            service._state.rep_available = True
            await _clear_active_calls_for_lead(service, request.lead_id)

            # NEW: Schedule retry for this lead
            # Convert DB model to DialerLead for retry scheduling
            from app.models.auto_dialer_schemas import DialerLead
            dialer_lead = DialerLead(
                id=str(lead.id),
                phone_number=lead.phone_number,
                name=lead.full_name or '',
                attempts=lead.attempts or 0,
                last_outcome=lead.last_outcome or 'no_answer',
                account_name=lead.facility_name,
                facility_transfer_number=lead.facility_transfer_number,
            )
            service._schedule_retry(dialer_lead)
            logger.info(
                f"Rep clicked 'Keep in Dialer' for lead {lead.id} ({lead.phone_number}) - "
                f"scheduled for retry"
            )

    marketing_db.commit()

    # ==========================================================================
    # Salesforce Integration: Sync data to Salesforce if fields are provided
    # ==========================================================================
    salesforce_synced = False

    # Only attempt Salesforce sync if any SF fields are provided
    if request.salesforce_status or request.call_notes or request.call_log_notes:
        try:
            # Check if Salesforce JWT is configured
            if salesforce_service.is_salesforce_configured():
                try:
                    # Get access token via JWT Bearer flow
                    access_token, instance_url = await salesforce_service.get_salesforce_access_token()

                    # Find Salesforce Lead ID: try meta_lead_id first, then phone+facility
                    sf_lead_id = None
                    if lead.meta_lead_id:
                        sf_lead_id = await salesforce_service.find_salesforce_lead_by_meta_id(
                            lead.meta_lead_id, access_token, instance_url
                        )
                        if sf_lead_id and not lead.salesforce_lead_id:
                            lead.salesforce_lead_id = sf_lead_id
                            lead.salesforce_instance_url = instance_url
                            lead.salesforce_link_source = "meta_lead_id"
                            marketing_db.commit()

                    if not sf_lead_id:
                        sf_lead_id = await salesforce_service.find_or_query_salesforce_lead_id(
                            lead, access_token, instance_url, marketing_db
                        )

                    if sf_lead_id:
                        # Track sync operations
                        sync_tasks = []

                        # 1. Update Lead Status if provided
                        if request.salesforce_status:
                            success = await salesforce_service.update_lead_status(
                                sf_lead_id, request.salesforce_status, access_token, instance_url
                            )
                            if success:
                                sync_tasks.append("status")
                                logger.info(f"Updated Salesforce Lead {sf_lead_id} status to: {request.salesforce_status}")

                        # 2. Append call notes to Lead.Description if provided
                        if request.call_notes:
                            success = await salesforce_service.append_to_lead_description(
                                sf_lead_id, request.call_notes, access_token, instance_url
                            )
                            if success:
                                sync_tasks.append("notes")
                                logger.info(f"Appended call notes to Salesforce Lead {sf_lead_id}")

                        # 3. Create Task with call log notes if provided
                        if request.call_log_notes:
                            success = await salesforce_service.create_task_with_notes(
                                sf_lead_id, request.call_log_notes, access_token, instance_url
                            )
                            if success:
                                sync_tasks.append("task")
                                logger.info(f"Created Salesforce Task for Lead {sf_lead_id}")

                        # If any sync succeeded, mark as synced
                        if sync_tasks:
                            salesforce_synced = True
                            lead.salesforce_last_sync_at = datetime.utcnow()
                            marketing_db.commit()
                            logger.info(f"SF-CLAIM: Synced {sync_tasks} for lead {lead.id}")

                    else:
                        logger.info(f"Lead {lead.id} not found in Salesforce, skipping sync")

                except salesforce_service.SalesforceAPIError as e:
                    logger.warning(f"Failed to get Salesforce token: {e}")

        except Exception as e:
            logger.error(f"Error syncing to Salesforce: {e}")
            # Don't fail the request - Salesforce sync is optional

    return {
        "status": "ok",
        "decision": request.decision,
        "lead_id": request.lead_id,
        "salesforce_synced": salesforce_synced
    }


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

@router.get("/facilities/all", response_model=List[FacilityResponse])
async def list_all_facilities(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
    include_inactive: bool = False,
):
    """
    List all facilities with their stats and assigned reps.

    Uses the legacy system: facilities from power_dialer_leads.facility_name
    and rep assignments from facility_rep_assignments table.

    Requires rep_admin role.
    """
    results = []

    with MarketingSessionLocal() as mkt_db:
        # Get today's start timestamp for calls_today calculation
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        # Build lookup of facility records from the facilities table (source of truth)
        facility_db_lookup = {}
        for f in mkt_db.query(FacilityDB).all():
            facility_db_lookup[f.name] = f

        # Get all distinct facility names with their lead counts from power_dialer_leads
        facility_data = mkt_db.query(
            PowerDialerLead.facility_name,
            func.count(PowerDialerLead.id).label('total_leads'),
        ).filter(
            PowerDialerLead.facility_name.isnot(None),
            PowerDialerLead.facility_name != ''
        ).group_by(PowerDialerLead.facility_name).all()

        # Get all active rep assignments from legacy table
        all_assignments = mkt_db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.is_active == True
        ).all()

        # Build a dict of facility_name -> list of assignments
        assignments_by_facility = {}
        for assignment in all_assignments:
            if assignment.facility_name not in assignments_by_facility:
                assignments_by_facility[assignment.facility_name] = []
            assignments_by_facility[assignment.facility_name].append(assignment)

        for facility_name, total_leads in facility_data:
            # Get pending leads count
            pending_leads = mkt_db.query(func.count(PowerDialerLead.id)).filter(
                PowerDialerLead.facility_name == facility_name,
                PowerDialerLead.dialer_status.in_(['pending', 'new', 'retry', 'retry_scheduled'])
            ).scalar() or 0

            # Get calls today count
            calls_today = mkt_db.query(func.count(PowerDialerLead.id)).filter(
                PowerDialerLead.facility_name == facility_name,
                PowerDialerLead.last_call_at >= today_start
            ).scalar() or 0

            # Get assigned reps for this facility
            facility_assignments = assignments_by_facility.get(facility_name, [])
            assigned_reps = []
            for assignment in facility_assignments:
                # Try to get user info from app database
                user = db.query(User).filter(User.id == assignment.rep_id).first()
                assigned_reps.append(FacilityRepInfo(
                    rep_id=assignment.rep_id,
                    rep_name=assignment.rep_name or (user.full_name if user else None),
                    rep_email=user.email if user else None,
                    assigned_at=assignment.created_at,
                    assigned_by=None,
                    is_active=assignment.is_active
                ))

            # Get transfer number from facilities table (source of truth)
            facility_record = facility_db_lookup.get(facility_name)

            results.append(FacilityResponse(
                id=facility_name,
                name=facility_name,
                transfer_number=facility_record.transfer_number if facility_record else None,
                npi=facility_record.npi if facility_record else None,
                is_active=facility_record.is_active if facility_record else True,
                created_at=facility_record.created_at if facility_record else None,
                updated_at=facility_record.updated_at if facility_record else None,
                created_by=None,
                total_leads=total_leads,
                pending_leads=pending_leads,
                calls_today=calls_today,
                assigned_reps_count=len(assigned_reps),
                assigned_reps=assigned_reps
            ))

    # Sort by facility name
    return sorted(results, key=lambda f: f.name)


class UpdateTransferNumberRequest(BaseModel):
    transfer_number: str = Field(..., description="Transfer phone number for this facility")


class UpdateTransferNumberResponse(BaseModel):
    facility_name: str
    transfer_number: str
    leads_updated: int


@router.patch("/facilities/{facility_name}/transfer-number", response_model=UpdateTransferNumberResponse)
async def update_facility_transfer_number(
    facility_name: str,
    request: UpdateTransferNumberRequest,
    current_user: User = Depends(require_rep_admin),
):
    """
    Update a facility's transfer number.

    Updates the Facility table (clarion_postgres) and backfills all leads
    so the auto-dialer routes calls to the correct number.

    Requires rep_admin role.
    """
    # Normalize the transfer number
    transfer_number = request.transfer_number.strip()
    if not transfer_number:
        raise HTTPException(status_code=400, detail="Transfer number cannot be empty")

    with MarketingSessionLocal() as mkt_db:
        # Update or create the facility record
        facility = mkt_db.query(FacilityDB).filter(FacilityDB.name == facility_name).first()
        if facility:
            facility.transfer_number = transfer_number
        else:
            facility = FacilityDB(
                id=str(uuid.uuid4()),
                name=facility_name,
                transfer_number=transfer_number,
                is_active=True,
                created_at=datetime.utcnow(),
            )
            mkt_db.add(facility)

        # Backfill all leads for this facility
        leads_updated = mkt_db.query(PowerDialerLead).filter(
            PowerDialerLead.facility_name == facility_name,
            or_(
                PowerDialerLead.facility_transfer_number.is_(None),
                PowerDialerLead.facility_transfer_number != transfer_number,
            )
        ).update({PowerDialerLead.facility_transfer_number: transfer_number})

        mkt_db.commit()

    logger.info(f"Updated transfer number for '{facility_name}' to {transfer_number}, backfilled {leads_updated} leads")

    return UpdateTransferNumberResponse(
        facility_name=facility_name,
        transfer_number=transfer_number,
        leads_updated=leads_updated,
    )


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

    Uses the legacy system: facility_id is the facility name,
    and assignments are stored in facility_rep_assignments table.
    """
    # facility_id is actually the facility name in the legacy system
    facility_name = facility_id

    assigned_count = 0
    already_assigned_count = 0

    with MarketingSessionLocal() as mkt_db:
        for rep_id in request.rep_ids:
            # Check if user exists and has appropriate role
            user = db.query(User).filter(User.id == rep_id).first()
            if not user:
                logger.warning(f"User {rep_id} not found when assigning to facility {facility_name}")
                continue

            if user.role not in ['rep', 'rep_admin']:
                logger.warning(f"User {rep_id} has role '{user.role}', not rep or rep_admin")
                continue

            rep_name = user.full_name or user.email

            # Check if already assigned in legacy table
            existing = mkt_db.query(FacilityRepAssignmentDB).filter(
                FacilityRepAssignmentDB.facility_name == facility_name,
                FacilityRepAssignmentDB.rep_id == rep_id
            ).first()

            if existing:
                # Reactivate if was deactivated
                if not existing.is_active:
                    existing.is_active = True
                    existing.rep_name = rep_name
                    existing.updated_at = datetime.utcnow()
                    assigned_count += 1
                else:
                    already_assigned_count += 1
            else:
                # Create new assignment
                assignment = FacilityRepAssignmentDB(
                    facility_name=facility_name,
                    rep_id=rep_id,
                    rep_name=rep_name,
                    is_active=True
                )
                mkt_db.add(assignment)
                assigned_count += 1

        mkt_db.commit()

    logger.info(
        f"Assigned {assigned_count} reps to facility '{facility_name}' "
        f"({already_assigned_count} already assigned) by user {current_user.id}"
    )

    return FacilityAssignRepsResponse(
        facility_id=facility_id,
        facility_name=facility_name,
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

    Uses the legacy system: facility_id is the facility name,
    and assignments are stored in facility_rep_assignments table.
    """
    # facility_id is actually the facility name in the legacy system
    facility_name = facility_id

    reps = []
    with MarketingSessionLocal() as mkt_db:
        query = mkt_db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.facility_name == facility_name
        )
        if not include_inactive:
            query = query.filter(FacilityRepAssignmentDB.is_active == True)

        assignments = query.all()

        for assignment in assignments:
            user = db.query(User).filter(User.id == assignment.rep_id).first()
            reps.append(FacilityRepInfo(
                rep_id=assignment.rep_id,
                rep_name=assignment.rep_name or (user.full_name if user else None),
                rep_email=user.email if user else None,
                assigned_at=assignment.created_at,
                assigned_by=None,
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

    Uses the legacy system: facility_id is the facility name,
    and assignments are stored in facility_rep_assignments table.
    """
    # facility_id is actually the facility name in the legacy system
    facility_name = facility_id

    with MarketingSessionLocal() as mkt_db:
        # Check if the assignment exists
        assignment = mkt_db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.facility_name == facility_name,
            FacilityRepAssignmentDB.rep_id == rep_id
        ).first()

        if not assignment:
            raise HTTPException(
                status_code=404,
                detail=f"Rep {rep_id} is not assigned to facility '{facility_name}'"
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
        assignment.updated_at = datetime.utcnow()
        mkt_db.commit()

    logger.info(
        f"Removed rep {rep_id} from facility '{facility_name}' by user {current_user.id}"
    )

    return FacilityRemoveRepResponse(
        facility_id=facility_id,
        rep_id=rep_id,
        success=True,
        message=f"Rep successfully removed from facility '{facility_name}'"
    )


# =============================================================================
# CTM (CALL TRACKING METRICS) TRANSFER CORRELATION
# =============================================================================

@router.post("/ctm/correlation/lookup", response_model=CTMCorrelationLookupResponse)
async def ctm_correlation_lookup(
    request: CTMCorrelationLookupRequest,
    _auth: str = Depends(verify_ctm_webhook),
):
    """
    CTM Lambda calls this to find the lead associated with an incoming transfer.

    Matching logic:
    1. Find pending records matching twilio_from_number + ctm_tracking_number
    2. Within the last 30 seconds
    3. If exactly one match: claim it and return lead info
    4. If multiple matches: claim newest, flag others as collision
    5. If no match: return matched=False
    """
    from datetime import timedelta

    WINDOW_SECONDS = 30

    db = MarketingSessionLocal()
    try:
        cutoff = datetime.utcnow() - timedelta(seconds=WINDOW_SECONDS)

        # Find matching pending correlations with row-level locking
        matches = db.query(CTMTransferCorrelation).filter(
            CTMTransferCorrelation.twilio_from_number == request.twilio_from_number,
            CTMTransferCorrelation.ctm_tracking_number == request.ctm_tracking_number,
            CTMTransferCorrelation.status == 'pending',
            CTMTransferCorrelation.created_at >= cutoff,
        ).order_by(
            CTMTransferCorrelation.created_at.desc()
        ).with_for_update(skip_locked=True).all()

        if not matches:
            logger.info(
                f"[CTM-LOOKUP] No match for {request.twilio_from_number} -> {request.ctm_tracking_number}"
            )
            return CTMCorrelationLookupResponse(matched=False, match_count=0)

        # Take the newest match
        match = matches[0]
        collision = len(matches) > 1

        # Claim the match atomically
        match.status = 'claimed'
        match.claimed_at = datetime.utcnow()

        # Flag others as collision if multiple
        if collision:
            for other in matches[1:]:
                other.status = 'collision'
            logger.warning(
                f"[CTM-LOOKUP] COLLISION: {len(matches)} matches for "
                f"{request.twilio_from_number} -> {request.ctm_tracking_number}"
            )

        db.commit()

        logger.info(
            f"[CTM-LOOKUP] Matched correlation {match.id}: "
            f"lead={match.lead_name} ({match.lead_phone}), "
            f"facility={match.facility_name}, collision={collision}"
        )

        return CTMCorrelationLookupResponse(
            matched=True,
            correlation_id=match.id,
            lead_id=match.lead_id,
            lead_phone=match.lead_phone,
            lead_name=match.lead_name,
            lead_state=match.lead_state,
            facility_name=match.facility_name,
            form_responses=match.form_responses,
            campaign_name=match.campaign_name,
            ad_name=match.ad_name,
            form_name=match.form_name,
            rep_id=match.rep_id,
            call_sid=match.call_sid,
            collision=collision,
            match_count=len(matches),
        )
    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-LOOKUP] Error: {e}")
        raise HTTPException(status_code=500, detail=f"Correlation lookup failed: {str(e)}")
    finally:
        db.close()


@router.post("/ctm/correlation/complete")
async def ctm_correlation_complete(
    request: CTMCorrelationCompleteRequest,
    _auth: str = Depends(verify_ctm_webhook),
):
    """
    CTM Lambda calls this after successfully updating the CTM activity with lead info.
    Marks the correlation as completed for audit trail.
    """
    db = MarketingSessionLocal()
    try:
        correlation = db.query(CTMTransferCorrelation).filter(
            CTMTransferCorrelation.id == request.correlation_id,
        ).first()

        if not correlation:
            raise HTTPException(status_code=404, detail="Correlation not found")

        correlation.status = 'completed' if request.success else 'failed'
        correlation.completed_at = datetime.utcnow()
        db.commit()

        logger.info(
            f"[CTM-COMPLETE] Correlation {correlation.id} marked as {correlation.status}"
        )

        return {"status": "ok", "correlation_id": correlation.id}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-COMPLETE] Error: {e}")
        raise HTTPException(status_code=500, detail=f"Correlation complete failed: {str(e)}")
    finally:
        db.close()
