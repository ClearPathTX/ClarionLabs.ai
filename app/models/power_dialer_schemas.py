"""
Power Dialer Lead Schemas.

Pydantic models for the Power Dialer Lead ingestion API.
Handles Zapier webhook payloads from Google Sheets with Meta Ads leads.
"""

from datetime import datetime, date
from decimal import Decimal
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


# =============================================================================
# Enums
# =============================================================================

class DialerLeadStatus(str, Enum):
    """Status of a lead in the power dialer system."""
    NEW = "new"
    QUEUED = "queued"
    CALLING = "calling"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    NOT_INTERESTED = "not_interested"
    INVALID = "invalid"
    DUPLICATE = "duplicate"


# =============================================================================
# Webhook Payload Schemas
# =============================================================================

class ZapierLeadPayload(BaseModel):
    """
    Flexible payload schema for Zapier webhooks.

    Accepts any fields from Google Sheets and maps them to standard columns.
    The 'sheet_name' field is required to identify the customer/facility.

    Example payload from Zapier:
    {
        "sheet_name": "Forward Recovery MH",
        "id": "l:814220214765488",
        "created_time": "2025-12-03T14:15:29-05:00",
        "ad_id": "ag:23851407564400796",
        "phone_number": "p:+14423321412",
        "full_name": "John Doe",
        ...
    }
    """
    # Required field - sheet name identifies the customer
    sheet_name: str = Field(..., description="Google Sheet tab name (customer/facility identifier)")

    # Standard Meta Ads fields (all optional, with prefixes)
    id: Optional[str] = Field(None, description="Meta lead ID with 'l:' prefix")
    created_time: Optional[str] = Field(None, description="ISO datetime from Meta Ads")
    ad_id: Optional[str] = Field(None, description="Ad ID with 'ag:' prefix")
    ad_name: Optional[str] = None
    adset_id: Optional[str] = Field(None, description="Adset ID with 'as:' prefix")
    adset_name: Optional[str] = None
    campaign_id: Optional[str] = Field(None, description="Campaign ID with 'c:' prefix")
    campaign_name: Optional[str] = None
    form_id: Optional[str] = Field(None, description="Form ID with 'f:' prefix")
    form_name: Optional[str] = None
    is_organic: Optional[str] = None  # String 'true'/'false' from sheet
    platform: Optional[str] = None    # 'fb' or 'ig'

    # Contact info
    full_name: Optional[str] = None
    phone_number: Optional[str] = Field(None, description="Phone with 'p:' prefix")
    state: Optional[str] = None

    # Lead status from sheet
    lead_status: Optional[str] = None

    # Facility info (for routing calls)
    facility_name: Optional[str] = Field(None, description="Facility name (e.g., 'Flagler', 'Stone River')")
    facility_transfer_number: Optional[str] = Field(None, description="Phone number for call transfers")

    # Allow extra fields (custom form questions, etc.) - they will be passed to mapper
    model_config = ConfigDict(extra="allow")


class BulkZapierPayload(BaseModel):
    """Payload for bulk lead ingestion."""
    leads: List[ZapierLeadPayload]


# =============================================================================
# Internal Schemas
# =============================================================================

class PowerDialerLeadCreate(BaseModel):
    """Internal schema for creating a PowerDialerLead record."""
    meta_lead_id: Optional[str] = None
    form_id: Optional[str] = None
    ad_id: Optional[str] = None
    adset_id: Optional[str] = None
    campaign_id: Optional[str] = None
    ad_name: Optional[str] = None
    adset_name: Optional[str] = None
    campaign_name: Optional[str] = None
    form_name: Optional[str] = None
    full_name: Optional[str] = None
    phone_number: str
    phone_raw: Optional[str] = None
    state: Optional[str] = None
    created_time: Optional[datetime] = None
    platform: Optional[str] = None
    is_organic: bool = False
    sheet_name: str
    facility_name: Optional[str] = None
    facility_transfer_number: Optional[str] = None
    meta_lead_status: Optional[str] = None
    dialer_status: str = "new"
    form_responses: Optional[Dict[str, Any]] = None  # Custom form questions


# =============================================================================
# Response Schemas
# =============================================================================

