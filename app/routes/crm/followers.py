"""
CRM Lead Followers API — follow/unfollow leads to get notified on changes.

When a user follows a lead, they receive in-app (and optionally email)
notifications whenever that lead is updated (status change, note added,
task completed, field edits, etc.).
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_lead_or_403,
    get_optional_facility_context,
    check_lead_facility_id_access,
)
from app.db.session import get_db
from app.models.sqlalchemy_models import CRMLeadFollower, User
from app.core.facility_context import FacilityContext


router = APIRouter(tags=["CRM - Followers"])


# =============================================================================
# SCHEMAS
# =============================================================================

class FollowerResponse(BaseModel):
    lead_id: int
    user_id: int
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class FollowStatusResponse(BaseModel):
    is_following: bool
    follower_count: int


# =============================================================================
# ROUTES
# =============================================================================

@router.post("/leads/{lead_id}/follow", response_model=FollowStatusResponse)
async def follow_lead(
    request: Request,
    lead_id: int = Path(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Follow a lead to receive notifications on changes."""
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required to follow")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    # Check if already following
    existing = db.query(CRMLeadFollower).filter(
        CRMLeadFollower.lead_id == lead.id,
        CRMLeadFollower.user_id == current_user.id,
    ).first()

    if not existing:
        follower = CRMLeadFollower(
            organization_id=org_id or lead.organization_id,
            lead_id=lead.id,
            user_id=current_user.id,
        )
        db.add(follower)
        db.commit()
        logger.info(f"User {current_user.id} followed lead {lead_id}")

    count = db.query(CRMLeadFollower).filter(CRMLeadFollower.lead_id == lead.id).count()
    return FollowStatusResponse(is_following=True, follower_count=count)


@router.delete("/leads/{lead_id}/follow", response_model=FollowStatusResponse)
async def unfollow_lead(
    request: Request,
    lead_id: int = Path(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Unfollow a lead to stop receiving notifications."""
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    deleted = db.query(CRMLeadFollower).filter(
        CRMLeadFollower.lead_id == lead.id,
        CRMLeadFollower.user_id == current_user.id,
    ).delete()

    if deleted:
        db.commit()
        logger.info(f"User {current_user.id} unfollowed lead {lead_id}")

    count = db.query(CRMLeadFollower).filter(CRMLeadFollower.lead_id == lead.id).count()
    return FollowStatusResponse(is_following=False, follower_count=count)


@router.get("/leads/{lead_id}/follow/status", response_model=FollowStatusResponse)
async def get_follow_status(
    request: Request,
    lead_id: int = Path(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Check if the current user follows this lead."""
    if not current_user:
        return FollowStatusResponse(is_following=False, follower_count=0)

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    is_following = db.query(CRMLeadFollower).filter(
        CRMLeadFollower.lead_id == lead.id,
        CRMLeadFollower.user_id == current_user.id,
    ).first() is not None

    count = db.query(CRMLeadFollower).filter(CRMLeadFollower.lead_id == lead.id).count()
    return FollowStatusResponse(is_following=is_following, follower_count=count)


@router.get("/leads/{lead_id}/followers", response_model=List[FollowerResponse])
async def list_followers(
    request: Request,
    lead_id: int = Path(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """List all users following this lead."""
    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    followers = db.query(CRMLeadFollower).filter(
        CRMLeadFollower.lead_id == lead.id,
    ).order_by(CRMLeadFollower.created_at.desc()).all()

    result = []
    for f in followers:
        user = db.query(User).filter(User.id == f.user_id).first()
        result.append(FollowerResponse(
            lead_id=f.lead_id,
            user_id=f.user_id,
            user_name=f"{user.first_name or ''} {user.last_name or ''}".strip() if user else None,
            user_email=user.email if user else None,
            created_at=f.created_at,
        ))
    return result


# =============================================================================
# HELPER — notify all followers of a lead change (used by other routes)
# =============================================================================

def notify_lead_followers(
    db: Session,
    lead_id: int,
    changed_by_user_id: int,
    title: str,
    message: str,
    extra_data: Optional[dict] = None,
):
    """
    Send a notification to all followers of a lead, except the user who made the change.
    Call this from lead update, note creation, task completion, etc.
    """
    from app.services.crm_notification_service import notify_crm_event

    followers = db.query(CRMLeadFollower).filter(
        CRMLeadFollower.lead_id == lead_id,
    ).all()

    for f in followers:
        if f.user_id == changed_by_user_id:
            continue  # Don't notify the person who made the change
        try:
            notify_crm_event(
                db=db,
                org_id=f.organization_id,
                event_type="lead_followed_update",
                target_user_id=f.user_id,
                title=title,
                message=message,
                extra_data={**(extra_data or {}), "lead_id": lead_id, "changed_by": changed_by_user_id},
            )
        except Exception as e:
            logger.error(f"Failed to notify follower {f.user_id} for lead {lead_id}: {e}")
