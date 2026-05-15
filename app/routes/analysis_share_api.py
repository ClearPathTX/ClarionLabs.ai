"""Phase 10 Track A1 — analysis share-link API.

Two surfaces:

1. Authenticated CRUD on the share links the current user owns:
     POST   /api/messages/{message_id}/share-links     — generate a token
     GET    /api/messages/{message_id}/share-links     — list active for this message
     PATCH  /api/shared-links/{id}/revoke              — revoke

2. Public route that anyone-with-link can hit (no auth header):
     GET    /api/shared/analysis/{token}               — render assistant message + blocks read-only

The public route lives under the same router for routing simplicity but is
gated explicitly on `share_token` rather than auth — it must NOT depend on
`get_current_user`.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    AnalysisShareLink,
    Conversation,
    Message,
    User,
)


router = APIRouter(tags=["analysis-share"])
# NOTE: No `/api` prefix. nginx strips `/api/` from incoming URLs before
# forwarding to FastAPI (see templates_api.py for full context). Routes
# inside this module live under `/messages/{id}/share-links`,
# `/shared-links/{id}/revoke`, `/shared/analysis/{token}` on the FastAPI
# side and clients hit them via `/api/messages/.../share-links` etc.


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ShareLinkCreate(BaseModel):
    """Optional expiry — None = never expires."""
    expires_at: Optional[datetime] = None


class ShareLinkResponse(BaseModel):
    id: int
    message_id: int
    conversation_id: int
    share_token: str
    created_by_user_id: Optional[int]
    created_at: datetime
    expires_at: Optional[datetime]
    revoked_at: Optional[datetime]
    view_count: int
    last_viewed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class SharedAnalysisResponse(BaseModel):
    """Public-route payload. Renders the assistant message + blocks read-only.

    Mirrors the slice of `Message` the frontend's block renderer needs. We do
    NOT expose user identifiers, conversation tags, or anything else that
    could enable enumeration.
    """
    message_id: int
    role: str
    content: str
    data_summary: Optional[dict] = None
    recommendations: Optional[list] = None
    methodology_callouts: Optional[list] = None
    confidence_reasoning: Optional[dict] = None
    time_window: Optional[dict] = None
    created_at: datetime
    # Conversation title is helpful context; the org name and brand styling
    # let the recipient know "this is from ClarionLabs at <Org>".
    conversation_title: str
    # The thread's project context, if any — also nice context for the
    # recipient. Both are truncated to ~120 chars to avoid leaking long
    # internal docs.
    project_name: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_owned_message(db: Session, message_id: int, user_id: int) -> Message:
    """Load a message the requesting user is allowed to share. We require
    the user to OWN the conversation that contains the message — sharing
    a teammate's analysis isn't a feature in v1 (could leak unexpectedly).
    """
    msg = db.query(Message).join(Conversation).filter(
        Message.id == message_id,
        Conversation.user_id == user_id,
    ).first()
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found",
        )
    return msg


def _load_link_owned_by_user(
    db: Session, link_id: int, user_id: int
) -> AnalysisShareLink:
    """Load a share link the requesting user owns. Author-only edit/revoke."""
    link = db.query(AnalysisShareLink).filter(
        AnalysisShareLink.id == link_id,
        AnalysisShareLink.created_by_user_id == user_id,
    ).first()
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Share link not found",
        )
    return link


def _is_link_active(link: AnalysisShareLink) -> bool:
    """A link is active iff not revoked AND (no expiry OR expiry in future)."""
    if link.revoked_at is not None:
        return False
    if link.expires_at is not None and link.expires_at <= datetime.now(timezone.utc):
        return False
    return True


# ---------------------------------------------------------------------------
# Authenticated CRUD
# ---------------------------------------------------------------------------

@router.post(
    "/messages/{message_id}/share-links",
    response_model=ShareLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_share_link(
    message_id: int,
    body: Optional[ShareLinkCreate] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Generate a fresh share token for an assistant message you own.

    Multiple links per message are allowed — useful for distributing the same
    analysis to different audiences with different expiries (or revoking one
    independently). The token is `secrets.token_urlsafe(32)` (~256 bits).
    """
    msg = _load_owned_message(db, message_id, current_user.id)
    if msg.role != "assistant":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only assistant messages can be shared",
        )

    expires_at = (body.expires_at if body else None)
    if expires_at is not None and expires_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="expires_at must be in the future",
        )

    link = AnalysisShareLink(
        organization_id=ctx.org_id or msg.organization_id,
        message_id=msg.id,
        conversation_id=msg.conversation_id,
        share_token=secrets.token_urlsafe(32),
        created_by_user_id=current_user.id,
        expires_at=expires_at,
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return link


@router.get(
    "/messages/{message_id}/share-links",
    response_model=List[ShareLinkResponse],
)
def list_share_links_for_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List the requesting user's share links for this message. Returns both
    active and revoked/expired so the management UI can show a full audit."""
    _load_owned_message(db, message_id, current_user.id)  # auth check
    return (
        db.query(AnalysisShareLink)
        .filter(
            AnalysisShareLink.message_id == message_id,
            AnalysisShareLink.created_by_user_id == current_user.id,
        )
        .order_by(desc(AnalysisShareLink.created_at))
        .all()
    )


@router.patch(
    "/shared-links/{link_id}/revoke",
    response_model=ShareLinkResponse,
)
def revoke_share_link(
    link_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke a share link. Idempotent — re-revoking is a no-op."""
    link = _load_link_owned_by_user(db, link_id, current_user.id)
    if link.revoked_at is None:
        link.revoked_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(link)
    return link


# ---------------------------------------------------------------------------
# Public route — no auth
# ---------------------------------------------------------------------------

@router.get(
    "/shared/analysis/{token}",
    response_model=SharedAnalysisResponse,
)
def get_shared_analysis(
    token: str = Path(..., min_length=20, max_length=64),
    db: Session = Depends(get_db),
):
    """Public route. Anyone with the token can view the shared analysis.

    Returns 404 (not 401/403) on revoked / expired / not-found / non-assistant
    so an attacker scraping random tokens can't distinguish "exists but you
    can't see it" from "doesn't exist."
    """
    link = (
        db.query(AnalysisShareLink)
        .filter(AnalysisShareLink.share_token == token)
        .first()
    )
    if link is None or not _is_link_active(link):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    msg = (
        db.query(Message)
        .filter(Message.id == link.message_id)
        .first()
    )
    if msg is None or msg.role != "assistant":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    conv = (
        db.query(Conversation)
        .filter(Conversation.id == link.conversation_id)
        .first()
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    project_name: Optional[str] = None
    if conv.project_id is not None and conv.project is not None:
        project_name = (conv.project.name or "")[:120]

    # Bump view_count + touch last_viewed_at. We keep this best-effort —
    # if it fails, the public view still returns successfully.
    try:
        link.view_count = (link.view_count or 0) + 1
        link.last_viewed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()

    title = (conv.title or "Shared analysis")[:120]

    return SharedAnalysisResponse(
        message_id=msg.id,
        role=msg.role,
        content=msg.content or "",
        data_summary=msg.data_summary,
        recommendations=msg.recommendations,
        methodology_callouts=msg.methodology_callouts,
        confidence_reasoning=msg.confidence_reasoning,
        time_window=msg.time_window,
        created_at=msg.created_at,
        conversation_title=title,
        project_name=project_name,
    )
