"""
CRM Pre-Screen Records API — structured clinical pre-screen forms.

Workflow:
  draft → submitted → in_review → cleared | rejected

Endpoints:
  GET    /leads/{lead_id}/pre-screens          — list
  POST   /leads/{lead_id}/pre-screens          — create
  PATCH  /leads/{lead_id}/pre-screens/{id}     — update fields
  POST   /leads/{lead_id}/pre-screens/{id}/send-to-clinical  — assign + notify clinical
  POST   /leads/{lead_id}/pre-screens/{id}/clear              — mark cleared + notify closer
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403, is_admin_user
from app.db.session import get_db
from app.models.sqlalchemy_models import CRMPreScreenRecord, CRMEnhancement as CRMLead, CRMLeadNote as CRMNote, User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE


router = APIRouter(tags=["CRM - Pre-Screen"])


# =============================================================================
# ALL CLINICAL FIELD NAMES (used by create, update, and response helpers)
# =============================================================================

CLINICAL_FIELDS = [
    # Original 7
    'substance_history', 'mental_health_history', 'current_medications',
    'medical_conditions', 'prior_treatment', 'suicide_risk_level', 'clinical_notes',
    # Section 1: Identity
    'pre_screen_name', 'first_name_last_initial', 'age', 'bmi',
    'ps_insurance_provider', 'created_date_custom',
    # Section 2: Consequences
    'consequences_contributing_factors',
    # Section 3: Alcohol
    'alcohol_use', 'alcohol_last_use', 'alcohol_amount',
    'alcohol_frequency', 'alcohol_length_of_use',
    # Section 4: Substances
    'substance_1_name', 'substance_1_dolu', 'substance_1_amount',
    'substance_1_frequency', 'substance_1_length_of_use',
    'substance_2_name', 'substance_2_dolu', 'substance_2_amount',
    'substance_2_frequency', 'substance_2_length_of_use',
    'substance_3_name', 'substance_3_dolu', 'substance_3_amount',
    'substance_3_frequency', 'substance_3_length_of_use',
    'other_substances',
    # Section 5: Overdose / Withdrawal
    'ever_overdosed', 'seizures_blackouts_dts', 'current_past_withdrawal',
    'other_addictions', 'withdrawal_symptoms_checklist',
    # Section 6: Treatment History
    'been_to_treatment', 'treatment_times', 'last_3_treatment_centers',
    'loc_length_of_stay', 'twelve_step_involvement', 'longest_sobriety',
    # Section 7: Mental Health
    'mh_conditions_checklist',
    # Section 8: Risk Assessment
    'suicide_risk_assessment', 'helplessness_hopelessness', 'abuse_history',
    'paranoia_hallucinations', 'traumatic_events', 'self_harm_history',
    'eating_disorder', 'sex_offender_registry', 'fire_history',
    # Section 9: ADLs / Social
    'adl_impact', 'marital_problems', 'currently_employed',
    'occupation_jeopardy', 'short_term_disability_fmla', 'living_situation',
    'children', 'family_support', 'family_addiction_mh_history',
    # Section 10: Legal
    'legal_history', 'pending_court_cases',
    # Section 11: Pregnancy / Hospitalization
    'is_pregnant', 'recent_hospitalizations', 'nicotine_use', 'when_why_hospitalized',
    # Section 12: Physical
    'pt_height', 'pt_weight', 'physical_conditions_checklist',
    'physical_other_details', 'prescription_medications_detail',
    'known_allergies', 'prescribed_medication_history',
    'dietary_restrictions', 'willing_to_change_medications',
    # Section 13: Completion / Approval
    'pre_screen_complete', 'ps_program', 'ps_approval_status',
    'clinical_info_needed', 'pa_reviewed_by_name', 'medical_info_needed',
]


# =============================================================================
# SCHEMAS
# =============================================================================

class PreScreenCreate(BaseModel):
    # Original 7
    substance_history: Optional[str] = None
    mental_health_history: Optional[str] = None
    current_medications: Optional[str] = None
    medical_conditions: Optional[str] = None
    prior_treatment: Optional[str] = None
    suicide_risk_level: Optional[str] = None
    clinical_notes: Optional[str] = None
    # Section 1: Identity
    pre_screen_name: Optional[str] = None
    first_name_last_initial: Optional[str] = None
    age: Optional[int] = None
    bmi: Optional[float] = None
    ps_insurance_provider: Optional[str] = None
    created_date_custom: Optional[datetime] = None
    # Section 2: Consequences
    consequences_contributing_factors: Optional[str] = None
    # Section 3: Alcohol
    alcohol_use: Optional[bool] = None
    alcohol_last_use: Optional[str] = None
    alcohol_amount: Optional[str] = None
    alcohol_frequency: Optional[str] = None
    alcohol_length_of_use: Optional[str] = None
    # Section 4: Substances
    substance_1_name: Optional[str] = None
    substance_1_dolu: Optional[str] = None
    substance_1_amount: Optional[str] = None
    substance_1_frequency: Optional[str] = None
    substance_1_length_of_use: Optional[str] = None
    substance_2_name: Optional[str] = None
    substance_2_dolu: Optional[str] = None
    substance_2_amount: Optional[str] = None
    substance_2_frequency: Optional[str] = None
    substance_2_length_of_use: Optional[str] = None
    substance_3_name: Optional[str] = None
    substance_3_dolu: Optional[str] = None
    substance_3_amount: Optional[str] = None
    substance_3_frequency: Optional[str] = None
    substance_3_length_of_use: Optional[str] = None
    other_substances: Optional[str] = None
    # Section 5: Overdose / Withdrawal
    ever_overdosed: Optional[str] = None
    seizures_blackouts_dts: Optional[str] = None
    current_past_withdrawal: Optional[str] = None
    other_addictions: Optional[str] = None
    withdrawal_symptoms_checklist: Optional[Dict[str, bool]] = None
    # Section 6: Treatment History
    been_to_treatment: Optional[str] = None
    treatment_times: Optional[int] = None
    last_3_treatment_centers: Optional[str] = None
    loc_length_of_stay: Optional[str] = None
    twelve_step_involvement: Optional[str] = None
    longest_sobriety: Optional[str] = None
    # Section 7: Mental Health
    mh_conditions_checklist: Optional[Dict[str, bool]] = None
    # Section 8: Risk Assessment
    suicide_risk_assessment: Optional[str] = None
    helplessness_hopelessness: Optional[str] = None
    abuse_history: Optional[str] = None
    paranoia_hallucinations: Optional[str] = None
    traumatic_events: Optional[str] = None
    self_harm_history: Optional[str] = None
    eating_disorder: Optional[str] = None
    sex_offender_registry: Optional[str] = None
    fire_history: Optional[str] = None
    # Section 9: ADLs / Social
    adl_impact: Optional[str] = None
    marital_problems: Optional[str] = None
    currently_employed: Optional[str] = None
    occupation_jeopardy: Optional[str] = None
    short_term_disability_fmla: Optional[str] = None
    living_situation: Optional[str] = None
    children: Optional[str] = None
    family_support: Optional[str] = None
    family_addiction_mh_history: Optional[str] = None
    # Section 10: Legal
    legal_history: Optional[str] = None
    pending_court_cases: Optional[str] = None
    # Section 11: Pregnancy / Hospitalization
    is_pregnant: Optional[str] = None
    recent_hospitalizations: Optional[str] = None
    nicotine_use: Optional[str] = None
    when_why_hospitalized: Optional[str] = None
    # Section 12: Physical
    pt_height: Optional[str] = None
    pt_weight: Optional[str] = None
    physical_conditions_checklist: Optional[Dict[str, bool]] = None
    physical_other_details: Optional[str] = None
    prescription_medications_detail: Optional[str] = None
    known_allergies: Optional[str] = None
    prescribed_medication_history: Optional[str] = None
    dietary_restrictions: Optional[str] = None
    willing_to_change_medications: Optional[str] = None
    # Section 13: Completion / Approval
    pre_screen_complete: Optional[bool] = None
    ps_program: Optional[str] = None
    ps_approval_status: Optional[str] = None
    clinical_info_needed: Optional[str] = None
    pa_reviewed_by_name: Optional[str] = None
    medical_info_needed: Optional[str] = None


class PreScreenUpdate(PreScreenCreate):
    status: Optional[str] = None


class SendToClinicalRequest(BaseModel):
    # Optional now: admins ARE the clinical reviewers, so the UI sends an empty
    # body. The field is preserved (a) for callers that still want to designate
    # a primary reviewer for task assignment, and (b) so legacy clients keep
    # working.
    assigned_clinical_user_id: Optional[int] = None


class PreScreenResponse(BaseModel):
    id: str
    organization_id: str
    lead_id: int
    submitted_by_user_id: Optional[int] = None
    submitted_by_name: Optional[str] = None
    assigned_clinical_user_id: Optional[int] = None
    assigned_clinical_name: Optional[str] = None
    status: str
    # Original 7
    substance_history: Optional[str] = None
    mental_health_history: Optional[str] = None
    current_medications: Optional[str] = None
    medical_conditions: Optional[str] = None
    prior_treatment: Optional[str] = None
    suicide_risk_level: Optional[str] = None
    clinical_notes: Optional[str] = None
    # Section 1: Identity
    pre_screen_name: Optional[str] = None
    first_name_last_initial: Optional[str] = None
    age: Optional[int] = None
    bmi: Optional[float] = None
    ps_insurance_provider: Optional[str] = None
    created_date_custom: Optional[datetime] = None
    # Section 2: Consequences
    consequences_contributing_factors: Optional[str] = None
    # Section 3: Alcohol
    alcohol_use: Optional[bool] = None
    alcohol_last_use: Optional[str] = None
    alcohol_amount: Optional[str] = None
    alcohol_frequency: Optional[str] = None
    alcohol_length_of_use: Optional[str] = None
    # Section 4: Substances
    substance_1_name: Optional[str] = None
    substance_1_dolu: Optional[str] = None
    substance_1_amount: Optional[str] = None
    substance_1_frequency: Optional[str] = None
    substance_1_length_of_use: Optional[str] = None
    substance_2_name: Optional[str] = None
    substance_2_dolu: Optional[str] = None
    substance_2_amount: Optional[str] = None
    substance_2_frequency: Optional[str] = None
    substance_2_length_of_use: Optional[str] = None
    substance_3_name: Optional[str] = None
    substance_3_dolu: Optional[str] = None
    substance_3_amount: Optional[str] = None
    substance_3_frequency: Optional[str] = None
    substance_3_length_of_use: Optional[str] = None
    other_substances: Optional[str] = None
    # Section 5: Overdose / Withdrawal
    ever_overdosed: Optional[str] = None
    seizures_blackouts_dts: Optional[str] = None
    current_past_withdrawal: Optional[str] = None
    other_addictions: Optional[str] = None
    withdrawal_symptoms_checklist: Optional[Dict[str, bool]] = None
    # Section 6: Treatment History
    been_to_treatment: Optional[str] = None
    treatment_times: Optional[int] = None
    last_3_treatment_centers: Optional[str] = None
    loc_length_of_stay: Optional[str] = None
    twelve_step_involvement: Optional[str] = None
    longest_sobriety: Optional[str] = None
    # Section 7: Mental Health
    mh_conditions_checklist: Optional[Dict[str, bool]] = None
    # Section 8: Risk Assessment
    suicide_risk_assessment: Optional[str] = None
    helplessness_hopelessness: Optional[str] = None
    abuse_history: Optional[str] = None
    paranoia_hallucinations: Optional[str] = None
    traumatic_events: Optional[str] = None
    self_harm_history: Optional[str] = None
    eating_disorder: Optional[str] = None
    sex_offender_registry: Optional[str] = None
    fire_history: Optional[str] = None
    # Section 9: ADLs / Social
    adl_impact: Optional[str] = None
    marital_problems: Optional[str] = None
    currently_employed: Optional[str] = None
    occupation_jeopardy: Optional[str] = None
    short_term_disability_fmla: Optional[str] = None
    living_situation: Optional[str] = None
    children: Optional[str] = None
    family_support: Optional[str] = None
    family_addiction_mh_history: Optional[str] = None
    # Section 10: Legal
    legal_history: Optional[str] = None
    pending_court_cases: Optional[str] = None
    # Section 11: Pregnancy / Hospitalization
    is_pregnant: Optional[str] = None
    recent_hospitalizations: Optional[str] = None
    nicotine_use: Optional[str] = None
    when_why_hospitalized: Optional[str] = None
    # Section 12: Physical
    pt_height: Optional[str] = None
    pt_weight: Optional[str] = None
    physical_conditions_checklist: Optional[Dict[str, bool]] = None
    physical_other_details: Optional[str] = None
    prescription_medications_detail: Optional[str] = None
    known_allergies: Optional[str] = None
    prescribed_medication_history: Optional[str] = None
    dietary_restrictions: Optional[str] = None
    willing_to_change_medications: Optional[str] = None
    # Section 13: Completion / Approval
    pre_screen_complete: Optional[bool] = None
    ps_program: Optional[str] = None
    ps_approval_status: Optional[str] = None
    clinical_info_needed: Optional[str] = None
    pa_reviewed_by_name: Optional[str] = None
    medical_info_needed: Optional[str] = None
    # Clearance / workflow
    cleared_at: Optional[datetime] = None
    cleared_by_user_id: Optional[int] = None
    cleared_by_name: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# =============================================================================
# HELPERS
# =============================================================================

VALID_STATUSES = {'draft', 'submitted', 'in_review', 'cleared', 'rejected'}
VALID_RISK_LEVELS = {'none', 'low', 'moderate', 'high'}


def _resolve_name(db: Session, user_id: Optional[int]) -> Optional[str]:
    if not user_id:
        return None
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        return None
    return f"{u.first_name or ''} {u.last_name or ''}".strip() or u.email


def _get_prescreen_or_404(
    db: Session, prescreen_id: str, lead_id: int, org_id: Optional[str],
) -> CRMPreScreenRecord:
    ps = db.query(CRMPreScreenRecord).filter(
        CRMPreScreenRecord.id == prescreen_id,
        CRMPreScreenRecord.lead_id == lead_id,
    ).first()
    if not ps:
        raise HTTPException(status_code=404, detail="Pre-screen record not found")
    if org_id and ps.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return ps


def _build_response(ps: CRMPreScreenRecord, user_map: dict) -> PreScreenResponse:
    """Build response dynamically from all clinical fields + user name map."""
    data: Dict[str, Any] = {
        'id': ps.id,
        'organization_id': ps.organization_id,
        'lead_id': ps.lead_id,
        'submitted_by_user_id': ps.submitted_by_user_id,
        'submitted_by_name': user_map.get(ps.submitted_by_user_id),
        'assigned_clinical_user_id': ps.assigned_clinical_user_id,
        'assigned_clinical_name': user_map.get(ps.assigned_clinical_user_id),
        'status': ps.status,
        'cleared_at': ps.cleared_at,
        'cleared_by_user_id': ps.cleared_by_user_id,
        'cleared_by_name': user_map.get(ps.cleared_by_user_id),
        'created_at': ps.created_at,
        'updated_at': ps.updated_at,
    }
    for field in CLINICAL_FIELDS:
        data[field] = getattr(ps, field, None)
    return PreScreenResponse(**data)


def _build_user_map(app_db: Session, records) -> dict:
    """Batch-load user names from a list of pre-screen records."""
    user_ids = set()
    for r in records:
        for uid in (r.submitted_by_user_id, r.assigned_clinical_user_id, r.cleared_by_user_id):
            if uid:
                user_ids.add(uid)
    user_map = {}
    if user_ids:
        users = app_db.query(User).filter(User.id.in_(user_ids)).all()
        for u in users:
            user_map[u.id] = f"{u.first_name or ''} {u.last_name or ''}".strip() or u.email
    return user_map


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/pre-screens", response_model=List[PreScreenResponse])
async def list_pre_screens(
    request: Request,
    lead_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """List all pre-screen records for a lead."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    records = db.query(CRMPreScreenRecord).filter(
        CRMPreScreenRecord.lead_id == lead_id,
        CRMPreScreenRecord.organization_id == lead.organization_id,
    ).order_by(CRMPreScreenRecord.created_at.desc()).all()

    user_map = _build_user_map(app_db, records)
    return [_build_response(r, user_map) for r in records]


