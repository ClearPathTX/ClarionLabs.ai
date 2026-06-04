"""
Auto-Dialer Schemas for the Transfer Dialer System.

This system dials leads, plays a brief AI message, and transfers to live reps.
"""

from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


# =============================================================================
# Facility Rep Assignment - Links reps to facilities from leads
# =============================================================================

class FacilityRepAssignment(BaseModel):
    """
    Assignment of a rep to a facility.
    Facility names come from power_dialer_leads.facility_name.
    """
    rep_id: int              # Database user ID
    rep_name: str            # Rep's display name
    is_active: bool = True   # Can be temporarily disabled


class Facility(BaseModel):
    """
    A facility that has leads to be dialed.
    Facility names come from power_dialer_leads.facility_name (not a separate table).
    """
    name: str                # Facility name from leads
    lead_count: int = 0      # Number of leads for this facility
    transfer_number: Optional[str] = None  # Transfer number for this facility
    assigned_reps: List[FacilityRepAssignment] = Field(default_factory=list)


class DialerStatus(str, Enum):
    """Status of the auto-dialer system."""
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


class CallOutcome(str, Enum):
    """Outcome of an individual call."""
    PENDING = "pending"
    DIALING = "dialing"
    ANSWERED = "answered"  # Human answered
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    TRANSFERRED = "transferred"  # Successfully transferred to rep
    COMPLETED = "completed"  # Call ended after transfer
    SCREENING = "screening"  # iPhone spam screening detected
    VOICEMAIL = "voicemail"  # AMD detected voicemail/answering machine


