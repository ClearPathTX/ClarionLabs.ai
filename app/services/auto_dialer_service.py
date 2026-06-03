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
import os
import threading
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
from twilio.twiml.voice_response import VoiceResponse, Dial, Enqueue
import urllib.parse

from app.core.config import settings
from app.core.pii_masking import mask_phone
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
from app.models.sqlalchemy_models import (
    PowerDialerLead,
    FacilityRepAssignmentDB,
    RepDialerSessionDB,
    RepActiveCallDB,
    Facility as FacilityDB,
)
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.services.rep_analytics_service import RepAnalyticsService
from app.config.agent_cadences import (
    get_retry_cadence_for_age_group,
    get_age_group_for_lead,
    get_max_attempts_for_age_group,
    get_daily_target_for_age_group,
)
from app.services import salesforce_service
from app.services.dialer_redis_store import get_dialer_store, DialerRedisStore

# Unique instance ID for this backend *process* (not task).
# Uses PID so uvicorn worker forks get distinct IDs even under Linux fork
# mode where the module-level UUID would be inherited. Without this, two
# workers on the same ECS task both claim the same dialer session lease
# and the owner-check in release_session becomes ambiguous.
#
# worker-safe: this is a single immutable string, not a mutable collection.
INSTANCE_ID = f"{os.getpid()}-{uuid.uuid4()}"
print(f"[REDIS] Backend instance ID: {INSTANCE_ID[:12]}", flush=True)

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


async def broadcast_call_ended(rep_id: int, call_sid: str):
    """
    Broadcast call_ended event so the frontend can immediately detect
    call completion without waiting for the next polling cycle.

    This is critical for the claim modal auto-close behavior.
    """
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        await broadcast_call_ended_to_rep(rep_id=rep_id, call_sid=call_sid)
    except Exception as e:
        logger.warning(f"Failed to broadcast call_ended for {call_sid}: {e}")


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
    salesforce_lead_id: Optional[str] = None,
    salesforce_instance_url: Optional[str] = None,
    from_number: Optional[str] = None,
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
            salesforce_lead_id=salesforce_lead_id,
            salesforce_instance_url=salesforce_instance_url,
            from_number=from_number,
        )
        from app.core.pii_masking import mask_phone
        logger.info(f"Broadcasted call_transferred for {mask_phone(lead_phone)} to rep {rep_id}")
    except Exception as e:
        logger.warning(f"Failed to broadcast call_transferred: {e}")


# ============================================================================
# TIMEZONE-BASED CALLING HOURS COMPLIANCE
# ============================================================================
# We call from Eastern Time (ET). To comply with TCPA (8 AM – 9 PM local) and
# state regulations, we must ensure calls are placed during acceptable hours
# in the LEAD'S local time.
# Calling hours: 8:00 AM - 11:00 PM (23:00) local time
#
# NOTE: federal TCPA restricts outbound to 8 AM – 9 PM local. Operating up to
# 11 PM local is a business decision taken on top of state-by-state exemptions
# applicable to this workflow — revisit if expanding to cold-outreach use cases.
#
# Example: If it's 11:00 PM ET, Pacific leads (3 hours behind) would receive
# the call at 8:00 PM PT — still within the 23:00 cutoff.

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

# Calling hours in local time (24-hour format, half-open interval)
# Dialing allowed when local_hour in [START, END) — i.e. 8:00 AM through 10:59 PM.
# Blocked entirely from 11:00 PM to 7:59 AM local.
CALLING_HOURS_START = 8   # 8:00 AM local time
CALLING_HOURS_END = 23    # 11:00 PM local time (23:00)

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
            reason = f'Too late - {local_hour}:00 {tz_name} (after {CALLING_HOURS_END}:00)'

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

# ElevenLabs audio cache. Previously a module-level dict (per-process,
# causing 4× redundant TTS calls when running multi-worker). Phase 2 moves
# it to Redis so the cache is shared across all uvicorn workers + ECS
# tasks. Write-once; 7-day TTL (voices rarely change).
#
# Reads/writes go through _audio_cache_get / _audio_cache_set below.
# A thread-local raw-bytes Redis client is lazy-initialized on first use —
# we can't reuse cache_service.get_redis_client() because that one is
# configured with decode_responses=True for JSON payloads.
_AUDIO_CACHE_PREFIX = "elevenlabs:audio:"
_AUDIO_CACHE_TTL = 7 * 24 * 3600  # 7 days
_audio_redis_client = None


def _get_audio_redis_client():
    """Lazy raw-bytes Redis client for audio cache. None on failure."""
    global _audio_redis_client
    if _audio_redis_client is not None:
        return _audio_redis_client
    try:
        import redis as _redis
        from app.core.config import settings as _settings
        _audio_redis_client = _redis.from_url(
            _settings.REDIS_URL,
            decode_responses=False,  # binary audio bytes
            socket_connect_timeout=5,
            socket_timeout=10,
            retry_on_timeout=True,
            health_check_interval=30,
        )
        _audio_redis_client.ping()
    except Exception as e:
        logger.warning(f"Audio-cache Redis init failed (fall back to regeneration): {e}")
        _audio_redis_client = None
    return _audio_redis_client


def _audio_cache_get(cache_key: str) -> Optional[bytes]:
    """Fetch cached audio bytes. Returns None on miss or any error."""
    client = _get_audio_redis_client()
    if client is None:
        return None
    try:
        return client.get(f"{_AUDIO_CACHE_PREFIX}{cache_key}")
    except Exception as e:
        logger.debug(f"Audio cache GET error (ignored): {e}")
        return None


