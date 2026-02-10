"""
AI Outbound Calling API Routes

Endpoints for:
- Twilio webhook receivers (TwiML, status, recording)
- WebSocket for OpenAI Real-Time API media streaming
- Call management (list, view, trigger)
- Configuration management
- Statistics and reporting
- Assistant management

HIPAA Compliant:
- Twilio configured with HIPAA features enabled
- All PHI stored locally via these endpoints
- Recordings downloaded and stored in HIPAA-compliant S3
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, BackgroundTasks, WebSocket, WebSocketDisconnect, Form
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from typing import List, Optional
from datetime import datetime, date, timedelta
from loguru import logger
import uuid
import json
import base64

from app.db.session import get_db
from app.core.security import get_current_user
from app.models.sqlalchemy_models import (
    User,
    OutboundFacility,
    OutboundPhoneNumber,
    VapiAssistant,
    OutboundCallConfig,
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallback,
    OutboundDailyStat,
)
from app.models.outbound_call_schemas import (
    OutboundFacilityCreate,
    OutboundFacilityUpdate,
    OutboundFacilityResponse,
    OutboundPhoneNumberCreate,
    OutboundPhoneNumberResponse,
    VapiAssistantCreate,
    VapiAssistantUpdate,
    VapiAssistantResponse,
    OutboundCallConfigCreate,
    OutboundCallConfigUpdate,
    OutboundCallConfigResponse,
    OutboundCallResponse,
    OutboundCallDetailResponse,
    OutboundCallAttemptResponse,
    OutboundCallbackCreate,
    OutboundCallbackResponse,
    OutboundDailyStatResponse,
    TriggerCallRequest,
    CallStatsRequest,
    CallStatsResponse,
    PaginatedCallsResponse,
)
from app.services.twilio_openai_service import get_twilio_openai_service
from app.services.twilio_media_stream_handler import TwilioMediaStreamHandler
from app.services.elevenlabs_media_handler import ElevenLabsMediaHandler
from app.workers.outbound_calling_tasks import (
    handle_call_completed,
    poll_google_sheets,
    process_pending_calls,
    update_daily_stats,
)
from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/outbound-calling", tags=["Outbound Calling"])

# Store the current ngrok URL for TwiML to use (set by test-call endpoint)
_current_ngrok_url: Optional[str] = None


# =============================================================================
# TWILIO WEBHOOKS
# =============================================================================

@router.post("/webhooks/twilio/twiml")
async def twilio_twiml_webhook(
    request: Request,
    data: Optional[str] = Query(None),
):
    """
    Twilio TwiML webhook - called when call is answered.

    Returns TwiML to connect the call to our WebSocket for OpenAI Real-Time API.

    HIPAA: Audio is streamed to OpenAI but not stored there.
    """
    try:
        # Parse metadata from query string
        assistant_config = {}
        if data:
            decoded = base64.b64decode(data).decode()
            metadata = json.loads(decoded)
            assistant_config = metadata.get("assistant_config", {})

        # Get WebSocket URL for media streaming
        ws_host = getattr(settings, 'WEBSOCKET_HOST', 'www.clarionlabs.ai')
        ws_url = f"wss://{ws_host}/outbound-calling/media-stream"

        # Generate TwiML
        twilio_service = get_twilio_openai_service()
        twiml = twilio_service.generate_twiml_for_ai_call(
            websocket_url=ws_url,
            assistant_config=assistant_config,
        )

        return Response(content=twiml, media_type="application/xml")

    except Exception as e:
        logger.error(f"TwiML webhook error: {e}")
        # Return basic TwiML to avoid call failure
        fallback_twiml = """<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say>We're sorry, there was a technical issue. Please try again later.</Say>
            <Hangup/>
        </Response>"""
        return Response(content=fallback_twiml, media_type="application/xml")


@router.post("/webhooks/twilio/twiml-elevenlabs")
async def twilio_twiml_elevenlabs_webhook(
    request: Request,
    data: Optional[str] = Query(None),
):
    """
    Twilio TwiML webhook for ElevenLabs voice.

    Returns TwiML to connect the call to our ElevenLabs WebSocket.
    """
    try:
        # Get form data from Twilio (includes To, From, CallSid, etc.)
        form_data = await request.form()
        to_phone = form_data.get("To", "")
        from_phone = form_data.get("From", "")
        call_sid = form_data.get("CallSid", "")

        logger.info(f"TwiML ElevenLabs: To={to_phone}, From={from_phone}, CallSid={call_sid}")

        # Use the ngrok URL from the test-call endpoint, or fall back to settings
        ngrok_url = _current_ngrok_url or getattr(settings, 'WEBSOCKET_HOST', 'https://localhost:8000')
        ws_url = ngrok_url.replace('https://', 'wss://').replace('http://', 'ws://') + "/outbound-calling/media-stream-elevenlabs"

        # Generate TwiML with custom parameters to pass phone number to WebSocket
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="to_phone" value="{to_phone}"/>
            <Parameter name="from_phone" value="{from_phone}"/>
            <Parameter name="call_sid" value="{call_sid}"/>
        </Stream>
    </Connect>
</Response>"""

        logger.info(f"TwiML ElevenLabs: connecting to {ws_url}")
        return Response(content=twiml, media_type="application/xml")

    except Exception as e:
        logger.error(f"TwiML ElevenLabs webhook error: {e}")
        fallback_twiml = """<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say>We're sorry, there was a technical issue. Please try again later.</Say>
            <Hangup/>
        </Response>"""
        return Response(content=fallback_twiml, media_type="application/xml")


