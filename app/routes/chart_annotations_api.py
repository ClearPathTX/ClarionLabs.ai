"""Phase 8 Track A1 — chart annotations API.

Endpoints:
  POST   /api/chart-annotations                        — create
  GET    /api/chart-annotations                        — list (org-scoped)
  GET    /api/chart-annotations/for-window             — bulk-fetch overlapping a chart's window
  GET    /api/chart-annotations/{id}                   — detail
  PATCH  /api/chart-annotations/{id}                   — edit (own only)
  DELETE /api/chart-annotations/{id}                   — soft delete (own only)

All routes are org-scoped. Annotations are visible to anyone in the same org
(operational context is shared) but only the author can edit/delete their
own. Cross-org reads return 404 (not 403) to avoid leaking existence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, or_, and_
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    ChartAnnotation,
    User,
    CHART_ANNOTATION_CATEGORIES,
)


router = APIRouter(prefix="/chart-annotations", tags=["chart-annotations"])
# NOTE: No `/api` segment in the prefix. nginx strips `/api/` from
# incoming URLs before forwarding to FastAPI (see templates_api.py for
# the full story), so registering under `/chart-annotations` is the
# correct backend path. Clients still hit `/api/chart-annotations`.


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class AnnotationCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=10_000)
    starts_at: datetime
    ends_at: Optional[datetime] = None
    platform: Optional[str] = Field(None, max_length=20)
    entity_type: Optional[str] = Field(None, max_length=50)
    entity_id: Optional[str] = Field(None, max_length=100)
    category: str = Field("other", max_length=20)

    @field_validator("category")
    @classmethod
    def _category(cls, v: str) -> str:
        if v not in CHART_ANNOTATION_CATEGORIES:
            raise ValueError(
                f"category must be one of {list(CHART_ANNOTATION_CATEGORIES)}"
            )
        return v

    @field_validator("ends_at")
    @classmethod
    def _ends_after_starts(cls, v: Optional[datetime], info) -> Optional[datetime]:
        if v is None:
            return v
        starts = info.data.get("starts_at")
        if starts is not None and v < starts:
            raise ValueError("ends_at must be >= starts_at")
        return v


class AnnotationUpdate(BaseModel):
    """Partial update — every field optional. Unknown keys rejected."""
    model_config = {"extra": "forbid"}
    label: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=10_000)
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    platform: Optional[str] = Field(None, max_length=20)
    entity_type: Optional[str] = Field(None, max_length=50)
    entity_id: Optional[str] = Field(None, max_length=100)
    category: Optional[str] = None

    @field_validator("category")
    @classmethod
    def _category(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in CHART_ANNOTATION_CATEGORIES:
            raise ValueError(
                f"category must be one of {list(CHART_ANNOTATION_CATEGORIES)}"
            )
        return v


class AnnotationResponse(BaseModel):
    id: int
    author_user_id: int
    # Human-readable author name resolved server-side. Falls back to
    # "User #<id>" when no name fields are populated on the user row.
    # Frontend renders this directly in the AnnotationPopover so we
    # never have to expose the raw id in the UI.
    author_name: str
    label: str
    description: Optional[str]
    starts_at: datetime
    ends_at: Optional[datetime]
    platform: Optional[str]
    entity_type: Optional[str]
    entity_id: Optional[str]
    category: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


def _resolve_author_name(db: Session, user_id: int) -> str:
    """Return the author's display name. Prefers `full_name`, falls back
    to `"first last"`, then to `"User #<id>"`. Single query per call;
    callers that fetch many annotations should batch via the helper
    below."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        return f"User #{user_id}"
    return _format_user_display_name(user)


def _format_user_display_name(user: User) -> str:
    """Best-effort display name from a User row."""
    full = (getattr(user, "full_name", None) or "").strip()
    if full:
        return full
    first = (getattr(user, "first_name", None) or "").strip()
    last = (getattr(user, "last_name", None) or "").strip()
    if first or last:
        return f"{first} {last}".strip()
    email = (getattr(user, "email", None) or "").strip()
    if email:
        # Use the local-part as a fallback handle so the popover doesn't
        # surface a raw email if the user hasn't set a name.
        return email.split("@")[0]
    return f"User #{user.id}"


def _batch_author_names(db: Session, user_ids: List[int]) -> dict[int, str]:
    """Resolve many author names in one query. Returns id → display
    name; missing ids map to `"User #<id>"`."""
    if not user_ids:
        return {}
    unique = list({uid for uid in user_ids if uid is not None})
    rows = db.query(User).filter(User.id.in_(unique)).all()
    by_id = {u.id: _format_user_display_name(u) for u in rows}
    # Fill any missing with the fallback.
    for uid in unique:
        by_id.setdefault(uid, f"User #{uid}")
    return by_id


def _to_response(
    ann: ChartAnnotation, author_name: str
) -> "AnnotationResponse":
    """Build a response model from an ORM row + a pre-resolved name."""
    return AnnotationResponse(
        id=ann.id,
        author_user_id=ann.author_user_id,
        author_name=author_name,
        label=ann.label,
        description=ann.description,
        starts_at=ann.starts_at,
        ends_at=ann.ends_at,
        platform=ann.platform,
        entity_type=ann.entity_type,
        entity_id=ann.entity_id,
        category=ann.category,
        created_at=ann.created_at,
        updated_at=ann.updated_at,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_annotation(db: Session, ann_id: int, org_id: str) -> ChartAnnotation:
    """Org-scoped lookup. 404 (not 403) on cross-org / missing."""
    ann = db.query(ChartAnnotation).filter(
        ChartAnnotation.id == ann_id,
        ChartAnnotation.organization_id == org_id,
        ChartAnnotation.deleted_at.is_(None),
    ).first()
    if ann is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Annotation not found")
    return ann


def _require_author(ann: ChartAnnotation, user: User) -> None:
    """Edit/delete are author-only. Returns 403 (not 404) — the user already
    knows the annotation exists from the GET; hiding the permission boundary
    would be confusing."""
    if ann.author_user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the annotation's author can edit or delete it",
        )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("", response_model=AnnotationResponse, status_code=status.HTTP_201_CREATED)
