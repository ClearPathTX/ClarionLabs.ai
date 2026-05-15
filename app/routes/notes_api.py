"""Phase 7 Track A1 — Inline notes API.

Endpoints:
  POST   /api/messages/{message_id}/notes   — create a note on an assistant message
  GET    /api/messages/{message_id}/notes   — list current user's notes for the message
  PATCH  /api/notes/{note_id}               — edit
  DELETE /api/notes/{note_id}               — soft delete (sets deleted_at)
  GET    /api/notes/search?q=...&project_id=... — FTS across the user's notes

All routes are per-user-scoped — author_user_id MUST match current_user.id
on read AND write. Cross-user / cross-org reads return 404 (not 403) to
avoid leaking existence.

The FTS column `message_notes.search_vector` is maintained by the
`message_notes_search_vector_trigger` trigger (see migration 163). The
search endpoint uses `to_tsquery('english', :q)` for query parsing —
callers should pre-quote / sanitize multi-word queries client-side. We
swap unsafe characters server-side as a defense.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, text
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    MessageNote,
    User,
)


router = APIRouter(tags=["notes"])
# NOTE: No `/api` prefix. nginx strips `/api/` from incoming URLs before
# forwarding to FastAPI (see templates_api.py for full context). Routes
# inside this module live under `/notes`, `/messages/{id}/notes` on the
# FastAPI side and clients hit them via `/api/notes`, `/api/messages/.../notes`.


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class NoteCreate(BaseModel):
    note_text: str = Field(..., min_length=1, max_length=10_000)


class NoteUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    note_text: Optional[str] = Field(None, min_length=1, max_length=10_000)


class NoteResponse(BaseModel):
    id: int
    message_id: int
    author_user_id: int
    note_text: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class NoteSearchHit(BaseModel):
    id: int
    message_id: int
    conversation_id: int
    note_text: str
    rank: float
    created_at: datetime
    snippet: Optional[str] = None  # FTS snippet for context


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Strip characters tsquery treats as operators that we don't want users to
# accidentally trigger. We're not parsing user-supplied operators in v1 —
# all multi-word queries are joined with `&` (AND).
_TSQ_UNSAFE = re.compile(r"[&|!():'\"<>]")


def _build_tsquery(raw: str) -> str:
    """Convert free-form user input into a defensive `&`-joined tsquery."""
    cleaned = _TSQ_UNSAFE.sub(" ", raw)
    tokens = [t for t in cleaned.split() if t]
    if not tokens:
        return ""
    return " & ".join(tokens)


def _load_message_for_user(db: Session, message_id: int, user_id: int) -> Message:
    """Return the Message if the requesting user can attach a note to it.

    A user can attach notes to any message in any conversation they own.
    Cross-user attempts return 404 to avoid leaking message existence.
    """
    row = db.query(Message).join(Conversation).filter(
        Message.id == message_id,
        Conversation.user_id == user_id,
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    return row


def _load_owned_note(db: Session, note_id: int, user_id: int) -> MessageNote:
    note = db.query(MessageNote).filter(
        MessageNote.id == note_id,
        MessageNote.author_user_id == user_id,
        MessageNote.deleted_at.is_(None),
    ).first()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return note


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post(
    "/messages/{message_id}/notes",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_note(
    message_id: int,
    body: NoteCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    msg = _load_message_for_user(db, message_id, current_user.id)
    note = MessageNote(
        organization_id=ctx.org_id or msg.organization_id,
        message_id=message_id,
        author_user_id=current_user.id,
        note_text=body.note_text,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("/messages/{message_id}/notes", response_model=List[NoteResponse])
def list_notes_for_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _load_message_for_user(db, message_id, current_user.id)  # auth check
    return db.query(MessageNote).filter(
        MessageNote.message_id == message_id,
        MessageNote.author_user_id == current_user.id,
        MessageNote.deleted_at.is_(None),
    ).order_by(desc(MessageNote.created_at)).all()


@router.patch("/notes/{note_id}", response_model=NoteResponse)
def update_note(
    note_id: int,
    body: NoteUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _load_owned_note(db, note_id, current_user.id)
    if body.note_text is not None:
        note.note_text = body.note_text
        note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    note_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _load_owned_note(db, note_id, current_user.id)
    note.deleted_at = datetime.now(timezone.utc)
    db.commit()


@router.get("/notes/search", response_model=List[NoteSearchHit])
def search_notes(
    q: str = Query(..., min_length=1, max_length=200, description="FTS query"),
    project_id: Optional[int] = Query(None, description="Restrict to one project"),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """FTS across the user's non-deleted notes. Joins through messages →
    conversations to optionally restrict by project. Returns ts_rank-ordered
    hits with a short snippet for context."""
    tsq = _build_tsquery(q)
    if not tsq:
        return []

    sql = """
        SELECT
            n.id              AS id,
            n.message_id      AS message_id,
            c.id              AS conversation_id,
            n.note_text       AS note_text,
            n.created_at      AS created_at,
            ts_rank(n.search_vector, query) AS rank,
            ts_headline('english', n.note_text, query,
                        'StartSel=<mark>,StopSel=</mark>,MaxWords=20,MinWords=5') AS snippet
          FROM message_notes n
          JOIN messages m ON m.id = n.message_id
          JOIN conversations c ON c.id = m.conversation_id,
               to_tsquery('english', :tsq) AS query
         WHERE n.author_user_id = :uid
           AND n.deleted_at IS NULL
           AND n.search_vector @@ query
    """
    params: dict = {"tsq": tsq, "uid": current_user.id, "lim": limit}
    if project_id is not None:
        sql += " AND c.project_id = :pid "
        params["pid"] = project_id
    sql += " ORDER BY rank DESC LIMIT :lim "

    try:
        rows = db.execute(text(sql), params).fetchall()
    except Exception:
        # Bad tsquery (e.g. all stopwords). Return empty rather than 500.
        return []

    return [
        NoteSearchHit(
            id=r.id,
            message_id=r.message_id,
            conversation_id=r.conversation_id,
            note_text=r.note_text,
            rank=float(r.rank or 0.0),
            created_at=r.created_at,
            snippet=r.snippet,
        )
        for r in rows
    ]
