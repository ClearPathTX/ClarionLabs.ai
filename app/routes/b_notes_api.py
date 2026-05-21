"""B Notes — per-user floating notepad CRUD.

Endpoints (under nginx-stripped `/api`):
  GET    /b-notes              — list current user's notes (newest updated first)
  POST   /b-notes              — create a new note
  GET    /b-notes/{note_id}    — read a single note
  PATCH  /b-notes/{note_id}    — update title and/or body
  DELETE /b-notes/{note_id}    — soft delete (sets deleted_at)

All routes are per-user-scoped. Cross-user reads return 404 to avoid
leaking note existence. Organization scoping comes from TenantContext.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import BNote, User


router = APIRouter(tags=["b-notes"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class BNoteCreate(BaseModel):
    title: Optional[str] = Field(default="Untitled", max_length=200)
    body: Optional[str] = Field(default="", max_length=200_000)


class BNoteUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    title: Optional[str] = Field(None, max_length=200)
    body: Optional[str] = Field(None, max_length=200_000)


class BNoteResponse(BaseModel):
    id: int
    title: str
    body: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_owned_note(db: Session, note_id: int, user_id: int) -> BNote:
    note = db.query(BNote).filter(
        BNote.id == note_id,
        BNote.author_user_id == user_id,
        BNote.deleted_at.is_(None),
    ).first()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return note


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/b-notes", response_model=List[BNoteResponse])
def list_b_notes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(BNote).filter(
        BNote.author_user_id == current_user.id,
        BNote.deleted_at.is_(None),
    ).order_by(desc(BNote.updated_at)).all()


@router.post("/b-notes", response_model=BNoteResponse, status_code=status.HTTP_201_CREATED)
def create_b_note(
    body: BNoteCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    note = BNote(
        organization_id=ctx.org_id or "00000000-0000-4000-a000-000000000001",
        author_user_id=current_user.id,
        title=(body.title or "Untitled").strip() or "Untitled",
        body=body.body or "",
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("/b-notes/{note_id}", response_model=BNoteResponse)
def get_b_note(
    note_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _load_owned_note(db, note_id, current_user.id)


@router.patch("/b-notes/{note_id}", response_model=BNoteResponse)
def update_b_note(
    note_id: int,
    body: BNoteUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _load_owned_note(db, note_id, current_user.id)
    if body.title is not None:
        note.title = body.title.strip() or "Untitled"
    if body.body is not None:
        note.body = body.body
    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/b-notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_b_note(
    note_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _load_owned_note(db, note_id, current_user.id)
    note.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return None