def _audio_cache_set(cache_key: str, audio_bytes: bytes) -> None:
    """Store audio bytes with TTL. Silently fails so TTS still works."""
    client = _get_audio_redis_client()
    if client is None:
        return
    try:
        client.setex(f"{_AUDIO_CACHE_PREFIX}{cache_key}", _AUDIO_CACHE_TTL, audio_bytes)
    except Exception as e:
        logger.debug(f"Audio cache SET error (ignored): {e}")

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

    def __init__(self, rep_id: Optional[int] = None, rep_name: Optional[str] = None, organization_id: Optional[str] = None):
        # Per-rep session tracking
        self._rep_id = rep_id
        self._rep_name = rep_name
        self._organization_id = organization_id
        self._session_db_id: Optional[int] = None  # ID in rep_dialer_sessions table

        # Redis state store for cross-instance state sharing
        self._store: DialerRedisStore = get_dialer_store()
        self._instance_id: str = INSTANCE_ID

        self._twilio_client: Optional[Client] = None
        self._state = DialerState()
        self._config = DialerConfig()
        self._lead_queue: deque[DialerLead] = deque()
        self._active_calls: Dict[str, DialerCall] = {}
        self._call_history: List[DialerCall] = []
        self._dialing_task: Optional[asyncio.Task] = None
        self._on_call_update: Optional[Callable] = None  # Callback for UI updates

        # Database session for power_dialer_leads table
        # NOTE: We no longer use a persistent session (_db_session) because it causes
        # "idle in transaction" locks that block ALTER TABLE and other DDL operations.
        # All database access now uses _db_session_scope() context manager which
        # properly commits and closes connections after each operation.

        # DNC/Blocked list - phone numbers that should never be called
        self._blocked_numbers: Dict[str, str] = {}  # {phone: reason}

        # Pre-populate with rep phone numbers to prevent calling our own team
        # NOTE: During testing, we allow +12392706650 (test number to call) and +17029606350 (transfer target)
        test_numbers = ["+12392706650", "+17029606350"]

        if self._config.rep_phone_number and self._config.rep_phone_number not in test_numbers:
            self._blocked_numbers[self._config.rep_phone_number] = "rep_number"
            logger.info(f"Blocked rep number from being called: {mask_phone(self._config.rep_phone_number)}")

        # Scheduled retries - leads waiting for retry
        self._scheduled_leads: List[DialerLead] = []

        # Background tasks that need to stay alive (prevent garbage collection)
        self._background_tasks: set = set()

        # Lead lookup for status updates
        self._lead_lookup: Dict[str, DialerLead] = {}  # {lead_id: lead}

        # Facility rep assignments (loaded from DB)
        self._facility_assignments: Dict[str, List[FacilityRepAssignment]] = {}  # {facility_name: [assignments]}

        # Single-agent call tracking (simplified from 8-agent model)
        # Each rep has one dialer that places one call at a time
        self._current_call_sid: Optional[str] = None  # Track the single active call

        # Track calls handled by timeout handler to prevent double processing
        # When a call is canceled by timeout, the Twilio webhook will still fire
        # This set prevents handle_call_status from processing it again
        self._timeout_handled_calls: set = set()  # {call_sid}

        # Asyncio locks for thread-safe access to shared state
        self._active_calls_lock = asyncio.Lock()
        self._lead_lookup_lock = asyncio.Lock()
        self._round_robin_lock = asyncio.Lock()
        self._call_history_lock = asyncio.Lock()

        # Per-rep CTM queue routing
        self._ctm_queue_number: Optional[str] = None

        # Power Dialer restructuring: Age group selection (multi-select) and decision state
        self._selected_age_groups: List[str] = ["all"]
        self._pending_decision_lead_id: Optional[str] = None
        self._awaiting_decision: bool = False

        # Last-called lead tracking for round-robin behavior
        self._last_called_lead_id: Optional[int] = None
        self._last_call_time: Optional[datetime] = None
        self._consecutive_failures: int = 0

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
                if session.ctm_queue_number:
                    self._ctm_queue_number = session.ctm_queue_number
                    self._config.ctm_queue_number = session.ctm_queue_number
                logger.info(f"Restored session for rep {self._rep_id}: status={session.status}, available={session.is_available}, ctm={session.ctm_queue_number or 'none'}")
            else:
                # Create new session
                new_session = RepDialerSessionDB(
                    rep_id=self._rep_id,
                    rep_name=self._rep_name,
                    organization_id=self._organization_id,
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
                    active_count = self._store.get_active_calls_count(self._rep_id) if self._rep_id else 0
                    session.active_calls = active_count
                    session.last_call_at = datetime.utcnow() if active_count > 0 else session.last_call_at
                    session.transfer_phone = self._config.rep_phone_number
                    session.ctm_queue_number = self._ctm_queue_number
                    session.rep_name = self._rep_name
                    session.updated_at = datetime.utcnow()
                    logger.debug(f"Synced session for rep {self._rep_id} to DB")
        except Exception as e:
            logger.error(f"Failed to sync session to DB: {e}")

    def _sync_to_redis(self):
        """DEPRECATED: State is now written directly to Redis at each mutation point.
        This method is kept as a no-op for any remaining call sites."""
        pass

    async def _broadcast_status_update(self, event_type: str = "rep_status_update"):
        """Broadcast status update to admin WebSocket clients."""
        if self._rep_id:
            # Broadcast via local WebSocket manager
            await broadcast_rep_status(
                rep_id=self._rep_id,
                event_type=event_type,
                data=self.get_status_snapshot()
            )
            # Also publish to Redis pub/sub for cross-instance broadcasting
            try:
                self._store.publish_event(event_type, self.get_status_snapshot(), source_instance=self._instance_id)
            except Exception as e:
                logger.warning(f"[REDIS] Failed to publish event: {e}")

    def get_status_snapshot(self) -> dict:
        """Get current status snapshot for dashboard (reads from Redis)."""
        if self._rep_id:
            try:
                snap = self._store.get_session_snapshot(self._rep_id)
                if snap:
                    snap["queued_leads"] = len(self._lead_queue)
                    snap["transfer_phone"] = getattr(self._config, 'transfer_number', None)
                    return snap
            except Exception as e:
                logger.warning(f"[REDIS] Failed to get snapshot for rep {self._rep_id}: {e}")
        # Fallback to in-memory
        state = self.get_state()
        return {
            "rep_id": self._rep_id,
            "rep_name": self._rep_name,
            "status": state.status.value if hasattr(state.status, 'value') else str(state.status),
            "is_available": state.rep_available,
            "is_paused": state.is_paused,
            "active_calls": self._store.get_active_calls_count(self._rep_id) if self._rep_id else 0,
            "completed_today": state.completed_today,
            "transferred_today": state.transferred_today,
            "no_answers_today": state.no_answers_today,
            "queued_leads": len(self._lead_queue),
            "started_at": state.started_at.isoformat() if state.started_at else None,
            "paused_at": state.paused_at.isoformat() if state.paused_at else None,
            "last_call_at": state.last_call_at.isoformat() if state.last_call_at else None,
            "transfer_phone": getattr(self._config, 'transfer_number', None),
            "selected_age_group": ",".join(getattr(self, '_selected_age_groups', ['all'])),
        }

    # =========================================================================
    # Age Group Selection and Decision State Management
    # =========================================================================

    def set_age_group_selection(self, age_groups) -> None:
        """Set the selected age group(s) for dialing. Accepts str or List[str]."""
        from app.config.agent_cadences import VALID_AGE_GROUPS
        # Normalize to list
        if isinstance(age_groups, str):
            age_groups = [age_groups]
        valid = [ag for ag in age_groups if ag in VALID_AGE_GROUPS]
        if valid:
            self._selected_age_groups = valid
            logger.info(f"Rep {self._rep_id} selected age groups: {valid}")

    def get_age_group_selection(self) -> List[str]:
        """Get the currently selected age group(s)."""
        return self._selected_age_groups

    def is_awaiting_decision(self) -> bool:
        """Check if waiting for claim/keep decision (reads from Redis)."""
        if self._rep_id:
            try:
                val = self._store.get_meta_field(self._rep_id, "awaiting_decision")
                return val == "1" or val == "True"
            except Exception:
                pass
        return False

    def get_pending_decision_lead_id(self) -> Optional[str]:
        """Get the lead ID pending decision (reads from Redis)."""
        if self._rep_id:
            try:
                val = self._store.get_meta_field(self._rep_id, "pending_decision_lead_id")
                return val if val else None
            except Exception:
                pass
        return None

    def set_awaiting_decision(self, lead_id: str) -> None:
        """Set that we're awaiting a decision for a lead (writes to Redis)."""
        logger.info(f"Rep {self._rep_id} awaiting decision for lead {lead_id}")
        try:
            self._store.set_meta(
                self._rep_id,
                awaiting_decision=True,
                pending_decision_lead_id=lead_id,
                awaiting_decision_since=datetime.utcnow().isoformat(),
            )
        except Exception as e:
            logger.warning(f"[REDIS] Failed to set awaiting decision for rep {self._rep_id}: {e}")

    def clear_pending_decision(self) -> None:
        """Clear the pending decision state and resume dialing (writes to Redis)."""
        logger.info(f"Rep {self._rep_id} decision cleared, dialer can resume")
        try:
            self._store.set_meta(
                self._rep_id,
                awaiting_decision=False,
                pending_decision_lead_id="",
            )
        except Exception as e:
            logger.warning(f"[REDIS] Failed to clear pending decision for rep {self._rep_id}: {e}")

    def _get_twilio_client(self) -> Client:
        """Get or create Twilio client."""
        if self._twilio_client is None:
            self._twilio_client = Client(
                settings.TWILIO_ACCOUNT_SID,
                settings.TWILIO_AUTH_TOKEN
            )
        return self._twilio_client

    @contextmanager
    def _db_session_scope(self):
        """
        Context manager for database sessions.
        Ensures proper cleanup and prevents connection pool exhaustion.

        Usage:
            with self._db_session_scope() as session:
                # do database operations
        """
        session = get_unscoped_session()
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

        Caches in Redis (7-day TTL) shared across all workers + ECS tasks.
        """
        # Use configured voice ID or the one passed in
        voice_id = voice_id or settings.ELEVENLABS_VOICE_ID

        cache_key = hashlib.md5(f"{voice_id}:{text}".encode()).hexdigest()
        cached = _audio_cache_get(cache_key)
        if cached is not None:
            logger.info(f"Using cached audio for: {text[:30]}...")
            return cached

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

            # Cache the result (fails open — TTS still works if Redis is down)
            _audio_cache_set(cache_key, audio_bytes)
            logger.info(f"Generated ElevenLabs audio ({voice_id}): {text[:30]}... ({len(audio_bytes)} bytes)")

            return audio_bytes

        except Exception as e:
            logger.error(f"ElevenLabs audio generation failed: {e}")
            return None

    def get_cached_audio(self, text: str, voice_id: Optional[str] = None) -> Optional[bytes]:
        """Get or generate cached audio for a message."""
        voice_id = voice_id or settings.ELEVENLABS_VOICE_ID
        cache_key = hashlib.md5(f"{voice_id}:{text}".encode()).hexdigest()
        cached = _audio_cache_get(cache_key)
        if cached is not None:
            return cached
        return self._generate_elevenlabs_audio(text, voice_id)

    # =========================================================================
    # State Management
    # =========================================================================

    def get_state(self) -> DialerState:
        """Get current dialer state from Redis (single source of truth).

        Detects stalled loops: if status is 'running' but the loop heartbeat
        is >30s stale, marks the state as 'stalled' so the frontend can recover.
        """
        if self._rep_id:
            try:
                redis_state = self._store.get_state(self._rep_id)
                # DEBUG: trace what get_state returns for rep 33
                if self._rep_id == 33:
                    if redis_state:
                        print(f"[DEBUG-33] get_state: redis={redis_state.status.value}, is_paused={redis_state.is_paused}", flush=True)
                    else:
                        print(f"[DEBUG-33] get_state: redis returned None, falling back to in-memory status={self._state.status.value}", flush=True)
                if redis_state:
                    # Augment with live counts
                    redis_state.queued_leads = len(self._lead_queue)
                    redis_state.active_calls = self._store.get_active_calls_count(self._rep_id)

                    # Detect stalled loop: status says running but heartbeat is stale
                    # Only trigger if heartbeat exists AND is stale for >60s
                    # (avoids false positive during startup before first heartbeat writes)
                    if redis_state.status == DialerStatus.RUNNING:
                        hb_age = self._store.get_loop_heartbeat_age(self._rep_id)
                        if hb_age is not None and hb_age > 60:
                            logger.warning(f"[STALL] Loop heartbeat stale ({hb_age:.0f}s) for rep {self._rep_id} — marking stalled")
                            redis_state.status = DialerStatus.STOPPED
                            redis_state.is_paused = False
                            # Write stopped state to Redis so the stale session is
                            # cleaned up persistently.  Without this, every subsequent
                            # poll re-triggers the stall log and the dialing loop
                            # (if still alive on another instance) never sees "stopped".
                            try:
                                self._store.update_state_fields(
                                    self._rep_id,
                                    status=DialerStatus.STOPPED,
                                    is_paused=False,
                                )
                                self._store.force_release_session(self._rep_id)
                            except Exception:
                                pass  # Best-effort — the return value is already correct

                    return redis_state
            except Exception as e:
                logger.warning(f"[REDIS] Failed to get state for rep {self._rep_id}: {e}")
        # Fallback to in-memory (startup / Redis unavailable)
        self._state.queued_leads = len(self._lead_queue)
        return self._state

    def get_config(self) -> DialerConfig:
        """Get current dialer config."""
        return self._config

    def update_config(self, config: DialerConfig) -> DialerConfig:
        """Update dialer configuration."""
        # Sync CTM queue number from config to instance variable
        if config.ctm_queue_number is not None:
            self._ctm_queue_number = config.ctm_queue_number or None
        self._config = config
        logger.info(f"Dialer config updated: {config.dict()}")
        return self._config

    def _append_to_call_history(self, call: DialerCall):
        """Push a completed call to Redis history (single source of truth)."""
        if self._rep_id:
            try:
                self._store.push_call_history(self._rep_id, call)
            except Exception as e:
                logger.warning(f"[REDIS] Failed to push call history: {e}")

    # =========================================================================
    # Age-Based Configuration (Single-Agent Model)
    # =========================================================================

    def _get_age_group_for_lead(self, age_hours: float) -> str:
        """Get age group from config file based on lead age."""
        return get_age_group_for_lead(age_hours)

    def _get_max_attempts_for_age(self, age_hours: float) -> int:
        """Get max attempts from config file based on lead age."""
        age_group = get_age_group_for_lead(age_hours)
        return get_max_attempts_for_age_group(age_group)

    def _get_retry_cadence_for_age(self, age_hours: float) -> List[int]:
        """Get retry cadence from config file based on lead age."""
        age_group = get_age_group_for_lead(age_hours)
        return get_retry_cadence_for_age_group(age_group)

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

        # Calculate age group info (single-agent model) with proper timezone handling
        from datetime import timezone as tz
        lead_age_hours = 0
        now_utc = datetime.now(tz.utc)
        if db_lead.created_at:
            lead_created = db_lead.created_at
            # Ensure created_at is timezone-aware for accurate comparison
            if lead_created.tzinfo is None:
                lead_created = lead_created.replace(tzinfo=tz.utc)
            lead_age_hours = (now_utc - lead_created).total_seconds() / 3600

        age_group = self._get_age_group_for_lead(lead_age_hours)
        agent_id = 1  # Single agent model - always agent 1
        agent_name = f"Age Group: {age_group.title()}"
        retry_step = self._get_retry_step_description(lead_age_hours, db_lead.attempts or 0)

        # Calculate dynamic max_attempts based on lead age group
        dynamic_max_attempts = get_max_attempts_for_age_group(age_group)
        daily_target = get_daily_target_for_age_group(age_group)

        # Determine attempts_today — reset to 0 if last attempt was not today
        today = datetime.utcnow().date()
        attempts_today = db_lead.attempts_today or 0
        if db_lead.last_attempt_date != today:
            attempts_today = 0

        return DialerLead(
            id=str(db_lead.id),
            phone_number=db_lead.phone_number,
            name=db_lead.full_name,
            area_code=area_code,
            state=db_lead.state,
            status=status,
            attempts=db_lead.attempts or 0,
            max_attempts=dynamic_max_attempts,
            attempts_today=attempts_today,
            daily_target=daily_target,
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
            # CRITICAL: Include created_at for retry cadence calculations
            created_at=db_lead.created_at or datetime.utcnow(),
            # Salesforce integration (for direct link to SF Lead record)
            salesforce_lead_id=db_lead.salesforce_lead_id,
            salesforce_instance_url=db_lead.salesforce_instance_url,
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
            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format: {lead_id}")
                return False

            with self._db_session_scope() as db:
                query = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int)
                if self._organization_id:
                    query = query.filter(PowerDialerLead.organization_id == self._organization_id)
                db_lead = query.first()

                if not db_lead:
                    logger.warning(f"Lead {lead_id} not found in database")
                    return False

                db_lead.dialer_status = dialer_status
                db_lead.updated_at = datetime.utcnow()
                # commit happens automatically in context manager

            logger.info(f"Updated lead {lead_id} status to: {dialer_status}")
            return True

        except Exception as e:
            logger.error(f"Failed to update lead {lead_id} in database: {e}")
            return False

    def _recover_stale_calling_leads(self) -> int:
        """
        Recovery: Reset leads stuck in 'calling' status for >120 seconds.

        This handles edge cases where _place_call() claimed a lead but the process
        crashed or an exception was missed before the call was placed.
        Only recovers leads assigned to this rep to avoid interfering with other reps.
        """
        try:
            cutoff = datetime.utcnow() - timedelta(seconds=120)
            with self._db_session_scope() as db:
                filters = [
                    PowerDialerLead.dialer_status == 'calling',
                    PowerDialerLead.updated_at < cutoff,
                    PowerDialerLead.last_connected_rep_id == self._rep_id,
                ]
                if self._organization_id:
                    filters.append(PowerDialerLead.organization_id == self._organization_id)

                result = db.execute(
                    update(PowerDialerLead)
                    .where(*filters)
                    .values(dialer_status='new', updated_at=datetime.utcnow())
                )
                count = result.rowcount

            if count > 0:
                logger.warning(f"[RECOVERY] Reset {count} stale 'calling' leads for rep {self._rep_id}")
            return count
        except Exception as e:
            logger.error(f"[RECOVERY] Failed to recover stale calling leads: {e}")
            return 0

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
            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format: {lead_id}")
                return False

            attempts_value = None  # Track for logging outside context
            with self._db_session_scope() as db:
                query = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int)
                if self._organization_id:
                    query = query.filter(PowerDialerLead.organization_id == self._organization_id)
                db_lead = query.first()

                if not db_lead:
                    logger.warning(f"Lead {lead_id} not found in database")
                    return False

                # Update status
                if dialer_status:
                    db_lead.dialer_status = dialer_status

                # Update outcome
                if outcome:
                    db_lead.last_outcome = outcome

                # Increment attempts (cumulative + per-day)
                if increment_attempts:
                    db_lead.attempts = (db_lead.attempts or 0) + 1
                    db_lead.last_call_at = datetime.utcnow()

                    # Per-day attempts: reset to 1 if new day, else increment
                    today = datetime.utcnow().date()
                    if db_lead.last_attempt_date != today:
                        db_lead.attempts_today = 1
                        db_lead.last_attempt_date = today
                    else:
                        db_lead.attempts_today = (db_lead.attempts_today or 0) + 1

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
                attempts_value = db_lead.attempts
                # commit happens automatically in context manager

            log_parts = [f"Updated lead {lead_id}"]
            if dialer_status:
                log_parts.append(f"status={dialer_status}")
            if outcome:
                log_parts.append(f"outcome={outcome}")
            if increment_attempts:
                log_parts.append(f"attempts={attempts_value}")
            if next_retry_at:
                log_parts.append(f"retry={next_retry_at.strftime('%H:%M:%S')}")

            logger.info(" ".join(log_parts))
            return True

        except Exception as e:
            logger.error(f"Failed to update lead {lead_id} in database: {e}")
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
            # Convert lead_id to integer
            try:
                lead_id_int = int(lead_id)
            except ValueError:
                logger.error(f"Invalid lead_id format for claim: {lead_id}")
                return False

            with self._db_session_scope() as db:
                # Atomic UPDATE with WHERE clause - only succeeds if lead is still claimable
                # 'scheduled' is included for delayed retry calls (status was set to scheduled to prevent race condition)
                claim_filters = [
                    PowerDialerLead.id == lead_id_int,
                    PowerDialerLead.dialer_status.in_(['new', 'retry', 'queued', 'scheduled']),
                ]
                if self._organization_id:
                    claim_filters.append(PowerDialerLead.organization_id == self._organization_id)
                result = db.execute(
                    update(PowerDialerLead)
                    .where(*claim_filters)
                    .values(
                        dialer_status='calling',
                        last_connected_rep_id=self._rep_id,
                        updated_at=datetime.utcnow()
                    )
                )
                # commit happens automatically in context manager
                rowcount = result.rowcount

            if rowcount == 1:
                logger.info(f"[CLAIM] Successfully claimed lead {lead_id} for calling")
                return True
            else:
                logger.info(f"[CLAIM] Lead {lead_id} already claimed by another rep (rowcount={rowcount})")
                return False

        except Exception as e:
            logger.error(f"[CLAIM] Failed to claim lead {lead_id}: {e}")
            return False

    def get_next_leads_from_db(self, count: int = 1) -> List[DialerLead]:
        """
        Get leads for calling based on rep's selected age group.

        Simplified single-agent model:
        - No agent_id parameter needed
        - Queries leads based on rep's selected age group
        - Returns leads ready to be called

        Args:
            count: Number of leads to retrieve (typically 1 for single-call model)

        Returns:
            List of DialerLead objects ready to be called
        """
        from app.config.agent_cadences import AGE_GROUP_CONFIGS

        leads = []

        try:
            now = datetime.utcnow()

            with self._db_session_scope() as db:
                # Get max attempts based on selected age group
                # For max_attempts, use the most permissive config among selected groups
                age_group_config = None
                if "all" not in self._selected_age_groups:
                    for ag in self._selected_age_groups:
                        cfg = AGE_GROUP_CONFIGS.get(ag)
                        if cfg and (age_group_config is None or cfg["max_attempts"] > age_group_config["max_attempts"]):
                            age_group_config = cfg

                # Fetch extra leads to account for timezone/blocked filtering
                fetch_count = count * 20

                # Use created_time (from Meta Ads) with fallback to created_at for age calculation
                effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)
                lead_age_hours = func.extract('epoch', now - effective_created) / 3600

                # Dynamic max_attempts based on lead age (CUMULATIVE caps):
                # - New (0-24h): 4 attempts (aggressive same-day)
                # - Recent (1-7 days): 22 cumulative (4 + 3/day × 6 days)
                # - Stale (7-30 days): 45 cumulative (22 + 1/day × 23 days)
                dynamic_max_attempts = case(
                    (lead_age_hours < 24, 4),       # New leads: 4 attempts
                    (lead_age_hours < 168, 22),     # Recent leads: 3 calls/day for 6 days
                    (lead_age_hours < 720, 45),     # Stale leads: 1 call/day for 23 more days
                    else_=45                        # Beyond 30 days: stop calling
                )

                # Per-day attempt target based on lead age:
                # - New (0-24h): 4 attempts allowed (all in one day anyway)
                # - Recent (1-7 days): 3 calls/day
                # - Stale (7-30 days): 1 call/day
                daily_target = case(
                    (lead_age_hours < 24, 4),
                    (lead_age_hours < 168, 3),
                    else_=1,
                )

                today = now.date()

                # Build base filters
                base_filters = [
                    # Must belong to this organization
                    PowerDialerLead.organization_id == self._organization_id,

                    # Must be callable status:
                    # - 'new' or 'retry' are immediately callable
                    # - 'scheduled' leads are callable when their next_retry_at time has passed
                    or_(
                        PowerDialerLead.dialer_status.in_(['new', 'retry']),
                        and_(
                            PowerDialerLead.dialer_status == 'scheduled',
                            PowerDialerLead.next_retry_at <= now
                        )
                    ),

                    # Must be ready to call (for new/retry leads)
                    or_(
                        PowerDialerLead.attempts == 0,  # Reset leads are always ready
                        PowerDialerLead.next_retry_at.is_(None),
                        PowerDialerLead.next_retry_at <= now
                    ),

                    # Brand-new leads must age >=15 min before they're dialable.
                    # Retry/scheduled leads have their own cadence (next_retry_at) and bypass this.
                    or_(
                        PowerDialerLead.dialer_status != 'new',
                        func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)
                            <= now - timedelta(minutes=15),
                    ),

                    # Defense-in-depth: only NULL/Open/Attempted Contact/Long Term Follow Up
                    # leads are dialable. The SF webhook should already enforce this
                    # (any other status soft-removes the lead). Use direct in_() so
                    # the existing index on sf_status_override is used — wrapping in
                    # func.lower() forces a seq scan and broke prod once.
                    or_(
                        PowerDialerLead.sf_status_override.is_(None),
                        PowerDialerLead.sf_status_override.in_(
                            ['Open', 'Attempted Contact', 'Long Term Follow Up']
                        ),
                    ),

                    # Must not have exhausted attempts - use dynamic max based on lead age
                    or_(
                        PowerDialerLead.attempts < dynamic_max_attempts,
                        PowerDialerLead.attempts.is_(None)
                    ),

                    # Must not have hit daily target:
                    # - If last_attempt_date != today (fresh day), eligible regardless of attempts_today
                    # - If same day, attempts_today must be < daily_target
                    or_(
                        PowerDialerLead.last_attempt_date.is_(None),
                        PowerDialerLead.last_attempt_date != today,
                        func.coalesce(PowerDialerLead.attempts_today, 0) < daily_target,
                    ),

                    # Filter for leads still in dialer (treat NULL as True - default for new leads)
                    or_(PowerDialerLead.keep_in_dialer == True, PowerDialerLead.keep_in_dialer.is_(None)),
                ]

                # Filter by selected age group(s) if not 'all'
                # Supports multi-select: builds OR across multiple age group time ranges
                selected = self._selected_age_groups
                if "all" not in selected:
                    age_range_filters = []
                    for ag in selected:
                        ag_config = AGE_GROUP_CONFIGS.get(ag)
                        if not ag_config:
                            continue
                        group_age_min_hours = ag_config["age_min_hours"]
                        group_age_max_hours = ag_config["age_max_hours"]

                        if group_age_max_hours != float('inf'):
                            min_created = now - timedelta(hours=group_age_max_hours)
                        else:
                            min_created = datetime.min
                        max_created = now - timedelta(hours=group_age_min_hours)

                        age_range_filters.append(
                            and_(effective_created >= min_created, effective_created < max_created)
                        )

                    if age_range_filters:
                        base_filters.append(or_(*age_range_filters))
                        logger.info(f"[DIALER] Filtering by age groups {selected} using created_time")

                # Per-rep filtering: Only get leads from rep's assigned facilities
                if self._rep_id:
                    assigned_facilities = self.get_facilities_for_rep(self._rep_id)

                    if assigned_facilities:
                        base_filters.append(
                            PowerDialerLead.facility_name.in_(assigned_facilities)
                        )
                    else:
                        logger.error(f"Rep {self._rep_id} has no facilities assigned - cannot dial")
                        raise ValueError(
                            f"Rep {self._rep_id} has no facilities assigned. "
                            "Please contact your administrator to assign facilities before dialing."
                        )

                # Hard gate: exclude leads whose facility is currently disabled.
                # The unassign-on-disable cascade in the facilities admin route
                # already removes the assignment, but the in-memory
                # `_facility_assignments` cache only reloads when the rep
                # restarts their session — so a freshly-disabled facility's
                # leads could still appear in the queue. This SQL-side filter
                # closes that window and also covers unassigned-lead
                # (assigned_rep_id IS NULL) routing. NOT EXISTS over the
                # disabled-facility set keeps the index on
                # power_dialer_leads.facility_name usable.
                if self._organization_id:
                    disabled_facility_names = db.query(FacilityDB.name).filter(
                        FacilityDB.organization_id == self._organization_id,
                        FacilityDB.is_active == False,
                    ).subquery()
                    base_filters.append(
                        ~PowerDialerLead.facility_name.in_(
                            db.query(disabled_facility_names.c.name)
                        )
                    )

                    # Filter by lead assignment (assigned to this rep OR unassigned)
                    base_filters.append(
                        or_(
                            PowerDialerLead.assigned_rep_id == self._rep_id,
                            PowerDialerLead.assigned_rep_id.is_(None)
                        )
                    )

                # Use created_time (Meta Ads submission) with fallback to created_at for sorting
                effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)

                # Query leads with row-level locking
                db_leads = db.query(PowerDialerLead).filter(
                    and_(*base_filters)
                ).order_by(
                    # Prioritize assigned leads over unassigned
                    case(
                        (PowerDialerLead.assigned_rep_id == self._rep_id, 0) if self._rep_id else (PowerDialerLead.id > 0, 0),
                        else_=1
                    ),
                    # Group into two tiers: ready-now (tier 0) vs not-yet-ready (tier 1)
                    # Ready-now includes: new leads (NULL next_retry_at) AND retries whose time has passed
                    case(
                        (PowerDialerLead.next_retry_at.is_(None), 0),        # New leads = ready now
                        (PowerDialerLead.next_retry_at <= now, 0),           # Past retries = ready now
                        else_=1                                               # Future retries (shouldn't appear due to filters, but safe fallback)
                    ),
                    # Prioritize leads with fewer attempts (0-attempt leads first)
                    func.coalesce(PowerDialerLead.attempts, 0).asc(),
                    # Within same attempt count, newest leads first by ACTUAL lead age (created_time)
                    effective_created.desc()
                ).with_for_update(skip_locked=True).limit(fetch_count).all()

                if db_leads:
                    status_counts = {}
                    zero_attempt_count = 0
                    for l in db_leads:
                        status_counts[l.dialer_status] = status_counts.get(l.dialer_status, 0) + 1
                        if (l.attempts or 0) == 0:
                            zero_attempt_count += 1
                    logger.info(
                        f"[DIALER] Found {len(db_leads)} candidate leads (need {count}): "
                        f"statuses={status_counts}, zero_attempts={zero_attempt_count}"
                    )
                    print(
                        f"[DIALER] Query returned {len(db_leads)} leads: "
                        f"statuses={status_counts}, zero_attempts={zero_attempt_count}",
                        flush=True
                    )
                else:
                    logger.info(f"[DIALER] No leads found for age groups {self._selected_age_groups}")

                # DON'T mark all fetched leads as 'queued' upfront - only mark the ones we return
                # This fixes a critical bug where extra leads got stuck in 'queued' status forever

                # Convert and validate each lead - collect IDs of leads we'll actually use
                leads_to_claim = []
                for db_lead in db_leads:
                    if len(leads) >= count:
                        break

                    # Skip the lead we just called if other options exist
                    # This prevents calling the same lead back-to-back
                    if (self._last_called_lead_id and
                        db_lead.id == self._last_called_lead_id and
                        len(db_leads) > len(leads) + 1):
                        logger.debug(f"Skipping last-called lead {db_lead.id} - round-robin rotation")
                        continue

                    # Skip blocked numbers — check Redis (shared across all instances)
                    # Falls back to local cache for speed, Redis is source of truth
                    is_blocked = (db_lead.phone_number in self._blocked_numbers or
                                  (self._rep_id and self._store.is_number_blocked(self._rep_id, db_lead.phone_number)))
                    if is_blocked:
                        from app.core.pii_masking import mask_phone
                        reason = self._blocked_numbers.get(db_lead.phone_number) or self._store.get_blocked_reason(self._rep_id, db_lead.phone_number) or "unknown"
                        logger.debug(f"Skipping blocked number: {mask_phone(db_lead.phone_number)} (reason: {reason})")
                        continue

                    # Check calling hours compliance
                    calling_info = get_calling_hours_info(db_lead.state)
                    if not calling_info['can_call']:
                        logger.debug(
                            f"[TIMEZONE] Skipping lead {db_lead.phone_number} - {calling_info['reason']}"
                        )
                        continue

                    # This lead is valid - add to list and convert
                    leads_to_claim.append(db_lead.id)
                    dialer_lead = self._convert_db_lead_to_dialer_lead(db_lead)
                    leads.append(dialer_lead)

                # NOW mark only the leads we're actually returning as 'queued'
                if leads_to_claim:
                    db.query(PowerDialerLead).filter(
                        PowerDialerLead.id.in_(leads_to_claim)
                    ).update(
                        {"dialer_status": "queued", "updated_at": datetime.utcnow()},
                        synchronize_session=False
                    )
                    # commit happens automatically in context manager
                    logger.info(f"[DIALER] Claimed {len(leads_to_claim)} leads: {leads_to_claim}")

            return leads

        except Exception as e:
            logger.error(f"Failed to get leads: {e}")
            return []

    def get_next_lead_from_db(self) -> Optional[DialerLead]:
        """
        Get next lead with age-based priority queue (newest first).

        Priority: NEWEST LEADS FIRST (created_at DESC)
        - Fresh leads always get priority over older leads
        - Each lead follows its age-appropriate attempt cadence
        - Leads must be ready to call (next_retry_at <= NOW or NULL)

        Agent Assignment by Age:
        - New:    0-24 hours,   5 attempts max
        - Recent: 24-72 hours,  8 cumulative attempts
        - Older:  72-168 hours, 11 cumulative attempts
        - Stale:  168+ hours,   13 cumulative attempts

        Excludes:
        - Leads already contacted, blocked, or invalid
        - Leads that have exceeded max_attempts for their current age
        - Phone numbers in DNC/blocked list
        """
        try:
            now = datetime.utcnow()

            with self._db_session_scope() as db:
                # Use created_time (Meta Ads submission) with fallback to created_at
                effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)

                lead_age_hours = func.extract('epoch', now - effective_created) / 3600

                # Build dynamic max_attempts based on age (CUMULATIVE caps)
                # New (0-24h): 5, Recent (24-72h): 8, Older (72-168h): 11, Stale (168h+): 13
                max_attempts_for_age = case(
                    (lead_age_hours < 24, 5),       # New: 5 cumulative
                    (lead_age_hours < 72, 8),       # Recent: 8 cumulative
                    (lead_age_hours < 168, 11),     # Older: 11 cumulative
                    else_=13                        # Stale: 13 cumulative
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

                    # Brand-new leads must age >=15 min before they're dialable.
                    # Retry leads bypass this (they've already been worked).
                    or_(
                        PowerDialerLead.dialer_status != 'new',
                        func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)
                            <= now - timedelta(minutes=15),
                    ),

                    # Defense-in-depth: only NULL/Open/Attempted Contact/Long Term Follow Up
                    # leads are dialable. Mirrors the equivalent guard in
                    # get_next_leads_from_db; direct in_() preserves index usage.
                    or_(
                        PowerDialerLead.sf_status_override.is_(None),
                        PowerDialerLead.sf_status_override.in_(
                            ['Open', 'Attempted Contact', 'Long Term Follow Up']
                        ),
                    ),

                    # Must not have exhausted attempts for current age bracket
                    or_(
                        PowerDialerLead.attempts < max_attempts_for_age,
                        PowerDialerLead.attempts.is_(None)
                    ),

                    # Filter for leads still in dialer (treat NULL as True - default for new leads)
                    or_(PowerDialerLead.keep_in_dialer == True, PowerDialerLead.keep_in_dialer.is_(None))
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

                # Hard gate: exclude leads whose facility is currently disabled.
                # Mirrors the filter in get_next_leads_from_db — see the comment
                # there for the in-memory-cache staleness window this closes.
                if self._organization_id:
                    disabled_facility_names = db.query(FacilityDB.name).filter(
                        FacilityDB.organization_id == self._organization_id,
                        FacilityDB.is_active == False,
                    ).subquery()
                    filters.append(
                        ~PowerDialerLead.facility_name.in_(
                            db.query(disabled_facility_names.c.name)
                        )
                    )

                # Query with priority: fewest attempts first, then newest
                # Use FOR UPDATE SKIP LOCKED to prevent race condition
                # Fetch a batch of leads to filter by calling hours (avoids infinite recursion)
                db_leads = db.query(PowerDialerLead).filter(
                    and_(*filters)
                ).order_by(
                    # PRIMARY SORT: Fewest attempts first (0-attempt leads prioritized)
                    func.coalesce(PowerDialerLead.attempts, 0).asc(),
                    # SECONDARY SORT: Newest first by ACTUAL lead age (created_time), not DB insert time
                    effective_created.desc()
                ).with_for_update(skip_locked=True).limit(100).all()  # Fetch batch to filter by timezone

                if not db_leads:
                    return None

                # Find first lead that passes all checks (blocked, timezone, attempts)
                db_lead = None
                for candidate in db_leads:
                    # Check if phone number is blocked (but don't persist - just skip)
                    # This prevents one blocked lead from cascading to block all leads with same phone
                    if candidate.phone_number in self._blocked_numbers:
                        logger.debug(f"Skipping blocked number from DB: {mask_phone(candidate.phone_number)} (reason: {self._blocked_numbers.get(candidate.phone_number)})")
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
                # commit happens automatically in context manager

                # Calculate actual age for this lead
                lead_age_hours_actual = (now - db_lead.created_at).total_seconds() / 3600
                max_for_age = self._get_max_attempts_for_age(lead_age_hours_actual)
                age_group = self._get_age_group_for_lead(lead_age_hours_actual)

                # Check if max attempts exceeded for current age
                if db_lead.attempts and db_lead.attempts >= max_for_age:
                    logger.info(
                        f"Lead {db_lead.phone_number} exhausted for age group {age_group} "
                        f"(age: {lead_age_hours_actual:.1f}h, attempts: {db_lead.attempts}/{max_for_age})"
                    )
                    # Mark as not_interested (gave up for now)
                    # Note: This call uses its own session scope
                    pass  # Will be handled after context exits

                # Convert to DialerLead (capture data before context exits)
                dialer_lead = self._convert_db_lead_to_dialer_lead(db_lead)
                lead_attempts = db_lead.attempts
                lead_phone = db_lead.phone_number

            # Handle max attempts exceeded case (outside of context manager)
            if db_lead and db_lead.attempts and db_lead.attempts >= max_for_age:
                self._update_lead_status_in_db(str(db_lead.id), 'not_interested')
                # Recursively get next lead
                return self.get_next_lead_from_db()

            # NOTE: Status already set to 'queued' atomically above
            logger.info(
                f"[{age_group.upper()}] Retrieved lead {lead_phone} "
                f"(age: {lead_age_hours_actual:.1f}h, "
                f"attempts: {lead_attempts or 0}/{max_for_age})"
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
                logger.info(f"Skipping blocked number: {mask_phone(lead.phone_number)}")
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
            logger.info(f"Lead {mask_phone(lead.phone_number)} retry ready, added to queue")

        # Now get next lead from queue
        while self._lead_queue:
            lead = self._lead_queue.popleft()

            # Skip blocked numbers
            if lead.phone_number in self._blocked_numbers:
                logger.info(f"Skipping blocked number: {mask_phone(lead.phone_number)}")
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
        import sys
        try:
            now = datetime.utcnow()
            cutoff_time = now - timedelta(minutes=5)

            with self._db_session_scope() as db:
                # Org filter for all stuck-lead queries
                org_filter = [PowerDialerLead.organization_id == self._organization_id] if self._organization_id else []

                # Find all leads stuck in intermediate states:
                # - calling/queued/connected: stuck for more than 5 minutes
                # - scheduled: retry time has passed (async task lost on restart)
                stuck_leads = db.query(PowerDialerLead).filter(
                    and_(
                        or_(
                            and_(
                                PowerDialerLead.dialer_status.in_(['calling', 'queued', 'connected']),
                                PowerDialerLead.updated_at < cutoff_time,
                            ),
                            and_(
                                PowerDialerLead.dialer_status == 'scheduled',
                                PowerDialerLead.next_retry_at <= now,
                            ),
                        ),
                        *org_filter
                    )
                ).limit(1000).all()

                if not stuck_leads:
                    sys.stderr.write("[CLEANUP] No stuck leads found\n")
                    sys.stderr.flush()
                    logger.info("[STARTUP] No stuck leads found")
                    return 0

                # Reset each stuck lead
                sys.stderr.write(f"[CLEANUP] Found {len(stuck_leads)} stuck leads - resetting to 'new'\n")
                sys.stderr.flush()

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
                # commit happens automatically in context manager

            sys.stderr.write(f"[CLEANUP] Successfully reset {reset_count} stuck leads to 'new' status\n")
            sys.stderr.flush()
            logger.info(f"[STARTUP] Reset {reset_count} stuck leads to 'new' status")
            return reset_count

        except Exception as e:
            logger.error(f"[STARTUP] Failed to cleanup stuck leads: {e}")
            return 0

    async def start(self, config: Optional[DialerConfig] = None) -> DialerState:
        """Start the auto-dialer."""
        if config:
            self._config = config

        # ALWAYS clean up stuck leads first, even if dialer is already running
        # This ensures stuck leads get recovered regardless of session state
        stuck_count = self._cleanup_stuck_leads()
        if stuck_count > 0:
            logger.info(f"[STARTUP] Recovered {stuck_count} stuck leads")

        # Only skip if dialer is truly running (status + live loop task)
        loop_alive = self._dialing_task is not None and not self._dialing_task.done()
        if self._state.status == DialerStatus.RUNNING and loop_alive:
            logger.warning("Dialer already running")
            return self._state
        # If status says RUNNING but loop is dead, reset and allow restart
        if self._state.status == DialerStatus.RUNNING and not loop_alive:
            logger.warning(f"Dialer status was RUNNING but loop is dead — allowing restart")
            self._state.status = DialerStatus.STOPPED

        # Reload facility assignments from database to get latest changes
        # This ensures that facilities assigned after the service was created are visible
        try:
            self._load_facility_assignments_from_db()
        except Exception as e:
            logger.warning(f"Could not reload facility assignments: {e}")

        # Clear and reload blocked numbers from database to get fresh state
        # This prevents stale in-memory blocked numbers from previous sessions
        try:
            self._blocked_numbers.clear()
            self._load_blocked_numbers_from_db()
            logger.info(f"[STARTUP] Reloaded {len(self._blocked_numbers)} blocked numbers")
        except Exception as e:
            logger.warning(f"Could not reload blocked numbers: {e}")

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

        now = datetime.utcnow()
        self._state.status = DialerStatus.RUNNING
        self._state.is_paused = False
        self._state.started_at = now
        self._state.paused_at = None

        # Register session in Redis and claim ownership
        if self._rep_id:
            self._store.register_session(
                self._rep_id, self._rep_name,
                self._organization_id, self._session_db_id,
            )
            # Force-release any stale lease from a previous instance before claiming
            self._store.force_release_session(self._rep_id)
            # Clear stale heartbeat so get_state() doesn't falsely detect a stall
            self._store.set_loop_heartbeat(self._rep_id)
            # Seed client heartbeat so the loop's stale-client check has fresh
            # baseline (otherwise a freshly started loop could trip its own
            # auto-stop before the frontend's first /my/status poll arrives).
            self._store.set_client_heartbeat(self._rep_id)
            if not self._store.try_claim_session(self._rep_id, self._instance_id):
                logger.error(f"[REDIS] Failed to claim session for rep {self._rep_id} even after force-release")
            self._store.set_config(self._rep_id, self._config)
            # Write initial state to Redis (source of truth)
            self._store.update_state_fields(
                self._rep_id,
                status=DialerStatus.RUNNING,
                is_paused=False,
                rep_available=True,
                started_at=now,
                paused_at="",
                completed_today=0,
                transferred_today=0,
                no_answers_today=0,
            )

        # Start the dialing loop - add to _background_tasks to keep it alive
        self._dialing_task = asyncio.create_task(self._dialing_loop())
        self._background_tasks.add(self._dialing_task)
        self._dialing_task.add_done_callback(self._background_tasks.discard)

        # Sync to database and broadcast status
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_started")

        logger.info(f"Auto-dialer started{f' for rep {self._rep_id}' if self._rep_id else ''}")

        # Track session event for analytics
        if self._rep_id and self._session_db_id:
            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.log_session_event(
                        session_id=self._session_db_id,
                        rep_id=self._rep_id,
                        event_type='start',
                        previous_status=None,
                        new_status='running',
                        previous_availability=None,
                        new_availability=True,
                        triggered_by='user',
                        organization_id=self._organization_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"Failed to log session start event: {e}")

        return self._state

    async def stop(self) -> DialerState:
        """Stop the auto-dialer completely."""
        # Capture previous status before changing state (for analytics)
        previous_status = self._state.status.value if self._state.status else None
        previous_availability = not self._state.is_paused
        session_started_at = self._state.started_at

        self._state.status = DialerStatus.STOPPED
        self._state.is_paused = False
        self._state.rep_available = True

        # Cancel dialing task
        if self._dialing_task:
            self._dialing_task.cancel()
            self._dialing_task = None

        # Reset last-called tracking
        self._last_called_lead_id = None
        self._last_call_time = None

        # Write stopped state to Redis (keep state hash so polls see STOPPED)
        if self._rep_id:
            self._store.update_state_fields(
                self._rep_id,
                status=DialerStatus.STOPPED,
                is_paused=False,
                rep_available=True,
            )
            self._store.force_release_session(self._rep_id)
        # Sync to database and broadcast status
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_stopped")

        logger.info(f"Auto-dialer stopped{f' for rep {self._rep_id}' if self._rep_id else ''}")

        # Track session stop event for analytics
        if self._rep_id and self._session_db_id:
            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.log_session_event(
                        session_id=self._session_db_id,
                        rep_id=self._rep_id,
                        event_type='stop',
                        previous_status=previous_status,
                        new_status='stopped',
                        previous_availability=previous_availability,
                        new_availability=True,
                        triggered_by='user',
                        organization_id=self._organization_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"Failed to log session stop event: {e}")

        # Update session time in daily stats
        if self._rep_id and session_started_at:
            try:
                from app.models.sqlalchemy_models import RepDailyStatsDB, RepSessionEventDB
                from sqlalchemy.dialects.postgresql import insert

                now = datetime.utcnow()
                session_duration = int((now - session_started_at).total_seconds())
                stat_date = session_started_at.date()

                # Calculate paused time from session events for this session
                with SessionLocal() as analytics_db:
                    paused_time = 0
                    pause_events = analytics_db.query(RepSessionEventDB).filter(
                        RepSessionEventDB.session_id == self._session_db_id,
                        RepSessionEventDB.event_type.in_(['pause', 'resume']),
                    ).order_by(RepSessionEventDB.event_timestamp).all()

                    last_pause_at = None
                    for evt in pause_events:
                        # Strip timezone info to match naive UTC used throughout
                        evt_time = evt.event_timestamp.replace(tzinfo=None) if evt.event_timestamp and evt.event_timestamp.tzinfo else evt.event_timestamp
                        if evt.event_type == 'pause':
                            last_pause_at = evt_time
                        elif evt.event_type == 'resume' and last_pause_at:
                            paused_time += int((evt_time - last_pause_at).total_seconds())
                            last_pause_at = None

                    # If currently paused when stopping, count that too
                    if last_pause_at:
                        paused_time += int((now - last_pause_at).total_seconds())

                    available_time = session_duration - paused_time

                    # UPSERT into rep_daily_stats
                    stmt = insert(RepDailyStatsDB).values(
                        rep_id=self._rep_id,
                        stat_date=stat_date,
                        total_session_time_seconds=session_duration,
                        total_available_time_seconds=available_time,
                        total_paused_time_seconds=paused_time,
                        login_count=1,
                        organization_id=self._organization_id,
                    ).on_conflict_do_update(
                        index_elements=['rep_id', 'stat_date'],
                        set_={
                            'total_session_time_seconds': RepDailyStatsDB.total_session_time_seconds + session_duration,
                            'total_available_time_seconds': RepDailyStatsDB.total_available_time_seconds + available_time,
                            'total_paused_time_seconds': RepDailyStatsDB.total_paused_time_seconds + paused_time,
                            'login_count': RepDailyStatsDB.login_count + 1,
                            'updated_at': now,
                        }
                    )
                    analytics_db.execute(stmt)
                    analytics_db.commit()
                    logger.info(f"[SESSION-TIME] Rep {self._rep_id} session: {session_duration}s total, {available_time}s available, {paused_time}s paused")
            except Exception as e:
                logger.error(f"Failed to update session time: {e}")

        return self._state

    async def pause(self) -> DialerState:
        """Pause the dialer (stop making new calls).

        Works cross-instance: checks Redis (source of truth) to verify the
        dialer is active before pausing. The dialing loop on whichever ECS
        instance owns it reads is_paused from Redis every iteration.
        """
        # Check Redis state to reject pause if already stopped
        if self._rep_id:
            redis_state = self._store.get_state(self._rep_id)
            if redis_state and redis_state.status == DialerStatus.STOPPED:
                logger.warning(f"Cannot pause: Redis state is stopped for rep {self._rep_id}")
                return redis_state

        now = datetime.utcnow()
        self._state.is_paused = True
        self._state.status = DialerStatus.PAUSED
        self._state.paused_at = now

        # Write to Redis (source of truth)
        if self._rep_id:
            self._store.update_state_fields(
                self._rep_id,
                status=DialerStatus.PAUSED,
                is_paused=True,
                paused_at=now,
            )
        # Sync to database and broadcast status
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_paused")

        logger.info(f"Auto-dialer paused{f' for rep {self._rep_id}' if self._rep_id else ''}")

        # Track session event for analytics
        if self._rep_id and self._session_db_id:
            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.log_session_event(
                        session_id=self._session_db_id,
                        rep_id=self._rep_id,
                        event_type='pause',
                        previous_status='running',
                        new_status='paused',
                        previous_availability=True,
                        new_availability=False,
                        triggered_by='user',
                        organization_id=self._organization_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"Failed to log session pause event: {e}")

        return self.get_state()

    async def resume(self) -> DialerState:
        """Resume the dialer from PAUSED state. If stopped, use start() instead.

        Works cross-instance: checks Redis (source of truth) instead of
        in-memory _dialing_task. The dialing loop runs on one ECS instance
        and reads is_paused from Redis every iteration, so updating Redis
        from any instance causes the loop to unpause immediately.
        """
        # Cross-instance safe: check Redis state instead of local _dialing_task
        if self._rep_id:
            redis_state = self._store.get_state(self._rep_id)
            session_owner = self._store.get_session_owner(self._rep_id)

            if not redis_state or redis_state.status == DialerStatus.STOPPED:
                logger.warning(f"Cannot resume: Redis state is stopped for rep {self._rep_id}")
                return redis_state or self._state

            # NOTE: Do NOT check session_owner here. The lease (30-60s TTL) can
            # expire naturally while paused. Pause/resume are just Redis flag updates
            # that the dialing loop reads every iteration — no ownership needed.
        else:
            # Non-rep mode fallback (legacy)
            if self._state.status == DialerStatus.STOPPED or not self._dialing_task:
                logger.warning(f"Cannot resume: dialer is stopped (use start instead)")
                return self._state

        self._state.is_paused = False
        self._state.status = DialerStatus.RUNNING
        self._state.paused_at = None

        # Write to Redis — the dialing loop will read this on next iteration
        if self._rep_id:
            self._store.update_state_fields(
                self._rep_id,
                status=DialerStatus.RUNNING,
                is_paused=False,
                paused_at="",
            )
        # Sync to database and broadcast status
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_dialer_resumed")

        logger.info(f"Auto-dialer resumed{f' for rep {self._rep_id}' if self._rep_id else ''}")

        # Track session event for analytics
        if self._rep_id and self._session_db_id:
            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.log_session_event(
                        session_id=self._session_db_id,
                        rep_id=self._rep_id,
                        event_type='resume',
                        previous_status='paused',
                        new_status='running',
                        previous_availability=False,
                        new_availability=True,
                        triggered_by='user',
                        organization_id=self._organization_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"Failed to log session resume event: {e}")

        return self.get_state()

    async def set_rep_available(self, available: bool) -> DialerState:
        """
        Set whether this rep is available to take calls.

        When not available (available=False), the dialer will auto-pause
        (no new calls placed until available again).

        Args:
            available: True if rep is available, False otherwise
        """
        self._state.rep_available = available

        # Write to Redis (source of truth)
        if self._rep_id:
            self._store.update_state_fields(self._rep_id, rep_available=available)
        # Sync to database and broadcast status (per-rep sessions)
        self._sync_session_to_db()
        await self._broadcast_status_update("rep_availability_changed")

        if available:
            logger.info(f"Rep {self._rep_id or 'unknown'} is now available - dialer will resume calling")
        else:
            logger.info(f"Rep {self._rep_id or 'unknown'} is now unavailable - dialer will pause new calls")
        return self._state

    # =========================================================================
    # Call Tracking (Single-Agent Model)
    # =========================================================================

    def _clear_current_call_tracking(self, call_sid: str):
        """Clear the current call tracking when a call ends."""
        if self._current_call_sid == call_sid:
            self._current_call_sid = None
            logger.debug(f"Cleared current call tracking for {call_sid}")

    # =========================================================================
    # Dialing Logic
    # =========================================================================

    async def _dialing_loop(self):
        """
        Main loop that dials leads - simplified single-agent model.

        Single call at a time per rep:
        - One rep = one dialer session = one call at a time
        - Queries leads based on rep's selected age group
        - Places one call, waits for it to complete, then places next

        Requirements:
        - Rep must be available (rep_available = True)
        - System is not paused
        - No active call in progress
        """
        print(f"[DIALER] ===== DIALING LOOP STARTED (Single-Agent Model) =====", flush=True)
        logger.info(f"Dialing loop started (single call at a time per rep)")

        _lease_refresh_counter = 0
        _lease_fail_count = 0  # Track consecutive lease refresh failures
        _recovery_counter = 0  # For periodic stale lead recovery
        _rep_unavailable_since: Optional[datetime] = None  # Track stuck rep_available=False
        _RECOVERY_TIMEOUT_SECONDS = 120  # Auto-clear stuck state after 2 minutes
        # Client-heartbeat timeout: stop the loop if /my/status hasn't been polled
        # for this long. Frontend polls every 10s while running; browser
        # background-tab throttling can stretch that to ~60s, so 75s leaves
        # margin for one throttled poll before declaring the tab gone — short
        # enough that a rep whose tab/network has died doesn't keep dialing
        # leads they can't disposition for two full minutes.
        _CLIENT_HEARTBEAT_TIMEOUT_SECONDS = 75

        while self._state.status != DialerStatus.STOPPED:
            try:
                # Refresh Redis session lease every ~5 iterations (~5s).
                # If the refresh fails because another instance definitively
                # owns the lease, EXIT IMMEDIATELY rather than retrying 3 times
                # over 15 seconds. The old retry logic caused a multi-instance
                # thrash: two loops would run concurrently for the same rep
                # while one slowly realized it was orphaned and gave up. The
                # retries were only useful for transient Redis errors.
                _lease_refresh_counter += 1
                if _lease_refresh_counter >= 5:
                    _lease_refresh_counter = 0
                    try:
                        if self._store.refresh_lease(self._rep_id, self._instance_id):
                            _lease_fail_count = 0  # Reset on success
                        else:
                            # Decide: is this a definitive takeover (stop now) or
                            # a transient Redis hiccup (retry)? Ask who owns it.
                            owner = self._store.get_session_owner(self._rep_id)
                            if owner and owner != self._instance_id:
                                logger.warning(
                                    f"[REDIS] Lease for rep {self._rep_id} owned by "
                                    f"{owner[:8]} — stopping orphan loop immediately"
                                )
                                self._state.status = DialerStatus.STOPPED
                                break
                            # Transient path: no owner string returned (Redis down,
                            # or race where lease expired between refresh and owner
                            # check). Retry a few times before giving up.
                            _lease_fail_count += 1
                            logger.warning(
                                f"[REDIS] Lease refresh failed for rep {self._rep_id} "
                                f"(attempt {_lease_fail_count}, owner unknown)"
                            )
                            if _lease_fail_count >= 3:
                                if self._store.try_claim_session(self._rep_id, self._instance_id):
                                    _lease_fail_count = 0
                                    logger.info(f"[REDIS] Re-claimed session for rep {self._rep_id} after transient failures")
                                else:
                                    logger.warning(
                                        f"[REDIS] Failed to re-claim session for rep {self._rep_id} — stopping orphan loop"
                                    )
                                    self._state.status = DialerStatus.STOPPED
                                    break
                    except Exception as e:
                        _lease_fail_count += 1
                        logger.warning(f"[REDIS] Lease refresh exception for rep {self._rep_id} (attempt {_lease_fail_count}): {e}")

                # Write heartbeat so frontend/status endpoint can detect stalled loops
                try:
                    self._store.set_loop_heartbeat(self._rep_id)
                except Exception:
                    pass  # Non-critical — don't let heartbeat failure kill the loop

                # Auto-stop if the rep's browser is gone. The frontend polls
                # /my/status every 10s; that endpoint refreshes client_heartbeat.
                # If the heartbeat is older than the timeout, the tab is dead
                # (laptop closed, network gone, browser crashed) and we should
                # not keep dialing leads with no rep on the line.
                try:
                    client_age = self._store.get_client_heartbeat_age(self._rep_id)
                    if client_age is not None and client_age > _CLIENT_HEARTBEAT_TIMEOUT_SECONDS:
                        logger.warning(
                            f"[CLIENT_STALL] No /my/status poll for {client_age:.0f}s "
                            f"(threshold={_CLIENT_HEARTBEAT_TIMEOUT_SECONDS}s) — "
                            f"auto-stopping rep {self._rep_id}"
                        )
                        self._store.update_state_fields(
                            self._rep_id,
                            status=DialerStatus.STOPPED,
                            is_paused=False,
                            rep_available=True,
                        )
                        self._store.force_release_session(self._rep_id)
                        self._state.status = DialerStatus.STOPPED
                        # Log synthetic stop event so analytics/audit reflect reality
                        if self._session_db_id:
                            try:
                                from app.services.rep_analytics_service import RepAnalyticsService
                                with SessionLocal() as analytics_db:
                                    RepAnalyticsService.log_session_event(
                                        session_id=self._session_db_id,
                                        rep_id=self._rep_id,
                                        event_type='stop',
                                        previous_status='running',
                                        new_status='stopped',
                                        previous_availability=True,
                                        new_availability=True,
                                        triggered_by='client_heartbeat_timeout',
                                        organization_id=self._organization_id,
                                        db=analytics_db,
                                    )
                            except Exception as e:
                                logger.error(f"Failed to log client-stall stop event: {e}")
                        break
                except Exception as e:
                    logger.warning(f"[CLIENT_STALL] heartbeat check failed: {e}")

                # Read all loop state from Redis in one pipelined call
                loop_data = self._store.get_loop_state(self._rep_id)
                if loop_data:
                    r_state = loop_data["state"]
                    r_meta = loop_data["meta"]
                    active_count = loop_data["active_count"]
                    # Check if another task set status to STOPPED via Redis
                    redis_status = r_state.get("status", "")
                    if redis_status.lower() == "stopped":
                        logger.info(f"[DIALER] Redis status is STOPPED for rep {self._rep_id} — exiting loop")
                        self._state.status = DialerStatus.STOPPED
                        break
                    is_paused = r_state.get("is_paused") == "1"
                    rep_available = r_state.get("rep_available", "1") == "1"
                    awaiting = r_meta.get("awaiting_decision") in ("1", "True")
                    pending_lead = r_meta.get("pending_decision_lead_id", "")
                else:
                    # Fallback if Redis unavailable
                    is_paused = self._state.is_paused
                    rep_available = self._state.rep_available
                    awaiting = False
                    pending_lead = ""
                    active_count = 0

                # --- RECOVERY: Auto-clear stuck states ---
                # Fix 4B: awaiting_decision stuck True with no active calls
                if awaiting and active_count == 0:
                    awaiting_since_str = r_meta.get("awaiting_decision_since", "") if loop_data else ""
                    if awaiting_since_str:
                        try:
                            awaiting_since = datetime.fromisoformat(awaiting_since_str)
                            if (datetime.utcnow() - awaiting_since).total_seconds() > _RECOVERY_TIMEOUT_SECONDS:
                                logger.warning(f"[RECOVERY] awaiting_decision stuck for >{_RECOVERY_TIMEOUT_SECONDS}s with 0 active calls — auto-clearing for rep {self._rep_id}")
                                self._store.set_meta(self._rep_id, awaiting_decision=False, pending_decision_lead_id="")
                                self._store.update_state_fields(self._rep_id, rep_available=True)
                                awaiting = False
                                rep_available = True
                                _rep_unavailable_since = None
                        except (ValueError, TypeError):
                            pass

                # Fix 4C: rep_available stuck False with no active calls and not awaiting
                if not rep_available and not awaiting and active_count == 0:
                    if _rep_unavailable_since is None:
                        _rep_unavailable_since = datetime.utcnow()
                    elif (datetime.utcnow() - _rep_unavailable_since).total_seconds() > _RECOVERY_TIMEOUT_SECONDS:
                        logger.warning(f"[RECOVERY] rep_available=False stuck for >{_RECOVERY_TIMEOUT_SECONDS}s with 0 active calls — auto-resetting for rep {self._rep_id}")
                        self._store.update_state_fields(self._rep_id, rep_available=True)
                        rep_available = True
                        _rep_unavailable_since = None
                elif rep_available:
                    _rep_unavailable_since = None  # Reset tracker when rep is available

                # Fix 4A: Periodic recovery of leads stuck in 'calling' status
                _recovery_counter += 1
                if _recovery_counter >= 30:  # Every ~30 iterations (~60s)
                    _recovery_counter = 0
                    try:
                        self._recover_stale_calling_leads()
                    except Exception as e:
                        logger.warning(f"[RECOVERY] Stale lead recovery failed: {e}")

                # Check if paused
                if is_paused:
                    print("[DIALER] Paused - waiting...", flush=True)
                    await asyncio.sleep(1)
                    continue

                # Check if rep is available
                if not rep_available:
                    print("[DIALER] Rep not available - waiting...", flush=True)
                    await asyncio.sleep(2)
                    continue

                # Check if awaiting claim/keep decision from rep
                if awaiting:
                    print(f"[DIALER] Awaiting decision for lead {pending_lead} - waiting...", flush=True)
                    await asyncio.sleep(1)
                    continue

                # Check if there's already an active call (single call per rep)
                if active_count > 0:
                    print(f"[DIALER] Active call in progress ({active_count} calls) - waiting...", flush=True)
                    await asyncio.sleep(2)
                    continue

                # Get the next lead to call based on rep's selected age group
                print(f"[DIALER] Fetching next lead (age groups: {self._selected_age_groups})...", flush=True)
                leads = self.get_next_leads_from_db(count=1)

                if not leads:
                    # No leads available, wait before trying again
                    print("[DIALER] No leads available - waiting...", flush=True)
                    await asyncio.sleep(3)
                    continue

                lead = leads[0]
                # Lead will be stored in Redis by _place_call -> add_active_call
                # Log lead selection details for debugging
                if self._last_called_lead_id:
                    logger.debug(
                        f"[QUEUE] Selected lead {lead.id}, last called: {self._last_called_lead_id}, "
                        f"attempts: {lead.attempts}, next_retry_at: {lead.next_retry_at}"
                    )
                print(f"[DIALER] Placing call to lead {lead.id}...", flush=True)
                logger.info(f"Placing call to lead {lead.id}: {mask_phone(lead.phone_number)}")

                # Place the call
                result = await self._place_call(lead)

                if result:
                    print(f"[DIALER] Call placed successfully - waiting for completion...", flush=True)
                    logger.info(f"Call placed successfully to lead {lead.id}")
                    self._consecutive_failures = 0
                else:
                    self._consecutive_failures = getattr(self, '_consecutive_failures', 0) + 1
                    backoff = min(2 ** self._consecutive_failures, 30)  # Exponential backoff, max 30s
                    print(f"[DIALER] Failed to place call (consecutive failures: {self._consecutive_failures}) - backing off {backoff}s...", flush=True)
                    logger.warning(f"Failed to place call to lead {lead.id} (consecutive failures: {self._consecutive_failures})")
                    await asyncio.sleep(backoff)

                # Small delay before next iteration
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
        1. Rep's CTM queue number (per-rep CTM routing)
        2. Lead's facility_transfer_number (from power_dialer_leads table)
        3. Config rep_phone_number (global config)
        4. Default transfer number
        """
        # Priority 1: Rep's dedicated CTM queue number
        if self._ctm_queue_number:
            import sys
            sys.stderr.write(f"[TRANSFER] Using rep CTM queue number: {self._ctm_queue_number} for rep {self._rep_id}\n")
            sys.stderr.flush()
            logger.info(f"[TRANSFER] Using rep CTM queue number: {self._ctm_queue_number} for rep {self._rep_id}")
            return self._ctm_queue_number

        # Priority 2: Facility-specific transfer number from the lead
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

        # Priority 3: Look up from Facility table by facility name
        if hasattr(lead, 'account_name') and lead.account_name:
            try:
                from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
                from app.models.sqlalchemy_models import DialerFacility as FacilityModel
                with SessionLocal() as mkt_db:
                    facility = mkt_db.query(FacilityModel).filter(
                        FacilityModel.name == lead.account_name,
                        FacilityModel.is_active == True
                    ).first()
                    if facility and facility.transfer_number:
                        transfer_num = facility.transfer_number
                        if not transfer_num.startswith('+'):
                            digits = ''.join(c for c in transfer_num if c.isdigit())
                            if len(digits) == 10:
                                transfer_num = f"+1{digits}"
                            elif len(digits) == 11 and digits.startswith('1'):
                                transfer_num = f"+{digits}"
                            else:
                                transfer_num = f"+{digits}"
                        import sys
                        sys.stderr.write(f"[TRANSFER] Using facility table transfer number: {transfer_num} for {lead.account_name}\n")
                        sys.stderr.flush()
                        logger.info(f"[TRANSFER] Using facility table transfer number: {transfer_num} for {lead.account_name}")
                        return transfer_num
            except Exception as e:
                logger.warning(f"[TRANSFER] Error looking up facility transfer number for {lead.account_name}: {e}")

        # Priority 4: Use config rep_phone_number if set
        if self._config.rep_phone_number:
            return self._config.rep_phone_number

        # Priority 5: Default transfer number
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
                logger.info(f"[PLACE_CALL] Lead {lead.id} already claimed, skipping")
                return None
            if is_test_call:
                sys.stderr.write(f"[PLACE_CALL] Test call detected (UUID lead_id), skipping atomic claim\n")
                sys.stderr.flush()

            # Track this lead as the last called to prevent immediate re-selection
            self._last_called_lead_id = lead.id
            self._last_call_time = datetime.utcnow()

            client = self._get_twilio_client()
            sys.stderr.write(f"[PLACE_CALL] Got Twilio client\n")
            sys.stderr.flush()

            # Calculate lead age for logging
            if hasattr(lead, 'created_at') and lead.created_at:
                lead_age_hours = (datetime.utcnow() - lead.created_at).total_seconds() / 3600
                age_group = self._get_age_group_for_lead(lead_age_hours)
                max_attempts = self._get_max_attempts_for_age(lead_age_hours)
                logger.info(
                    f"[{age_group.upper()}] Calling lead {lead.phone_number} "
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
                # Salesforce link — let Recent Calls show the SF icon after
                # the lead drops out of the active queue
                salesforce_lead_id=getattr(lead, 'salesforce_lead_id', None),
                salesforce_instance_url=getattr(lead, 'salesforce_instance_url', None),
                # Agent tracking
                agent_id=lead.agent_id if hasattr(lead, 'agent_id') else None,
                agent_name=lead.agent_name if hasattr(lead, 'agent_name') else None,
                attempt_number=lead.attempts + 1 if hasattr(lead, 'attempts') else 1,
                retry_step=lead.retry_step if hasattr(lead, 'retry_step') else None,
                organization_id=self._organization_id,
            )
            sys.stderr.write(f"[PLACE_CALL] Call record created with ID: {call_record.id}, transfer_to_number: {call_record.transfer_to_number}\n")
            sys.stderr.flush()

            # Use webhook base URL for callbacks
            webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"

            call_params = {
                "to": lead.phone_number,
                "from_": from_number,
                # answered webhook fires when call is answered (immediately in standalone, after AMD in CTM)
                "url": f"{webhook_base}/auto-dialer/webhook/answered",
                "method": "POST",
                # Timeout: Twilio fallback at 20 seconds (our app also cancels at 20s for retry logic)
                "timeout": 20,
                # Status callback so we know when call is answered/completed/no-answer
                "status_callback": f"{webhook_base}/auto-dialer/webhook/status",
                "status_callback_event": ["initiated", "ringing", "answered", "completed", "no-answer", "busy", "failed"],
                "status_callback_method": "POST",
            }

            if settings.DIALER_MODE == "standalone":
                # STANDALONE MODE: ASYNC AMD — call connects with a short TwiML
                # pause so AMD has time to classify the pickup before the rep
                # is bridged in. Tuned for:
                #   - speech_threshold=1800ms: a human "hello, this is Jane"
                #     is usually <1.8s, voicemail greetings run longer and
                #     are flagged as machine.
                #   - silence_timeout=3500ms: if the callee is silent (didn't
                #     say hello), wait 3.5s before returning. If Twilio can't
                #     classify, it returns AnsweredBy=unknown, which we now
                #     treat as a (silent) human rather than auto-hanging up.
                #   - timeout=3500ms: overall AMD budget. Aligns with the
                #     ~2s TwiML pause + ~2s rep-leg ring so AMD typically
                #     resolves before/just-as the rep audio bridges, cutting
                #     the "rep hears voicemail before claim modal" window.
                call_params.update({
                    "machine_detection": "Enable",
                    "async_amd": True,
                    "async_amd_status_callback": f"{webhook_base}/auto-dialer/webhook/async-amd-result",
                    "async_amd_status_callback_method": "POST",
                    "machine_detection_timeout": 3500,
                    "machine_detection_speech_threshold": 1800,
                    "machine_detection_speech_end_threshold": 1000,
                    "machine_detection_silence_timeout": 3500,
                })
            else:
                # CTM MODE: SYNC AMD to filter voicemails before transferring to CTM
                call_params.update({
                    "machine_detection": "Enable",
                    "machine_detection_timeout": 3500,
                    "machine_detection_speech_threshold": 2200,
                    "machine_detection_speech_end_threshold": 800,
                    "machine_detection_silence_timeout": 3500,
                })

            import sys
            sys.stderr.write(f"[PLACE_CALL] Webhook URLs configured ({('ASYNC AMD' if settings.DIALER_MODE == 'standalone' else 'SYNC AMD 3.5s')}):\n")
            sys.stderr.write(f"  - answered: {webhook_base}/auto-dialer/webhook/answered (immediate in standalone)\n")
            sys.stderr.write(f"  - status: {webhook_base}/auto-dialer/webhook/status\n")
            sys.stderr.flush()
            logger.info(f"[PLACE_CALL] Webhook URLs configured (SYNC AMD 3.5s):")
            logger.info(f"  - answered: {webhook_base}/auto-dialer/webhook/answered (after AMD)")
            logger.info(f"  - status: {webhook_base}/auto-dialer/webhook/status")
            logger.info(f"  - AMD timeout: 3.5 seconds (balanced detection)")
            logger.info(f"  - call timeout: 20 seconds (app cancels at 20s for retry)")

            sys.stderr.write(f"[PLACE_CALL] Creating Twilio call with params: {call_params}\n")
            sys.stderr.flush()
            print(f"[PLACE_CALL] Creating Twilio call...")
            call = client.calls.create(**call_params)
            print(f"[PLACE_CALL] Twilio call created: {call.sid}")
            sys.stderr.write(f"[PLACE_CALL] Twilio call created: {call.sid}\n")
            sys.stderr.flush()

            # Write call to Redis IMMEDIATELY (single source of truth for active calls)
            call_record.call_sid = call.sid
            call_record.started_at = datetime.utcnow()
            try:
                self._store.add_active_call(self._rep_id, call.sid, call_record, lead)
                sys.stderr.write(f"[PLACE_CALL] ✅ Added {call.sid} to Redis active calls\n")
                sys.stderr.flush()
            except Exception as e:
                logger.error(f"[REDIS] Failed to add active call {call.sid}: {e}")

            # Broadcast call_dialing event for real-time UI (dialing banner).
            # `DialerLead` exposes the facility as `account_name` (not `facility_name`)
            # — the hasattr check on 'facility_name' was always False, so every
            # broadcast and every analytics row went out with facility_name=None.
            facility_name = getattr(lead, 'account_name', None) or getattr(lead, 'facility_name', None)
            try:
                from app.routes.admin_ws_api import broadcast_call_dialing_to_rep
                asyncio.create_task(broadcast_call_dialing_to_rep(
                    rep_id=self._rep_id,
                    call_sid=call.sid,
                    lead_name=lead.name if hasattr(lead, 'name') else None,
                    lead_phone=lead.phone_number,
                    facility_name=facility_name,
                ))
            except Exception as e:
                logger.warning(f"Failed to broadcast call_dialing: {e}")

            # Track call attempt for analytics (Phase 1 Integration Point 1: Call Initiation)
            try:
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.create_call_attempt(
                        call_sid=call.sid,
                        lead_id=int(lead.id) if str(lead.id).isdigit() else None,
                        rep_id=self._rep_id,
                        session_id=self._session_db_id,
                        from_number=from_number,
                        to_number=lead.phone_number,
                        lead_name=lead.name if hasattr(lead, 'name') else None,
                        lead_state=lead.state if hasattr(lead, 'state') else None,
                        facility_name=facility_name,
                        attempt_number=lead.attempts,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics tracking failed for call {call.sid}: {e}")
                # Don't let analytics failures break dialer

            # Track this call (single-agent model)
            self._current_call_sid = call.sid
            logger.debug(f"Tracking current call: {call.sid}")

            # Update lead (in-memory)
            lead.status = LeadStatus.IN_PROGRESS
            lead.attempts += 1
            lead.last_attempt = datetime.utcnow()

            # Update database: increment attempts (status already set to 'calling' by atomic claim)
            self._update_lead_in_db(
                lead.id,
                increment_attempts=True
            )

            now = datetime.utcnow()
            self._state.last_call_at = now
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, last_call_at=now)

            # Schedule automatic cancellation after 20 seconds if not answered
            # (20 seconds to allow ringing - matches Twilio timeout; was 15s which canceled 49+ calls/session)
            import sys
            sys.stderr.write(f"[TIMEOUT-SCHEDULE] Creating timeout task for {call.sid} to {lead.phone_number}\n")
            sys.stderr.flush()
            # Pass the ENTIRE lead object so retry can reuse it (fixes tracking issues)
            task = asyncio.create_task(self._cancel_call_if_not_answered(call.sid, 20, lead))
            # IMPORTANT: Store reference to prevent garbage collection and ensure proper cleanup
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            sys.stderr.write(f"[TIMEOUT-SCHEDULE] Task created and tracked: {task}\n")
            sys.stderr.flush()
            logger.info(f"[TIMEOUT] Scheduled 20-second timeout for call {call.sid}")

            logger.info(f"Placed call {call.sid} to lead {lead.id} (attempt #{lead.attempts})")
            return call_record

        except Exception as e:
            print(f"[PLACE_CALL] EXCEPTION: {type(e).__name__}: {e}")
            logger.error(f"Failed to place call to lead {lead.id}: {e}")
            lead.status = LeadStatus.FAILED
            lead.last_outcome = CallOutcome.FAILED

            # Check if this is a permanent failure (invalid number) vs transient error
            error_str = str(e).lower()
            is_invalid_number = any(phrase in error_str for phrase in [
                'not valid', 'invalid', 'is not a valid phone',
                'unallocated number', 'not a mobile number',
                'not authorized to call', 'geo-permissions',
                # Twilio HTTP 400 "Account not allowed to call <number>" — geo/number
                # permission rejection. Permanent for this number; without this the lead
                # falls through to the transient path and gets redialed indefinitely
                # (observed: one number retried 709x over 2 days).
                'not allowed to call', 'account not allowed',
            ])

            if is_invalid_number:
                # Permanent failure: mark as invalid so it's never retried
                print(f"[PLACE_CALL] Invalid phone number detected - marking lead {lead.id} as invalid")
                self._update_lead_in_db(
                    lead.id,
                    dialer_status='invalid',
                    outcome='failed'
                )
                # Add to blocked numbers — local cache + Redis (shared across instances)
                self._blocked_numbers[lead.phone_number] = 'invalid_number'
                if self._rep_id:
                    self._store.add_blocked_number(self._rep_id, lead.phone_number, 'invalid_number')

                # Sync to all duplicates — no point calling an invalid number from other facilities
                from app.services.lead_duplicate_sync import sync_lead_status_to_duplicates_standalone
                sync_lead_status_to_duplicates_standalone(
                    lead_id=int(lead.id), phone_number=lead.phone_number,
                    new_status='invalid', reason='invalid_number',
                )
            else:
                # Transient failure: mark as failed, can retry later
                self._update_lead_in_db(
                    lead.id,
                    dialer_status='new',
                    outcome='failed'
                )

            return None

    async def _cancel_call_if_not_answered(self, call_sid: str, timeout_seconds: int, lead: DialerLead):
        """
        Cancel a call after timeout_seconds if it's still ringing (not answered).

        This prevents calls from going to voicemail. If the call rings for 20+ seconds,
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

            # Check if call is still in Redis active calls
            call_record = None
            try:
                redis_result = self._store.get_active_call(call_sid)
                if redis_result:
                    _rep_id, call_record = redis_result
            except Exception as e:
                logger.warning(f"[REDIS] Failed to get active call {call_sid}: {e}")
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

                # Mark this call as handled by timeout to prevent double processing
                try:
                    self._store.mark_timeout_handled(call_sid)
                except Exception as e:
                    logger.warning(f"[REDIS] Failed to mark timeout handled for {call_sid}: {e}")
                sys.stderr.write(f"[TIMEOUT-HANDLER] Marked {call_sid} as timeout handled in Redis\n")
                sys.stderr.flush()

                # Clean up state: remove from Redis active calls, move to history
                call_record.status = 'no_answer'
                call_record.ended_at = datetime.utcnow()
                if call_record.created_at:
                    call_record.duration_seconds = int((call_record.ended_at - call_record.created_at).total_seconds())
                self._append_to_call_history(call_record)
                if self._rep_id:
                    self._store.remove_active_call(self._rep_id, call_sid)
                self._clear_current_call_tracking(call_sid)

                sys.stderr.write(f"[TIMEOUT-HANDLER] Cleaned up call state and moved to history\n")
                sys.stderr.flush()

                # Update lead state for retry scheduling
                lead.last_outcome = CallOutcome.NO_ANSWER
                if self._rep_id:
                    self._store.increment_counter(self._rep_id, "no_answers_today")

                # Use _schedule_retry to apply proper retry cadence
                # This ensures delays are applied correctly based on attempt count:
                # - Attempt 1 → Immediate retry (attempt 2)
                # - Attempt 2 → 15 min delay (attempt 3)
                # - Attempt 3 → 30 min delay (attempt 4)
                # etc.
                self._schedule_retry(lead)
                sys.stderr.write(f"[TIMEOUT-HANDLER] Scheduled retry via _schedule_retry for lead {lead.id}\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] Lead {lead.id} scheduled for retry via _schedule_retry")

                # Log to Salesforce (no-answer calls should also be tracked)
                try:
                    asyncio.create_task(
                        salesforce_service.log_call_to_salesforce_background(
                            lead_id=int(lead.id),
                            rep_name=getattr(self, '_rep_name', f'Rep {self._rep_id}'),
                            attempt_number=lead.attempts or 0,
                            outcome="No Answer",
                            duration_seconds=0,
                            facility_name=lead.account_name,
                            campaign_name=getattr(lead, 'campaign_name', None)
                        )
                    )
                except Exception as e:
                    logger.error(f"[TIMEOUT] Failed to create SF logging task: {e}")

                # Make rep available for next call
                self._state.rep_available = True
                self.clear_pending_decision()
                sys.stderr.write(f"[TIMEOUT-HANDLER] Rep now available for next call\n")
                sys.stderr.flush()

            else:
                # Call is no longer ringing - it either connected, failed, or was handled elsewhere
                sys.stderr.write(f"[TIMEOUT-HANDLER] Status is {twilio_call.status} - call not ringing\n")
                sys.stderr.flush()
                logger.info(f"[TIMEOUT] Call {call_sid} status is {twilio_call.status} - no cancellation needed")

                # If call failed/busy/no-answer and hasn't been handled by webhook yet, clean up
                # This prevents leads from getting stuck in 'calling' status
                if twilio_call.status in ['failed', 'busy', 'no-answer', 'canceled']:
                    sys.stderr.write(f"[TIMEOUT-HANDLER] Call ended with {twilio_call.status} - cleaning up lead\n")
                    sys.stderr.flush()

                    # Prevent double processing when webhook arrives later
                    try:
                        self._store.mark_timeout_handled(call_sid)
                    except Exception as e:
                        logger.warning(f"[REDIS] Failed to mark timeout handled for {call_sid}: {e}")

                    # Clean up active call state via Redis
                    call_record.status = twilio_call.status
                    call_record.ended_at = datetime.utcnow()
                    self._append_to_call_history(call_record)
                    if self._rep_id:
                        self._store.remove_active_call(self._rep_id, call_sid)
                    self._clear_current_call_tracking(call_sid)

                    # Schedule retry for the lead (unless it's already been handled)
                    lead.last_outcome = CallOutcome.NO_ANSWER if twilio_call.status != 'busy' else CallOutcome.BUSY
                    self._schedule_retry(lead)
                    sys.stderr.write(f"[TIMEOUT-HANDLER] Scheduled retry for lead {lead.id} after {twilio_call.status}\n")
                    sys.stderr.flush()

                    # Log to Salesforce
                    try:
                        if twilio_call.status == 'busy':
                            sf_outcome = "Busy"
                        elif twilio_call.status == 'failed':
                            sf_outcome = "Failed"
                        else:
                            sf_outcome = "No Answer"

                        asyncio.create_task(
                            salesforce_service.log_call_to_salesforce_background(
                                lead_id=int(lead.id),
                                rep_name=getattr(self, '_rep_name', f'Rep {self._rep_id}'),
                                attempt_number=lead.attempts or 0,
                                outcome=sf_outcome,
                                duration_seconds=0,
                                facility_name=lead.account_name,
                                campaign_name=getattr(lead, 'campaign_name', None)
                            )
                        )
                    except Exception as e:
                        logger.error(f"[TIMEOUT] Failed to create SF logging task: {e}")

                    # Make rep available
                    if self._rep_id:
                        self._store.update_state_fields(self._rep_id, rep_available=True)
                    self.clear_pending_decision()

                # Handle completed call whose webhook was never processed (e.g. CSRF blocked it)
                elif twilio_call.status == 'completed':
                    redis_result2 = self._store.get_active_call(call_sid)
                    if redis_result2:
                        sys.stderr.write(f"[TIMEOUT-HANDLER] Call {call_sid} completed on Twilio but still active in Redis - webhook likely blocked, cleaning up\n")
                        sys.stderr.flush()
                        logger.warning(f"[TIMEOUT] Call {call_sid} completed but webhook never processed - cleaning up ghost call")
                        call_record.status = "completed"
                        call_record.ended_at = datetime.utcnow()
                        self._append_to_call_history(call_record)
                        if self._rep_id:
                            self._store.remove_active_call(self._rep_id, call_sid)
                        self._clear_current_call_tracking(call_sid)
                        if self._rep_id:
                            self._store.update_state_fields(self._rep_id, rep_available=True)
                        self.clear_pending_decision()
                        sys.stderr.write(f"[TIMEOUT-HANDLER] Ghost call {call_sid} cleaned up successfully\n")
                        sys.stderr.flush()

                # Handle case where call is in-progress but webhooks never arrived (local testing without ngrok)
                elif twilio_call.status == 'in-progress':
                    # Re-check from Redis
                    redis_result2 = self._store.get_active_call(call_sid)
                    call_record = redis_result2[1] if redis_result2 else None
                    if call_record and call_record.status == CallOutcome.DIALING:
                        sys.stderr.write(f"[TIMEOUT-HANDLER] Call {call_sid} in-progress on Twilio but webhooks never arrived (local testing?)\n")
                        sys.stderr.flush()
                        logger.warning(f"[TIMEOUT] Call {call_sid} in-progress but no webhook received - webhook URL may not be reachable")

                        # Start a secondary timeout to wait for the call to complete
                        # This handles the case where Twilio is routing the call but webhooks can't reach us
                        asyncio.create_task(self._wait_for_call_completion(call_sid, lead, 60))  # Wait up to 60 more seconds

        except Exception as e:
            sys.stderr.write(f"[TIMEOUT-HANDLER] ❌ EXCEPTION: {e}\n")
            sys.stderr.flush()
            logger.error(f"[TIMEOUT] ERROR in timeout handler for {call_sid}: {e}", exc_info=True)

            # Even if there's an exception, try to clean up the lead state to prevent stuck leads
            try:
                sys.stderr.write(f"[TIMEOUT-HANDLER] Attempting emergency cleanup for lead {lead.id}\n")
                sys.stderr.flush()
                # Reset lead to 'new' status so it can be retried
                self._update_lead_in_db(
                    lead.id,
                    dialer_status='new',
                    next_retry_at=datetime.utcnow() - timedelta(seconds=1)
                )
                self._state.rep_available = True
                self.clear_pending_decision()
                sys.stderr.write(f"[TIMEOUT-HANDLER] Emergency cleanup successful\n")
                sys.stderr.flush()
            except Exception as cleanup_err:
                sys.stderr.write(f"[TIMEOUT-HANDLER] Emergency cleanup failed: {cleanup_err}\n")
                sys.stderr.flush()

    async def _wait_for_call_completion(self, call_sid: str, lead: DialerLead, max_wait_seconds: int = 60):
        """
        Fallback poller for calls where webhooks appeared to go missing.

        Triggered from the 20s TIMEOUT-HANDLER when it finds a call that
        Twilio reports in-progress but whose Redis `call_record.status` is
        still DIALING (meaning async-amd hadn't fired yet at the 20s mark).
        There's a narrow race where async-amd fires 1-3s after the timeout
        handler, so we must treat ANY evidence that the normal webhook flow
        is alive as a signal to exit and stop touching this call.

        Specifically: once Redis shows `call_record.status != DIALING` or
        `rep_connected=True`, the transfer-complete / async-amd path has
        taken over and this poller must NOT interfere. And if Twilio
        continues to report `in-progress` past the max_wait, we LOG AND
        RETURN — we do NOT force-cleanup a live call, since that rips the
        claim modal out from under a rep mid-conversation (see bug report
        where calls up to 15+ minutes had their modals turn red at the
        60s force-cleanup mark).
        """
        import sys
        sys.stderr.write(f"[WAIT-COMPLETION] Starting poll for call {call_sid} (max {max_wait_seconds}s)\n")
        sys.stderr.flush()

        poll_interval = 5  # seconds
        elapsed = 0

        while elapsed < max_wait_seconds:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

            # Check if call was already handled by webhook (check Redis).
            # Two exit conditions — either is enough to prove the normal
            # webhook flow is alive and this poller should step back:
            #   (a) the call_record is gone (terminal webhook finalized)
            #   (b) the call_record was promoted out of DIALING or the rep
            #       is bridged — async-amd / transfer-complete fired.
            try:
                redis_result = self._store.get_active_call(call_sid)
                if not redis_result:
                    sys.stderr.write(f"[WAIT-COMPLETION] Call {call_sid} already handled by webhook\n")
                    sys.stderr.flush()
                    return
                _rep_id, call_record = redis_result
                rec_status = getattr(call_record, 'status', None)
                rec_status_val = rec_status.value if hasattr(rec_status, 'value') else str(rec_status)
                rep_connected = getattr(call_record, 'rep_connected', False)
                if rep_connected or (rec_status_val and rec_status_val != CallOutcome.DIALING.value):
                    sys.stderr.write(
                        f"[WAIT-COMPLETION] Call {call_sid} promoted via webhook "
                        f"(status={rec_status_val}, rep_connected={rep_connected}) — exiting poll\n"
                    )
                    sys.stderr.flush()
                    return
            except Exception:
                pass

            # Check Twilio status
            try:
                client = self._get_twilio_client()
                twilio_call = client.calls(call_sid).fetch()

                sys.stderr.write(f"[WAIT-COMPLETION] Poll #{elapsed//poll_interval}: {call_sid} status={twilio_call.status}\n")
                sys.stderr.flush()

                # If call is completed/failed/busy/no-answer, clean up
                if twilio_call.status in ['completed', 'failed', 'busy', 'no-answer', 'canceled']:
                    sys.stderr.write(f"[WAIT-COMPLETION] Call {call_sid} ended with {twilio_call.status} - cleaning up\n")
                    sys.stderr.flush()

                    # Add to timeout handled to prevent double processing if webhook arrives late
                    try:
                        self._store.mark_timeout_handled(call_sid)
                    except Exception as e:
                        logger.warning(f"[REDIS] Failed to mark timeout handled for {call_sid}: {e}")

                    # Clean up active call state via Redis
                    redis_result = self._store.get_active_call(call_sid)
                    if redis_result:
                        _rep_id, call_record = redis_result
                        call_record.status = twilio_call.status
                        call_record.ended_at = datetime.utcnow()
                        if twilio_call.duration:
                            call_record.duration_seconds = int(twilio_call.duration)
                        self._append_to_call_history(call_record)
                        if self._rep_id:
                            self._store.remove_active_call(self._rep_id, call_sid)
                        logger.info(f"Removed call {call_sid} from Redis active calls ({twilio_call.status}) via poll")
                    self._clear_current_call_tracking(call_sid)

                    # Determine outcome and schedule retry
                    if twilio_call.status == 'completed':
                        duration = int(twilio_call.duration) if twilio_call.duration else 0
                        if duration >= 50:
                            # Likely a real conversation - mark as contacted
                            lead.last_outcome = CallOutcome.COMPLETED
                            logger.info(f"Call {call_sid} completed with {duration}s - marking contacted")
                        else:
                            # Short call - schedule retry
                            lead.last_outcome = CallOutcome.NO_ANSWER
                            self._schedule_retry(lead)
                            logger.info(f"Call {call_sid} completed but short ({duration}s) - scheduled retry")
                    else:
                        # Failed/busy/no-answer - schedule retry
                        lead.last_outcome = CallOutcome.NO_ANSWER if twilio_call.status != 'busy' else CallOutcome.BUSY
                        self._schedule_retry(lead)
                        logger.info(f"Call {call_sid} {twilio_call.status} - scheduled retry")

                    # Log to Salesforce
                    try:
                        poll_duration = int(twilio_call.duration) if twilio_call.duration else 0
                        if twilio_call.status == 'completed' and poll_duration >= 50:
                            sf_outcome = "Connected" if settings.DIALER_MODE == "standalone" else "Connected - Transferred to Rep"
                        elif twilio_call.status == 'completed':
                            sf_outcome = "Connected - Short Call" if settings.DIALER_MODE == "standalone" else "Answered - Short Call"
                        elif twilio_call.status == 'busy':
                            sf_outcome = "Busy"
                        elif twilio_call.status == 'failed':
                            sf_outcome = "Failed"
                        else:
                            sf_outcome = "No Answer"

                        asyncio.create_task(
                            salesforce_service.log_call_to_salesforce_background(
                                lead_id=int(lead.id),
                                rep_name=getattr(self, '_rep_name', f'Rep {self._rep_id}'),
                                attempt_number=lead.attempts or 0,
                                outcome=sf_outcome,
                                duration_seconds=poll_duration,
                                facility_name=lead.account_name,
                                campaign_name=getattr(lead, 'campaign_name', None)
                            )
                        )
                    except Exception as e:
                        logger.error(f"[WAIT-COMPLETION] Failed to create SF logging task: {e}")

                    # Make rep available
                    self._state.rep_available = True
                    self.clear_pending_decision()
                    return

            except Exception as e:
                sys.stderr.write(f"[WAIT-COMPLETION] Error polling {call_sid}: {e}\n")
                sys.stderr.flush()
                logger.error(f"Error polling call {call_sid}: {e}")

        # Max wait exceeded. Do NOT force-cleanup — if Twilio still says
        # in-progress, the call IS still in-progress and the rep is likely
        # still on it. Ripping the call out of Redis here is exactly what
        # caused the "claim modal turns red mid-conversation" bug: the
        # frontend polled /my/calls, saw the call gone, and set
        # isCallActive=false. The real terminal webhook (transfer-complete
        # / status=completed) will clean up normally when the call ends,
        # whenever that is. Giving up the poll is harmless.
        sys.stderr.write(
            f"[WAIT-COMPLETION] {max_wait_seconds}s elapsed for {call_sid} "
            f"(Twilio still in-progress) — stopping poll, leaving call alive\n"
        )
        sys.stderr.flush()
        logger.info(
            f"[WAIT-COMPLETION] Stopped polling {call_sid} after {max_wait_seconds}s; "
            f"normal webhook flow will clean up when call ends"
        )

    async def _delayed_retry_call(self, lead: DialerLead, delay_minutes: int):
        """
        Place a retry call after a specified delay.
        This works for both test calls and regular dialer calls.
        """
        import sys
        try:
            delay_seconds = delay_minutes * 60
            _mp = mask_phone(lead.phone_number)
            sys.stderr.write(f"[DELAYED-RETRY] START - Waiting {delay_minutes} minutes ({delay_seconds}s) before retry for {_mp}\n")
            sys.stderr.flush()
            logger.info(f"[DELAYED-RETRY] Waiting {delay_minutes} minutes before retry for {_mp}")

            # Log progress every 30 seconds so we know the task is alive
            elapsed = 0
            while elapsed < delay_seconds:
                wait_time = min(30, delay_seconds - elapsed)
                await asyncio.sleep(wait_time)
                elapsed += wait_time
                remaining = delay_seconds - elapsed
                if remaining > 0:
                    sys.stderr.write(f"[DELAYED-RETRY] {elapsed}s elapsed, {remaining}s remaining for {_mp}\n")
                    sys.stderr.flush()

            sys.stderr.write(f"[DELAYED-RETRY] Delay complete! Placing retry call to {_mp}\n")
            sys.stderr.flush()
            logger.info(f"[DELAYED-RETRY] Placing retry call to {_mp} (attempt #{lead.attempts + 1})")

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
                logger.error(f"[DELAYED-RETRY] Retry call FAILED for lead {lead.id}")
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
                            logger.info(f"Local Presence: State match for area {lead_area_code} ({lead_state}) -> area {area_code}")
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
        Handle when a call is answered (human detected by AMD).
        Returns TwiML to INSTANTLY transfer to rep - no message, no delay.

        Args:
            call_sid: Twilio call SID
        """
        import sys
        sys.stderr.write(f"[ANSWERED] handle_call_answered called for {call_sid}\n")
        sys.stderr.flush()
        response = VoiceResponse()

        # Get the call record from Redis (single source of truth)
        call_record = None
        try:
            redis_result = self._store.get_active_call(call_sid)
            if redis_result:
                _rep_id, call_record = redis_result
                sys.stderr.write(f"[ANSWERED] Found call {call_sid} in Redis (rep {_rep_id})\n")
                sys.stderr.flush()
        except Exception as e:
            logger.warning(f"[REDIS] Failed to get active call {call_sid}: {e}")

        if not call_record:
            # Fallback: check Redis call history
            sys.stderr.write(f"[ANSWERED] Call {call_sid} NOT in Redis active calls\n")
            sys.stderr.flush()
            logger.warning(f"Call {call_sid} not found in Redis active calls")
            response.say("We're sorry, there was an error connecting your call.")
            return response

        # Mark as answered so handle_call_status doesn't remove it prematurely
        call_record.status = CallOutcome.ANSWERED
        try:
            self._store.update_active_call(call_sid, call_record)
        except Exception as e:
            logger.warning(f"[REDIS] Failed to update call {call_sid} status: {e}")

        sys.stderr.write(f"[ANSWERED] Call {call_sid} found, transfer_to: {call_record.transfer_to_number}\n")
        sys.stderr.flush()

        # Get rep number from call record
        rep_number = call_record.transfer_to_number or self._config.rep_phone_number

        # Get lead from Redis for caller ID
        lead = None
        if self._rep_id and call_record.lead_id:
            try:
                lead = self._store.get_lead_for_call(self._rep_id, str(call_record.lead_id))
            except Exception as e:
                logger.warning(f"[REDIS] Failed to get lead for call {call_sid}: {e}")
        from_number = self._select_from_number(lead) if lead else self._config.default_from_number

        # Get facility name for logging
        facility_name = None
        if lead and hasattr(lead, 'account_name') and lead.account_name:
            facility_name = lead.account_name
        elif call_record and hasattr(call_record, 'account_name') and call_record.account_name:
            facility_name = call_record.account_name

        sys.stderr.write(f"[ANSWERED] Facility: {facility_name} - DIRECT DIAL TRANSFER with lead caller ID\n")
        sys.stderr.flush()

        # DIRECT DIAL TRANSFER: Use <Dial callerId="lead_phone"> to call CTM
        # This passes the lead's actual phone number as the caller ID to CTM,
        # so CTM displays the real lead number instead of the Twilio number.
        # Per Twilio support: <Dial> preserves/sets the original caller ID.
        webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"

        # Get lead's phone number for caller ID passthrough
        lead_phone = None
        if lead and hasattr(lead, 'phone_number') and lead.phone_number:
            lead_phone = lead.phone_number
        elif call_record and hasattr(call_record, 'to_number') and call_record.to_number:
            lead_phone = call_record.to_number

        # Format lead phone for caller ID (must include +1 for US numbers)
        caller_id_for_dial = from_number  # fallback to Twilio number
        if lead_phone:
            digits = "".join(c for c in lead_phone if c.isdigit())
            if len(digits) == 10:
                digits = "1" + digits
            caller_id_for_dial = f"+{digits}"

        from twilio.twiml.voice_response import Dial

        if settings.DIALER_MODE == "standalone":
            # STANDALONE MODE — EAGER CONFERENCE: put the lead into a Twilio
            # Conference, then dial the rep into it as a separate participant.
            # This enables listen-in / whisper coaching (Feature 1) by giving
            # the call a join-able room from the moment AMD confirms a human.
            #
            # Tradeoff vs. the previous <Dial><Client> bridge:
            #   + Coaches can join muted+coaching=true at any time.
            #   - ~200-500ms added connect latency (separate REST API call
            #     to dial the rep in vs. inline TwiML).
            #   - ~2x per-minute Twilio voice cost: rep leg is now a
            #     separately-billed Conference participant call.
            # 2-second pause kept for the same voicemail-safety reason
            # (speech_threshold = 1800ms; this window catches slow voicemail
            # greetings before they get bridged to the rep).
            import uuid as _uuid
            import threading as _threading
            from twilio.rest import Client as _TwilioClient

            client_identity = f"rep_{self._rep_id}"
            conference_name = f"live_{call_sid[:12]}_{_uuid.uuid4().hex[:8]}"
            sys.stderr.write(
                f"[ANSWERED] STANDALONE: Conference {conference_name} — "
                f"lead {call_sid} entering, rep {client_identity} will be dialed in.\n"
            )
            sys.stderr.flush()

            response.pause(length=2)

            dial = Dial(caller_id=caller_id_for_dial, timeout=30)
            dial.conference(
                conference_name,
                end_conference_on_exit=False,
                start_conference_on_enter=True,
                status_callback=f"{webhook_base}/auto-dialer/webhook/conference-status?call_sid={call_sid}",
                status_callback_method="POST",
                status_callback_event="join leave end",
            )
            response.append(dial)

            # Dial the rep into the conference in a background thread so we
            # can return TwiML to Twilio promptly. The REST API call typically
            # takes 100-300ms; doing it inline would push our webhook response
            # time past Twilio's expectations.
            _rep_id_local = self._rep_id
            _caller_id_local = caller_id_for_dial
            _twilio_sid = settings.TWILIO_ACCOUNT_SID
            _twilio_token = settings.TWILIO_AUTH_TOKEN

            def _dial_rep_into_conference():
                try:
                    twilio_client = _TwilioClient(_twilio_sid, _twilio_token)
                    rep_join_twiml = (
                        f'<Response>'
                        f'<Dial>'
                        f'<Conference endConferenceOnExit="false" startConferenceOnEnter="true">'
                        f'{conference_name}'
                        f'</Conference>'
                        f'</Dial>'
                        f'</Response>'
                    )
                    rep_call = twilio_client.calls.create(
                        to=f"client:{client_identity}",
                        from_=_caller_id_local,
                        twiml=rep_join_twiml,
                        status_callback=f"{webhook_base}/auto-dialer/webhook/rep-dial-status?original_sid={call_sid}",
                        status_callback_method="POST",
                        status_callback_event=["initiated", "ringing", "answered", "completed"],
                    )
                    # Store conference state so listen-in and the analytics
                    # path can find the rep leg. The same Redis key as warm
                    # transfer / 3-way is used; `kind` distinguishes them.
                    try:
                        self._store.set_warm_transfer(call_sid, {
                            "conference_name": conference_name,
                            "rep_call_sid": rep_call.sid,
                            "rep_id": _rep_id_local,
                            "started_at": datetime.utcnow().isoformat(),
                            "kind": "live_call",
                            "coach_participants": [],
                        })
                    except Exception as redis_err:
                        sys.stderr.write(
                            f"[ANSWERED] Failed to write live_call state to Redis "
                            f"for {call_sid}: {redis_err}\n"
                        )
                        sys.stderr.flush()
                    sys.stderr.write(
                        f"[ANSWERED] Rep dialed into conference {conference_name} — "
                        f"rep_call_sid={rep_call.sid}\n"
                    )
                    sys.stderr.flush()
                except Exception as e:
                    sys.stderr.write(
                        f"[ANSWERED] FAILED to dial rep into conference "
                        f"{conference_name} for {call_sid}: {type(e).__name__}: {e}\n"
                    )
                    sys.stderr.flush()
                    logger.error(
                        f"[ANSWERED] Failed to dial rep into conference "
                        f"{conference_name}: {e}",
                        exc_info=True,
                    )

            _threading.Thread(target=_dial_rep_into_conference, daemon=True).start()
        else:
            # CTM MODE: Transfer to CTM queue number or rep phone (original behavior)
            sys.stderr.write(f"[ANSWERED] CTM: Dialing {rep_number} with callerId={caller_id_for_dial} (lead phone: {lead_phone})\n")
            sys.stderr.flush()

            # Store pending transfer for CTM webhook handshake (to update lead name)
            try:
                from app.services.ctm_service import store_pending_transfer
                lead_name_for_ctm = lead.name if lead and hasattr(lead, 'name') else None
                lead_state_for_ctm = lead.state if lead and hasattr(lead, 'state') else None
                if lead_phone:
                    rep_name_for_ctm = call_record.transfer_to_name if hasattr(call_record, 'transfer_to_name') and call_record.transfer_to_name else getattr(self, '_rep_name', None)
                    store_pending_transfer(
                        from_number=lead_phone,
                        lead_phone=lead_phone,
                        lead_name=lead_name_for_ctm,
                        lead_state=lead_state_for_ctm,
                        facility=facility_name,
                        call_sid=call_sid,
                        source="dialer",
                        rep_name=rep_name_for_ctm,
                    )
            except Exception as e:
                logger.error(f"[CTM] Failed to store pending transfer: {e}")

            # Say transfer message to lead, then dial CTM directly
            response.say("Behavioral Health program connecting you now.", voice="Polly.Joanna")

            # Dial CTM with the lead's phone number as caller ID
            dial = Dial(
                caller_id=caller_id_for_dial,
                action=f"{webhook_base}/auto-dialer/webhook/transfer-complete?call_sid={call_sid}",
                timeout=30,
            )
            dial.number(
                rep_number,
                status_callback=f"{webhook_base}/auto-dialer/webhook/rep-dial-status?original_sid={call_sid}",
                status_callback_event="initiated ringing answered completed",
            )
            response.append(dial)

        # Update call record. In CTM mode the call is "connected" immediately
        # because the enqueue/dial happens now. In standalone mode the rep leg
        # is gated behind a 5s pause for AMD, so mark the call as ANSWERED but
        # do NOT increment the connected counter until AMD says human — the
        # async-amd handler bumps the counter on the human path. Otherwise
        # voicemails inflate the connected count and light up "CONNECTED!" in
        # the activity feed.
        call_record.was_transferred = True  # Track that transfer happened
        if settings.DIALER_MODE == "standalone":
            call_record.status = CallOutcome.DIALING  # stays dialing until AMD confirms
            # Persist the downgrade: an earlier block in this method (line ~3251)
            # pre-wrote ANSWERED to Redis; without re-writing DIALING now, the
            # async-AMD handler sees ANSWERED and skips the counter bump.
            try:
                self._store.update_active_call(call_sid, call_record)
            except Exception as e:
                logger.warning(f"[ANSWERED] Failed to persist DIALING status: {e}")
        else:
            call_record.status = CallOutcome.ANSWERED
            if self._rep_id:
                self._store.increment_counter(self._rep_id, "transferred_today")

        # CRITICAL: Now that we've confirmed human answered, mark rep as unavailable
        # This prevents the dialer from placing new calls while rep is on this call
        if self._rep_id:
            self._store.update_state_fields(self._rep_id, rep_available=False)
        sys.stderr.write(f"[ANSWERED] Human confirmed - REP NOW UNAVAILABLE\n")
        sys.stderr.flush()

        # Set awaiting decision state - dialer will pause until rep makes claim/keep decision
        # NOTE: Only set this for confirmed human answers (not spam screening)
        # If the call disconnects within a few seconds (spam screening), the status
        # webhook will clear this flag via clear_pending_decision()
        self.set_awaiting_decision(call_record.lead_id)
        sys.stderr.write(f"[ANSWERED] Awaiting decision for lead {call_record.lead_id} (will auto-clear if call drops)\n")
        sys.stderr.flush()

        # Broadcast call_transferred event for real-time UI update.
        # In CTM mode: emit now — the rep has already been dialed and is about
        # to join the queue. In STANDALONE mode: DEFER until async AMD confirms
        # human. Otherwise the claim modal opens for voicemails before AMD can
        # auto-hangup, and the rep sees/hears the voicemail greeting. The async
        # AMD handler (webhook_async_amd_result) emits this broadcast on the
        # human path.
        if settings.DIALER_MODE != "standalone":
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
                    salesforce_lead_id=getattr(lead, 'salesforce_lead_id', None),
                    salesforce_instance_url=getattr(lead, 'salesforce_instance_url', None),
                    from_number=getattr(call_record, 'from_number', None),
                ))
            except Exception as e:
                logger.warning(f"Failed to broadcast call_transferred: {e}")
        else:
            sys.stderr.write(f"[ANSWERED] STANDALONE: Deferring call_transferred broadcast until AMD confirms human\n")
            sys.stderr.flush()

        logger.info(f"Call {call_sid} answered (human) - enqueued with parallel rep dial to {rep_number}")
        return response

    def _dial_rep_for_queue(
        self,
        rep_number: str,
        queue_name: str,
        original_call_sid: str,
        lead: Optional[DialerLead] = None,
        call_record: Optional[DialerCall] = None
    ):
        """
        Dial rep/CTM to connect them to a queued lead.

        Called in parallel with enqueue - the lead hears the hold message
        while this dials the rep. When rep answers, they connect to the queue.

        Key feature: Uses lead's phone number as caller ID so CTM displays
        the patient's actual number instead of the Twilio number.
        """
        webhook_base = settings.TWILIO_WEBHOOK_BASE_URL or "http://localhost:8000"

        # Get lead's phone number - this is what CTM should display
        lead_phone = None
        if lead and hasattr(lead, 'phone_number') and lead.phone_number:
            lead_phone = lead.phone_number
        elif call_record and hasattr(call_record, 'to_number') and call_record.to_number:
            lead_phone = call_record.to_number

        # Get lead's name for logging
        lead_name = None
        if lead and hasattr(lead, 'name') and lead.name:
            lead_name = lead.name
        elif call_record and hasattr(call_record, 'lead_name') and call_record.lead_name:
            lead_name = call_record.lead_name

        # Fallback caller ID (Twilio number) in case lead phone doesn't work
        fallback_caller_id = self._config.default_from_number
        if lead:
            fallback_caller_id = self._select_from_number(lead)

        # PRIMARY: Use lead's phone number as caller ID so CTM sees the patient's number
        # This allows CTM to display the actual patient phone number
        # If Twilio rejects it, we'll fall back to the Twilio number
        caller_id = lead_phone if lead_phone else fallback_caller_id

        try:
            # Encode queue name for URL
            queue_encoded = urllib.parse.quote(queue_name)

            # Call the rep/CTM - when they answer, connect them to the queue
            # Using lead's phone as caller ID so CTM displays patient's number
            call = self._twilio_client.calls.create(
                to=rep_number,
                from_=caller_id,
                url=f"{webhook_base}/auto-dialer/webhook/rep-dequeue?queue={queue_encoded}",
                status_callback=f"{webhook_base}/auto-dialer/webhook/rep-dial-status?original_sid={original_call_sid}",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                timeout=30
            )

            sys.stderr.write(f"[PARALLEL] Dialed rep {rep_number} with caller_id={caller_id} "
                           f"(lead: {lead_name}, phone: {lead_phone}) for queue {queue_name}\n")
            sys.stderr.flush()
            logger.info(f"Dialed rep {rep_number} for queue {queue_name}, "
                       f"caller_id={caller_id}, lead_name={lead_name}, lead_phone={lead_phone}")

        except Exception as e:
            # If using lead's phone failed (Twilio rejected it), retry with Twilio number
            if lead_phone and caller_id == lead_phone and "from" in str(e).lower():
                sys.stderr.write(f"[PARALLEL] Lead phone rejected as caller ID, retrying with Twilio number\n")
                sys.stderr.flush()
                logger.warning(f"Lead phone {lead_phone} rejected as caller ID, retrying with {fallback_caller_id}")
                try:
                    call = self._twilio_client.calls.create(
                        to=rep_number,
                        from_=fallback_caller_id,
                        url=f"{webhook_base}/auto-dialer/webhook/rep-dequeue?queue={urllib.parse.quote(queue_name)}",
                        status_callback=f"{webhook_base}/auto-dialer/webhook/rep-dial-status?original_sid={original_call_sid}",
                        status_callback_event=["initiated", "ringing", "answered", "completed"],
                        timeout=30
                    )
                    sys.stderr.write(f"[PARALLEL] Retry succeeded with Twilio number {fallback_caller_id}\n")
                    sys.stderr.flush()
                    return
                except Exception as retry_e:
                    logger.error(f"Retry also failed: {retry_e}")

            sys.stderr.write(f"[PARALLEL] ERROR dialing rep: {e}\n")
            sys.stderr.flush()
            logger.error(f"Failed to dial rep for queue: {e}")

    async def handle_call_status(self, call_sid: str, status: str, duration: Optional[int] = None):
        """Handle call status updates from Twilio with retry cadence and DNC logic."""
        import sys
        sys.stderr.write(f"[STATUS] handle_call_status: {call_sid} -> {status} (duration={duration})\n")
        sys.stderr.flush()
        logger.info(f"Call status update: {call_sid} -> {status}")

        # Check if this call was already handled by the timeout handler (Redis only)
        try:
            if self._store.is_timeout_handled(call_sid):
                sys.stderr.write(f"[STATUS] Call {call_sid} already handled by timeout - skipping\n")
                sys.stderr.flush()
                logger.info(f"Call {call_sid} already handled by timeout handler - skipping webhook")
                return
        except Exception as e:
            logger.warning(f"[REDIS] Failed to check timeout handled for {call_sid}: {e}")

        # Get call from Redis (single source of truth)
        call = None
        lead = None
        try:
            redis_result = self._store.get_active_call(call_sid)
            if redis_result:
                _rep_id, call = redis_result
                sys.stderr.write(f"[STATUS] Call found in Redis. lead_id={call.lead_id}\n")
                sys.stderr.flush()
                # Get lead from Redis
                if call.lead_id and self._rep_id:
                    lead = self._store.get_lead_for_call(self._rep_id, str(call.lead_id))
        except Exception as e:
            logger.warning(f"[REDIS] Failed to get active call {call_sid}: {e}")

        if not call:
            # FALLBACK: Call not in memory (restart/timing issue)
            # Try to find the lead in database by looking up the call via Twilio API
            logger.warning(f"Call {call_sid} not found in active calls - attempting database fallback")
            try:
                client = self._get_twilio_client()
                twilio_call = client.calls(call_sid).fetch()
                phone_number = twilio_call.to

                # Look up lead in database by phone number
                with self._db_session_scope() as db:
                    from app.models.sqlalchemy_models import PowerDialerLead
                    db_lead = db.query(PowerDialerLead).filter(
                        PowerDialerLead.phone_number == phone_number,
                        PowerDialerLead.dialer_status.in_(['calling', 'new'])
                    ).first()

                    if db_lead:
                        logger.info(f"Found lead in database: {db_lead.id}")
                        # Create a temporary lead object for processing
                        # IMPORTANT: Include attempts from DB to ensure correct retry cadence
                        lead = DialerLead(
                            id=str(db_lead.id),
                            phone_number=db_lead.phone_number,
                            name=db_lead.full_name,
                            attempts=db_lead.attempts or 0,  # FIX: Include attempts from DB
                            created_at=db_lead.created_at or datetime.utcnow(),  # FIX: Include created_at for age calculation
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
                        logger.warning(f"Could not find lead for phone {mask_phone(phone_number)}")
                        return
            except Exception as e:
                logger.error(f"Failed to lookup call from Twilio: {e}")
                return

        if status == "in-progress":
            # With AMD enabled, "in-progress" means Twilio started analyzing (NOT that a human answered)
            # The actual human detection happens in the "answered" webhook with AnsweredBy parameter
            # So we just mark the call as potentially answered, but DON'T set rep unavailable yet
            call.status = CallOutcome.ANSWERED
            call.answered_at = datetime.utcnow()  # Capture answer detection timestamp
            call.transferred_at = datetime.utcnow()

            # ⏱️ TIMING CALCULATION - Ring Time (from call start to answer detection)
            if call.started_at and call.answered_at:
                call.ring_time = int((call.answered_at - call.started_at).total_seconds())
                logger.info(f"[TIMING] Call {call_sid} ring_time: {call.ring_time}s")

            # Track call transferred (Phase 1 Integration Point 2: Call Transferred)
            try:
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.update_call_status(
                        call_sid=call_sid,
                        status='transferred',
                        timestamp=call.transferred_at,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics status tracking failed for call {call_sid}: {e}")
                # Don't let analytics failures break dialer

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

            # ⏱️ TIMING CALCULATIONS - Wait Time & Talk Time
            # Wait Time: From call start to transfer/rep answer (how long lead waited to talk to rep)
            if call.started_at and call.transferred_at:
                call.wait_time = int((call.transferred_at - call.started_at).total_seconds())
                logger.info(f"[TIMING] Call {call_sid} wait_time: {call.wait_time}s")

            # Talk Time: From transfer/rep answer to call end (actual conversation duration)
            if call.transferred_at and call.ended_at:
                call.talk_time = int((call.ended_at - call.transferred_at).total_seconds())
                logger.info(f"[TIMING] Call {call_sid} talk_time: {call.talk_time}s")
                logger.info(f"[TIMING] Call {call_sid} SUMMARY - ring:{call.ring_time}s, wait:{call.wait_time}s, talk:{call.talk_time}s, total:{call.duration_seconds}s")

            # Outcome classification:
            # - rep bridged + talk_time < MIN_TALK_SECONDS → 'voicemail' (rep
            #   heard a greeting and bailed)
            # - rep bridged + talk_time >= MIN_TALK_SECONDS → 'completed'
            #   (real conversation)
            # - rep not bridged → 'completed' for compatibility; the row will
            #   also be processed by the dial-status / transfer-complete
            #   webhook path which writes the more specific outcome.
            from app.constants.dialer_outcomes import MIN_TALK_SECONDS as _MTS
            if (
                call.was_transferred
                and call.talk_time is not None
                and call.talk_time < _MTS
            ):
                completed_outcome = 'voicemail'
            else:
                completed_outcome = 'completed'

            try:
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome=completed_outcome,
                        ended_at=call.ended_at,
                        total_duration=duration,
                        transfer_success=call.was_transferred,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics completion tracking failed for call {call_sid}: {e}")
                # Don't let analytics failures break dialer — the finalizer
                # task (finalize_pending_call_attempts) will recover any row
                # that stays NULL within 15 minutes.

            # LAYER 2: Check if this was a successful human contact
            # Only mark as contacted if:
            # 1. Call was transferred to rep (claim screen shown), AND
            # 2. Duration >= 50 seconds (genuine conversation)
            # This prevents iPhone screening and short calls from being marked as contacted
            if call.was_transferred and duration and duration >= 50 and self._config.auto_dnc_on_contact:
                # DNC: Mark lead as contacted, add to blocked list
                if lead:
                    lead.status = LeadStatus.CONTACTED
                    lead.blocked_at = datetime.utcnow()
                    lead.blocked_reason = "contacted"

                    # Update database: contacted
                    self._update_lead_status_in_db(lead.id, 'contacted')

                    # Sync to all duplicates of this phone across all facilities
                    from app.services.lead_duplicate_sync import sync_lead_status_to_duplicates_standalone
                    sync_lead_status_to_duplicates_standalone(
                        lead_id=int(lead.id), phone_number=lead.phone_number,
                        new_status='contacted', reason='contacted',
                    )

                    logger.info(
                        f"DNC: Lead {lead.phone_number} marked as CONTACTED after {duration}s transferred call "
                        f"(transferred={call.was_transferred})"
                    )
                # Moved to history, rep will make decision (claim vs keep_in_dialer)
            elif call.was_transferred and duration and duration < 50:
                # Call was transferred but too short
                # Check if rep actually answered (rep_connected flag)
                rep_connected = getattr(call, 'rep_connected', False)
                if rep_connected:
                    # Rep answered but call was short - wait for rep to make decision
                    logger.info(
                        f"Call {call_sid} transferred, rep connected, short ({duration}s) - "
                        f"waiting for rep decision (claim vs keep_in_dialer)"
                    )
                    # Lead will be rescheduled if rep clicks "Keep in Dialer"
                else:
                    # Rep never answered - this is iPhone screening!
                    # Schedule for retry immediately (don't wait for rep decision that won't come)
                    logger.warning(
                        f"Call {call_sid} transferred but rep NEVER connected ({duration}s) - "
                        f"iPhone screening detected, scheduling retry"
                    )
                    if lead:
                        lead.last_outcome = CallOutcome.SCREENING
                        lead.status = 'new'
                        self._schedule_retry(lead)
            elif not call.was_transferred:
                # Call was answered but never transferred (iPhone screening, early hangup)
                # Schedule for retry
                logger.info(
                    f"Call {call_sid} answered but not transferred ({duration}s) - "
                    f"likely iPhone screening, will reschedule"
                )
                if lead:
                    lead.last_outcome = CallOutcome.NO_ANSWER
                    lead.status = 'new'
                    self._schedule_retry(lead)

            # Move to history and remove from active calls
            self._append_to_call_history(call)
            if self._rep_id:
                self._store.remove_active_call(self._rep_id, call_sid)
            self._clear_current_call_tracking(call_sid)
            if self._rep_id:
                self._store.increment_counter(self._rep_id, "completed_today")

            # Rep is now available for next call
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, rep_available=True)
                # Broadcast call_ended so frontend claim modal closes immediately
                asyncio.create_task(broadcast_call_ended(self._rep_id, call_sid))
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} completed - REP NOW AVAILABLE\n")
            sys.stderr.flush()

        elif status in ["no-answer", "canceled"]:
            # Treat canceled (timeout after 20s app cancel or Twilio fallback) same as no-answer
            # This also handles iPhone spam screening rejections

            # LAYER 3: Detect iPhone screening (call answered but hung up quickly)
            screening_detected = False
            if status == "canceled" and call.status == CallOutcome.ANSWERED and duration and duration < 15:
                # Call was marked as answered (AMD said human), but hung up in < 15 seconds
                # This is likely iPhone screening rejection
                screening_detected = True
                logger.warning(
                    f"[SCREENING DETECTED] Call {call_sid} answered but hung up after {duration}s - "
                    f"likely iPhone spam screening. Will reschedule for retry."
                )

            call.status = CallOutcome.SCREENING if screening_detected else CallOutcome.NO_ANSWER
            if self._rep_id:
                self._store.increment_counter(self._rep_id, "no_answers_today")

            # Track no-answer/canceled/screening outcome (Phase 1 Integration Point 4: No-Answer)
            try:
                with SessionLocal() as analytics_db:
                    outcome = 'screening_detected' if screening_detected else 'no_answer'
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome=outcome,
                        ended_at=datetime.utcnow(),
                        total_duration=duration,
                        transfer_success=False,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics no-answer tracking failed for call {call_sid}: {e}")
                # Don't let analytics failures break dialer

            # RETRY CADENCE: Schedule retry if under max attempts
            if lead:
                lead.last_outcome = CallOutcome.SCREENING if screening_detected else CallOutcome.NO_ANSWER
                lead.status = 'new'  # ← FIX: Update in-memory object
                self._schedule_retry(lead)
                # Status already updated by _schedule_retry(), no need to overwrite

            self._append_to_call_history(call)
            if self._rep_id:
                self._store.remove_active_call(self._rep_id, call_sid)
            self._clear_current_call_tracking(call_sid)

            # CRITICAL: Always clear decision flags and make rep available
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, rep_available=True)
                asyncio.create_task(broadcast_call_ended(self._rep_id, call_sid))
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} no-answer/canceled - REP NOW AVAILABLE, DECISION CLEARED\n")
            sys.stderr.flush()

            logger.info(f"Call {call_sid} {'canceled (likely spam screening or early hangup)' if status == 'canceled' else 'no-answer'} - scheduled for retry")

        elif status == "busy":
            call.status = CallOutcome.BUSY

            # Track busy outcome (Phase 1 Integration Point 5: Other Outcomes)
            try:
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome='busy',
                        ended_at=datetime.utcnow(),
                        transfer_success=False,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics busy tracking failed for call {call_sid}: {e}")
                # Don't let analytics failures break dialer

            # RETRY CADENCE: Schedule retry for busy as well
            if lead:
                lead.last_outcome = CallOutcome.BUSY
                lead.status = 'new'  # ← FIX: Update in-memory object
                self._schedule_retry(lead)
                # Status already updated by _schedule_retry(), no need to overwrite

            self._append_to_call_history(call)
            if self._rep_id:
                self._store.remove_active_call(self._rep_id, call_sid)
            self._clear_current_call_tracking(call_sid)

            # Rep is available for next call (call wasn't answered)
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, rep_available=True)
                asyncio.create_task(broadcast_call_ended(self._rep_id, call_sid))
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} busy - REP NOW AVAILABLE\n")
            sys.stderr.flush()

            logger.info(f"Call {call_sid} busy - scheduled for retry")

        elif status == "voicemail":
            # AMD detected a machine before any rep bridge — we've already hung
            # up both legs. Per the new outcome taxonomy this is 'no_answer'
            # (lead didn't pick up; their machine did). The in-memory
            # CallOutcome.VOICEMAIL stays for retry-cadence logic — it's a
            # separate signal from the DB outcome column.
            call.status = CallOutcome.VOICEMAIL
            if self._rep_id:
                self._store.increment_counter(self._rep_id, "no_answers_today")

            try:
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome='no_answer',
                        ended_at=datetime.utcnow(),
                        transfer_success=False,
                        organization_id=self._organization_id,
                        db=analytics_db
                    )
            except Exception as e:
                logger.error(f"Analytics AMD-machine tracking failed for call {call_sid}: {e}")
                # Don't let analytics failures break dialer — finalizer task
                # (rep_analytics_tasks.finalize_pending_call_attempts) will
                # pick this up within 15min if the row stays NULL.

            sys.stderr.write(f"[STATUS] Call {call_sid} AMD-machine detected (outcome=no_answer)\n")
            sys.stderr.flush()

            # RETRY CADENCE: Schedule retry for voicemail
            if lead:
                sys.stderr.write(f"[STATUS] Lead found: {lead.id}, phone={lead.phone_number}, attempts={lead.attempts}\n")
                sys.stderr.flush()
                lead.last_outcome = CallOutcome.VOICEMAIL
                lead.status = 'new'
                self._schedule_retry(lead)
                sys.stderr.write(f"[STATUS] Retry scheduled for lead {lead.id}\n")
                sys.stderr.flush()
            else:
                sys.stderr.write(f"[STATUS] ⚠️ NO LEAD FOUND for call {call_sid} - cannot schedule retry!\n")
                sys.stderr.flush()
                logger.warning(f"[VOICEMAIL] No lead found for call {call_sid} - retry NOT scheduled")

            self._append_to_call_history(call)
            if self._rep_id:
                self._store.remove_active_call(self._rep_id, call_sid)
            self._clear_current_call_tracking(call_sid)

            # Rep is available for next call
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, rep_available=True)
                asyncio.create_task(broadcast_call_ended(self._rep_id, call_sid))
            self.clear_pending_decision()
            sys.stderr.write(f"[STATUS] Call {call_sid} voicemail - REP NOW AVAILABLE\n")
            sys.stderr.flush()

            # Mark as handled so the subsequent Twilio "completed" callback is skipped
            try:
                self._store.mark_timeout_handled(call_sid)
            except Exception:
                pass

            logger.info(f"Call {call_sid} voicemail - scheduled for retry")

        elif status == "failed":
            call.status = CallOutcome.FAILED
            if lead:
                lead.last_outcome = CallOutcome.FAILED
                lead.status = LeadStatus.FAILED

                # Update database: invalid
                self._update_lead_status_in_db(lead.id, 'invalid')

            self._append_to_call_history(call)
            if self._rep_id:
                self._store.remove_active_call(self._rep_id, call_sid)
            self._clear_current_call_tracking(call_sid)

            # Rep is available for next call (call failed)
            if self._rep_id:
                self._store.update_state_fields(self._rep_id, rep_available=True)
                asyncio.create_task(broadcast_call_ended(self._rep_id, call_sid))
            self.clear_pending_decision()  # Clear any pending decision state
            sys.stderr.write(f"[STATUS] Call {call_sid} failed - REP NOW AVAILABLE\n")
            sys.stderr.flush()

            logger.info(f"Call {call_sid} failed - not retrying")

        # ======================================================================
        # Salesforce Activity Logging: Log EVERY call attempt to Salesforce
        # ======================================================================
        # Fires for all terminal statuses so every dial is tracked in SF.
        # Non-terminal statuses (initiated, ringing, in-progress) are skipped.
        terminal_statuses = {"completed", "no-answer", "canceled", "busy", "voicemail", "failed"}
        if status in terminal_statuses and lead:
            if status == "completed":
                is_standalone = settings.DIALER_MODE == "standalone"
                if call.was_transferred and duration and duration >= 50:
                    sf_outcome = "Connected" if is_standalone else "Connected - Transferred to Rep"
                elif call.was_transferred and duration and duration < 50:
                    sf_outcome = "Connected - Short Call" if is_standalone else "Answered - Short Call"
                elif not call.was_transferred and duration and duration > 0:
                    sf_outcome = "Connected - Rep Unavailable" if is_standalone else "Answered - Not Transferred"
                else:
                    sf_outcome = "Completed"
            elif status == "voicemail":
                sf_outcome = "Voicemail"
            elif status == "busy":
                sf_outcome = "Busy"
            elif status == "failed":
                sf_outcome = "Failed"
            elif call.status == CallOutcome.SCREENING:
                sf_outcome = "iPhone Screening"
            else:
                sf_outcome = "No Answer"

            try:
                asyncio.create_task(
                    salesforce_service.log_call_to_salesforce_background(
                        lead_id=int(lead.id),
                        rep_name=getattr(self, '_rep_name', f'Rep {self._rep_id}'),
                        attempt_number=lead.attempts or 0,
                        outcome=sf_outcome,
                        duration_seconds=duration or call.duration_seconds,
                        facility_name=lead.account_name,
                        campaign_name=getattr(lead, 'campaign_name', None)
                    )
                )
            except Exception as e:
                logger.error(f"Failed to create SF logging task for call {call_sid}: {e}")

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

    async def redial_lead(self, lead_id: int) -> Optional[DialerCall]:
        """
        Ad-hoc redial of a specific lead, bypassing the dialer queue + schedule.

        Unlike `make_test_call`, this places a real dial against the actual lead
        row, which means:
          - Updates the DB and increments `attempts` / `attempts_today` /
            `last_attempt_date` through the normal
            `_update_lead_in_db(..., increment_attempts=True)` path.
          - The claim modal shows the lead's real name + facility + form data.
          - `next_retry_at` is untouched — the normal cadence resumes if the
            dialer is running.

        This path bypasses the atomic claim check, since the rep is explicitly
        asking to call this lead from Recent Calls — the lead may already be
        in a non-claimable state like `connected` or `contacted`. We also
        reset `dialer_status` back to `calling` so `_place_call` sees a state
        consistent with a fresh dial.
        """
        from app.db.session import SessionLocal
        from app.models.sqlalchemy_models import PowerDialerLead

        with SessionLocal() as db:
            db_lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
            if not db_lead:
                logger.warning(f"[REDIAL] Lead {lead_id} not found")
                return None
            # Reset to a claimable state so _place_call's atomic claim succeeds.
            db_lead.dialer_status = 'new'
            db_lead.last_connected_rep_id = self._rep_id
            db_lead.updated_at = datetime.utcnow()
            db.commit()
            dialer_lead = self._convert_db_lead_to_dialer_lead(db_lead)

        logger.info(f"[REDIAL] Rep {self._rep_id} redialing lead {lead_id} ({dialer_lead.phone_number})")
        return await self._place_call(dialer_lead)

    # =========================================================================
    # Stats & History
    # =========================================================================

    def get_recent_calls(self, limit: int = 50) -> List[DialerCall]:
        """Get active calls + recent call history from Redis."""
        if not self._rep_id:
            return []
        try:
            # Active calls first (dialing/in-progress), then completed history
            active = self._store.get_all_active_calls(self._rep_id)
            history = self._store.get_call_history(self._rep_id, limit=limit)
            # Deduplicate by call_sid (active calls take precedence)
            seen = {c.call_sid for c in active}
            combined = list(active)
            for c in history:
                if c.call_sid not in seen:
                    combined.append(c)
                    seen.add(c.call_sid)
            return combined[:limit]
        except Exception as e:
            logger.warning(f"[REDIS] Failed to get calls for rep {self._rep_id}: {e}")
        return []

    def get_stats(self) -> Dict[str, Any]:
        """Get dialer statistics from Redis."""
        state = self.get_state()
        return {
            "status": state.status.value if hasattr(state.status, 'value') else str(state.status),
            "is_paused": state.is_paused,
            "active_calls": self._store.get_active_calls_count(self._rep_id) if self._rep_id else 0,
            "queued_leads": len(self._lead_queue),
            "completed_today": state.completed_today,
            "transferred_today": state.transferred_today,
            "no_answers_today": state.no_answers_today,
            "started_at": state.started_at.isoformat() if state.started_at else None,
            "last_call_at": state.last_call_at.isoformat() if state.last_call_at else None,
        }

    def reset_daily_stats(self):
        """Reset daily statistics (call at midnight)."""
        if self._rep_id:
            self._store.update_state_fields(
                self._rep_id,
                completed_today=0,
                transferred_today=0,
                no_answers_today=0,
            )
        logger.info("Daily stats reset")

    # =========================================================================
    # Retry Cadence Logic
    # =========================================================================

    def _schedule_retry(self, lead: DialerLead):
        """
        Schedule retry based on lead's CURRENT age using age-appropriate cadence.

        Agent 1 (Day 1, 0-24h):   2min, 15min, 30min, 1hr, 4hr, 1day
        Agents 2-7 (Days 2-7):    3hr, 4hr
        Agent 8 (Day 8+, stale):  Random 3-12hr
        """
        from datetime import timezone as tz

        # Calculate current lead age with proper timezone handling
        now_utc = datetime.now(tz.utc)
        if hasattr(lead, 'created_at') and lead.created_at:
            lead_created = lead.created_at
            # Ensure created_at is timezone-aware for accurate comparison
            if lead_created.tzinfo is None:
                # Assume naive datetime is UTC (database stores UTC)
                lead_created = lead_created.replace(tzinfo=tz.utc)
            lead_age_hours = (now_utc - lead_created).total_seconds() / 3600
        else:
            # Fallback: assume fresh if no created_at
            lead_age_hours = 0

        # Get age-based configuration
        max_attempts = self._get_max_attempts_for_age(lead_age_hours)
        retry_cadence = self._get_retry_cadence_for_age(lead_age_hours)
        age_group = self._get_age_group_for_lead(lead_age_hours)

        # Debug logging to diagnose retry cadence issues
        logger.info(
            f"[RETRY-CADENCE-DEBUG] Lead {lead.id}: created_at={lead.created_at}, "
            f"now_utc={now_utc.isoformat()}, age_hours={lead_age_hours:.2f}, "
            f"age_group={age_group}, cadence={retry_cadence}, attempts={lead.attempts}"
        )

        # Check if exhausted - only permanently exhaust if at ULTIMATE cap (13 attempts)
        # With cumulative model: New=5, Recent=8, Older=11, Stale=13
        ULTIMATE_MAX_ATTEMPTS = 13

        if lead.attempts >= ULTIMATE_MAX_ATTEMPTS:
            # Truly exhausted - no more attempts ever
            lead.status = LeadStatus.COMPLETED
            logger.info(
                f"[{age_group.upper()}] Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
                f"PERMANENTLY exhausted ({lead.attempts}/{ULTIMATE_MAX_ATTEMPTS} lifetime attempts)"
            )
            self._update_lead_status_in_db(lead.id, 'not_interested')
            return
        elif lead.attempts >= max_attempts:
            # Exhausted for current age group, but will have more attempts when lead ages
            # Schedule retry for when lead ages into next group (don't mark not_interested!)
            # Calculate time until lead ages into next group
            if age_group == "new":
                hours_until_next = 24 - lead_age_hours  # Until Recent (24h)
            elif age_group == "recent":
                hours_until_next = 72 - lead_age_hours  # Until Older (72h)
            elif age_group == "older":
                hours_until_next = 168 - lead_age_hours  # Until Stale (168h)
            else:
                # Should not happen - stale leads with 15 attempts handled above
                hours_until_next = 0

            # Schedule retry for when lead ages + small buffer
            delay_minutes = max(60, int(hours_until_next * 60) + 30)  # At least 1 hour, plus 30 min buffer
            retry_at = datetime.utcnow() + timedelta(minutes=delay_minutes)

            lead.next_retry_at = retry_at
            lead.status = LeadStatus.SCHEDULED

            logger.info(
                f"[{age_group.upper()}] Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
                f"exhausted for current age group ({lead.attempts}/{max_attempts}), "
                f"scheduling retry in {delay_minutes} min when lead ages to next group"
            )

            self._update_lead_in_db(
                lead.id,
                dialer_status='scheduled',
                next_retry_at=retry_at
            )
            return

        # Get retry delay for this attempt (0-indexed)
        # Use max(0, ...) to prevent negative indexing if attempts is 0
        attempt_index = max(0, min(lead.attempts - 1, len(retry_cadence) - 1))
        delay_minutes = retry_cadence[attempt_index]

        # Add jitter to prevent multiple leads from having identical retry times
        import random
        jitter_seconds = random.randint(0, 30)
        retry_at = datetime.utcnow() + timedelta(minutes=delay_minutes, seconds=jitter_seconds)

        lead.next_retry_at = retry_at
        lead.status = LeadStatus.SCHEDULED

        # Update database: set to 'scheduled' so main loop ignores until retry time
        import sys
        sys.stderr.write(f"[SCHEDULE-RETRY] Updating DB: lead_id={lead.id}, status='scheduled', next_retry_at={retry_at}\n")
        sys.stderr.flush()
        self._update_lead_in_db(
            lead.id,
            dialer_status='scheduled',
            next_retry_at=retry_at
        )
        sys.stderr.write(f"[SCHEDULE-RETRY] ✅ Database updated for lead {lead.id}\n")
        sys.stderr.flush()

        logger.info(
            f"[{age_group.upper()}] Lead {lead.phone_number} (age: {lead_age_hours:.1f}h) "
            f"scheduled for retry #{lead.attempts + 1}/{max_attempts} "
            f"in {delay_minutes} min + {jitter_seconds}s jitter (at {retry_at.strftime('%H:%M:%S')})"
        )

        # Legacy: Add to in-memory scheduled list (for backward compatibility)
        self._scheduled_leads.append(lead)

        # Diagnostic logging to track lead state
        logger.info(
            f"Lead {lead.id} scheduled: dialer_status={'scheduled' if lead.status == LeadStatus.SCHEDULED else 'new'}, "
            f"next_retry_at={retry_at.strftime('%Y-%m-%d %H:%M:%S')}, attempts={lead.attempts}"
        )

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
        lead = None
        phone_number = None

        # Try Redis lead lookup first
        if self._rep_id:
            try:
                lead = self._store.get_lead_for_call(self._rep_id, str(lead_id))
            except Exception:
                pass

        if not lead:
            # Try to find in queue
            for q_lead in self._lead_queue:
                if q_lead.id == lead_id:
                    lead = q_lead
                    break

        if not lead:
            # Lead not in memory - query database directly
            try:
                with self._db_session_scope() as db:
                    lead_id_int = int(lead_id)
                    query = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id_int)
                    if self._organization_id:
                        query = query.filter(PowerDialerLead.organization_id == self._organization_id)
                    db_lead = query.first()

                    if not db_lead:
                        logger.warning(f"Lead {lead_id} not found in database for blocking")
                        return False

                    # Get phone number from database
                    phone_number = db_lead.phone_number
                    logger.info(f"Found lead {lead_id} in database (not in memory)")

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

        # Update database status to 'do_not_call'
        self._update_lead_status_in_db(lead_id, 'do_not_call')

        # Sync to all duplicates of this phone across all facilities
        from app.services.lead_duplicate_sync import sync_lead_status_to_duplicates_standalone
        sync_lead_status_to_duplicates_standalone(
            lead_id=int(lead_id), phone_number=phone_number,
            new_status='do_not_call', reason=reason,
        )

        logger.info(f"Blocked lead ID: {lead_id} (reason: {reason})")
        return True

    def unblock_lead(self, phone_number: str) -> bool:
        """
        Remove a phone number from the block/DNC list.
        Also updates the database to reset status to 'new' and clear blocked fields.
        """
        import sys
        sys.stderr.write(f"[UNBLOCK] Starting unblock for phone: {phone_number}\n")
        sys.stderr.flush()

        # Remove from in-memory DNC list
        if phone_number in self._blocked_numbers:
            del self._blocked_numbers[phone_number]
            sys.stderr.write(f"[UNBLOCK] Removed from in-memory blocked list\n")
            sys.stderr.flush()

        # Update database: find lead by phone number and reset all blocked fields
        # Try multiple phone number formats to handle different storage formats
        try:
            with self._db_session_scope() as db:
                # Build list of possible phone formats to search
                digits = ''.join(filter(str.isdigit, phone_number))
                phone_formats = [phone_number]  # Original format

                if len(digits) == 10:
                    phone_formats.extend([
                        f"+1{digits}",      # E.164 format
                        digits,              # Just digits
                        f"1{digits}",        # With country code, no +
                    ])
                elif len(digits) == 11 and digits.startswith("1"):
                    phone_formats.extend([
                        f"+{digits}",        # E.164 format
                        digits,              # Just digits
                        digits[1:],          # Without country code
                        f"+1{digits[1:]}",   # E.164 without leading 1
                    ])

                sys.stderr.write(f"[UNBLOCK] Searching for phone formats: {phone_formats}\n")
                sys.stderr.flush()

                # Search for lead with any of these formats
                from sqlalchemy import or_
                query = db.query(PowerDialerLead).filter(
                    or_(*[PowerDialerLead.phone_number == fmt for fmt in phone_formats])
                )
                if self._organization_id:
                    query = query.filter(PowerDialerLead.organization_id == self._organization_id)
                db_lead = query.first()

                if db_lead:
                    sys.stderr.write(f"[UNBLOCK] Found lead ID {db_lead.id} with phone {db_lead.phone_number}, current status: {db_lead.dialer_status}\n")
                    sys.stderr.flush()

                    db_lead.dialer_status = 'new'
                    db_lead.blocked_at = None  # Clear blocked timestamp
                    db_lead.blocked_reason = None  # Clear blocked reason
                    db_lead.attempts = 0  # Reset attempts so lead gets fresh start
                    db_lead.next_retry_at = None  # Clear any scheduled retry
                    db_lead.last_outcome = None  # Clear last outcome
                    db_lead.updated_at = datetime.utcnow()
                    # commit happens automatically in context manager

                    sys.stderr.write(f"[UNBLOCK] Successfully unblocked lead {db_lead.id}, new status: new\n")
                    sys.stderr.flush()
                    logger.info(f"Unblocked lead {db_lead.id} (DB status reset to 'new', cleared blocked fields)")
                    return True
                else:
                    sys.stderr.write(f"[UNBLOCK] No lead found with phone {mask_phone(phone_number)} in any format\n")
                    sys.stderr.flush()
                    logger.warning(f"Unblock: No lead found for phone {mask_phone(phone_number)}")
                    return True  # Still return True since we may have removed from in-memory

        except Exception as e:
            sys.stderr.write(f"[UNBLOCK] Exception: {e}\n")
            sys.stderr.flush()
            logger.error(f"Failed to unblock {mask_phone(phone_number)} in database: {e}")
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
            with self._db_session_scope() as db:
                query = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id)
                if self._organization_id:
                    query = query.filter(PowerDialerLead.organization_id == self._organization_id)
                db_lead = query.first()

                if not db_lead:
                    logger.warning(f"Reset failed: Lead {lead_id} not found")
                    return False

                # Reset attempts and clear retry scheduling
                db_lead.attempts = 0
                db_lead.next_retry_at = None
                db_lead.dialer_status = 'new'
                db_lead.last_outcome = None
                db_lead.updated_at = datetime.utcnow()
                phone_number = db_lead.phone_number
                # commit happens automatically in context manager

            logger.info(
                f"Reset lead {lead_id} ({phone_number}): "
                f"attempts=0, status=new, next_retry_at=NULL"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to reset lead {lead_id}: {e}")
            return False

    # =========================================================================
    # Account Management Functions (Database-Backed)
    # =========================================================================

    def _load_facility_assignments_from_db(self):
        """Load all facility rep assignments from database into memory cache."""
        try:
            print(f"[DIALER] _load_facility_assignments_from_db: Starting load...", flush=True)
            with self._db_session_scope() as db:
                query = db.query(FacilityRepAssignmentDB).filter(
                    FacilityRepAssignmentDB.is_active == True
                )
                if self._organization_id:
                    query = query.filter(FacilityRepAssignmentDB.organization_id == self._organization_id)
                assignments = query.all()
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
        Load only truly invalid phone numbers from database into memory cache.

        Only loads numbers where the blocked_reason indicates the number itself
        is invalid (not reachable), NOT numbers blocked because another lead
        with the same phone was contacted or marked DNC.

        Per-lead status filtering (contacted, DNC, etc.) is handled by the SQL
        query's dialer_status filter - a lead with status 'new' should be callable
        even if another lead record with the same phone was previously contacted.
        """
        try:
            with self._db_session_scope() as db:
                # Only load numbers that are genuinely invalid/unreachable
                # Do NOT block by contacted/DNC status - that's per-lead, not per-phone
                blocked_filters = [
                    PowerDialerLead.blocked_at.isnot(None),
                    PowerDialerLead.blocked_reason.in_([
                        'invalid_number',
                        'invalid_phone_format',
                        'undeliverable',
                    ]),
                ]
                if self._organization_id:
                    blocked_filters.append(PowerDialerLead.organization_id == self._organization_id)
                blocked_leads = db.query(PowerDialerLead).filter(
                    and_(*blocked_filters)
                ).all()

                loaded_count = 0
                for lead in blocked_leads:
                    if lead.phone_number and lead.phone_number not in self._blocked_numbers:
                        reason = lead.blocked_reason or 'invalid_number'
                        self._blocked_numbers[lead.phone_number] = reason
                        if self._rep_id:
                            self._store.add_blocked_number(self._rep_id, lead.phone_number, reason)
                        loaded_count += 1

                logger.info(f"Loaded {loaded_count} invalid phone numbers from database")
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
                facility_filters = [
                    PowerDialerLead.facility_name.isnot(None),
                    PowerDialerLead.facility_name != '',
                ]
                if self._organization_id:
                    facility_filters.append(PowerDialerLead.organization_id == self._organization_id)
                facility_data = db.query(
                    PowerDialerLead.facility_name,
                    func.count(PowerDialerLead.id).label('count'),
                    func.max(PowerDialerLead.facility_transfer_number).label('transfer_number')
                ).filter(
                    *facility_filters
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
                assign_filters = [
                    FacilityRepAssignmentDB.facility_name == facility_name,
                    FacilityRepAssignmentDB.rep_id == rep_id,
                ]
                if self._organization_id:
                    assign_filters.append(FacilityRepAssignmentDB.organization_id == self._organization_id)
                existing = db.query(FacilityRepAssignmentDB).filter(
                    *assign_filters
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
                        is_active=True,
                        organization_id=self._organization_id,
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
                remove_filters = [
                    FacilityRepAssignmentDB.facility_name == facility_name,
                    FacilityRepAssignmentDB.rep_id == rep_id,
                ]
                if self._organization_id:
                    remove_filters.append(FacilityRepAssignmentDB.organization_id == self._organization_id)
                db.query(FacilityRepAssignmentDB).filter(
                    *remove_filters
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
    _sync_lock = threading.Lock()  # For thread-safe sync access (webhooks)

    def __init__(self):
        self._sessions: Dict[int, AutoDialerService] = {}  # {rep_id: service}
        self._sessions_lock = asyncio.Lock()
        self._sessions_sync_lock = threading.Lock()  # For thread-safe sync session access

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
        """Get the singleton session manager instance (synchronous, thread-safe)."""
        if cls._instance is None:
            with cls._sync_lock:
                if cls._instance is None:  # Double-checked locking
                    cls._instance = cls()
        return cls._instance

    async def get_session(self, rep_id: int, rep_name: Optional[str] = None, organization_id: Optional[str] = None) -> AutoDialerService:
        """
        Get or create a dialer session for a specific rep.

        With Redis as source of truth, any instance can read state for any rep.
        The dialing loop is still pinned to one instance via the Redis lease,
        but get_state()/get_status_snapshot() work from any instance.
        """
        async with self._sessions_lock:
            if rep_id not in self._sessions:
                service = AutoDialerService(rep_id=rep_id, rep_name=rep_name, organization_id=organization_id)
                self._sessions[rep_id] = service
                logger.info(f"Created dialer session for rep {rep_id} ({rep_name})")
            else:
                if organization_id and not self._sessions[rep_id]._organization_id:
                    self._sessions[rep_id]._organization_id = organization_id
            return self._sessions[rep_id]

    def get_session_sync(self, rep_id: int, rep_name: Optional[str] = None, organization_id: Optional[str] = None) -> AutoDialerService:
        """
        Get or create a dialer session for a specific rep (synchronous, thread-safe).

        With Redis as source of truth, no remote proxy needed — state reads
        go through Redis from any instance.
        """
        with self._sessions_sync_lock:
            if rep_id not in self._sessions:
                service = AutoDialerService(rep_id=rep_id, rep_name=rep_name, organization_id=organization_id)
                self._sessions[rep_id] = service
                logger.info(f"Created dialer session for rep {rep_id} ({rep_name})")
            else:
                if organization_id and not self._sessions[rep_id]._organization_id:
                    self._sessions[rep_id]._organization_id = organization_id
            return self._sessions[rep_id]

    def get_all_sessions(self) -> Dict[int, AutoDialerService]:
        """Get all active sessions (for admin dashboard)."""
        return self._sessions.copy()

    def find_session_by_call_sid(self, call_sid: str) -> Optional[AutoDialerService]:
        """
        Find the session that owns a specific call via Redis O(1) lookup.

        Returns the local AutoDialerService if the rep has a session on this instance,
        or None if the call belongs to another instance (webhook handlers use
        Redis fallback paths for cross-instance calls).
        """
        try:
            store = get_dialer_store()
            result = store.get_active_call(call_sid)
            if result:
                rep_id, _call = result
                if rep_id in self._sessions:
                    logger.debug(f"Found call {call_sid} via Redis -> rep {rep_id} (local session)")
                    return self._sessions[rep_id]
                else:
                    logger.info(f"Call {call_sid} belongs to rep {rep_id} on another instance (Redis)")
                    return None
        except Exception as e:
            logger.warning(f"[REDIS] Failed to lookup call {call_sid}: {e}")

        logger.warning(f"Call {call_sid} not found in Redis")
        return None

    def get_all_sessions_status(self) -> List[dict]:
        """Get status snapshots of all sessions for admin dashboard.

        Combines local session snapshots with Redis snapshots from other instances.
        This ensures the admin dashboard shows ALL active dialer sessions across
        all backend instances, not just sessions on this instance.
        """
        # Start with local sessions
        local_snapshots = {
            rep_id: session.get_status_snapshot()
            for rep_id, session in self._sessions.items()
        }

        # Augment with Redis data for sessions on other instances
        try:
            store = get_dialer_store()
            redis_snapshots = store.get_all_sessions_snapshot()
            for snap in redis_snapshots:
                rep_id = snap.get("rep_id")
                if rep_id and rep_id not in local_snapshots:
                    local_snapshots[rep_id] = snap
        except Exception as e:
            logger.warning(f"[REDIS] Failed to get cross-instance sessions: {e}")

        return list(local_snapshots.values())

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


async def get_rep_dialer_session(rep_id: int, rep_name: Optional[str] = None, organization_id: Optional[str] = None) -> AutoDialerService:
    """
    Get the dialer session for a specific rep.

    This is the preferred way to get a dialer service instance.
    Each rep has their own independent session.

    Args:
        rep_id: The rep's user ID
        rep_name: The rep's display name (optional)
        organization_id: The rep's organization ID for tenant isolation

    Returns:
        AutoDialerService instance scoped to this rep
    """
    manager = await RepDialerSessionManager.get_instance()
    return await manager.get_session(rep_id, rep_name, organization_id)


def get_rep_dialer_session_sync(rep_id: int, rep_name: Optional[str] = None, organization_id: Optional[str] = None) -> AutoDialerService:
    """
    Get the dialer session for a specific rep (synchronous version).

    For use in FastAPI dependency injection.
    """
    manager = RepDialerSessionManager.get_instance_sync()
    return manager.get_session_sync(rep_id, rep_name, organization_id)


def get_service_for_call(call_sid: str) -> Optional[AutoDialerService]:
    """
    Find the service instance that owns a specific call.

    Used by webhooks to route call events to the correct session.
    Uses Redis O(1) lookup first, then falls back to local memory scan.
    Returns None if call is not found in any session.

    Args:
        call_sid: Twilio call SID

    Returns:
        AutoDialerService that owns the call, or None if not found
    """
    manager = RepDialerSessionManager.get_instance_sync()
    session = manager.find_session_by_call_sid(call_sid)
    return session  # Returns None if not found


def get_call_from_redis(call_sid: str) -> Optional[tuple]:
    """
    Look up a call directly from Redis by call_sid — O(1).

    Returns (rep_id, DialerCall) tuple or None if not found.
    This enables cross-instance webhook handling without needing the
    AutoDialerService instance.
    """
    try:
        store = get_dialer_store()
        return store.get_active_call(call_sid)
    except Exception as e:
        logger.warning(f"[REDIS] Failed to look up call {call_sid}: {e}")
        return None
