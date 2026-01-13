"""
Auto-Dialer API Routes.

Endpoints for:
- Starting/stopping/pausing the dialer
- Managing lead queue
- Twilio webhooks for call handling
- Rep dequeue functionality
- Statistics and monitoring
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Request, Form, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.db.session import get_app_db
from app.models.sqlalchemy_models import User
from app.models.auto_dialer_schemas import (
    DialerConfig,
    DialerLead,
    DialerState,
    DialerCall,
    DialerAccount,
    StartDialerRequest,
    PauseDialerRequest,
    AddLeadsRequest,
    DialerStatsResponse,
    TestCallRequest,
    BlockLeadRequest,
    LocalPresenceConfig,
    CreateAccountRequest,
    UpdateAccountRequest,
    AccountSelectionRequest,
    AddLeadsToAccountRequest,
    AssignRepRequest,
    RemoveRepRequest,
    UpdateRepAssignmentRequest,
)
from app.services.auto_dialer_service import get_auto_dialer_service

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
    AnsweredBy: str = Form(None),  # AMD result: human, machine_start, machine_end_beep, fax, unknown
):
    """
    Twilio webhook: Called when outbound call is answered.

    With machine_detection enabled, this is only called if:
    - A human answered (AnsweredBy='human')
    - AMD timed out/couldn't determine (AnsweredBy='unknown')

    If voicemail detected, Twilio hangs up and doesn't call this webhook.

    Returns TwiML to play message and dial rep.
    """
    service = get_auto_dialer_service()

    logger.info(f"Webhook: Call answered - {CallSid}, AnsweredBy={AnsweredBy}")
    logger.info(f"Active calls in memory: {list(service._active_calls.keys())}")

    # If it's a machine, hang up immediately
    if AnsweredBy in ["machine_start", "machine_end_beep", "fax"]:
        logger.info(f"Voicemail/machine detected for {CallSid} - hanging up")
        service.handle_amd_result(CallSid, "completed", AnsweredBy)
        # Return empty TwiML to hang up
        return Response(
            content='<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>',
            media_type="application/xml"
        )

    # Human answered - play message and transfer
    twiml = service.handle_call_answered(CallSid)

    return Response(
        content=str(twiml),
        media_type="application/xml"
    )


@router.post("/webhook/amd")
async def webhook_amd_result(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),
    MachineDetectionDuration: str = Form(None),
):
    """
    Twilio webhook: AMD (Answering Machine Detection) result.

    If voicemail detected, we hang up.
    """
    service = get_auto_dialer_service()

    logger.info(f"Webhook: AMD result - {CallSid}, AnsweredBy={AnsweredBy}")

    service.handle_amd_result(
        call_sid=CallSid,
        amd_status="completed",
        answered_by=AnsweredBy or "unknown",
    )

    return Response(content="", media_type="application/xml")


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
    service = get_auto_dialer_service()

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
# Account Management
# =============================================================================

@router.post("/accounts", response_model=DialerAccount)
async def create_account(request: CreateAccountRequest):
    """
    Create a new dialer account.

    Accounts are used to group leads. Rep admin can select which accounts to dial.
    Each account can have a specific transfer_phone so calls from that account
    route to a specific rep (e.g., James handles Facility A, Sarah handles Facility B).
    """
    service = get_auto_dialer_service()
    account = service.create_account(
        name=request.name,
        description=request.description,
        contact_email=request.contact_email,
        contact_phone=request.contact_phone,
        transfer_phone=request.transfer_phone,
        rep_name=request.rep_name,
        rep_id=request.rep_id,
        custom_data=request.custom_data,
    )
    return account


@router.get("/accounts", response_model=List[DialerAccount])
async def list_accounts():
    """Get all dialer accounts."""
    service = get_auto_dialer_service()
    return service.get_all_accounts()


@router.get("/accounts/{account_id}", response_model=DialerAccount)
async def get_account(account_id: str):
    """Get a specific account by ID."""
    service = get_auto_dialer_service()
    account = service.get_account(account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.put("/accounts/{account_id}", response_model=DialerAccount)
async def update_account(account_id: str, request: UpdateAccountRequest):
    """
    Update an existing account.

    Use transfer_phone and rep_name to route calls from this account to a specific rep.
    """
    service = get_auto_dialer_service()
    account = service.update_account(
        account_id=account_id,
        name=request.name,
        description=request.description,
        is_active=request.is_active,
        contact_email=request.contact_email,
        contact_phone=request.contact_phone,
        transfer_phone=request.transfer_phone,
        rep_name=request.rep_name,
        rep_id=request.rep_id,
        custom_data=request.custom_data,
    )
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.delete("/accounts/{account_id}")
async def delete_account(account_id: str):
    """Delete an account and all its leads."""
    service = get_auto_dialer_service()
    success = service.delete_account(account_id)
    if not success:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"success": True, "message": "Account deleted"}


# =============================================================================
# Rep Assignment Management (Many-to-Many)
# =============================================================================

@router.post("/accounts/{account_id}/reps", response_model=DialerAccount)
async def assign_rep_to_account(account_id: str, request: AssignRepRequest):
    """
    Assign a rep to an account/facility.

    Supports multiple reps per facility:
    - priority=1 is primary rep
    - priority=2 is secondary (backup or round-robin)
    - Same priority = round-robin distribution

    Example: Assign James (priority 1) and Russell (priority 1) to Facility A
    -> Calls will alternate between James and Russell
    """
    service = get_auto_dialer_service()
    account = service.assign_rep_to_account(
        account_id=account_id,
        rep_id=request.rep_id,
        rep_name=request.rep_name,
        transfer_phone=request.transfer_phone,
        priority=request.priority
    )
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.delete("/accounts/{account_id}/reps/{rep_id}", response_model=DialerAccount)
async def remove_rep_from_account(account_id: str, rep_id: int):
    """Remove a rep from an account."""
    service = get_auto_dialer_service()
    account = service.remove_rep_from_account(account_id, rep_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.put("/accounts/{account_id}/reps/{rep_id}", response_model=DialerAccount)
async def update_rep_assignment(account_id: str, rep_id: int, request: UpdateRepAssignmentRequest):
    """
    Update a rep's assignment to an account.

    Can update:
    - transfer_phone: Change the phone number
    - priority: Change routing priority (1=primary, 2=secondary)
    - is_active: Temporarily disable/enable without removing
    """
    service = get_auto_dialer_service()
    account = service.update_rep_assignment(
        account_id=account_id,
        rep_id=rep_id,
        transfer_phone=request.transfer_phone,
        priority=request.priority,
        is_active=request.is_active
    )
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.get("/reps/{rep_id}/accounts", response_model=List[DialerAccount])
async def get_accounts_for_rep(rep_id: int):
    """
    Get all accounts/facilities assigned to a specific rep.

    Useful for reps to see which facilities they handle.
    """
    service = get_auto_dialer_service()
    return service.get_accounts_for_rep(rep_id)


@router.get("/accounts/{account_id}/leads", response_model=List[DialerLead])
async def get_account_leads(account_id: str):
    """Get all leads for a specific account."""
    service = get_auto_dialer_service()
    account = service.get_account(account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return service.get_account_leads(account_id)


@router.post("/accounts/{account_id}/leads")
async def add_leads_to_account(account_id: str, request: AddLeadsRequest):
    """Add leads to a specific account."""
    service = get_auto_dialer_service()
    account = service.get_account(account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    added = service.add_leads_to_account(account_id, request.leads)
    return {
        "added": added,
        "account_id": account_id,
        "account_name": account.name,
        "total_leads": account.lead_count,
    }


@router.put("/accounts/selection")
async def update_account_selection(request: AccountSelectionRequest):
    """
    Update which accounts to dial.

    Set dial_all_accounts=True to dial all accounts.
    Set dial_all_accounts=False and provide selected_account_ids to dial only specific accounts.
    """
    service = get_auto_dialer_service()
    service.update_account_selection(
        dial_all=request.dial_all_accounts,
        selected_ids=request.selected_account_ids,
    )

    config = service.get_config()
    return {
        "success": True,
        "dial_all_accounts": config.dial_all_accounts,
        "selected_account_ids": config.selected_account_ids,
        "queued_leads": len(service.get_queue()),
    }


@router.get("/accounts/selection/current")
async def get_account_selection():
    """Get current account selection settings."""
    service = get_auto_dialer_service()
    config = service.get_config()
    return {
        "dial_all_accounts": config.dial_all_accounts,
        "selected_account_ids": config.selected_account_ids,
    }


@router.get("/accounts/stats/summary")
async def get_account_stats():
    """Get statistics about accounts and their leads."""
    service = get_auto_dialer_service()
    return service.get_account_stats()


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
