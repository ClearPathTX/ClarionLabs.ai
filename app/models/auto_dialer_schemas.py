"""
Auto-Dialer Schemas for the Transfer Dialer System.

This system dials leads, plays a brief AI message, and transfers to live reps.
"""

from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


# =============================================================================
# Rep Assignment Model - Links reps to accounts with priority
# =============================================================================

class RepAssignment(BaseModel):
    """
    Assignment of a rep to an account/facility.
    Supports multiple reps per facility and multiple facilities per rep.
    """
    rep_id: int              # Database user ID
    rep_name: str            # Rep's display name
    transfer_phone: str      # Phone to transfer calls to
    priority: int = 1        # 1 = primary, 2 = secondary, etc. (for round-robin or fallback)
    is_active: bool = True   # Can be temporarily disabled


# =============================================================================
# Account Model for Multi-Account Lead Assignment
# =============================================================================

class DialerAccount(BaseModel):
    """
    An account/customer that has leads to be dialed.
    Rep admin can select which accounts to call.
    Supports MULTIPLE reps per account with priority-based routing.
    """
    id: str
    name: str
    description: Optional[str] = None
    is_active: bool = True
    lead_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # MULTIPLE reps can be assigned to this account
    # Calls are routed based on priority (1=primary) or round-robin
    assigned_reps: List[RepAssignment] = Field(default_factory=list)

    # Legacy single-rep fields (for backwards compatibility)
    # If assigned_reps is empty, falls back to these
    transfer_phone: Optional[str] = None
    rep_name: Optional[str] = None
    rep_id: Optional[int] = None

    # Optional metadata
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    custom_data: Optional[Dict[str, Any]] = None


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
    VOICEMAIL = "voicemail"  # AMD detected voicemail
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    TRANSFERRED = "transferred"  # Successfully transferred to rep
    COMPLETED = "completed"  # Call ended after transfer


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
    custom_data: Optional[Dict[str, Any]] = None
    status: LeadStatus = LeadStatus.PENDING
    attempts: int = 0
    max_attempts: int = 6  # Max retry attempts (initial + 5 retries per cadence)
    last_attempt: Optional[datetime] = None
    last_outcome: Optional[CallOutcome] = None
    next_retry_at: Optional[datetime] = None  # Scheduled retry time
    blocked_at: Optional[datetime] = None  # When lead was blocked/DNC'd
    blocked_reason: Optional[str] = None  # Why blocked: "contacted", "manual", "opt-out"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class DialerCall(BaseModel):
    """An individual call made by the auto-dialer."""
    id: str
    lead_id: str
    call_sid: str
    from_number: str
    to_number: str
    status: CallOutcome = CallOutcome.PENDING
    amd_result: Optional[str] = None  # Answering Machine Detection result
    duration_seconds: Optional[int] = None
    transferred_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class DialerConfig(BaseModel):
    """Configuration for the auto-dialer."""
    # Message to play when call is answered
    transfer_message: str = "This is Ver Rehab. Please hold while I transfer you to a live representative."

    # Rep phone number - where to transfer answered calls
    rep_phone_number: str = ""  # Required: Rep's phone to receive transfers

    # Twilio settings
    from_numbers: List[str] = []  # Pool of numbers to dial from (for local presence)
    calls_per_minute: int = 5  # Rate limit

    # HIPAA Compliance - Twilio HIPAA-eligible number
    # This number should be from a HIPAA-eligible Twilio subaccount
    # When configured, this number is ALWAYS used for all calls (required for healthcare)
    hipaa_compliant_number: str = ""  # HIPAA-compliant Twilio number - ALWAYS used when set

    # Local Presence - map area codes to caller IDs
    # Format: {"239": "+19541234567", "954": "+19541234567", ...}
    area_code_numbers: Dict[str, str] = {}
    default_from_number: str = "+19543028437"  # Default if no area code match
    enable_local_presence: bool = True  # Enable area code matching

    # Retry Cadence Settings (per the spec)
    # Attempt 1: Initial, 2: +15min, 3: +1hr, 4: +4hr, 5: +1day, 6: +2days
    retry_cadence_minutes: List[int] = [15, 60, 240, 1440, 2880]  # Minutes after no-answer
    max_attempts: int = 6  # Maximum call attempts per lead

    # AMD settings
    use_amd: bool = True  # Use Answering Machine Detection
    amd_timeout: int = 30  # Seconds to wait for AMD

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
    active_calls: int = 0
    queued_leads: int = 0
    completed_today: int = 0
    transferred_today: int = 0
    voicemails_today: int = 0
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


class BlockLeadRequest(BaseModel):
    """Request to block/DNC a lead."""
    lead_id: str
    reason: str = "manual"  # "contacted", "manual", "opt-out"


class LocalPresenceConfig(BaseModel):
    """Configuration for local presence caller ID mapping."""
    area_code_numbers: Dict[str, str]  # {"239": "+19541234567", ...}
    default_from_number: str
    enable_local_presence: bool = True


# =============================================================================
# Account Management Request/Response Models
# =============================================================================

class CreateAccountRequest(BaseModel):
    """Request to create a new dialer account."""
    name: str
    description: Optional[str] = None
    transfer_phone: Optional[str] = None  # Rep phone for this account
    rep_name: Optional[str] = None  # Name of rep handling this account
    rep_id: Optional[int] = None  # Database user ID of the rep
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    custom_data: Optional[Dict[str, Any]] = None


class UpdateAccountRequest(BaseModel):
    """Request to update a dialer account."""
    name: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    transfer_phone: Optional[str] = None  # Rep phone for this account
    rep_name: Optional[str] = None  # Name of rep handling this account
    rep_id: Optional[int] = None  # Database user ID of the rep
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    custom_data: Optional[Dict[str, Any]] = None


class AccountSelectionRequest(BaseModel):
    """Request to update which accounts to dial."""
    dial_all_accounts: bool = True
    selected_account_ids: List[str] = []


class AssignRepRequest(BaseModel):
    """Request to assign a rep to an account."""
    rep_id: int
    rep_name: str
    transfer_phone: str
    priority: int = 1  # 1 = primary, 2 = secondary, etc.


class RemoveRepRequest(BaseModel):
    """Request to remove a rep from an account."""
    rep_id: int


class UpdateRepAssignmentRequest(BaseModel):
    """Request to update a rep's assignment (priority, phone, active status)."""
    rep_id: int
    transfer_phone: Optional[str] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None


class AddLeadsToAccountRequest(BaseModel):
    """Request to add leads to a specific account."""
    account_id: str
    leads: List[DialerLead]


class AccountLeadsResponse(BaseModel):
    """Response with leads for an account."""
    account: DialerAccount
    leads: List[DialerLead]
    total_count: int
