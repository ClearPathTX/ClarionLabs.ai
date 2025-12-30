"""
Pydantic schemas for the AI Outbound Calling System.

HIPAA Compliant: All PHI is validated and stored locally.
"""

from datetime import datetime, date, time
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, validator
import re


# =============================================================================
# FACILITY SCHEMAS
# =============================================================================

class OutboundFacilityBase(BaseModel):
    """Base schema for facility data"""
    name: str
    location: Optional[str] = None
    transfer_phone: str
    transfer_hours_start: str = "10:00"
    transfer_hours_end: str = "20:00"
    transfer_timezone: str = "America/New_York"
    vapi_assistant_id: Optional[str] = None
    is_active: bool = True


class OutboundFacilityCreate(OutboundFacilityBase):
    """Schema for creating a facility"""
    pass


class OutboundFacilityUpdate(BaseModel):
    """Schema for updating a facility"""
    name: Optional[str] = None
    location: Optional[str] = None
    transfer_phone: Optional[str] = None
    transfer_hours_start: Optional[str] = None
    transfer_hours_end: Optional[str] = None
    transfer_timezone: Optional[str] = None
    vapi_assistant_id: Optional[str] = None
    is_active: Optional[bool] = None


class OutboundFacilityResponse(OutboundFacilityBase):
    """Schema for facility response"""
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# PHONE NUMBER SCHEMAS
# =============================================================================

class OutboundPhoneNumberBase(BaseModel):
    """Base schema for phone number data"""
    vapi_phone_number_id: str
    phone_number: str
    area_code: str
    state: Optional[str] = None
    city: Optional[str] = None
    max_calls_per_day: int = 200
    is_active: bool = True


class OutboundPhoneNumberCreate(OutboundPhoneNumberBase):
    """Schema for creating a phone number"""
    pass


class OutboundPhoneNumberResponse(OutboundPhoneNumberBase):
    """Schema for phone number response"""
    id: str
    calls_today: int = 0
    calls_total: int = 0
    last_used_at: Optional[datetime] = None
    flagged_as_spam: bool = False
    flagged_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# VAPI ASSISTANT SCHEMAS
# =============================================================================

class VapiAssistantBase(BaseModel):
    """Base schema for Vapi assistant data"""
    name: str
    facility_id: Optional[str] = None
    system_prompt: str
    first_message: str
    voice_provider: str = "11labs"
    voice_id: str = "jennifer"
    recording_enabled: bool = True
    transcription_enabled: bool = True
    max_duration_seconds: int = 600
    hipaa_enabled: bool = True
    transfer_phone: Optional[str] = None
    transfer_message: str = "I'm transferring you to our admissions team now. Please hold."
    qualification_questions: Optional[Dict[str, Any]] = None
    qualification_criteria: Optional[Dict[str, Any]] = None
    analysis_schema: Optional[Dict[str, Any]] = None
    is_active: bool = True


class VapiAssistantCreate(VapiAssistantBase):
    """Schema for creating a Vapi assistant"""
    pass


class VapiAssistantUpdate(BaseModel):
    """Schema for updating a Vapi assistant"""
    name: Optional[str] = None
    facility_id: Optional[str] = None
    system_prompt: Optional[str] = None
    first_message: Optional[str] = None
    voice_provider: Optional[str] = None
    voice_id: Optional[str] = None
    recording_enabled: Optional[bool] = None
    transcription_enabled: Optional[bool] = None
    max_duration_seconds: Optional[int] = None
    hipaa_enabled: Optional[bool] = None
    transfer_phone: Optional[str] = None
    transfer_message: Optional[str] = None
    qualification_questions: Optional[Dict[str, Any]] = None
    qualification_criteria: Optional[Dict[str, Any]] = None
    analysis_schema: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class VapiAssistantResponse(VapiAssistantBase):
    """Schema for Vapi assistant response"""
    id: str
    vapi_assistant_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# CALL CONFIG SCHEMAS
# =============================================================================

class ColumnMapping(BaseModel):
    """Schema for Google Sheet column mapping"""
    phone_column: str = "Phone"
    name_column: str = "Name"
    email_column: str = "Email"
    status_column: str = "Status"
    attempts_column: str = "Attempts"
    last_call_column: str = "Last Call"
    next_call_column: str = "Next Call"
    outcome_column: str = "Outcome"
    notes_column: str = "Notes"
    campaign_column: str = "Campaign"
    facility_column: str = "Facility"