class PowerDialerLeadResponse(BaseModel):
    """Response schema for a single PowerDialerLead."""
    id: int
    meta_lead_id: Optional[str] = None
    form_id: Optional[str] = None
    ad_id: Optional[str] = None
    campaign_id: Optional[str] = None
    ad_name: Optional[str] = None
    campaign_name: Optional[str] = None
    form_name: Optional[str] = None
    full_name: Optional[str] = None
    phone_number: str
    state: Optional[str] = None
    created_time: Optional[datetime] = None
    platform: Optional[str] = None
    sheet_name: str
    facility_name: Optional[str] = None
    facility_transfer_number: Optional[str] = None
    meta_lead_status: Optional[str] = None
    dialer_status: str
    form_responses: Optional[Dict[str, Any]] = None  # Custom form questions for call center
    is_duplicate: bool
    created_at: datetime

    # Dialer retry tracking
    attempts: Optional[int] = None
    max_attempts: Optional[int] = None
    attempts_today: Optional[int] = None  # Calls made today (resets daily)
    daily_target: Optional[int] = None  # Per-day call target based on age group
    last_attempt_date: Optional[Any] = None  # Date of last attempt (for reset logic)
    last_call_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None
    last_outcome: Optional[str] = None

    # =========================================================================
    # CRM Enhancement Fields
    # =========================================================================

    # Status tracking
    status: Optional[str] = None
    lead_source: Optional[str] = None
    disposition: Optional[str] = None

    # Contact Information
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None

    # Patient Information
    patient_name: Optional[str] = None
    patient_dob: Optional[date] = None
    patient_gender: Optional[str] = None
    patient_age: Optional[int] = None
    caller_is_patient: Optional[bool] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None

    # Insurance Information
    insurance_name: Optional[str] = None
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    primary_subscriber: Optional[str] = None
    subscriber_dob: Optional[date] = None
    verify_tx_link: Optional[str] = None

    # VOB Per-Facility Checkboxes
    live_vob_maple_moon: Optional[bool] = None
    live_vob_momentous: Optional[bool] = None
    live_vob_quest2recovery: Optional[bool] = None
    live_vob_spark_to_recovery: Optional[bool] = None
    live_vob_simonds: Optional[bool] = None
    live_vob_quest_bh: Optional[bool] = None
    live_vob_forward_recovery: Optional[bool] = None
    live_vob_new_beginnings: Optional[bool] = None
    live_vob_bright_mission: Optional[bool] = None
    live_vob_golden_road: Optional[bool] = None
    live_vob_nectar: Optional[bool] = None
    live_vob_pathways: Optional[bool] = None
    live_vob_wellness_haven: Optional[bool] = None
    live_vob_flagler: Optional[bool] = None
    live_vob_prism: Optional[bool] = None

    # VOB Status
    vob_verified: Optional[bool] = None
    vob_status: Optional[str] = None
    assessment_status: Optional[str] = None

    # B.E.N. Integration
    ben_patient_id: Optional[str] = None
    ben_eligibility_check_id: Optional[str] = None
    ben_payer_name: Optional[str] = None
    ben_plan_name: Optional[str] = None
    ben_coverage_status: Optional[str] = None
    ben_is_active: Optional[bool] = None
    ben_deductible_remaining: Optional[float] = None
    ben_oop_remaining: Optional[float] = None
    ben_copay_amount: Optional[float] = None
    ben_coinsurance_percent: Optional[float] = None
    ben_prior_auth_required: Optional[bool] = None
    vob_checked_at: Optional[datetime] = None

    # Financials
    rate: Optional[float] = None
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    deductible_remaining: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    copay: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    oop_remaining: Optional[float] = None
    funds_collected: Optional[float] = None
    financial_notes: Optional[str] = None

    # Admit Alert
    admitted: Optional[bool] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_discharge_plan: Optional[str] = None
    special_notes: Optional[str] = None

    # Admit Alert Per-Facility Checkboxes
    admit_alert_maple_moon: Optional[bool] = None
    admit_alert_momentous: Optional[bool] = None
    admit_alert_quest2recovery: Optional[bool] = None
    admit_alert_spark_to_recovery: Optional[bool] = None
    admit_alert_simonds: Optional[bool] = None
    admit_alert_quest_bh: Optional[bool] = None
    admit_alert_forward_recovery: Optional[bool] = None
    admit_alert_new_beginnings: Optional[bool] = None
    admit_alert_nectar: Optional[bool] = None
    admit_alert_pathways: Optional[bool] = None
    admit_alert_wellness_haven: Optional[bool] = None
    admit_alert_flagler: Optional[bool] = None
    admit_alert_prism: Optional[bool] = None
    admit_alert_golden_road: Optional[bool] = None
    admit_alert_west_hollywood: Optional[bool] = None
    admit_alert_mindfree: Optional[bool] = None
    admit_alert_bright_mission: Optional[bool] = None

    # Notes
    notes: Optional[str] = None
    call_note: Optional[str] = None
    hotlist_note: Optional[str] = None
    is_hotlist: Optional[bool] = None

    # Dialer Control
    keep_in_dialer: Optional[bool] = None

    # Salesforce Integration
    salesforce_lead_id: Optional[str] = None
    salesforce_last_sync_at: Optional[datetime] = None  # Note: using existing column name
    salesforce_sync_status: Optional[str] = None
    salesforce_sync_error: Optional[str] = None
    salesforce_instance_url: Optional[str] = None
    salesforce_link_source: Optional[str] = None
    sf_status_override: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class WebhookResponse(BaseModel):
    """Response for single webhook ingestion."""
    success: bool
    message: str
    lead_id: Optional[int] = None
    is_duplicate: bool = False
    duplicate_of: Optional[int] = None


