"""CRM VOB Records API — per-lead VOB workflow records (Salesforce-parity VOBs related list).

Separate from B.E.N. eligibility checks (vob.py) — these are manual VOB workflow entries
tied to a lead, tracking pull date, status, approval chain, and financial findings.

Also provides the VOB Queue Dashboard endpoints (cross-lead VOB queue + metrics).
"""

import io
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, desc, func, or_
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key, get_org_id_for_user, get_lead_or_403,
    is_biller_role, require_org_for_writer,
)
from app.db.session import get_db
from app.models.crm_models import CRMLead, CRMVOBRecord
from app.models.sqlalchemy_models import User, BenEligibilityCheck, Organization
from app.services.audit_service import (
    log_audit, get_client_ip,
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_PARSE,
)
# Hoisted from inside parse_vob_pdf_endpoint: this module is already loaded
# on app startup, so deferring the PyMuPDF import only delayed the cost to
# the first parse call without saving anything. Keeping it at the top makes
# the dependency obvious to code review.
from app.services.vob_pdf_parser import parse_vob_pdf, map_parsed_to_columns, FIELD_DEFS


router = APIRouter(tags=["CRM - VOB Records"])


# =============================================================================
# SCHEMAS
# =============================================================================


class VOBCreate(BaseModel):
    insurance_provider: Optional[str] = None
    member_id: Optional[str] = None
    plan_type: Optional[str] = None
    status: str = Field(default='sent', pattern='^(sent|in_progress|pending_approval|approved|approved_with_funds|denied|expired)$')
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
    status: Optional[str] = Field(None, pattern='^(sent|in_progress|pending_approval|approved|approved_with_funds|denied|expired)$')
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
    ben_eligibility_check_id: Optional[str] = None
    pulled_by_user_id: Optional[int] = None

    @field_validator("id", "ben_eligibility_check_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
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
    ben_eligibility_check_id: Optional[str] = None
    lead_name: Optional[str] = None

    @field_validator("id", "ben_eligibility_check_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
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
    deductible: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    is_active: Optional[bool] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class VOBQueueMetrics(BaseModel):
    total: int = 0
    by_status: Dict[str, int] = {}
    by_facility: Dict[str, int] = {}
    avg_completion_hours: Optional[float] = None


class BillerStatsResponse(BaseModel):
    """Tile counts for the biller portal queue header."""
    assigned_to_me: int = 0
    available_to_claim: int = 0
    awaiting_manager: int = 0
    approved_this_week: int = 0
    denied_this_week: int = 0


class VOBQueueResponse(BaseModel):
    vobs: List[VOBQueueItem]
    total: int
    page: int
    page_size: int
    metrics: VOBQueueMetrics


class BenEligibilitySummary(BaseModel):
    """Read-only snapshot of the Stedi eligibility check linked to a VOB record."""
    check_id: str
    check_date: Optional[datetime] = None

    @field_validator("check_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    payer_name: Optional[str] = None
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    # In-network
    ind_deductible_total: Optional[float] = None
    ind_deductible_met: Optional[float] = None
    ind_deductible_remaining: Optional[float] = None
    ind_oop_max: Optional[float] = None
    ind_oop_met: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    # Out-of-network
    ind_deductible_oon_remaining: Optional[float] = None
    ind_oop_oon_remaining: Optional[float] = None
    fam_deductible_oon_remaining: Optional[float] = None
    fam_oop_oon_remaining: Optional[float] = None
    copay_oon_amount: Optional[float] = None
    coinsurance_oon_percent: Optional[float] = None
    # MH/SA specifics
    mh_copay: Optional[float] = None
    mh_coinsurance_percent: Optional[float] = None
    mh_inpatient_days_remaining: Optional[int] = None
    sa_copay: Optional[float] = None
    sa_coinsurance_percent: Optional[float] = None
    sa_detox_days_remaining: Optional[int] = None
    residential_days_remaining: Optional[int] = None
    # Auth
    prior_auth_required: Optional[bool] = None
    prior_auth_phone: Optional[str] = None
    payer_notes: Optional[str] = None
    # Subscriber
    subscriber_name: Optional[str] = None


class LeadInsuranceContext(BaseModel):
    """Patient & insurance info from the lead — read-only context for the biller."""
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    patient_dob: Optional[str] = None
    patient_gender: Optional[str] = None
    patient_name: Optional[str] = None
    insurance_name: Optional[str] = None
    insurance_picklist: Optional[str] = None
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    primary_subscriber: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_employer: Optional[str] = None
    sec_insurance_provider: Optional[str] = None
    sec_member_id: Optional[str] = None
    sec_group_number: Optional[str] = None
    facility_name: Optional[str] = None


class VOBDetailResponse(VOBResponse):
    """Full VOB record with lead context and linked B.E.N. eligibility data."""
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    lead_status: Optional[str] = None
    lead_context: Optional[LeadInsuranceContext] = None
    ben_eligibility: Optional[BenEligibilitySummary] = None


# =============================================================================
# HELPERS
# =============================================================================


def _to_response(v: CRMVOBRecord) -> VOBResponse:
    def _num(x):
        return float(x) if isinstance(x, Decimal) else x

    return VOBResponse(
        id=v.id,
        lead_id=v.lead_id,
        ben_eligibility_check_id=v.ben_eligibility_check_id,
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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

    # ── Biller role restrictions ────────────────────────────────────────
    # Billers can: edit biller-review fields, move sent→in_progress→pending_approval.
    # Billers CANNOT: approve, deny, or reopen finalized VOBs (manager-only).
    _MANAGER_ONLY_STATUSES = {'approved', 'approved_with_funds', 'denied'}
    _BILLER_REOPEN_BLOCKED = {'approved', 'approved_with_funds', 'denied'}
    new_status_requested = payload.get('status')
    if is_biller_role(user, org_id, app_db):
        if new_status_requested in _MANAGER_ONLY_STATUSES:
            raise HTTPException(status_code=403, detail="Biller role cannot approve or deny VOBs")
        if vob.status in _BILLER_REOPEN_BLOCKED and new_status_requested:
            raise HTTPException(status_code=403, detail="Biller role cannot reopen finalized VOBs")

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

    # ── Status-transition side-effects ────────────────────────────────
    if new_status != old_status:
        lead_name = (lead.contact_name or f"Prospect #{lead_id}") if lead else f"Prospect #{lead_id}"
        facility_suffix = f" — {vob.facility_name}" if vob.facility_name else ""

        # Sync VOB status to the lead record for all transitions
        if lead:
            lead.vob_status = new_status
            if new_status in ("approved", "approved_with_funds"):
                lead.vob_verified = True
            elif new_status == "denied":
                lead.vob_verified = False

        # Fire notifications per stage
        try:
            from app.services.crm_notification_service import notify_crm_event

            if new_status == "sent":
                # Notify the biller (pulled_by user)
                if vob.pulled_by_user_id:
                    notify_crm_event(
                        db, org_id, "vob_sent", vob.pulled_by_user_id,
                        title=f"VOB Request Assigned: {lead_name}",
                        message=f"New VOB request for {lead_name}{facility_suffix}",
                        extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
                    )

            elif new_status == "in_progress":
                # Notify managers that biller started working
                from app.services.crm_notification_service import notify_managers
                notify_managers(
                    db, org_id, "vob_in_progress",
                    title=f"VOB In Progress: {lead_name}",
                    message=f"Biller has started working on VOB for {lead_name}{facility_suffix}",
                    extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
                )

            elif new_status == "pending_approval":
                # Notify managers — VOB ready for manager review
                from app.services.crm_notification_service import notify_managers
                from app.models.sqlalchemy_models import OrganizationMember
                notify_managers(
                    db, org_id, "vob_pending_approval",
                    title=f"VOB Ready for Approval: {lead_name}",
                    message=f"VOB for {lead_name}{facility_suffix} is ready for manager review",
                    extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
                )
                # Also notify assigned rep if they're not already a manager (avoid duplicate)
                if lead and lead.assigned_to_user_id:
                    manager_ids = {
                        m.user_id for m in db.query(OrganizationMember.user_id).filter(
                            OrganizationMember.organization_id == org_id,
                            OrganizationMember.status == "active",
                            OrganizationMember.role.in_(["admin", "owner"]),
                        ).all()
                    }
                    if lead.assigned_to_user_id not in manager_ids:
                        notify_crm_event(
                            db, org_id, "vob_pending_approval", lead.assigned_to_user_id,
                            title=f"VOB Ready for Approval: {lead_name}",
                            message=f"VOB for {lead_name}{facility_suffix} is ready for manager review",
                            extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
                        )

            elif new_status in ("approved", "approved_with_funds"):
                target_user = lead.assigned_to_user_id if lead else None
                if target_user:
                    label = "Approved with Funds" if new_status == "approved_with_funds" else "Approved"
                    notify_crm_event(
                        db, org_id, "vob_approved", target_user,
                        title=f"VOB {label}: {lead_name}",
                        message=f"VOB for {lead_name}{facility_suffix} has been {label.lower()}",
                        extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
                    )

            elif new_status == "denied":
                target_user = lead.assigned_to_user_id if lead else None
                if target_user:
                    notify_crm_event(
                        db, org_id, "vob_denied", target_user,
                        title=f"VOB Denied: {lead_name}",
                        message=f"VOB for {lead_name}{facility_suffix} has been denied",
                        extra_data={"lead_id": lead_id, "vob_id": vob.id, "vob_status": new_status},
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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a VOB record."""
    org_id = get_org_id_for_user(user, app_db)
    if is_biller_role(user, org_id, app_db):
        raise HTTPException(status_code=403, detail="Biller role cannot delete VOB records")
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
    status: Optional[str] = Query(None, description="Comma-separated statuses: sent,in_progress,pending_approval,approved,approved_with_funds,denied,expired"),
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
    db: Session = Depends(get_db),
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

    # ── Biller scope: only see VOBs assigned to them OR unassigned ──────
    if is_biller_role(user, org_id, app_db) and user is not None:
        query = query.filter(or_(
            CRMVOBRecord.pulled_by_user_id == user.id,
            CRMVOBRecord.pulled_by_user_id.is_(None),
        ))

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
    def _num(x):
        return float(x) if isinstance(x, Decimal) else x

    for v in vobs:
        lead = lead_map.get(v.lead_id)
        items.append(VOBQueueItem(
            id=v.id,
            lead_id=v.lead_id,
            ben_eligibility_check_id=v.ben_eligibility_check_id,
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
            deductible=_num(v.deductible),
            out_of_pocket_max=_num(v.out_of_pocket_max),
            is_active=lead.ben_is_active if lead else None,
            created_at=v.created_at,
            updated_at=v.updated_at,
        ))

    # ── Inline metrics (avoids second round-trip) ───────────────────────
    biller_scope_id = user.id if (user and is_biller_role(user, org_id, app_db)) else None
    metrics = _compute_vob_metrics(db, org_id, biller_user_id=biller_scope_id)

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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """VOB queue summary metrics — count by status, by facility, avg completion time."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    biller_scope_id = user.id if (user and is_biller_role(user, org_id, app_db)) else None
    return _compute_vob_metrics(db, org_id, biller_user_id=biller_scope_id)


@router.get("/vob-records/biller-stats", response_model=BillerStatsResponse)
async def get_biller_stats(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Tile counts for the biller portal queue page.

    Returns five counts scoped to the requesting biller:
    - assigned_to_me: VOBs the biller has claimed (sent/in_progress)
    - available_to_claim: unclaimed VOBs in 'sent' status
    - awaiting_manager: biller's own VOBs in pending_approval
    - approved_this_week: biller's own VOBs approved in the last 7 days
    - denied_this_week: biller's own VOBs denied in the last 7 days

    Non-biller users get the same shape but scoped to the whole org's queue
    (useful for manager-side eyeballing). Biller scope tracks pulled_by_user_id.
    """
    from datetime import timedelta

    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    is_biller = is_biller_role(user, org_id, app_db)
    week_ago = datetime.utcnow() - timedelta(days=7)

    base = db.query(CRMVOBRecord).filter(CRMVOBRecord.organization_id == org_id)
    # Scope: billers only see their own counts; managers see org-wide counts
    mine = base.filter(CRMVOBRecord.pulled_by_user_id == user.id) if is_biller else base

    assigned_to_me = mine.filter(
        CRMVOBRecord.status.in_(['sent', 'in_progress'])
    ).count()

    available_to_claim = base.filter(
        CRMVOBRecord.pulled_by_user_id.is_(None),
        CRMVOBRecord.status == 'sent',
    ).count()

    awaiting_manager = mine.filter(
        CRMVOBRecord.status == 'pending_approval'
    ).count()

    approved_this_week = mine.filter(
        CRMVOBRecord.status.in_(['approved', 'approved_with_funds']),
        CRMVOBRecord.approved_at >= week_ago,
    ).count()

    denied_this_week = mine.filter(
        CRMVOBRecord.status == 'denied',
        CRMVOBRecord.updated_at >= week_ago,
    ).count()

    return BillerStatsResponse(
        assigned_to_me=assigned_to_me,
        available_to_claim=available_to_claim,
        awaiting_manager=awaiting_manager,
        approved_this_week=approved_this_week,
        denied_this_week=denied_this_week,
    )


@router.get("/vob-queue/{vob_id}", response_model=VOBDetailResponse)
async def get_vob_detail(
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """
    Single VOB record detail — used by the biller drawer.
    Returns the full VOB record, lead context, and linked B.E.N. eligibility data.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id,
        CRMVOBRecord.organization_id == org_id,
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")

    # Lead context — re-filter on org_id as defense-in-depth even though the
    # VOB lookup above is already org-scoped.
    lead = db.query(CRMLead).filter(
        CRMLead.id == vob.lead_id,
        CRMLead.organization_id == org_id,
    ).first()

    # Build base response via helper
    base = _to_response(vob)
    lead_ctx = None
    if lead:
        lead_ctx = LeadInsuranceContext(
            contact_name=lead.contact_name,
            contact_phone=lead.contact_phone,
            contact_email=lead.contact_email,
            patient_dob=str(lead.patient_dob) if lead.patient_dob else None,
            patient_gender=lead.patient_gender,
            patient_name=lead.patient_name,
            insurance_name=lead.insurance_name,
            insurance_picklist=lead.insurance_picklist,
            policy_number=lead.policy_number,
            group_id=lead.group_id,
            primary_subscriber=lead.primary_subscriber,
            subscriber_dob=str(lead.subscriber_dob) if lead.subscriber_dob else None,
            subscriber_employer=lead.subscriber_employer,
            sec_insurance_provider=lead.sec_insurance_provider,
            sec_member_id=lead.sec_member_id,
            sec_group_number=lead.sec_group_number,
            facility_name=lead.facility_name,
        )

    detail = VOBDetailResponse(
        **base.model_dump(),
        lead_name=lead.contact_name if lead else None,
        lead_phone=lead.contact_phone if lead else None,
        lead_status=lead.status if lead else None,
        lead_context=lead_ctx,
    )

    # Enrich with linked B.E.N. eligibility check — use raw SQL to avoid
    # loading columns that may not exist in the local DB schema yet.
    if vob.ben_eligibility_check_id:
        from sqlalchemy import text as sa_text
        row = db.execute(sa_text("""
            SELECT id, response_received_at, is_active, coverage_status,
                   payer_name_from_response, plan_name, plan_type,
                   ind_deductible_total, ind_deductible_met, ind_deductible_remaining,
                   ind_oop_max, ind_oop_met, ind_oop_remaining,
                   copay_amount, coinsurance_percent,
                   ind_deductible_oon_remaining, ind_oop_oon_remaining,
                   fam_deductible_oon_remaining, fam_oop_oon_remaining,
                   copay_oon_amount, coinsurance_oon_percent,
                   mh_copay, mh_coinsurance_percent, mh_inpatient_days_remaining,
                   sa_copay, sa_coinsurance_percent, sa_detox_days_remaining,
                   residential_days_remaining,
                   prior_auth_required, prior_auth_phone, payer_notes,
                   subscriber_name
            FROM ben_eligibility_checks
            WHERE id = :check_id
            LIMIT 1
        """), {"check_id": vob.ben_eligibility_check_id}).mappings().first()

        if row:
            def _f(val):
                return float(val) if val is not None else None

            detail.ben_eligibility = BenEligibilitySummary(
                check_id=row["id"],
                check_date=row["response_received_at"],
                is_active=row["is_active"],
                coverage_status=row["coverage_status"],
                payer_name=row["payer_name_from_response"],
                plan_name=row["plan_name"],
                plan_type=row["plan_type"],
                ind_deductible_total=_f(row["ind_deductible_total"]),
                ind_deductible_met=_f(row["ind_deductible_met"]),
                ind_deductible_remaining=_f(row["ind_deductible_remaining"]),
                ind_oop_max=_f(row["ind_oop_max"]),
                ind_oop_met=_f(row["ind_oop_met"]),
                ind_oop_remaining=_f(row["ind_oop_remaining"]),
                copay_amount=_f(row["copay_amount"]),
                coinsurance_percent=_f(row["coinsurance_percent"]),
                ind_deductible_oon_remaining=_f(row["ind_deductible_oon_remaining"]),
                ind_oop_oon_remaining=_f(row["ind_oop_oon_remaining"]),
                fam_deductible_oon_remaining=_f(row["fam_deductible_oon_remaining"]),
                fam_oop_oon_remaining=_f(row["fam_oop_oon_remaining"]),
                copay_oon_amount=_f(row["copay_oon_amount"]),
                coinsurance_oon_percent=_f(row["coinsurance_oon_percent"]),
                mh_copay=_f(row["mh_copay"]),
                mh_coinsurance_percent=_f(row["mh_coinsurance_percent"]),
                mh_inpatient_days_remaining=row["mh_inpatient_days_remaining"],
                sa_copay=_f(row["sa_copay"]),
                sa_coinsurance_percent=_f(row["sa_coinsurance_percent"]),
                sa_detox_days_remaining=row["sa_detox_days_remaining"],
                residential_days_remaining=row["residential_days_remaining"],
                prior_auth_required=row["prior_auth_required"],
                prior_auth_phone=row["prior_auth_phone"],
                payer_notes=row["payer_notes"],
                subscriber_name=row["subscriber_name"],
            )

    return detail


@router.get("/vob-queue/{vob_id}/pdf")
async def download_vob_pdf(
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """
    Generate and download a VOB summary PDF.
    Combines VOB record fields, lead patient/insurance context, and linked B.E.N. data.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id,
        CRMVOBRecord.organization_id == org_id,
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")

    lead = db.query(CRMLead).filter(
        CRMLead.id == vob.lead_id,
        CRMLead.organization_id == org_id,
    ).first()

    # Resolve user display names for pulled_by and approved_by
    pulled_by_name = None
    approved_by_name = None
    user_ids = [uid for uid in [vob.pulled_by_user_id, vob.approved_by_user_id] if uid]
    if user_ids:
        users = app_db.query(User).filter(User.id.in_(user_ids)).all()
        user_map = {u.id: u.full_name or u.email for u in users}
        pulled_by_name = user_map.get(vob.pulled_by_user_id)
        approved_by_name = user_map.get(vob.approved_by_user_id)

    # Fetch linked B.E.N. eligibility data as a dict (same query as get_vob_detail)
    ben_row = None
    if vob.ben_eligibility_check_id:
        from sqlalchemy import text as sa_text
        row = db.execute(sa_text("""
            SELECT id, response_received_at, is_active, coverage_status,
                   payer_name_from_response, plan_name, plan_type,
                   ind_deductible_total, ind_deductible_met, ind_deductible_remaining,
                   ind_oop_max, ind_oop_met, ind_oop_remaining,
                   copay_amount, coinsurance_percent,
                   ind_deductible_oon_remaining, ind_oop_oon_remaining,
                   fam_deductible_oon_remaining, fam_oop_oon_remaining,
                   copay_oon_amount, coinsurance_oon_percent,
                   mh_copay, mh_coinsurance_percent, mh_inpatient_days_remaining,
                   sa_copay, sa_coinsurance_percent, sa_detox_days_remaining,
                   residential_days_remaining,
                   prior_auth_required, prior_auth_phone, payer_notes,
                   subscriber_name
            FROM ben_eligibility_checks
            WHERE id = :check_id
            LIMIT 1
        """), {"check_id": vob.ben_eligibility_check_id}).mappings().first()
        if row:
            ben_row = dict(row)

    # Look up org logo for PDF branding
    logo_url = None
    try:
        org = app_db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            logo_url = (org.settings or {}).get("branding", {}).get("logo_url")
    except Exception:
        pass

    from app.services.vob_pdf_service import vob_pdf_service
    pdf_bytes = vob_pdf_service.generate_crm_vob_pdf(
        vob=vob,
        lead=lead,
        ben_row=ben_row,
        pulled_by_name=pulled_by_name,
        approved_by_name=approved_by_name,
        logo_url=logo_url,
    )

    # Build filename
    patient_name = ""
    if lead:
        patient_name = (lead.patient_name or lead.contact_name or "")
        if patient_name:
            patient_name = str(patient_name).replace(" ", "_").replace("/", "_")[:40]
    date_str = datetime.now().strftime("%Y%m%d")
    filename = f"VOB_{patient_name}_{date_str}.pdf" if patient_name else f"VOB_{date_str}.pdf"

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =============================================================================
# VOB PDF AUTO-PARSE — Upload + extract fields from billing company VOB PDFs
# =============================================================================


class ParsedPDFField(BaseModel):
    key: str
    label: str
    value: str
    section: str
    maps_to: Optional[str] = None  # "vob.column" or "lead.column" if auto-mapped


class VOBParsePDFResponse(BaseModel):
    """Response from parsing a VOB PDF — shows extracted fields for user confirmation."""
    parse_quality: str  # full, partial, low, error
    fields_extracted: int = 0
    fields_total: int = 0
    sections: Dict[str, Dict[str, str]] = {}
    field_map: Dict[str, str] = {}
    coverage_services: Dict[str, Dict[str, str]] = {}
    accreditations: Dict[str, str] = {}
    vob_updates: Dict[str, Any] = {}   # Pre-mapped VOB record column updates
    lead_updates: Dict[str, Any] = {}  # Pre-mapped lead column updates
    error: Optional[str] = None


class ApplyParsedPDFRequest(BaseModel):
    """User-confirmed fields to apply from a parsed VOB PDF."""
    vob_updates: Dict[str, Any] = {}
    lead_updates: Dict[str, Any] = {}
    save_full_parsed: bool = True  # Store full parsed_pdf_data on VOB record


_MAX_VOB_PDF_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("/leads/{lead_id}/vobs/{vob_id}/parse-pdf", response_model=VOBParsePDFResponse)
async def parse_vob_pdf_endpoint(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    file: UploadFile = File(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """
    Upload and parse a billing company VOB PDF (e.g., Salesforce print-to-PDF).

    Returns extracted fields organized by section for user review/confirmation.
    Does NOT mutate the VOB — user must call apply-parsed to commit.
    """
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    get_lead_or_403(lead_id, org_id, db)

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id, CRMVOBRecord.lead_id == lead_id
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Reject oversize uploads before reading them into memory. /crm has no
    # nginx body cap (the CRM importer needs unlimited), so the cap lives here.
    declared_len = request.headers.get("content-length")
    if declared_len and declared_len.isdigit() and int(declared_len) > _MAX_VOB_PDF_BYTES + 8192:
        raise HTTPException(status_code=413, detail="PDF file too large (max 10 MB)")

    # Content-Type is advisory — browsers can send odd values (or none). We
    # rely on the %PDF magic byte check below, not the header.
    if file.content_type and file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    file_bytes = await file.read()
    if len(file_bytes) > _MAX_VOB_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF file too large (max 10 MB)")
    if len(file_bytes) < 100:
        raise HTTPException(status_code=400, detail="PDF file appears empty or corrupt")
    if not file_bytes.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="File is not a PDF (missing %PDF header)")

    parsed = parse_vob_pdf(file_bytes)

    if parsed.get("error"):
        return VOBParsePDFResponse(
            parse_quality=parsed.get("parse_quality", "error"),
            error=parsed["error"],
        )

    # Map parsed fields to DB columns
    column_mapping = map_parsed_to_columns(parsed)

    # Build label lookup for display
    label_lookup = {key: label for label, key, _ in FIELD_DEFS}

    logger.info(
        f"VOB PDF parsed by user={user.id} ({user.email}) for lead {lead_id} / vob {vob_id}: "
        f"{parsed['fields_extracted']}/{parsed['fields_total']} fields, "
        f"quality={parsed['parse_quality']}, size={len(file_bytes)}"
    )

    # Audit the parse — no VOB mutation happens here, but PII flows through
    # the PDF and we want a forensic trail of who ran it on which VOB.
    log_audit(
        db, org_id, user.id, ACTION_PARSE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
        changes={
            "action": "parse_vob_pdf",
            "filename": file.filename,
            "size_bytes": len(file_bytes),
            "fields_extracted": parsed["fields_extracted"],
            "fields_total": parsed["fields_total"],
            "parse_quality": parsed["parse_quality"],
        },
    )
    db.commit()

    return VOBParsePDFResponse(
        parse_quality=parsed["parse_quality"],
        fields_extracted=parsed["fields_extracted"],
        fields_total=parsed["fields_total"],
        sections=parsed.get("sections", {}),
        field_map=parsed.get("field_map", {}),
        coverage_services=parsed.get("coverage_services", {}),
        accreditations=parsed.get("accreditations", {}),
        vob_updates=column_mapping["vob_updates"],
        lead_updates=column_mapping["lead_updates"],
    )


@router.post("/leads/{lead_id}/vobs/{vob_id}/apply-parsed", response_model=VOBResponse)
async def apply_parsed_pdf(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    data: ApplyParsedPDFRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """
    Apply user-confirmed parsed PDF fields to the VOB record and lead.

    Called after the user reviews the parse-pdf response and confirms
    (or edits) the extracted values.
    """
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    lead = get_lead_or_403(lead_id, org_id, db)

    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id, CRMVOBRecord.lead_id == lead_id
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Claim-lock: a VOB pulled by biller A cannot be overwritten by biller B.
    # Managers (non-biller roles) bypass this — they need to be able to clean up.
    if (
        vob.pulled_by_user_id
        and vob.pulled_by_user_id != user.id
        and is_biller_role(user, org_id, app_db)
    ):
        raise HTTPException(
            status_code=409,
            detail="This VOB is currently claimed by another biller",
        )

    # ── Apply VOB record updates ───────────────────────────────────────
    ALLOWED_VOB_COLS = {
        'insurance_provider', 'member_id', 'plan_type', 'priority',
        'deductible', 'deductible_met', 'out_of_pocket_max', 'oop_met',
        'coinsurance_percent', 'copay', 'notes',
    }
    applied_vob_cols: list[str] = []
    for col, value in data.vob_updates.items():
        if col in ALLOWED_VOB_COLS and value is not None:
            setattr(vob, col, value)
            applied_vob_cols.append(col)

    # ── Apply lead updates ─────────────────────────────────────────────
    # Billers must not mutate the parent lead record: a bad PDF would corrupt
    # the closer/rep's working data with no review. The parsed lead fields are
    # still recorded in ``parsed_pdf_data`` below so a manager can review them.
    ALLOWED_LEAD_COLS = {
        'patient_name', 'patient_dob', 'primary_subscriber', 'subscriber_dob',
        'subscriber_employer', 'group_id', 'insurance_name',
    }
    applied_lead_cols: list[str] = []
    rejected_lead_cols: list[str] = []
    if is_biller_role(user, org_id, app_db):
        if data.lead_updates:
            rejected_lead_cols = list(data.lead_updates.keys())
            logger.info(
                f"Biller user={user.id} attempted lead_updates on lead {lead_id}; "
                f"deferred to manager review. cols={rejected_lead_cols}"
            )
    elif lead and data.lead_updates:
        for col, value in data.lead_updates.items():
            if col in ALLOWED_LEAD_COLS and value is not None:
                setattr(lead, col, value)
                applied_lead_cols.append(col)

    # ── Store full parsed output as JSONB ──────────────────────────────
    if data.save_full_parsed:
        # Merge with existing parsed data (in case of re-parse)
        existing = vob.parsed_pdf_data or {}
        existing.update({
            "vob_updates_applied": data.vob_updates,
            "lead_updates_applied": data.lead_updates,
            "lead_updates_rejected_for_biller": rejected_lead_cols,
            "applied_by_user_id": user.id,
            "applied_at": datetime.utcnow().isoformat(),
        })
        vob.parsed_pdf_data = existing

    log_audit(
        db, org_id, user.id, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
        changes={
            "action": "apply_parsed_pdf",
            "vob_cols_applied": applied_vob_cols,
            "lead_cols_applied": applied_lead_cols,
            "lead_cols_rejected_biller": rejected_lead_cols,
        },
    )

    db.commit()
    db.refresh(vob)

    logger.info(
        f"Applied parsed VOB PDF by user={user.id} ({user.email}) to vob {vob_id} / lead {lead_id}: "
        f"{len(applied_vob_cols)} VOB cols, {len(applied_lead_cols)} lead cols applied, "
        f"{len(rejected_lead_cols)} lead cols deferred"
    )

    return _to_response(vob)


def _compute_vob_metrics(
    db: Session,
    org_id: str,
    biller_user_id: Optional[int] = None,
) -> VOBQueueMetrics:
    """Compute VOB queue metrics in a single aggregation query.

    When biller_user_id is set, restrict the aggregation to VOBs assigned to
    that biller or unassigned — so a biller's dashboard counts mirror what
    they can see in the queue list.
    """
    base = db.query(CRMVOBRecord).filter(CRMVOBRecord.organization_id == org_id)
    if biller_user_id is not None:
        base = base.filter(or_(
            CRMVOBRecord.pulled_by_user_id == biller_user_id,
            CRMVOBRecord.pulled_by_user_id.is_(None),
        ))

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

    # Avg completion time (pulled_at → approved_at for approved VOBs)
    avg_hours = None
    try:
        completed = (
            base.filter(
                CRMVOBRecord.status.in_(["approved", "approved_with_funds"]),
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
