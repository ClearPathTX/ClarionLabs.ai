"""CRM VOB Records API — per-lead VOB workflow records (Salesforce-parity VOBs related list).

Separate from B.E.N. eligibility checks (vob.py) — these are manual VOB workflow entries
tied to a lead, tracking pull date, status, approval chain, and financial findings.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMVOBRecord
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE


router = APIRouter(tags=["CRM - VOB Records"])


# =============================================================================
# SCHEMAS
# =============================================================================


class VOBCreate(BaseModel):
    insurance_provider: Optional[str] = None
    member_id: Optional[str] = None
    plan_type: Optional[str] = None
    status: str = Field(default='working', pattern='^(working|complete|denied|pending_approval|expired)$')
    priority: Optional[str] = None
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    coinsurance_percent: Optional[int] = None
    copay: Optional[float] = None
    notes: Optional[str] = None
    facility_name: Optional[str] = None


class VOBUpdate(BaseModel):
    insurance_provider: Optional[str] = None
    member_id: Optional[str] = None
    plan_type: Optional[str] = None
    status: Optional[str] = Field(None, pattern='^(working|complete|denied|pending_approval|expired)$')
    priority: Optional[str] = None
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    coinsurance_percent: Optional[int] = None
    copay: Optional[float] = None
    denial_reason: Optional[str] = None
    approval_notes: Optional[str] = None
    notes: Optional[str] = None
    submit_to_google: Optional[bool] = None
    facility_name: Optional[str] = None
    approved: Optional[bool] = None  # convenience — sets approved_by_user_id + approved_at


class VOBResponse(BaseModel):
    id: str
    lead_id: int
    pulled_by_user_id: Optional[int] = None
    pulled_at: Optional[datetime] = None
    insurance_provider: Optional[str] = None
    member_id: Optional[str] = None
    plan_type: Optional[str] = None
    status: str
    priority: Optional[str] = None
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    coinsurance_percent: Optional[int] = None
    copay: Optional[float] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    denial_reason: Optional[str] = None
    approval_notes: Optional[str] = None
    notes: Optional[str] = None
    submit_to_google: bool
    facility_name: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class VOBListResponse(BaseModel):
    vobs: List[VOBResponse]
    total: int


# =============================================================================
# HELPERS
# =============================================================================


def _to_response(v: CRMVOBRecord) -> VOBResponse:
    def _num(x):
        return float(x) if isinstance(x, Decimal) else x

    return VOBResponse(
        id=v.id,
        lead_id=v.lead_id,
        pulled_by_user_id=v.pulled_by_user_id,
        pulled_at=v.pulled_at,
        insurance_provider=v.insurance_provider,
        member_id=v.member_id,
        plan_type=v.plan_type,
        status=v.status,
        priority=v.priority,
        deductible=_num(v.deductible),
        deductible_met=_num(v.deductible_met),
        out_of_pocket_max=_num(v.out_of_pocket_max),
        oop_met=_num(v.oop_met),
        coinsurance_percent=v.coinsurance_percent,
        copay=_num(v.copay),
        approved_by_user_id=v.approved_by_user_id,
        approved_at=v.approved_at,
        denial_reason=v.denial_reason,
        approval_notes=v.approval_notes,
        notes=v.notes,
        submit_to_google=bool(v.submit_to_google),
        facility_name=v.facility_name,
        created_at=v.created_at,
        updated_at=v.updated_at,
    )


# =============================================================================
# ENDPOINTS
# =============================================================================


@router.get("/leads/{lead_id}/vobs", response_model=VOBListResponse)
async def list_vobs(
    lead_id: int = Path(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List all VOB records for a lead, newest first."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)

    query = db.query(CRMVOBRecord).filter(CRMVOBRecord.lead_id == lead_id)
    if org_id:
        query = query.filter(CRMVOBRecord.organization_id == org_id)

    total = query.count()
    vobs = (
        query.order_by(desc(CRMVOBRecord.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return VOBListResponse(vobs=[_to_response(v) for v in vobs], total=total)


@router.post("/leads/{lead_id}/vobs", response_model=VOBResponse, status_code=201)
async def create_vob(
    request: Request,
    lead_id: int = Path(...),
    data: VOBCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a new VOB record for a lead."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    vob = CRMVOBRecord(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        pulled_by_user_id=user.id if user else None,
        pulled_at=datetime.utcnow(),
        insurance_provider=data.insurance_provider,
        member_id=data.member_id,
        plan_type=data.plan_type,
        status=data.status,
        priority=data.priority,
        deductible=data.deductible,
        deductible_met=data.deductible_met,
        out_of_pocket_max=data.out_of_pocket_max,
        oop_met=data.oop_met,
        coinsurance_percent=data.coinsurance_percent,
        copay=data.copay,
        notes=data.notes,
        facility_name=data.facility_name or lead.facility_name,
    )
    db.add(vob)
    db.commit()
    db.refresh(vob)

    log_audit(
        db, org_id, user.id if user else None, ACTION_CREATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )
    logger.info(f"Created VOB record {vob.id} for lead {lead_id}")
    return _to_response(vob)


@router.patch("/leads/{lead_id}/vobs/{vob_id}", response_model=VOBResponse)
async def update_vob(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    data: VOBUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a VOB record."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id, CRMVOBRecord.lead_id == lead_id
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if org_id and vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    payload = data.model_dump(exclude_unset=True)

    # Convenience: `approved=true` → set approved_by_user_id + approved_at.
    approved_flag = payload.pop('approved', None)
    if approved_flag is True:
        vob.approved_by_user_id = user.id if user else None
        vob.approved_at = datetime.utcnow()
    elif approved_flag is False:
        vob.approved_by_user_id = None
        vob.approved_at = None

    for key, value in payload.items():
        setattr(vob, key, value)

    db.commit()
    db.refresh(vob)

    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )
    return _to_response(vob)


@router.delete("/leads/{lead_id}/vobs/{vob_id}", status_code=204)
async def delete_vob(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a VOB record."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id, CRMVOBRecord.lead_id == lead_id
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if org_id and vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    db.delete(vob)
    db.commit()

    log_audit(
        db, org_id, user.id if user else None, ACTION_DELETE, "crm_vob_record",
        resource_id=vob_id, ip_address=get_client_ip(request),
    )
