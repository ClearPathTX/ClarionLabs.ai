"""
B.E.N. Team API - Team collaboration and notes endpoints

Contains endpoints for:
- GET /team/members - List team members
- GET/PATCH /eligibility/checks/{check_id}/team - Team assignment management
- GET/POST/PATCH/DELETE notes endpoints for check collaboration
"""
import uuid
from datetime import datetime
from typing import List

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BenEligibilityCheck,
    BenCheckHistory,
    BenCheckNote,
    User,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.models.ben_schemas import (
    CheckNoteCreate,
    CheckNoteUpdate,
    CheckNoteResponse,
    CheckAssignmentUpdate,
    TeamMemberInfo,
    CheckTeamInfo,
)

router = APIRouter(tags=["B.E.N. - Team"])


# =============================================================================
# TEAM FEATURE ENDPOINTS
# =============================================================================

@router.get("/team/members", response_model=List[TeamMemberInfo])
async def get_team_members(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get list of team members for assignment dropdowns."""
    users = db.query(User).filter(User.is_active == True).all()
    return [
        TeamMemberInfo(
            id=str(user.id),
            full_name=user.full_name,
            email=user.email,
        )
        for user in users
    ]


def _validate_check_id(check_id: str) -> None:
    """Raise 404 immediately if check_id is not a valid UUID, preventing a DB cast error."""
    try:
        uuid.UUID(check_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")


@router.get("/eligibility/checks/{check_id}/team", response_model=CheckTeamInfo)
async def get_check_team_info(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get team-related info for an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    notes_count = db.query(BenCheckNote).filter(BenCheckNote.check_id == check_id).count()
    assignee_name = None
    if check.assigned_to:
        assignee = db.query(User).filter(User.id == check.assigned_to).first()
        if assignee:
            assignee_name = assignee.full_name or assignee.email

    return CheckTeamInfo(
        assigned_to=check.assigned_to,
        assignee_name=assignee_name,
        priority=check.priority or "normal",
        workflow_status=check.workflow_status or "new",
        tags=check.tags or [],
        due_date=check.due_date,
        internal_notes=check.internal_notes,
        notes_count=notes_count,
        last_activity_at=check.last_activity_at,
    )


@router.patch("/eligibility/checks/{check_id}/team", response_model=CheckTeamInfo)
async def update_check_team_info(
    check_id: str,
    update: CheckAssignmentUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update team assignment and workflow status for an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    # Update fields if provided
    if update.assigned_to is not None:
        check.assigned_to = update.assigned_to if update.assigned_to else None
    if update.priority is not None:
        if update.priority not in ["urgent", "high", "normal", "low"]:
            raise HTTPException(status_code=400, detail="Invalid priority value")
        check.priority = update.priority
    if update.workflow_status is not None:
        valid_statuses = ["new", "in_review", "pending_auth", "approved", "denied", "completed"]
        if update.workflow_status not in valid_statuses:
            raise HTTPException(status_code=400, detail="Invalid workflow status")
        check.workflow_status = update.workflow_status
    if update.tags is not None:
        check.tags = update.tags
    if update.due_date is not None:
        check.due_date = update.due_date
    if update.internal_notes is not None:
        check.internal_notes = update.internal_notes

    check.last_activity_at = datetime.utcnow()

    # Add history entry
    history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="team_updated",
        details=update.model_dump(exclude_none=True),
        organization_id=ctx.org_id,
    )
    db.add(history)
    db.commit()

    return await get_check_team_info(check_id, db, ctx)


@router.get("/eligibility/checks/{check_id}/notes", response_model=List[CheckNoteResponse])
async def get_check_notes(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get all notes for an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    notes = db.query(BenCheckNote).filter(
        BenCheckNote.check_id == check_id
    ).order_by(
        BenCheckNote.is_pinned.desc(),
        BenCheckNote.created_at.desc()
    ).all()

    result = []
    for note in notes:
        user_name = None
        if note.user_id:
            user = db.query(User).filter(User.id == note.user_id).first()
            if user:
                user_name = user.full_name or user.email

        result.append(CheckNoteResponse(
            id=note.id,
            check_id=note.check_id,
            user_id=note.user_id,
            user_name=user_name,
            content=note.content,
            note_type=note.note_type,
            is_pinned=note.is_pinned,
            parent_note_id=note.parent_note_id,
            created_at=note.created_at,
            updated_at=note.updated_at,
        ))

    return result


@router.post("/eligibility/checks/{check_id}/notes", response_model=CheckNoteResponse)
async def add_check_note(
    check_id: str,
    note: CheckNoteCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Add a note to an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    user_id = str(ctx.user.id)

    new_note = BenCheckNote(
        id=str(uuid.uuid4()),
        check_id=check_id,
        user_id=user_id,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned,
        parent_note_id=note.parent_note_id,
        organization_id=ctx.org_id,
    )
    db.add(new_note)

    # Update last activity
    check.last_activity_at = datetime.utcnow()

    # Add history entry
    history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="note_added",
        performed_by=user_id,
        organization_id=ctx.org_id,
    )
    db.add(history)
    db.commit()

    user_name = ctx.user.full_name or ctx.user.email

    return CheckNoteResponse(
        id=new_note.id,
        check_id=new_note.check_id,
        user_id=new_note.user_id,
        user_name=user_name,
        content=new_note.content,
        note_type=new_note.note_type,
        is_pinned=new_note.is_pinned,
        parent_note_id=new_note.parent_note_id,
        created_at=new_note.created_at,
        updated_at=new_note.updated_at,
    )


@router.patch("/eligibility/checks/{check_id}/notes/{note_id}", response_model=CheckNoteResponse)
async def update_check_note(
    check_id: str,
    note_id: str,
    update: CheckNoteUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update a note on an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    note = db.query(BenCheckNote).filter(
        BenCheckNote.id == note_id,
        BenCheckNote.check_id == check_id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

    if update.content is not None:
        note.content = update.content
    if update.is_pinned is not None:
        note.is_pinned = update.is_pinned

    note.updated_at = datetime.utcnow()
    db.commit()

    user_name = None
    if note.user_id:
        user = db.query(User).filter(User.id == note.user_id).first()
        if user:
            user_name = user.full_name or user.email

    return CheckNoteResponse(
        id=note.id,
        check_id=note.check_id,
        user_id=note.user_id,
        user_name=user_name,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned,
        parent_note_id=note.parent_note_id,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.delete("/eligibility/checks/{check_id}/notes/{note_id}")
async def delete_check_note(
    check_id: str,
    note_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Delete a note from an eligibility check."""
    _validate_check_id(check_id)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    note = db.query(BenCheckNote).filter(
        BenCheckNote.id == note_id,
        BenCheckNote.check_id == check_id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

    db.delete(note)
    db.commit()

    return {"status": "deleted", "note_id": note_id}
