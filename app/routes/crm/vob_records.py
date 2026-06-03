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
from sqlalchemy import String, case, cast, desc, func, or_
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key, get_org_id_for_user, get_lead_or_403,
    is_biller_role, require_org_for_writer,
)
from app.db.session import get_db
from app.models.crm_models import CRMLead, CRMVOBRecord
from app.models.sqlalchemy_models import User, BenEligibilityCheck, BenPatient, BenInsurancePolicy, Organization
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
    # ── Expanded policy + coverage fields (migration 193) ─────────────
    group_number: Optional[str] = None
    payer_id: Optional[str] = None
    funding_type: Optional[str] = None
    insurance_phone: Optional[str] = None
    claims_address: Optional[str] = None
    effective_date: Optional[str] = None  # ISO date string
    term_date: Optional[str] = None
    policy_comments: Optional[str] = None
    remaining_deductible: Optional[float] = None
    remaining_oop: Optional[float] = None
    total_remaining_pr: Optional[float] = None
    pr_comments: Optional[str] = None
    auth_required: Optional[str] = None
    auth_phone_number: Optional[str] = None
    authorization_dept: Optional[str] = None
    day_limits: Optional[str] = None
    pre_cert_penalty: Optional[str] = None
    coverage_detox: Optional[str] = None
    coverage_detox_details: Optional[str] = None
    coverage_residential: Optional[str] = None
    coverage_residential_details: Optional[str] = None
    coverage_php: Optional[str] = None
    coverage_php_details: Optional[str] = None
    coverage_iop: Optional[str] = None
    coverage_iop_details: Optional[str] = None
    coverage_op: Optional[str] = None
    coverage_op_details: Optional[str] = None
    coverage_comments: Optional[str] = None
    insurance_rep: Optional[str] = None
    reference_number: Optional[str] = None
    verified_by: Optional[str] = None
    verified_date_time: Optional[str] = None
    # ── Remaining parser fields (migration 195) ───────────────────────
    subscriber_ssn: Optional[str] = None
    subscriber_relationship: Optional[str] = None
    subscriber_address: Optional[str] = None
    pharmacy_vendor: Optional[str] = None
    pharmacy_vendor_phone: Optional[str] = None
    date_of_last_cob: Optional[str] = None  # ISO date string
    aob_ptp: Optional[str] = None
    is_primary_policy: Optional[str] = None
    cobra: Optional[str] = None
    plan_through_employer: Optional[str] = None
    month_to_month_plan: Optional[str] = None
    aca_plan: Optional[str] = None
    vob_complete: Optional[str] = None
    ded_applies_to_oop: Optional[str] = None
    coins_apply_to_oop: Optional[str] = None
    ua_covered: Optional[str] = None
    freestanding_facility_covered: Optional[str] = None
    plan_year_calendar_year: Optional[str] = None
    individual_family_plan: Optional[str] = None
    oon_fee_schedule: Optional[str] = None
    preexisting_exclusions: Optional[str] = None
    third_party_pricing: Optional[str] = None
    dollar_limits: Optional[str] = None
    ua_limits_restrictions: Optional[str] = None
    ua_code_80305: Optional[str] = None
    state_restrictions: Optional[str] = None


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
    # ── Expanded policy + coverage fields (migration 193) ─────────────
    group_number: Optional[str] = None
    payer_id: Optional[str] = None
    funding_type: Optional[str] = None
    insurance_phone: Optional[str] = None
    claims_address: Optional[str] = None
    effective_date: Optional[str] = None  # ISO date string
    term_date: Optional[str] = None
    policy_comments: Optional[str] = None
    remaining_deductible: Optional[float] = None
    remaining_oop: Optional[float] = None
    total_remaining_pr: Optional[float] = None
    pr_comments: Optional[str] = None
    auth_required: Optional[str] = None
    auth_phone_number: Optional[str] = None
    authorization_dept: Optional[str] = None
    day_limits: Optional[str] = None
    pre_cert_penalty: Optional[str] = None
    coverage_detox: Optional[str] = None
    coverage_detox_details: Optional[str] = None
    coverage_residential: Optional[str] = None
    coverage_residential_details: Optional[str] = None
    coverage_php: Optional[str] = None
    coverage_php_details: Optional[str] = None
    coverage_iop: Optional[str] = None
    coverage_iop_details: Optional[str] = None
    coverage_op: Optional[str] = None
    coverage_op_details: Optional[str] = None
    coverage_comments: Optional[str] = None
    insurance_rep: Optional[str] = None
    reference_number: Optional[str] = None
    verified_by: Optional[str] = None
    verified_date_time: Optional[str] = None
    # ── Remaining parser fields (migration 195) ───────────────────────
    subscriber_ssn: Optional[str] = None
    subscriber_relationship: Optional[str] = None
    subscriber_address: Optional[str] = None
    pharmacy_vendor: Optional[str] = None
    pharmacy_vendor_phone: Optional[str] = None
    date_of_last_cob: Optional[str] = None  # ISO date string
    aob_ptp: Optional[str] = None
    is_primary_policy: Optional[str] = None
    cobra: Optional[str] = None
    plan_through_employer: Optional[str] = None
    month_to_month_plan: Optional[str] = None
    aca_plan: Optional[str] = None
    vob_complete: Optional[str] = None
    ded_applies_to_oop: Optional[str] = None
    coins_apply_to_oop: Optional[str] = None
    ua_covered: Optional[str] = None
    freestanding_facility_covered: Optional[str] = None
    plan_year_calendar_year: Optional[str] = None
    individual_family_plan: Optional[str] = None
    oon_fee_schedule: Optional[str] = None
    preexisting_exclusions: Optional[str] = None
    third_party_pricing: Optional[str] = None
    dollar_limits: Optional[str] = None
    ua_limits_restrictions: Optional[str] = None
    ua_code_80305: Optional[str] = None
    state_restrictions: Optional[str] = None

    @field_validator(
        "effective_date", "term_date", "date_of_last_cob",
        mode="before",
    )
    @classmethod
    def _coerce_date_to_iso(cls, v):
        if v is None:
            return v
        if hasattr(v, "isoformat"):
            return v.isoformat()
        return str(v)

    @field_validator(
        "remaining_deductible", "remaining_oop", "total_remaining_pr",
        mode="before",
    )
    @classmethod
    def _coerce_decimal_to_float(cls, v):
        if v is None:
            return v
        return float(v)

    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class VOBListResponse(BaseModel):
    vobs: List[VOBResponse]
    total: int