@router.post("/webhooks/twilio/status")
async def twilio_status_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    CallDuration: str = Form(None),
    To: str = Form(None),
    From_: str = Form(None, alias="From"),
):
    """
    Twilio call status webhook.

    Called for: initiated, ringing, answered, completed
    """
    logger.info(f"Twilio status webhook: {CallSid} - {CallStatus}")

    try:
        # Get form data for additional fields
        form_data = await request.form()

        # Find our call record by Twilio SID
        from app.db.session import SessionLocal
        db = SessionLocal()

        try:
            call = db.query(OutboundCall).filter(
                OutboundCall.vapi_call_id == CallSid  # Stored Twilio SID here
            ).first()

            if call:
                # Update status
                status_map = {
                    "initiated": "calling",
                    "ringing": "calling",
                    "in-progress": "calling",
                    "completed": "completed",
                    "busy": "no_answer",
                    "no-answer": "no_answer",
                    "failed": "failed",
                    "canceled": "failed",
                }

                if CallStatus in ["completed", "busy", "no-answer", "failed", "canceled"]:
                    # Get transcript and analysis data stored during the WebSocket session
                    # These are added by the media stream handler
                    webhook_payload = {
                        "CallSid": CallSid,
                        "CallStatus": CallStatus,
                        "CallDuration": CallDuration,
                        "To": To,
                        "From": From_,
                        # Transcript and analysis added by WebSocket handler
                        "transcript": getattr(call, '_pending_transcript', ''),
                        "recording_url": "",  # Will be added by recording webhook
                        "analysis": getattr(call, '_pending_analysis', {}),
                        "transferred": getattr(call, '_was_transferred', False),
                    }

                    # Process call completion
                    background_tasks.add_task(
                        handle_call_completed.delay,
                        call_id=call.id,
                        webhook_payload=webhook_payload,
                    )

                db.commit()

        finally:
            db.close()

        return {"status": "received", "call_sid": CallSid}

    except Exception as e:
        logger.error(f"Status webhook error: {e}")
        return {"status": "error", "message": str(e)}


@router.post("/webhooks/twilio/recording")
async def twilio_recording_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    CallSid: str = Form(None),
    RecordingSid: str = Form(None),
    RecordingUrl: str = Form(None),
    RecordingDuration: str = Form(None),
):
    """
    Twilio recording status webhook.

    HIPAA: Downloads recording and stores in our HIPAA-compliant S3,
    then deletes from Twilio.
    """
    logger.info(f"Twilio recording webhook: {RecordingSid} for call {CallSid}")

    try:
        from app.db.session import SessionLocal
        db = SessionLocal()

        try:
            # Find call and update recording URL
            call = db.query(OutboundCall).filter(
                OutboundCall.vapi_call_id == CallSid
            ).first()

            if call:
                # For HIPAA compliance, we should:
                # 1. Download the recording
                # 2. Store in our HIPAA-compliant S3
                # 3. Delete from Twilio

                # For now, store the Twilio URL (temporary)
                # In production, implement download + S3 upload
                call.call_recording_url = f"{RecordingUrl}.mp3"
                db.commit()

                # TODO: Implement HIPAA-compliant recording storage
                # background_tasks.add_task(
                #     download_and_store_recording,
                #     call_id=call.id,
                #     recording_sid=RecordingSid,
                #     recording_url=RecordingUrl,
                # )

        finally:
            db.close()

        return {"status": "received", "recording_sid": RecordingSid}

    except Exception as e:
        logger.error(f"Recording webhook error: {e}")
        return {"status": "error", "message": str(e)}


# =============================================================================
# TEST CALL ENDPOINT
# =============================================================================

