"""
CRM Lead Notes API — powers Activity Timeline and Chatter tabs.

Supports:
- Adding notes/comments to leads
- Threaded replies
- Pinning important notes
- System-generated activity entries (status changes, assignments)
- Editing and deleting own notes
"""

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from .helpers import get_user_or_api_key, get_org_id_for_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMEnhancement, CRMLeadNote, OrganizationMember
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_VIEW


router = APIRouter(tags=["CRM - Notes"])


# =============================================================================
# SCHEMAS
# =============================================================================

class NoteCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)
    note_type: str = Field(default="comment")  # comment, call_note, follow_up
    is_pinned: bool = False
    parent_note_id: Optional[str] = None
    metadata_json: Optional[dict] = None


class NoteUpdate(BaseModel):
    content: Optional[str] = Field(None, min_length=1, max_length=10000)
    is_pinned: Optional[bool] = None


class NoteResponse(BaseModel):
    id: str
    lead_id: int
    user_id: Optional[int]
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    content: str
    note_type: str
    is_pinned: bool
    parent_note_id: Optional[str] = None
    metadata_json: Optional[dict] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    replies: List["NoteResponse"] = []

    class Config:
        from_attributes = True


class NotesListResponse(BaseModel):
    notes: List[NoteResponse]
    total: int
    has_more: bool


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/notes", response_model=NotesListResponse)
async def get_lead_notes(
    request: Request,
    lead_id: int = Path(..., description="Lead ID"),
    note_type: Optional[str] = Query(None, description="Filter by note type"),
    pinned_only: bool = Query(False, description="Show only pinned notes"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get notes for a lead, ordered newest first. Includes threaded replies."""
    org_id = get_org_id_for_user(user, db)

    # Verify lead exists and belongs to org
    lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if org_id and lead.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Query top-level notes (no parent)
    query = db.query(CRMLeadNote).filter(
        CRMLeadNote.lead_id == lead_id,
        CRMLeadNote.parent_note_id.is_(None),
    )

    if org_id:
        query = query.filter(CRMLeadNote.organization_id == org_id)

    if note_type:
        query = query.filter(CRMLeadNote.note_type == note_type)

    if pinned_only:
        query = query.filter(CRMLeadNote.is_pinned == True)

    total = query.count()

    # Pinned first, then newest
    notes = (
        query
        .order_by(CRMLeadNote.is_pinned.desc(), CRMLeadNote.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Load replies for these notes
    note_ids = [n.id for n in notes]
    replies = []
    if note_ids:
        replies = (
            db.query(CRMLeadNote)
            .filter(CRMLeadNote.parent_note_id.in_(note_ids))
            .order_by(CRMLeadNote.created_at.asc())
            .all()
        )

    replies_by_parent = {}
    for r in replies:
        replies_by_parent.setdefault(r.parent_note_id, []).append(r)

    def _to_response(note: CRMLeadNote, note_replies: list = None) -> NoteResponse:
        user_obj = note.user
        return NoteResponse(
            id=note.id,
            lead_id=note.lead_id,
            user_id=note.user_id,
            user_name=f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip() or getattr(user_obj, 'email', None) if user_obj else None,
            user_email=getattr(user_obj, 'email', None) if user_obj else None,
            content=note.content,
            note_type=note.note_type,
            is_pinned=note.is_pinned or False,
            parent_note_id=note.parent_note_id,
            metadata_json=note.metadata_json,
            created_at=note.created_at,
            updated_at=note.updated_at,
            replies=[_to_response(r) for r in (note_replies or [])],
        )

    result = [
        _to_response(n, replies_by_parent.get(n.id, []))
        for n in notes
    ]

    return NotesListResponse(
        notes=result,
        total=total,
        has_more=(page * page_size) < total,
    )


@router.post("/leads/{lead_id}/notes", response_model=NoteResponse, status_code=201)
async def create_lead_note(
    request: Request,
    lead_id: int = Path(..., description="Lead ID"),
    note_data: NoteCreate = ...,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Add a note to a lead."""
    org_id = get_org_id_for_user(user, db)

    # Verify lead
    lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if org_id and lead.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Validate parent note if replying
    if note_data.parent_note_id:
        parent = db.query(CRMLeadNote).filter(CRMLeadNote.id == note_data.parent_note_id).first()
        if not parent or parent.lead_id != lead_id:
            raise HTTPException(status_code=400, detail="Invalid parent note")

    # Restrict note_type for user-created notes
    allowed_types = {"comment", "call_note", "follow_up"}
    if note_data.note_type not in allowed_types:
        note_data.note_type = "comment"

    note = CRMLeadNote(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=note_data.content,
        note_type=note_data.note_type,
        is_pinned=note_data.is_pinned,
        parent_note_id=note_data.parent_note_id,
        metadata_json=note_data.metadata_json,
    )

    db.add(note)

    # Update lead's last_activity_at
    lead.last_activity_at = datetime.utcnow()
    if user:
        lead.last_modified_by_user_id = user.id
        lead.last_modified_at = datetime.utcnow()

    db.commit()
    db.refresh(note)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "lead_note", resource_id=note.id,
              ip_address=get_client_ip(request),
              changes={"lead_id": lead_id, "note_type": note_data.note_type})

    user_obj = note.user
    return NoteResponse(
        id=note.id,
        lead_id=note.lead_id,
        user_id=note.user_id,
        user_name=f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip() or getattr(user_obj, 'email', None) if user_obj else None,
        user_email=getattr(user_obj, 'email', None) if user_obj else None,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned or False,
        parent_note_id=note.parent_note_id,
        metadata_json=note.metadata_json,
        created_at=note.created_at,
        updated_at=note.updated_at,
        replies=[],
    )


@router.patch("/leads/{lead_id}/notes/{note_id}", response_model=NoteResponse)
async def update_lead_note(
    request: Request,
    lead_id: int = Path(...),
    note_id: str = Path(...),
    note_data: NoteUpdate = ...,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Edit a note. Users can only edit their own notes (unless admin)."""
    org_id = get_org_id_for_user(user, db)

    note = db.query(CRMLeadNote).filter(
        CRMLeadNote.id == note_id,
        CRMLeadNote.lead_id == lead_id,
    ).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if org_id and note.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Only note author or admin can edit content
    if note_data.content is not None:
        if user and note.user_id != user.id and getattr(user, 'role', '') != 'admin':
            raise HTTPException(status_code=403, detail="Can only edit your own notes")
        note.content = note_data.content

    if note_data.is_pinned is not None:
        note.is_pinned = note_data.is_pinned

    note.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(note)

    user_obj = note.user
    return NoteResponse(
        id=note.id,
        lead_id=note.lead_id,
        user_id=note.user_id,
        user_name=f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip() or getattr(user_obj, 'email', None) if user_obj else None,
        user_email=getattr(user_obj, 'email', None) if user_obj else None,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned or False,
        parent_note_id=note.parent_note_id,
        metadata_json=note.metadata_json,
        created_at=note.created_at,
        updated_at=note.updated_at,
        replies=[],
    )


@router.delete("/leads/{lead_id}/notes/{note_id}", status_code=204)
async def delete_lead_note(
    request: Request,
    lead_id: int = Path(...),
    note_id: str = Path(...),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a note. Users can only delete their own notes (unless admin)."""
    org_id = get_org_id_for_user(user, db)

    note = db.query(CRMLeadNote).filter(
        CRMLeadNote.id == note_id,
        CRMLeadNote.lead_id == lead_id,
    ).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if org_id and note.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    if user and note.user_id != user.id and getattr(user, 'role', '') != 'admin':
        raise HTTPException(status_code=403, detail="Can only delete your own notes")

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "lead_note", resource_id=note.id,
              ip_address=get_client_ip(request))

    db.delete(note)
    db.commit()


# =============================================================================
# TEAM MEMBERS (for lead assignment dropdown)
# =============================================================================

class TeamMemberResponse(BaseModel):
    user_id: int
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: str

    class Config:
        from_attributes = True


@router.get("/team", response_model=List[TeamMemberResponse])
async def get_team_members(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get organization team members for lead assignment dropdown."""
    org_id = get_org_id_for_user(user, db)
    if not org_id:
        return []

    members = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.organization_id == org_id)
        .all()
    )

    result = []
    for m in members:
        u = db.query(User).filter(User.id == m.user_id).first()
        if u and u.is_active:
            result.append(TeamMemberResponse(
                user_id=u.id,
                email=u.email,
                first_name=getattr(u, 'first_name', None),
                last_name=getattr(u, 'last_name', None),
                role=m.role or 'member',
            ))

    return result
