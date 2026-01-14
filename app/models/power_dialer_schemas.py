"""
Power Dialer Lead Schemas.

Pydantic models for the Power Dialer Lead ingestion API.
Handles Zapier webhook payloads from Google Sheets with Meta Ads leads.
"""

from datetime import datetime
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
    last_call_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None
    last_outcome: Optional[str] = None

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
