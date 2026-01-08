"""
Auto-Dialer Service for the Transfer Dialer System.

Handles:
- Dialing leads from a queue
- Playing transfer message when answered (using ElevenLabs Elli voice)
- Routing answered calls to a Twilio Queue for live reps
- Pause/Resume functionality
- Rate limiting and retries
"""

import asyncio
import logging
import hashlib
import base64
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Callable
from collections import deque
import uuid

from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Dial

from app.core.config import settings
from app.models.auto_dialer_schemas import (
    DialerStatus,
    DialerState,
    DialerConfig,
    DialerLead,
    DialerCall,
    DialerAccount,
    CallOutcome,
    LeadStatus,
)

logger = logging.getLogger(__name__)

# ElevenLabs voice IDs
ELEVENLABS_VOICES = {
    "elli": "MF3mGyEYCl7XYWbV9V6O",  # Elli - young American female, soft
    "rachel": "21m00Tcm4TlvDq8ikWAM",  # Rachel - warm female
    "charlotte": "XB0fDUnXU5powFXDhCwa",  # Charlotte - British, seductive
    "bella": "EXAVITQu4vr4xnSDxMaL",  # Bella - warm American
}

# Cache for generated audio URLs
_audio_cache: Dict[str, str] = {}


class AutoDialerService:
    """
    Service that manages the auto-dialer system.

    Flow:
    1. Rep clicks "Start" in UI
    2. Dialer begins calling leads from queue
    3. When call is answered (human), play transfer message
    4. Enqueue caller into Twilio Queue
    5. Rep receives notification and can pick up from queue
    6. Rep clicks "Busy/Pause" to stop new outbound calls
    """

    def __init__(self):
        self._twilio_client: Optional[Client] = None
        self._state = DialerState()
        self._config = DialerConfig()
        self._lead_queue: deque[DialerLead] = deque()
        self._active_calls: Dict[str, DialerCall] = {}
        self._call_history: List[DialerCall] = []
        self._dialing_task: Optional[asyncio.Task] = None
        self._on_call_update: Optional[Callable] = None  # Callback for UI updates

        # DNC/Blocked list - phone numbers that should never be called
        self._blocked_numbers: Dict[str, str] = {}  # {phone: reason}

        # Scheduled retries - leads waiting for retry
        self._scheduled_leads: List[DialerLead] = []

        # Lead lookup for status updates
        self._lead_lookup: Dict[str, DialerLead] = {}  # {lead_id: lead}

        # Account management - for multi-account lead assignment
        self._accounts: Dict[str, DialerAccount] = {}  # {account_id: account}
        self._account_leads: Dict[str, List[DialerLead]] = {}  # {account_id: [leads]}

    def _get_twilio_client(self) -> Client:
        """Get or create Twilio client."""
        if self._twilio_client is None:
            self._twilio_client = Client(
                settings.TWILIO_ACCOUNT_SID,
                settings.TWILIO_AUTH_TOKEN
            )
        return self._twilio_client

    def _generate_elevenlabs_audio(self, text: str, voice_id: Optional[str] = None) -> Optional[bytes]:
        """
        Generate audio using ElevenLabs and return audio bytes.
        Uses the configured ELEVENLABS_VOICE_ID by default.
        """
        global _audio_cache

        # Use configured voice ID or the one passed in
        voice_id = voice_id or settings.ELEVENLABS_VOICE_ID

        # Create cache key
        cache_key = hashlib.md5(f"{voice_id}:{text}".encode()).hexdigest()
        if cache_key in _audio_cache:
            logger.info(f"Using cached audio for: {text[:30]}...")
            return _audio_cache[cache_key]

        try:
            from elevenlabs import ElevenLabs

            client = ElevenLabs(api_key=settings.ELEVENLABS_API_KEY)

            # Generate audio in ulaw format for Twilio
            audio_generator = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id="eleven_turbo_v2_5",
                output_format="ulaw_8000",  # Twilio-compatible format
            )

            # Collect audio bytes
            audio_bytes = b"".join(audio_generator)

            # Cache the result
            _audio_cache[cache_key] = audio_bytes
            logger.info(f"Generated ElevenLabs audio ({voice_id}): {text[:30]}... ({len(audio_bytes)} bytes)")

            return audio_bytes

        except Exception as e:
            logger.error(f"ElevenLabs audio generation failed: {e}")
            return None

    def get_cached_audio(self, text: str, voice_id: Optional[str] = None) -> Optional[bytes]:
        """Get or generate cached audio for a message."""
        voice_id = voice_id or settings.ELEVENLABS_VOICE_ID
        cache_key = hashlib.md5(f"{voice_id}:{text}".encode()).hexdigest()
        if cache_key in _audio_cache:
            return _audio_cache[cache_key]
        return self._generate_elevenlabs_audio(text, voice_id)

    # =========================================================================
    # State Management
    # =========================================================================

    def get_state(self) -> DialerState:
        """Get current dialer state."""
        self._state.queued_leads = len(self._lead_queue)
        self._state.active_calls = len(self._active_calls)
        return self._state

    def get_config(self) -> DialerConfig:
        """Get current dialer config."""
        return self._config

    def update_config(self, config: DialerConfig) -> DialerConfig:
        """Update dialer configuration."""
        self._config = config
        logger.info(f"Dialer config updated: {config.dict()}")
        return self._config

    # =========================================================================
    # Lead Queue Management
    # =========================================================================

    def add_leads(self, leads: List[DialerLead]) -> int:
        """Add leads to the dialing queue (excludes blocked numbers)."""
        added = 0
        for lead in leads:
            # Skip blocked/DNC numbers
            if lead.phone_number in self._blocked_numbers:
                logger.info(f"Skipping blocked number: {lead.phone_number}")
                continue

            if not lead.id:
                lead.id = str(uuid.uuid4())

            # Extract area code if not set
            if not lead.area_code and len(lead.phone_number) >= 5:
                # Handle +1XXXXXXXXXX format
                digits = lead.phone_number.replace("+", "").replace("-", "").replace(" ", "")
                if digits.startswith("1") and len(digits) == 11:
                    lead.area_code = digits[1:4]
                elif len(digits) == 10:
                    lead.area_code = digits[0:3]

            self._lead_queue.append(lead)
            self._lead_lookup[lead.id] = lead
            added += 1

        logger.info(f"Added {added} leads to queue. Total: {len(self._lead_queue)}")
        return added

    def get_queue(self) -> List[DialerLead]:
        """Get all leads in queue."""
        return list(self._lead_queue)

    def clear_queue(self) -> int:
        """Clear all leads from queue."""
        count = len(self._lead_queue)
        self._lead_queue.clear()
        logger.info(f"Cleared {count} leads from queue")
        return count

    def get_next_lead(self) -> Optional[DialerLead]:
        """Get next lead to dial, including scheduled retries that are ready."""
        now = datetime.utcnow()

        # First check scheduled retries that are ready
        ready_retries = []
        still_waiting = []
        for lead in self._scheduled_leads:
            if lead.next_retry_at and lead.next_retry_at <= now:
                ready_retries.append(lead)
            else:
                still_waiting.append(lead)

        self._scheduled_leads = still_waiting

        # Add ready retries back to front of queue
        for lead in ready_retries:
            lead.status = LeadStatus.PENDING
            self._lead_queue.appendleft(lead)
            logger.info(f"Lead {lead.phone_number} retry ready, added to queue")

        # Now get next lead from queue
        while self._lead_queue:
            lead = self._lead_queue.popleft()

            # Skip blocked numbers
            if lead.phone_number in self._blocked_numbers:
                logger.info(f"Skipping blocked number: {lead.phone_number}")
                continue

            if lead.status in [LeadStatus.PENDING, LeadStatus.SCHEDULED]:
                return lead
            # Skip already completed/blocked leads

        return None

    # =========================================================================
    # Dialer Control
    # =========================================================================

    async def start(self, config: Optional[DialerConfig] = None) -> DialerState:
        """Start the auto-dialer."""
        if config:
            self._config = config

        if self._state.status == DialerStatus.RUNNING:
            logger.warning("Dialer already running")
            return self._state

        self._state.status = DialerStatus.RUNNING
        self._state.is_paused = False
        self._state.started_at = datetime.utcnow()
        self._state.paused_at = None

        # Start the dialing loop
        self._dialing_task = asyncio.create_task(self._dialing_loop())

        logger.info("Auto-dialer started")
        return self._state

    async def stop(self) -> DialerState:
        """Stop the auto-dialer completely."""
        self._state.status = DialerStatus.STOPPED
        self._state.is_paused = False

        # Cancel dialing task
        if self._dialing_task:
            self._dialing_task.cancel()
            self._dialing_task = None

        logger.info("Auto-dialer stopped")
        return self._state

    def pause(self) -> DialerState:
        """Pause the dialer (stop making new calls)."""
        self._state.is_paused = True
        self._state.status = DialerStatus.PAUSED
        self._state.paused_at = datetime.utcnow()
        logger.info("Auto-dialer paused")
        return self._state

    def resume(self) -> DialerState:
        """Resume the dialer."""
        self._state.is_paused = False
        self._state.status = DialerStatus.RUNNING
        self._state.paused_at = None
        logger.info("Auto-dialer resumed")
        return self._state

    # =========================================================================
    # Dialing Logic
    # =========================================================================

    async def _dialing_loop(self):
        """Main loop that dials leads from the queue."""
        logger.info("Dialing loop started")

        while self._state.status != DialerStatus.STOPPED:
            try:
                # Check if paused
                if self._state.is_paused:
                    await asyncio.sleep(1)
                    continue

                # Check rate limit
                if len(self._active_calls) >= self._config.calls_per_minute:
                    await asyncio.sleep(1)
                    continue

                # Get next lead
                lead = self.get_next_lead()
                if not lead:
                    # No more leads, wait a bit
                    await asyncio.sleep(2)
                    continue

                # Place the call
                await self._place_call(lead)

                # Rate limit delay
                await asyncio.sleep(60 / self._config.calls_per_minute)

            except asyncio.CancelledError:
                logger.info("Dialing loop cancelled")
                break
            except Exception as e:
                logger.error(f"Error in dialing loop: {e}")
                await asyncio.sleep(5)

        logger.info("Dialing loop ended")

    def _get_transfer_number_for_lead(self, lead: DialerLead) -> str:
        """
        Get the transfer phone number for a lead based on account routing.

        Priority:
        1. Account's assigned_reps list (multiple reps with priority)
        2. Account's legacy transfer_phone field
        3. Global rep_phone_number from config
        4. Default fallback number

        For multiple reps: Uses round-robin among active reps at the same priority level.
        """
        # Check if lead has an account
        if lead.account_id and lead.account_id in self._accounts:
            account = self._accounts[lead.account_id]

            # Check for multiple assigned reps (new system)
            if account.assigned_reps:
                active_reps = [r for r in account.assigned_reps if r.is_active]
                if active_reps:
                    # Sort by priority (1 = highest priority)
                    active_reps.sort(key=lambda r: r.priority)

                    # Get the highest priority level
                    top_priority = active_reps[0].priority
                    top_reps = [r for r in active_reps if r.priority == top_priority]

                    # Round-robin among top priority reps
                    if len(top_reps) > 1:
                        # Use a simple counter for round-robin
                        if not hasattr(self, '_round_robin_counters'):
                            self._round_robin_counters = {}
                        counter = self._round_robin_counters.get(account.id, 0)
                        selected_rep = top_reps[counter % len(top_reps)]
                        self._round_robin_counters[account.id] = counter + 1
                    else:
                        selected_rep = top_reps[0]

                    logger.info(
                        f"Account routing: Lead {lead.phone_number} from '{account.name}' "
                        f"-> {selected_rep.rep_name} (priority {selected_rep.priority}) at {selected_rep.transfer_phone}"
                    )
                    return selected_rep.transfer_phone

            # Fallback to legacy single-rep field
            if account.transfer_phone:
                logger.info(
                    f"Account routing (legacy): Lead {lead.phone_number} from '{account.name}' "
                    f"-> {account.rep_name or 'rep'} at {account.transfer_phone}"
                )
                return account.transfer_phone

        # Fall back to global config
        if self._config.rep_phone_number:
            return self._config.rep_phone_number

        # Final fallback
        return "+17077550435"

    async def _place_call(self, lead: DialerLead) -> Optional[DialerCall]:
        """Place a single outbound call with Local Presence caller ID and account-based routing."""
        try:
            client = self._get_twilio_client()

            # Select from_number based on lead's area code (Local Presence)
            from_number = self._select_from_number(lead)

            # Create call record
            call_record = DialerCall(
                id=str(uuid.uuid4()),
                lead_id=lead.id,
                call_sid="",  # Will be set after Twilio call
                from_number=from_number,
                to_number=lead.phone_number,
                status=CallOutcome.DIALING,
            )

            # Determine transfer number - account-level takes priority over global config
            # This allows different facilities/accounts to route to different reps (e.g., James)
            rep_number = self._get_transfer_number_for_lead(lead)

            # Try to generate ElevenLabs audio, fallback to Polly if it fails
            ngrok_base = "https://jarod-overornamental-providencia.ngrok-free.dev"
            voice_id = settings.ELEVENLABS_VOICE_ID
            message_hash = hashlib.md5(f"{voice_id}:{self._config.transfer_message}".encode()).hexdigest()

            # Pre-generate the audio so it's cached
            audio_bytes = self._generate_elevenlabs_audio(self._config.transfer_message)

            if audio_bytes:
                # Use ElevenLabs audio via ngrok URL
                audio_url = f"{ngrok_base}/auto-dialer/audio/{message_hash}"
                # Play message to lead, then dial rep
                # answerOnBridge="true" = bridge connects the MOMENT rep picks up (no delay)
                # timeout="30" = ring rep's phone for 30 seconds before giving up
                twiml = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Play>{audio_url}</Play>
    <Dial callerId="{from_number}" answerOnBridge="true" timeout="30">
        <Number>{rep_number}</Number>
    </Dial>