class BulkWebhookResponse(BaseModel):
    """Response for bulk webhook ingestion."""
    success: bool
    total_received: int
    leads_created: int
    duplicates_skipped: int
    errors: List[str] = Field(default_factory=list)


class LeadStatsResponse(BaseModel):
    """Statistics about power dialer leads."""
    by_status: Dict[str, int]
    by_facility: Dict[str, int]
    today: int
    total: int


class FacilityLeadCount(BaseModel):
    """Lead count for a single facility."""
    facility_name: Optional[str] = None
    sheet_name: str
    total_leads: int
    new_leads: int


class LeadStatusUpdate(BaseModel):
    """Request to update lead status."""
    status: DialerLeadStatus


class KeepInDialerToggle(BaseModel):
    """Request to toggle whether a lead should be kept in the dialer queue."""
    keep_in_dialer: bool = Field(..., description="True to keep lead in dialer queue, False to remove")


class PowerDialerLeadUpdate(BaseModel):
    """
    Request schema for updating a PowerDialerLead with CRM fields.
    All fields are optional - only provided fields will be updated.
    """
    # Status tracking
    dialer_status: Optional[str] = None
    status: Optional[str] = None
    lead_source: Optional[str] = None
    disposition: Optional[str] = None

    # Contact Information
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None

    # Patient Information
    patient_name: Optional[str] = None
    patient_dob: Optional[date] = None
    patient_gender: Optional[str] = None
    patient_age: Optional[int] = None
    caller_is_patient: Optional[bool] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None

    # Insurance Information
    insurance_name: Optional[str] = None
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    primary_subscriber: Optional[str] = None
    subscriber_dob: Optional[date] = None
    verify_tx_link: Optional[str] = None

    # VOB Per-Facility Checkboxes
    live_vob_maple_moon: Optional[bool] = None
    live_vob_momentous: Optional[bool] = None
    live_vob_quest2recovery: Optional[bool] = None
    live_vob_spark_to_recovery: Optional[bool] = None
    live_vob_simonds: Optional[bool] = None
    live_vob_quest_bh: Optional[bool] = None
    live_vob_forward_recovery: Optional[bool] = None
    live_vob_new_beginnings: Optional[bool] = None
    live_vob_bright_mission: Optional[bool] = None
    live_vob_golden_road: Optional[bool] = None
    live_vob_nectar: Optional[bool] = None
    live_vob_pathways: Optional[bool] = None
    live_vob_wellness_haven: Optional[bool] = None
    live_vob_flagler: Optional[bool] = None
    live_vob_prism: Optional[bool] = None

    # VOB Status
    vob_verified: Optional[bool] = None
    vob_status: Optional[str] = None
    assessment_status: Optional[str] = None

    # B.E.N. Integration
    ben_patient_id: Optional[str] = None
    ben_eligibility_check_id: Optional[str] = None
    ben_payer_name: Optional[str] = None
    ben_plan_name: Optional[str] = None
    ben_coverage_status: Optional[str] = None
    ben_is_active: Optional[bool] = None
    ben_deductible_remaining: Optional[float] = None
    ben_oop_remaining: Optional[float] = None
    ben_copay_amount: Optional[float] = None
    ben_coinsurance_percent: Optional[float] = None
    ben_prior_auth_required: Optional[bool] = None
    vob_checked_at: Optional[datetime] = None

    # Financials
    rate: Optional[float] = None
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    deductible_remaining: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    copay: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    oop_remaining: Optional[float] = None
    funds_collected: Optional[float] = None
    financial_notes: Optional[str] = None

    # Admit Alert
    admitted: Optional[bool] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_discharge_plan: Optional[str] = None
    special_notes: Optional[str] = None

    # Admit Alert Per-Facility Checkboxes
    admit_alert_maple_moon: Optional[bool] = None
    admit_alert_momentous: Optional[bool] = None
    admit_alert_quest2recovery: Optional[bool] = None
    admit_alert_spark_to_recovery: Optional[bool] = None
    admit_alert_simonds: Optional[bool] = None
    admit_alert_quest_bh: Optional[bool] = None
    admit_alert_forward_recovery: Optional[bool] = None
    admit_alert_new_beginnings: Optional[bool] = None
    admit_alert_nectar: Optional[bool] = None
    admit_alert_pathways: Optional[bool] = None
    admit_alert_wellness_haven: Optional[bool] = None
    admit_alert_flagler: Optional[bool] = None
    admit_alert_prism: Optional[bool] = None
    admit_alert_golden_road: Optional[bool] = None
    admit_alert_west_hollywood: Optional[bool] = None
    admit_alert_mindfree: Optional[bool] = None
    admit_alert_bright_mission: Optional[bool] = None

    # Notes
    notes: Optional[str] = None
    call_note: Optional[str] = None
    hotlist_note: Optional[str] = None
    is_hotlist: Optional[bool] = None

    # Dialer Control
    keep_in_dialer: Optional[bool] = None

    model_config = ConfigDict(extra="forbid")