class LeadStatus(str, Enum):
    """Status of a lead in the dialing queue."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CONTACTED = "contacted"  # Successfully spoke with a human - moved to DNC
    BLOCKED = "blocked"  # Manually blocked/opted-out
    SCHEDULED = "scheduled"  # Scheduled for retry at a specific time


class DialerLead(BaseModel):
    """A lead to be dialed by the auto-dialer."""
    id: str
    phone_number: str
    name: Optional[str] = None
    area_code: Optional[str] = None
    state: Optional[str] = None
    source: Optional[str] = None  # Where the lead came from
    account_id: Optional[str] = None  # Which account/customer this lead belongs to
    account_name: Optional[str] = None  # Account name for display
    facility_transfer_number: Optional[str] = None  # Phone number to transfer calls to for this facility

    # Form responses from Meta Ads lead forms (insurance, treatment type, etc.)
    form_responses: Optional[Dict[str, Any]] = None  # Custom form questions & answers

    # Campaign attribution data (shows rep where lead came from)
    campaign_name: Optional[str] = None  # Meta Ads campaign name
    ad_name: Optional[str] = None  # Meta Ads ad name
    form_name: Optional[str] = None  # Meta Ads form name

    custom_data: Optional[Dict[str, Any]] = None
    status: LeadStatus = LeadStatus.PENDING
    attempts: int = 0
    max_attempts: int = 5  # Max retry attempts (dynamic based on lead age, 5 is max for new leads)
    attempts_today: int = 0  # Attempts made today (resets daily)
    daily_target: int = 1  # Per-day call target based on age group
    last_attempt: Optional[datetime] = None
    last_outcome: Optional[CallOutcome] = None
    next_retry_at: Optional[datetime] = None  # Scheduled retry time
    blocked_at: Optional[datetime] = None  # When lead was blocked/DNC'd
    blocked_reason: Optional[str] = None  # Why blocked: "contacted", "manual", "opt-out"
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Agent tracking (added for UI visibility)
    agent_id: Optional[int] = None  # Which agent (1-8) is handling this lead
    agent_name: Optional[str] = None  # Human-readable agent name (e.g., "Agent 1 - Day 1")
    lead_age_hours: Optional[float] = None  # Current age of lead in hours
    retry_step: Optional[str] = None  # Current step in retry cadence (e.g., "Attempt 2: IMMEDIATE", "Attempt 3: +15min")

    # Salesforce integration (for direct link to SF Lead record)
    salesforce_lead_id: Optional[str] = None
    salesforce_instance_url: Optional[str] = None


class DialerCall(BaseModel):
    """An individual call made by the auto-dialer."""
    id: str
    lead_id: str
    call_sid: str
    from_number: str
    to_number: str
    status: CallOutcome = CallOutcome.PENDING
    duration_seconds: Optional[int] = None
    started_at: Optional[datetime] = None  # When Twilio call was placed
    answered_at: Optional[datetime] = None  # When call was answered (AMD analysis start)
    transferred_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Timing metrics (calculated from timestamps above)
    ring_time: Optional[int] = None  # Seconds from start to answer
    wait_time: Optional[int] = None  # Seconds from start to transfer
    talk_time: Optional[int] = None  # Seconds from transfer to end

    # Transfer/Rep info - where this call is being routed to
    transfer_to_number: Optional[str] = None  # Rep's phone number receiving the call
    transfer_to_name: Optional[str] = None    # Rep's name (e.g., "James", "Russell")
    account_id: Optional[str] = None          # Which account/facility this lead belongs to
    account_name: Optional[str] = None        # Account display name

    # Lead context (embedded for instant rep visibility - no extra API call needed)
    lead_name: Optional[str] = None           # Lead's full name
    lead_state: Optional[str] = None          # Lead's state (e.g., "FL", "CA")
    form_responses: Optional[Dict[str, Any]] = None  # Custom form answers (insurance, treatment type, etc.)
    campaign_name: Optional[str] = None       # Meta Ads campaign name
    ad_name: Optional[str] = None             # Meta Ads ad name
    form_name: Optional[str] = None           # Meta Ads form name

    # Salesforce link — embedded so Recent Calls in the UI can show the SF
    # icon/link after the lead drops out of the active queue. Without this,
    # the frontend depends on linkedLead (queue lookup) which goes null
    # once the call completes, and the icon disappears.
    salesforce_lead_id: Optional[str] = None
    salesforce_instance_url: Optional[str] = None

    # Agent tracking (added for UI visibility)
    agent_id: Optional[int] = None  # Which agent (1-8) made this call
    agent_name: Optional[str] = None  # Human-readable agent name
    attempt_number: Optional[int] = None  # Which attempt this was (1-7 for Agent 1, etc.)
    retry_step: Optional[str] = None  # What step in cadence (e.g., "Attempt 2: IMMEDIATE")
    was_transferred: bool = False  # Track if call was actually transferred to rep (for contacted detection)
    rep_connected: bool = False  # rep_was_connected — set after dial leg COMPLETES (post-call)
    rep_connected_at: Optional[datetime] = None  # When rep answered the transfer (post-completion)
    # rep_picked_up_at: set the moment the rep's softphone answers (CallStatus=in-progress
    # on the rep-dial-status webhook). Unlike rep_connected/rep_connected_at — which only
    # land after the dial leg completes — this fires DURING the live conversation, so it
    # can be used to identify in-progress calls (e.g., the watchdog uses it to avoid
    # hanging up active conversations when a rep's heartbeat goes stale because their
    # browser tab is backgrounded).
    rep_picked_up_at: Optional[datetime] = None
    rep_call_sid: Optional[str] = None  # Twilio SID of the rep's call (so we can cancel if AMD detects voicemail)
    organization_id: Optional[str] = None  # Org ID for multi-tenant analytics (used by cross-instance webhooks)


class DialerConfig(BaseModel):
    """Configuration for the auto-dialer."""
    # Message to play when call is answered
    transfer_message: str = "This is a substance abuse and Mental health program connecting you to an agent now."

    # Rep phone number - where to transfer answered calls
    rep_phone_number: str = "+18447079193"  # Required: Rep's phone to receive transfers

    # CTM queue number - rep's dedicated CTM tracking number (overrides facility transfer)
    ctm_queue_number: Optional[str] = None

    # Twilio settings
    from_numbers: List[str] = []  # Pool of numbers to dial from (for local presence)
    calls_per_minute: int = 3  # Rate limit - max concurrent calls

    # HIPAA Compliance - Twilio HIPAA-eligible number
    # This number should be from a HIPAA-eligible Twilio subaccount
    # When configured, this number is ALWAYS used for all calls (required for healthcare)
    hipaa_compliant_number: str = ""  # HIPAA-compliant Twilio number - ALWAYS used when set

    # Local Presence - map area codes to caller IDs
    # Format: {"239": "+19541234567", "954": "+19541234567", ...}
    # One number per state. Source: DID activation batch 06.03.2026 (48 new
    # numbers). DC retains its prior number — the 06.03.2026 batch had no
    # resting number for DC/AK/NH, and only DC had a pre-existing number to
    # keep. AK/NH remain uncovered (fall back to default).
    area_code_numbers: Dict[str, str] = {
        "202": "+12027308995",  # Washington DC (retained — not in 06.03.2026 batch)
        "207": "+12073832404",  # Maine
        "208": "+12083661885",  # Idaho
        "210": "+12107968817",  # Texas
        "213": "+12133486983",  # California
        "239": "+12399771968",  # Florida
        "240": "+12402554332",  # Maryland
        "262": "+12628465951",  # Wisconsin
        "267": "+12675524475",  # Pennsylvania
        "302": "+13026919944",  # Delaware
        "304": "+13048739364",  # West Virginia
        "307": "+13074077051",  # Wyoming
        "313": "+13132176450",  # Michigan
        "316": "+13164022836",  # Kansas
        "319": "+13192813318",  # Iowa
        "332": "+13323012699",  # New York
        "385": "+13853794452",  # Utah
        "401": "+14012891259",  # Rhode Island
        "402": "+14022566562",  # Nebraska
        "406": "+14065054459",  # Montana
        "425": "+14256502207",  # Washington
        "440": "+14405175454",  # Ohio
        "463": "+14633005022",  # Indiana
        "470": "+14702292094",  # Georgia
        "475": "+14752706444",  # Connecticut
        "479": "+14793091975",  # Arkansas
        "502": "+15025127956",  # Kentucky
        "504": "+15047323045",  # Louisiana
        "520": "+15204228671",  # Arizona
        "571": "+15713390883",  # Virginia
        "572": "+15722204003",  # Oklahoma
        "575": "+15755197609",  # New Mexico
        "601": "+16017076295",  # Mississippi
        "605": "+16056747144",  # South Dakota
        "612": "+16123516128",  # Minnesota
        "629": "+16292843198",  # Tennessee
        "659": "+16593480887",  # Alabama
        "701": "+17015430205",  # North Dakota
        "720": "+17206059667",  # Colorado
        "725": "+17254851964",  # Nevada
        "773": "+17738976024",  # Illinois
        "802": "+18025513340",  # Vermont
        "808": "+18087463509",  # Hawaii
        "816": "+18168157814",  # Missouri
        "854": "+18542209728",  # South Carolina
        "856": "+18563475182",  # New Jersey
        "857": "+18572401103",  # Massachusetts
        "971": "+19713860383",  # Oregon
        "980": "+19806553651",  # North Carolina
    }
    default_from_number: str = "+12399771968"  # Default if no area code match (FL)
    enable_local_presence: bool = True  # Enable area code matching

    # Retry Cadence Settings (per the spec)
    # Attempt 1: Initial, 2: +2min, 3: +2hr, 4: +2hr, 5: +2hr
    retry_cadence_minutes: List[int] = [2, 120, 120, 120]  # Minutes after no-answer
    max_attempts: int = 5  # Maximum call attempts per lead


    # Queue settings
    queue_name: str = "ver-rehab-queue"
    queue_hold_music_url: Optional[str] = None
    max_queue_wait_seconds: int = 300  # 5 minutes

    # Working hours (24-hour format)
    start_hour: int = 9  # 9 AM
    end_hour: int = 20  # 8 PM
    timezone: str = "America/New_York"

    # DNC/Block Settings
    auto_dnc_on_contact: bool = True  # Auto-add to DNC after successful contact

    # Account Selection Settings
    # Which accounts to dial leads from. Empty list = dial all accounts
    selected_account_ids: List[str] = []  # Empty = all accounts
    dial_all_accounts: bool = True  # True = ignore selected_account_ids, dial all


class DialerState(BaseModel):
    """Current state of the auto-dialer."""
    status: DialerStatus = DialerStatus.STOPPED
    is_paused: bool = False
    rep_available: bool = True  # At least one rep is available to take calls
    active_calls: int = 0
    queued_leads: int = 0
    completed_today: int = 0
    transferred_today: int = 0
    no_answers_today: int = 0
    started_at: Optional[datetime] = None
    paused_at: Optional[datetime] = None
    last_call_at: Optional[datetime] = None


# API Request/Response Models

class StartDialerRequest(BaseModel):
    """Request to start the auto-dialer."""
    leads: Optional[List[DialerLead]] = None  # Can provide leads directly
    sheet_id: Optional[str] = None  # Or pull from Google Sheet
    config: Optional[DialerConfig] = None


class PauseDialerRequest(BaseModel):
    """Request to pause/resume the dialer."""
    paused: bool


class AddLeadsRequest(BaseModel):
    """Request to add leads to the queue."""
    leads: List[DialerLead]


class DialerStatsResponse(BaseModel):
    """Response with dialer statistics."""
    state: DialerState
    recent_calls: List[DialerCall] = []
    queue_size: int = 0


class TestCallRequest(BaseModel):
    """Request to make a single test call."""
    to_phone: str
    from_phone: Optional[str] = None  # Use default if not specified
    message: Optional[str] = None  # Custom message to play
    transfer_to: Optional[str] = None  # Phone number to transfer to if answered


class BlockLeadRequest(BaseModel):
    """Request to block/DNC a lead."""
    lead_id: str
    reason: str = "manual"  # "contacted", "manual", "opt-out"


class ResetLeadRequest(BaseModel):
    """Request to reset a lead's attempts and retry schedule."""
    lead_id: int


