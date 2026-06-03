"""
CRM Lead Tasks API — powers the Tasks tab on lead detail + "My Tasks" dashboard.

Supports:
- Creating tasks tied to leads (follow-ups, callbacks, VOB checks, etc.)
- Listing tasks by lead, by user, or org-wide
- Completing / updating tasks
- Overdue task queries for dashboard widgets
"""

from datetime import datetime, date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, func, case
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_lead_or_403,
    get_contact_or_403,
    get_optional_facility_context,
    check_lead_facility_id_access,
    require_org_for_writer,
)
from app.core.facility_context import FacilityContext
from app.db.session import get_db
from app.models.crm_models import CRMLead, CRMContact, CRMTask
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE


router = APIRouter(tags=["CRM - Tasks"])


# =============================================================================
# SCHEMAS
# =============================================================================

class TaskCreate(BaseModel):
    task_text: str = Field(..., min_length=1, max_length=1000)
    description: Optional[str] = Field(None, max_length=5000)
    due_date: Optional[date] = None
    priority: Optional[str] = Field(None, pattern="^(low|medium|high)$")
    assignee_id: Optional[int] = None
    bucket: str = Field(default="today", pattern="^(today|upcoming|someday)$")


class TaskUpdate(BaseModel):
    task_text: Optional[str] = Field(None, min_length=1, max_length=1000)
    description: Optional[str] = Field(None, max_length=5000)
    status: Optional[str] = Field(None, pattern="^(inbox|active|done)$")
    bucket: Optional[str] = Field(None, pattern="^(today|upcoming|someday)$")
    due_date: Optional[date] = None
    priority: Optional[str] = Field(None, pattern="^(low|medium|high|)$")
    assignee_id: Optional[int] = None


class TaskResponse(BaseModel):
    id: int
    lead_id: Optional[int] = None
    lead_name: Optional[str] = None
    contact_id: Optional[str] = None
    contact_name: Optional[str] = None
    task_text: str
    description: Optional[str] = None
    status: str
    bucket: str
    priority: Optional[str] = None
    due_date: Optional[date] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    user_id: int
    user_name: Optional[str] = None
    assignee_id: Optional[int] = None
    assignee_name: Optional[str] = None
    is_overdue: bool = False

    class Config:
        from_attributes = True


class TasksListResponse(BaseModel):
    tasks: List[TaskResponse]
    total: int
    has_more: bool


class TaskStats(BaseModel):
    total_open: int
    overdue: int
    due_today: int
    due_this_week: int
    by_priority: dict
    completed_this_week: Optional[int] = None


# =============================================================================
# HELPERS
# =============================================================================

def _user_display_name(user_obj) -> Optional[str]:
    if not user_obj:
        return None
    name = f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip()
    return name or getattr(user_obj, 'email', None)


def _task_to_response(task: CRMTask) -> TaskResponse:
    today = date.today()
    is_overdue = (
        task.status != 'done'
        and task.due_date is not None
        and task.due_date < today
    )

    lead_name = None
    if task.lead:
        lead_name = (
            getattr(task.lead, 'contact_name', None)
            or getattr(task.lead, 'patient_name', None)
            or getattr(task.lead, 'lead_id', None)
        )

    contact_name = None
    if task.contact_id and task.contact:
        first = getattr(task.contact, 'first_name', '') or ''
        last = getattr(task.contact, 'last_name', '') or ''
        contact_name = f"{first} {last}".strip() or None

    return TaskResponse(
        id=task.id,
        lead_id=task.lead_id,
        lead_name=lead_name,
        contact_id=task.contact_id,
        contact_name=contact_name,
        task_text=task.task_text,
        description=task.description,
        status=task.status,
        bucket=task.bucket,
        priority=task.priority,
        due_date=task.due_date,
        created_at=task.created_at,
        updated_at=task.updated_at,
        completed_at=task.completed_at,
        user_id=task.user_id,
        user_name=_user_display_name(task.user),
        assignee_id=task.assignee_id,
        assignee_name=_user_display_name(task.assignee) if task.assignee_id else None,
        is_overdue=is_overdue,
    )


