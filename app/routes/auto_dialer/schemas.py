"""
Pydantic schemas for the auto dialer routes.

This module contains:
1. Local request/response models specific to the auto dialer API routes
2. Re-exports of the main auto dialer schemas for convenience
"""

from pydantic import BaseModel

# Re-export main schemas for convenience
from app.models.auto_dialer_schemas import (
    AutoDialerLead,
    AutoDialerLeadCreate,
    AutoDialerLeadUpdate,
    AutoDialerLeadInDB,
    AutoDialerLeadWithDetails,
    CallAttempt,
    CallAttemptCreate,
    CallAttemptInDB,
    DialerQueue,
    DialerQueueCreate,
    DialerQueueInDB,
    RepAssignment,
    RepAssignmentCreate,
    RepAssignmentInDB,
)


# Local request models for auto dialer API routes

class RepAvailableRequest(BaseModel):
    available: bool


class AgeGroupSelectionRequest(BaseModel):
    age_group: str  # 'new', 'recent', 'older', 'stale', 'all'


class LeadDecisionRequest(BaseModel):
    lead_id: str
    decision: str  # 'claim' or 'keep_in_dialer'
