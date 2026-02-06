"""
Pydantic schemas for the auto dialer routes.

Local request/response models specific to the auto dialer API routes.
"""

from typing import Optional
from pydantic import BaseModel, Field


# Local request models for auto dialer API routes

class RepAvailableRequest(BaseModel):
    available: bool


class AgeGroupSelectionRequest(BaseModel):
    age_group: str  # 'new', 'recent', 'older', 'stale', 'all'


class LeadDecisionRequest(BaseModel):
    lead_id: str
    decision: str  # 'claim' or 'keep_in_dialer'
    # Salesforce integration fields (all optional)
    salesforce_status: Optional[str] = None
    call_notes: Optional[str] = Field(None, max_length=5000)
    call_log_notes: Optional[str] = Field(None, max_length=5000)
