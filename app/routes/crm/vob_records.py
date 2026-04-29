"""CRM VOB Records API — per-lead VOB workflow records (Salesforce-parity VOBs related list).

Separate from B.E.N. eligibility checks (vob.py) — these are manual VOB workflow entries
tied to a lead, tracking pull date, status, approval chain, and financial findings.

Also provides the VOB Queue Dashboard endpoints (cross-lead VOB queue + metrics).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMLead, CRMVOBRecord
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
    # Manager / Approval Chain
    pa_approval_status: Optional[str] = None
    pa_approval_notes: Optional[str] = None
    program: Optional[str] = None
    minimum_amount_needed: Optional[float] = None
    file_priority: Optional[str] = None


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
    # Manager / Approval Chain
    pa_approval_status: Optional[str] = None
    pa_reviewed_by_user_id: Optional[int] = None
    pa_approval_notes: Optional[str] = None
    program: Optional[str] = None
    minimum_amount_needed: Optional[float] = None
    file_priority: Optional[str] = None
    loss_qa: Optional[bool] = None
    loss_review_by_user_id: Optional[int] = None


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
    # Manager / Approval Chain
    pa_approval_status: Optional[str] = None
    pa_reviewed_by_user_id: Optional[int] = None
    pa_approval_notes: Optional[str] = None
    program: Optional[str] = None
    minimum_amount_needed: Optional[float] = None
    file_priority: Optional[str] = None
    loss_qa: Optional[bool] = None
    loss_review_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class VOBListResponse(BaseModel):
    vobs: List[VOBResponse]
    total: int


# ── VOB Queue Dashboard schemas ─────────────────────────────────────────

class VOBQueueItem(BaseModel):
    """VOB record enriched with lead info for the queue dashboard."""
    id: str
    lead_id: int
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    lead_status: Optional[str] = None
    insurance_provider: Optional[str] = None
    member_id: Optional[str] = None
    status: str
    priority: Optional[str] = None
    facility_name: Optional[str] = None
    pulled_by_user_id: Optional[int] = None
    pulled_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None
    file_priority: Optional[str] = None
    pa_approval_status: Optional[str] = None
    program: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class VOBQueueMetrics(BaseModel):
    total: int = 0
    by_status: Dict[str, int] = {}
    by_facility: Dict[str, int] = {}
    avg_completion_hours: Optional[float] = None


class VOBQueueResponse(BaseModel):
    vobs: List[VOBQueueItem]
    total: int
    page: int
    page_size: int
    metrics: VOBQueueMetrics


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
        pa_approval_status=v.pa_approval_status,
        pa_reviewed_by_user_id=v.pa_reviewed_by_user_id,
        pa_approval_notes=v.pa_approval_notes,
        program=v.program,
        minimum_amount_needed=_num(v.minimum_amount_needed),
        file_priority=v.file_priority,
        loss_qa=v.loss_qa,
        loss_review_by_user_id=v.loss_review_by_user_id,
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
        pa_approval_status=data.pa_approval_status,
        pa_approval_notes=data.pa_approval_notes,
        program=data.program,
        minimum_amount_needed=data.minimum_amount_needed,
        file_priority=data.file_priority,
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
    lead = get_lead_or_403(lead_id, org_id, db)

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

    old_status = vob.status

    for key, value in payload.items():
        setattr(vob, key, value)

    new_status = vob.status

    # ── Audit + notification BEFORE single commit ───────────────────
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )

    if new_status != old_status and new_status in ("complete", "denied"):
        try:
            from app.services.crm_notification_service import notify_crm_event
            target_user = lead.assigned_to_user_id if lead else None
            if target_user:
                event_type = "vob_complete" if new_status == "complete" else "vob_denied"
                notify_crm_event(
                    db, org_id, event_type, target_user,
                    title=f"VOB {new_status.title()}: {lead.contact_name or f'Lead #{lead_id}'}",
                    message=(
                        f"VOB verification is now {new_status} for "
                        f"{lead.contact_name or f'Lead #{lead_id}'}"
                        f"{f' — {vob.facility_name}' if vob.facility_name else ''}"
                    ),
                    extra_data={
                        "lead_id": lead_id,
                        "vob_id": vob.id,
                        "vob_status": new_status,
                        "facility": vob.facility_name,
                    },
                )
        except Exception as e:
            logger.warning(f"VOB notification failed: {e}")

    db.commit()
    db.refresh(vob)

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

    log_audit(
        db, org_id, user.id if user else None, ACTION_DELETE, "crm_vob_record",
        resource_id=vob_id, ip_address=get_client_ip(request),
    )
    db.delete(vob)
    db.commit()


# =============================================================================
# VOB QUEUE DASHBOARD — cross-lead queue view + metrics
# =============================================================================


@router.get("/vob-queue", response_model=VOBQueueResponse)
async def get_vob_queue(
    status: Optional[str] = Query(None, description="Comma-separated statuses: working,complete,denied,pending_approval,expired"),
    facility_name: Optional[str] = Query(None),
    pulled_by_user_id: Optional[int] = Query(None),
    file_priority: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="YYYY-MM-DD"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_order: str = Query("desc"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """
    VOB Queue Dashboard — cross-lead view of all VOB records for the org.
    JOINs with CRMEnhancement for lead name/phone/status display.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    # ── Base query ──────────────────────────────────────────────────────
    query = db.query(CRMVOBRecord).filter(CRMVOBRecord.organization_id == org_id)

    # ── Filters ─────────────────────────────────────────────────────────
    if status:
        statuses = [s.strip() for s in status.split(",") if s.strip()]
        query = query.filter(CRMVOBRecord.status.in_(statuses))

    if facility_name:
        query = query.filter(CRMVOBRecord.facility_name.ilike(f"%{facility_name}%"))

    if pulled_by_user_id:
        query = query.filter(CRMVOBRecord.pulled_by_user_id == pulled_by_user_id)

    if file_priority:
        query = query.filter(CRMVOBRecord.file_priority == file_priority)

    if date_from:
        try:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d")
            query = query.filter(CRMVOBRecord.created_at >= dt_from)
        except ValueError:
            pass

    if date_to:
        try:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            query = query.filter(CRMVOBRecord.created_at <= dt_to)
        except ValueError:
            pass

    # ── Count + paginate ────────────────────────────────────────────────
    total = query.count()

    sort_col = getattr(CRMVOBRecord, sort_by, CRMVOBRecord.created_at)
    order = desc(sort_col) if sort_order == "desc" else sort_col.asc()

    vobs = (
        query.order_by(order)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # ── Enrich with lead info via batch lookup ──────────────────────────
    lead_ids = list({v.lead_id for v in vobs if v.lead_id})
    lead_map = {}
    if lead_ids:
        leads = db.query(CRMLead).filter(CRMLead.id.in_(lead_ids)).all()
        lead_map = {l.id: l for l in leads}

    items = []
    for v in vobs:
        lead = lead_map.get(v.lead_id)
        items.append(VOBQueueItem(
            id=v.id,
            lead_id=v.lead_id,
            lead_name=lead.contact_name if lead else None,
            lead_phone=lead.contact_phone if lead else None,
            lead_status=lead.status if lead else None,
            insurance_provider=v.insurance_provider,
            member_id=v.member_id,
            status=v.status,
            priority=v.priority,
            facility_name=v.facility_name,
            pulled_by_user_id=v.pulled_by_user_id,
            pulled_at=v.pulled_at,
            approved_at=v.approved_at,
            file_priority=v.file_priority,
            pa_approval_status=v.pa_approval_status,
            program=v.program,
            notes=v.notes,
            created_at=v.created_at,
            updated_at=v.updated_at,
        ))

    # ── Inline metrics (avoids second round-trip) ───────────────────────
    metrics = _compute_vob_metrics(db, org_id)

    return VOBQueueResponse(
        vobs=items,
        total=total,
        page=page,
        page_size=page_size,
        metrics=metrics,
    )


@router.get("/vob-queue/metrics", response_model=VOBQueueMetrics)
async def get_vob_metrics(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """VOB queue summary metrics — count by status, by facility, avg completion time."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    return _compute_vob_metrics(db, org_id)


def _compute_vob_metrics(db: Session, org_id: str) -> VOBQueueMetrics:
    """Compute VOB queue metrics in a single aggregation query."""
    base = db.query(CRMVOBRecord).filter(CRMVOBRecord.organization_id == org_id)

    total = base.count()

    # Count by status
    status_rows = (
        base.with_entities(CRMVOBRecord.status, func.count())
        .group_by(CRMVOBRecord.status)
        .all()
    )
    by_status = {row[0]: row[1] for row in status_rows if row[0]}

    # Count by facility
    facility_rows = (
        base.with_entities(CRMVOBRecord.facility_name, func.count())
        .filter(CRMVOBRecord.facility_name.isnot(None))
        .group_by(CRMVOBRecord.facility_name)
        .all()
    )
    by_facility = {row[0]: row[1] for row in facility_rows if row[0]}

    # Avg completion time (pulled_at → approved_at for completed VOBs)
    avg_hours = None
    try:
        completed = (
            base.filter(
                CRMVOBRecord.status == "complete",
                CRMVOBRecord.pulled_at.isnot(None),
                CRMVOBRecord.approved_at.isnot(None),
            ).all()
        )
        deltas = []
        for v in completed:
            if v.approved_at and v.pulled_at:
                try:
                    delta_h = (v.approved_at - v.pulled_at).total_seconds() / 3600.0
                    if delta_h >= 0:  # Ignore negative deltas (data integrity issue)
                        deltas.append(delta_h)
                except (TypeError, AttributeError):
                    continue
        if deltas:
            avg_hours = round(sum(deltas) / len(deltas), 1)
    except Exception as e:
        logger.warning(f"VOB avg completion calc failed: {e}")

    return VOBQueueMetrics(
        total=total,
        by_status=by_status,
        by_facility=by_facility,
        avg_completion_hours=avg_hours,
    )
