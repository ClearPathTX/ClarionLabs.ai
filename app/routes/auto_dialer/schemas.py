"""
Pydantic schemas for the auto dialer routes.

Local request/response models specific to the auto dialer API routes.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# Local request models for auto dialer API routes

class RepAvailableRequest(BaseModel):
    available: bool


class ClientEventPayload(BaseModel):
    """
    Forensic breadcrumb posted by the rep's browser when the Twilio Voice SDK
    fires lifecycle / error / quality events.

    Every field optional — the goal is to capture whatever the SDK gave us
    without dropping the report on validation. Logged via loguru as
    `[CLIENT-EVENT]` so it can be grepped from CloudWatch when investigating
    reports of mid-call disconnects.
    """
    # One of: call_disconnect, call_cancel, call_error, call_warning,
    # call_warning_cleared, call_reconnecting, call_reconnected,
    # device_error, device_unregistered, device_token_expired
    event_type: str = Field(..., max_length=64)
    call_sid: Optional[str] = Field(None, max_length=64)
    error_code: Optional[int] = None
    error_message: Optional[str] = Field(None, max_length=2000)
    # Twilio Voice SDK warning names like ice-connectivity-lost-on-network,
    # low-mos, high-jitter, high-rtt, high-packet-loss, etc.
    warning_name: Optional[str] = Field(None, max_length=128)
    warning_threshold: Optional[Dict[str, Any]] = None
    warning_values: Optional[Dict[str, Any]] = None
    # Optional environment context
    user_agent: Optional[str] = Field(None, max_length=500)
    # navigator.connection.effectiveType ("4g","3g","wifi") and downlink kbps
    network_type: Optional[str] = Field(None, max_length=32)
    network_downlink_mbps: Optional[float] = None
    # Page visibility / focus state at time of event
    page_visible: Optional[bool] = None
    # Twilio Call.connection / state.label if available
    call_state: Optional[str] = Field(None, max_length=64)
    # Rep-perceived call duration when the event fired (seconds)
    call_duration_seconds: Optional[int] = None
    # Open-ended bag for fields we don't know about yet
    extra: Optional[Dict[str, Any]] = None


class AgeGroupSelectionRequest(BaseModel):
    # Multi-select: accepts a list of age groups
    age_groups: Optional[List[str]] = None  # ['new', 'recent', 'older', 'stale', 'all']
    # Backward compat: single age group still accepted
    age_group: Optional[str] = None


class LeadDecisionRequest(BaseModel):
    lead_id: str
    decision: str  # 'claim' or 'keep_in_dialer'
    # Salesforce integration fields (all optional)
    salesforce_status: Optional[str] = None
    salesforce_disposition: Optional[str] = None  # writes to custom Lead.Disposition__c
    call_log_notes: Optional[str] = Field(None, max_length=5000)
    # Whether to reassign Salesforce Lead.OwnerId to this rep. The modal lets
    # the rep choose explicitly — we no longer auto-assign based on whether
    # they filled in any field. Default False so a missing field never
    # silently changes ownership.
    assign_owner: bool = False