def create_annotation(
    body: AnnotationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    ann = ChartAnnotation(
        organization_id=ctx.org_id,
        author_user_id=current_user.id,
        label=body.label,
        description=body.description,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        platform=body.platform,
        entity_type=body.entity_type,
        entity_id=body.entity_id,
        category=body.category,
    )
    db.add(ann)
    db.commit()
    db.refresh(ann)
    # Author is always the current user on create; skip the DB roundtrip.
    return _to_response(ann, _format_user_display_name(current_user))


@router.get("", response_model=List[AnnotationResponse])
def list_annotations(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List recent annotations org-wide. Author scope is NOT enforced
    here — operational context is shared across the team."""
    rows = db.query(ChartAnnotation).filter(
        ChartAnnotation.organization_id == ctx.org_id,
        ChartAnnotation.deleted_at.is_(None),
    ).order_by(desc(ChartAnnotation.starts_at)).limit(limit).all()
    names = _batch_author_names(db, [r.author_user_id for r in rows])
    return [_to_response(r, names.get(r.author_user_id, f"User #{r.author_user_id}")) for r in rows]


@router.get("/for-window", response_model=List[AnnotationResponse])
def list_annotations_for_window(
    start: datetime = Query(...),
    end: datetime = Query(...),
    platform: Optional[str] = Query(None, max_length=20),
    entity_type: Optional[str] = Query(None, max_length=50),
    entity_id: Optional[str] = Query(None, max_length=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """The chart-render fetch. Returns annotations whose [starts_at, ends_at]
    overlaps [start, end], optionally further filtered by platform / entity.

    Overlap math:
        annotation overlaps [start, end] iff
            annotation.starts_at <= end
            AND COALESCE(annotation.ends_at, annotation.starts_at) >= start

    Entity filter semantics:
      - If ``entity_id`` is supplied, return annotations matching that
        entity OR cross-entity (entity_id IS NULL). The chart's "Phoenix
        Search" line still surfaces the org-wide "site outage 6/2" event.
      - Same logic for ``platform``.

    Auth: org-scoped only — any user in the org sees all the org's annotations
    on charts whose window matches.
    """
    if end < start:
        raise HTTPException(status_code=400, detail="end must be >= start")

    q = db.query(ChartAnnotation).filter(
        ChartAnnotation.organization_id == ctx.org_id,
        ChartAnnotation.deleted_at.is_(None),
        ChartAnnotation.starts_at <= end,
        # COALESCE(ends_at, starts_at) >= start
        or_(
            and_(ChartAnnotation.ends_at.isnot(None), ChartAnnotation.ends_at >= start),
            and_(ChartAnnotation.ends_at.is_(None), ChartAnnotation.starts_at >= start),
        ),
    )
    if platform is not None:
        # Match this platform OR cross-platform (NULL).
        q = q.filter(or_(ChartAnnotation.platform == platform,
                          ChartAnnotation.platform.is_(None)))
    if entity_id is not None:
        # Match this entity OR cross-entity (NULL entity_id). entity_type
        # filtering is implicit when entity_id is set since we want both
        # the specific match AND cross-entity events.
        if entity_type is not None:
            q = q.filter(or_(
                and_(ChartAnnotation.entity_type == entity_type,
                     ChartAnnotation.entity_id == entity_id),
                ChartAnnotation.entity_id.is_(None),
            ))
        else:
            q = q.filter(or_(ChartAnnotation.entity_id == entity_id,
                              ChartAnnotation.entity_id.is_(None)))

    rows = q.order_by(desc(ChartAnnotation.starts_at)).limit(50).all()
    names = _batch_author_names(db, [r.author_user_id for r in rows])
    return [_to_response(r, names.get(r.author_user_id, f"User #{r.author_user_id}")) for r in rows]


@router.get("/{annotation_id}", response_model=AnnotationResponse)
def get_annotation(
    annotation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    ann = _load_annotation(db, annotation_id, ctx.org_id)
    return _to_response(ann, _resolve_author_name(db, ann.author_user_id))


@router.patch("/{annotation_id}", response_model=AnnotationResponse)
def update_annotation(
    annotation_id: int,
    body: AnnotationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    ann = _load_annotation(db, annotation_id, ctx.org_id)
    _require_author(ann, current_user)

    patch = body.model_dump(exclude_unset=True)
    for field, value in patch.items():
        setattr(ann, field, value)

    # Validate ends_at >= starts_at after the patch is applied (creator
    # could have moved either side).
    if ann.ends_at is not None and ann.ends_at < ann.starts_at:
        raise HTTPException(status_code=400, detail="ends_at must be >= starts_at")

    ann.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(ann)
    return _to_response(ann, _resolve_author_name(db, ann.author_user_id))


@router.delete("/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_annotation(
    annotation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    ann = _load_annotation(db, annotation_id, ctx.org_id)
    _require_author(ann, current_user)
    ann.deleted_at = datetime.now(timezone.utc)
    db.commit()
