"""
Manual Actions API

Endpoints for tracking user-initiated actions and measuring their outcomes.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List, Optional
from datetime import datetime, timedelta
from pydantic import BaseModel

from app.db.session import get_db
from app.models.manual_action import ManualAction
from app.models.sqlalchemy_models import User
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/manual-actions", tags=["manual_actions"])

class ManualActionCreate(BaseModel):
    """Schema for creating a manual action"""
    campaign_id: int
    campaign_name: Optional[str] = None
    action_type: str  # 'keyword_pause', 'keyword_insert', 'bid_adjustment', 'budget_change', 'ad_copy_change', 'landing_page_update', 'other'
    action_description: str
    action_details: Optional[dict] = None  # e.g., {"keywords": ["keyword1", "keyword2"], "old_bid": 3.50, "new_bid": 4.50}
    measurement_period: Optional[int] = 7  # Days to wait before measuring (7, 30, 90)

class ManualActionUpdate(BaseModel):
    """Schema for updating a manual action"""
    outcome_notes: Optional[str] = None
    feedback_status: Optional[str] = None

class ManualActionResponse(BaseModel):
    """Response schema for manual actions"""
    id: int
    campaign_id: int
    campaign_name: Optional[str]
    action_type: str
    action_description: str
    action_details: Optional[dict]
    implementation_date: str
    measurement_period: int
    measurement_date: Optional[str]
    feedback_status: str
    calls_before: Optional[int]
    calls_after: Optional[int]
    conversions_before: Optional[int]
    conversions_after: Optional[int]
    cost_before: Optional[float]
    cost_after: Optional[float]
    impact_score: Optional[float]
    success: Optional[bool]
    outcome_notes: Optional[str]
    created_at: str

@router.post("/", response_model=ManualActionResponse)
def create_manual_action(
    action: ManualActionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new manual action to track"""
    try:
        # Create the manual action
        db_action = ManualAction(
            campaign_id=action.campaign_id,
            campaign_name=action.campaign_name,
            action_type=action.action_type,
            action_description=action.action_description,
            action_details=action.action_details,
            implementation_date=datetime.utcnow(),
            measurement_period=action.measurement_period or 7,
            feedback_status='measuring',
            created_by=current_user.email if current_user else None,
            organization_id=ctx.org_id,
        )

        # Get baseline metrics (last 7 days before action)
        # This would normally query your analytics data
        # For now, we'll set placeholders
        db_action.calls_before = 0  # Will be populated by measurement job

        db.add(db_action)
        log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "ManualAction",
                  resource_id=str(db_action.id), ip_address=get_client_ip(request))
        db.commit()
        db.refresh(db_action)

        logger.info(f"Created manual action: {db_action.id} for campaign {db_action.campaign_id}")

        return db_action.to_dict()

    except Exception as e:
        logger.error(f"Error creating manual action: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/", response_model=List[ManualActionResponse])
