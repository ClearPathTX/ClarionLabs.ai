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
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.sqlalchemy_models import CRMPreScreenRecord, CRMEnhancement as CRMLead, CRMLeadNote as CRMNote, User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE


router = APIRouter(tags=["CRM - Pre-Screen"])


# =============================================================================
# SCHEMAS
# =============================================================================

class PreScreenCreate(BaseModel):
    substance_history: Optional[str] = None
    mental_health_history: Optional[str] = None
    current_medications: Optional[str] = None
    medical_conditions: Optional[str] = None
    prior_treatment: Optional[str] = None
    suicide_risk_level: Optional[str] = None  # none, low, moderate, high
    clinical_notes: Optional[str] = None


class PreScreenUpdate(BaseModel):
    substance_history: Optional[str] = None
    mental_health_history: Optional[str] = None
    current_medications: Optional[str] = None
    medical_conditions: Optional[str] = None
    prior_treatment: Optional[str] = None
    suicide_risk_level: Optional[str] = None
    clinical_notes: Optional[str] = None
    status: Optional[str] = None


class SendToClinicalRequest(BaseModel):
    assigned_clinical_user_id: int


class PreScreenResponse(BaseModel):
    id: str
    organization_id: str
    lead_id: int
    submitted_by_user_id: Optional[int] = None
    submitted_by_name: Optional[str] = None
    assigned_clinical_user_id: Optional[int] = None
    assigned_clinical_name: Optional[str] = None
    status: str
    substance_history: Optional[str] = None
    mental_health_history: Optional[str] = None
    current_medications: Optional[str] = None
    medical_conditions: Optional[str] = None
    prior_treatment: Optional[str] = None
    suicide_risk_level: Optional[str] = None
    clinical_notes: Optional[str] = None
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


def _to_response_fast(ps: CRMPreScreenRecord, user_map: dict) -> PreScreenResponse:
    """Build response using a pre-loaded user name map (avoids N+1)."""
    return PreScreenResponse(
        id=ps.id,
        organization_id=ps.organization_id,
        lead_id=ps.lead_id,
        submitted_by_user_id=ps.submitted_by_user_id,
        submitted_by_name=user_map.get(ps.submitted_by_user_id),
        assigned_clinical_user_id=ps.assigned_clinical_user_id,
        assigned_clinical_name=user_map.get(ps.assigned_clinical_user_id),
        status=ps.status,
        substance_history=ps.substance_history,
        mental_health_history=ps.mental_health_history,
        current_medications=ps.current_medications,
        medical_conditions=ps.medical_conditions,
        prior_treatment=ps.prior_treatment,
        suicide_risk_level=ps.suicide_risk_level,
        clinical_notes=ps.clinical_notes,
        cleared_at=ps.cleared_at,
        cleared_by_user_id=ps.cleared_by_user_id,
        cleared_by_name=user_map.get(ps.cleared_by_user_id),
        created_at=ps.created_at,
        updated_at=ps.updated_at,
    )


def _to_response(ps: CRMPreScreenRecord, app_db: Session) -> PreScreenResponse:
    return PreScreenResponse(
        id=ps.id,
        organization_id=ps.organization_id,
        lead_id=ps.lead_id,
        submitted_by_user_id=ps.submitted_by_user_id,
        submitted_by_name=_resolve_name(app_db, ps.submitted_by_user_id),
        assigned_clinical_user_id=ps.assigned_clinical_user_id,
        assigned_clinical_name=_resolve_name(app_db, ps.assigned_clinical_user_id),
        status=ps.status,
        substance_history=ps.substance_history,
        mental_health_history=ps.mental_health_history,
        current_medications=ps.current_medications,
        medical_conditions=ps.medical_conditions,
        prior_treatment=ps.prior_treatment,
        suicide_risk_level=ps.suicide_risk_level,
        clinical_notes=ps.clinical_notes,
        cleared_at=ps.cleared_at,
        cleared_by_user_id=ps.cleared_by_user_id,
        cleared_by_name=_resolve_name(app_db, ps.cleared_by_user_id),
        created_at=ps.created_at,
        updated_at=ps.updated_at,
    )


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/pre-screens", response_model=List[PreScreenResponse])
async def list_pre_screens(
    request: Request,
    lead_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user=Depends(get_user_or_api_key),
):
    """List all pre-screen records for a lead."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    records = db.query(CRMPreScreenRecord).filter(
        CRMPreScreenRecord.lead_id == lead_id,
        CRMPreScreenRecord.organization_id == lead.organization_id,
    ).order_by(CRMPreScreenRecord.created_at.desc()).all()

    # Batch-load user names to avoid N+1 queries (3 user FKs per record)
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

    return [_to_response_fast(r, user_map) for r in records]


@router.post("/leads/{lead_id}/pre-screens", response_model=PreScreenResponse, status_code=201)
async def create_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    data: PreScreenCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user=Depends(get_user_or_api_key),
):
    """Create a new pre-screen record for a lead (starts as draft)."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)

    if data.suicide_risk_level and data.suicide_risk_level not in VALID_RISK_LEVELS:
        raise HTTPException(status_code=422, detail=f"Invalid suicide_risk_level. Must be one of: {', '.join(VALID_RISK_LEVELS)}")

    ps = CRMPreScreenRecord(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        submitted_by_user_id=user.id if user else None,
        status='draft',
        substance_history=data.substance_history,
        mental_health_history=data.mental_health_history,
        current_medications=data.current_medications,
        medical_conditions=data.medical_conditions,
        prior_treatment=data.prior_treatment,
        suicide_risk_level=data.suicide_risk_level,
        clinical_notes=data.clinical_notes,
    )
    db.add(ps)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request))

    db.commit()
    db.refresh(ps)
    return _to_response(ps, app_db)


