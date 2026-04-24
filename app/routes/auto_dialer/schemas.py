"""
Pydantic schemas for the auto dialer routes.

Local request/response models specific to the auto dialer API routes.
"""

from typing import List, Optional
from pydantic import BaseModel, Field


# Local request models for auto dialer API routes

class RepAvailableRequest(BaseModel):
    available: bool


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
    call_notes: Optional[str] = Field(None, max_length=5000)
    call_log_notes: Optional[str] = Field(None, max_length=5000)