class LocalPresenceConfig(BaseModel):
    """Configuration for local presence caller ID mapping."""
    area_code_numbers: Dict[str, str]  # {"239": "+19541234567", ...}
    default_from_number: str
    enable_local_presence: bool = True


# =============================================================================
# Account Management Request/Response Models
# =============================================================================

class AssignRepToFacilityRequest(BaseModel):
    """Request to assign a rep to a facility."""
    facility_name: str
    rep_id: int
    rep_name: str


class RemoveRepFromFacilityRequest(BaseModel):
    """Request to remove a rep from a facility."""
    facility_name: str
    rep_id: int


class FacilitySelectionRequest(BaseModel):
    """Request to update which facilities to dial."""
    dial_all_facilities: bool = True
    selected_facilities: List[str] = []  # List of facility names


# =============================================================================
# ADMIN DASHBOARD SCHEMAS (Per-Rep Session Management)
# =============================================================================

class CallDurationStats(BaseModel):
    """Call duration statistics (average, min, max in seconds)."""
    avg: int = 0  # Average duration in seconds
    min: int = 0  # Minimum duration
    max: int = 0  # Maximum duration
    # NEW: Timing breakdown
    avg_ring_time: Optional[int] = None  # Average ring time (seconds)
    avg_wait_time: Optional[int] = None  # Average wait time from start to transfer (seconds)
    avg_talk_time: Optional[int] = None  # Average talk time with rep (seconds)