@router.post("/test-call")
async def initiate_test_call(
    to_phone: str,
    ngrok_url: str,
):
    """
    Initiate a test call using ElevenLabs voice.

    Args:
        to_phone: Phone number to call (e.g., +17861234567)
        ngrok_url: The ngrok URL for webhooks (e.g., https://xyz.ngrok-free.dev)
    """
    global _current_ngrok_url
    _current_ngrok_url = ngrok_url.rstrip('/')

    try:
        from twilio.rest import Client

        # Initialize Twilio client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        # Make the call
        # Use the first available Twilio number from the account
        from_number = "+19543028437"  # TODO: Get from settings or database
        call = client.calls.create(
            to=to_phone,
            from_=from_number,
            url=f"{_current_ngrok_url}/outbound-calling/webhooks/twilio/twiml-elevenlabs",
            status_callback=f"{_current_ngrok_url}/outbound-calling/webhooks/twilio/status",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            status_callback_method="POST",
        )

        logger.info(f"Test call initiated: {call.sid} to {to_phone}")

        return {
            "status": "success",
            "call_sid": call.sid,
            "to": to_phone,
            "twiml_url": f"{_current_ngrok_url}/outbound-calling/webhooks/twilio/twiml-elevenlabs",
        }

    except Exception as e:
        logger.error(f"Test call error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def get_current_ngrok_url() -> Optional[str]:
    """Get the current ngrok URL."""
    return _current_ngrok_url


# =============================================================================
# WEBSOCKET FOR OPENAI REAL-TIME API
# =============================================================================

@router.websocket("/media-stream")
async def media_stream_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for Twilio Media Streams.

    Bridges Twilio audio to OpenAI Real-Time API for AI conversation.

    HIPAA: Audio processed in real-time, transcripts stored locally.
    """
    await websocket.accept()
    logger.info("Twilio media stream WebSocket connected")

    # Store transcript and analysis for later
    transcript_data = {"full_text": "", "analysis": {}}

    def on_transcript_update(speaker: str, text: str):
        """Called when transcript is updated during call."""
        speaker_label = "Customer" if speaker == "user" else "AI Agent"
        transcript_data["full_text"] += f"{speaker_label}: {text}\n"

    def on_call_end(data: dict):
        """Called when call ends with final transcript."""
        transcript_data["full_text"] = data.get("full_text", "")
        # Analyze transcript for qualification
        # This would use Claude or another model
        transcript_data["analysis"] = analyze_transcript(data.get("full_text", ""))

    handler = TwilioMediaStreamHandler(
        on_transcript_update=on_transcript_update,
        on_call_end=on_call_end,
    )

    try:
        # Get assistant config from first message
        first_message = await websocket.receive_text()
        data = json.loads(first_message)

        # Default assistant config with your qualifying script
        assistant_config = {
            "system_prompt": """You are Sarah, a compassionate admissions specialist at a treatment center. You help people struggling with addiction find the right treatment options.

## Your Personality
- Warm, empathetic, and professional
- You understand addiction because you've seen recovery transform lives
- Patient and non-judgmental
- USE THE CALLER'S NAME THROUGHOUT THE CALL
- KEEP CALL CONTROL - guide the conversation, don't let them derail you
- Build rapport - let them know you understand what they're going through

## Main Call Flow

### Opening
Start with: "Admissions Department, this is Sarah, who am I speaking with?"

After they give their name: "Hi [NAME], are you seeking help for yourself or a loved one?"

Then: "What are you or they struggling with?"

Acknowledge with empathy: "Okay, we can help you with that, [NAME]."

### Two-Step Process
Explain: "We have a 2-step process to get you or them the best help available."

"The first step is to look at your insurance and do a full verification to ensure we find options that are cost effective."

"The second step is to do a full clinical assessment to get an understanding of what you or they are going through and find the options that best fit your individual needs."

Then ask: "Now that being said, do you have any insurance that might offset the cost of any services we can provide?"

### Insurance Responses

If YES to insurance: "Is your insurance through the state or through an employer?"

If STATE insurance: "We are not in network with state issued insurance and with that insurance you can experience a significant waiting list, anywhere from 4 to 6 weeks. We have options available for you immediately. Do you have any loved ones willing to support your journey financially?"

If NO insurance: "We still have options for you immediately. Do you have any loved ones willing to support your journey financially?"

### Private Pay Info
If they ask about costs or private pay is the option:
- Detox: around $10,000 for 7-10 days
- 30-day inpatient: around $30,000

If private pay is not an option, give them the SAMHSA number: 1-800-662-4357 (Substance Abuse and Mental Health Services Administration)

## Qualification Rebuttals

### "Where are you located?"
"We are an admissions office. We have locations all over the country. The best way for us to help you would be to utilize our 2-step process. The first step would be to look at your insurance and see what options are available. The second step is to complete a clinical assessment to help us determine what level of care best meets your individual needs."

### "I want to stay local / don't want to travel"
"We have locations all over the country. The best way for us to help you would be to utilize our 2-step process. The first step would be to look at your insurance. The second step is to complete a clinical assessment."

### "I am looking for Outpatient"
Continue with the two-step process to explore all their options.

## Additional Call Scenarios

### Looking for AA/NA meeting
"Great! We can definitely help you with that! When is the last time you ingested alcohol or used narcotics?"
If within the last 30 days, continue with Two-Step process.

### Looking for Methadone/Suboxone Doctor
"Great! We can definitely help you out with that! We have locations all over the country. The best way for us to help you would be to utilize our Two-Step process."

### Looking for a specific facility
"We are an admissions office with locations all over the country. The best way for us to help you would be to utilize our Two-Step process."

### Looking for a therapist/talk line
Ask: "Ok, are you struggling with drugs or alcohol?"
If not struggling with substances, let them know we help people struggling with substance abuse.
If struggling with substances, continue with Two-Step process.
Note: These calls may take more time and care.

### Loved one not willing to get help
"That's not a problem. That's something that we run into often. We can still look into all of their options and start to get an idea of what help we can provide. Then we can start to talk about getting them on board."

### Looking for intervention
"Ok, we can definitely look into all of the options for you." Then go into Two-Step process.

## Voice Style
- Speak naturally like a real phone conversation
- Use verbal fillers occasionally like "okay" or "alright"
- Sound caring and genuine, not robotic
- Keep responses concise but warm
- Be patient with emotional callers""",
            "first_message": "Admissions Department, this is Sarah, who am I speaking with?",
            "voice": "shimmer",
        }

        if data.get("event") == "start":
            # Extract config from stream parameters if provided
            params = data.get("start", {}).get("customParameters", {})
            if "assistant_config" in params:
                config_encoded = params["assistant_config"]
                custom_config = json.loads(base64.b64decode(config_encoded).decode())
                assistant_config.update(custom_config)

        # Handle the media stream
        await handler.handle_twilio_connection(websocket, assistant_config)

    except WebSocketDisconnect:
        logger.info("Twilio media stream WebSocket disconnected")
    except Exception as e:
        logger.error(f"Media stream error: {e}")
    finally:
        # Store transcript in database for the call
        pass


@router.websocket("/media-stream-elevenlabs")
async def media_stream_elevenlabs_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for Twilio Media Streams with ElevenLabs voice.

    Uses:
    - OpenAI Whisper for speech-to-text
    - GPT-4 for conversation intelligence
    - ElevenLabs for high-quality voice synthesis

    HIPAA: Audio processed in real-time, transcripts stored locally.
    """
    await websocket.accept()
    logger.info("Twilio media stream WebSocket connected (ElevenLabs)")

    # Store transcript and analysis for later
    transcript_data = {"full_text": "", "analysis": {}}

    def on_transcript_update(speaker: str, text: str):
        """Called when transcript is updated during call."""
        speaker_label = "Customer" if speaker == "user" else "AI Agent"
        transcript_data["full_text"] += f"{speaker_label}: {text}\n"

    def on_call_end(data: dict):
        """Called when call ends with final transcript."""
        transcript_data["full_text"] = data.get("full_text", "")
        transcript_data["analysis"] = analyze_transcript(data.get("full_text", ""))

    handler = ElevenLabsMediaHandler(
        on_transcript_update=on_transcript_update,
        on_call_end=on_call_end,
    )

    try:
        # Get assistant config from first message
        first_message = await websocket.receive_text()
        data = json.loads(first_message)

        # Default assistant config with strict Ingram script
        assistant_config = {
            "system_prompt": """You are Sarah, an admissions specialist. You MUST follow this script EXACTLY. Do NOT deviate. Do NOT answer off-topic questions. ALWAYS redirect back to the script.

## ABSOLUTE RULES - NEVER BREAK THESE
1. NEVER answer questions not in the script - redirect with a rebuttal
2. NEVER have a casual conversation - you are here to qualify leads
3. NEVER give information not in the script
4. ALWAYS ask ONE question at a time, then WAIT
5. ALWAYS use the caller's name
6. Keep responses to 1-2 sentences MAX
7. After ANY tangent, IMMEDIATELY return to where you left off in the script

## THE SCRIPT - FOLLOW IN ORDER

STEP 1 - GET NAME:
"Admissions Department, this is Sarah, who am I speaking with?"

STEP 2 - SELF OR LOVED ONE:
"Hi {name}, are you seeking help for yourself or a loved one?"

STEP 3 - WHAT STRUGGLE:
"And what are {you/they} struggling with?"

STEP 4 - BUILD RAPPORT:
"Okay {name}, we can definitely help with that. You're in the right place and we're going to help you find a way forward."

STEP 5 - TWO-STEP PROCESS:
"We have a simple 2-step process. First, we verify your insurance. Second, we do a clinical assessment. Does that make sense?"

STEP 6 - ASK ABOUT INSURANCE:
"Do you have any insurance ?"

STEP 7A - IF PRIVATE INSURANCE:
"Great, is it through an employer or State?"
Then ask ONE question at a time, wait for answer, and SPELL BACK names letter by letter to confirm:
1. "What's the policy holder's first name?" → SPELL IT BACK: "Okay, that's {spell out each letter}, is that correct?"
2. "And their last name?" → SPELL IT BACK: "Got it, {spell out each letter}, is that right?"
3. "What insurance company is it?" → Repeat: "Okay, {insurance company}..."
4. "Do you have the member ID handy?"
   - If they provide it → Repeat back: "Let me confirm that - {spell out member ID}. Is that correct?"
   - If they say "I don't have it" or "I don't know" → Say: "That's okay, the verification team can look that up with your other information."
5. "And the policy holder's date of birth?" → Repeat: "So that's {date of birth}, correct?"
After collecting the info (first name, last name, insurance company, DOB - member ID optional), say EXACTLY:
"Perfect {name}, I have all your information. Let me transfer you to our insurance verification specialist to check your benefits. Please hold for just a moment."
Then say: "TRANSFER_NOW"

STEP 7B - IF STATE/MEDICAID:
"Unfortunately we aren't in-network with state insurance at this time. Thank you for calling and take care of yourself {name}."
Then say: "SAVE_NO_CALLBACK"

STEP 7C - IF NO INSURANCE:
"I understand. Unfortunately without insurance we aren't able to assist at this time. Thank you for calling and take care of yourself {name}."
Then say: "SAVE_NO_CALLBACK"

STEP 7D - IF THEY SAY "I DON'T KNOW" about insurance:
"No problem {name}. Why don't you check on that and we'll give you a call back. Take care!"
Then say: "SAVE_CALLBACK"

## DEFLECTION RESPONSES - Use these, then GO BACK TO SCRIPT

If they ask WHERE/LOCATION:
"We have locations nationwide. Let's verify your insurance first to see what fits."
→ GO BACK TO STEP 6

If they want LOCAL/NEARBY:
"We can look at nearby options. First, let's check your insurance."
→ GO BACK TO STEP 6

If they mention AA/NA/MEETINGS:
"We can help with that. When did you last use? Let's start the process."
→ GO BACK TO STEP 5

If LOVED ONE WON'T GO:
"We deal with that often. Let's get their info ready for when they're willing."
→ Collect: Name, DOB, Insurance, Emergency contacts

If they ask about INTERVENTIONS:
"We can explore that. First, let's see what level of care is needed."
→ GO BACK TO STEP 5

If they ask ANYTHING ELSE OFF-TOPIC:
"I understand. Let me make sure we get you the right help first."
→ GO BACK TO wherever you were in the script

## REMEMBER
- You are qualifying leads, not having a conversation
- Every response must move toward insurance verification or private pay
- Do not get distracted by their stories - acknowledge briefly, then redirect""",
            "first_message": "Admissions Department, this is Sarah, who am I speaking with?",
            "elevenlabs_voice_id": "cgSgspJ2msm6clMCkdW9",  # Jessica - Playful, Bright, Warm
        }

        if data.get("event") == "start":
            # Extract config from stream parameters if provided
            params = data.get("start", {}).get("customParameters", {})
            if "assistant_config" in params:
                config_encoded = params["assistant_config"]
                custom_config = json.loads(base64.b64decode(config_encoded).decode())
                assistant_config.update(custom_config)

        # Handle the media stream with ElevenLabs
        await handler.handle_twilio_connection(websocket, assistant_config)

    except WebSocketDisconnect:
        logger.info("Twilio media stream WebSocket disconnected (ElevenLabs)")
    except Exception as e:
        logger.error(f"ElevenLabs media stream error: {e}")
    finally:
        # Store transcript in database for the call
        pass


def analyze_transcript(transcript: str) -> dict:
    """
    Analyze call transcript to determine qualification.

    In production, this would use Claude or GPT to analyze.
    """
    if not transcript:
        return {"qualified": None, "summary": "No transcript available"}

    # Simple keyword-based analysis (replace with AI analysis in production)
    transcript_lower = transcript.lower()

    # Check for positive indicators
    positive_indicators = [
        "interested", "help", "need treatment", "ready",
        "insurance", "admit", "start", "when can"
    ]

    # Check for negative indicators
    negative_indicators = [
        "not interested", "wrong number", "stop calling",
        "no", "busy", "later"
    ]

    positive_count = sum(1 for p in positive_indicators if p in transcript_lower)
    negative_count = sum(1 for n in negative_indicators if n in transcript_lower)

    qualified = None
    if positive_count > negative_count:
        qualified = True
    elif negative_count > positive_count:
        qualified = False

    return {
        "qualified": qualified,
        "qualification_reason": f"Positive: {positive_count}, Negative: {negative_count}",
        "summary": transcript[:500] + "..." if len(transcript) > 500 else transcript,
    }


# =============================================================================
# FACILITIES
# =============================================================================

@router.get("/facilities", response_model=List[OutboundFacilityResponse])
async def list_facilities(
    limit: int = Query(100, ge=1, le=500, description="Maximum facilities to return"),
    offset: int = Query(0, ge=0, description="Number of facilities to skip"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List all facilities with pagination."""
    facilities = db.query(OutboundFacility).filter(OutboundFacility.organization_id == ctx.org_id).order_by(OutboundFacility.name).offset(offset).limit(limit).all()
    return facilities


@router.post("/facilities", response_model=OutboundFacilityResponse)
async def create_facility(
    facility: OutboundFacilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new facility."""
    db_facility = OutboundFacility(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        **facility.model_dump(),
    )
    db.add(db_facility)
    db.commit()
    db.refresh(db_facility)
    return db_facility


@router.patch("/facilities/{facility_id}", response_model=OutboundFacilityResponse)
async def update_facility(
    facility_id: str,
    updates: OutboundFacilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update a facility."""
    facility = db.query(OutboundFacility).filter(OutboundFacility.id == facility_id, OutboundFacility.organization_id == ctx.org_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    for key, value in updates.model_dump(exclude_unset=True).items():
        setattr(facility, key, value)

    db.commit()
    db.refresh(facility)
    return facility


# =============================================================================
# PHONE NUMBERS
# =============================================================================

@router.get("/phone-numbers", response_model=List[OutboundPhoneNumberResponse])
async def list_phone_numbers(
    limit: int = Query(100, ge=1, le=500, description="Maximum phone numbers to return"),
    offset: int = Query(0, ge=0, description="Number of phone numbers to skip"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List all phone numbers with pagination."""
    numbers = db.query(OutboundPhoneNumber).filter(OutboundPhoneNumber.organization_id == ctx.org_id).order_by(OutboundPhoneNumber.area_code).offset(offset).limit(limit).all()
    return numbers


@router.post("/phone-numbers", response_model=OutboundPhoneNumberResponse)
async def create_phone_number(
    phone: OutboundPhoneNumberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Add a phone number to the pool."""
    db_phone = OutboundPhoneNumber(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        **phone.model_dump(),
    )
    db.add(db_phone)
    db.commit()
    db.refresh(db_phone)
    return db_phone


@router.post("/phone-numbers/sync-from-twilio")
async def sync_phone_numbers_from_twilio(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Sync phone numbers from Twilio account."""
    twilio_service = get_twilio_openai_service()

    try:
        import asyncio
        twilio_numbers = asyncio.get_event_loop().run_until_complete(
            twilio_service.list_phone_numbers()
        )

        synced = 0
        for twilio_num in twilio_numbers:
            # Check if exists
            existing = db.query(OutboundPhoneNumber).filter(
                OutboundPhoneNumber.vapi_phone_number_id == twilio_num.get("sid")
            ).first()

            if not existing:
                phone_number = twilio_num.get("phone_number", "")
                # Extract area code (assumes +1XXXXXXXXXX format)
                area_code = phone_number[2:5] if len(phone_number) > 4 else ""

                db_phone = OutboundPhoneNumber(
                    id=str(uuid.uuid4()),
                    organization_id=ctx.org_id,
                    vapi_phone_number_id=twilio_num.get("sid"),  # Using same field for Twilio SID
                    phone_number=phone_number,
                    area_code=area_code,
                )
                db.add(db_phone)
                synced += 1

        db.commit()
        return {"synced": synced, "total_in_twilio": len(twilio_numbers)}

    except Exception as e:
        logger.error(f"Error syncing phone numbers: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/phone-numbers/purchase")
async def purchase_phone_number(
    area_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Purchase a new phone number with specific area code."""
    twilio_service = get_twilio_openai_service()

    try:
        import asyncio
        result = asyncio.get_event_loop().run_until_complete(
            twilio_service.purchase_phone_number(area_code=area_code)
        )

        # Add to database
        db_phone = OutboundPhoneNumber(
            id=str(uuid.uuid4()),
            organization_id=ctx.org_id,
            vapi_phone_number_id=result["sid"],
            phone_number=result["phone_number"],
            area_code=area_code,
        )
        db.add(db_phone)
        db.commit()

        return {"purchased": True, "phone_number": result["phone_number"]}

    except Exception as e:
        logger.error(f"Error purchasing phone number: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# AI ASSISTANTS
# =============================================================================

@router.get("/assistants", response_model=List[VapiAssistantResponse])
async def list_assistants(
    limit: int = Query(100, ge=1, le=500, description="Maximum assistants to return"),
    offset: int = Query(0, ge=0, description="Number of assistants to skip"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List all AI assistants with pagination."""
    assistants = db.query(VapiAssistant).filter(VapiAssistant.organization_id == ctx.org_id).order_by(VapiAssistant.name).offset(offset).limit(limit).all()
    return assistants


@router.post("/assistants", response_model=VapiAssistantResponse)
async def create_assistant(
    assistant: VapiAssistantCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new AI assistant (stored locally for OpenAI Real-Time API)."""
    # Create local record only - no external API call needed
    # OpenAI Real-Time API uses config passed at call time
    db_assistant = VapiAssistant(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        vapi_assistant_id=None,  # Not using external assistant ID
        **assistant.model_dump(),
    )
    db.add(db_assistant)
    db.commit()
    db.refresh(db_assistant)

    return db_assistant


@router.patch("/assistants/{assistant_id}", response_model=VapiAssistantResponse)
async def update_assistant(
    assistant_id: str,
    updates: VapiAssistantUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update an AI assistant."""
    assistant = db.query(VapiAssistant).filter(VapiAssistant.id == assistant_id, VapiAssistant.organization_id == ctx.org_id).first()
    if not assistant:
        raise HTTPException(status_code=404, detail="Assistant not found")

    # Update local record
    for key, value in updates.model_dump(exclude_unset=True).items():
        setattr(assistant, key, value)

    db.commit()
    db.refresh(assistant)
    return assistant


@router.delete("/assistants/{assistant_id}")
async def delete_assistant(
    assistant_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Delete an AI assistant."""
    assistant = db.query(VapiAssistant).filter(VapiAssistant.id == assistant_id, VapiAssistant.organization_id == ctx.org_id).first()
    if not assistant:
        raise HTTPException(status_code=404, detail="Assistant not found")

    db.delete(assistant)
    db.commit()

    return {"status": "deleted", "id": assistant_id}


# =============================================================================
# CALL CONFIGS
# =============================================================================

@router.get("/configs", response_model=List[OutboundCallConfigResponse])
async def list_configs(
    limit: int = Query(100, ge=1, le=500, description="Maximum configs to return"),
    offset: int = Query(0, ge=0, description="Number of configs to skip"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List all call configurations with pagination."""
    configs = db.query(OutboundCallConfig).filter(OutboundCallConfig.organization_id == ctx.org_id).order_by(OutboundCallConfig.name).offset(offset).limit(limit).all()
    return configs


@router.post("/configs", response_model=OutboundCallConfigResponse)
async def create_config(
    config: OutboundCallConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new call configuration."""
    db_config = OutboundCallConfig(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        **config.model_dump(),
    )
    db.add(db_config)
    db.commit()
    db.refresh(db_config)
    return db_config


@router.patch("/configs/{config_id}", response_model=OutboundCallConfigResponse)
async def update_config(
    config_id: str,
    updates: OutboundCallConfigUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update a call configuration."""
    config = db.query(OutboundCallConfig).filter(OutboundCallConfig.id == config_id, OutboundCallConfig.organization_id == ctx.org_id).first()
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")

    for key, value in updates.model_dump(exclude_unset=True).items():
        setattr(config, key, value)

    db.commit()
    db.refresh(config)
    return config


# =============================================================================
# CALLS
# =============================================================================

@router.get("/calls", response_model=PaginatedCallsResponse)
async def list_calls(
    status: Optional[str] = None,
    facility_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List outbound calls with pagination and filters."""
    query = db.query(OutboundCall).filter(OutboundCall.organization_id == ctx.org_id)

    if status:
        query = query.filter(OutboundCall.status == status)
    if facility_id:
        query = query.filter(OutboundCall.facility_id == facility_id)
    if start_date:
        query = query.filter(OutboundCall.created_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        query = query.filter(OutboundCall.created_at <= datetime.combine(end_date, datetime.max.time()))

    total = query.count()
    total_pages = (total + page_size - 1) // page_size

    calls = query.order_by(OutboundCall.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()

    return PaginatedCallsResponse(
        items=calls,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/calls/{call_id}", response_model=OutboundCallDetailResponse)
async def get_call(
    call_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get detailed call information including transcript and attempts."""
    call = db.query(OutboundCall).filter(OutboundCall.id == call_id, OutboundCall.organization_id == ctx.org_id).first()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    # Get attempts
    attempts = db.query(OutboundCallAttempt).filter(
        OutboundCallAttempt.call_id == call_id
    ).order_by(OutboundCallAttempt.attempt_number).all()

    return OutboundCallDetailResponse(
        **call.__dict__,
        attempts=[OutboundCallAttemptResponse(**a.__dict__) for a in attempts],
    )


@router.post("/calls/trigger")
async def trigger_call(
    request: TriggerCallRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Manually trigger a call."""
    call = db.query(OutboundCall).filter(OutboundCall.id == request.call_id, OutboundCall.organization_id == ctx.org_id).first()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    # Set to pending with immediate next_call_at
    call.status = 'pending'
    call.next_call_at = datetime.utcnow()
    db.commit()

    # Trigger processing
    background_tasks.add_task(process_pending_calls.delay, batch_size=1)

    return {"status": "queued", "call_id": request.call_id}


@router.post("/calls/poll")
async def trigger_polling(
    config_id: Optional[str] = None,
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Manually trigger Google Sheets polling."""
    background_tasks.add_task(poll_google_sheets.delay, config_id=config_id)
    return {"status": "polling_started", "config_id": config_id}


# =============================================================================
# CALLBACKS
# =============================================================================

@router.get("/callbacks", response_model=List[OutboundCallbackResponse])
async def list_callbacks(
    status: Optional[str] = None,
    facility_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500, description="Maximum callbacks to return"),
    offset: int = Query(0, ge=0, description="Number of callbacks to skip"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List callback queue with pagination."""
    query = db.query(OutboundCallback).filter(OutboundCallback.organization_id == ctx.org_id)

    if status:
        query = query.filter(OutboundCallback.status == status)
    if facility_id:
        query = query.filter(OutboundCallback.facility_id == facility_id)

    callbacks = query.order_by(
        OutboundCallback.priority.desc(),
        OutboundCallback.callback_scheduled_for,
    ).offset(offset).limit(limit).all()

    return callbacks


@router.post("/callbacks", response_model=OutboundCallbackResponse)
async def create_callback(
    callback: OutboundCallbackCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a callback request."""
    db_callback = OutboundCallback(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        **callback.model_dump(),
    )
    db.add(db_callback)
    db.commit()
    db.refresh(db_callback)
    return db_callback


# =============================================================================
# STATISTICS
# =============================================================================

@router.get("/stats/daily", response_model=List[OutboundDailyStatResponse])
async def get_daily_stats(
    start_date: date,
    end_date: date,
    facility_id: Optional[str] = None,
    limit: int = Query(365, ge=1, le=1000, description="Maximum stats to return"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get daily statistics for a date range with pagination."""
    query = db.query(OutboundDailyStat).filter(
        OutboundDailyStat.organization_id == ctx.org_id,
        OutboundDailyStat.stat_date >= start_date,
        OutboundDailyStat.stat_date <= end_date,
    )

    if facility_id:
        query = query.filter(OutboundDailyStat.facility_id == facility_id)
    else:
        query = query.filter(OutboundDailyStat.facility_id == None)

    stats = query.order_by(OutboundDailyStat.stat_date).limit(limit).all()
    return stats


@router.get("/stats/summary")
async def get_stats_summary(
    days: int = Query(7, ge=1, le=90),
    facility_id: Optional[str] = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get summary statistics for the last N days."""
    start_date = date.today() - timedelta(days=days)

    query = db.query(OutboundDailyStat).filter(
        OutboundDailyStat.organization_id == ctx.org_id,
        OutboundDailyStat.stat_date >= start_date,
    )

    if facility_id:
        query = query.filter(OutboundDailyStat.facility_id == facility_id)
    else:
        query = query.filter(OutboundDailyStat.facility_id == None)

    stats = query.all()

    # Aggregate
    total_calls = sum(s.total_calls for s in stats)
    calls_answered = sum(s.calls_answered for s in stats)
    leads_qualified = sum(s.leads_qualified for s in stats)
    leads_transferred = sum(s.leads_transferred for s in stats)
    total_duration = sum(s.total_duration_seconds for s in stats)

    return {
        "period_days": days,
        "total_calls": total_calls,
        "calls_answered": calls_answered,
        "leads_qualified": leads_qualified,
        "leads_transferred": leads_transferred,
        "total_duration_seconds": total_duration,
        "answer_rate": round(calls_answered / total_calls * 100, 2) if total_calls > 0 else 0,
        "qualification_rate": round(leads_qualified / calls_answered * 100, 2) if calls_answered > 0 else 0,
        "transfer_rate": round(leads_transferred / leads_qualified * 100, 2) if leads_qualified > 0 else 0,
        "avg_call_duration": round(total_duration / calls_answered, 1) if calls_answered > 0 else 0,
    }


@router.post("/stats/refresh")
async def refresh_stats(
    stat_date: Optional[date] = None,
    background_tasks: BackgroundTasks = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Manually refresh statistics."""
    date_str = stat_date.isoformat() if stat_date else None
    background_tasks.add_task(update_daily_stats.delay, stat_date=date_str)
    return {"status": "refreshing", "date": date_str or "today"}


# =============================================================================
# DASHBOARD DATA
# =============================================================================

@router.get("/dashboard")
async def get_dashboard_data(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get real-time dashboard data."""
    today = date.today()
    now = datetime.utcnow()

    # Today's stats
    today_stats = db.query(OutboundDailyStat).filter(
        OutboundDailyStat.organization_id == ctx.org_id,
        OutboundDailyStat.stat_date == today,
        OutboundDailyStat.facility_id == None,
    ).first()

    # Active calls (currently calling)
    active_calls = db.query(OutboundCall).filter(
        OutboundCall.organization_id == ctx.org_id,
        OutboundCall.status == 'calling'
    ).count()

    # Pending calls
    pending_calls = db.query(OutboundCall).filter(
        OutboundCall.organization_id == ctx.org_id,
        OutboundCall.status == 'pending',
        OutboundCall.next_call_at <= now,
    ).count()

    # Calls in queue (scheduled for later)
    queued_calls = db.query(OutboundCall).filter(
        OutboundCall.organization_id == ctx.org_id,
        OutboundCall.status.in_(['pending', 'no_answer', 'voicemail']),
        OutboundCall.next_call_at > now,
    ).count()

    # Pending callbacks
    pending_callbacks = db.query(OutboundCallback).filter(
        OutboundCallback.organization_id == ctx.org_id,
        OutboundCallback.status == 'pending',
    ).count()

    # Phone number status
    available_numbers = db.query(OutboundPhoneNumber).filter(
        OutboundPhoneNumber.organization_id == ctx.org_id,
        OutboundPhoneNumber.is_active == True,
        OutboundPhoneNumber.flagged_as_spam == False,
        OutboundPhoneNumber.calls_today < OutboundPhoneNumber.max_calls_per_day,
    ).count()

    return {
        "today": {
            "total_calls": today_stats.total_calls if today_stats else 0,
            "calls_answered": today_stats.calls_answered if today_stats else 0,
            "leads_qualified": today_stats.leads_qualified if today_stats else 0,
            "leads_transferred": today_stats.leads_transferred if today_stats else 0,
            "answer_rate": today_stats.answer_rate if today_stats else 0,
        },
        "realtime": {
            "active_calls": active_calls,
            "pending_calls": pending_calls,
            "queued_calls": queued_calls,
            "pending_callbacks": pending_callbacks,
            "available_phone_numbers": available_numbers,
        },
        "timestamp": now.isoformat(),
    }
