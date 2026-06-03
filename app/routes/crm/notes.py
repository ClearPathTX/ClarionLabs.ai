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
from app.models.crm_models import CRMLead, CRMContact, CRMNote
from app.models.sqlalchemy_models import User, OrganizationMember
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_VIEW


router = APIRouter(tags=["CRM - Notes"])


# =============================================================================
# SCHEMAS
# =============================================================================

class NoteCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)
    note_type: str = Field(default="comment")  # comment, call_note, follow_up, prescreen, pitch_note, mh_prescreen
    is_pinned: bool = False
    parent_note_id: Optional[str] = None
    metadata_json: Optional[dict] = None


class NoteUpdate(BaseModel):
    content: Optional[str] = Field(None, min_length=1, max_length=10000)
    is_pinned: Optional[bool] = None


class NoteResponse(BaseModel):
    id: str
    lead_id: Optional[int] = None
    contact_id: Optional[str] = None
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
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get notes for a lead, ordered newest first. Includes threaded replies."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    # Query top-level notes (no parent)
    query = db.query(CRMNote).filter(
        CRMNote.lead_id == lead_id,
        CRMNote.parent_note_id.is_(None),
    )

    if org_id:
        query = query.filter(CRMNote.organization_id == org_id)

    if note_type:
        query = query.filter(CRMNote.note_type == note_type)

    if pinned_only:
        query = query.filter(CRMNote.is_pinned == True)

    total = query.count()

    # Pinned first, then newest
    notes = (
        query
        .order_by(CRMNote.is_pinned.desc(), CRMNote.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Load replies for these notes
    note_ids = [n.id for n in notes]
    replies = []
    if note_ids:
        replies = (
            db.query(CRMNote)
            .filter(CRMNote.parent_note_id.in_(note_ids))
            .order_by(CRMNote.created_at.asc())
            .all()
        )

    replies_by_parent = {}
    for r in replies:
        replies_by_parent.setdefault(r.parent_note_id, []).append(r)

    def _to_response(note: CRMNote, note_replies: list = None) -> NoteResponse:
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
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Add a note to a lead."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    # Validate parent note if replying
    if note_data.parent_note_id:
        parent = db.query(CRMNote).filter(CRMNote.id == note_data.parent_note_id).first()
        if not parent or parent.lead_id != lead_id:
            raise HTTPException(status_code=400, detail="Invalid parent note")

    # Restrict note_type for user-created notes
    allowed_types = {"comment", "call_note", "follow_up", "prescreen", "pitch_note", "mh_prescreen"}
    if note_data.note_type not in allowed_types:
        note_data.note_type = "comment"

    # Pitch note: require pitcher_name at minimum, log if other fields are absent
    if note_data.note_type == "pitch_note":
        meta = note_data.metadata_json or {}
        if not meta.get("pitcher_name"):
            raise HTTPException(
                status_code=422,
                detail="Pitch notes require metadata field: pitcher_name",
            )

    note = CRMNote(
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
    db.flush()  # Assign ID so audit + mentions can reference it

    # Update lead's last_activity_at
    lead.last_activity_at = datetime.utcnow()
    if user:
        lead.last_modified_by_user_id = user.id
        lead.last_modified_at = datetime.utcnow()

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "lead_note", resource_id=note.id,
              ip_address=get_client_ip(request),
              changes={"lead_id": lead_id, "note_type": note_data.note_type})

    # Parse @mentions and create notification rows (all in same transaction)
    if org_id and note_data.content:
        try:
            from app.services.mention_service import parse_and_notify_mentions
            sender_name = user.full_name if user else "System"
            parse_and_notify_mentions(
                db, org_id, note_data.content, sender_name,
                extra_data={"lead_id": lead_id, "note_id": note.id, "note_type": note_data.note_type},
            )
        except Exception as e:
            logger.warning(f"Mention notification failed: {e}")

    # Pitch note → notify managers + log a system note tracking the outcome
    if note_data.note_type == "pitch_note" and org_id:
        outcome = (note_data.metadata_json or {}).get("pitch_outcome", "submitted")
        try:
            from app.services.crm_notification_service import notify_managers
            lead_name = lead.contact_name or lead.patient_name or f"Prospect #{lead_id}"
            pitcher = (note_data.metadata_json or {}).get("pitcher_name", "Unknown")
            notify_managers(
                db, org_id, "pitch_note_complete",
                title=f"Pitch Note: {lead_name}",
                message=f"{pitcher} logged a pitch note for {lead_name} — outcome: {outcome}",
                extra_data={"lead_id": lead_id, "note_id": note.id, "pitch_outcome": outcome},
            )
        except Exception as e:
            logger.warning(f"Pitch note notification failed: {e}")

        # System note on the timeline for clean audit trail (managers + reps both see it)
        if outcome in ("successful", "unsuccessful"):
            try:
                system_note = CRMNote(
                    id=str(uuid.uuid4()),
                    organization_id=org_id,
                    lead_id=lead_id,
                    user_id=user.id if user else None,
                    content=f"Pitch outcome: {outcome}",
                    note_type="system",
                )
                db.add(system_note)
            except Exception as e:
                logger.warning(f"Pitch outcome system note failed: {e}")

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


@router.patch("/leads/{lead_id}/notes/{note_id}", response_model=NoteResponse)
async def update_lead_note(
    request: Request,
    lead_id: int = Path(...),
    note_id: str = Path(...),
    note_data: NoteUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Edit a note. Users can only edit their own notes (unless admin)."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    note = db.query(CRMNote).filter(
        CRMNote.id == note_id,
        CRMNote.lead_id == lead_id,
    ).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if org_id and note.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Facility scope check via the parent lead (Epic 12 Phase 3.7).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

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
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Delete a note. Users can only delete their own notes (unless admin).

    Soft-delete semantics for parents with replies (Bundle 7.11):
      - If the note has children (replies hanging off parent_note_id), we
        convert it to a tombstone (note_type='deleted', content cleared,
        metadata_json wiped) rather than hard-deleting. Replies stay
        intact and read as "Reply to [deleted comment]" on the frontend,
        matching the Slack convention QA preferred over CASCADE.
      - Standalone notes and replies themselves are hard-deleted.
    The decision is made server-side so any client (web, future mobile,
    API consumers) gets the same behaviour without needing to coordinate.
    """
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    # Facility scope check via the parent lead (Epic 12 Phase 3.7).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

    note = db.query(CRMNote).filter(
        CRMNote.id == note_id,
        CRMNote.lead_id == lead_id,
    ).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    if org_id and note.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    if user and note.user_id != user.id and getattr(user, 'role', '') != 'admin':
        raise HTTPException(status_code=403, detail="Can only delete your own notes")

    # Check for live replies before deciding hard vs soft delete.
    has_replies = (
        db.query(CRMNote)
        .filter(CRMNote.parent_note_id == note.id)
        .first()
        is not None
    )

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "lead_note", resource_id=note.id,
              ip_address=get_client_ip(request),
              changes={"soft_delete": has_replies})

    if has_replies:
        # Tombstone — preserve the row so reply threads remain coherent.
        note.note_type = "deleted"
        note.content = "[deleted]"
        note.metadata_json = None
        note.is_pinned = False
        note.updated_at = datetime.utcnow()
        db.commit()
    else:
        db.delete(note)
        db.commit()


# =============================================================================
# CONTACT-SCOPED NOTE ENDPOINTS
# =============================================================================

def _note_to_response(note: CRMNote, note_replies: list = None) -> NoteResponse:
    """Convert a CRMNote to a NoteResponse."""
    user_obj = note.user
    return NoteResponse(
        id=note.id,
        lead_id=note.lead_id,
        contact_id=note.contact_id,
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
        replies=[_note_to_response(r) for r in (note_replies or [])],
    )


@router.get("/contacts/{contact_id}/notes", response_model=NotesListResponse)
async def get_contact_notes(
    request: Request,
    contact_id: str = Path(..., description="Contact ID"),
    note_type: Optional[str] = Query(None),
    pinned_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get notes for a nurture contact."""
    org_id = get_org_id_for_user(user, app_db)
    get_contact_or_403(contact_id, org_id, db)

    query = db.query(CRMNote).filter(
        CRMNote.contact_id == contact_id,
        CRMNote.parent_note_id.is_(None),
    )

    if org_id:
        query = query.filter(CRMNote.organization_id == org_id)
    if note_type:
        query = query.filter(CRMNote.note_type == note_type)
    if pinned_only:
        query = query.filter(CRMNote.is_pinned == True)

    total = query.count()

    notes = (
        query
        .order_by(CRMNote.is_pinned.desc(), CRMNote.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Load replies
    note_ids = [n.id for n in notes]
    replies = []
    if note_ids:
        replies = (
            db.query(CRMNote)
            .filter(CRMNote.parent_note_id.in_(note_ids))
            .order_by(CRMNote.created_at.asc())
            .all()
        )
    replies_by_parent = {}
    for r in replies:
        replies_by_parent.setdefault(r.parent_note_id, []).append(r)

    result = [_note_to_response(n, replies_by_parent.get(n.id, [])) for n in notes]

    return NotesListResponse(notes=result, total=total, has_more=(page * page_size) < total)


@router.post("/contacts/{contact_id}/notes", response_model=NoteResponse, status_code=201)
async def create_contact_note(
    request: Request,
    contact_id: str = Path(...),
    note_data: NoteCreate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Add a note to a nurture contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db)

    # Validate parent note if replying
    if note_data.parent_note_id:
        parent = db.query(CRMNote).filter(CRMNote.id == note_data.parent_note_id).first()
        if not parent or parent.contact_id != contact_id:
            raise HTTPException(status_code=400, detail="Invalid parent note")

    allowed_types = {"comment", "call_note", "follow_up", "prescreen", "pitch_note", "mh_prescreen"}
    if note_data.note_type not in allowed_types:
        note_data.note_type = "comment"

    note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=contact.organization_id,
        contact_id=contact_id,
        user_id=user.id if user else None,
        content=note_data.content,
        note_type=note_data.note_type,
        is_pinned=note_data.is_pinned,
        parent_note_id=note_data.parent_note_id,
        metadata_json=note_data.metadata_json,
    )

    db.add(note)

    # Update contact activity
    contact.last_activity_at = datetime.utcnow()
    contact.activity_count = (contact.activity_count or 0) + 1

    db.commit()
    db.refresh(note)

    # Fire @mention notifications (same pattern as lead notes)
    if org_id and note_data.content:
        try:
            from app.services.mention_service import parse_and_notify_mentions
            sender_name = user.full_name if user else "System"
            parse_and_notify_mentions(
                db, org_id, note_data.content, sender_name,
                extra_data={"contact_id": contact_id, "note_id": note.id, "note_type": note_data.note_type},
            )
        except Exception:
            pass

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "contact_note", resource_id=note.id,
              ip_address=get_client_ip(request),
              changes={"contact_id": contact_id, "note_type": note_data.note_type})

    return _note_to_response(note)


# =============================================================================
# RECENT PITCH NOTES (cross-lead, for Seller Hub dashboard)
# =============================================================================

class PitchNoteSummary(BaseModel):
    id: str
    lead_id: Optional[int] = None
    lead_name: Optional[str] = None
    pitcher_name: Optional[str] = None
    pitch_outcome: Optional[str] = None
    content: str
    created_at: datetime
    user_name: Optional[str] = None


class RecentPitchNotesResponse(BaseModel):
    notes: List[PitchNoteSummary]
    total: int


@router.get("/pitch-notes/recent", response_model=RecentPitchNotesResponse)
async def get_recent_pitch_notes(
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get recent pitch notes across all leads for the org (Seller Hub dashboard).

    Manager-only: pitch notes are a closer-coaching tool; reps shouldn't see
    each other's pitches in aggregate.
    """
    from app.models.crm_models import CRMLead
    from .helpers import require_role

    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return RecentPitchNotesResponse(notes=[], total=0)

    require_role(user, org_id, app_db, min_role='admin')

    query = db.query(CRMNote).filter(
        CRMNote.organization_id == org_id,
        CRMNote.note_type == "pitch_note",
    )

    total = query.count()

    notes = (
        query
        .order_by(CRMNote.created_at.desc())
        .limit(limit)
        .all()
    )

    # Batch-load lead names
    lead_ids = {n.lead_id for n in notes if n.lead_id}
    lead_map = {}
    if lead_ids:
        leads = db.query(CRMLead.id, CRMLead.contact_name, CRMLead.patient_name).filter(
            CRMLead.id.in_(lead_ids)
        ).all()
        lead_map = {l.id: l.contact_name or l.patient_name or f"Prospect #{l.id}" for l in leads}

    result = []
    for n in notes:
        meta = n.metadata_json or {}
        user_obj = n.user
        result.append(PitchNoteSummary(
            id=n.id,
            lead_id=n.lead_id,
            lead_name=lead_map.get(n.lead_id),
            pitcher_name=meta.get("pitcher_name"),
            pitch_outcome=meta.get("pitch_outcome"),
            content=n.content[:200],
            created_at=n.created_at,
            user_name=(
                f"{getattr(user_obj, 'first_name', '') or ''} {getattr(user_obj, 'last_name', '') or ''}".strip()
                or getattr(user_obj, 'email', None)
            ) if user_obj else None,
        ))

    return RecentPitchNotesResponse(notes=result, total=total)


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
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get organization team members for lead assignment dropdown."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []

    members = (
        app_db.query(OrganizationMember)
        .filter(OrganizationMember.organization_id == org_id)
        .all()
    )

    result = []
    for m in members:
        u = app_db.query(User).filter(User.id == m.user_id).first()
        if u and u.is_active:
            result.append(TeamMemberResponse(
                user_id=u.id,
                email=u.email,
                first_name=getattr(u, 'first_name', None),
                last_name=getattr(u, 'last_name', None),
                role=m.role or 'member',
            ))

    return result