class RepSessionStatus(BaseModel):
    """Status of a single rep's dialer session for admin dashboard."""
    rep_id: int
    rep_name: Optional[str] = None
    is_logged_in: bool = False
    dialer_active: bool = False
    dialer_status: str = "stopped"  # running, paused, stopped
    is_available: bool = False
    active_calls: int = 0
    current_call: Optional[DialerCall] = None
    stats_today: Optional[Dict[str, int]] = None  # completed, transferred, no_answers
    completed_today: int = 0
    transferred_today: int = 0
    no_answers_today: int = 0
    started_at: Optional[datetime] = None
    paused_at: Optional[datetime] = None
    last_call_at: Optional[datetime] = None  # When the last call was made
    stats_reset_at: Optional[datetime] = None  # When stats were last reset
    transfer_phone: Optional[str] = None  # Transfer phone number
    selected_age_group: Optional[str] = None  # Age group being targeted: new, recent, older, stale, all
    created_at: Optional[datetime] = None  # Session creation timestamp
    updated_at: Optional[datetime] = None  # Session last update timestamp
    ctm_queue_number: Optional[str] = None  # Rep's dedicated CTM tracking number

    # NEW: Rep profile data
    email: Optional[str] = None
    facilities: List[str] = []
    last_login: Optional[datetime] = None

    # NEW: Lead metrics
    lead_status_breakdown: Dict[str, int] = {}
    # Example: {"new": 8, "queued": 12, "calling": 2, "contacted": 5}

    lead_outcome_breakdown: Dict[str, int] = {}
    # Example: {"no-answer": 5, "busy": 2, "voicemail": 3, "answered": 4}

    # NEW: Call metrics
    call_status_breakdown: Dict[str, int] = {}
    # Example: {"dialing": 1, "ringing": 2, "answered": 2, "transferred": 1}

    call_duration_stats: Optional[CallDurationStats] = None
    # Example: {"avg": 180, "min": 45, "max": 360}

    # NEW: Calculated metrics
    answer_rate: float = 0.0  # Percentage (0-100)
    transfer_success_rate: float = 0.0  # Percentage (0-100)
    queue_depth: int = 0  # Number of leads waiting