class OutboundCallConfigBase(BaseModel):
    """Base schema for call config data"""
    google_sheet_id: Optional[str] = None
    google_sheet_name: str = "Sheet1"
    name: str
    facility_id: Optional[str] = None
    vapi_assistant_id: Optional[str] = None
    max_attempts: int = 7
    retry_intervals: List[int] = [0, 15, 45, 60, 120, 240, 480]
    calling_hours_start: str = "10:00"
    calling_hours_end: str = "20:00"
    calling_timezone: str = "America/New_York"
    max_concurrent_calls: int = 10
    calls_per_minute: int = 15
    stagger_seconds: int = 20
    batch_size: int = 100
    poll_interval_minutes: int = 3
    column_mapping: Optional[ColumnMapping] = None
    is_active: bool = True


class OutboundCallConfigCreate(OutboundCallConfigBase):
    """Schema for creating a call config"""
    pass


class OutboundCallConfigUpdate(BaseModel):
    """Schema for updating a call config"""
    google_sheet_id: Optional[str] = None
    google_sheet_name: Optional[str] = None
    name: Optional[str] = None
    facility_id: Optional[str] = None
    vapi_assistant_id: Optional[str] = None
    max_attempts: Optional[int] = None
    retry_intervals: Optional[List[int]] = None
    calling_hours_start: Optional[str] = None
    calling_hours_end: Optional[str] = None
    calling_timezone: Optional[str] = None
    max_concurrent_calls: Optional[int] = None
    calls_per_minute: Optional[int] = None
    stagger_seconds: Optional[int] = None
    batch_size: Optional[int] = None
    poll_interval_minutes: Optional[int] = None
    column_mapping: Optional[ColumnMapping] = None
    is_active: Optional[bool] = None


class OutboundCallConfigResponse(OutboundCallConfigBase):
    """Schema for call config response"""
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# OUTBOUND CALL SCHEMAS
# =============================================================================

class OutboundCallBase(BaseModel):
    """Base schema for outbound call data"""
    google_sheet_id: str
    sheet_row_number: int
    lead_phone: str
    lead_name: Optional[str] = None
    lead_email: Optional[str] = None
    lead_metadata: Optional[Dict[str, Any]] = None
    campaign_name: Optional[str] = None
    ad_name: Optional[str] = None
    facility_id: Optional[str] = None
    max_attempts: int = 7
    priority: str = "normal"


class OutboundCallCreate(OutboundCallBase):
    """Schema for creating an outbound call"""
    pass


class OutboundCallUpdate(BaseModel):
    """Schema for updating an outbound call"""
    status: Optional[str] = None
    next_call_at: Optional[datetime] = None
    qualified: Optional[bool] = None
    qualification_reason: Optional[str] = None
    disposition: Optional[str] = None
    transferred: Optional[bool] = None
    transfer_status: Optional[str] = None
    call_summary: Optional[str] = None
    call_transcript: Optional[str] = None
    call_recording_url: Optional[str] = None
    call_duration_seconds: Optional[int] = None
    analysis_results: Optional[Dict[str, Any]] = None
    assigned_to: Optional[int] = None
    priority: Optional[str] = None


class OutboundCallResponse(BaseModel):
    """Schema for outbound call response"""
    id: str
    google_sheet_id: str
    sheet_row_number: int
    lead_source: str
    lead_phone: str
    lead_name: Optional[str] = None
    lead_email: Optional[str] = None
    lead_metadata: Optional[Dict[str, Any]] = None
    campaign_name: Optional[str] = None
    ad_name: Optional[str] = None
    facility_id: Optional[str] = None
    status: str
    attempt_count: int
    max_attempts: int
    next_call_at: Optional[datetime] = None
    last_call_at: Optional[datetime] = None
    vapi_call_id: Optional[str] = None
    qualified: Optional[bool] = None
    qualification_reason: Optional[str] = None
    disposition: Optional[str] = None
    transferred: bool
    transfer_status: Optional[str] = None
    call_summary: Optional[str] = None
    call_duration_seconds: Optional[int] = None
    analysis_results: Optional[Dict[str, Any]] = None
    priority: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class OutboundCallDetailResponse(OutboundCallResponse):
    """Detailed response including transcript and attempts"""
    call_transcript: Optional[str] = None
    call_recording_url: Optional[str] = None
    attempts: List["OutboundCallAttemptResponse"] = []

    class Config:
        from_attributes = True