# =============================================================================
# LEAD-SCOPED TASK ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/tasks", response_model=TasksListResponse)
async def get_lead_tasks(
    request: Request,
    lead_id: int = Path(...),
    status: Optional[str] = Query(None, description="Filter: inbox, active, done"),
    include_done: bool = Query(False, description="Include completed tasks"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get tasks for a specific lead."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    query = db.query(CRMTask).filter(
        CRMTask.lead_id == lead_id,
        CRMTask.is_deleted == False,
    )

    if org_id:
        query = query.filter(CRMTask.organization_id == org_id)

    if status:
        query = query.filter(CRMTask.status == status)
    elif not include_done:
        query = query.filter(CRMTask.status != 'done')

    total = query.count()

    tasks = (
        query
        .order_by(
            case((CRMTask.status == 'done', 1), else_=0),
            CRMTask.due_date.asc().nullslast(),
            CRMTask.created_at.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return TasksListResponse(
        tasks=[_task_to_response(t) for t in tasks],
        total=total,
        has_more=(page * page_size) < total,
    )


@router.post("/leads/{lead_id}/tasks", response_model=TaskResponse, status_code=201)
async def create_lead_task(
    request: Request,
    lead_id: int = Path(...),
    task_data: TaskCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Create a task linked to a lead."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    task = CRMTask(
        organization_id=lead.organization_id,
        user_id=user.id if user else 0,
        lead_id=lead_id,
        task_text=task_data.task_text,
        description=task_data.description,
        status='active',
        bucket=task_data.bucket,
        due_date=task_data.due_date,
        priority=task_data.priority,
        assignee_id=task_data.assignee_id or (user.id if user else None),
        source='manual',
    )

    db.add(task)

    # Update lead activity
    lead.last_activity_at = datetime.utcnow()
    if user:
        lead.last_modified_by_user_id = user.id

    db.commit()
    db.refresh(task)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "task", resource_id=str(task.id),
              ip_address=get_client_ip(request),
              changes={"lead_id": lead_id, "task_text": task_data.task_text})

    # Notify assignee if different from creator
    if task.assignee_id and user and task.assignee_id != user.id:
        try:
            from app.services.crm_notification_service import notify_crm_event
            notify_crm_event(
                db, org_id, "task_due", task.assignee_id,
                title="New Task Assigned",
                message=f"Task: {task.task_text[:80]}",
                extra_data={"task_id": task.id, "lead_id": lead_id},
            )
            db.commit()
        except Exception:
            pass

    return _task_to_response(task)


@router.patch("/leads/{lead_id}/tasks/{task_id}", response_model=TaskResponse)
async def update_lead_task(
    request: Request,
    lead_id: int = Path(...),
    task_id: int = Path(...),
    task_data: TaskUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Update a task on a lead."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    if facility_ctx is not None and facility_ctx.facility_id is not None:
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

    task = db.query(CRMTask).filter(
        CRMTask.id == task_id,
        CRMTask.lead_id == lead_id,
        CRMTask.is_deleted == False,
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if org_id and task.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    if task_data.task_text is not None:
        task.task_text = task_data.task_text
    if task_data.description is not None:
        task.description = task_data.description
    if task_data.status is not None:
        task.status = task_data.status
        if task_data.status == 'done':
            task.completed_at = datetime.utcnow()
        else:
            task.completed_at = None
    if task_data.bucket is not None:
        task.bucket = task_data.bucket
    if task_data.due_date is not None:
        task.due_date = task_data.due_date
    if task_data.priority is not None:
        task.priority = task_data.priority if task_data.priority else None
    if task_data.assignee_id is not None:
        task.assignee_id = task_data.assignee_id if task_data.assignee_id else None

    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return _task_to_response(task)


@router.delete("/leads/{lead_id}/tasks/{task_id}", status_code=204)
async def delete_lead_task(
    request: Request,
    lead_id: int = Path(...),
    task_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Soft-delete a task."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    if facility_ctx is not None and facility_ctx.facility_id is not None:
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

    task = db.query(CRMTask).filter(
        CRMTask.id == task_id,
        CRMTask.lead_id == lead_id,
        CRMTask.is_deleted == False,
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if org_id and task.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    task.is_deleted = True
    task.deleted_at = datetime.utcnow()
    db.commit()

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "task", resource_id=str(task.id),
              ip_address=get_client_ip(request))


# =============================================================================
# ORG-WIDE TASK ENDPOINTS (for dashboard / "My Tasks")
# =============================================================================

@router.get("/tasks/my", response_model=TasksListResponse)
async def get_my_tasks(
    request: Request,
    status: Optional[str] = Query(None),
    bucket: Optional[str] = Query(None),
    include_done: bool = Query(False),
    overdue_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get tasks assigned to or created by the current user."""
    if not user:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, app_db)

    query = db.query(CRMTask).filter(
        CRMTask.is_deleted == False,
        or_(CRMTask.user_id == user.id, CRMTask.assignee_id == user.id),
    )

    if org_id:
        query = query.filter(CRMTask.organization_id == org_id)

    # Facility scope (Epic 12 Phase 3.7): restrict to tasks attached to leads
    # in the current facility. CRMTask has no facility_id of its own, so we
    # subquery the linked lead. Tasks not linked to a lead are visible from
    # any facility (typical for org-level admin tasks).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        from sqlalchemy import select
        lead_subq = (
            select(CRMLead.id)
            .where(
                CRMLead.organization_id == org_id,
                CRMLead.facility_id == facility_ctx.facility_id,
            )
            .subquery()
        )
        query = query.filter(
            or_(CRMTask.lead_id.is_(None), CRMTask.lead_id.in_(select(lead_subq))),
        )

    if status:
        query = query.filter(CRMTask.status == status)
    elif not include_done:
        query = query.filter(CRMTask.status != 'done')

    if bucket:
        query = query.filter(CRMTask.bucket == bucket)

    if overdue_only:
        query = query.filter(
            CRMTask.due_date < date.today(),
            CRMTask.status != 'done',
        )

    total = query.count()

    tasks = (
        query
        .order_by(
            case((CRMTask.due_date < date.today(), 0), else_=1),  # overdue first
            CRMTask.due_date.asc().nullslast(),
            CRMTask.priority.desc().nullslast(),
            CRMTask.created_at.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return TasksListResponse(
        tasks=[_task_to_response(t) for t in tasks],
        total=total,
        has_more=(page * page_size) < total,
    )


@router.get("/tasks/stats", response_model=TaskStats)
async def get_task_stats(
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get task statistics for the current user (for dashboard widgets)."""
    if not user:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, app_db)
    today = date.today()

    base = db.query(CRMTask).filter(
        CRMTask.is_deleted == False,
        CRMTask.status != 'done',
        or_(CRMTask.user_id == user.id, CRMTask.assignee_id == user.id),
    )

    if org_id:
        base = base.filter(CRMTask.organization_id == org_id)

    # Facility scope (Epic 12 Phase 3.7).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        from sqlalchemy import select
        lead_subq = (
            select(CRMLead.id)
            .where(
                CRMLead.organization_id == org_id,
                CRMLead.facility_id == facility_ctx.facility_id,
            )
            .subquery()
        )
        base = base.filter(
            or_(CRMTask.lead_id.is_(None), CRMTask.lead_id.in_(select(lead_subq))),
        )

    total_open = base.count()

    overdue = base.filter(CRMTask.due_date < today).count()

    due_today = base.filter(CRMTask.due_date == today).count()

    # Due within 7 days (including today)
    from datetime import timedelta
    week_end = today + timedelta(days=7)
    due_this_week = base.filter(
        CRMTask.due_date >= today,
        CRMTask.due_date <= week_end,
    ).count()

    # By priority
    priority_counts = (
        base
        .with_entities(
            func.coalesce(CRMTask.priority, 'none').label('p'),
            func.count().label('c'),
        )
        .group_by('p')
        .all()
    )

    # Completed this week
    completed_base = db.query(CRMTask).filter(
        CRMTask.is_deleted == False,
        CRMTask.status == 'done',
        or_(CRMTask.user_id == user.id, CRMTask.assignee_id == user.id),
        CRMTask.completed_at >= today - timedelta(days=7),
    )
    if org_id:
        completed_base = completed_base.filter(CRMTask.organization_id == org_id)
    completed_this_week = completed_base.count()

    return TaskStats(
        total_open=total_open,
        overdue=overdue,
        due_today=due_today,
        due_this_week=due_this_week,
        by_priority={p: c for p, c in priority_counts},
        completed_this_week=completed_this_week,
    )


# =============================================================================
# CONTACT-SCOPED TASK ENDPOINTS
# =============================================================================

@router.get("/contacts/{contact_id}/tasks", response_model=TasksListResponse)
async def get_contact_tasks(
    request: Request,
    contact_id: str = Path(...),
    status: Optional[str] = Query(None, description="Filter: inbox, active, done"),
    include_done: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get tasks for a specific nurture contact."""
    org_id = get_org_id_for_user(user, app_db)
    get_contact_or_403(contact_id, org_id, db)

    query = db.query(CRMTask).filter(
        CRMTask.contact_id == contact_id,
        CRMTask.is_deleted == False,
    )

    if org_id:
        query = query.filter(CRMTask.organization_id == org_id)

    if status:
        query = query.filter(CRMTask.status == status)
    elif not include_done:
        query = query.filter(CRMTask.status != 'done')

    total = query.count()

    tasks = (
        query
        .order_by(
            case((CRMTask.status == 'done', 1), else_=0),
            CRMTask.due_date.asc().nullslast(),
            CRMTask.created_at.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return TasksListResponse(
        tasks=[_task_to_response(t) for t in tasks],
        total=total,
        has_more=(page * page_size) < total,
    )


@router.post("/contacts/{contact_id}/tasks", response_model=TaskResponse, status_code=201)
async def create_contact_task(
    request: Request,
    contact_id: str = Path(...),
    task_data: TaskCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a task linked to a nurture contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db)

    task = CRMTask(
        organization_id=contact.organization_id,
        user_id=user.id if user else 0,
        contact_id=contact_id,
        task_text=task_data.task_text,
        description=task_data.description,
        status='active',
        bucket=task_data.bucket,
        due_date=task_data.due_date,
        priority=task_data.priority,
        assignee_id=task_data.assignee_id or (user.id if user else None),
        source='manual',
    )

    db.add(task)

    # Update contact activity
    contact.last_activity_at = datetime.utcnow()
    contact.activity_count = (contact.activity_count or 0) + 1

    db.commit()
    db.refresh(task)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "task", resource_id=str(task.id),
              ip_address=get_client_ip(request),
              changes={"contact_id": contact_id, "task_text": task_data.task_text})

    return _task_to_response(task)


@router.patch("/contacts/{contact_id}/tasks/{task_id}", response_model=TaskResponse)
async def update_contact_task(
    request: Request,
    contact_id: str = Path(...),
    task_id: int = Path(...),
    task_data: TaskUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a task on a contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    task = db.query(CRMTask).filter(
        CRMTask.id == task_id,
        CRMTask.contact_id == contact_id,
        CRMTask.is_deleted == False,
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if org_id and task.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    if task_data.task_text is not None:
        task.task_text = task_data.task_text
    if task_data.description is not None:
        task.description = task_data.description
    if task_data.status is not None:
        task.status = task_data.status
        if task_data.status == 'done':
            task.completed_at = datetime.utcnow()
        else:
            task.completed_at = None
    if task_data.bucket is not None:
        task.bucket = task_data.bucket
    if task_data.due_date is not None:
        task.due_date = task_data.due_date
    if task_data.priority is not None:
        task.priority = task_data.priority if task_data.priority else None
    if task_data.assignee_id is not None:
        task.assignee_id = task_data.assignee_id if task_data.assignee_id else None

    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return _task_to_response(task)


@router.delete("/contacts/{contact_id}/tasks/{task_id}", status_code=204)
async def delete_contact_task(
    request: Request,
    contact_id: str = Path(...),
    task_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Soft-delete a task on a contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    task = db.query(CRMTask).filter(
        CRMTask.id == task_id,
        CRMTask.contact_id == contact_id,
        CRMTask.is_deleted == False,
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if org_id and task.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    task.is_deleted = True
    task.deleted_at = datetime.utcnow()
    db.commit()

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "task", resource_id=str(task.id),
              ip_address=get_client_ip(request))
