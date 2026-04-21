"""
CRM Unified Activity Timeline — merges notes, tasks, VOB records, stage changes,
and audit log entries into a single chronological feed.
"""

from datetime import datetime
from typing import List, Optional, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import desc
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403, get_contact_or_403
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import (
    CRMNote, CRMTask, CRMVOBRecord, CRMLeadStageTransition, CRMAuditLog,
)
from app.models.sqlalchemy_models import User


router = APIRouter(tags=["CRM - Timeline"])


# =============================================================================
# SCHEMAS
# =============================================================================

class TimelineEntry(BaseModel):
    id: str
    entry_type: str  # note, task, vob, stage_change, audit, sms
    timestamp: datetime
    summary: str
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    metadata: Optional[dict] = None

    class Config:
        from_attributes = True


class TimelineResponse(BaseModel):
    entries: List[TimelineEntry]
    total: int
    has_more: bool


# =============================================================================
# HELPERS
# =============================================================================

def _user_name(user_obj) -> Optional[str]:
    if not user_obj:
        return None
    return f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip() or getattr(user_obj, 'email', None)


def _build_lead_timeline(db: Session, lead_id: int, org_id: Optional[str], page: int, page_size: int) -> TimelineResponse:
    """Build unified timeline for a lead by querying all sources."""
    entries = []

    # 1. Notes
    notes_q = db.query(CRMNote).filter(CRMNote.lead_id == lead_id)
    if org_id:
        notes_q = notes_q.filter(CRMNote.organization_id == org_id)
    for note in notes_q.all():
        entries.append(TimelineEntry(
            id=f"note_{note.id}",
            entry_type="note",
            timestamp=note.created_at,
            summary=note.content[:200] if note.content else "",
            user_id=note.user_id,
            user_name=_user_name(note.user),
            metadata={"note_type": note.note_type, "is_pinned": note.is_pinned},
        ))

    # 2. Tasks
    tasks_q = db.query(Task).filter(Task.lead_id == lead_id, Task.is_deleted == False)
    if org_id:
        tasks_q = tasks_q.filter(Task.organization_id == org_id)
    for task in tasks_q.all():
        entries.append(TimelineEntry(
            id=f"task_{task.id}",
            entry_type="task",
            timestamp=task.created_at,
            summary=f"Task: {task.task_text[:150]}",
            user_id=task.user_id,
            user_name=_user_name(task.user),
            metadata={"status": task.status, "priority": task.priority, "due_date": str(task.due_date) if task.due_date else None},
        ))
        if task.completed_at:
            entries.append(TimelineEntry(
                id=f"task_done_{task.id}",
                entry_type="task",
                timestamp=task.completed_at,
                summary=f"Completed: {task.task_text[:150]}",
                user_id=task.assignee_id or task.user_id,
                metadata={"status": "done", "action": "completed"},
            ))

    # 3. VOB Records
    vobs_q = db.query(CRMVOBRecord).filter(CRMVOBRecord.lead_id == lead_id)
    if org_id:
        vobs_q = vobs_q.filter(CRMVOBRecord.organization_id == org_id)
    for vob in vobs_q.all():
        entries.append(TimelineEntry(
            id=f"vob_{vob.id}",
            entry_type="vob",
            timestamp=vob.created_at,
            summary=f"VOB: {vob.insurance_provider or 'Unknown'} — {vob.status}",
            user_id=vob.pulled_by_user_id,
            metadata={"status": vob.status, "provider": vob.insurance_provider, "facility": vob.facility_name},
        ))

    # 4. Stage transitions
    transitions_q = db.query(CRMLeadStageTransition).filter(CRMLeadStageTransition.lead_id == lead_id)
    if org_id:
        transitions_q = transitions_q.filter(CRMLeadStageTransition.organization_id == org_id)
    for t in transitions_q.all():
        entries.append(TimelineEntry(
            id=f"stage_{t.id}",
            entry_type="stage_change",
            timestamp=t.transitioned_at,
            summary=f"Stage: {t.from_stage_status or '(none)'} → {t.to_stage_status}",
            metadata={"from_stage": t.from_stage_status, "to_stage": t.to_stage_status},
        ))

    # Sort and paginate
    entries.sort(key=lambda e: e.timestamp, reverse=True)
    total = len(entries)
    start = (page - 1) * page_size
    paged = entries[start:start + page_size]

    return TimelineResponse(entries=paged, total=total, has_more=(start + page_size) < total)


def _build_contact_timeline(db: Session, contact_id: str, org_id: Optional[str], page: int, page_size: int) -> TimelineResponse:
    """Build unified timeline for a contact."""
    entries = []

    # Notes
    notes_q = db.query(CRMNote).filter(CRMNote.contact_id == contact_id)
    if org_id:
        notes_q = notes_q.filter(CRMNote.organization_id == org_id)
    for note in notes_q.all():
        entries.append(TimelineEntry(
            id=f"note_{note.id}",
            entry_type="note",
            timestamp=note.created_at,
            summary=note.content[:200] if note.content else "",
            user_id=note.user_id,
            user_name=_user_name(note.user),
            metadata={"note_type": note.note_type, "is_pinned": note.is_pinned},
        ))

    # Tasks
    tasks_q = db.query(Task).filter(Task.contact_id == contact_id, Task.is_deleted == False)
    if org_id:
        tasks_q = tasks_q.filter(Task.organization_id == org_id)
    for task in tasks_q.all():
        entries.append(TimelineEntry(
            id=f"task_{task.id}",
            entry_type="task",
            timestamp=task.created_at,
            summary=f"Task: {task.task_text[:150]}",
            user_id=task.user_id,
            user_name=_user_name(task.user),
            metadata={"status": task.status, "priority": task.priority},
        ))

    entries.sort(key=lambda e: e.timestamp, reverse=True)
    total = len(entries)
    start = (page - 1) * page_size
    paged = entries[start:start + page_size]

    return TimelineResponse(entries=paged, total=total, has_more=(start + page_size) < total)


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/timeline", response_model=TimelineResponse)
async def get_lead_timeline(
    request: Request,
    lead_id: int = Path(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get unified activity timeline for a lead."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)
    return _build_lead_timeline(db, lead_id, org_id, page, page_size)


@router.get("/contacts/{contact_id}/timeline", response_model=TimelineResponse)
async def get_contact_timeline(
    request: Request,
    contact_id: str = Path(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get unified activity timeline for a contact."""
    org_id = get_org_id_for_user(user, app_db)
    get_contact_or_403(contact_id, org_id, db)
    return _build_contact_timeline(db, contact_id, org_id, page, page_size)