# =============================================================================
# CALL ATTEMPT SCHEMAS
# =============================================================================

class OutboundCallAttemptCreate(BaseModel):
    """Schema for creating a call attempt"""
    call_id: str
    attempt_number: int
    outbound_phone_id: Optional[str] = None
    phone_number_used: Optional[str] = None
    vapi_call_id: Optional[str] = None
    vapi_assistant_id: Optional[str] = None
    status: str = "initiated"


class OutboundCallAttemptUpdate(BaseModel):
    """Schema for updating a call attempt"""
    vapi_call_id: Optional[str] = None
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    status: Optional[str] = None
    disposition: Optional[str] = None
    transcript: Optional[str] = None
    summary: Optional[str] = None
    recording_url: Optional[str] = None
    transferred: Optional[bool] = None
    transfer_phone: Optional[str] = None
    transfer_status: Optional[str] = None
    analysis_results: Optional[Dict[str, Any]] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    vapi_webhook_payload: Optional[Dict[str, Any]] = None


class OutboundCallAttemptResponse(BaseModel):
    """Schema for call attempt response"""
    id: str
    call_id: str
    attempt_number: int
    phone_number_used: Optional[str] = None
    vapi_call_id: Optional[str] = None
    initiated_at: datetime
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    status: str
    disposition: Optional[str] = None
    summary: Optional[str] = None
    transferred: bool
    transfer_status: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# CALLBACK SCHEMAS
# =============================================================================

class OutboundCallbackCreate(BaseModel):
    """Schema for creating a callback"""
    call_id: Optional[str] = None
    lead_phone: str
    lead_name: Optional[str] = None
    facility_id: Optional[str] = None
    priority: str = "high"
    callback_scheduled_for: datetime
    reason: Optional[str] = None
    notes: Optional[str] = None


class OutboundCallbackUpdate(BaseModel):
    """Schema for updating a callback"""
    priority: Optional[str] = None
    callback_scheduled_for: Optional[datetime] = None
    callback_completed_at: Optional[datetime] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class OutboundCallbackResponse(BaseModel):
    """Schema for callback response"""
    id: str
    call_id: Optional[str] = None
    lead_phone: str
    lead_name: Optional[str] = None
    facility_id: Optional[str] = None
    priority: str
    callback_requested_at: datetime
    callback_scheduled_for: datetime
    callback_completed_at: Optional[datetime] = None
    status: str
    attempts: int
    max_attempts: int
    reason: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# DAILY STATS SCHEMAS
# =============================================================================

class OutboundDailyStatResponse(BaseModel):
    """Schema for daily stats response"""
    id: str
    stat_date: date
    facility_id: Optional[str] = None
    total_calls: int
    calls_answered: int
    calls_no_answer: int
    calls_voicemail: int
    calls_failed: int
    leads_qualified: int
    leads_transferred: int
    leads_callback_scheduled: int
    total_duration_seconds: int
    avg_duration_seconds: int
    answer_rate: Optional[float] = None
    qualification_rate: Optional[float] = None
    transfer_rate: Optional[float] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# VAPI WEBHOOK SCHEMAS
# =============================================================================

class VapiWebhookMessage(BaseModel):
    """Schema for Vapi webhook message content"""
    role: str
    content: str
    timestamp: Optional[float] = None


class VapiWebhookTransfer(BaseModel):
    """Schema for Vapi transfer event data"""
    destination: Optional[str] = None
    status: Optional[str] = None  # success, failed
    reason: Optional[str] = None


class VapiWebhookAnalysis(BaseModel):
    """Schema for Vapi call analysis results"""
    summary: Optional[str] = None
    structuredData: Optional[Dict[str, Any]] = None
    successEvaluation: Optional[str] = None