def get_manual_actions(
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    status: Optional[str] = Query(None, description="Filter by status (measuring, completed)"),
    limit: int = Query(100, description="Maximum number of results"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get all manual actions with optional filters"""
    try:
        query = db.query(ManualAction).filter(ManualAction.organization_id == ctx.org_id)

        if campaign_id:
            query = query.filter(ManualAction.campaign_id == campaign_id)

        if status:
            query = query.filter(ManualAction.feedback_status == status)

        # Order by creation date, newest first
        query = query.order_by(desc(ManualAction.created_at))

        if limit:
            query = query.limit(limit)

        actions = query.all()

        return [action.to_dict() for action in actions]

    except Exception as e:
        logger.error(f"Error fetching manual actions: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{action_id}", response_model=ManualActionResponse)
def get_manual_action(
    action_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get a specific manual action by ID"""
    action = db.query(ManualAction).filter(ManualAction.id == action_id, ManualAction.organization_id == ctx.org_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="Manual action not found")

    return action.to_dict()

@router.put("/{action_id}", response_model=ManualActionResponse)
def update_manual_action(
    action_id: int,
    update: ManualActionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update a manual action (e.g., add outcome notes)"""
    action = db.query(ManualAction).filter(ManualAction.id == action_id, ManualAction.organization_id == ctx.org_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="Manual action not found")

    changes = {}
    if update.outcome_notes is not None:
        changes["outcome_notes"] = {"old": action.outcome_notes, "new": update.outcome_notes}
        action.outcome_notes = update.outcome_notes

    if update.feedback_status is not None:
        changes["feedback_status"] = {"old": action.feedback_status, "new": update.feedback_status}
        action.feedback_status = update.feedback_status

    action.updated_at = datetime.utcnow()

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "ManualAction",
              resource_id=str(action_id), ip_address=get_client_ip(request),
              changes=changes)
    db.commit()
    db.refresh(action)

    return action.to_dict()

@router.post("/{action_id}/measure")
def measure_manual_action_outcome(
    action_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Manually trigger measurement of an action's outcome using real Google Ads data"""
    action = db.query(ManualAction).filter(ManualAction.id == action_id, ManualAction.organization_id == ctx.org_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="Manual action not found")

    try:
        # Calculate days since implementation using the ORIGINAL implementation date
        # Reset if implementation date was manipulated for testing
        if action.implementation_date > datetime.utcnow():
            action.implementation_date = datetime.utcnow()
            db.commit()

        days_since = (datetime.utcnow() - action.implementation_date).days

        # STRICT enforcement: Don't allow measurement before the period has passed
        if days_since < action.measurement_period:
            return {
                "status": "too_early",
                "message": f"Only {days_since} days since implementation. Must wait {action.measurement_period} days for accurate measurement.",
                "days_remaining": action.measurement_period - days_since,
                "can_measure_on": (action.implementation_date + timedelta(days=action.measurement_period)).isoformat()
            }

        # Import and call the measurement task
        from app.workers.manual_action_tasks import measure_single_action

        # Measure using real data
        measure_single_action(db, action)

        log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "ManualAction",
                  resource_id=str(action_id), ip_address=get_client_ip(request),
                  changes={"action": "measure", "success": action.success, "impact_score": action.impact_score})
        db.commit()
        db.refresh(action)

        return {
            "status": "measured",
            "action_id": action.id,
            "success": action.success,
            "impact_score": action.impact_score,
            "calls_change": action.calls_after - action.calls_before if action.calls_before else action.calls_after,
            "outcome_notes": action.outcome_notes,
            "message": "Outcome measured successfully using real Google Ads data"
        }

    except Exception as e:
        logger.error(f"Error measuring manual action outcome: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/{action_id}/schedule-remeasure")
def schedule_remeasure(
    action_id: int,
    days_from_now: int = Query(7, description="Days from now to remeasure (default 7)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Schedule a re-measurement of a manual action to track longer-term impact"""
    action = db.query(ManualAction).filter(ManualAction.id == action_id, ManualAction.organization_id == ctx.org_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="Manual action not found")

    try:
        # Update the action to be re-measured
        action.feedback_status = 'remeasure_pending'
        action.measurement_date = datetime.utcnow() + timedelta(days=days_from_now)

        db.commit()
        db.refresh(action)

        return {
            "status": "scheduled",
            "action_id": action.id,
            "scheduled_date": action.measurement_date.isoformat(),
            "message": f"Re-measurement scheduled for {days_from_now} days from now"
        }

    except Exception as e:
        logger.error(f"Error scheduling remeasurement: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{action_id}")
def delete_manual_action(
    action_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Delete a manual action"""
    action = db.query(ManualAction).filter(ManualAction.id == action_id, ManualAction.organization_id == ctx.org_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="Manual action not found")

    log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "ManualAction",
              resource_id=str(action_id), ip_address=get_client_ip(request))
    db.delete(action)
    db.commit()

    return {"status": "deleted", "action_id": action_id}