</Response>'''
            else:
                # Fallback to Twilio Polly voice
                logger.warning("ElevenLabs unavailable, using Polly fallback")
                twiml = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">{self._config.transfer_message}</Say>
    <Dial callerId="{from_number}" answerOnBridge="true" timeout="30">
        <Number>{rep_number}</Number>
    </Dial>
</Response>'''

            # Place the call with inline TwiML
            call_params = {
                "to": lead.phone_number,
                "from_": from_number,
                "twiml": twiml,
                # Status callback so we know when call is answered (to auto-pause)
                "status_callback": f"{ngrok_base}/auto-dialer/webhook/status",
                "status_callback_event": ["initiated", "ringing", "answered", "completed"],
            }

            # Add AMD if enabled (async mode for fast pickup - detection happens in background)
            if self._config.use_amd:
                call_params["async_amd"] = "true"  # Don't block call while detecting
                call_params["async_amd_status_callback"] = f"{ngrok_base}/auto-dialer/webhook/amd"
                call_params["async_amd_status_callback_method"] = "POST"

            call = client.calls.create(**call_params)

            call_record.call_sid = call.sid
            self._active_calls[call.sid] = call_record

            # Update lead
            lead.status = LeadStatus.IN_PROGRESS
            lead.attempts += 1
            lead.last_attempt = datetime.utcnow()

            self._state.last_call_at = datetime.utcnow()

            logger.info(f"Placed call {call.sid} to {lead.phone_number}")
            return call_record

        except Exception as e:
            logger.error(f"Failed to place call to {lead.phone_number}: {e}")
            lead.status = LeadStatus.FAILED
            lead.last_outcome = CallOutcome.FAILED
            return None

    def _select_from_number(self, lead: DialerLead) -> str:
        """
        Select the best from_number for a lead based on HIPAA compliance first, then area code matching.

        Logic:
        1. ALWAYS use HIPAA-compliant number if configured (required for healthcare)
        2. Try exact area code match
        3. Fall back to same-state number if no exact match
        4. Fall back to default if no state match
        """
        # HIPAA Compliance: ALWAYS use the HIPAA-compliant number when configured
        # This is REQUIRED for healthcare/rehab calls
        if self._config.hipaa_compliant_number:
            logger.info(f"HIPAA Compliance: Using HIPAA number {self._config.hipaa_compliant_number}")
            return self._config.hipaa_compliant_number

        # Fallback to local presence only if no HIPAA number configured
        if not self._config.enable_local_presence:
            return self._config.default_from_number

        # Get lead's area code
        lead_area_code = lead.area_code
        if not lead_area_code and len(lead.phone_number) >= 5:
            digits = lead.phone_number.replace("+", "").replace("-", "").replace(" ", "")
            if digits.startswith("1") and len(digits) == 11:
                lead_area_code = digits[1:4]
            elif len(digits) == 10:
                lead_area_code = digits[0:3]

        if lead_area_code:
            # First check area_code_numbers mapping (exact match)
            if self._config.area_code_numbers and lead_area_code in self._config.area_code_numbers:
                matched_number = self._config.area_code_numbers[lead_area_code]
                logger.info(f"Local Presence: Matched area code {lead_area_code} -> {matched_number}")
                return matched_number

            # Check from_numbers pool for matching area code
            for number in self._config.from_numbers:
                num_digits = number.replace("+", "").replace("-", "").replace(" ", "")
                if num_digits.startswith("1") and len(num_digits) == 11:
                    num_area = num_digits[1:4]
                elif len(num_digits) == 10:
                    num_area = num_digits[0:3]
                else:
                    continue

                if num_area == lead_area_code:
                    logger.info(f"Local Presence: Matched area code {lead_area_code} from pool -> {number}")
                    return number

            # State-based fallback: If no exact area code match, try to match by state
            from area_code_to_state_mapping import AREA_CODE_TO_STATE
            lead_state = AREA_CODE_TO_STATE.get(lead_area_code)

            if lead_state:
                # Search for any number from the same state
                if self._config.area_code_numbers:
                    for area_code, phone_number in self._config.area_code_numbers.items():
                        number_state = AREA_CODE_TO_STATE.get(area_code)
                        if number_state == lead_state:
                            logger.info(f"Local Presence: State match for {lead_area_code} ({lead_state}) -> {phone_number} (area {area_code})")
                            return phone_number

                # Also check from_numbers pool for state match
                for number in self._config.from_numbers:
                    num_digits = number.replace("+", "").replace("-", "").replace(" ", "")
                    if num_digits.startswith("1") and len(num_digits) == 11:
                        num_area = num_digits[1:4]
                    elif len(num_digits) == 10:
                        num_area = num_digits[0:3]
                    else:
                        continue

                    number_state = AREA_CODE_TO_STATE.get(num_area)
                    if number_state == lead_state:
                        logger.info(f"Local Presence: State match for {lead_area_code} ({lead_state}) -> {number} (area {num_area})")
                        return number

        # Fall back to default
        logger.info(f"Local Presence: No match for area code {lead_area_code}, using default")
        return self._config.default_from_number

    # =========================================================================
    # Webhook Handlers (called by API routes)
    # =========================================================================

    def handle_call_answered(self, call_sid: str) -> VoiceResponse:
        """
        Handle when a call is answered (human detected).
        Returns TwiML to play message and enqueue.
        """
        response = VoiceResponse()

        # Play the transfer message
        response.say(
            self._config.transfer_message,
            voice="Polly.Joanna",
            language="en-US"
        )

        # Enqueue the call for a rep to pick up
        dial = Dial()
        dial.queue(
            self._config.queue_name,
            url=f"{settings.API_BASE_URL}/api/v1/auto-dialer/webhook/queue-wait"
        )
        response.append(dial)

        # Update call record
        if call_sid in self._active_calls:
            self._active_calls[call_sid].status = CallOutcome.ANSWERED
            self._state.transferred_today += 1

        logger.info(f"Call {call_sid} answered - playing message and enqueueing")
        return response

    def handle_amd_result(self, call_sid: str, amd_status: str, answered_by: str):
        """Handle AMD (Answering Machine Detection) result."""
        logger.info(f"AMD result for {call_sid}: status={amd_status}, answered_by={answered_by}")

        if call_sid not in self._active_calls:
            return

        call = self._active_calls[call_sid]
        call.amd_result = answered_by

        if answered_by == "machine_start" or answered_by == "machine_end_beep":
            # It's a voicemail - hang up
            call.status = CallOutcome.VOICEMAIL
            self._state.voicemails_today += 1

            try:
                client = self._get_twilio_client()
                client.calls(call_sid).update(status="completed")
                logger.info(f"Hung up on voicemail: {call_sid}")
            except Exception as e:
                logger.error(f"Failed to hang up voicemail call: {e}")

    def handle_call_status(self, call_sid: str, status: str, duration: Optional[int] = None):
        """Handle call status updates from Twilio with retry cadence and DNC logic."""
        logger.info(f"Call status update: {call_sid} -> {status}")

        if call_sid not in self._active_calls:
            return

        call = self._active_calls[call_sid]
        lead = self._lead_lookup.get(call.lead_id)

        if status == "in-progress":
            # Call was answered! Auto-pause the dialer so rep can take this call
            call.status = CallOutcome.ANSWERED
            call.transferred_at = datetime.utcnow()
            self._state.transferred_today += 1

            # AUTO-PAUSE: Stop making new calls while rep handles this one
            logger.info(f"Call {call_sid} answered - AUTO-PAUSING dialer for rep to handle")
            self.pause()

        elif status == "completed":
            call.status = CallOutcome.COMPLETED
            call.ended_at = datetime.utcnow()
            if duration:
                call.duration_seconds = duration

            # Check if this was a successful human contact (call > 30 seconds usually means conversation)
            if duration and duration >= 30 and self._config.auto_dnc_on_contact:
                # DNC: Mark lead as contacted, add to blocked list
                if lead:
                    lead.status = LeadStatus.CONTACTED
                    lead.blocked_at = datetime.utcnow()
                    lead.blocked_reason = "contacted"
                    self._blocked_numbers[lead.phone_number] = "contacted"
                    logger.info(f"DNC: Lead {lead.phone_number} marked as CONTACTED after {duration}s call")

            # Move to history
            self._call_history.append(call)
            del self._active_calls[call_sid]
            self._state.completed_today += 1

        elif status == "no-answer":
            call.status = CallOutcome.NO_ANSWER
            self._state.no_answers_today += 1

            # RETRY CADENCE: Schedule retry if under max attempts
            if lead:
                lead.last_outcome = CallOutcome.NO_ANSWER
                self._schedule_retry(lead)

            self._call_history.append(call)
            del self._active_calls[call_sid]
            logger.info(f"Call {call_sid} no-answer - scheduled for retry")

        elif status == "busy":
            call.status = CallOutcome.BUSY

            # RETRY CADENCE: Schedule retry for busy as well
            if lead:
                lead.last_outcome = CallOutcome.BUSY
                self._schedule_retry(lead)

            self._call_history.append(call)
            del self._active_calls[call_sid]
            logger.info(f"Call {call_sid} busy - scheduled for retry")

        elif status == "failed":
            call.status = CallOutcome.FAILED
            if lead:
                lead.last_outcome = CallOutcome.FAILED
                lead.status = LeadStatus.FAILED
            self._call_history.append(call)
            del self._active_calls[call_sid]
            logger.info(f"Call {call_sid} failed - not retrying")

    def get_queue_wait_twiml(self) -> VoiceResponse:
        """TwiML for caller waiting in queue."""
        response = VoiceResponse()
        response.say(
            "Thank you for holding. A representative will be with you shortly.",
            voice="Polly.Joanna"
        )
        response.play(self._config.queue_hold_music_url or "http://com.twilio.sounds.music.s3.amazonaws.com/MARKOVICHAMP-B4.mp3")
        return response

    # =========================================================================
    # Rep Actions
    # =========================================================================

    def dequeue_call(self) -> VoiceResponse:
        """
        TwiML for rep to dequeue and connect to a caller.
        Called when rep answers their phone/browser.
        """
        response = VoiceResponse()
        dial = Dial()
        dial.queue(self._config.queue_name)
        response.append(dial)
        return response

    # =========================================================================
    # Test/Manual Calls
    # =========================================================================

    async def make_test_call(
        self,
        to_phone: str,
        from_phone: Optional[str] = None,
        message: Optional[str] = None
    ) -> DialerCall:
        """Make a single test call."""
        lead = DialerLead(
            id=str(uuid.uuid4()),
            phone_number=to_phone,
            name="Test Call",
        )

        # Temporarily override config if needed
        original_message = self._config.transfer_message
        if message:
            self._config.transfer_message = message

        if from_phone:
            original_numbers = self._config.from_numbers
            self._config.from_numbers = [from_phone]

        try:
            call = await self._place_call(lead)
            return call
        finally:
            self._config.transfer_message = original_message
            if from_phone:
                self._config.from_numbers = original_numbers

    # =========================================================================
    # Stats & History
    # =========================================================================

    def get_recent_calls(self, limit: int = 50) -> List[DialerCall]:
        """Get recent call history."""
        return list(reversed(self._call_history[-limit:]))

    def get_stats(self) -> Dict[str, Any]:
        """Get dialer statistics."""
        return {
            "status": self._state.status.value,
            "is_paused": self._state.is_paused,
            "active_calls": len(self._active_calls),
            "queued_leads": len(self._lead_queue),
            "completed_today": self._state.completed_today,
            "transferred_today": self._state.transferred_today,
            "voicemails_today": self._state.voicemails_today,
            "no_answers_today": self._state.no_answers_today,
            "started_at": self._state.started_at.isoformat() if self._state.started_at else None,
            "last_call_at": self._state.last_call_at.isoformat() if self._state.last_call_at else None,
        }

    def reset_daily_stats(self):
        """Reset daily statistics (call at midnight)."""
        self._state.completed_today = 0
        self._state.transferred_today = 0
        self._state.voicemails_today = 0
        self._state.no_answers_today = 0
        logger.info("Daily stats reset")

    # =========================================================================
    # Retry Cadence Logic
    # =========================================================================

    def _schedule_retry(self, lead: DialerLead):
        """
        Schedule a lead for retry based on the cadence:
        Attempt 1: Initial call (just happened)
        Attempt 2: IMMEDIATE retry (call back right away)
        Attempt 3: +15 minutes
        Attempt 4: +1 hour
        Attempt 5: +4 hours
        Attempt 6: +1 day
        """
        # Check if max attempts reached
        if lead.attempts >= self._config.max_attempts:
            lead.status = LeadStatus.COMPLETED
            logger.info(f"Lead {lead.phone_number} reached max attempts ({lead.attempts}), marked complete")
            return

        # SPECIAL CASE: Attempt 2 is IMMEDIATE (0 minutes delay)
        if lead.attempts == 1:
            # First retry - call back immediately
            delay_minutes = 0
            lead.next_retry_at = datetime.utcnow()  # Call now
            lead.status = LeadStatus.PENDING  # Put back in queue immediately
            logger.info(
                f"Lead {lead.phone_number} scheduled for IMMEDIATE retry #{lead.attempts + 1} "
                f"(second call attempt)"
            )
        else:
            # Get retry delay based on attempt number (0-indexed into cadence list)
            # Subtract 1 because attempt 2 is now immediate, so attempts 3+ use the cadence
            retry_index = lead.attempts - 2  # Adjust for immediate second attempt
            if retry_index >= len(self._config.retry_cadence_minutes):
                # No more retries configured
                lead.status = LeadStatus.COMPLETED
                return

            delay_minutes = self._config.retry_cadence_minutes[retry_index]
            lead.next_retry_at = datetime.utcnow() + timedelta(minutes=delay_minutes)
            lead.status = LeadStatus.SCHEDULED
            logger.info(
                f"Lead {lead.phone_number} scheduled for retry #{lead.attempts + 1} "
                f"in {delay_minutes} minutes (at {lead.next_retry_at})"
            )

        # Add to scheduled list
        self._scheduled_leads.append(lead)

    def get_scheduled_leads(self) -> List[DialerLead]:
        """Get all leads scheduled for retry."""
        return list(self._scheduled_leads)

    # =========================================================================
    # DNC / Block Lead Functions
    # =========================================================================

    def block_lead(self, lead_id: str, reason: str = "manual") -> bool:
        """
        Block a lead - add to DNC list, never call again.

        Reasons: "contacted", "manual", "opt-out"
        """
        lead = self._lead_lookup.get(lead_id)
        if not lead:
            # Try to find in queue
            for q_lead in self._lead_queue:
                if q_lead.id == lead_id:
                    lead = q_lead
                    break

        if not lead:
            logger.warning(f"Lead {lead_id} not found for blocking")
            return False

        # Mark lead as blocked
        lead.status = LeadStatus.BLOCKED
        lead.blocked_at = datetime.utcnow()
        lead.blocked_reason = reason

        # Add to blocked numbers
        self._blocked_numbers[lead.phone_number] = reason

        # Remove from queue if present
        self._lead_queue = deque([l for l in self._lead_queue if l.id != lead_id])

        # Remove from scheduled retries
        self._scheduled_leads = [l for l in self._scheduled_leads if l.id != lead_id]

        logger.info(f"Blocked lead {lead.phone_number} (reason: {reason})")
        return True

    def unblock_lead(self, phone_number: str) -> bool:
        """Remove a phone number from the block/DNC list."""
        if phone_number in self._blocked_numbers:
            del self._blocked_numbers[phone_number]
            logger.info(f"Unblocked phone: {phone_number}")
            return True
        return False

    def get_blocked_numbers(self) -> Dict[str, str]:
        """Get all blocked phone numbers with their reasons."""
        return dict(self._blocked_numbers)

    def is_blocked(self, phone_number: str) -> bool:
        """Check if a phone number is blocked."""
        return phone_number in self._blocked_numbers

    # =========================================================================
    # Account Management Functions
    # =========================================================================

    def create_account(self, name: str, description: Optional[str] = None,
                       contact_email: Optional[str] = None, contact_phone: Optional[str] = None,
                       transfer_phone: Optional[str] = None, rep_name: Optional[str] = None,
                       rep_id: Optional[int] = None,
                       custom_data: Optional[Dict[str, Any]] = None) -> DialerAccount:
        """Create a new dialer account with optional rep-specific transfer phone."""
        account_id = str(uuid.uuid4())
        account = DialerAccount(
            id=account_id,
            name=name,
            description=description,
            contact_email=contact_email,
            contact_phone=contact_phone,
            transfer_phone=transfer_phone,
            rep_name=rep_name,
            rep_id=rep_id,
            custom_data=custom_data,
            lead_count=0,
        )
        self._accounts[account_id] = account
        self._account_leads[account_id] = []
        logger.info(f"Created account: {name} ({account_id}), rep: {rep_name} (ID: {rep_id}), transfer: {transfer_phone}")
        return account

    def get_account(self, account_id: str) -> Optional[DialerAccount]:
        """Get an account by ID."""
        return self._accounts.get(account_id)

    def get_all_accounts(self) -> List[DialerAccount]:
        """Get all accounts with updated lead counts."""
        accounts = []
        for account in self._accounts.values():
            # Update lead count
            account.lead_count = len(self._account_leads.get(account.id, []))
            accounts.append(account)
        return accounts

    def update_account(self, account_id: str, name: Optional[str] = None,
                       description: Optional[str] = None, is_active: Optional[bool] = None,
                       contact_email: Optional[str] = None, contact_phone: Optional[str] = None,
                       transfer_phone: Optional[str] = None, rep_name: Optional[str] = None,
                       rep_id: Optional[int] = None,
                       custom_data: Optional[Dict[str, Any]] = None) -> Optional[DialerAccount]:
        """Update an existing account including rep-specific transfer phone."""
        account = self._accounts.get(account_id)
        if not account:
            return None

        if name is not None:
            account.name = name
        if description is not None:
            account.description = description
        if is_active is not None:
            account.is_active = is_active
        if contact_email is not None:
            account.contact_email = contact_email
        if contact_phone is not None:
            account.contact_phone = contact_phone
        if transfer_phone is not None:
            account.transfer_phone = transfer_phone
        if rep_name is not None:
            account.rep_name = rep_name
        if rep_id is not None:
            account.rep_id = rep_id
        if custom_data is not None:
            account.custom_data = custom_data

        logger.info(f"Updated account: {account.name} ({account_id}), rep: {account.rep_name} (ID: {account.rep_id}), transfer: {account.transfer_phone}")
        return account

    # =========================================================================
    # Rep Assignment Functions (Many-to-Many)
    # =========================================================================

    def assign_rep_to_account(self, account_id: str, rep_id: int, rep_name: str,
                               transfer_phone: str, priority: int = 1) -> Optional[DialerAccount]:
        """
        Assign a rep to an account. Supports multiple reps per account.

        Args:
            account_id: The account to assign the rep to
            rep_id: Database user ID of the rep
            rep_name: Display name of the rep
            transfer_phone: Phone number to transfer calls to
            priority: 1 = primary, 2 = secondary, etc.

        Returns:
            Updated account or None if account not found
        """
        from app.models.auto_dialer_schemas import RepAssignment

        account = self._accounts.get(account_id)
        if not account:
            return None

        # Check if rep is already assigned
        existing = next((r for r in account.assigned_reps if r.rep_id == rep_id), None)
        if existing:
            # Update existing assignment
            existing.transfer_phone = transfer_phone
            existing.priority = priority
            existing.is_active = True
            logger.info(f"Updated rep {rep_name} assignment to account {account.name} (priority {priority})")
        else:
            # Add new assignment
            assignment = RepAssignment(
                rep_id=rep_id,
                rep_name=rep_name,
                transfer_phone=transfer_phone,
                priority=priority,
                is_active=True
            )
            account.assigned_reps.append(assignment)
            logger.info(f"Assigned rep {rep_name} to account {account.name} (priority {priority})")

        return account

    def remove_rep_from_account(self, account_id: str, rep_id: int) -> Optional[DialerAccount]:
        """Remove a rep from an account."""
        account = self._accounts.get(account_id)
        if not account:
            return None

        original_count = len(account.assigned_reps)
        account.assigned_reps = [r for r in account.assigned_reps if r.rep_id != rep_id]

        if len(account.assigned_reps) < original_count:
            logger.info(f"Removed rep {rep_id} from account {account.name}")

        return account

    def update_rep_assignment(self, account_id: str, rep_id: int,
                               transfer_phone: Optional[str] = None,
                               priority: Optional[int] = None,
                               is_active: Optional[bool] = None) -> Optional[DialerAccount]:
        """Update a rep's assignment to an account."""
        account = self._accounts.get(account_id)
        if not account:
            return None

        assignment = next((r for r in account.assigned_reps if r.rep_id == rep_id), None)
        if not assignment:
            return account

        if transfer_phone is not None:
            assignment.transfer_phone = transfer_phone
        if priority is not None:
            assignment.priority = priority
        if is_active is not None:
            assignment.is_active = is_active

        logger.info(f"Updated rep {assignment.rep_name} assignment on account {account.name}")
        return account

    def get_accounts_for_rep(self, rep_id: int) -> List[DialerAccount]:
        """Get all accounts assigned to a specific rep."""
        accounts = []
        for account in self._accounts.values():
            if any(r.rep_id == rep_id for r in account.assigned_reps):
                account.lead_count = len(self._account_leads.get(account.id, []))
                accounts.append(account)
        return accounts

    def delete_account(self, account_id: str) -> bool:
        """Delete an account and its leads."""
        if account_id not in self._accounts:
            return False

        # Remove leads from queue that belong to this account
        self._lead_queue = deque([
            l for l in self._lead_queue if l.account_id != account_id
        ])

        # Remove from scheduled leads
        self._scheduled_leads = [
            l for l in self._scheduled_leads if l.account_id != account_id
        ]

        # Remove from lead lookup
        for lead_id, lead in list(self._lead_lookup.items()):
            if lead.account_id == account_id:
                del self._lead_lookup[lead_id]

        # Remove account leads
        if account_id in self._account_leads:
            del self._account_leads[account_id]

        # Remove account
        account_name = self._accounts[account_id].name
        del self._accounts[account_id]

        logger.info(f"Deleted account: {account_name} ({account_id})")
        return True

    def add_leads_to_account(self, account_id: str, leads: List[DialerLead]) -> int:
        """Add leads to a specific account."""
        if account_id not in self._accounts:
            logger.warning(f"Account not found: {account_id}")
            return 0

        account = self._accounts[account_id]
        added = 0

        for lead in leads:
            # Skip blocked/DNC numbers
            if lead.phone_number in self._blocked_numbers:
                logger.info(f"Skipping blocked number: {lead.phone_number}")
                continue

            if not lead.id:
                lead.id = str(uuid.uuid4())

            # Set account info on lead
            lead.account_id = account_id
            lead.account_name = account.name

            # Extract area code if not set
            if not lead.area_code and len(lead.phone_number) >= 5:
                digits = lead.phone_number.replace("+", "").replace("-", "").replace(" ", "")
                if digits.startswith("1") and len(digits) == 11:
                    lead.area_code = digits[1:4]
                elif len(digits) == 10:
                    lead.area_code = digits[0:3]

            # Add to account leads list
            if account_id not in self._account_leads:
                self._account_leads[account_id] = []
            self._account_leads[account_id].append(lead)

            # Add to main queue if account is selected for dialing
            if self._should_dial_account(account_id):
                self._lead_queue.append(lead)
                self._lead_lookup[lead.id] = lead

            added += 1

        # Update account lead count
        account.lead_count = len(self._account_leads.get(account_id, []))

        logger.info(f"Added {added} leads to account {account.name}. Total: {account.lead_count}")
        return added

    def get_account_leads(self, account_id: str) -> List[DialerLead]:
        """Get all leads for a specific account."""
        return self._account_leads.get(account_id, [])

    def _should_dial_account(self, account_id: str) -> bool:
        """Check if an account should be dialed based on config."""
        if self._config.dial_all_accounts:
            return True
        return account_id in self._config.selected_account_ids

    def update_account_selection(self, dial_all: bool, selected_ids: List[str]):
        """
        Update which accounts to dial.
        This rebuilds the lead queue based on the new selection.
        """
        self._config.dial_all_accounts = dial_all
        self._config.selected_account_ids = selected_ids

        # Rebuild the lead queue based on new selection
        self._rebuild_queue_from_accounts()

        logger.info(f"Account selection updated. dial_all={dial_all}, selected={selected_ids}")

    def _rebuild_queue_from_accounts(self):
        """Rebuild the main lead queue from selected accounts."""
        # Clear current queue (but preserve active/scheduled)
        active_lead_ids = {call.lead_id for call in self._active_calls.values()}
        scheduled_lead_ids = {lead.id for lead in self._scheduled_leads}

        # Keep active and scheduled leads
        preserved_leads = [
            l for l in self._lead_queue
            if l.id in active_lead_ids or l.id in scheduled_lead_ids
        ]

        # Clear and rebuild
        self._lead_queue.clear()
        self._lead_lookup.clear()

        # Add back preserved leads
        for lead in preserved_leads:
            self._lead_queue.append(lead)
            self._lead_lookup[lead.id] = lead

        # Add leads from selected accounts
        for account_id, leads in self._account_leads.items():
            if self._should_dial_account(account_id):
                for lead in leads:
                    # Skip if already in queue, blocked, or completed
                    if lead.id in self._lead_lookup:
                        continue
                    if lead.phone_number in self._blocked_numbers:
                        continue
                    if lead.status in [LeadStatus.COMPLETED, LeadStatus.BLOCKED, LeadStatus.CONTACTED]:
                        continue

                    self._lead_queue.append(lead)
                    self._lead_lookup[lead.id] = lead

        logger.info(f"Queue rebuilt with {len(self._lead_queue)} leads from selected accounts")

    def get_account_stats(self) -> Dict[str, Any]:
        """Get statistics about accounts and their leads."""
        stats = {
            "total_accounts": len(self._accounts),
            "active_accounts": sum(1 for a in self._accounts.values() if a.is_active),
            "selected_accounts": len(self._config.selected_account_ids) if not self._config.dial_all_accounts else len(self._accounts),
            "dial_all_accounts": self._config.dial_all_accounts,
            "accounts": []
        }

        for account in self._accounts.values():
            leads = self._account_leads.get(account.id, [])
            stats["accounts"].append({
                "id": account.id,
                "name": account.name,
                "is_active": account.is_active,
                "is_selected": self._should_dial_account(account.id),
                "total_leads": len(leads),
                "pending_leads": sum(1 for l in leads if l.status == LeadStatus.PENDING),
                "completed_leads": sum(1 for l in leads if l.status in [LeadStatus.COMPLETED, LeadStatus.CONTACTED]),
                "blocked_leads": sum(1 for l in leads if l.status == LeadStatus.BLOCKED),
            })

        return stats


# Singleton instance
_auto_dialer_service: Optional[AutoDialerService] = None


def get_auto_dialer_service() -> AutoDialerService:
    """Get the singleton auto-dialer service."""
    global _auto_dialer_service
    if _auto_dialer_service is None:
        _auto_dialer_service = AutoDialerService()
    return _auto_dialer_service
