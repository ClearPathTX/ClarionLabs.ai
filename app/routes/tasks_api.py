"""
Task Management API

Provides CRUD operations for tasks with inbox-first workflow.
Designed for calm, decision-supportive task management.

Status flow: inbox -> active -> done
Buckets: today, upcoming, someday
"""
import logging
from datetime import datetime, date
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import and_, or_, func, case
from pydantic import BaseModel, Field

from app.db.session import get_db
from app.models.sqlalchemy_models import Task, TaskTag, User
from app.core.security import get_current_user
from app.services.fireflies_exceptions import FirefliesError
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tasks", tags=["tasks"])


# =============================================================================
# Pydantic Schemas
# =============================================================================

class TaskCreate(BaseModel):
    task_text: str = Field(..., min_length=1, max_length=2000)
    description: Optional[str] = None
    status: str = Field(default="active", pattern="^(inbox|active|done)$")
    bucket: str = Field(default="today", pattern="^(today|upcoming|someday)$")
    priority: Optional[str] = Field(default=None, pattern="^(low|medium|high)$")
    due_date: Optional[date] = None
    tags: Optional[List[str]] = None
    assignee_id: Optional[int] = None


class TaskUpdate(BaseModel):
    task_text: Optional[str] = Field(None, min_length=1, max_length=2000)
    description: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(inbox|active|done)$")
    bucket: Optional[str] = Field(None, pattern="^(today|upcoming|someday)$")
    priority: Optional[str] = Field(None, pattern="^(low|medium|high|)$")  # Empty string to clear
    due_date: Optional[date] = None
    tags: Optional[List[str]] = None
    assignee_id: Optional[int] = None


class TaskResponse(BaseModel):
    id: int
    task_text: str
    description: Optional[str]
    status: str
    bucket: str
    priority: Optional[str]
    due_date: Optional[date]
    created_at: datetime
    updated_at: Optional[datetime]
    completed_at: Optional[datetime]
    source: str
    source_id: Optional[str]
    source_context: Optional[str]
    confidence_score: Optional[float]
    assignee_id: Optional[int]
    assignee_name: Optional[str] = None
    creator_id: int
    creator_name: Optional[str] = None
    is_recurring: bool
    recurrence_rule: Optional[str]
    tags: List[str] = []

    class Config:
        from_attributes = True


class TaskStats(BaseModel):
    total_tasks: int
    inbox_count: int
    active_count: int
    done_count: int
    today_count: int
    upcoming_count: int
    someday_count: int
    overdue_count: int
    completed_today: int
    completed_this_week: int


class BulkActionRequest(BaseModel):
    task_ids: List[int]
    action: str = Field(..., pattern="^(complete|delete|move_to_today|move_to_upcoming|move_to_someday|activate)$")


# =============================================================================
# Helper Functions
# =============================================================================

def task_to_response(task: Task) -> TaskResponse:
    """Convert Task model to response with tags"""
    return TaskResponse(
        id=task.id,
        task_text=task.task_text,
        description=task.description,
        status=task.status,
        bucket=task.bucket,
        priority=task.priority,
        due_date=task.due_date,
        created_at=task.created_at,
        updated_at=task.updated_at,
        completed_at=task.completed_at,
        source=task.source,
        source_id=task.source_id,
        source_context=task.source_context,
        confidence_score=task.confidence_score,
        assignee_id=task.assignee_id,
        assignee_name=task.assignee.full_name if task.assignee else None,
        creator_id=task.user_id,
        creator_name=task.user.full_name if task.user else None,
        is_recurring=task.is_recurring,
        recurrence_rule=task.recurrence_rule,
        tags=[tag.tag_name for tag in task.tags] if task.tags else []
    )


# =============================================================================
# API Routes
# =============================================================================