@router.patch("/leads/{lead_id}/pre-screens/{prescreen_id}", response_model=PreScreenResponse)
async def update_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    data: PreScreenUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user=Depends(get_user_or_api_key),
):
    """Update a pre-screen record. Status transitions are validated."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)
    ps = _get_prescreen_or_404(db, prescreen_id, lead_id, org_id)

    if ps.status in ('cleared', 'rejected'):
        raise HTTPException(status_code=400, detail="Cannot edit a finalized pre-screen")

    if data.status and data.status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status. Must be one of: {', '.join(VALID_STATUSES)}")

    if data.suicide_risk_level and data.suicide_risk_level not in VALID_RISK_LEVELS:
        raise HTTPException(status_code=422, detail=f"Invalid suicide_risk_level. Must be one of: {', '.join(VALID_RISK_LEVELS)}")

    for field in ('substance_history', 'mental_health_history', 'current_medications',
                  'medical_conditions', 'prior_treatment', 'suicide_risk_level',
                  'clinical_notes', 'status'):
        value = getattr(data, field)
        if value is not None:
            setattr(ps, field, value)

    ps.updated_at = datetime.utcnow()

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request))

    db.commit()
    db.refresh(ps)
    return _to_response(ps, app_db)


@router.post("/leads/{lead_id}/pre-screens/{prescreen_id}/send-to-clinical", response_model=PreScreenResponse)
async def send_to_clinical(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    data: SendToClinicalRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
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

    ps.assigned_clinical_user_id = data.assigned_clinical_user_id
    ps.status = 'in_review'
    ps.updated_at = datetime.utcnow()

    # Create high-priority task for the clinical reviewer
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

    # Notification
    try:
        from app.services.crm_notification_service import notify_crm_event
        notify_crm_event(
            db, org_id, "clinical_review", data.assigned_clinical_user_id,
            title="Clinical Review Requested",
            message=f"Pre-screen for {lead.contact_name or f'Lead #{lead.id}'} needs clinical review",
            extra_data={"lead_id": lead_id, "prescreen_id": ps.id},
        )
    except Exception as e:
        logger.warning(f"Clinical review notification failed: {e}")

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request),
              changes={"status": "in_review", "assigned_clinical_user_id": data.assigned_clinical_user_id})

    db.commit()
    db.refresh(ps)
    return _to_response(ps, app_db)


@router.post("/leads/{lead_id}/pre-screens/{prescreen_id}/clear", response_model=PreScreenResponse)
async def clear_pre_screen(
    request: Request,
    lead_id: int = Path(...),
    prescreen_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user=Depends(get_user_or_api_key),
):
    """
    Clinical marks pre-screen as cleared.
    Updates assessment_status on the lead, fires clinical_cleared notification to assigned user.
    """
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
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

    # Notify the closer / assigned user
    target_user = lead.assigned_to_user_id or lead.closer_user_id
    if target_user:
        try:
            from app.services.crm_notification_service import notify_crm_event
            notify_crm_event(
                db, org_id, "clinical_cleared", target_user,
                title="Pre-Screen Cleared",
                message=f"Clinical cleared pre-screen for {lead.contact_name or f'Lead #{lead.id}'}",
                extra_data={"lead_id": lead_id, "prescreen_id": ps.id},
            )
        except Exception as e:
            logger.warning(f"Clinical cleared notification failed: {e}")

    log_audit(db, org_id, user.id if user else None,
              ACTION_UPDATE, "pre_screen", resource_id=ps.id,
              ip_address=get_client_ip(request),
              changes={"status": "cleared"})

    db.commit()
    db.refresh(ps)
    return _to_response(ps, app_db)
