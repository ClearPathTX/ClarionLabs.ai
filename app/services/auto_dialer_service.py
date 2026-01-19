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
from contextlib import contextmanager
import sys
import uuid
import pytz

from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func, case, update

from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Dial

from app.core.config import settings
from app.models.auto_dialer_schemas import (
    DialerStatus,
    DialerState,
    DialerConfig,
    DialerLead,
    DialerCall,
    Facility,
    FacilityRepAssignment,
    CallOutcome,
    LeadStatus,
)
from app.models.sqlalchemy_models import PowerDialerLead, FacilityRepAssignmentDB, RepDialerSessionDB, RepActiveCallDB
from app.db.session import MarketingSessionLocal

# WebSocket manager for admin dashboard (set by admin_ws_api.py)
_admin_websocket_manager = None

def set_admin_websocket_manager(manager):
    """Set the WebSocket manager for broadcasting status updates."""
    global _admin_websocket_manager
    _admin_websocket_manager = manager

async def broadcast_rep_status(rep_id: int, event_type: str, data: dict):
    """Broadcast rep status update to admin dashboard."""
    if _admin_websocket_manager:
        try:
            await _admin_websocket_manager.broadcast({
                "type": event_type,
                "rep_id": rep_id,
                "timestamp": datetime.utcnow().isoformat(),
                "data": data
            })
        except Exception as e:
            logger.warning(f"Failed to broadcast rep status: {e}")


async def broadcast_call_transferred(
    rep_id: int,
    call_sid: str,
    lead_name: Optional[str],
    lead_phone: str,
    facility_name: Optional[str],
    lead_state: Optional[str] = None,
    form_responses: Optional[Dict[str, Any]] = None,
    transfer_to_number: Optional[str] = None,
    lead_id: str = None,
    campaign_name: Optional[str] = None,
    ad_name: Optional[str] = None,
    form_name: Optional[str] = None,
    attempts: int = 0,
    last_outcome: Optional[str] = None,
    agent_id: Optional[int] = None,
    agent_name: Optional[str] = None,
):
    """
    Broadcast call_transferred event when a lead answers and is being transferred.

    This provides real-time notification so the rep sees the lead info immediately
    instead of waiting for the next polling cycle.
    """
    try:
        # Import here to avoid circular imports
        from app.routes.admin_ws_api import broadcast_call_transferred_to_rep
        await broadcast_call_transferred_to_rep(
            rep_id=rep_id,
            call_sid=call_sid,
            lead_name=lead_name,
            lead_phone=lead_phone,
            facility_name=facility_name,
            lead_state=lead_state,
            form_responses=form_responses,
            transfer_to_number=transfer_to_number,
            lead_id=lead_id,
            campaign_name=campaign_name,
            ad_name=ad_name,
            form_name=form_name,
            attempts=attempts,
            last_outcome=last_outcome,
            agent_id=agent_id,
            agent_name=agent_name,
        )
        logger.info(f"Broadcasted call_transferred for {lead_phone} to rep {rep_id}")
    except Exception as e:
        logger.warning(f"Failed to broadcast call_transferred: {e}")


# ============================================================================
# TIMEZONE-BASED CALLING HOURS COMPLIANCE
# ============================================================================
# We call from Eastern Time (ET). To comply with TCPA and state regulations,
# we must ensure calls are placed during acceptable hours in the LEAD'S local time.
# Calling hours: 10:00 AM - 6:00 PM (18:00) local time
#
# Example: If it's 9:00 PM ET, Pacific leads (3 hours behind) would receive
# the call at 6:00 PM PT - the cutoff. So we block Pacific leads at 9:00 PM ET.

# Hours behind Eastern Time for each timezone
TIMEZONE_OFFSET_FROM_ET = {
    'ET': 0,   # Eastern Time (NY, FL, GA, etc.)
    'CT': -1,  # Central Time (TX, IL, WI, etc.)
    'MT': -2,  # Mountain Time (CO, AZ, UT, etc.)
    'PT': -3,  # Pacific Time (CA, WA, OR, NV)
    'AK': -4,  # Alaska Time
    'HI': -5,  # Hawaii Time
}

# Map state codes to timezone
STATE_TO_TIMEZONE = {
    # Eastern Time (ET)
    'CT': 'ET', 'DE': 'ET', 'DC': 'ET', 'FL': 'ET', 'GA': 'ET', 'IN': 'ET',
    'KY': 'ET', 'ME': 'ET', 'MD': 'ET', 'MA': 'ET', 'MI': 'ET', 'NH': 'ET',
    'NJ': 'ET', 'NY': 'ET', 'NC': 'ET', 'OH': 'ET', 'PA': 'ET', 'RI': 'ET',
    'SC': 'ET', 'VT': 'ET', 'VA': 'ET', 'WV': 'ET',

    # Central Time (CT)
    'AL': 'CT', 'AR': 'CT', 'IL': 'CT', 'IA': 'CT', 'KS': 'CT', 'LA': 'CT',
    'MN': 'CT', 'MS': 'CT', 'MO': 'CT', 'NE': 'CT', 'ND': 'CT', 'OK': 'CT',
    'SD': 'CT', 'TN': 'CT', 'TX': 'CT', 'WI': 'CT',

    # Mountain Time (MT)
    'AZ': 'MT', 'CO': 'MT', 'ID': 'MT', 'MT': 'MT', 'NM': 'MT', 'UT': 'MT',
    'WY': 'MT',

    # Pacific Time (PT)
    'CA': 'PT', 'NV': 'PT', 'OR': 'PT', 'WA': 'PT',

    # Alaska Time (AK)
    'AK': 'AK',

    # Hawaii Time (HI)
    'HI': 'HI',
}

# Calling hours in local time (24-hour format)
CALLING_HOURS_START = 10  # 10:00 AM local time
CALLING_HOURS_END = 18    # 6:00 PM local time (18:00)

# Eastern timezone for reference
EASTERN_TZ = pytz.timezone('America/New_York')


def get_current_eastern_hour() -> int:
    """Get the current hour in Eastern Time (handles DST automatically)."""
    now_et = datetime.now(EASTERN_TZ)
    return now_et.hour


def is_within_calling_hours(state: Optional[str], current_et_hour: Optional[int] = None) -> bool:
    """
    Check if a lead in the given state can be called based on their local time.

    Args:
        state: Two-letter state code (e.g., 'CA', 'FL')
        current_et_hour: Current hour in Eastern Time (0-23). If None, auto-detect.

    Returns:
        True if the lead can be called, False if outside calling hours
    """
    if current_et_hour is None:
        current_et_hour = get_current_eastern_hour()

    if not state:
        # If no state, assume Eastern Time (safe default)
        return CALLING_HOURS_START <= current_et_hour < CALLING_HOURS_END

    state = state.upper().strip()
    tz_name = STATE_TO_TIMEZONE.get(state, 'ET')  # Default to ET if unknown
    offset = TIMEZONE_OFFSET_FROM_ET.get(tz_name, 0)

    # Calculate lead's local hour
    local_hour = current_et_hour + offset

    # Handle day wraparound
    if local_hour < 0:
        local_hour += 24
    elif local_hour >= 24:
        local_hour -= 24

    return CALLING_HOURS_START <= local_hour < CALLING_HOURS_END


def get_calling_hours_info(state: Optional[str]) -> Dict[str, Any]:
    """
    Get detailed calling hours info for a state (for logging/debugging).

    Returns dict with: can_call, local_hour, timezone, et_hour, reason
    """
    et_hour = get_current_eastern_hour()

    if not state:
        can_call = CALLING_HOURS_START <= et_hour < CALLING_HOURS_END
        return {
            'can_call': can_call,
            'local_hour': et_hour,
            'timezone': 'ET (assumed)',
            'et_hour': et_hour,
            'reason': 'No state - assuming Eastern Time'
        }

    state = state.upper().strip()
    tz_name = STATE_TO_TIMEZONE.get(state, 'ET')
    offset = TIMEZONE_OFFSET_FROM_ET.get(tz_name, 0)
    local_hour = et_hour + offset

    if local_hour < 0:
        local_hour += 24
    elif local_hour >= 24:
        local_hour -= 24

    can_call = CALLING_HOURS_START <= local_hour < CALLING_HOURS_END

    reason = ''
    if not can_call:
        if local_hour < CALLING_HOURS_START:
            reason = f'Too early - {local_hour}:00 {tz_name} (before {CALLING_HOURS_START}:00 AM)'
        else:
            reason = f'Too late - {local_hour}:00 {tz_name} (after {CALLING_HOURS_END}:00 / 6 PM)'

    return {
        'can_call': can_call,
        'local_hour': local_hour,
        'timezone': tz_name,
        'et_hour': et_hour,
        'state': state,
        'reason': reason
    }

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