@router.post("/leads/{lead_id}/pre-screens", response_model=PreScreenResponse, status_code=201)
async def create_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    data: PreScreenCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """Create a new pre-screen record for a lead (starts as draft)."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    if data.suicide_risk_level and data.suicide_risk_level not in VALID_RISK_LEVELS:
        raise HTTPException(status_code=422, detail=f"Invalid suicide_risk_level. Must be one of: {', '.join(VALID_RISK_LEVELS)}")

    kwargs: Dict[str, Any] = {
        'id': str(uuid.uuid4()),
        'organization_id': lead.organization_id,
        'lead_id': lead_id,
        'submitted_by_user_id': user.id if user else None,
        'status': 'draft',
    }
    for field in CLINICAL_FIELDS:
        value = getattr(data, field, None)
        if value is not None:
            kwargs[field] = value

    ps = CRMPreScreenRecord(**kwargs)
    db.add(ps)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request))

    db.commit()
    db.refresh(ps)
    user_map = _build_user_map(app_db, [ps])
    return _build_response(ps, user_map)


@router.patch("/leads/{lead_id}/pre-screens/{prescreen_id}", response_model=PreScreenResponse)
async def update_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    data: PreScreenUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """Update a pre-screen record. Status transitions are validated."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    ps = _get_prescreen_or_404(db, prescreen_id, lead_id, org_id)

    if ps.status in ('cleared', 'rejected'):
        raise HTTPException(status_code=400, detail="Cannot edit a finalized pre-screen")

    if data.status and data.status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status. Must be one of: {', '.join(VALID_STATUSES)}")

    if data.suicide_risk_level and data.suicide_risk_level not in VALID_RISK_LEVELS:
        raise HTTPException(status_code=422, detail=f"Invalid suicide_risk_level. Must be one of: {', '.join(VALID_RISK_LEVELS)}")

    old_status = ps.status
    for field in CLINICAL_FIELDS + ['status']:
        value = getattr(data, field, None)
        if value is not None:
            setattr(ps, field, value)

    ps.updated_at = datetime.utcnow()

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request))

    # Notify managers when pre-screen is submitted (needs review/approval)
    new_status = ps.status
    if new_status == 'submitted' and old_status != 'submitted' and org_id:
        try:
            from app.services.crm_notification_service import notify_managers
            lead_name = lead.contact_name or lead.patient_name or f"Prospect #{lead_id}"
            notify_managers(
                db, org_id, "clinical_review",
                title=f"Pre-Screen Submitted: {lead_name}",
                message=f"Pre-screen for {lead_name} has been submitted and needs review",
                extra_data={"lead_id": lead_id, "prescreen_id": ps.id},
            )
        except Exception as e:
            logger.warning(f"Pre-screen submitted notification failed: {e}")

    # Notify assigned rep when pre-screen is rejected by clinical
    if new_status == 'rejected' and old_status != 'rejected' and org_id:
        try:
            from app.services.crm_notification_service import notify_crm_event
            lead_name = lead.contact_name or lead.patient_name or f"Prospect #{lead_id}"
            target_user = lead.assigned_to_user_id
            if target_user:
                notify_crm_event(
                    db, org_id, "clinical_cleared", target_user,
                    title=f"Pre-Screen Rejected: {lead_name}",
                    message=f"Clinical rejected pre-screen for {lead_name}",
                    extra_data={"lead_id": lead_id, "prescreen_id": ps.id, "status": "rejected"},
                )
        except Exception as e:
            logger.warning(f"Pre-screen rejected notification failed: {e}")

    db.commit()
    db.refresh(ps)
    user_map = _build_user_map(app_db, [ps])
    return _build_response(ps, user_map)