@router.post("", response_model=TaskResponse)
async def create_task(
    task_data: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Create a new task"""
    task = Task(
        user_id=current_user.id,
        organization_id=ctx.org_id,
        task_text=task_data.task_text,
        description=task_data.description,
        status=task_data.status,
        bucket=task_data.bucket,
        priority=task_data.priority,
        due_date=task_data.due_date,
        assignee_id=task_data.assignee_id,
        source="manual"
    )

    db.add(task)
    db.flush()  # Get the task ID

    # Add tags if provided
    if task_data.tags:
        for tag_name in task_data.tags:
            tag = TaskTag(task_id=task.id, tag_name=tag_name.strip().lower())
            db.add(tag)

    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.get("", response_model=List[TaskResponse])
async def get_tasks(
    status: Optional[str] = Query(None, pattern="^(inbox|active|done)$"),
    bucket: Optional[str] = Query(None, pattern="^(today|upcoming|someday)$"),
    priority: Optional[str] = Query(None, pattern="^(low|medium|high)$"),
    tag: Optional[str] = None,
    search: Optional[str] = None,
    include_done: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get tasks with optional filters"""
    query = db.query(Task).filter(
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    query = apply_org_filter(query, Task, ctx.org_id)

    # Filter by status
    if status:
        query = query.filter(Task.status == status)
    elif not include_done:
        # By default, exclude done tasks
        query = query.filter(Task.status != 'done')

    # Filter by bucket (only for active tasks)
    if bucket:
        query = query.filter(Task.bucket == bucket)

    # Filter by priority
    if priority:
        query = query.filter(Task.priority == priority)

    # Filter by tag
    if tag:
        query = query.join(TaskTag).filter(TaskTag.tag_name == tag.lower())

    # Search in task text
    if search:
        query = query.filter(Task.task_text.ilike(f"%{search}%"))

    # Order: inbox first, then by bucket priority, then by due date
    query = query.order_by(
        # Inbox items first
        Task.status.desc(),
        # Today > Upcoming > Someday
        case(
            (Task.bucket == 'today', 1),
            (Task.bucket == 'upcoming', 2),
            (Task.bucket == 'someday', 3),
            else_=4
        ),
        # Priority ordering
        case(
            (Task.priority == 'high', 1),
            (Task.priority == 'medium', 2),
            (Task.priority == 'low', 3),
            else_=4
        ),
        # Due date (nulls last)
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    )

    # Eager load tags to avoid N+1 queries
    tasks = query.options(selectinload(Task.tags)).offset(offset).limit(limit).all()
    return [task_to_response(t) for t in tasks]


@router.get("/stats", response_model=TaskStats)
async def get_task_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get task statistics for the current user"""
    base_query = db.query(Task).filter(
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    base_query = apply_org_filter(base_query, Task, ctx.org_id)

    total = base_query.count()
    inbox_count = base_query.filter(Task.status == 'inbox').count()
    active_count = base_query.filter(Task.status == 'active').count()
    done_count = base_query.filter(Task.status == 'done').count()

    # Bucket counts (only for active tasks)
    active_tasks = base_query.filter(Task.status == 'active')
    today_count = active_tasks.filter(Task.bucket == 'today').count()
    upcoming_count = active_tasks.filter(Task.bucket == 'upcoming').count()
    someday_count = active_tasks.filter(Task.bucket == 'someday').count()

    # Overdue tasks (due date in past, not done)
    today = date.today()
    overdue_count = base_query.filter(
        Task.status != 'done',
        Task.due_date < today
    ).count()

    # Completed today
    completed_today = base_query.filter(
        Task.status == 'done',
        func.date(Task.completed_at) == today
    ).count()

    # Completed this week (last 7 days)
    from datetime import timedelta
    week_ago = datetime.utcnow() - timedelta(days=7)
    completed_this_week = base_query.filter(
        Task.status == 'done',
        Task.completed_at >= week_ago
    ).count()

    return TaskStats(
        total_tasks=total,
        inbox_count=inbox_count,
        active_count=active_count,
        done_count=done_count,
        today_count=today_count,
        upcoming_count=upcoming_count,
        someday_count=someday_count,
        overdue_count=overdue_count,
        completed_today=completed_today,
        completed_this_week=completed_this_week
    )


@router.get("/by-bucket")
async def get_tasks_by_bucket(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get tasks organized by bucket for the main view"""
    base_query = db.query(Task).filter(
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    base_query = apply_org_filter(base_query, Task, ctx.org_id)

    # Get inbox tasks
    inbox = base_query.filter(Task.status == 'inbox').order_by(
        Task.confidence_score.desc().nullslast(),
        Task.created_at.desc()
    ).all()

    # Get active tasks by bucket
    active_base = base_query.filter(Task.status == 'active')

    today = active_base.filter(Task.bucket == 'today').order_by(
        case(
            (Task.priority == 'high', 1),
            (Task.priority == 'medium', 2),
            (Task.priority == 'low', 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    upcoming = active_base.filter(Task.bucket == 'upcoming').order_by(
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    someday = active_base.filter(Task.bucket == 'someday').order_by(
        Task.created_at.desc()
    ).all()

    # Get recently completed (last 7 days)
    from datetime import timedelta
    week_ago = datetime.utcnow() - timedelta(days=7)
    done = base_query.filter(
        Task.status == 'done',
        Task.completed_at >= week_ago
    ).order_by(Task.completed_at.desc()).limit(20).all()

    return {
        "inbox": [task_to_response(t) for t in inbox],
        "today": [task_to_response(t) for t in today],
        "upcoming": [task_to_response(t) for t in upcoming],
        "someday": [task_to_response(t) for t in someday],
        "done": [task_to_response(t) for t in done]
    }


# =============================================================================
# Calendar Routes (MUST be before /{task_id})
# =============================================================================

@router.get("/calendar")
async def get_calendar_tasks(
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get tasks for calendar view - grouped by date for a given month"""
    from calendar import monthrange

    # Get first and last day of month
    first_day = date(year, month, 1)
    last_day = date(year, month, monthrange(year, month)[1])

    # Get all tasks with due dates in this month (created by me or assigned to me)
    cal_q = db.query(Task).filter(
        Task.is_deleted == False,
        Task.due_date >= first_day,
        Task.due_date <= last_day,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    cal_q = apply_org_filter(cal_q, Task, ctx.org_id)
    tasks = cal_q.order_by(
        Task.due_date,
        case(
            (Task.priority == 'high', 1),
            (Task.priority == 'medium', 2),
            (Task.priority == 'low', 3),
            else_=4
        )
    ).all()

    # Group tasks by date
    tasks_by_date = {}
    for task in tasks:
        date_str = task.due_date.isoformat()
        if date_str not in tasks_by_date:
            tasks_by_date[date_str] = []
        tasks_by_date[date_str].append(task_to_response(task))

    # Also get summary for each date (count, has_high_priority, has_overdue)
    today = date.today()
    date_summary = {}
    for date_str, date_tasks in tasks_by_date.items():
        task_date = date.fromisoformat(date_str)
        has_overdue = task_date < today and any(t.status != 'done' for t in date_tasks)
        has_high = any(t.priority == 'high' and t.status != 'done' for t in date_tasks)
        pending_count = sum(1 for t in date_tasks if t.status != 'done')
        completed_count = sum(1 for t in date_tasks if t.status == 'done')

        date_summary[date_str] = {
            "total": len(date_tasks),
            "pending": pending_count,
            "completed": completed_count,
            "has_high_priority": has_high,
            "is_overdue": has_overdue
        }

    return {
        "year": year,
        "month": month,
        "tasks_by_date": tasks_by_date,
        "date_summary": date_summary
    }


@router.get("/calendar/day")
async def get_day_tasks(
    date_str: str = Query(..., description="Date in YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all tasks for a specific day"""
    try:
        target_date = date.fromisoformat(date_str)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

    day_q = db.query(Task).filter(
        Task.is_deleted == False,
        Task.due_date == target_date,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    day_q = apply_org_filter(day_q, Task, ctx.org_id)
    tasks = day_q.order_by(
        case(
            (Task.status == 'done', 1),
            else_=0
        ),
        case(
            (Task.priority == 'high', 1),
            (Task.priority == 'medium', 2),
            (Task.priority == 'low', 3),
            else_=4
        )
    ).all()

    return [task_to_response(t) for t in tasks]


# =============================================================================
# Team & Assignment Routes (MUST be before /{task_id})
# =============================================================================

@router.get("/team-members")
async def get_team_members(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all team members who can be assigned tasks"""
    # Get the domain from current user's email (decrypted via ORM)
    current_domain = current_user.email.split('@')[-1] if current_user.email else ''

    # Email is encrypted — fetch active users, filter by domain in Python
    all_active = db.query(User).filter(User.is_active == True).all()
    users = [u for u in all_active if u.email and u.email.endswith(f"@{current_domain}")]

    return [
        {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name or user.email.split('@')[0],
            "is_current_user": user.id == current_user.id
        }
        for user in users
    ]


@router.get("/overview")
async def get_tasks_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get comprehensive task overview including assigned tasks"""
    # My tasks (all tasks I created - whether for myself or assigned to others)
    my_tasks_query = db.query(Task).filter(
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    my_tasks_query = apply_org_filter(my_tasks_query, Task, ctx.org_id)

    # Tasks assigned to me by others
    assigned_to_me_query = db.query(Task).filter(
        Task.assignee_id == current_user.id,
        Task.user_id != current_user.id,
        Task.is_deleted == False
    )
    assigned_to_me_query = apply_org_filter(assigned_to_me_query, Task, ctx.org_id)

    # Get my tasks by bucket
    my_inbox = my_tasks_query.filter(Task.status == 'inbox').order_by(
        Task.confidence_score.desc().nullslast(),
        Task.created_at.desc()
    ).all()

    my_active = my_tasks_query.filter(Task.status == 'active')
    my_today = my_active.filter(Task.bucket == 'today').order_by(
        case(
            (Task.priority == 'high', 1),
            (Task.priority == 'medium', 2),
            (Task.priority == 'low', 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    my_upcoming = my_active.filter(Task.bucket == 'upcoming').order_by(
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    my_someday = my_active.filter(Task.bucket == 'someday').order_by(
        Task.created_at.desc()
    ).all()

    # Get recently completed (last 7 days)
    from datetime import timedelta
    week_ago = datetime.utcnow() - timedelta(days=7)
    my_done = my_tasks_query.filter(
        Task.status == 'done',
        Task.completed_at >= week_ago
    ).order_by(Task.completed_at.desc()).limit(20).all()

    # Assigned to me (active only)
    assigned_active = assigned_to_me_query.filter(Task.status != 'done').order_by(
        case(
            (Task.bucket == 'today', 1),
            (Task.bucket == 'upcoming', 2),
            (Task.bucket == 'someday', 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    # Assigned to me (done)
    assigned_done = assigned_to_me_query.filter(
        Task.status == 'done',
        Task.completed_at >= week_ago
    ).order_by(Task.completed_at.desc()).limit(10).all()

    # Stats
    today_date = date.today()
    my_overdue = my_tasks_query.filter(
        Task.status != 'done',
        Task.due_date < today_date
    ).count()

    assigned_overdue = assigned_to_me_query.filter(
        Task.status != 'done',
        Task.due_date < today_date
    ).count()

    my_completed_today = my_tasks_query.filter(
        Task.status == 'done',
        func.date(Task.completed_at) == today_date
    ).count()

    return {
        "my_tasks": {
            "inbox": [task_to_response(t) for t in my_inbox],
            "today": [task_to_response(t) for t in my_today],
            "upcoming": [task_to_response(t) for t in my_upcoming],
            "someday": [task_to_response(t) for t in my_someday],
            "done": [task_to_response(t) for t in my_done]
        },
        "assigned_to_me": [task_to_response(t) for t in assigned_active],
        "assigned_done": [task_to_response(t) for t in assigned_done],
        "stats": {
            "my_total_active": len(my_today) + len(my_upcoming) + len(my_someday),
            "my_today_count": len(my_today),
            "my_upcoming_count": len(my_upcoming),
            "my_someday_count": len(my_someday),
            "inbox_count": len(my_inbox),
            "assigned_to_me_count": len(assigned_active),
            "my_completed_today": my_completed_today,
            "my_overdue": my_overdue,
            "assigned_overdue": assigned_overdue
        }
    }


@router.get("/assigned-to-me")
async def get_assigned_to_me(
    include_done: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get tasks assigned to me by other users"""
    query = db.query(Task).filter(
        Task.assignee_id == current_user.id,
        Task.user_id != current_user.id,
        Task.is_deleted == False
    )
    query = apply_org_filter(query, Task, ctx.org_id)

    if not include_done:
        query = query.filter(Task.status != 'done')

    tasks = query.order_by(
        case(
            (Task.bucket == 'today', 1),
            (Task.bucket == 'upcoming', 2),
            (Task.bucket == 'someday', 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    return [task_to_response(t) for t in tasks]


@router.get("/my-created")
async def get_my_created(
    include_done: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get tasks I created (including assigned to others)"""
    query = db.query(Task).filter(
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    query = apply_org_filter(query, Task, ctx.org_id)

    if not include_done:
        query = query.filter(Task.status != 'done')

    tasks = query.order_by(
        case(
            (Task.bucket == 'today', 1),
            (Task.bucket == 'upcoming', 2),
            (Task.bucket == 'someday', 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    ).all()

    return [task_to_response(t) for t in tasks]


# =============================================================================
# Individual Task Routes (parameterized - must come after static routes)
# =============================================================================

@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get a specific task (owner or assignee can view)"""
    get_task_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    get_task_q = apply_org_filter(get_task_q, Task, ctx.org_id)
    task = get_task_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    return task_to_response(task)


@router.put("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: int,
    task_data: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update a task (owner or assignee can update)"""
    update_task_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    update_task_q = apply_org_filter(update_task_q, Task, ctx.org_id)
    task = update_task_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Only the owner can reassign tasks
    is_owner = task.user_id == current_user.id
    if task_data.assignee_id is not None and not is_owner:
        raise HTTPException(status_code=403, detail="Only the task owner can reassign tasks")

    # Update fields if provided
    if task_data.task_text is not None:
        task.task_text = task_data.task_text
    if task_data.description is not None:
        task.description = task_data.description
    if task_data.status is not None:
        old_status = task.status
        task.status = task_data.status
        # Set completed_at when marking as done
        if task_data.status == 'done' and old_status != 'done':
            task.completed_at = datetime.utcnow()
        elif task_data.status != 'done':
            task.completed_at = None
    if task_data.bucket is not None:
        task.bucket = task_data.bucket
    if task_data.priority is not None:
        task.priority = task_data.priority if task_data.priority else None
    if task_data.due_date is not None:
        task.due_date = task_data.due_date
    if task_data.assignee_id is not None:
        task.assignee_id = task_data.assignee_id

    # Update tags if provided
    if task_data.tags is not None:
        # Remove existing tags
        db.query(TaskTag).filter(TaskTag.task_id == task.id).delete()
        # Add new tags
        for tag_name in task_data.tags:
            tag = TaskTag(task_id=task.id, tag_name=tag_name.strip().lower())
            db.add(tag)

    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.post("/{task_id}/complete", response_model=TaskResponse)
async def complete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Quick action: Mark task as done (owner or assignee can complete)"""
    complete_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    complete_q = apply_org_filter(complete_q, Task, ctx.org_id)
    task = complete_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    task.status = 'done'
    task.completed_at = datetime.utcnow()
    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.post("/{task_id}/uncomplete", response_model=TaskResponse)
async def uncomplete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Quick action: Undo completion (owner or assignee can uncomplete)"""
    uncomplete_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    uncomplete_q = apply_org_filter(uncomplete_q, Task, ctx.org_id)
    task = uncomplete_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    task.status = 'active'
    task.completed_at = None
    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.post("/{task_id}/activate", response_model=TaskResponse)
async def activate_task(
    task_id: int,
    bucket: str = Query("today", pattern="^(today|upcoming|someday)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Quick action: Move task from inbox to active (owner or assignee)"""
    activate_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    activate_q = apply_org_filter(activate_q, Task, ctx.org_id)
    task = activate_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    task.status = 'active'
    task.bucket = bucket
    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.post("/{task_id}/move", response_model=TaskResponse)
async def move_task(
    task_id: int,
    bucket: str = Query(..., pattern="^(today|upcoming|someday)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Quick action: Move task to a different bucket (owner or assignee)"""
    move_q = db.query(Task).filter(
        Task.id == task_id,
        Task.is_deleted == False,
        or_(Task.user_id == current_user.id, Task.assignee_id == current_user.id)
    )
    move_q = apply_org_filter(move_q, Task, ctx.org_id)
    task = move_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    task.bucket = bucket
    task.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    return task_to_response(task)


@router.delete("/{task_id}")
async def delete_task(
    task_id: int,
    permanent: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a task (soft delete by default)"""
    del_task_q = db.query(Task).filter(
        Task.id == task_id,
        Task.user_id == current_user.id
    )
    del_task_q = apply_org_filter(del_task_q, Task, ctx.org_id)
    task = del_task_q.first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if permanent:
        db.delete(task)
    else:
        task.is_deleted = True
        task.deleted_at = datetime.utcnow()

    db.commit()

    return {"message": "Task deleted", "task_id": task_id}


@router.post("/bulk-action")
async def bulk_action(
    request: BulkActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Perform bulk actions on multiple tasks"""
    bulk_q = db.query(Task).filter(
        Task.id.in_(request.task_ids),
        Task.user_id == current_user.id,
        Task.is_deleted == False
    )
    bulk_q = apply_org_filter(bulk_q, Task, ctx.org_id)
    tasks = bulk_q.all()

    if not tasks:
        raise HTTPException(status_code=404, detail="No tasks found")

    updated_count = 0
    for task in tasks:
        if request.action == 'complete':
            task.status = 'done'
            task.completed_at = datetime.utcnow()
        elif request.action == 'delete':
            task.is_deleted = True
            task.deleted_at = datetime.utcnow()
        elif request.action == 'move_to_today':
            task.bucket = 'today'
            task.status = 'active'
        elif request.action == 'move_to_upcoming':
            task.bucket = 'upcoming'
            task.status = 'active'
        elif request.action == 'move_to_someday':
            task.bucket = 'someday'
            task.status = 'active'
        elif request.action == 'activate':
            task.status = 'active'

        task.updated_at = datetime.utcnow()
        updated_count += 1

    db.commit()

    return {"message": f"Updated {updated_count} tasks", "action": request.action}


@router.get("/tags/all")
async def get_all_tags(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all tags used by the current user"""
    tags = db.query(TaskTag.tag_name, func.count(TaskTag.id).label('count'))\
        .join(Task)\
        .filter(Task.user_id == current_user.id, Task.is_deleted == False)\
        .group_by(TaskTag.tag_name)\
        .order_by(func.count(TaskTag.id).desc())\
        .all()

    return [{"name": t.tag_name, "count": t.count} for t in tags]


# =============================================================================
# Fireflies.ai Integration Routes
# =============================================================================

@router.get("/fireflies/transcripts")
async def get_fireflies_transcripts(
    limit: int = Query(10, ge=1, le=50),
    skip: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get recent meeting transcripts from Fireflies.ai"""
    from app.services.fireflies_service import fireflies_service

    result = await fireflies_service.get_transcripts(limit=limit, skip=skip)
    return result


@router.get("/fireflies/transcripts/{transcript_id}")
async def get_fireflies_transcript(
    transcript_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get a specific Fireflies.ai transcript by ID"""
    from app.services.fireflies_service import fireflies_service

    transcript = await fireflies_service.get_transcript_by_id(transcript_id)
    if not transcript:
        raise HTTPException(status_code=404, detail="Transcript not found")

    return transcript


@router.get("/fireflies/transcripts/{transcript_id}/action-items")
async def get_transcript_action_items(
    transcript_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Extract action items from a Fireflies.ai transcript"""
    from app.services.fireflies_service import fireflies_service

    action_items = await fireflies_service.extract_action_items(transcript_id)
    return {"action_items": action_items, "count": len(action_items)}


class TaskAssignmentRequest(BaseModel):
    """Request body for importing tasks with assignments"""
    task_assignments: Optional[dict] = None  # Maps task index (as string) to user_id


@router.post("/fireflies/transcripts/{transcript_id}/import-tasks")
async def import_tasks_from_transcript(
    transcript_id: str,
    request: Optional[TaskAssignmentRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Import action items from a Fireflies.ai transcript as tasks

    Optionally provide task_assignments to assign specific tasks to users:
    {
        "task_assignments": {
            "0": 5,  // Assign first action item to user_id 5
            "1": 7   // Assign second action item to user_id 7
        }
    }
    """
    from app.services.fireflies_service import fireflies_service

    try:
        # Convert string keys to integers if assignments provided
        task_assignments = None
        if request and request.task_assignments:
            task_assignments = {int(k): v for k, v in request.task_assignments.items()}

        task_ids = await fireflies_service.create_tasks_from_transcript(
            transcript_id=transcript_id,
            user_id=current_user.id,
            db_session=db,
            task_assignments=task_assignments
        )

        return {
            "message": f"Successfully created {len(task_ids)} tasks from transcript",
            "task_ids": task_ids,
            "transcript_id": transcript_id
        }
    except Exception as e:
        logger.error(f"Error importing tasks from transcript {transcript_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to import tasks: {str(e)}")


@router.get("/fireflies/transcripts/{transcript_id}/suggest-assignments")
async def suggest_task_assignments(
    transcript_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get AI-suggested task assignments based on names mentioned in action items
    Returns suggested assignees for each action item
    """
    from app.services.fireflies_service import fireflies_service

    try:
        # Get action items
        action_items = await fireflies_service.extract_action_items(transcript_id)

        # Get suggested assignments based on names
        suggestions = await fireflies_service.match_assignees_from_names(
            action_items=action_items,
            db_session=db
        )

        # Get user details for suggestions
        suggested_users = {}
        if suggestions:
            from app.models.sqlalchemy_models import User
            user_ids = list(suggestions.values())
            users = db.query(User).filter(User.id.in_(user_ids)).all()
            for user in users:
                suggested_users[user.id] = {
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name
                }

        # Build response with action items and suggestions
        result = []
        for idx, item in enumerate(action_items):
            assignee_suggestion = None
            if idx in suggestions:
                assignee_suggestion = suggested_users.get(suggestions[idx])

            result.append({
                "index": idx,
                "text": item["text"],
                "suggested_assignee": assignee_suggestion
            })

        return {
            "action_items_with_suggestions": result,
            "count": len(result)
        }
    except Exception as e:
        logger.error(f"Error suggesting assignments for transcript {transcript_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to suggest assignments: {str(e)}")


@router.get("/fireflies/recent-meetings")
async def get_recent_meetings(
    days: int = Query(7, ge=1, le=30),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get recent meetings from Fireflies.ai with action item counts"""
    from app.services.fireflies_service import fireflies_service

    meetings = await fireflies_service.get_recent_meetings(days=days)
    return {"meetings": meetings, "count": len(meetings), "days": days}


@router.post("/fireflies/sync")
async def sync_fireflies_transcripts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Manually trigger Fireflies sync for current user
    Automatically creates tasks where user is mentioned
    """
    from app.services.fireflies_sync import fireflies_sync_service

    try:
        result = await fireflies_sync_service.sync_for_user(
            db=db,
            user_email=current_user.email,
            organization_id=ctx.org_id
        )

        if result["success"]:
            return {
                "message": f"Successfully synced Fireflies transcripts",
                "new_tasks": result["new_tasks"],
                "user_email": result["user_email"]
            }
        else:
            raise HTTPException(status_code=500, detail=result.get("error", "Sync failed"))

    except FirefliesError as e:
        # Use user-friendly message from custom exception
        logger.error(f"Fireflies error in sync for user_id={current_user.id}: {e.technical_msg}")
        raise HTTPException(status_code=400, detail=e.user_msg)
    except Exception as e:
        logger.error(f"Unexpected error in Fireflies sync for user_id={current_user.id}: {e}")
        raise HTTPException(status_code=500, detail=f"An unexpected error occurred during sync. Please try again later.")


# =============================================================================
# ClickUp Integration Routes
# =============================================================================

@router.get("/clickup/lists")
async def get_clickup_lists(
    current_user: User = Depends(get_current_user),
):
    """Get all ClickUp lists in the Clarion Development space."""
    from app.integrations.clickup_client import clickup_client
    lists = await clickup_client.get_lists()
    return {
        "lists": [{"id": l.id, "name": l.name, "task_count": l.task_count} for l in lists],
        "count": len(lists),
    }


@router.get("/clickup/tasks")
async def get_clickup_tasks(
    list_id: str = Query(..., description="ClickUp list ID"),
    include_closed: bool = Query(False),
    current_user: User = Depends(get_current_user),
):
    """Get tasks from a ClickUp list."""
    from app.integrations.clickup_client import clickup_client
    tasks = await clickup_client.get_tasks(list_id, include_closed=include_closed)
    return {
        "tasks": [
            {
                "id": t.id,
                "name": t.name,
                "status": t.status,
                "priority": t.priority,
                "assignees": t.assignees,
                "url": t.url,
                "description": t.description,
                "tags": t.tags,
            }
            for t in tasks
        ],
        "count": len(tasks),
        "list_id": list_id,
    }


class ClickUpImportRequest(BaseModel):
    list_id: str
    include_closed: bool = False


@router.post("/clickup/import")
async def import_clickup_tasks(
    request: ClickUpImportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Import ClickUp tasks as local Task records.

    Skips tasks already imported (matched by source_id).
    Priority mapping: urgent/high → high, normal → medium, low → low.
    """
    from app.integrations.clickup_client import clickup_client, PRIORITY_TO_INTERNAL

    cu_tasks = await clickup_client.get_tasks(
        request.list_id, include_closed=request.include_closed
    )

    # Fetch already-imported source IDs to avoid duplicates, scoped to this user+org
    existing_ids = {
        row[0]
        for row in db.query(Task.source_id).filter(
            Task.source == "clickup",
            Task.user_id == current_user.id,
            Task.organization_id == ctx.org_id,
            Task.is_deleted == False,
        ).all()
        if row[0]
    }

    created_ids = []
    skipped = 0

    for cu in cu_tasks:
        if cu.id in existing_ids:
            skipped += 1
            continue

        internal_priority = PRIORITY_TO_INTERNAL.get(cu.priority or "", "medium")

        task = Task(
            user_id=current_user.id,
            organization_id=ctx.org_id,
            task_text=cu.name,
            description=cu.description or None,
            status="inbox",
            bucket="today",
            priority=internal_priority,
            source="clickup",
            source_id=cu.id,
            source_context=cu.url,
        )
        db.add(task)
        db.flush()
        created_ids.append(task.id)

    db.commit()
    logger.info(
        f"ClickUp import: {len(created_ids)} created, {skipped} skipped (duplicates) "
        f"for user {current_user.id} from list {request.list_id}"
    )

    return {
        "message": f"Imported {len(created_ids)} tasks from ClickUp",
        "imported": len(created_ids),
        "skipped_duplicates": skipped,
        "task_ids": created_ids,
        "list_id": request.list_id,
    }


@router.get("/clickup/members")
async def get_clickup_members(
    current_user: User = Depends(get_current_user),
):
    """Get all members in the ClickUp workspace."""
    from app.integrations.clickup_client import clickup_client
    members = await clickup_client.get_members()
    return {
        "members": [
            {
                "id": m["user"]["id"],
                "username": m["user"].get("username"),
                "email": m["user"].get("email"),
            }
            for m in members
        ],
        "count": len(members),
    }
