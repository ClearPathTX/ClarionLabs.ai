"""
CRM Calls API endpoints.

Provides endpoints for retrieving call data and call details.
"""

import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user
from .schemas import CallListItem, CallDetail
from app.db.session import get_db  # CallLevelData stays in clarion_postgres
from app.db.crm_session import get_crm_db  # imported but not used here — calls are main DB only
from app.models.sqlalchemy_models import User, CallLevelData
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter


logger = logging.getLogger(__name__)

router = APIRouter(tags=["CRM - Calls"])


@router.get("/calls", response_model=List[CallListItem])
async def get_calls(
    call_outcome: Optional[str] = Query(None, description="Filter by call outcome"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    limit: int = Query(100, ge=1, le=500, description="Max results"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of calls with filtering.

    Args:
        call_outcome: Filter by call outcome (e.g., "answered", "voicemail", "no_answer")
        date_from: Filter calls from this date onwards
        date_to: Filter calls up to this date
        campaign_id: Filter by campaign ID
        limit: Maximum number of results to return (1-500, default 100)
        db: Database session
        user: Authenticated user or API key

    Returns:
        List of calls matching the filter criteria, ordered by call datetime descending
    """
    try:
        org_id = get_org_id_for_user(user, app_db)

        query = app_db.query(CallLevelData)

        if org_id:
            query = query.filter(CallLevelData.organization_id == org_id)

        if call_outcome:
            query = query.filter(CallLevelData.call_outcome == call_outcome)

        if date_from:
            query = query.filter(CallLevelData.call_datetime >= date_from)

        if date_to:
            query = query.filter(CallLevelData.call_datetime <= date_to)

        if campaign_id:
            query = query.filter(CallLevelData.campaign_id == campaign_id)

        calls = query.order_by(CallLevelData.call_datetime.desc()).limit(limit).all()

        return [CallListItem.model_validate(call) for call in calls]

    except Exception as e:
        logger.error(f"Error fetching calls: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching calls: {str(e)}")


@router.get("/calls/{call_id}", response_model=CallDetail)
async def get_call_by_id(
    call_id: int = Path(..., description="Call ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific call including transcript.

    Args:
        call_id: The unique identifier of the call
        db: Database session
        user: Authenticated user or API key

    Returns:
        Detailed call information including transcript data

    Raises:
        HTTPException 404: If the call is not found
        HTTPException 500: If there's an error fetching the call
    """
    try:
        org_id = get_org_id_for_user(user, app_db)

        query = app_db.query(CallLevelData).filter(CallLevelData.call_id == call_id)
        if org_id:
            query = query.filter(CallLevelData.organization_id == org_id)
        call = query.first()

        if not call:
            raise HTTPException(status_code=404, detail="Call not found")

        return CallDetail.model_validate(call)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching call {call_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call: {str(e)}")