# ── VOB Queue Dashboard schemas ─────────────────────────────────────────

class VOBQueueItem(BaseModel):
    """VOB record enriched with lead + linked-eligibility info for the queue dashboard.

    Display rules (resolved server-side so every consumer sees the same values):
      * ``display_name`` — prefers patient_name > subscriber_name > contact_name
      * ``insurance_display_name`` — prefers insurance_picklist > ben_payer_name > insurance_provider
      * ``deductible_remaining`` / ``oop_remaining`` — prefers VOB parsed-PDF remaining
        > BEN eligibility remaining > computed (total − met). Total and met are also
        included so the card can render "X of Y left".
      * ``is_active`` — bound to the linked BEN check (not the lead-level flag), so
        historical VOB records don't lie when a newer check on the same lead flips
        the lead's flag.
    """
    id: str
    lead_id: int
    ben_eligibility_check_id: Optional[str] = None
    lead_name: Optional[str] = None  # legacy: contact_name (kept for back-compat)

    @field_validator("id", "ben_eligibility_check_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
    lead_phone: Optional[str] = None
    lead_status: Optional[str] = None
    insurance_provider: Optional[str] = None  # legacy: v.insurance_provider raw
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
    deductible: Optional[float] = None  # plan total (legacy)
    out_of_pocket_max: Optional[float] = None  # plan total (legacy)
    is_active: Optional[bool] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    # ── New display-resolved fields (issue fixes #1, #2, #3, #5, #6, #7) ──
    display_name: Optional[str] = None
    patient_name: Optional[str] = None
    subscriber_name: Optional[str] = None
    insurance_display_name: Optional[str] = None
    deductible_met: Optional[float] = None
    deductible_remaining: Optional[float] = None
    oop_met: Optional[float] = None
    oop_remaining: Optional[float] = None
    ben_check_at: Optional[datetime] = None  # response_received_at — data freshness
    data_source: Optional[str] = None  # 'ben' | 'pdf' | 'manual'
    matched_plan_status: Optional[str] = None  # B.E.N. plan-matcher outcome


class VOBQueueMetrics(BaseModel):
    total: int = 0
    by_status: Dict[str, int] = {}
    by_facility: Dict[str, int] = {}
    by_priority: Dict[str, int] = {}
    stale_count: int = 0  # sent/in_progress with pulled_at older than STALE_THRESHOLD_HOURS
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

    def _date_str(x):
        # Date columns come back as datetime.date; serialize to ISO so the
        # JSON response is consistent. None passes through.
        return x.isoformat() if x is not None and hasattr(x, "isoformat") else x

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
        # ── Migration 193 columns ──────────────────────────────────────
        # Listed explicitly (not from_attributes) so a model rename can't
        # silently drop one from the wire response.
        group_number=v.group_number,
        payer_id=v.payer_id,
        funding_type=v.funding_type,
        insurance_phone=v.insurance_phone,
        claims_address=v.claims_address,
        effective_date=_date_str(v.effective_date),
        term_date=_date_str(v.term_date),
        policy_comments=v.policy_comments,
        remaining_deductible=_num(v.remaining_deductible),
        remaining_oop=_num(v.remaining_oop),
        total_remaining_pr=_num(v.total_remaining_pr),
        pr_comments=v.pr_comments,
        auth_required=v.auth_required,
        auth_phone_number=v.auth_phone_number,
        authorization_dept=v.authorization_dept,
        day_limits=v.day_limits,
        pre_cert_penalty=v.pre_cert_penalty,
        coverage_detox=v.coverage_detox,
        coverage_detox_details=v.coverage_detox_details,
        coverage_residential=v.coverage_residential,
        coverage_residential_details=v.coverage_residential_details,
        coverage_php=v.coverage_php,
        coverage_php_details=v.coverage_php_details,
        coverage_iop=v.coverage_iop,
        coverage_iop_details=v.coverage_iop_details,
        coverage_op=v.coverage_op,
        coverage_op_details=v.coverage_op_details,
        coverage_comments=v.coverage_comments,
        insurance_rep=v.insurance_rep,
        reference_number=v.reference_number,
        verified_by=v.verified_by,
        verified_date_time=v.verified_date_time,
        # ── Migration 195 columns ──────────────────────────────────────
        subscriber_ssn=v.subscriber_ssn,
        subscriber_relationship=v.subscriber_relationship,
        subscriber_address=v.subscriber_address,
        pharmacy_vendor=v.pharmacy_vendor,
        pharmacy_vendor_phone=v.pharmacy_vendor_phone,
        date_of_last_cob=_date_str(v.date_of_last_cob),
        aob_ptp=v.aob_ptp,
        is_primary_policy=v.is_primary_policy,
        cobra=v.cobra,
        plan_through_employer=v.plan_through_employer,
        month_to_month_plan=v.month_to_month_plan,
        aca_plan=v.aca_plan,
        vob_complete=v.vob_complete,
        ded_applies_to_oop=v.ded_applies_to_oop,
        coins_apply_to_oop=v.coins_apply_to_oop,
        ua_covered=v.ua_covered,
        freestanding_facility_covered=v.freestanding_facility_covered,
        plan_year_calendar_year=v.plan_year_calendar_year,
        individual_family_plan=v.individual_family_plan,
        oon_fee_schedule=v.oon_fee_schedule,
        preexisting_exclusions=v.preexisting_exclusions,
        third_party_pricing=v.third_party_pricing,
        dollar_limits=v.dollar_limits,
        ua_limits_restrictions=v.ua_limits_restrictions,
        ua_code_80305=v.ua_code_80305,
        state_restrictions=v.state_restrictions,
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

    # Sync lead.vob_status to the new record's status so the lead detail
    # reflects "this lead is in the VOB workflow now". Mirrors the PATCH and
    # from-check paths (auto-create paths historically did this too — manual
    # create was the outlier). set_checked_at=False because manual create is
    # agent-entered data, not a fresh eligibility check.
    from app.services.vob_status_service import sync_lead_from_vob_status
    sync_lead_from_vob_status(lead, vob.status, set_checked_at=False)
    db.commit()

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

    # Coerce ISO date strings to date() for the new Date columns. The drawer
    # sends 'YYYY-MM-DD' strings (HTML <input type="date">); SQLAlchemy's
    # default behavior on Postgres Date columns is permissive but ambiguous
    # — coercing here keeps the column type honest.
    #
    # Edge cases:
    #   * value == ""        → write NULL (user cleared the field)
    #   * value == "YYYY-MM-DD" → parse to date
    #   * unparseable string → skip (don't 500 on a bad date input — frontend
    #                          handles validation, this is defense-in-depth)
    _PATCH_DATE_COLS = {'effective_date', 'term_date', 'date_of_last_cob'}
    for key, value in payload.items():
        if key in _PATCH_DATE_COLS and isinstance(value, str):
            if value == "":
                value = None
            else:
                try:
                    value = datetime.fromisoformat(value).date()
                except (ValueError, TypeError):
                    continue
        setattr(vob, key, value)

    new_status = vob.status

    # ── Audit + notification BEFORE single commit ───────────────────
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )

    # ── Status-transition side-effects ────────────────────────────────
    # sync_lead_from_vob_status + dispatch_vob_status_change_notifications
    # live in app/services/vob_status_service.py and are shared with the
    # auto-create path in vob.py so both writes use identical vocabulary
    # and notifications.
    if new_status != old_status:
        from app.services.vob_status_service import (
            sync_lead_from_vob_status,
            dispatch_vob_status_change_notifications,
        )
        sync_lead_from_vob_status(lead, new_status)
        dispatch_vob_status_change_notifications(
            db, vob, lead, old_status=old_status, new_status=new_status, org_id=org_id,
        )

    # Why: if anything below raises (Postgres constraint violation, pending-
    # rollback session from a side-effect flush, Pydantic response validation
    # error from a column-type drift), we want the 500 to land as an
    # HTTPException so FastAPI's exception handler routes it through CORS
    # middleware. Otherwise the response goes back without
    # Access-Control-Allow-Origin and the browser surfaces "Failed to fetch"
    # instead of a usable error — exact pattern from the Apr 20 vob-queue UUID
    # cast incident (see commit 80e012a4).
    try:
        db.commit()
        db.refresh(vob)
        return _to_response(vob)
    except HTTPException:
        raise
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        logger.exception(
            f"VOB PATCH commit/serialize failed: vob_id={vob_id} lead_id={lead_id} "
            f"new_status={new_status}"
        )
        raise HTTPException(
            status_code=500,
            detail=f"VOB update failed: {type(e).__name__}: {e}"[:500],
        )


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
# VOB CLAIM / UNCLAIM — queue actions for billers + reps
# =============================================================================