@router.post("/leads/{lead_id}/pre-screens/{prescreen_id}/send-to-clinical", response_model=PreScreenResponse)
async def send_to_clinical(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    data: SendToClinicalRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """
    Assign a pre-screen to a clinical reviewer.
    Sets status to in_review, creates a high-priority task, fires clinical_review notification.
    """
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    ps = _get_prescreen_or_404(db, prescreen_id, lead_id, org_id)

    if ps.status in ('cleared', 'rejected'):
        raise HTTPException(status_code=400, detail="Cannot send a finalized pre-screen to clinical")

    # Only record the picked reviewer if one was provided (legacy callers).
    # New UX: admins are notified via notify_managers; no individual assignment.
    if data.assigned_clinical_user_id:
        ps.assigned_clinical_user_id = data.assigned_clinical_user_id
    ps.status = 'in_review'
    ps.updated_at = datetime.utcnow()

    # Create high-priority task for the clinical reviewer — only if a specific
    # reviewer was assigned. When admins are the reviewers, the email + in-app
    # notification is the handoff (no task queue noise for every admin).
    if data.assigned_clinical_user_id:
        try:
            from app.models.sqlalchemy_models import Task
            lead_name = lead.contact_name or lead.patient_name or f"Lead #{lead.id}"
            task = Task(
                organization_id=lead.organization_id,
                lead_id=lead_id,
                user_id=user.id if user else None,
                task_text=f"Clinical review pre-screen for {lead_name}",
                status='active',
                priority='high',
                assignee_id=data.assigned_clinical_user_id,
                source='automation',
            )
            db.add(task)
        except Exception as e:
            logger.warning(f"Failed to create clinical task: {e}")

    # System note
    note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=f"Pre-screen sent to clinical for review",
        note_type='system',
    )
    db.add(note)

    # Notification — admins ARE the clinical reviewers per product spec.
    # All org admins/owners receive the clinical_review email (force_email so
    # they're alerted regardless of their per-user pref). The user picked in
    # the "Send to Clinical" dropdown still gets the high-priority task above
    # for queue tracking; if they're not also an admin, send them a personal
    # notification too so they know to action it.
    try:
        from app.services.crm_notification_service import notify_crm_event, notify_managers
        from app.models.sqlalchemy_models import OrganizationMember
        lead_name_for_notify = lead.contact_name or f'Lead #{lead.id}'
        notify_title = "Clinical Review Requested"
        notify_message = f"Pre-screen for {lead_name_for_notify} needs clinical review"
        notify_extra = {"lead_id": lead_id, "prescreen_id": ps.id}

        notify_managers(
            db, org_id, "clinical_review",
            title=notify_title,
            message=notify_message,
            extra_data=notify_extra,
            force_email=True,
        )

        if data.assigned_clinical_user_id:
            manager_ids = {
                row.user_id
                for row in db.query(OrganizationMember.user_id).filter(
                    OrganizationMember.organization_id == org_id,
                    OrganizationMember.status == "active",
                    OrganizationMember.role.in_(["admin", "owner"]),
                ).all()
            }
            if data.assigned_clinical_user_id not in manager_ids:
                notify_crm_event(
                    db, org_id, "clinical_review", data.assigned_clinical_user_id,
                    title=notify_title,
                    message=notify_message,
                    extra_data=notify_extra,
                )
    except Exception as e:
        logger.warning(f"Clinical review notification failed: {e}")

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request),
              changes={"status": "in_review", "assigned_clinical_user_id": data.assigned_clinical_user_id})

    db.commit()
    db.refresh(ps)
    user_map = _build_user_map(app_db, [ps])
    return _build_response(ps, user_map)