class AdminDashboardResponse(BaseModel):
    """Full admin dashboard response with all rep statuses."""
    reps: List[RepSessionStatus]
    total_active_calls: int = 0
    total_completed_today: int = 0
    total_reps_online: int = 0
    total_reps_dialing: int = 0


class RepDailyStatEntry(BaseModel):
    """Single day stats for history endpoint."""
    date: str
    total_calls: int = 0
    calls_answered: int = 0
    calls_transferred: int = 0
    no_answers: int = 0
    busy_signals: int = 0
    voicemails: int = 0
    screening_detected: int = 0
    answer_rate: float = 0.0
    transfer_rate: float = 0.0
    avg_ring_time: Optional[float] = None
    avg_wait_time: Optional[float] = None
    avg_talk_time: Optional[float] = None


class RepWeeklyAverage(BaseModel):
    """Averaged stats for a week period."""
    avg_ring_time: float = 0.0
    avg_wait_time: float = 0.0
    avg_talk_time: float = 0.0
    answer_rate: float = 0.0
    transfer_rate: float = 0.0
    total_calls: int = 0


class RepHistoryResponse(BaseModel):
    """History response for rep detail modal."""
    rep_id: int
    date_range: Dict[str, str]
    daily_stats: List[RepDailyStatEntry]
    this_week_average: RepWeeklyAverage
    last_week_average: RepWeeklyAverage


class LeadAssignmentRequest(BaseModel):
    """
    Request to assign leads to a rep.

    Supports two modes:
    1. Individual assignment: Provide lead_ids list
    2. Bulk facility assignment: Provide facility_name

    The overwrite_existing flag determines behavior when leads
    are already assigned to another rep.
    """
    lead_ids: Optional[List[int]] = None      # For individual assignment
    facility_name: Optional[str] = None       # For bulk facility assignment
    rep_id: int                               # Target rep to assign to
    overwrite_existing: bool = False          # If true, reassign already-assigned leads