class VapiWebhookPayload(BaseModel):
    """
    Schema for parsing Vapi webhook payloads.

    Vapi sends webhooks for various call events:
    - call-started: Call initiated
    - call-ended: Call completed
    - speech-update: Real-time transcription
    - function-call: AI requested a function
    - transfer: Transfer initiated/completed
    """
    type: str = Field(..., description="Event type (call-started, call-ended, etc.)")
    call_id: Optional[str] = Field(None, alias="callId")
    phone_number_id: Optional[str] = Field(None, alias="phoneNumberId")
    assistant_id: Optional[str] = Field(None, alias="assistantId")

    # Call timing
    started_at: Optional[str] = Field(None, alias="startedAt")
    ended_at: Optional[str] = Field(None, alias="endedAt")
    duration_seconds: Optional[float] = Field(None, alias="durationSeconds")

    # Call outcome
    ended_reason: Optional[str] = Field(None, alias="endedReason")
    status: Optional[str] = None

    # Customer info (from our initial request)
    customer: Optional[Dict[str, Any]] = None

    # Transcript and analysis
    transcript: Optional[str] = None
    messages: Optional[List[VapiWebhookMessage]] = None
    analysis: Optional[VapiWebhookAnalysis] = None

    # Recording
    recording_url: Optional[str] = Field(None, alias="recordingUrl")
    stereo_recording_url: Optional[str] = Field(None, alias="stereoRecordingUrl")

    # Transfer info
    transfer: Optional[VapiWebhookTransfer] = None

    # Function call (for mid-call API requests)
    function_call: Optional[Dict[str, Any]] = Field(None, alias="functionCall")

    # Error info
    error: Optional[Dict[str, Any]] = None

    # Raw payload for debugging
    raw_payload: Optional[Dict[str, Any]] = None

    class Config:
        populate_by_name = True


class VapiCreateCallRequest(BaseModel):
    """Schema for creating a Vapi outbound call"""
    assistant_id: str = Field(..., alias="assistantId")
    phone_number_id: str = Field(..., alias="phoneNumberId")
    customer: Dict[str, Any]  # Contains phone number and metadata
    hipaa_enabled: bool = Field(True, alias="hipaaEnabled")

    # Optional overrides
    assistant_overrides: Optional[Dict[str, Any]] = Field(None, alias="assistantOverrides")

    class Config:
        populate_by_name = True


class VapiCreateCallResponse(BaseModel):
    """Schema for Vapi create call API response"""
    id: str
    status: str
    phone_number_id: Optional[str] = Field(None, alias="phoneNumberId")
    assistant_id: Optional[str] = Field(None, alias="assistantId")
    created_at: Optional[str] = Field(None, alias="createdAt")

    class Config:
        populate_by_name = True


# =============================================================================
# GOOGLE SHEET SCHEMAS
# =============================================================================

class GoogleSheetLead(BaseModel):
    """Schema for a lead parsed from Google Sheet"""
    row_number: int
    phone: str
    name: Optional[str] = None
    email: Optional[str] = None
    status: Optional[str] = None
    attempts: Optional[int] = None
    last_call: Optional[str] = None
    next_call: Optional[str] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None
    campaign: Optional[str] = None
    facility: Optional[str] = None
    raw_data: Optional[Dict[str, Any]] = None

    @validator('phone')
    def validate_phone(cls, v):
        """Clean and validate phone number"""
        if not v:
            raise ValueError('Phone number is required')
        # Remove non-digit characters
        digits = re.sub(r'\D', '', v)
        if len(digits) < 10:
            raise ValueError('Phone number must have at least 10 digits')
        return digits


class GoogleSheetUpdateRow(BaseModel):
    """Schema for updating a Google Sheet row"""
    row_number: int
    status: Optional[str] = None
    attempts: Optional[int] = None
    last_call: Optional[str] = None
    next_call: Optional[str] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None


# =============================================================================
# API REQUEST/RESPONSE SCHEMAS
# =============================================================================

class TriggerCallRequest(BaseModel):
    """Schema for manually triggering a call"""
    call_id: str


class TriggerBatchCallRequest(BaseModel):
    """Schema for triggering batch calls"""
    call_ids: List[str]


class CallStatsRequest(BaseModel):
    """Schema for requesting call statistics"""
    start_date: date
    end_date: date
    facility_id: Optional[str] = None


class CallStatsResponse(BaseModel):
    """Schema for call statistics response"""
    total_calls: int
    calls_answered: int
    calls_no_answer: int
    calls_voicemail: int
    calls_failed: int
    leads_qualified: int
    leads_transferred: int
    answer_rate: float
    qualification_rate: float
    transfer_rate: float
    avg_duration_seconds: float
    daily_breakdown: List[OutboundDailyStatResponse]


class PaginatedCallsResponse(BaseModel):
    """Schema for paginated calls list"""
    items: List[OutboundCallResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# Update forward references
OutboundCallDetailResponse.model_rebuild()