# Maximum call history size to prevent memory leaks
MAX_CALL_HISTORY_SIZE = 10000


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

    Per-Rep Sessions:
    When rep_id is provided, this service instance is scoped to that rep:
    - Only processes leads assigned to this rep (or unassigned from rep's facilities)
    - Maintains independent state from other reps' sessions
    - Syncs state to rep_dialer_sessions table for persistence
    """

    def __init__(self, rep_id: Optional[int] = None, rep_name: Optional[str] = None):
        # Per-rep session tracking
        self._rep_id = rep_id
        self._rep_name = rep_name
        self._session_db_id: Optional[int] = None  # ID in rep_dialer_sessions table

        self._twilio_client: Optional[Client] = None
        self._state = DialerState()
        self._config = DialerConfig()
        self._lead_queue: deque[DialerLead] = deque()
        self._active_calls: Dict[str, DialerCall] = {}
        self._call_history: List[DialerCall] = []
        self._dialing_task: Optional[asyncio.Task] = None
        self._on_call_update: Optional[Callable] = None  # Callback for UI updates

        # Database session for power_dialer_leads table
        self._db_session: Optional[Session] = None

        # DNC/Blocked list - phone numbers that should never be called
        self._blocked_numbers: Dict[str, str] = {}  # {phone: reason}

        # Pre-populate with rep phone numbers to prevent calling our own team
        # NOTE: During testing, we allow +12392706650 (test number to call) and +17029606350 (transfer target)
        test_numbers = ["+12392706650", "+17029606350"]

        if self._config.rep_phone_number and self._config.rep_phone_number not in test_numbers:
            self._blocked_numbers[self._config.rep_phone_number] = "rep_number"
            logger.info(f"Blocked rep number from being called: {self._config.rep_phone_number}")

        # Scheduled retries - leads waiting for retry
        self._scheduled_leads: List[DialerLead] = []

        # Background tasks that need to stay alive (prevent garbage collection)
        self._background_tasks: set = set()

        # Lead lookup for status updates
        self._lead_lookup: Dict[str, DialerLead] = {}  # {lead_id: lead}

        # Facility rep assignments (loaded from DB)
        self._facility_assignments: Dict[str, List[FacilityRepAssignment]] = {}  # {facility_name: [assignments]}

        # Agent-based concurrent calling tracking
        # Tracks active calls per agent (age bracket)
        self._agent_active_calls: Dict[int, List[str]] = {i: [] for i in range(1, 9)}  # {agent_id: [call_sids]}

        # Asyncio locks for thread-safe access to shared state
        self._active_calls_lock = asyncio.Lock()
        self._lead_lookup_lock = asyncio.Lock()
        self._round_robin_lock = asyncio.Lock()
        self._call_history_lock = asyncio.Lock()

        # Power Dialer restructuring: Age group selection and decision state
        self._selected_age_group: str = "all"
        self._pending_decision_lead_id: Optional[str] = None
        self._awaiting_decision: bool = False

        # Load facility rep assignments from database on initialization
        try:
            self._load_facility_assignments_from_db()
        except Exception as e:
            logger.warning(f"Could not load facility assignments from database on init (table may not exist yet): {e}")

        # Load blocked/DNC numbers from database on initialization
        # This ensures DNC list persists across server restarts
        try:
            self._load_blocked_numbers_from_db()
        except Exception as e:
            logger.warning(f"Could not load blocked numbers from database on init (table may not exist yet): {e}")

        # Load or create per-rep session from database (if rep_id provided)
        if self._rep_id:
            try:
                self._load_or_create_session_from_db()
            except Exception as e:
                logger.warning(f"Could not load/create rep session from database: {e}")

    # =========================================================================
    # Per-Rep Session Persistence
    # =========================================================================

    def _load_or_create_session_from_db(self):
        """Load existing session from DB or create new one for this rep."""
        if not self._rep_id:
            return

        with self._db_session_scope() as db:
            session = db.query(RepDialerSessionDB).filter(
                RepDialerSessionDB.rep_id == self._rep_id
            ).first()

            if session:
                # Restore state from database
                self._session_db_id = session.id
                self._state.status = DialerStatus(session.status) if session.status else DialerStatus.STOPPED
                self._state.rep_available = session.is_available
                self._state.started_at = session.started_at
                self._state.paused_at = session.paused_at
                if session.transfer_phone:
                    self._config.rep_phone_number = session.transfer_phone
                logger.info(f"Restored session for rep {self._rep_id}: status={session.status}, available={session.is_available}")
            else:
                # Create new session
                new_session = RepDialerSessionDB(
                    rep_id=self._rep_id,
                    rep_name=self._rep_name,
                    status='stopped',
                    is_available=False,
                )
                db.add(new_session)
                db.flush()
                self._session_db_id = new_session.id
                logger.info(f"Created new session for rep {self._rep_id}")

    def _sync_session_to_db(self):
        """Sync current session state to database."""
        if not self._rep_id:
            return

        try:
            with self._db_session_scope() as db:
                session = db.query(RepDialerSessionDB).filter(
                    RepDialerSessionDB.rep_id == self._rep_id
                ).first()

                if session:
                    session.status = self._state.status.value
                    session.is_available = self._state.rep_available
                    session.started_at = self._state.started_at
                    session.paused_at = self._state.paused_at
                    session.active_calls = len(self._active_calls)
                    session.last_call_at = datetime.utcnow() if self._active_calls else session.last_call_at
                    session.transfer_phone = self._config.rep_phone_number
                    session.rep_name = self._rep_name
                    session.updated_at = datetime.utcnow()
                    logger.debug(f"Synced session for rep {self._rep_id} to DB")
        except Exception as e:
            logger.error(f"Failed to sync session to DB: {e}")

    async def _broadcast_status_update(self, event_type: str = "rep_status_update"):
        """Broadcast status update to admin WebSocket clients."""
        if self._rep_id:
            await broadcast_rep_status(
                rep_id=self._rep_id,
                event_type=event_type,
                data=self.get_status_snapshot()
            )

    def get_status_snapshot(self) -> dict:
        """Get current status snapshot for dashboard."""
        return {
            "rep_id": self._rep_id,
            "rep_name": self._rep_name,
            "status": self._state.status.value,
            "is_available": self._state.rep_available,
            "is_paused": self._state.is_paused,
            "active_calls": len(self._active_calls),
            "started_at": self._state.started_at.isoformat() if self._state.started_at else None,
            "paused_at": self._state.paused_at.isoformat() if self._state.paused_at else None,
        }

    # =========================================================================
    # Age Group Selection and Decision State Management
    # =========================================================================

    def set_age_group_selection(self, age_group: str) -> None:
        """Set the selected age group for dialing."""
        from app.config.agent_cadences import VALID_AGE_GROUPS
        if age_group in VALID_AGE_GROUPS:
            self._selected_age_group = age_group
            logger.info(f"Rep {self._rep_id} selected age group: {age_group}")

    def get_age_group_selection(self) -> str:
        """Get the currently selected age group."""
        return self._selected_age_group

    def is_awaiting_decision(self) -> bool:
        """Check if waiting for claim/keep decision."""
        return self._awaiting_decision

    def get_pending_decision_lead_id(self) -> Optional[str]:
        """Get the lead ID pending decision."""
        return self._pending_decision_lead_id

    def set_awaiting_decision(self, lead_id: str) -> None:
        """Set that we're awaiting a decision for a lead."""
        self._pending_decision_lead_id = lead_id
        self._awaiting_decision = True
        logger.info(f"Rep {self._rep_id} awaiting decision for lead {lead_id}")

    def clear_pending_decision(self) -> None:
        """Clear the pending decision state and resume dialing."""
        self._pending_decision_lead_id = None
        self._awaiting_decision = False
        logger.info(f"Rep {self._rep_id} decision cleared, dialer can resume")

    def _get_twilio_client(self) -> Client:
        """Get or create Twilio client."""
        if self._twilio_client is None:
            self._twilio_client = Client(
                settings.TWILIO_ACCOUNT_SID,
                settings.TWILIO_AUTH_TOKEN
            )
        return self._twilio_client

    def _get_db_session(self) -> Session:
        """Get or create database session for power_dialer_leads table."""
        if self._db_session is None:
            self._db_session = MarketingSessionLocal()
        return self._db_session

    def _close_db_session(self):
        """Close the database session."""
        if self._db_session is not None:
            self._db_session.close()
            self._db_session = None

    @contextmanager
    def _db_session_scope(self):
        """
        Context manager for database sessions.
        Ensures proper cleanup and prevents connection pool exhaustion.

        Usage:
            with self._db_session_scope() as session:
                # do database operations
        """
        session = MarketingSessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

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

    def _append_to_call_history(self, call: DialerCall):
        """
        Append a call to history with size limiting to prevent memory leaks.
        Thread-safe operation using lock.
        """
        self._call_history.append(call)
        # Trim history if it exceeds max size
        if len(self._call_history) > MAX_CALL_HISTORY_SIZE:
            # Remove oldest entries (first 10% when limit exceeded)
            trim_count = MAX_CALL_HISTORY_SIZE // 10
            self._call_history = self._call_history[trim_count:]
            logger.info(f"Trimmed call history by {trim_count} entries to prevent memory leak")

    # =========================================================================
    # Age-Based Agent Configuration (Priority Dialing)
    # =========================================================================

    def _get_agent_id_for_age(self, age_hours: float) -> int:
        """
        Determine which agent (cadence configuration) based on lead age.

        Agent 1: Day 1 (0-24 hours) - Aggressive, 7 attempts
        Agent 2: Day 2 (24-48 hours) - Moderate, 3 attempts
        Agent 3: Day 3 (48-72 hours) - Moderate, 3 attempts
        Agents 4-7: Days 4-7 - Moderate, 3 attempts each
        Agent 8: Day 8+ (168+ hours) - Sparse, 2 attempts
        """
        if age_hours < 24:
            return 1  # Day 1: Fresh, aggressive
        elif age_hours < 48:
            return 2  # Day 2
        elif age_hours < 72:
            return 3  # Day 3
        elif age_hours < 96:
            return 4  # Day 4
        elif age_hours < 120:
            return 5  # Day 5
        elif age_hours < 144:
            return 6  # Day 6
        elif age_hours < 168:
            return 7  # Day 7
        else:
            return 8  # Day 8+ (stale)

    def _get_max_attempts_for_age(self, age_hours: float) -> int:
        """Get maximum attempts allowed based on lead age."""
        if age_hours < 24:
            return 7  # Day 1: Aggressive calling
        elif age_hours < 168:
            return 3  # Days 2-7: Moderate calling
        else:
            return 2  # Day 8+: Minimal calling

    def _get_retry_cadence_for_age(self, age_hours: float) -> List[int]:
        """
        Get retry cadence (in minutes) based on lead age.

        Returns list of delays for each subsequent attempt.
        Index 0 = delay after attempt 1, Index 1 = delay after attempt 2, etc.
        """
        if age_hours < 24:
            # Day 1: Aggressive - IMMEDIATE, +15min, +30min, +1hr, +4hr, +1day
            return [0, 15, 30, 60, 240, 1440]
        elif age_hours < 168:
            # Days 2-7: Moderate - 3hr, 4hr
            return [180, 240]
        else:
            # Day 8+: Sparse - Random 3-12 hours
            import random
            return [random.randint(180, 720)]

    def _get_retry_step_description(self, lead_age_hours: float, attempts: int) -> str:
        """
        Get human-readable description of current retry step.

        Examples:
        - "Attempt 1: Initial call"
        - "Attempt 2: IMMEDIATE callback"
        - "Attempt 3: +3 minutes"
        - "Attempt 4: +30 minutes"
        """
        if attempts == 0:
            return "Ready: Not yet called"
        elif attempts == 1 and lead_age_hours < 24:
            return "Next: IMMEDIATE callback (0 min)"
        else:
            # Get the retry cadence
            retry_cadence = self._get_retry_cadence_for_age(lead_age_hours)
            # Use max(0, ...) to prevent negative indexing if attempts is 0
            attempt_index = max(0, min(attempts - 1, len(retry_cadence) - 1))

            if attempt_index < len(retry_cadence):
                delay_minutes = retry_cadence[attempt_index]

                if delay_minutes == 0:
                    return f"Next: IMMEDIATE callback"
                elif delay_minutes < 60:
                    return f"Next: +{delay_minutes} minutes"
                elif delay_minutes < 1440:
                    hours = delay_minutes / 60
                    return f"Next: +{hours:.0f} hour{'s' if hours > 1 else ''}"
                else:
                    days = delay_minutes / 1440
                    return f"Next: +{days:.0f} day{'s' if days > 1 else ''}"
            else:
                return f"Exhausted: {attempts} attempts completed"

    # =========================================================================
    # Database Operations (power_dialer_leads table)
    # =========================================================================

    def _convert_db_lead_to_dialer_lead(self, db_lead: PowerDialerLead) -> DialerLead:
        """Convert database PowerDialerLead to DialerLead schema."""
        # Extract area code from phone number
        area_code = None
        if db_lead.phone_number:
            digits = db_lead.phone_number.replace("+", "").replace("-", "").replace(" ", "")
            if digits.startswith("1") and len(digits) == 11:
                area_code = digits[1:4]
            elif len(digits) == 10:
                area_code = digits[0:3]

        # Map database dialer_status to internal LeadStatus
        status_mapping = {
            'new': LeadStatus.PENDING,
            'queued': LeadStatus.PENDING,
            'calling': LeadStatus.IN_PROGRESS,
            'connected': LeadStatus.CONTACTED,
            'contacted': LeadStatus.CONTACTED,
            'do_not_call': LeadStatus.BLOCKED,
            'qualified': LeadStatus.CONTACTED,
            'not_interested': LeadStatus.CONTACTED,
            'invalid': LeadStatus.BLOCKED,
            'duplicate': LeadStatus.BLOCKED,
        }

        status = status_mapping.get(db_lead.dialer_status or 'new', LeadStatus.PENDING)

        # Calculate agent info
        lead_age_hours = 0
        if db_lead.created_at:
            lead_age_hours = (datetime.utcnow() - db_lead.created_at).total_seconds() / 3600

        agent_id = self._get_agent_id_for_age(lead_age_hours)
        agent_name = f"Agent {agent_id} - Day {agent_id}"
        retry_step = self._get_retry_step_description(lead_age_hours, db_lead.attempts or 0)

        return DialerLead(
            id=str(db_lead.id),
            phone_number=db_lead.phone_number,
            name=db_lead.full_name,
            area_code=area_code,
            state=db_lead.state,
            status=status,
            attempts=db_lead.attempts or 0,
            max_attempts=db_lead.max_attempts or 6,
            last_attempt=db_lead.last_call_at,
            next_retry_at=db_lead.next_retry_at,
            last_outcome=db_lead.last_outcome,
            blocked_at=db_lead.blocked_at,
            blocked_reason=db_lead.blocked_reason,
            account_name=db_lead.facility_name,
            facility_transfer_number=db_lead.facility_transfer_number,
            # Form responses for rep context
            form_responses=db_lead.form_responses,
            # Campaign attribution
            campaign_name=db_lead.campaign_name,
            ad_name=db_lead.ad_name,
            form_name=db_lead.form_name,
            # Agent tracking
            agent_id=agent_id,
            agent_name=agent_name,
            lead_age_hours=round(lead_age_hours, 1),
            retry_step=retry_step,
        )

    def _update_lead_status_in_db(self, lead_id: str, dialer_status: str) -> bool:
        """
        Update lead status in power_dialer_leads table.

        Args:
            lead_id: Database ID of the lead
            dialer_status: One of: new, queued, calling, connected, contacted,
                          do_not_call, qualified, not_interested, invalid, duplicate

        Returns:
            True if successful, False otherwise
        """
        try:
            db = self._get_db_session()

            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format: {lead_id}")
                return False

            db_lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int).first()

            if not db_lead:
                logger.warning(f"Lead {lead_id} not found in database")
                return False

            db_lead.dialer_status = dialer_status
            db_lead.updated_at = datetime.utcnow()

            db.commit()
            logger.info(f"Updated lead {lead_id} status to: {dialer_status}")
            return True

        except Exception as e:
            logger.error(f"Failed to update lead {lead_id} in database: {e}")
            try:
                self._db_session.rollback()
            except Exception:
                pass  # Session may not exist
            return False

    def _update_lead_in_db(
        self,
        lead_id: str,
        dialer_status: Optional[str] = None,
        outcome: Optional[str] = None,
        increment_attempts: bool = False,
        next_retry_at: Optional[datetime] = None,
        blocked: bool = False,
        blocked_reason: Optional[str] = None
    ) -> bool:
        """
        Comprehensive lead update in database with retry scheduling and tracking.

        Args:
            lead_id: Database ID of the lead
            dialer_status: New dialer status
            outcome: Call outcome (no-answer, busy, voicemail, answered, failed)
            increment_attempts: Whether to increment attempt counter
            next_retry_at: When to retry this lead (None = remove retry scheduling)
            blocked: Whether to mark as blocked
            blocked_reason: Reason for blocking (contacted, manual, opt-out)

        Returns:
            True if successful, False otherwise
        """
        try:
            db = self._get_db_session()

            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format: {lead_id}")
                return False

            db_lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int).first()

            if not db_lead:
                logger.warning(f"Lead {lead_id} not found in database")
                return False

            # Update status
            if dialer_status:
                db_lead.dialer_status = dialer_status

            # Update outcome
            if outcome:
                db_lead.last_outcome = outcome

            # Increment attempts
            if increment_attempts:
                db_lead.attempts = (db_lead.attempts or 0) + 1
                db_lead.last_call_at = datetime.utcnow()

            # Set retry schedule
            if next_retry_at is not None:
                db_lead.next_retry_at = next_retry_at
            elif next_retry_at is None and increment_attempts:
                # Clear retry if not explicitly set
                db_lead.next_retry_at = None

            # Mark as blocked
            if blocked:
                db_lead.blocked_at = datetime.utcnow()
                if blocked_reason:
                    db_lead.blocked_reason = blocked_reason

            db_lead.updated_at = datetime.utcnow()

            db.commit()

            log_parts = [f"Updated lead {lead_id}"]
            if dialer_status:
                log_parts.append(f"status={dialer_status}")
            if outcome:
                log_parts.append(f"outcome={outcome}")
            if increment_attempts:
                log_parts.append(f"attempts={db_lead.attempts}")
            if next_retry_at:
                log_parts.append(f"retry={next_retry_at.strftime('%H:%M:%S')}")

            logger.info(" ".join(log_parts))
            return True

        except Exception as e:
            logger.error(f"Failed to update lead {lead_id} in database: {e}")
            try:
                self._db_session.rollback()
            except Exception:
                pass  # Session may not exist
            return False

    def _claim_lead_atomically(self, lead_id: str) -> bool:
        """
        Atomically claim a lead for calling using optimistic locking.

        This prevents race conditions when multiple reps share the same facility.
        The lead is only claimed if its status is still 'new', 'retry', or 'queued'.
        If another rep already claimed it, this returns False.

        Args:
            lead_id: Database ID of the lead to claim

        Returns:
            True if successfully claimed, False if already claimed by another rep
        """
        try:
            db = self._get_db_session()

            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format for claim: {lead_id}")
                return False

            # Atomic UPDATE with WHERE clause - only succeeds if lead is still claimable
            # 'scheduled' is included for delayed retry calls (status was set to scheduled to prevent race condition)
            result = db.execute(
                update(PowerDialerLead)
                .where(
                    PowerDialerLead.id == lead_id_int,
                    PowerDialerLead.dialer_status.in_(['new', 'retry', 'queued', 'scheduled'])
                )
                .values(
                    dialer_status='calling',
                    updated_at=datetime.utcnow()
                )
            )
            db.commit()

            if result.rowcount == 1:
                logger.info(f"[CLAIM] Successfully claimed lead {lead_id} for calling")
                return True
            else:
                logger.info(f"[CLAIM] Lead {lead_id} already claimed by another rep (rowcount={result.rowcount})")
                return False

        except Exception as e:
            logger.error(f"[CLAIM] Failed to claim lead {lead_id}: {e}")
            try:
                self._db_session.rollback()
            except Exception:
                pass
            return False

    def get_next_leads_from_db(self, agent_id: int, count: int = 1) -> List[DialerLead]:
        """
        Get multiple leads for concurrent calling for a specific agent.

        Args:
            agent_id: The agent ID (1-8) to get leads for
            count: Number of leads to retrieve (for concurrent calling)

        Returns:
            List of DialerLead objects ready to be called by this agent
        """
        from app.config.agent_cadences import AGENT_CONFIGS, AGE_GROUP_CONFIGS

        leads = []
        agent_config = AGENT_CONFIGS.get(agent_id)
        if not agent_config:
            return leads

        try:
            db = self._get_db_session()
            now = datetime.utcnow()

            # Get age range for this agent
            age_min = agent_config["age_min_hours"]
            age_max = agent_config["age_max_hours"]
            max_attempts = agent_config["max_attempts"]

            # Debug: Log the age range being queried
            age_max_str = f"{age_max}h" if age_max != float('inf') else "∞"
            logger.info(f"[AGENT {agent_id}] Querying leads with age {age_min}h-{age_max_str}")

            # Calculate lead age in hours
            lead_age_hours = func.extract('epoch', now - PowerDialerLead.created_at) / 3600

            # Query leads for this specific agent's age bracket
            # Fetch extra leads to account for timezone/blocked filtering
            fetch_count = count * 10  # Fetch 10x to ensure we get enough after filtering

            # Build base filters
            # NOTE: 'queued' is EXCLUDED - once a lead is claimed by any agent,
            # it should not be grabbed by other agents
            base_filters = [
                # Must be callable status (new or retry only - NOT queued!)
                PowerDialerLead.dialer_status.in_(['new', 'retry']),

                # Must be in this agent's age range (lower bound)
                lead_age_hours >= age_min,

                # Must be ready to call
                # Special case: If attempts=0 (reset lead), ignore next_retry_at completely
                or_(
                    PowerDialerLead.attempts == 0,  # Reset leads are always ready
                    PowerDialerLead.next_retry_at.is_(None),
                    PowerDialerLead.next_retry_at <= now
                ),

                # Must not have exhausted attempts
                or_(
                    PowerDialerLead.attempts < max_attempts,
                    PowerDialerLead.attempts.is_(None)
                ),

                # Filter for leads still in dialer (not removed by rep)
                PowerDialerLead.keep_in_dialer == True,

                # ← REMOVED: blocked_at filter (dialer_status is source of truth)
                # Only filter by dialer_status (claimed/contacted leads excluded by status)
            ]

            # Age filter - upper bound (only if not infinite, for Agent 8)
            if age_max != float('inf'):
                base_filters.append(lead_age_hours < age_max)

            # Filter by selected age group if not 'all'
            if self._selected_age_group != 'all':
                age_group_config = AGE_GROUP_CONFIGS.get(self._selected_age_group)
                if age_group_config:
                    # Calculate time boundaries for the selected age group
                    group_age_min_hours = age_group_config["age_min_hours"]
                    group_age_max_hours = age_group_config["age_max_hours"]

                    # min_created = now - max_age (oldest allowed)
                    # max_created = now - min_age (newest allowed)
                    if group_age_max_hours != float('inf'):
                        min_created = now - timedelta(hours=group_age_max_hours)
                    else:
                        min_created = datetime.min
                    max_created = now - timedelta(hours=group_age_min_hours)

                    base_filters.append(PowerDialerLead.created_at >= min_created)
                    base_filters.append(PowerDialerLead.created_at < max_created)
                    logger.info(f"[AGENT {agent_id}] Filtering by age group '{self._selected_age_group}': created between {min_created} and {max_created}")

            # Per-rep filtering: Only get leads from rep's assigned facilities
            print(f"[DIALER] get_next_leads_from_db: rep_id={self._rep_id}", flush=True)
            if self._rep_id:
                # Get facilities assigned to this rep
                assigned_facilities = self.get_facilities_for_rep(self._rep_id)
                print(f"[DIALER] Rep {self._rep_id} assigned_facilities: {assigned_facilities}", flush=True)

                if assigned_facilities:
                    # Only dial leads from assigned facilities
                    base_filters.append(
                        PowerDialerLead.facility_name.in_(assigned_facilities)
                    )
                    logger.debug(f"Rep {self._rep_id} filtering leads from facilities: {assigned_facilities}")
                else:
                    # Rep has no facilities assigned - raise explicit error
                    logger.error(f"Rep {self._rep_id} has no facilities assigned - cannot dial")
                    raise ValueError(
                        f"Rep {self._rep_id} has no facilities assigned. "
                        "Please contact your administrator to assign facilities before dialing."
                    )

                # Also filter by lead assignment (assigned to this rep OR unassigned)
                base_filters.append(
                    or_(
                        PowerDialerLead.assigned_rep_id == self._rep_id,
                        PowerDialerLead.assigned_rep_id.is_(None)
                    )
                )

            # Use FOR UPDATE SKIP LOCKED to prevent race condition where
            # multiple agents grab the same leads simultaneously
            db_leads = db.query(PowerDialerLead).filter(
                and_(*base_filters)
            ).order_by(
                # Prioritize assigned leads over unassigned
                case(
                    (PowerDialerLead.assigned_rep_id == self._rep_id, 0) if self._rep_id else (PowerDialerLead.id > 0, 0),
                    else_=1
                ),
                # Then newest first within this agent's bracket
                PowerDialerLead.created_at.desc()
            ).with_for_update(skip_locked=True).limit(fetch_count).all()

            # Debug: Log leads found and their actual ages
            if db_leads:
                logger.info(f"[AGENT {agent_id}] Found {len(db_leads)} leads. First 3 ages:")
                for i, lead in enumerate(db_leads[:3]):
                    actual_age_h = (now - lead.created_at).total_seconds() / 3600
                    logger.info(f"  Lead {lead.id}: age={actual_age_h:.1f}h, status={lead.dialer_status}, phone={lead.phone_number[-4:]}")
            else:
                logger.info(f"[AGENT {agent_id}] Found 0 leads in age range {age_min}h-{age_max_str}")

            # ========== ATOMIC LEAD CLAIMING (CRITICAL) ==========
            # Immediately mark ALL fetched leads as 'queued' BEFORE processing
            # This prevents other agents from grabbing the same leads
            # because: 1) 'queued' is excluded from our status filter
            #          2) db.flush() makes changes visible to subsequent queries
            if db_leads:
                claimed_ids = [lead.id for lead in db_leads]
                db.query(PowerDialerLead).filter(
                    PowerDialerLead.id.in_(claimed_ids)
                ).update(
                    {"dialer_status": "queued", "updated_at": datetime.utcnow()},
                    synchronize_session=False
                )
                db.flush()  # CRITICAL: Make visible to other agents immediately
                logger.info(f"Agent {agent_id}: Claimed {len(claimed_ids)} leads (age range {age_min}-{age_max}h)")

            # Convert and validate each lead (with timezone compliance check)
            for db_lead in db_leads:
                # Stop if we have enough leads
                if len(leads) >= count:
                    break

                # Skip blocked numbers
                if db_lead.phone_number in self._blocked_numbers:
                    logger.info(f"Skipping blocked number: {db_lead.phone_number}")
                    self._update_lead_in_db(
                        str(db_lead.id),
                        dialer_status='do_not_call',
                        blocked=True,
                        blocked_reason='manual'
                    )
                    continue

                # ========== CALLING HOURS COMPLIANCE CHECK ==========
                # Check if lead is within calling hours based on their timezone
                calling_info = get_calling_hours_info(db_lead.state)
                if not calling_info['can_call']:
                    logger.debug(
                        f"[TIMEZONE] Agent {agent_id} skipping lead {db_lead.phone_number} - {calling_info['reason']} "
                        f"(state: {db_lead.state}, local time: {calling_info['local_hour']}:00 {calling_info['timezone']})"
                    )
                    # Don't change status - just skip for now, will be callable later
                    continue

                # Convert to DialerLead
                dialer_lead = self._convert_db_lead_to_dialer_lead(db_lead)

                # NOTE: Status already set to 'queued' atomically above (before processing)
                # No need to update again here

                leads.append(dialer_lead)
                logger.debug(f"Agent {agent_id} added lead {db_lead.phone_number} to batch")

            return leads

        except Exception as e:
            logger.error(f"Failed to get leads for agent {agent_id}: {e}")
            return []

    def get_next_lead_from_db(self) -> Optional[DialerLead]:
        """
        Get next lead with age-based priority queue (newest first).

        Priority: NEWEST LEADS FIRST (created_at DESC)
        - Fresh leads always get priority over older leads
        - Each lead follows its age-appropriate attempt cadence
        - Leads must be ready to call (next_retry_at <= NOW or NULL)

        Agent Assignment by Age:
        - Agent 1 (Day 1):  0-24 hours,   7 attempts max
        - Agent 2 (Day 2):  24-48 hours,  3 attempts max
        - Agent 3 (Day 3):  48-72 hours,  3 attempts max
        - Agents 4-7:       72-168 hours, 3 attempts max each
        - Agent 8 (Stale):  168+ hours,   2 attempts max

        Excludes:
        - Leads already contacted, blocked, or invalid
        - Leads that have exceeded max_attempts for their current age
        - Phone numbers in DNC/blocked list
        """
        try:
            db = self._get_db_session()
            now = datetime.utcnow()

            # Calculate lead age in hours for filtering
            lead_age_hours = func.extract('epoch', now - PowerDialerLead.created_at) / 3600

            # Build dynamic max_attempts based on age
            # Day 1: 7, Days 2-7: 3, Day 8+: 2
            max_attempts_for_age = case(
                (lead_age_hours < 24, 7),
                (lead_age_hours < 168, 3),
                else_=2
            )

            # Build filters for query
            # NOTE: 'queued' is EXCLUDED - once a lead is claimed, it should not be grabbed again
            filters = [
                # Must be callable status (new or retry only - NOT queued!)
                PowerDialerLead.dialer_status.in_(['new', 'retry']),

                # Must be ready to call (retry time passed or never called)
                # Special case: If attempts=0 (reset lead), ignore next_retry_at completely
                or_(
                    PowerDialerLead.attempts == 0,  # Reset leads are always ready
                    PowerDialerLead.next_retry_at.is_(None),
                    PowerDialerLead.next_retry_at <= now
                ),

                # Must not have exhausted attempts for current age bracket
                or_(
                    PowerDialerLead.attempts < max_attempts_for_age,
                    PowerDialerLead.attempts.is_(None)
                ),

                # ← REMOVED: blocked_at filter (dialer_status is source of truth)

                # Filter for leads still in dialer (not removed by rep)
                PowerDialerLead.keep_in_dialer == True
            ]

            # Per-rep filtering: Only get leads from rep's assigned facilities
            if self._rep_id:
                assigned_facilities = self.get_facilities_for_rep(self._rep_id)
                if assigned_facilities:
                    filters.append(PowerDialerLead.facility_name.in_(assigned_facilities))
                    filters.append(
                        or_(
                            PowerDialerLead.assigned_rep_id == self._rep_id,
                            PowerDialerLead.assigned_rep_id.is_(None)
                        )
                    )
                    logger.debug(f"Rep {self._rep_id} filtering leads from facilities: {assigned_facilities}")
                else:
                    # Rep has no facilities assigned - raise explicit error
                    logger.error(f"Rep {self._rep_id} has no facilities assigned - cannot dial")
                    raise ValueError(
                        f"Rep {self._rep_id} has no facilities assigned. "
                        "Please contact your administrator to assign facilities before dialing."
                    )

            # Query with priority: NEWEST FIRST
            # Use FOR UPDATE SKIP LOCKED to prevent race condition
            # Fetch a batch of leads to filter by calling hours (avoids infinite recursion)
            db_leads = db.query(PowerDialerLead).filter(
                and_(*filters)
            ).order_by(
                # PRIMARY SORT: Newest first (highest priority)
                PowerDialerLead.created_at.desc()
            ).with_for_update(skip_locked=True).limit(100).all()  # Fetch batch to filter by timezone

            if not db_leads:
                return None

            # Find first lead that passes all checks (blocked, timezone, attempts)
            db_lead = None
            for candidate in db_leads:
                # Check if phone number is blocked
                if candidate.phone_number in self._blocked_numbers:
                    logger.info(f"Skipping blocked number from DB: {candidate.phone_number}")
                    # Mark as do_not_call
                    self._update_lead_in_db(
                        str(candidate.id),
                        dialer_status='do_not_call',
                        blocked=True,
                        blocked_reason='manual'
                    )
                    continue

                # ========== CALLING HOURS COMPLIANCE CHECK ==========
                # Check if lead is within calling hours based on their timezone
                calling_info = get_calling_hours_info(candidate.state)
                if not calling_info['can_call']:
                    logger.debug(
                        f"[TIMEZONE] Skipping lead {candidate.phone_number} - {calling_info['reason']} "
                        f"(state: {candidate.state}, local time: {calling_info['local_hour']}:00 {calling_info['timezone']})"
                    )
                    # Don't change status - just skip for now, will be callable later
                    continue

                # This lead passes all checks
                db_lead = candidate
                break

            if not db_lead:
                # No leads available within calling hours
                logger.info("[TIMEZONE] No leads available within calling hours for any timezone")
                return None

            # ========== ATOMIC LEAD CLAIMING (CRITICAL) ==========
            # Immediately claim this lead BEFORE processing to prevent race conditions
            db.query(PowerDialerLead).filter(
                PowerDialerLead.id == db_lead.id
            ).update(
                {"dialer_status": "queued", "updated_at": datetime.utcnow()},
                synchronize_session=False
            )
            db.flush()  # CRITICAL: Make visible immediately

            # Calculate actual age for this lead
            lead_age_hours_actual = (now - db_lead.created_at).total_seconds() / 3600
            max_for_age = self._get_max_attempts_for_age(lead_age_hours_actual)
            agent_id = self._get_agent_id_for_age(lead_age_hours_actual)

            # Check if max attempts exceeded for current age
            if db_lead.attempts and db_lead.attempts >= max_for_age:
                logger.info(
                    f"Lead {db_lead.phone_number} exhausted for age bracket "
                    f"(age: {lead_age_hours_actual:.1f}h, attempts: {db_lead.attempts}/{max_for_age})"
                )
                # Mark as not_interested (gave up for now)
                self._update_lead_status_in_db(str(db_lead.id), 'not_interested')
                # Recursively get next lead
                return self.get_next_lead_from_db()

            # Convert to DialerLead
            dialer_lead = self._convert_db_lead_to_dialer_lead(db_lead)

            # NOTE: Status already set to 'queued' atomically above
            logger.info(
                f"Agent {agent_id} retrieved lead {db_lead.phone_number} "
                f"(age: {lead_age_hours_actual:.1f}h, "
                f"attempts: {db_lead.attempts or 0}/{max_for_age})"
            )
            return dialer_lead

        except Exception as e:
            logger.error(f"Failed to get next lead from database: {e}")
            return None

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
        """
        Get next lead to dial, using database-first approach.

        Priority:
        1. Try to get lead from database (power_dialer_leads table)
        2. Fall back to in-memory queue if database is empty
        3. Check scheduled retries (legacy in-memory)
        """
        # PRIORITY 1: Try database first
        db_lead = self.get_next_lead_from_db()
        if db_lead:
            # Store in lookup for status updates
            self._lead_lookup[db_lead.id] = db_lead
            return db_lead

        # PRIORITY 2: Fall back to in-memory queue (legacy mode)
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

    def _cleanup_stuck_leads(self) -> int:
        """
        Reset leads stuck in 'calling' status from a previous session.

        Leads can get stuck in 'calling' status if:
        - Server crashes mid-call
        - Docker container restarts
        - Network issues disconnect during call

        This resets any lead with 'calling' status older than 5 minutes to 'new',
        allowing them to be called again.

        Returns:
            Number of leads reset
        """
        try:
            db = self._get_db_session()
            now = datetime.utcnow()
            cutoff_time = now - timedelta(minutes=5)

            # Find leads stuck in 'calling' status for more than 5 minutes
            stuck_calling = db.query(PowerDialerLead).filter(
                and_(
                    PowerDialerLead.dialer_status == 'calling',
                    PowerDialerLead.updated_at < cutoff_time
                )
            ).all()

            # Also find 'scheduled' leads whose retry time has passed (in case async task was lost on restart)
            stuck_scheduled = db.query(PowerDialerLead).filter(
                and_(
                    PowerDialerLead.dialer_status == 'scheduled',
                    PowerDialerLead.next_retry_at <= now
                )
            ).all()

            # Find leads stuck in 'queued' status for more than 5 minutes
            # (queued but never claimed/called due to crash between queue and call)
            stuck_queued = db.query(PowerDialerLead).filter(
                and_(
                    PowerDialerLead.dialer_status == 'queued',
                    PowerDialerLead.updated_at < cutoff_time
                )
            ).all()

            stuck_leads = stuck_calling + stuck_scheduled + stuck_queued

            if not stuck_leads:
                logger.info("[STARTUP] No stuck leads found")
                return 0

            # Reset each stuck lead
            reset_count = 0
            for lead in stuck_leads:
                old_status = lead.dialer_status
                lead.dialer_status = 'new'
                lead.updated_at = now
                reset_count += 1
                logger.info(
                    f"[STARTUP] Reset stuck lead {lead.phone_number} "
                    f"(was '{old_status}' since {lead.updated_at}, attempts: {lead.attempts})"
                )

            db.commit()
            logger.info(f"[STARTUP] Reset {reset_count} stuck leads to 'new' status")
            return reset_count

        except Exception as e:
            logger.error(f"[STARTUP] Failed to cleanup stuck leads: {e}")
            try:
                self._db_session.rollback()
            except Exception:
                pass
            return 0

    async def start(self, config: Optional[DialerConfig] = None) -> DialerState:
        """Start the auto-dialer."""
        if config:
            self._config = config

        if self._state.status == DialerStatus.RUNNING:
            logger.warning("Dialer already running")
            return self._state

        # Reload facility assignments from database to get latest changes
        # This ensures that facilities assigned after the service was created are visible
        try:
            self._load_facility_assignments_from_db()
        except Exception as e:
            logger.warning(f"Could not reload facility assignments: {e}")

        # Check if rep has facilities assigned BEFORE starting
        if self._rep_id:
            assigned_facilities = self.get_facilities_for_rep(self._rep_id)
            if not assigned_facilities:
                error_msg = (
                    f"Cannot start dialer: Rep {self._rep_id} has no facilities assigned. "
                    "Please contact your administrator to assign facilities."
                )
                logger.error(error_msg)
                raise ValueError(error_msg)
            logger.info(f"Rep {self._rep_id} starting dialer with facilities: {assigned_facilities}")

        # Clean up any stuck leads from previous session BEFORE starting
        stuck_count = self._cleanup_stuck_leads()
        if stuck_count > 0:
            logger.info(f"[STARTUP] Recovered {stuck_count} stuck leads")

        self._state.status = DialerStatus.RUNNING
        self._state.is_paused = False
        self._state.started_at = datetime.utcnow()
        self._state.paused_at = None

        # Start the dialing loop
        self._dialing_task = asyncio.create_task(self._dialing_loop())

        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_started")

        logger.info(f"Auto-dialer started{f' for rep {self._rep_id}' if self._rep_id else ''}")
        return self._state

    async def stop(self) -> DialerState:
        """Stop the auto-dialer completely."""
        self._state.status = DialerStatus.STOPPED
        self._state.is_paused = False

        # Cancel dialing task
        if self._dialing_task:
            self._dialing_task.cancel()
            self._dialing_task = None

        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_stopped")

        logger.info(f"Auto-dialer stopped{f' for rep {self._rep_id}' if self._rep_id else ''}")
        return self._state

    async def pause(self) -> DialerState:
        """Pause the dialer (stop making new calls)."""
        self._state.is_paused = True
        self._state.status = DialerStatus.PAUSED
        self._state.paused_at = datetime.utcnow()

        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_paused")

        logger.info(f"Auto-dialer paused{f' for rep {self._rep_id}' if self._rep_id else ''}")
        return self._state

    async def resume(self) -> DialerState:
        """Resume the dialer."""
        self._state.is_paused = False
        self._state.status = DialerStatus.RUNNING
        self._state.paused_at = None

        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_resumed")

        logger.info(f"Auto-dialer resumed{f' for rep {self._rep_id}' if self._rep_id else ''}")
        return self._state

    async def set_rep_available(self, available: bool) -> DialerState:
        """
        Set whether this rep is available to take calls.

        When not available (available=False), the dialer will auto-pause
        (no new calls placed until available again).

        Args:
            available: True if rep is available, False otherwise
        """
        self._state.rep_available = available

        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_availability_changed")

        if available:
            logger.info(f"Rep {self._rep_id or 'unknown'} is now available - dialer will resume calling")
        else:
            logger.info(f"Rep {self._rep_id or 'unknown'} is now unavailable - dialer will pause new calls")
        return self._state

    # =========================================================================
    # Agent Call Tracking
    # =========================================================================

    def _remove_call_from_agent_tracking(self, call_sid: str):
        """Remove a call from agent-based concurrent call tracking."""
        for agent_id in range(1, 9):
            if call_sid in self._agent_active_calls.get(agent_id, []):
                self._agent_active_calls[agent_id].remove(call_sid)
                logger.debug(f"Agent {agent_id} now has {len(self._agent_active_calls[agent_id])} active calls")
                break

    # =========================================================================
    # Dialing Logic
    # =========================================================================

    async def _dialing_loop(self):
        """
        Main loop that dials leads with concurrent calling per agent.

        Each agent (age bracket 1-8) can make CONCURRENT_CALLS_PER_AGENT simultaneous calls.
        Priority: Agent 1 (newest leads) fills its slots first, then Agent 2, etc.

        Requirements:
        - At least one rep must be available (rep_available = True)
        - System is not paused
        - Each agent respects its concurrent call limit (no global limit)
        """
        from app.config.agent_cadences import CONCURRENT_CALLS_PER_AGENT

        print(f"[DIALER] ===== DIALING LOOP STARTED ({CONCURRENT_CALLS_PER_AGENT} calls per agent) =====")
        logger.info(f"Dialing loop started (up to {CONCURRENT_CALLS_PER_AGENT} concurrent calls per agent, 24 total)")

        while self._state.status != DialerStatus.STOPPED:
            print(f"[DIALER] Loop iteration - Status: {self._state.status.value}, Paused: {self._state.is_paused}, RepAvail: {self._state.rep_available}", flush=True)
            try:
                logger.info(f"=== DIALING LOOP ITERATION === Status: {self._state.status}, Paused: {self._state.is_paused}, Rep Available: {self._state.rep_available}")

                # Check if paused
                if self._state.is_paused:
                    print("[DIALER] Paused - waiting...", flush=True)
                    logger.info("Dialer is paused, waiting...")
                    await asyncio.sleep(1)
                    continue

                # Check if at least one rep is available
                if not self._state.rep_available:
                    print("[DIALER] No reps available - waiting...", flush=True)
                    logger.info("No reps available - pausing dialing until rep becomes available")
                    await asyncio.sleep(2)
                    continue

                # Check if awaiting claim/keep decision from rep
                if self._awaiting_decision:
                    print(f"[DIALER] Awaiting decision for lead {self._pending_decision_lead_id} - waiting...", flush=True)
                    logger.info(f"Awaiting claim/keep decision for lead {self._pending_decision_lead_id} - pausing dialing")
                    await asyncio.sleep(1)
                    continue

                # NEW: Global rep busy check - if ANY call is active, skip ALL agents (single call per rep)
                # FIX: Use lock to prevent race conditions with webhook cleanup
                async with self._active_calls_lock:
                    active_count = len(self._active_calls)
                    if active_count > 0:
                        call_sids = list(self._active_calls.keys())
                        print(f"[DIALER] Rep has {active_count} active call(s): {call_sids} - skipping dialing", flush=True)
                        logger.debug(f"Rep has {active_count} active call(s) - skipping dialing to enforce single call per rep")
                        await asyncio.sleep(2)
                        continue

                print("[DIALER] Starting agent loop...", flush=True)
                logger.info("Starting agent loop to place calls...")

                # Process agents in priority order (1 = highest priority / newest leads)
                for agent_id in range(1, 9):
                    # RE-CHECK: Single call per rep - stop if any call is now active
                    # This prevents race condition where loop processes all agents before first call is added to _active_calls
                    async with self._active_calls_lock:
                        if len(self._active_calls) > 0:
                            print(f"[DIALER] Call now active during agent loop - stopping to enforce single call per rep", flush=True)
                            logger.debug(f"Call became active during agent iteration - enforcing single call per rep")
                            break  # Exit agent loop immediately

                    # Check if this agent has available slots
                    active_for_agent = len(self._agent_active_calls.get(agent_id, []))
                    available_slots = CONCURRENT_CALLS_PER_AGENT - active_for_agent

                    logger.info(f"Agent {agent_id}: {active_for_agent}/{CONCURRENT_CALLS_PER_AGENT} active, {available_slots} slots available")

                    if available_slots <= 0:
                        # Agent is at capacity, try next agent
                        logger.debug(f"Agent {agent_id} at capacity, skipping")
                        continue

                    # Get leads for this agent to fill available slots
                    print(f"[DIALER] Agent {agent_id}: Getting {available_slots} leads from DB...", flush=True)
                    leads = self.get_next_leads_from_db(agent_id, count=available_slots)
                    print(f"[DIALER] Agent {agent_id}: Got {len(leads)} leads", flush=True)

                    logger.info(f"Agent {agent_id}: Retrieved {len(leads)} leads for {available_slots} slots")

                    if not leads:
                        # No leads for this agent, try next agent
                        logger.debug(f"Agent {agent_id} has no leads available")
                        continue

                    # Place calls concurrently for all leads
                    call_tasks = []
                    for lead in leads:
                        task = asyncio.create_task(self._place_call(lead))
                        call_tasks.append(task)

                    # Wait for all calls to be initiated (non-blocking)
                    if call_tasks:
                        results = await asyncio.gather(*call_tasks, return_exceptions=True)

                        # Log any exceptions
                        success_count = 0
                        for i, result in enumerate(results):
                            if isinstance(result, Exception):
                                print(f"[DIALER] Agent {agent_id} call {i+1} failed: {result}")
                                logger.error(f"Agent {agent_id} call {i+1} failed: {result}")
                            elif result is not None:
                                success_count += 1

                        print(f"[DIALER] Agent {agent_id}: Placed {success_count}/{len(call_tasks)} calls successfully")
                        logger.info(
                            f"Agent {agent_id}: Placed {success_count}/{len(call_tasks)} calls successfully "
                            f"({active_for_agent + success_count}/{CONCURRENT_CALLS_PER_AGENT} active)"
                        )

                        # CRITICAL: Break after placing calls to enforce single call per rep
                        # Don't continue to next agent if we just placed a call
                        if success_count > 0:
                            print(f"[DIALER] Placed {success_count} call(s) - stopping agent loop to enforce single call per rep", flush=True)
                            logger.debug(f"Placed {success_count} call(s) - breaking out of agent loop")
                            break

                # If no leads were found for any agent, wait before trying again
                if all(len(self._agent_active_calls.get(i, [])) == 0 for i in range(1, 9)):
                    await asyncio.sleep(2)
                else:
                    # Small delay to avoid tight loop
                    await asyncio.sleep(0.5)

            except asyncio.CancelledError:
                print("[DIALER] Loop cancelled", flush=True)
                logger.info("Dialing loop cancelled")
                break
            except Exception as e:
                print(f"[DIALER] ERROR in loop: {e}", flush=True)
                import traceback
                traceback.print_exc()
                logger.error(f"Error in dialing loop: {e}")
                await asyncio.sleep(5)

        logger.info("Dialing loop ended")

    def _get_transfer_number_for_lead(self, lead: DialerLead) -> str:
        """
        Get the transfer phone number for a lead.

        Priority order:
        1. Lead's facility_transfer_number (from power_dialer_leads table)
        2. Config rep_phone_number (global config)
        3. Default transfer number
        """
        # Priority 1: Facility-specific transfer number from the lead
        if hasattr(lead, 'facility_transfer_number') and lead.facility_transfer_number:
            transfer_num = lead.facility_transfer_number
            # Normalize to E.164 format (+1XXXXXXXXXX) for Twilio
            if not transfer_num.startswith('+'):
                # Strip any non-digit characters
                digits = ''.join(c for c in transfer_num if c.isdigit())
                if len(digits) == 10:
                    transfer_num = f"+1{digits}"
                elif len(digits) == 11 and digits.startswith('1'):
                    transfer_num = f"+{digits}"
                else:
                    transfer_num = f"+{digits}"
            import sys
            sys.stderr.write(f"[TRANSFER] Using facility transfer number: {transfer_num} for {lead.account_name or 'unknown facility'}\n")
            sys.stderr.flush()
            logger.info(f"[TRANSFER] Using facility transfer number: {transfer_num} for {lead.account_name}")
            return transfer_num

        # Priority 2: Use config rep_phone_number if set
        if self._config.rep_phone_number:
            return self._config.rep_phone_number

        # Priority 3: Default transfer number
        return "+18447079193"

    async def _place_call(self, lead: DialerLead) -> Optional[DialerCall]:
        """Place a single outbound call with Local Presence caller ID and account-based routing."""
        import sys
        sys.stderr.write(f"[PLACE_CALL] Starting call to {lead.phone_number}\n")
        sys.stderr.flush()
        try:
            # ATOMIC CLAIM: Prevent race condition when multiple reps share facilities
            # This atomically marks the lead as 'calling' - only one rep can succeed
            # Skip atomic claim for test calls (UUID lead IDs) - only claim real DB leads (integer IDs)
            is_test_call = not str(lead.id).isdigit()
            if not is_test_call and not self._claim_lead_atomically(lead.id):
                sys.stderr.write(f"[PLACE_CALL] Lead {lead.id} already claimed by another rep, skipping\n")
                sys.stderr.flush()
                logger.info(f"[PLACE_CALL] Lead {lead.id} ({lead.phone_number}) already claimed, skipping")
                return None
            if is_test_call:
                sys.stderr.write(f"[PLACE_CALL] Test call detected (UUID lead_id), skipping atomic claim\n")
                sys.stderr.flush()

            client = self._get_twilio_client()
            sys.stderr.write(f"[PLACE_CALL] Got Twilio client\n")
            sys.stderr.flush()

            # Calculate lead age and determine agent assignment
            if hasattr(lead, 'created_at') and lead.created_at:
                lead_age_hours = (datetime.utcnow() - lead.created_at).total_seconds() / 3600
                agent_id = self._get_agent_id_for_age(lead_age_hours)
                max_attempts = self._get_max_attempts_for_age(lead_age_hours)
                logger.info(
                    f"Agent {agent_id} calling lead {lead.phone_number} "
                    f"(age: {lead_age_hours:.1f}h, attempt {lead.attempts + 1}/{max_attempts})"
                )

            # Select from_number based on lead's area code (Local Presence)
            from_number = self._select_from_number(lead)

            # Check if this is a RETRY call with preserved transfer info
            # This avoids mutating global config (race condition fix)
            if hasattr(lead, '_retry_transfer_to') and lead._retry_transfer_to:
                rep_number = lead._retry_transfer_to
                rep_name = getattr(lead, '_retry_transfer_name', None)
                import sys
                sys.stderr.write(f"[PLACE_CALL] Using RETRY transfer_to: {rep_number} (preserved from previous call)\n")
                sys.stderr.flush()
                logger.info(f"[PLACE_CALL] Using retry transfer_to: {rep_number}")
            else:
                # Determine transfer number - account-level takes priority over global config
                # This allows different facilities/accounts to route to different reps (e.g., James)
                rep_number = self._get_transfer_number_for_lead(lead)
                rep_name = None

            import sys
            sys.stderr.write(f"[PLACE_CALL] Got rep_number: {rep_number}\n")
            sys.stderr.flush()

            # Get rep name and account info for display in UI
            account_name_for_call = lead.account_name if hasattr(lead, 'account_name') else None

            # Try to get rep name from account assignment (only if not already set from retry)
            if rep_name is None and lead.account_id and lead.account_id in self._accounts:
                account = self._accounts[lead.account_id]
                account_name_for_call = account.name

                if account.assigned_reps:
                    active_reps = [r for r in account.assigned_reps if r.is_active]
                    if active_reps:
                        active_reps.sort(key=lambda r: r.priority)
                        top_priority = active_reps[0].priority
                        top_reps = [r for r in active_reps if r.priority == top_priority]

                        if len(top_reps) > 1:
                            counter = self._round_robin_counters.get(account.id, 0)
                            selected_rep = top_reps[counter % len(top_reps)]
                        else:
                            selected_rep = top_reps[0]

                        rep_name = selected_rep.rep_name
                elif account.rep_name:
                    rep_name = account.rep_name

            # Create call record with transfer info
            import sys
            sys.stderr.write(f"[PLACE_CALL] Creating call record with transfer_to_number: {rep_number}\n")
            sys.stderr.flush()
            call_record = DialerCall(
                id=str(uuid.uuid4()),
                lead_id=lead.id,
                call_sid="",  # Will be set after Twilio call
                from_number=from_number,
                to_number=lead.phone_number,
                status=CallOutcome.DIALING,
                transfer_to_number=rep_number,
                transfer_to_name=rep_name,
                account_id=lead.account_id if hasattr(lead, 'account_id') else None,
                account_name=account_name_for_call,
                # Embed lead context for instant rep visibility
                lead_name=lead.name if hasattr(lead, 'name') else None,
                lead_state=lead.state if hasattr(lead, 'state') else None,
                form_responses=lead.form_responses if hasattr(lead, 'form_responses') else None,
                campaign_name=lead.campaign_name if hasattr(lead, 'campaign_name') else None,
                ad_name=lead.ad_name if hasattr(lead, 'ad_name') else None,
                form_name=lead.form_name if hasattr(lead, 'form_name') else None,
                # Agent tracking
                agent_id=lead.agent_id if hasattr(lead, 'agent_id') else None,
                agent_name=lead.agent_name if hasattr(lead, 'agent_name') else None,
                attempt_number=lead.attempts + 1 if hasattr(lead, 'attempts') else 1,
                retry_step=lead.retry_step if hasattr(lead, 'retry_step') else None,
            )
            sys.stderr.write(f"[PLACE_CALL] Call record created with ID: {call_record.id}, transfer_to_number: {call_record.transfer_to_number}\n")
            sys.stderr.flush()

            # Use webhook base URL for callbacks
            webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"

            # Pre-generate and cache ElevenLabs audio
            audio_bytes = self._generate_elevenlabs_audio(self._config.transfer_message)
            if audio_bytes:
                logger.info("Audio pre-generated and cached for transfer message")

            # Place the call with URL webhook (NOT inline TwiML)
            # Our app cancels at 15 seconds, Twilio timeout is fallback at 20 seconds
            call_params = {
                "to": lead.phone_number,
                "from_": from_number,
                "url": f"{webhook_base}/auto-dialer/webhook/answered",  # Webhook handles TwiML after answer
                "method": "POST",
                # Timeout: Twilio fallback at 20 seconds (our app cancels at 15s for retry logic)
                "timeout": 20,
                # Status callback so we know when call is answered/completed/no-answer
                "status_callback": f"{webhook_base}/auto-dialer/webhook/status",
                "status_callback_event": ["initiated", "ringing", "answered", "completed"],
                "status_callback_method": "POST",
                # AMD (Answering Machine Detection) - only transfer to rep if HUMAN answers
                # AnsweredBy values: human, machine_start, machine_end_beep, machine_end_silence, fax, unknown
                # Using "Enable" mode (faster) with 5-second timeout for quicker detection
                # Unknown results are treated as humans (see webhook_call_answered logic)
                "machine_detection": "Enable",
                "machine_detection_timeout": 5,  # Seconds to wait for AMD decision (3-60, default 30)
            }

            import sys
            sys.stderr.write(f"[PLACE_CALL] Webhook URLs configured:\n")
            sys.stderr.write(f"  - answered: {webhook_base}/auto-dialer/webhook/answered\n")
            sys.stderr.write(f"  - status: {webhook_base}/auto-dialer/webhook/status\n")
            sys.stderr.flush()
            logger.info(f"[PLACE_CALL] Webhook URLs configured:")
            logger.info(f"  - answered: {webhook_base}/auto-dialer/webhook/answered")
            logger.info(f"  - status: {webhook_base}/auto-dialer/webhook/status")
            logger.info(f"  - timeout: 20 seconds (app cancels at 15s for retry)")

            sys.stderr.write(f"[PLACE_CALL] Creating Twilio call with params: {call_params}\n")
            sys.stderr.flush()
            print(f"[PLACE_CALL] Creating Twilio call...")
            call = client.calls.create(**call_params)
            print(f"[PLACE_CALL] Twilio call created: {call.sid}")
            sys.stderr.write(f"[PLACE_CALL] Twilio call created: {call.sid}\n")
            sys.stderr.flush()

            # CRITICAL: Add to _active_calls IMMEDIATELY after getting SID (before any webhooks arrive)
            # This prevents race condition where webhook fires before call is in _active_calls
            # Use lock to prevent race condition with agent loop checking _active_calls
            call_record.call_sid = call.sid
            async with self._active_calls_lock:
                self._active_calls[call.sid] = call_record
                sys.stderr.write(f"[PLACE_CALL] ✅ Added {call.sid} to _active_calls (count: {len(self._active_calls)})\n")
                sys.stderr.flush()

            # Track this call for the agent (age bracket)
            if hasattr(lead, 'created_at') and lead.created_at:
                lead_age_hours = (datetime.utcnow() - lead.created_at).total_seconds() / 3600
                agent_id = self._get_agent_id_for_age(lead_age_hours)
                if agent_id not in self._agent_active_calls:
                    self._agent_active_calls[agent_id] = []
                self._agent_active_calls[agent_id].append(call.sid)
                logger.debug(f"Agent {agent_id} now has {len(self._agent_active_calls[agent_id])} active calls")

            # Update lead (in-memory)
            lead.status = LeadStatus.IN_PROGRESS
            lead.attempts += 1
            lead.last_attempt = datetime.utcnow()

            # Update database: increment attempts (status already set to 'calling' by atomic claim)
            self._update_lead_in_db(
                lead.id,
                increment_attempts=True
            )

            self._state.last_call_at = datetime.utcnow()

            # Schedule automatic cancellation after 15 seconds if not answered
            # (15 seconds to allow ringing, then hang up before voicemail)
            import sys
            sys.stderr.write(f"[TIMEOUT-SCHEDULE] Creating timeout task for {call.sid} to {lead.phone_number}\n")
            sys.stderr.flush()
            # Pass the ENTIRE lead object so retry can reuse it (fixes tracking issues)
            task = asyncio.create_task(self._cancel_call_if_not_answered(call.sid, 15, lead))
            # IMPORTANT: Store reference to prevent garbage collection and ensure proper cleanup
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            sys.stderr.write(f"[TIMEOUT-SCHEDULE] Task created and tracked: {task}\n")
            sys.stderr.flush()
            logger.info(f"[TIMEOUT] Scheduled 15-second timeout for call {call.sid}")

            logger.info(f"Placed call {call.sid} to {lead.phone_number} (attempt #{lead.attempts})")
            return call_record

        except Exception as e:
            print(f"[PLACE_CALL] EXCEPTION: {type(e).__name__}: {e}")
            logger.error(f"Failed to place call to {lead.phone_number}: {e}")
            lead.status = LeadStatus.FAILED
            lead.last_outcome = CallOutcome.FAILED

            # Update database: mark as failed, but can retry later
            self._update_lead_in_db(
                lead.id,
                dialer_status='new',
                outcome='failed'
            )

            return None

    async def _cancel_call_if_not_answered(self, call_sid: str, timeout_seconds: int, lead: DialerLead):
        """
        Cancel a call after timeout_seconds if it's still ringing (not answered).

        This prevents calls from going to voicemail. If the call rings for 15+ seconds,
        we cancel it and trigger retry logic for immediate callback.

        Args:
            call_sid: The Twilio call SID
            timeout_seconds: How long to wait before canceling
            lead: The ORIGINAL DialerLead object (preserved for retry)
        """
        import sys
        try:
            sys.stderr.write(f"[TIMEOUT-HANDLER] Starting {timeout_seconds}s countdown for call {call_sid} (lead: {lead.id})\n")
            sys.stderr.flush()
            logger.info(f"[TIMEOUT] Starting {timeout_seconds}s countdown for call {call_sid}")

            # Wait for timeout
            await asyncio.sleep(timeout_seconds)

            sys.stderr.write(f"[TIMEOUT-HANDLER] {timeout_seconds}s ELAPSED for {call_sid} - checking Twilio status\n")
            sys.stderr.flush()
            logger.info(f"[TIMEOUT] {timeout_seconds}s elapsed for call {call_sid} - checking status")

            # Check if call is still in our active calls
            call_record = self._active_calls.get(call_sid)
            if not call_record:
                sys.stderr.write(f"[TIMEOUT-HANDLER] Call {call_sid} already removed from active calls\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] Call {call_sid} already completed/removed from active calls")
                return

            # SAVE all context BEFORE canceling
            transfer_to_number = call_record.transfer_to_number
            transfer_to_name = call_record.transfer_to_name
            account_id = call_record.account_id
            account_name = call_record.account_name
            phone_number = call_record.to_number

            sys.stderr.write(f"[TIMEOUT-HANDLER] Saved context - transfer_to: {transfer_to_number}, account: {account_name}\n")
            sys.stderr.flush()

            # Check current status via Twilio API
            client = self._get_twilio_client()
            twilio_call = client.calls(call_sid).fetch()

            sys.stderr.write(f"[TIMEOUT-HANDLER] Twilio status: {twilio_call.status}\n")
            sys.stderr.flush()
            logger.info(f"[TIMEOUT] Twilio status for {call_sid}: {twilio_call.status}")

            # If still ringing or queued, cancel it to prevent voicemail
            if twilio_call.status in ['ringing', 'queued', 'initiated']:
                sys.stderr.write(f"[TIMEOUT-HANDLER] ✅ CANCELING call {call_sid} - still ringing\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] ✅ CANCELING call {call_sid} - still ringing after {timeout_seconds}s")

                # Cancel the call via Twilio
                client.calls(call_sid).update(status='canceled')
                sys.stderr.write(f"[TIMEOUT-HANDLER] Call canceled via Twilio API\n")
                sys.stderr.flush()

                # Clean up state manually (don't call handle_call_status - it schedules delayed retry)
                # FIX: Use lock to prevent race conditions
                async with self._active_calls_lock:
                    if call_sid in self._active_calls:
                        del self._active_calls[call_sid]
                        logger.info(f"Removed call {call_sid} from _active_calls (timeout)")
                self._remove_call_from_agent_tracking(call_sid)
                self._state.no_answers_today += 1

                sys.stderr.write(f"[TIMEOUT-HANDLER] Cleaned up call state\n")
                sys.stderr.flush()

                # IMMEDIATE RETRY: Only for first 2 attempts (call 1 and call 2)
                # After that, use scheduled retry to prevent runaway calling
                if lead.attempts >= 2:
                    # Get the retry delay from cadence
                    lead_age_hours = 0
                    if hasattr(lead, 'created_at') and lead.created_at:
                        lead_age_hours = (datetime.utcnow() - lead.created_at).total_seconds() / 3600
                    retry_cadence = self._get_retry_cadence_for_age(lead_age_hours)
                    # Use max(0, ...) to prevent negative indexing if attempts is 0
                    attempt_index = max(0, min(lead.attempts - 1, len(retry_cadence) - 1))
                    delay_minutes = retry_cadence[attempt_index]

                    sys.stderr.write(f"[TIMEOUT-HANDLER] ⏰ Attempt #{lead.attempts} - scheduling delayed retry in {delay_minutes} minutes\n")
                    sys.stderr.flush()
                    logger.info(f"[TIMEOUT] Attempt #{lead.attempts} - scheduling delayed retry in {delay_minutes} minutes")

                    # Store transfer info for the delayed retry
                    lead._retry_transfer_to = transfer_to_number
                    lead._retry_transfer_name = transfer_to_name
                    lead.status = LeadStatus.SCHEDULED
                    lead.last_outcome = CallOutcome.NO_ANSWER

                    # CRITICAL: Update database status to 'scheduled' so main loop ignores it
                    # The delayed retry task will handle calling this lead later
                    # Using 'scheduled' instead of 'new' prevents race condition where main loop picks it up
                    next_retry_time = datetime.utcnow() + timedelta(minutes=delay_minutes)
                    self._update_lead_in_db(
                        lead.id,
                        dialer_status='scheduled',
                        outcome='no_answer',
                        next_retry_at=next_retry_time
                    )
                    sys.stderr.write(f"[TIMEOUT-HANDLER] Set DB status to 'scheduled', next_retry_at={next_retry_time}\n")
                    sys.stderr.flush()

                    # Create async task to place call after delay (works for test calls too)
                    # IMPORTANT: Store reference to prevent garbage collection
                    task = asyncio.create_task(self._delayed_retry_call(lead, delay_minutes))
                    self._background_tasks.add(task)
                    task.add_done_callback(self._background_tasks.discard)
                    sys.stderr.write(f"[TIMEOUT-HANDLER] Created delayed retry task: {task}\n")
                    sys.stderr.flush()
                    return

                # IMMEDIATE RETRY: Reuse the SAME lead object to preserve tracking
                sys.stderr.write(f"[TIMEOUT-HANDLER] 🔁 IMMEDIATE RETRY (attempt #{lead.attempts + 1}) - Calling {phone_number} again NOW\n")
                sys.stderr.write(f"[TIMEOUT-HANDLER] Using SAME lead ID: {lead.id}, transfer_to: {transfer_to_number}\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] 🔁 IMMEDIATE RETRY for {phone_number} (lead: {lead.id})")

                # Update the lead object for retry - DON'T create a new one
                lead.status = LeadStatus.PENDING
                # Note: attempts was already incremented in _place_call, so this is attempt #2

                # IMMEDIATE RETRY: Place call directly without atomic claim
                # We already "own" this lead, so bypass _place_call() to avoid race with main loop
                # Keep DB status as 'calling' to prevent main loop from picking it up
                sys.stderr.write(f"[TIMEOUT-HANDLER] Placing DIRECT retry call (bypassing atomic claim)...\n")
                sys.stderr.flush()

                try:
                    # Get from number (local presence or default)
                    from_number = self._select_from_number(lead) if lead else self._config.default_from_number
                    sys.stderr.write(f"[TIMEOUT-HANDLER] Using from_number: {from_number}\n")
                    sys.stderr.flush()

                    # Create call record for retry (use DialerCall, same as _place_call)
                    retry_call_record = DialerCall(
                        id=str(uuid.uuid4()),
                        lead_id=lead.id,
                        call_sid="",  # Will be set after Twilio call
                        from_number=from_number,
                        to_number=phone_number,
                        status=CallOutcome.INITIATED,
                        transfer_to_number=transfer_to_number,
                        transfer_to_name=transfer_to_name,
                        account_name=lead.account_name if hasattr(lead, 'account_name') else transfer_to_name,
                        lead_name=lead.name if hasattr(lead, 'name') else None,
                    )

                    # Create Twilio call directly
                    twilio_retry = self._twilio_client.calls.create(
                        to=phone_number,
                        from_=from_number,
                        url=f"{self._config.webhook_base_url}/auto-dialer/webhook/answered",
                        method='POST',
                        timeout=20,
                        status_callback=f"{self._config.webhook_base_url}/auto-dialer/webhook/status",
                        status_callback_event=['initiated', 'ringing', 'answered', 'completed'],
                        status_callback_method='POST',
                        machine_detection='Enable',
                        machine_detection_timeout=5
                    )

                    # Update call record with Twilio SID
                    retry_call_record.call_sid = twilio_retry.sid
                    retry_call = retry_call_record

                    # Add to active calls
                    self._active_calls[twilio_retry.sid] = retry_call_record
                    self._lead_lookup[lead.id] = lead

                    # Increment attempts (in-memory)
                    lead.attempts += 1

                    # Update DB: set status to 'calling' and persist attempt count
                    self._update_lead_in_db(
                        lead.id,
                        dialer_status='calling',
                        increment_attempts=True
                    )

                    # Schedule timeout for this retry call
                    timeout_task = asyncio.create_task(
                        self._cancel_call_if_not_answered(twilio_retry.sid, 15, lead)
                    )
                    self._background_tasks.add(timeout_task)
                    timeout_task.add_done_callback(self._background_tasks.discard)

                    sys.stderr.write(f"[TIMEOUT-HANDLER] ✅ Direct retry call created: {twilio_retry.sid}\n")
                    sys.stderr.flush()
                    logger.info(f"[TIMEOUT] ✅ Retry call placed: {twilio_retry.sid} for lead {lead.id}")

                except Exception as retry_err:
                    sys.stderr.write(f"[TIMEOUT-HANDLER] ❌ Direct retry call FAILED: {retry_err}\n")
                    sys.stderr.flush()
                    logger.error(f"[TIMEOUT] Direct retry call failed: {retry_err}")
                    retry_call = None

            else:
                sys.stderr.write(f"[TIMEOUT-HANDLER] Status is {twilio_call.status} - no cancellation\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] Call {call_sid} status is {twilio_call.status} - no cancellation needed")

        except Exception as e:
            sys.stderr.write(f"[TIMEOUT-HANDLER] ❌ EXCEPTION: {e}\n")
            sys.stderr.flush()
            logger.error(f"[TIMEOUT] ERROR in timeout handler for {call_sid}: {e}", exc_info=True)

    async def _delayed_retry_call(self, lead: DialerLead, delay_minutes: int):
        """
        Place a retry call after a specified delay.
        This works for both test calls and regular dialer calls.
        """
        import sys
        try:
            delay_seconds = delay_minutes * 60
            sys.stderr.write(f"[DELAYED-RETRY] 🕐 START - Waiting {delay_minutes} minutes ({delay_seconds}s) before retry for {lead.phone_number}\n")
            sys.stderr.flush()
            logger.info(f"[DELAYED-RETRY] Waiting {delay_minutes} minutes before retry for {lead.phone_number}")

            # Log progress every 30 seconds so we know the task is alive
            elapsed = 0
            while elapsed < delay_seconds:
                wait_time = min(30, delay_seconds - elapsed)
                await asyncio.sleep(wait_time)
                elapsed += wait_time
                remaining = delay_seconds - elapsed
                if remaining > 0:
                    sys.stderr.write(f"[DELAYED-RETRY] ⏳ {elapsed}s elapsed, {remaining}s remaining for {lead.phone_number}\n")
                    sys.stderr.flush()

            sys.stderr.write(f"[DELAYED-RETRY] ⏰ Delay complete! Placing retry call to {lead.phone_number}\n")
            sys.stderr.flush()
            logger.info(f"[DELAYED-RETRY] Placing retry call to {lead.phone_number} (attempt #{lead.attempts + 1})")

            # Update status and place the call
            lead.status = LeadStatus.PENDING
            retry_call = await self._place_call(lead)

            if retry_call:
                sys.stderr.write(f"[DELAYED-RETRY] ✅ Retry call placed: {retry_call.call_sid}\n")
                sys.stderr.flush()
                logger.info(f"[DELAYED-RETRY] ✅ Retry call placed: {retry_call.call_sid}")
            else:
                sys.stderr.write(f"[DELAYED-RETRY] ❌ Retry call FAILED\n")
                sys.stderr.flush()
                logger.error(f"[DELAYED-RETRY] ❌ Retry call FAILED for {lead.phone_number}")
        except Exception as e:
            sys.stderr.write(f"[DELAYED-RETRY] ❌ EXCEPTION: {type(e).__name__}: {e}\n")
            sys.stderr.flush()
            logger.error(f"[DELAYED-RETRY] Exception: {e}", exc_info=True)

    def _select_from_number(self, lead: DialerLead) -> str:
        """
        Select the best from_number for a lead based on HIPAA compliance first, then area code matching.

        Logic:
        0. Check for test override (from test calls)
        1. ALWAYS use HIPAA-compliant number if configured (required for healthcare)
        2. Try exact area code match
        3. Fall back to same-state number if no exact match
        4. Fall back to default if no state match
        """
        # Check for test call override (avoids config mutation race condition)
        if hasattr(lead, '_test_from_phone') and lead._test_from_phone:
            logger.info(f"Test call: Using override from_phone {lead._test_from_phone}")
            return lead._test_from_phone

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
        Returns TwiML to play message and dial rep.
        """
        import sys
        sys.stderr.write(f"[ANSWERED] handle_call_answered called for {call_sid}\n")
        sys.stderr.flush()
        response = VoiceResponse()

        # Get the call record to find which rep to transfer to
        call_record = self._active_calls.get(call_sid)
        if not call_record:
            sys.stderr.write(f"[ANSWERED] Call {call_sid} NOT in active calls - checking call_history\n")
            sys.stderr.flush()

            # RACE CONDITION FIX: Check if call was moved to history (status webhook arrived first)
            for hist_call in reversed(self._call_history[-20:]):  # Check recent history
                if hist_call.call_sid == call_sid:
                    call_record = hist_call
                    sys.stderr.write(f"[ANSWERED] Found call {call_sid} in call_history!\n")
                    sys.stderr.flush()
                    break

            if not call_record:
                logger.warning(f"Call {call_sid} not found in active calls or history")
                response.say("We're sorry, there was an error connecting your call.")
                return response

        # Mark as answered so handle_call_status doesn't remove it prematurely
        call_record.status = CallOutcome.ANSWERED

        sys.stderr.write(f"[ANSWERED] Call {call_sid} found, transfer_to: {call_record.transfer_to_number}\n")
        sys.stderr.flush()

        # Get rep number from call record
        rep_number = call_record.transfer_to_number or self._config.rep_phone_number

        # Get from_number for caller ID
        lead = self._lead_lookup.get(call_record.lead_id)
        from_number = self._select_from_number(lead) if lead else self._config.default_from_number

        # Build dynamic transfer message based on facility name
        # Check lead first, then fall back to call_record.account_name
        facility_name = None
        if lead and hasattr(lead, 'account_name') and lead.account_name:
            facility_name = lead.account_name
        elif call_record and hasattr(call_record, 'account_name') and call_record.account_name:
            facility_name = call_record.account_name

        if facility_name:
            # Dynamic message with facility name
            transfer_message = f"This is {facility_name}. Please hold while I transfer you to a live representative."
        else:
            # Fallback to config message if no facility name
            transfer_message = self._config.transfer_message

        sys.stderr.write(f"[ANSWERED] Facility: {facility_name}, Message: {transfer_message}\n")
        sys.stderr.flush()

        # Use Polly TTS for reliability
        response.say(
            transfer_message,
            voice="Polly.Joanna",
            language="en-US"
        )

        # Add a 1-second pause to ensure the message completes before transfer
        response.pause(length=1)
        sys.stderr.write(f"[ANSWERED] Added 1s pause before transfer\n")
        sys.stderr.flush()

        # Dial the rep
        # answerOnBridge=true means the moment the rep picks up, they're connected (no delay)
        dial = Dial(
            caller_id=from_number,
            answer_on_bridge=True,
            timeout=30
        )
        dial.number(rep_number)
        response.append(dial)

        # Update call record
        call_record.status = CallOutcome.ANSWERED
        self._state.transferred_today += 1

        # CRITICAL: Now that we've confirmed human answered, mark rep as unavailable
        # This prevents the dialer from placing new calls while rep is on this call
        self._state.rep_available = False
        sys.stderr.write(f"[ANSWERED] Human confirmed - REP NOW UNAVAILABLE\n")
        sys.stderr.flush()

        # Set awaiting decision state - dialer will pause until rep makes claim/keep decision
        # NOTE: Only set this for confirmed human answers (not spam screening)
        # If the call disconnects within a few seconds (spam screening), the status
        # webhook will clear this flag via clear_pending_decision()
        self.set_awaiting_decision(call_record.lead_id)
        sys.stderr.write(f"[ANSWERED] Awaiting decision for lead {call_record.lead_id} (will auto-clear if call drops)\n")
        sys.stderr.flush()

        # Broadcast call_transferred event for real-time UI update
        # This notifies the rep immediately when a lead answers
        try:
            import asyncio

            # Get attempts and last_outcome from lead if available
            lead_attempts = lead.attempts if lead and hasattr(lead, 'attempts') else 0
            lead_last_outcome = None
            if lead and hasattr(lead, 'last_outcome') and lead.last_outcome:
                # Convert enum to string if needed
                lead_last_outcome = lead.last_outcome.value if hasattr(lead.last_outcome, 'value') else str(lead.last_outcome)

            asyncio.create_task(broadcast_call_transferred(
                rep_id=self._rep_id,
                call_sid=call_sid,
                lead_name=call_record.lead_name,
                lead_phone=call_record.to_number,
                facility_name=facility_name or call_record.account_name,
                lead_state=call_record.lead_state,
                form_responses=call_record.form_responses,
                transfer_to_number=rep_number,
                lead_id=call_record.lead_id,
                campaign_name=call_record.campaign_name,
                ad_name=call_record.ad_name,
                form_name=call_record.form_name,
                attempts=lead_attempts,
                last_outcome=lead_last_outcome,
                agent_id=call_record.agent_id,
                agent_name=call_record.agent_name,
            ))
        except Exception as e:
            logger.warning(f"Failed to broadcast call_transferred: {e}")

        logger.info(f"Call {call_sid} answered (human) - playing message and dialing rep {rep_number}")
        return response

    async def handle_call_status(self, call_sid: str, status: str, duration: Optional[int] = None):
        """Handle call status updates from Twilio with retry cadence and DNC logic."""
        import sys
        sys.stderr.write(f"[STATUS] handle_call_status: {call_sid} -> {status} (duration={duration})\n")
        sys.stderr.flush()
        logger.info(f"Call status update: {call_sid} -> {status}")

        # Try to get call from memory first
        call = self._active_calls.get(call_sid)
        lead = None

        if call:
            lead = self._lead_lookup.get(call.lead_id)
        else:
            # FALLBACK: Call not in memory (restart/timing issue)
            # Try to find the lead in database by looking up the call via Twilio API
            logger.warning(f"Call {call_sid} not found in active calls - attempting database fallback")
            try:
                client = self._get_twilio_client()
                twilio_call = client.calls(call_sid).fetch()
                phone_number = twilio_call.to

                # Look up lead in database by phone number
                db = self._get_db_session()
                from app.models.sqlalchemy_models import PowerDialerLead
                db_lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.phone_number == phone_number,
                    PowerDialerLead.dialer_status.in_(['calling', 'new'])
                ).first()

                if db_lead:
                    logger.info(f"Found lead in database: {db_lead.id} ({phone_number})")
                    # Create a temporary lead object for processing
                    lead = DialerLead(
                        id=str(db_lead.id),
                        phone_number=db_lead.phone_number,
                        name=db_lead.full_name,
                    )
                    # Create temporary call record
                    call = DialerCall(
                        id=str(uuid.uuid4()),
                        lead_id=str(db_lead.id),
                        call_sid=call_sid,
                        from_number="",
                        to_number=phone_number,
                        status=CallOutcome.DIALING,
                    )
                else:
                    logger.warning(f"Could not find lead for phone {phone_number}")
                    return
            except Exception as e:
                logger.error(f"Failed to lookup call from Twilio: {e}")
                return

        if status == "in-progress":
            # With AMD enabled, "in-progress" means Twilio started analyzing (NOT that a human answered)
            # The actual human detection happens in the "answered" webhook with AnsweredBy parameter
            # So we just mark the call as potentially answered, but DON'T set rep unavailable yet
            call.status = CallOutcome.ANSWERED
            call.transferred_at = datetime.utcnow()

            # Update database: call connected (tentatively - AMD still analyzing)
            if lead:
                self._update_lead_status_in_db(lead.id, 'connected')

            # NOTE: DO NOT set rep_available = False here!
            # With AMD, we need to wait for the "answered" webhook to confirm it's a human
            # The answered webhook handler will set rep_available = False
            sys.stderr.write(f"[STATUS] Call {call_sid} in-progress (AMD analyzing) - waiting for answered webhook\n")
            sys.stderr.flush()
            logger.info(f"Call {call_sid} in-progress - AMD analyzing, waiting for answered webhook")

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

                    # Update database: contacted
                    self._update_lead_status_in_db(lead.id, 'contacted')

                    logger.info(f"DNC: Lead {lead.phone_number} marked as CONTACTED after {duration}s call")

            # Move to history
            self._append_to_call_history(call)
            # FIX: Use lock to prevent race conditions
            async with self._active_calls_lock:
                if call_sid in self._active_calls:
                    del self._active_calls[call_sid]
                    logger.info(f"Removed call {call_sid} from _active_calls (completed)")
            self._remove_call_from_agent_tracking(call_sid)
            self._state.completed_today += 1

            # Rep is now available for next call
            self._state.rep_available = True
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} completed - REP NOW AVAILABLE\n")
            sys.stderr.flush()

        elif status in ["no-answer", "canceled"]:
            # Treat canceled (timeout after 15s app cancel or 20s Twilio fallback) same as no-answer
            # This also handles iPhone spam screening rejections
            call.status = CallOutcome.NO_ANSWER
            self._state.no_answers_today += 1

            # RETRY CADENCE: Schedule retry if under max attempts
            if lead:
                lead.last_outcome = CallOutcome.NO_ANSWER
                lead.status = 'new'  # ← FIX: Update in-memory object
                self._schedule_retry(lead)

                # Update database: back to new for retry
                self._update_lead_status_in_db(lead.id, 'new')

            self._append_to_call_history(call)
            # FIX: Use lock to prevent race conditions
            async with self._active_calls_lock:
                if call_sid in self._active_calls:
                    del self._active_calls[call_sid]
                    logger.info(f"Removed call {call_sid} from _active_calls (no-answer/canceled)")
            self._remove_call_from_agent_tracking(call_sid)

            # CRITICAL: Always clear decision flags and make rep available
            # This is especially important for iPhone spam screening rejections
            # where the answered webhook may have fired before the rejection
            self._state.rep_available = True
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} no-answer/canceled - REP NOW AVAILABLE, DECISION CLEARED\n")
            sys.stderr.flush()

            logger.info(f"Call {call_sid} {'canceled (likely spam screening or early hangup)' if status == 'canceled' else 'no-answer'} - scheduled for retry")

        elif status == "busy":
            call.status = CallOutcome.BUSY

            # RETRY CADENCE: Schedule retry for busy as well
            if lead:
                lead.last_outcome = CallOutcome.BUSY
                lead.status = 'new'  # ← FIX: Update in-memory object
                self._schedule_retry(lead)

                # Update database: back to new for retry
                self._update_lead_status_in_db(lead.id, 'new')

            self._append_to_call_history(call)
            # FIX: Use lock to prevent race conditions
            async with self._active_calls_lock:
                if call_sid in self._active_calls:
                    del self._active_calls[call_sid]
                    logger.info(f"Removed call {call_sid} from _active_calls (busy)")
            self._remove_call_from_agent_tracking(call_sid)

            # Rep is available for next call (call wasn't answered)
            self._state.rep_available = True
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} busy - REP NOW AVAILABLE\n")
            sys.stderr.flush()

            logger.info(f"Call {call_sid} busy - scheduled for retry")

        elif status == "failed":
            call.status = CallOutcome.FAILED
            if lead:
                lead.last_outcome = CallOutcome.FAILED
                lead.status = LeadStatus.FAILED

                # Update database: invalid
                self._update_lead_status_in_db(lead.id, 'invalid')

            self._append_to_call_history(call)
            # FIX: Use lock to prevent race conditions
            async with self._active_calls_lock:
                if call_sid in self._active_calls:
                    del self._active_calls[call_sid]
                    logger.info(f"Removed call {call_sid} from _active_calls (failed)")
            self._remove_call_from_agent_tracking(call_sid)

            # Rep is available for next call (call failed)
            self._state.rep_available = True
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} failed - REP NOW AVAILABLE\n")
            sys.stderr.flush()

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
        message: Optional[str] = None,
        transfer_to: Optional[str] = None
    ) -> DialerCall:
        """
        Make a single test call.

        Uses lead attributes instead of modifying global config to avoid race conditions
        when multiple test calls or dialer calls happen concurrently.
        """
        import sys
        sys.stderr.write(f"[MAKE_TEST_CALL] Starting test call to {to_phone}, transfer_to={transfer_to}\n")
        sys.stderr.flush()

        lead = DialerLead(
            id=str(uuid.uuid4()),
            phone_number=to_phone,
            name="Test Call",
        )

        # Use lead attributes to pass transfer info instead of mutating global config
        # This prevents race conditions when multiple calls happen concurrently
        if transfer_to:
            sys.stderr.write(f"[MAKE_TEST_CALL] Setting lead._retry_transfer_to to: {transfer_to}\n")
            sys.stderr.flush()
            lead._retry_transfer_to = transfer_to
            lead._retry_transfer_name = "Test Transfer"

        # Handle custom from_phone by setting on lead (will use first available if not matched)
        if from_phone:
            lead._test_from_phone = from_phone

        # Handle custom message (still needs config for TwiML generation, but only for message)
        original_message = None
        if message:
            original_message = self._config.transfer_message
            self._config.transfer_message = message

        try:
            call = await self._place_call(lead)
            return call
        finally:
            # Only restore the message if we changed it
            if original_message is not None:
                self._config.transfer_message = original_message

    # =========================================================================
    # Stats & History
    # =========================================================================

    def get_recent_calls(self, limit: int = 50) -> List[DialerCall]:
        """Get recent call history, including active calls."""
        # Combine active calls and call history
        # Active calls are shown first (most recent), then completed calls
        active = list(self._active_calls.values())
        history = list(reversed(self._call_history[-limit:]))

        # Combine and limit
        all_calls = active + history
        return all_calls[:limit]

    def get_stats(self) -> Dict[str, Any]:
        """Get dialer statistics."""
        return {
            "status": self._state.status.value,
            "is_paused": self._state.is_paused,
            "active_calls": len(self._active_calls),
            "queued_leads": len(self._lead_queue),
            "completed_today": self._state.completed_today,
            "transferred_today": self._state.transferred_today,
            "no_answers_today": self._state.no_answers_today,
            "started_at": self._state.started_at.isoformat() if self._state.started_at else None,
            "last_call_at": self._state.last_call_at.isoformat() if self._state.last_call_at else None,
        }

    def reset_daily_stats(self):
        """Reset daily statistics (call at midnight)."""
        self._state.completed_today = 0
        self._state.transferred_today = 0
        self._state.no_answers_today = 0
        logger.info("Daily stats reset")

    # =========================================================================
    # Retry Cadence Logic
    # =========================================================================

    def _schedule_retry(self, lead: DialerLead):
        """
        Schedule retry based on lead's CURRENT age using age-appropriate cadence.

        Agent 1 (Day 1, 0-24h):   IMMEDIATE, 15min, 30min, 1hr, 4hr, 1day
        Agents 2-7 (Days 2-7):    3hr, 4hr
        Agent 8 (Day 8+, stale):  Random 3-12hr
        """
        # Calculate current lead age
        if hasattr(lead, 'created_at') and lead.created_at:
            lead_age_hours = (datetime.utcnow() - lead.created_at).total_seconds() / 3600
        else:
            # Fallback: assume fresh if no created_at
            lead_age_hours = 0

        # Get age-based configuration
        max_attempts = self._get_max_attempts_for_age(lead_age_hours)
        retry_cadence = self._get_retry_cadence_for_age(lead_age_hours)
        agent_id = self._get_agent_id_for_age(lead_age_hours)

        # Check if exhausted for current age bracket
        if lead.attempts >= max_attempts:
            lead.status = LeadStatus.COMPLETED
            logger.info(
                f"Agent {agent_id}: Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
                f"exhausted ({lead.attempts}/{max_attempts} attempts)"
            )
            # Update database: mark as not_interested (gave up for this age bracket)
            self._update_lead_status_in_db(lead.id, 'not_interested')
            return

        # Get retry delay for this attempt (0-indexed)
        # Use max(0, ...) to prevent negative indexing if attempts is 0
        attempt_index = max(0, min(lead.attempts - 1, len(retry_cadence) - 1))

        # SPECIAL: Day 1, Attempt 2 is IMMEDIATE
        if lead_age_hours < 24 and lead.attempts == 1:
            delay_minutes = 0
            retry_at = datetime.utcnow()  # NOW
            lead.next_retry_at = retry_at
            lead.status = LeadStatus.PENDING

            # Update database: set retry to NOW
            self._update_lead_in_db(
                lead.id,
                dialer_status='new',
                next_retry_at=retry_at
            )

            logger.info(
                f"Agent {agent_id}: Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
                f"scheduled for IMMEDIATE retry #{lead.attempts + 1}"
            )
        else:
            # Normal retry with delay
            delay_minutes = retry_cadence[attempt_index]
            retry_at = datetime.utcnow() + timedelta(minutes=delay_minutes)
            lead.next_retry_at = retry_at
            lead.status = LeadStatus.SCHEDULED

            # Update database: set to 'scheduled' so main loop ignores until retry time
            # A background task will move scheduled leads back to 'new' when ready
            self._update_lead_in_db(
                lead.id,
                dialer_status='scheduled',
                next_retry_at=retry_at
            )

            logger.info(
                f"Agent {agent_id}: Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
                f"scheduled for retry #{lead.attempts + 1}/{max_attempts} "
                f"in {delay_minutes} minutes (at {retry_at.strftime('%H:%M:%S')})"
            )

        # Legacy: Add to in-memory scheduled list (for backward compatibility)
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

        Works whether dialer is on or off by querying database if needed.

        Reasons: "contacted", "manual", "opt-out"
        """
        lead = self._lead_lookup.get(lead_id)
        phone_number = None

        if not lead:
            # Try to find in queue
            for q_lead in self._lead_queue:
                if q_lead.id == lead_id:
                    lead = q_lead
                    break

        if not lead:
            # Lead not in memory - query database directly
            try:
                db = self._get_db_session()
                lead_id_int = int(lead_id)
                db_lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int).first()

                if not db_lead:
                    logger.warning(f"Lead {lead_id} not found in database for blocking")
                    return False

                # Get phone number from database
                phone_number = db_lead.phone_number
                logger.info(f"Found lead {lead_id} in database (not in memory), phone: {phone_number}")

            except Exception as e:
                logger.error(f"Error querying database for lead {lead_id}: {e}")
                return False
        else:
            # Lead found in memory
            phone_number = lead.phone_number

            # Mark in-memory lead as blocked
            lead.status = LeadStatus.BLOCKED
            lead.blocked_at = datetime.utcnow()
            lead.blocked_reason = reason

            # Remove from queue if present
            self._lead_queue = deque([l for l in self._lead_queue if l.id != lead_id])

            # Remove from scheduled retries
            self._scheduled_leads = [l for l in self._scheduled_leads if l.id != lead_id]

        # Add to blocked numbers (in-memory DNC list)
        self._blocked_numbers[phone_number] = reason

        # Update database status to 'do_not_call'
        self._update_lead_status_in_db(lead_id, 'do_not_call')

        logger.info(f"Blocked lead {phone_number} (ID: {lead_id}, reason: {reason})")
        return True

    def unblock_lead(self, phone_number: str) -> bool:
        """
        Remove a phone number from the block/DNC list.
        Also updates the database to reset status to 'new'.
        """
        # Remove from in-memory DNC list
        if phone_number in self._blocked_numbers:
            del self._blocked_numbers[phone_number]

        # Update database: find lead by phone number and set status to 'new'
        try:
            db = self._get_db_session()
            db_lead = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number == phone_number
            ).first()

            if db_lead:
                db_lead.dialer_status = 'new'
                db_lead.updated_at = datetime.utcnow()
                db.commit()
                logger.info(f"Unblocked phone: {phone_number} (DB status reset to 'new')")
                return True
            else:
                logger.info(f"Unblocked phone: {phone_number} (in-memory only, not in DB)")
                return True

        except Exception as e:
            logger.error(f"Failed to unblock {phone_number} in database: {e}")
            db.rollback()
            # Still return True since we removed from in-memory list
            return True

    def get_blocked_numbers(self) -> Dict[str, str]:
        """Get all blocked phone numbers with their reasons."""
        return dict(self._blocked_numbers)

    def is_blocked(self, phone_number: str) -> bool:
        """Check if a phone number is blocked."""
        return phone_number in self._blocked_numbers

    def reset_lead(self, lead_id: int) -> bool:
        """
        Reset a lead's attempts to 0 and clear retry scheduling.

        This allows a lead to be called again immediately, bypassing any
        scheduled retry time. Useful for:
        - Testing specific leads
        - Giving leads a fresh start after manual review
        - Retrying leads that had temporary issues

        Args:
            lead_id: The database ID of the lead to reset

        Returns:
            True if successful, False otherwise
        """
        try:
            db = self._get_db_session()
            db_lead = db.query(PowerDialerLead).filter(
                PowerDialerLead.id == lead_id
            ).first()

            if not db_lead:
                logger.warning(f"Reset failed: Lead {lead_id} not found")
                return False

            # Reset attempts and clear retry scheduling
            db_lead.attempts = 0
            db_lead.next_retry_at = None
            db_lead.dialer_status = 'new'
            db_lead.last_outcome = None
            db_lead.updated_at = datetime.utcnow()

            db.commit()

            logger.info(
                f"Reset lead {lead_id} ({db_lead.phone_number}): "
                f"attempts=0, status=new, next_retry_at=NULL"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to reset lead {lead_id}: {e}")
            db.rollback()
            return False

    # =========================================================================
    # Account Management Functions (Database-Backed)
    # =========================================================================

    def _load_facility_assignments_from_db(self):
        """Load all facility rep assignments from database into memory cache."""
        try:
            print(f"[DIALER] _load_facility_assignments_from_db: Starting load...", flush=True)
            with self._db_session_scope() as db:
                assignments = db.query(FacilityRepAssignmentDB).filter(
                    FacilityRepAssignmentDB.is_active == True
                ).all()
                print(f"[DIALER] _load_facility_assignments_from_db: Found {len(assignments)} assignments in DB", flush=True)

                self._facility_assignments.clear()
                for assignment in assignments:
                    print(f"[DIALER]   Loading: facility='{assignment.facility_name}', rep_id={assignment.rep_id}", flush=True)
                    if assignment.facility_name not in self._facility_assignments:
                        self._facility_assignments[assignment.facility_name] = []
                    self._facility_assignments[assignment.facility_name].append(
                        FacilityRepAssignment(
                            rep_id=assignment.rep_id,
                            rep_name=assignment.rep_name,
                            is_active=assignment.is_active
                        )
                    )
                logger.info(f"Loaded {len(assignments)} facility rep assignments from database")
                print(f"[DIALER] _load_facility_assignments_from_db: Completed. {len(self._facility_assignments)} facilities loaded", flush=True)
        except Exception as e:
            print(f"[DIALER] _load_facility_assignments_from_db: ERROR - {e}", flush=True)
            logger.error(f"Failed to load facility assignments from database: {e}")

    def _load_blocked_numbers_from_db(self):
        """
        Load all blocked/DNC phone numbers from database into memory cache.

        Loads numbers where:
        - blocked_at IS NOT NULL (explicitly blocked)
        - dialer_status = 'do_not_call' (marked as DNC)
        - dialer_status = 'contacted' (successfully contacted - auto-DNC)

        This ensures the DNC list persists across server restarts.
        """
        try:
            with self._db_session_scope() as db:
                # Query for blocked leads
                blocked_leads = db.query(PowerDialerLead).filter(
                    or_(
                        PowerDialerLead.blocked_at.isnot(None),
                        PowerDialerLead.dialer_status == 'do_not_call',
                        PowerDialerLead.dialer_status == 'contacted'
                    )
                ).all()

                loaded_count = 0
                for lead in blocked_leads:
                    if lead.phone_number and lead.phone_number not in self._blocked_numbers:
                        # Determine reason based on status
                        if lead.blocked_reason:
                            reason = lead.blocked_reason
                        elif lead.dialer_status == 'contacted':
                            reason = 'contacted'
                        elif lead.dialer_status == 'do_not_call':
                            reason = 'do_not_call'
                        else:
                            reason = 'blocked'

                        self._blocked_numbers[lead.phone_number] = reason
                        loaded_count += 1

                logger.info(f"Loaded {loaded_count} blocked/DNC numbers from database")
        except Exception as e:
            logger.error(f"Failed to load blocked numbers from database: {e}")

    # =========================================================================
    # Facility Functions (Facilities come from power_dialer_leads.facility_name)
    # =========================================================================

    def get_all_facilities(self) -> List[Facility]:
        """
        Get all facilities with their lead counts, transfer numbers, and assigned reps.
        Facility names come from power_dialer_leads.facility_name.
        """
        facilities = []
        try:
            with self._db_session_scope() as db:
                # Get distinct facility names, lead counts, and transfer numbers from leads table
                from sqlalchemy import func
                facility_data = db.query(
                    PowerDialerLead.facility_name,
                    func.count(PowerDialerLead.id).label('count'),
                    func.max(PowerDialerLead.facility_transfer_number).label('transfer_number')
                ).filter(
                    PowerDialerLead.facility_name.isnot(None),
                    PowerDialerLead.facility_name != ''
                ).group_by(PowerDialerLead.facility_name).all()

                for facility_name, lead_count, transfer_number in facility_data:
                    # Get assigned reps for this facility
                    assigned_reps = self._facility_assignments.get(facility_name, [])
                    facilities.append(Facility(
                        name=facility_name,
                        lead_count=lead_count,
                        transfer_number=transfer_number,
                        assigned_reps=assigned_reps
                    ))

        except Exception as e:
            logger.error(f"Failed to get facilities: {e}")

        return sorted(facilities, key=lambda f: f.name)

    def assign_rep_to_facility(self, facility_name: str, rep_id: int, rep_name: str) -> bool:
        """Assign a rep to a facility. Persists to database."""
        try:
            with self._db_session_scope() as db:
                # Check if already assigned
                existing = db.query(FacilityRepAssignmentDB).filter(
                    FacilityRepAssignmentDB.facility_name == facility_name,
                    FacilityRepAssignmentDB.rep_id == rep_id
                ).first()

                if existing:
                    existing.is_active = True
                    existing.updated_at = datetime.utcnow()
                    logger.info(f"Reactivated rep {rep_name} assignment to facility {facility_name}")
                else:
                    new_assignment = FacilityRepAssignmentDB(
                        facility_name=facility_name,
                        rep_id=rep_id,
                        rep_name=rep_name,
                        is_active=True
                    )
                    db.add(new_assignment)
                    logger.info(f"Assigned rep {rep_name} to facility {facility_name}")

            # Update in-memory cache
            self._load_facility_assignments_from_db()
            return True

        except Exception as e:
            logger.error(f"Failed to assign rep to facility: {e}")
            return False

    def remove_rep_from_facility(self, facility_name: str, rep_id: int) -> bool:
        """Remove a rep from a facility. Persists to database."""
        try:
            with self._db_session_scope() as db:
                db.query(FacilityRepAssignmentDB).filter(
                    FacilityRepAssignmentDB.facility_name == facility_name,
                    FacilityRepAssignmentDB.rep_id == rep_id
                ).delete()
                logger.info(f"Removed rep {rep_id} from facility {facility_name}")

            # Update in-memory cache
            self._load_facility_assignments_from_db()
            return True

        except Exception as e:
            logger.error(f"Failed to remove rep from facility: {e}")
            return False

    def get_facilities_for_rep(self, rep_id: int) -> List[str]:
        """Get all facility names assigned to a specific rep."""
        print(f"[DIALER] get_facilities_for_rep({rep_id}): _facility_assignments has {len(self._facility_assignments)} facilities", flush=True)
        facilities = []
        for facility_name, assignments in self._facility_assignments.items():
            print(f"[DIALER]   Checking facility '{facility_name}': {len(assignments)} assignments", flush=True)
            if any(a.rep_id == rep_id and a.is_active for a in assignments):
                facilities.append(facility_name)
        print(f"[DIALER] get_facilities_for_rep({rep_id}) returning: {facilities}", flush=True)
        return facilities

    def get_facility_stats(self) -> Dict[str, Any]:
        """Get statistics about facilities and their leads."""
        facilities = self.get_all_facilities()
        return {
            "total_facilities": len(facilities),
            "total_leads": sum(f.lead_count for f in facilities),
            "facilities": [
                {
                    "name": f.name,
                    "lead_count": f.lead_count,
                    "assigned_reps": [{"rep_id": r.rep_id, "rep_name": r.rep_name} for r in f.assigned_reps]
                }
                for f in facilities
            ]
        }


# =============================================================================
# PER-REP SESSION MANAGER
# =============================================================================

class RepDialerSessionManager:
    """
    Manages per-rep dialer sessions.

    Each rep has their own independent AutoDialerService instance.
    The manager handles:
    - Creating/retrieving per-rep sessions
    - Providing admin dashboard data for all sessions
    - Broadcasting status updates
    """
    _instance: Optional['RepDialerSessionManager'] = None
    _lock = asyncio.Lock()

    def __init__(self):
        self._sessions: Dict[int, AutoDialerService] = {}  # {rep_id: service}
        self._sessions_lock = asyncio.Lock()

    @classmethod
    async def get_instance(cls) -> 'RepDialerSessionManager':
        """Get the singleton session manager instance."""
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def get_instance_sync(cls) -> 'RepDialerSessionManager':
        """Get the singleton session manager instance (synchronous)."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    async def get_session(self, rep_id: int, rep_name: Optional[str] = None) -> AutoDialerService:
        """
        Get or create a dialer session for a specific rep.

        Args:
            rep_id: The rep's user ID
            rep_name: The rep's display name (optional, for new sessions)

        Returns:
            AutoDialerService instance scoped to this rep
        """
        async with self._sessions_lock:
            if rep_id not in self._sessions:
                # Create new session for this rep
                service = AutoDialerService(rep_id=rep_id, rep_name=rep_name)
                self._sessions[rep_id] = service
                logger.info(f"Created new dialer session for rep {rep_id} ({rep_name})")
            return self._sessions[rep_id]

    def get_session_sync(self, rep_id: int, rep_name: Optional[str] = None) -> AutoDialerService:
        """
        Get or create a dialer session for a specific rep (synchronous version).

        For use in non-async contexts like dependency injection.
        """
        if rep_id not in self._sessions:
            service = AutoDialerService(rep_id=rep_id, rep_name=rep_name)
            self._sessions[rep_id] = service
            logger.info(f"Created new dialer session for rep {rep_id} ({rep_name})")
        return self._sessions[rep_id]

    def get_all_sessions(self) -> Dict[int, AutoDialerService]:
        """Get all active sessions (for admin dashboard)."""
        return self._sessions.copy()

    def find_session_by_call_sid(self, call_sid: str) -> Optional[AutoDialerService]:
        """
        Find the session that owns a specific call.

        Used by webhooks to route call events to the correct rep's session.
        Also checks call_history in case the call was moved there by a race condition.

        Args:
            call_sid: Twilio call SID

        Returns:
            The AutoDialerService that owns the call, or None if not found
        """
        # Search per-rep sessions - active calls first
        for rep_id, session in self._sessions.items():
            if call_sid in session._active_calls:
                logger.debug(f"Found call {call_sid} in rep {rep_id}'s active_calls")
                return session

        # Also check call_history (call might have been moved there by race condition)
        for rep_id, session in self._sessions.items():
            for hist_call in session._call_history[-50:]:  # Check recent history
                if hist_call.call_sid == call_sid:
                    logger.debug(f"Found call {call_sid} in rep {rep_id}'s call_history")
                    return session

        logger.warning(f"Call {call_sid} not found in any session (active or history)")
        return None

    def get_all_sessions_status(self) -> List[dict]:
        """Get status snapshots of all sessions for admin dashboard."""
        return [
            session.get_status_snapshot()
            for session in self._sessions.values()
        ]

    async def cleanup_session(self, rep_id: int):
        """Remove a session (e.g., when rep logs out)."""
        async with self._sessions_lock:
            if rep_id in self._sessions:
                session = self._sessions[rep_id]
                # Stop the dialer if running
                if session._state.status == DialerStatus.RUNNING:
                    await session.stop()
                del self._sessions[rep_id]
                logger.info(f"Cleaned up dialer session for rep {rep_id}")


# =============================================================================
# LEGACY SINGLETON REMOVED
# =============================================================================
# The legacy singleton was removed to enforce per-rep facility filtering.
# All dialer operations now require authentication and use per-rep sessions.
# Use get_rep_dialer_session() or get_rep_dialer_session_sync() instead.
# =============================================================================


async def get_rep_dialer_session(rep_id: int, rep_name: Optional[str] = None) -> AutoDialerService:
    """
    Get the dialer session for a specific rep.

    This is the preferred way to get a dialer service instance.
    Each rep has their own independent session.

    Args:
        rep_id: The rep's user ID
        rep_name: The rep's display name (optional)

    Returns:
        AutoDialerService instance scoped to this rep
    """
    manager = await RepDialerSessionManager.get_instance()
    return await manager.get_session(rep_id, rep_name)


def get_rep_dialer_session_sync(rep_id: int, rep_name: Optional[str] = None) -> AutoDialerService:
    """
    Get the dialer session for a specific rep (synchronous version).

    For use in FastAPI dependency injection.
    """
    manager = RepDialerSessionManager.get_instance_sync()
    return manager.get_session_sync(rep_id, rep_name)


def get_service_for_call(call_sid: str) -> Optional[AutoDialerService]:
    """
    Find the service instance that owns a specific call.

    Used by webhooks to route call events to the correct session.
    Returns None if call is not found in any session.

    Args:
        call_sid: Twilio call SID

    Returns:
        AutoDialerService that owns the call, or None if not found
    """
    manager = RepDialerSessionManager.get_instance_sync()
    session = manager.find_session_by_call_sid(call_sid)
    return session  # Returns None if not found