class LeadAssignmentResponse(BaseModel):
    """Response from lead assignment operation."""
    assigned_count: int
    skipped_count: int = 0  # Already assigned and overwrite=False
    overwritten_count: int = 0  # Reassigned from other reps
    rep_id: int
    rep_name: Optional[str] = None


class UnassignLeadsRequest(BaseModel):
    """Request to unassign leads (remove rep assignment)."""
    lead_ids: Optional[List[int]] = None      # Specific leads
    facility_name: Optional[str] = None       # All leads from facility
    rep_id: Optional[int] = None              # Unassign all from this rep


class UnassignLeadsResponse(BaseModel):
    """Response from unassigning leads."""
    unassigned_count: int


class WebSocketMessage(BaseModel):
    """Message format for admin WebSocket broadcasts."""
    type: str  # rep_status_update, call_started, call_ended, rep_availability_changed
    rep_id: Optional[int] = None
    timestamp: Optional[datetime] = None
    data: Dict[str, Any] = Field(default_factory=dict)


class FacilityLeadSummary(BaseModel):
    """Per-facility lead count for the admin assignment UI.

    Returned by /auto-dialer/admin/leads/unassigned and
    /auto-dialer/admin/leads/by-rep/{rep_id}. The frontend
    (AutoDialer.tsx) consumes {facility_name, unassigned_count}.
    """
    facility_name: str
    unassigned_count: int


# =============================================================================
# FACILITY MANAGEMENT SCHEMAS (Admin CRUD for Facilities)
# =============================================================================

class FacilityRepInfo(BaseModel):
    """Rep assignment info for a facility."""
    rep_id: int
    rep_name: Optional[str] = None
    rep_email: Optional[str] = None
    assigned_at: Optional[datetime] = None
    assigned_by: Optional[int] = None
    is_active: bool = True


class FacilityCreateRequest(BaseModel):
    """Request to create a new facility."""
    name: str = Field(..., min_length=1, max_length=255, description="Facility name (must be unique)")
    transfer_number: Optional[str] = Field(None, max_length=20, description="CTM queue number (legacy)")
    external_transfer_number: Optional[str] = Field(None, max_length=20, description="Phone number for rep-initiated call transfers")
    npi: Optional[str] = Field(None, max_length=10, description="10-digit National Provider Identifier")
    is_active: bool = Field(True, description="Whether facility is active for dialing")


class FacilityUpdateRequest(BaseModel):
    """Request to update a facility."""
    name: Optional[str] = Field(None, min_length=1, max_length=255, description="New facility name")
    transfer_number: Optional[str] = Field(None, max_length=20, description="CTM queue number (legacy)")
    external_transfer_number: Optional[str] = Field(None, max_length=20, description="Phone number for rep-initiated call transfers")
    npi: Optional[str] = Field(None, max_length=10, description="10-digit National Provider Identifier")
    is_active: Optional[bool] = Field(None, description="Whether facility is active for dialing")


class FacilityResponse(BaseModel):
    """Full facility response with stats."""
    id: str
    name: str
    transfer_number: Optional[str] = None
    external_transfer_number: Optional[str] = None
    npi: Optional[str] = None
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    created_by: Optional[int] = None
    # Stats
    total_leads: int = 0
    pending_leads: int = 0
    calls_today: int = 0
    assigned_reps_count: int = 0
    assigned_reps: List[FacilityRepInfo] = Field(default_factory=list)

    class Config:
        from_attributes = True


class FacilityAssignRepsRequest(BaseModel):
    """Request to assign reps to a facility."""
    rep_ids: List[int] = Field(..., min_length=1, description="List of rep user IDs to assign")


class FacilityAssignRepsResponse(BaseModel):
    """Response from assigning reps to a facility."""
    facility_id: str
    facility_name: str
    assigned_count: int
    already_assigned_count: int = 0
    rep_ids: List[int]


class FacilityRemoveRepResponse(BaseModel):
    """Response from removing a rep from a facility."""
    facility_id: str
    rep_id: int
    success: bool
    message: str
