"""
CRM Field-Level Audit History — query per-field change history from CRMAuditLog JSONB.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import text, desc
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_optional_facility_context,
    get_lead_or_403,
    check_lead_facility_id_access,
)
from app.db.session import get_db
from app.models.crm_models import CRMAuditLog
from app.models.sqlalchemy_models import User
from app.core.facility_context import FacilityContext


router = APIRouter(tags=["CRM - Audit History"])


# =============================================================================
# SCHEMAS
# =============================================================================

class FieldChangeEntry(BaseModel):
    timestamp: datetime
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    field: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    action: str


class FieldHistoryResponse(BaseModel):
    field: str
    resource_type: str
    resource_id: str
    changes: List[FieldChangeEntry]
    total: int


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/field-history", response_model=FieldHistoryResponse)
async def get_lead_field_history(
    request: Request,
    lead_id: int = Path(...),
    field: str = Query(..., description="Field name to get history for"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get change history for a specific field on a lead."""
    org_id = get_org_id_for_user(user, app_db)
    # Substrate facility_id scope (Epic 12 Phase 3.7).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

    return _get_field_history(
        db, org_id,
        resource_type="lead",
        resource_id=str(lead_id),
        field=field,
        page=page,
        page_size=page_size,
    )


@router.get("/contacts/{contact_id}/field-history", response_model=FieldHistoryResponse)
async def get_contact_field_history(
    request: Request,
    contact_id: str = Path(...),
    field: str = Query(..., description="Field name to get history for"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get change history for a specific field on a contact."""
    org_id = get_org_id_for_user(user, app_db)

    return _get_field_history(
        db, org_id,
        resource_type="contact",
        resource_id=contact_id,
        field=field,
        page=page,
        page_size=page_size,
    )


def _get_field_history(
    db: Session,
    org_id: Optional[str],
    resource_type: str,
    resource_id: str,
    field: str,
    page: int,
    page_size: int,
) -> FieldHistoryResponse:
    """Query CRMAuditLog for changes to a specific field on a resource."""
    query = db.query(CRMAuditLog).filter(
        CRMAuditLog.resource_type == resource_type,
        CRMAuditLog.resource_id == resource_id,
        CRMAuditLog.changes.isnot(None),
    )

    if org_id:
        query = query.filter(CRMAuditLog.organization_id == org_id)

    # Filter for entries where the changes JSONB contains the field key
    query = query.filter(CRMAuditLog.changes.has_key(field))

    total = query.count()

    audit_entries = (
        query
        .order_by(desc(CRMAuditLog.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    changes = []
    for entry in audit_entries:
        field_change = entry.changes.get(field, {})
        user_obj = db.query(User).filter(User.id == entry.user_id).first() if entry.user_id else None
        user_name = None
        if user_obj:
            user_name = f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip() or user_obj.email

        old_val = None
        new_val = None
        if isinstance(field_change, dict):
            old_val = str(field_change.get("old")) if field_change.get("old") is not None else None
            new_val = str(field_change.get("new")) if field_change.get("new") is not None else None
        else:
            new_val = str(field_change)

        changes.append(FieldChangeEntry(
            timestamp=entry.created_at,
            user_id=entry.user_id,
            user_name=user_name,
            field=field,
            old_value=old_val,
            new_value=new_val,
            action=entry.action,
        ))

    return FieldHistoryResponse(
        field=field,
        resource_type=resource_type,
        resource_id=resource_id,
        changes=changes,
        total=total,
    )