class ClaimResponse(BaseModel):
    id: str
    pulled_by_user_id: Optional[int]
    pulled_at: Optional[datetime]

    @field_validator("id", mode="before")
    @classmethod
    def _coerce(cls, v):
        return str(v) if v is not None else v


class BulkClaimRequest(BaseModel):
    vob_ids: List[str] = Field(min_length=1, max_length=200)


class BulkClaimResponse(BaseModel):
    claimed: List[str]
    skipped: Dict[str, str]  # vob_id → reason ("already_claimed", "not_found", "wrong_org")


def _load_vob_in_org(db: Session, vob_id: str, org_id: str) -> CRMVOBRecord:
    vob = db.query(CRMVOBRecord).filter(CRMVOBRecord.id == vob_id).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return vob


@router.post("/vob-records/{vob_id}/claim", response_model=ClaimResponse)
async def claim_vob(
    request: Request,
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Claim an unassigned VOB (assigns pulled_by_user_id to current user).

    Idempotent if the caller already owns the record. Refuses to steal a
    VOB that's already claimed by someone else — use unclaim+claim or
    have an admin reassign via the PATCH endpoint.
    """
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    vob = _load_vob_in_org(db, vob_id, org_id)

    if vob.pulled_by_user_id is not None and vob.pulled_by_user_id != user.id:
        raise HTTPException(status_code=409, detail="Already claimed by another user")

    # Update pulled_at whenever ownership changes (None→user or user→same is a no-op).
    # Previously this only set pulled_at on the first-ever claim, which meant the
    # stale-detection timer survived unclaim→reclaim cycles and showed false-positive
    # flame icons on freshly-picked-up VOBs.
    if vob.pulled_by_user_id != user.id:
        vob.pulled_by_user_id = user.id
        vob.pulled_at = datetime.utcnow()

    log_audit(
        db, org_id, user.id, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(vob)

    return ClaimResponse(id=vob.id, pulled_by_user_id=vob.pulled_by_user_id, pulled_at=vob.pulled_at)


@router.post("/vob-records/{vob_id}/unclaim", response_model=ClaimResponse)
async def unclaim_vob(
    request: Request,
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Release a VOB back to the unassigned pool.

    A user may unclaim their own VOB. Admins (clearpath_employee/superuser)
    may unclaim anyone's.
    """
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    vob = _load_vob_in_org(db, vob_id, org_id)

    if vob.pulled_by_user_id is not None and vob.pulled_by_user_id != user.id:
        if not (user.is_superuser or user.role == "clearpath_employee"):
            raise HTTPException(status_code=403, detail="Only the owner or an admin can unclaim this VOB")

    vob.pulled_by_user_id = None

    log_audit(
        db, org_id, user.id, ACTION_UPDATE, "crm_vob_record",
        resource_id=vob.id, ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(vob)

    return ClaimResponse(id=vob.id, pulled_by_user_id=vob.pulled_by_user_id, pulled_at=vob.pulled_at)


@router.post("/vob-records/bulk-claim", response_model=BulkClaimResponse)
async def bulk_claim_vobs(
    request: Request,
    payload: BulkClaimRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Claim up to 200 VOBs in one transaction.

    Skips records already claimed by another user, not in the caller's
    org, or missing — returns those as `skipped` with a per-id reason.
    Caller-already-owns rows count as `claimed` (idempotent).
    """
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    rows = (
        db.query(CRMVOBRecord)
        .filter(CRMVOBRecord.id.in_(payload.vob_ids))
        .all()
    )
    by_id = {str(r.id): r for r in rows}
    now = datetime.utcnow()
    claimed: List[str] = []
    skipped: Dict[str, str] = {}

    for vob_id in payload.vob_ids:
        vob = by_id.get(vob_id)
        if vob is None:
            skipped[vob_id] = "not_found"
            continue
        if vob.organization_id != org_id:
            skipped[vob_id] = "wrong_org"
            continue
        if vob.pulled_by_user_id is not None and vob.pulled_by_user_id != user.id:
            skipped[vob_id] = "already_claimed"
            continue
        # Reset pulled_at only on actual ownership change — caller-already-owns
        # is treated as idempotent (no timestamp churn).
        if vob.pulled_by_user_id != user.id:
            vob.pulled_by_user_id = user.id
            vob.pulled_at = now
        claimed.append(str(vob.id))

    if claimed:
        # Single audit row per bulk action keeps the audit log readable;
        # the resource_id is the comma-joined set so it's still grep-able.
        log_audit(
            db, org_id, user.id, ACTION_UPDATE, "crm_vob_record",
            resource_id=",".join(claimed)[:255],
            ip_address=get_client_ip(request),
        )
    db.commit()

    return BulkClaimResponse(claimed=claimed, skipped=skipped)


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
        priorities = [p.strip() for p in file_priority.split(",") if p.strip()]
        if len(priorities) == 1:
            query = query.filter(CRMVOBRecord.file_priority == priorities[0])
        elif priorities:
            query = query.filter(CRMVOBRecord.file_priority.in_(priorities))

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

    # LEFT JOINs onto CRMLead AND BenEligibilityCheck. Lead join hydrates
    # display names + the normalized payer picklist; check join binds the
    # is_active / remaining-deductible / freshness signals to THIS VOB
    # (not the lead's most recent check, which can be a different policy
    # entirely — see issue analysis on the queue dashboard).
    #
    # The cast on ben_eligibility_checks.id is load-bearing: that table's PK
    # is Postgres UUID type while crm_vob_records.ben_eligibility_check_id is
    # VARCHAR (the models declare both as String(36), but the actual columns
    # diverged at table-creation time — likely because the B.E.N. migration
    # created the PK as UUID for indexing while the FK was added later as
    # plain String). Postgres won't compare uuid = varchar without an
    # explicit cast; SQLite is duck-typed so the test suite never hit this.
    joined = (
        query.outerjoin(CRMLead, CRMLead.id == CRMVOBRecord.lead_id)
        .outerjoin(
            BenEligibilityCheck,
            cast(BenEligibilityCheck.id, String) == CRMVOBRecord.ben_eligibility_check_id,
        )
        .add_entity(CRMLead)
        .add_entity(BenEligibilityCheck)
        .order_by(order)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [_build_queue_item(v, lead, check) for v, lead, check in joined]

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

    # Pull the linked B.E.N. patient/policy/check so the biller's "Patient &
    # Insurance" panel reflects what the Stedi VOB returned. Reps who run a
    # VOB check via the modal write to BenPatient / BenInsurancePolicy /
    # BenEligibilityCheck, NOT to lead.patient_name / insurance_name / etc.
    # Without this fallback the biller saw empty rows and a $700/$6000 default
    # in Benefits Entry even though the VOB came back Active with full data.
    ben_patient = None
    ben_policy = None
    ben_check = None
    if vob.ben_eligibility_check_id:
        ben_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.id == vob.ben_eligibility_check_id
        ).first()
        if ben_check:
            if ben_check.patient_id:
                ben_patient = db.query(BenPatient).filter(BenPatient.id == ben_check.patient_id).first()
            if ben_check.policy_id:
                ben_policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == ben_check.policy_id).first()
    if not ben_patient and lead and lead.ben_patient_id:
        ben_patient = db.query(BenPatient).filter(BenPatient.id == lead.ben_patient_id).first()

    def _ben_name(p):
        if not p:
            return None
        parts = [p.first_name, p.last_name]
        joined = " ".join([x for x in parts if x]).strip()
        return joined or None

    def _subscriber_name(p):
        if not p:
            return None
        parts = [p.subscriber_first_name, p.subscriber_last_name]
        joined = " ".join([x for x in parts if x]).strip()
        return joined or None

    # Build base response via helper
    base = _to_response(vob)
    lead_ctx = None
    if lead:
        lead_ctx = LeadInsuranceContext(
            contact_name=lead.contact_name,
            contact_phone=lead.contact_phone,
            contact_email=lead.contact_email,
            patient_dob=(
                str(lead.patient_dob) if lead.patient_dob
                else (str(ben_patient.date_of_birth) if ben_patient and ben_patient.date_of_birth else None)
            ),
            patient_gender=lead.patient_gender or (ben_patient.gender if ben_patient else None),
            patient_name=lead.patient_name or _ben_name(ben_patient) or lead.contact_name,
            insurance_name=(
                lead.insurance_name
                or lead.ben_payer_name
                or (ben_check.payer_name_from_response if ben_check else None)
                or (ben_policy.payer_name if ben_policy else None)
            ),
            insurance_picklist=lead.insurance_picklist,
            policy_number=lead.policy_number or (ben_policy.member_id if ben_policy else None),
            group_id=(
                lead.group_id
                or (ben_check.group_number_from_response if ben_check else None)
                or (ben_policy.group_number if ben_policy else None)
            ),
            primary_subscriber=(
                lead.primary_subscriber
                or _subscriber_name(ben_policy)
                or (ben_check.subscriber_name if ben_check else None)
            ),
            subscriber_dob=(
                str(lead.subscriber_dob) if lead.subscriber_dob
                else (str(ben_policy.subscriber_dob) if ben_policy and ben_policy.subscriber_dob else None)
            ),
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
    """User-confirmed fields to apply from a parsed VOB PDF.

    ``vob_updates`` / ``lead_updates`` are the typed column writes (filtered
    against ``ALLOWED_VOB_COLS`` / ``ALLOWED_LEAD_COLS``). ``field_map`` and
    ``sections`` are the FULL parser output — they include everything the
    parser found, even fields with no DB column today. We persist them to
    ``parsed_pdf_data`` JSONB so the historical record is complete and the
    drawer can render unmapped fields read-only.
    """
    vob_updates: Dict[str, Any] = {}
    lead_updates: Dict[str, Any] = {}
    save_full_parsed: bool = True
    # Full parser output — passed back from the parse-pdf response. Optional
    # so older clients continue to work; new clients should always forward.
    field_map: Optional[Dict[str, Any]] = None
    sections: Optional[Dict[str, Dict[str, Any]]] = None
    coverage_services: Optional[Dict[str, Dict[str, Any]]] = None
    accreditations: Optional[Dict[str, Any]] = None
    parse_quality: Optional[str] = None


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

    # ── Persist the source PDF to S3 + CRMLeadFile ─────────────────────
    # Reuses the existing VOB file attachment infrastructure (see crm/files.py
    # _vob_file_key + uploaded_vob_file endpoint). Auto-saving on parse means
    # every uploaded VOB PDF is recoverable for audit even if the biller hits
    # Discard rather than Apply — admins frequently need to re-review the
    # source document when a payer disputes a benefit summary weeks later.
    saved_file_id: Optional[str] = None
    try:
        from app.routes.crm.files import _s3_client, _vob_file_key, S3_BUCKET
        from app.models.sqlalchemy_models import CRMLeadFile
        from botocore.exceptions import ClientError

        saved_file_id = str(uuid.uuid4())
        safe_name = file.filename or 'vob.pdf'
        s3_key = _vob_file_key(org_id, lead_id, vob_id, saved_file_id, safe_name)
        _s3_client().put_object(
            Bucket=S3_BUCKET,
            Key=s3_key,
            Body=file_bytes,
            ContentType='application/pdf',
            # SSE-S3 server-side encryption (bucket default may already do this,
            # but make the intent explicit for HIPAA-adjacent PII in VOBs).
            ServerSideEncryption='AES256',
        )
        db.add(CRMLeadFile(
            id=saved_file_id,
            organization_id=org_id,
            lead_id=lead_id,
            vob_record_id=vob_id,
            uploaded_by_user_id=user.id,
            file_name=safe_name,
            file_key=s3_key,
            file_size=len(file_bytes),
            content_type='application/pdf',
            description=f'Parsed VOB PDF — quality={parsed["parse_quality"]}',
        ))
    except (ClientError, Exception) as e:
        # Don't fail the parse if S3 is having a moment — the parser already
        # gave the user a valid response and we shouldn't rollback their work.
        # The audit row below still records that a parse happened; only the
        # PDF copy is missing. Surfaced via log + Sentry capture upstream.
        logger.warning(
            f"VOB PDF parse succeeded but S3 save failed for vob {vob_id}: {e!r}"
        )
        saved_file_id = None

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
            "saved_file_id": saved_file_id,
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
    # Allowlist kept in sync with the columns on CRMVOBRecord that the PDF
    # parser populates (see VOB_COLUMN_MAP in vob_pdf_parser.py). Adding a
    # new parser-driven column requires updating BOTH here and the map.
    ALLOWED_VOB_COLS = {
        # Benefit summary
        'insurance_provider', 'member_id', 'plan_type', 'priority',
        'deductible', 'deductible_met', 'out_of_pocket_max', 'oop_met',
        'coinsurance_percent', 'copay', 'notes',
        # Policy info (migration 193)
        'group_number', 'payer_id', 'funding_type', 'insurance_phone',
        'claims_address', 'effective_date', 'term_date', 'policy_comments',
        # Patient responsibility (migration 193)
        'remaining_deductible', 'remaining_oop', 'total_remaining_pr',
        'pr_comments',
        # Authorization (migration 193)
        'auth_required', 'auth_phone_number', 'authorization_dept',
        'day_limits', 'pre_cert_penalty',
        # Level-of-care coverage (migration 193)
        'coverage_detox', 'coverage_detox_details',
        'coverage_residential', 'coverage_residential_details',
        'coverage_php', 'coverage_php_details',
        'coverage_iop', 'coverage_iop_details',
        'coverage_op', 'coverage_op_details',
        'coverage_comments',
        # Reference / audit (migration 193)
        'insurance_rep', 'reference_number', 'verified_by', 'verified_date_time',
        # Remaining parser fields (migration 195)
        'subscriber_ssn', 'subscriber_relationship', 'subscriber_address',
        'pharmacy_vendor', 'pharmacy_vendor_phone',
        'date_of_last_cob',
        'aob_ptp', 'is_primary_policy', 'cobra', 'plan_through_employer',
        'month_to_month_plan', 'aca_plan', 'vob_complete',
        'ded_applies_to_oop', 'coins_apply_to_oop',
        'ua_covered', 'freestanding_facility_covered',
        'plan_year_calendar_year', 'individual_family_plan',
        'oon_fee_schedule', 'preexisting_exclusions', 'third_party_pricing',
        'dollar_limits', 'ua_limits_restrictions', 'ua_code_80305',
        'state_restrictions',
    }
    # Date columns need ISO-string → date coercion. The parser emits dates
    # as isoformat strings (clean_date) so this layer handles the round-trip.
    _DATE_COLS = {'effective_date', 'term_date', 'date_of_last_cob'}

    applied_vob_cols: list[str] = []
    for col, value in data.vob_updates.items():
        if col in ALLOWED_VOB_COLS and value is not None:
            if col in _DATE_COLS and isinstance(value, str):
                try:
                    value = datetime.fromisoformat(value).date()
                except (ValueError, TypeError):
                    continue  # skip silently — parsed_pdf_data still has it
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

        # Back-compat: pre-migration-193, the parser mapped ``group_number`` to
        # ``lead.group_id``. After 193 it routes to ``vob.group_number``
        # primarily. To preserve the rep's downstream workflow (claim filing
        # reads lead.group_id), managers also get the value mirrored to the
        # lead unless it's already set there. Billers are unaffected — they
        # still can't touch the lead at all.
        vob_group_number = data.vob_updates.get('group_number')
        if vob_group_number and not lead.group_id:
            lead.group_id = vob_group_number
            applied_lead_cols.append('group_id')

    # ── Store full parsed output as JSONB ──────────────────────────────
    # Before this change ``parsed_pdf_data`` only recorded the FILTERED writes
    # (vob_updates_applied / lead_updates_applied), so any extracted field
    # without a target column was silently lost — see the audit on the test
    # PDF where 63 of 80 parsed fields had nowhere to go. Now we also stash
    # the full ``field_map`` and ``sections`` from the parser so a manager
    # can review (or a future migration can backfill) anything the column
    # allowlists currently drop.
    if data.save_full_parsed:
        existing = vob.parsed_pdf_data or {}
        existing.update({
            "vob_updates_applied": data.vob_updates,
            "lead_updates_applied": data.lead_updates,
            "lead_updates_rejected_for_biller": rejected_lead_cols,
            "applied_by_user_id": user.id,
            "applied_at": datetime.utcnow().isoformat(),
        })
        if data.field_map is not None:
            existing["field_map"] = data.field_map
        if data.sections is not None:
            existing["sections"] = data.sections
        if data.coverage_services is not None:
            existing["coverage_services"] = data.coverage_services
        if data.accreditations is not None:
            existing["accreditations"] = data.accreditations
        if data.parse_quality is not None:
            existing["parse_quality"] = data.parse_quality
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


STALE_THRESHOLD_HOURS = 48


def _to_float(x) -> Optional[float]:
    """Decimal/int → float, else None. Handles Numeric columns + JSON floats."""
    if x is None:
        return None
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, (int, float)):
        return float(x)
    return None


def _build_queue_item(
    v: CRMVOBRecord,
    lead: Optional[CRMLead],
    check: Optional[BenEligibilityCheck],
) -> "VOBQueueItem":
    """Build a queue card from the (vob, lead, check) row tuple.

    Resolves the display-priority rules so every consumer sees the same
    numbers regardless of which write path populated the underlying columns:

      * Patient identity: patient_name > subscriber_name > contact_name
      * Payer name: insurance_picklist > ben_payer_name > insurance_provider
      * Deductible/OOP remaining: VOB parsed-PDF remaining > BEN remaining
        > computed (total − met). Total + met also returned so the card can
        render "X of Y left" without another round trip.
      * is_active: bound to this VOB's linked check (NOT the lead's roll-up,
        which reflects the lead's most recent check across all VOBs).
    """
    # ── Identity ────────────────────────────────────────────────────
    patient_name = getattr(lead, "patient_name", None) if lead else None
    contact_name = getattr(lead, "contact_name", None) if lead else None
    subscriber_name = getattr(check, "subscriber_name", None) if check else None
    display_name = patient_name or subscriber_name or contact_name

    # ── Payer name (prefer normalized) ──────────────────────────────
    insurance_picklist = getattr(lead, "insurance_picklist", None) if lead else None
    ben_payer_name = getattr(lead, "ben_payer_name", None) if lead else None
    insurance_display_name = (
        insurance_picklist or ben_payer_name or v.insurance_provider
    )

    # ── Financials (totals from VOB record; met/remaining resolved
    #    across VOB → BEN → computed fallback) ───────────────────────
    ded_total = _to_float(v.deductible)
    ded_met = _to_float(v.deductible_met)
    ded_remaining = _to_float(getattr(v, "remaining_deductible", None))
    if ded_remaining is None and check is not None:
        ded_remaining = _to_float(check.ind_deductible_remaining)
    if ded_remaining is None and ded_total is not None and ded_met is not None:
        ded_remaining = max(0.0, ded_total - ded_met)

    oop_max = _to_float(v.out_of_pocket_max)
    oop_met = _to_float(v.oop_met)
    oop_remaining = _to_float(getattr(v, "remaining_oop", None))
    if oop_remaining is None and check is not None:
        oop_remaining = _to_float(check.ind_oop_remaining)
    if oop_remaining is None and oop_max is not None and oop_met is not None:
        oop_remaining = max(0.0, oop_max - oop_met)

    # ── Coverage signal (this VOB's check, not the lead's flag) ─────
    if check is not None:
        is_active = check.is_active
        matched_plan_status = check.matched_plan_status
        ben_check_at = check.response_received_at
    else:
        is_active = None
        matched_plan_status = None
        ben_check_at = None

    # ── Data source ──────────────────────────────────────────────────
    if v.ben_eligibility_check_id:
        data_source = "ben"
    elif v.parsed_pdf_data:
        data_source = "pdf"
    else:
        data_source = "manual"

    return VOBQueueItem(
        id=v.id,
        lead_id=v.lead_id,
        ben_eligibility_check_id=v.ben_eligibility_check_id,
        lead_name=contact_name,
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
        deductible=ded_total,
        out_of_pocket_max=oop_max,
        is_active=is_active,
        created_at=v.created_at,
        updated_at=v.updated_at,
        # Resolved display fields
        display_name=display_name,
        patient_name=patient_name,
        subscriber_name=subscriber_name,
        insurance_display_name=insurance_display_name,
        deductible_met=ded_met,
        deductible_remaining=ded_remaining,
        oop_met=oop_met,
        oop_remaining=oop_remaining,
        ben_check_at=ben_check_at,
        data_source=data_source,
        matched_plan_status=matched_plan_status,
    )


def _compute_vob_metrics(
    db: Session,
    org_id: str,
    biller_user_id: Optional[int] = None,
) -> VOBQueueMetrics:
    """Compute VOB queue metrics in a small fixed set of aggregation queries.

    When biller_user_id is set, restrict the aggregation to VOBs assigned to
    that biller or unassigned — so a biller's dashboard counts mirror what
    they can see in the queue list.
    """
    from datetime import timedelta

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

    # Count by file_priority (urgent/high/medium/low) — feeds priority filter chips
    priority_rows = (
        base.with_entities(CRMVOBRecord.file_priority, func.count())
        .filter(CRMVOBRecord.file_priority.isnot(None))
        .group_by(CRMVOBRecord.file_priority)
        .all()
    )
    by_priority = {row[0]: row[1] for row in priority_rows if row[0]}

    # Stale count: open VOBs (sent/in_progress) that were pulled > 48h ago.
    # Frontend uses this as a "needs attention" banner; per-card highlighting
    # uses the same threshold via pulled_at comparison.
    stale_threshold = datetime.utcnow() - timedelta(hours=STALE_THRESHOLD_HOURS)
    stale_count = (
        base.filter(
            CRMVOBRecord.status.in_(['sent', 'in_progress']),
            CRMVOBRecord.pulled_at.isnot(None),
            CRMVOBRecord.pulled_at < stale_threshold,
        ).count()
    )

    # Avg completion time (pulled_at → approved_at for approved VOBs).
    # Push to SQL: one aggregation row instead of loading every approved VOB
    # into memory. EXTRACT(EPOCH ...) is Postgres syntax; if the test DB
    # (SQLite) raises, fall back to None — tests don't assert on this field.
    avg_hours = None
    try:
        avg_seconds = (
            base.with_entities(
                func.avg(
                    func.extract('epoch', CRMVOBRecord.approved_at - CRMVOBRecord.pulled_at)
                )
            )
            .filter(
                CRMVOBRecord.status.in_(["approved", "approved_with_funds"]),
                CRMVOBRecord.pulled_at.isnot(None),
                CRMVOBRecord.approved_at.isnot(None),
                CRMVOBRecord.approved_at >= CRMVOBRecord.pulled_at,
            )
            .scalar()
        )
        if avg_seconds is not None:
            avg_hours = round(float(avg_seconds) / 3600.0, 1)
    except Exception as e:
        logger.warning(f"VOB avg completion calc failed: {e}")

    return VOBQueueMetrics(
        total=total,
        by_status=by_status,
        by_facility=by_facility,
        by_priority=by_priority,
        stale_count=stale_count,
        avg_completion_hours=avg_hours,
    )
