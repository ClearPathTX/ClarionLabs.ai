"""
CRM Duplicate Detection & Merge API.

Supports:
- Finding potential duplicates for leads, contacts, and accounts
- Merging two records (winner keeps, loser soft-deleted, children reassigned)
"""

from typing import List, Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.sqlalchemy_models import User
from app.services.crm_dedup_service import (
    find_lead_duplicates,
    find_contact_duplicates,
    find_account_duplicates,
    merge_leads,
    merge_contacts,
)
from app.services.audit_service import log_audit, get_client_ip, ACTION_UPDATE


router = APIRouter(tags=["CRM - Duplicates"])


# =============================================================================
# SCHEMAS
# =============================================================================

class MergeRequest(BaseModel):
    winner_id: int
    loser_id: int


class ContactMergeRequest(BaseModel):
    winner_id: str
    loser_id: str


class DuplicateCandidate(BaseModel):
    id: Any
    name: Optional[str] = None
    contact_name: Optional[str] = None
    lead_id: Optional[str] = None
    status: Optional[str] = None
    nurture_stage: Optional[str] = None
    account_type: Optional[str] = None
    billing_city: Optional[str] = None
    billing_state: Optional[str] = None
    match_type: str
    score: float
    created_at: Optional[str] = None


class MergeResult(BaseModel):
    winner_id: Any
    loser_id: Any
    notes_moved: int = 0
    tasks_moved: int = 0
    vobs_moved: int = 0


# =============================================================================
# LEAD DUPLICATES
# =============================================================================

@router.get("/leads/{lead_id}/duplicates", response_model=List[DuplicateCandidate])
async def get_lead_duplicates(
    request: Request,
    lead_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Find potential duplicate leads."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []
    return find_lead_duplicates(db, org_id, lead_id)


@router.post("/leads/merge", response_model=MergeResult)
async def merge_lead_records(
    request: Request,
    data: MergeRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Merge two leads: winner keeps all data, loser is soft-deleted."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization required")

    try:
        result = merge_leads(db, org_id, data.winner_id, data.loser_id, user.id if user else None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "lead_merge", resource_id=str(data.winner_id),
              ip_address=get_client_ip(request),
              changes={"merged_from": data.loser_id, "merged_into": data.winner_id})

    return result


# =============================================================================
# CONTACT DUPLICATES
# =============================================================================

@router.get("/contacts/{contact_id}/duplicates", response_model=List[DuplicateCandidate])
async def get_contact_duplicates(
    request: Request,
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Find potential duplicate contacts."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []
    return find_contact_duplicates(db, org_id, contact_id)


@router.post("/contacts/merge", response_model=MergeResult)
async def merge_contact_records(
    request: Request,
    data: ContactMergeRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Merge two contacts: winner keeps all data, loser is soft-deleted."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization required")

    try:
        result = merge_contacts(db, org_id, data.winner_id, data.loser_id, user.id if user else None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "contact_merge", resource_id=data.winner_id,
              ip_address=get_client_ip(request),
              changes={"merged_from": data.loser_id, "merged_into": data.winner_id})

    return result


# =============================================================================
# ACCOUNT DUPLICATES
# =============================================================================

@router.get("/accounts/{account_id}/duplicates", response_model=List[DuplicateCandidate])
async def get_account_duplicates(
    request: Request,
    account_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Find potential duplicate accounts."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []
    return find_account_duplicates(db, org_id, account_id)