@router.post("/leads/{lead_id}/pre-screens/{prescreen_id}/clear", response_model=PreScreenResponse)
async def clear_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """
    Clinical marks pre-screen as cleared.
    Updates assessment_status on the lead, fires clinical_cleared notification to assigned user.

    Per product spec: only org admins/owners (and platform staff) may clear
    pre-screens — admins ARE the clinical approvers in this org model.
    """
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    if not is_admin_user(user, app_db):
        raise HTTPException(
            status_code=403,
            detail="Only admin or owner users can clear pre-screens",
        )

    ps = _get_prescreen_or_404(db, prescreen_id, lead_id, org_id)

    if ps.status == 'cleared':
        raise HTTPException(status_code=400, detail="Pre-screen is already cleared")
    if ps.status not in ('in_review', 'submitted'):
        raise HTTPException(status_code=400, detail=f"Can only clear pre-screens in review or submitted status (current: {ps.status})")

    ps.status = 'cleared'
    ps.cleared_at = datetime.utcnow()
    ps.cleared_by_user_id = user.id if user else None
    ps.updated_at = datetime.utcnow()

    # Update lead assessment_status
    lead.assessment_status = 'completed'

    # System note
    note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=f"Pre-screen cleared by clinical",
        note_type='system',
    )
    db.add(note)

    # Notify admins (force_email so they always see the approval) and the
    # closer / assigned user (so the rep working the lead can act on it).
    # Dedup so an admin who's also the assigned rep doesn't get two copies.
    try:
        from app.services.crm_notification_service import notify_crm_event, notify_managers
        from app.models.sqlalchemy_models import OrganizationMember as _OM
        lead_name_clr = lead.contact_name or f"Lead #{lead.id}"
        clr_title = "Pre-Screen Cleared"
        clr_message = f"Clinical cleared pre-screen for {lead_name_clr}"
        clr_extra = {"lead_id": lead_id, "prescreen_id": ps.id}

        notify_managers(
            db, org_id, "clinical_cleared",
            title=clr_title,
            message=clr_message,
            extra_data=clr_extra,
            force_email=True,
        )

        target_user = lead.assigned_to_user_id or lead.closer_user_id
        if target_user:
            manager_ids = {
                row.user_id
                for row in db.query(_OM.user_id).filter(
                    _OM.organization_id == org_id,
                    _OM.status == "active",
                    _OM.role.in_(["admin", "owner"]),
                ).all()
            }
            if target_user not in manager_ids:
                notify_crm_event(
                    db, org_id, "clinical_cleared", target_user,
                    title=clr_title,
                    message=clr_message,
                    extra_data=clr_extra,
                )
    except Exception as e:
        logger.warning(f"Clinical cleared notification failed: {e}")

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request),
              changes={"status": "cleared"})

    db.commit()
    db.refresh(ps)
    user_map = _build_user_map(app_db, [ps])
    return _build_response(ps, user_map)
