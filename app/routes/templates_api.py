"""Phase 7 Track A1 — Templates + Schedules + Runs API.

Endpoints:

  Templates:
    POST   /api/templates                       — create
    GET    /api/templates                       — list owned (filter project_id)
    GET    /api/templates/{id}                  — detail
    PATCH  /api/templates/{id}                  — edit
    DELETE /api/templates/{id}                  — soft delete (sets archived_at)
    POST   /api/templates/{id}/run-now          — enqueue run; returns run id
    POST   /api/conversations/{cid}/save-as-template
                                                 — extract first user message
                                                   as seed_message + persist

  Schedules:
    POST   /api/templates/{id}/schedules        — create schedule
    GET    /api/templates/{id}/schedules        — list schedules for a template
    PATCH  /api/template-schedules/{id}         — edit (incl. enable/disable)
    DELETE /api/template-schedules/{id}         — delete

  Runs:
    GET    /api/template-runs                   — list recent runs (paginated)
    GET    /api/template-runs/{id}              — detail (incl. result_blocks)

All routes are owner-scoped — every query filters by current_user.id and
returns 404 (not 403) on cross-user / cross-org reads to avoid leaking
existence. The route module is registered in `app/main.py` alongside the
existing analyst routers.
"""
from __future__ import annotations

import re
from datetime import datetime, time as time_cls, timedelta, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import asc, desc, func
from sqlalchemy.orm import Session
from zoneinfo import ZoneInfo

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    Template,
    TemplateRun,
    TemplateSchedule,
    User,
    TEMPLATE_SCHEDULE_CADENCES,
    TEMPLATE_RUN_STATUSES,
)


router = APIRouter(tags=["templates"])
# NOTE: No `/api` prefix here. The nginx-ecs.conf sidecar handles the
# `/api/` → backend mapping via `location /api/ { rewrite ^/api/(.*)$ /$1
# break; }`. If we declared `prefix="/api"`, the route would register as
# `/api/templates`, nginx would strip the `/api/`, FastAPI would receive
# `/templates`, and no handler would match (FastAPI returned 404).
# Routes live under `/templates`, `/template-runs`, `/template-schedules`
# on the FastAPI side and clients hit them via `/api/templates` etc.


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

# Whitelist of date_range tokens the substitution engine knows about.
_VALID_DATE_RANGES = {
    "last_7_days", "last_14_days", "last_30_days",
    "this_month", "last_month", "this_quarter", "custom",
}


class TemplateParams(BaseModel):
    """Schema-light wrapper for `default_params`. Stored as JSONB; only the
    `date_range` key is constrained because it drives substitution."""
    model_config = {"extra": "allow"}
    date_range: Optional[str] = "last_7_days"

    @field_validator("date_range")
    @classmethod
    def _date_range(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in _VALID_DATE_RANGES:
            raise ValueError(f"date_range must be one of {sorted(_VALID_DATE_RANGES)}")
        return v


class TemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    seed_message: str = Field(..., min_length=1)
    system_prompt_addendum: Optional[str] = None
    default_params: TemplateParams = Field(default_factory=TemplateParams)
    frozen_block_kinds: Optional[List[str]] = None
    project_id: Optional[int] = None
    source_conversation_id: Optional[int] = None
    source_message_id: Optional[int] = None


class TemplateUpdate(BaseModel):
    """Partial update — every field optional. Unknown keys rejected."""
    model_config = {"extra": "forbid"}
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    seed_message: Optional[str] = Field(None, min_length=1)
    system_prompt_addendum: Optional[str] = None
    default_params: Optional[TemplateParams] = None
    frozen_block_kinds: Optional[List[str]] = None
    project_id: Optional[int] = None


class TemplateResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    seed_message: str
    system_prompt_addendum: Optional[str]
    default_params: dict
    frozen_block_kinds: Optional[List[str]]
    project_id: Optional[int]
    source_conversation_id: Optional[int]
    source_message_id: Optional[int]
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime]

    model_config = {"from_attributes": True}


class RunNowRequest(BaseModel):
    """Per-invocation parameter override. Wins over `default_params`."""
    override_params: Optional[TemplateParams] = None


class RunNowResponse(BaseModel):
    run_id: int
    status: str  # 'queued'


class ScheduleCreate(BaseModel):
    cadence: str
    at_local_time: time_cls
    weekday: Optional[int] = Field(None, ge=0, le=6)
    day_of_month: Optional[int] = Field(None, ge=1, le=31)
    cron_expr: Optional[str] = None
    delivery_channels: List[str] = Field(default_factory=lambda: ["app"])
    enabled: bool = True

    @field_validator("cadence")
    @classmethod
    def _cadence(cls, v: str) -> str:
        if v not in TEMPLATE_SCHEDULE_CADENCES:
            raise ValueError(f"cadence must be one of {list(TEMPLATE_SCHEDULE_CADENCES)}")
        return v

    @field_validator("delivery_channels")
    @classmethod
    def _channels(cls, v: List[str]) -> List[str]:
        if not v:
            raise ValueError("delivery_channels must not be empty")
        for c in v:
            if c not in ("app", "email"):
                raise ValueError(f"unknown delivery channel: {c}")
        # Email is stubbed in v1 — accept it but document.
        return v


class ScheduleUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    cadence: Optional[str] = None
    at_local_time: Optional[time_cls] = None
    weekday: Optional[int] = Field(None, ge=0, le=6)
    day_of_month: Optional[int] = Field(None, ge=1, le=31)
    cron_expr: Optional[str] = None
    delivery_channels: Optional[List[str]] = None
    enabled: Optional[bool] = None

    @field_validator("cadence")
    @classmethod
    def _cadence(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in TEMPLATE_SCHEDULE_CADENCES:
            raise ValueError(f"cadence must be one of {list(TEMPLATE_SCHEDULE_CADENCES)}")
        return v


class ScheduleResponse(BaseModel):
    id: int
    template_id: int
    cadence: str
    at_local_time: time_cls
    weekday: Optional[int]
    day_of_month: Optional[int]
    cron_expr: Optional[str]
    delivery_channels: list
    enabled: bool
    next_run_at: datetime
    last_run_at: Optional[datetime]
    last_run_status: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TemplateRunResponse(BaseModel):
    id: int
    template_id: int
    schedule_id: Optional[int]
    scheduled_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    seed_question: str
    result_blocks: Optional[list]
    result_text: Optional[str]
    tool_call_log: Optional[list]
    error_message: Optional[str]
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SaveAsTemplateResponse(BaseModel):
    """Returned from the conversation save-as-template endpoint. The user
    edits this in a modal before persisting via POST /api/templates."""
    name: str
    seed_message: str
    detected_date_range: Optional[str]  # e.g. "2026-04-01 to 2026-04-30" if found
    source_conversation_id: int
    source_message_id: int


class TemplateSummaryLastRun(BaseModel):
    id: int
    status: str
    scheduled_at: datetime
    finished_at: Optional[datetime]


class TemplateSummary(BaseModel):
    """Per-template aggregate for the templates dashboard. One round trip
    instead of N listSchedules / N listTemplateRuns calls."""
    template_id: int
    name: str
    description: Optional[str]
    project_id: Optional[int]
    schedule_count: int
    enabled_schedule_count: int
    next_run_at: Optional[datetime]
    last_run: Optional[TemplateSummaryLastRun]
    in_flight_count: int
    last_5_statuses: List[str]  # newest-first


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Crude ISO date-range matcher — picks up "2026-04-01 to 2026-04-30" or
# "from 2026-04-01 through 2026-04-30" patterns.
_ISO_DATE = r"\d{4}-\d{2}-\d{2}"
_DATE_RANGE_RE = re.compile(
    rf"({_ISO_DATE})\s*(?:to|through|–|-|—)\s*({_ISO_DATE})",
    re.IGNORECASE,
)


def _extract_date_range_placeholder(text: str) -> tuple[str, Optional[str]]:
    """Find the first ISO date range in `text` and replace with `{{date_range}}`.

    Returns (substituted_text, detected_range_string_or_None). The detected
    string is the literal that was replaced — useful for the UI to show "we
    detected 2026-04-01 to 2026-04-30 — does that look right?"
    """
    m = _DATE_RANGE_RE.search(text)
    if not m:
        return text, None
    detected = f"{m.group(1)} to {m.group(2)}"
    substituted = text[:m.start()] + "{{date_range}}" + text[m.end():]
    return substituted, detected


def _compute_initial_next_run_at(
    cadence: str,
    at_local_time: time_cls,
    weekday: Optional[int],
    day_of_month: Optional[int],
    cron_expr: Optional[str],
    user_tz: str,
) -> datetime:
    """Compute the FIRST next_run_at for a freshly-created schedule.

    Mirrors the logic in `template_scheduler_tasks._compute_next_run_at` but
    seeded from "now" so we never persist a schedule whose first firing is
    already in the past.
    """
    # Imported lazily to avoid pulling Celery into the route module.
    from app.workers.template_scheduler_tasks import _compute_next_run_at

    try:
        tz = ZoneInfo(user_tz)
    except Exception:
        tz = ZoneInfo("America/New_York")

    return _compute_next_run_at(
        cadence=cadence,
        at_local_time=at_local_time,
        weekday=weekday,
        day_of_month=day_of_month,
        cron_expr=cron_expr,
        tz=tz,
        after=datetime.now(tz),
    )


def _load_owned_template(db: Session, template_id: int, user_id: int) -> Template:
    """Return the template, or raise 404 if not found / not owned by user."""
    tpl = db.query(Template).filter(
        Template.id == template_id,
        Template.owner_user_id == user_id,
    ).first()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return tpl


def _load_owned_schedule(
    db: Session, schedule_id: int, user_id: int
) -> TemplateSchedule:
    sch = db.query(TemplateSchedule).filter(
        TemplateSchedule.id == schedule_id,
        TemplateSchedule.owner_user_id == user_id,
    ).first()
    if sch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    return sch


def _load_owned_run(db: Session, run_id: int, user_id: int) -> TemplateRun:
    run = db.query(TemplateRun).filter(
        TemplateRun.id == run_id,
        TemplateRun.owner_user_id == user_id,
    ).first()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template run not found")
    return run


# ---------------------------------------------------------------------------
# Templates CRUD
# ---------------------------------------------------------------------------

@router.post("/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
def create_template(
    body: TemplateCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    tpl = Template(
        organization_id=ctx.org_id,
        owner_user_id=current_user.id,
        project_id=body.project_id,
        name=body.name,
        description=body.description,
        seed_message=body.seed_message,
        system_prompt_addendum=body.system_prompt_addendum,
        default_params=body.default_params.model_dump(exclude_none=True),
        frozen_block_kinds=body.frozen_block_kinds,
        source_conversation_id=body.source_conversation_id,
        source_message_id=body.source_message_id,
    )
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    return tpl


@router.get("/templates", response_model=List[TemplateResponse])
def list_templates(
    project_id: Optional[int] = Query(None, description="Filter by project; None = all"),
    include_archived: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Template).filter(Template.owner_user_id == current_user.id)
    if not include_archived:
        q = q.filter(Template.archived_at.is_(None))
    if project_id is not None:
        q = q.filter(Template.project_id == project_id)
    return q.order_by(desc(Template.updated_at)).all()


@router.get("/templates/summary", response_model=List[TemplateSummary])
def list_templates_summary(
    project_id: Optional[int] = Query(None, description="Filter by project; None = all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Dashboard aggregate. For each non-archived template owned by the user,
    returns schedule counts, soonest next_run_at, the latest run, in-flight
    counts, and the last 5 run statuses (newest-first).

    One round trip — saves N listSchedules + N listTemplateRuns fan-out from
    the templates dashboard. Bounded by the number of templates per user,
    which is small (single-digit dozens in practice).

    NOTE: route declared BEFORE `/templates/{template_id}` so FastAPI does not
    interpret "summary" as a path parameter.
    """
    q = db.query(Template).filter(
        Template.owner_user_id == current_user.id,
        Template.archived_at.is_(None),
    )
    if project_id is not None:
        q = q.filter(Template.project_id == project_id)
    templates = q.order_by(desc(Template.updated_at)).all()
    if not templates:
        return []

    tpl_ids = [t.id for t in templates]

    # Schedule aggregates per template: total count, enabled count, and
    # soonest next_run_at across ENABLED schedules. Pulled in two scans for
    # clarity vs. one CASE-aggregate scan; the row count is bounded by the
    # user's template/schedule count so the cost is negligible.
    sched_all = (
        db.query(
            TemplateSchedule.template_id,
            func.count(TemplateSchedule.id).label("c"),
        )
        .filter(TemplateSchedule.template_id.in_(tpl_ids))
        .group_by(TemplateSchedule.template_id)
        .all()
    )
    sched_enabled = (
        db.query(
            TemplateSchedule.template_id,
            func.count(TemplateSchedule.id).label("c"),
            func.min(TemplateSchedule.next_run_at).label("next_run_at"),
        )
        .filter(
            TemplateSchedule.template_id.in_(tpl_ids),
            TemplateSchedule.enabled.is_(True),
        )
        .group_by(TemplateSchedule.template_id)
        .all()
    )
    sched_total_map: dict[int, int] = {r.template_id: int(r.c) for r in sched_all}
    sched_enabled_map: dict[int, dict] = {
        r.template_id: {"count": int(r.c), "next_run_at": r.next_run_at}
        for r in sched_enabled
    }

    # Per-template: in-flight count + last 5 runs (status only, newest first).
    # We pull last-5-runs in one query and bucket client-side; for the
    # expected order-of-magnitude (≤50 templates × 5 = 250 rows) this is fine
    # without window functions. We also reuse this scan to compute in-flight
    # counts in Python.
    inflight_rows = (
        db.query(TemplateRun.template_id, func.count(TemplateRun.id))
        .filter(
            TemplateRun.template_id.in_(tpl_ids),
            TemplateRun.status.in_(("queued", "running")),
        )
        .group_by(TemplateRun.template_id)
        .all()
    )
    inflight_map: dict[int, int] = {tid: int(c) for tid, c in inflight_rows}

    # Pull the most recent ~5 runs per template. SQLAlchemy doesn't have a
    # clean cross-DB row_number portable here without a CTE, so we just pull
    # the most recent K-per-template by ordering and slicing in Python. For
    # the expected sizes (≤50 templates), pulling top (5 * N) rows is fine.
    PER_TEMPLATE = 5
    recent_runs = (
        db.query(TemplateRun)
        .filter(TemplateRun.template_id.in_(tpl_ids))
        .order_by(desc(TemplateRun.scheduled_at))
        .limit(PER_TEMPLATE * len(tpl_ids) * 4)  # over-fetch to absorb skew
        .all()
    )
    by_template: dict[int, list[TemplateRun]] = {}
    for r in recent_runs:
        bucket = by_template.setdefault(r.template_id, [])
        if len(bucket) < PER_TEMPLATE:
            bucket.append(r)

    out: list[TemplateSummary] = []
    for t in templates:
        runs = by_template.get(t.id, [])
        last_run = runs[0] if runs else None
        last_run_payload: Optional[TemplateSummaryLastRun] = None
        if last_run is not None:
            last_run_payload = TemplateSummaryLastRun(
                id=last_run.id,
                status=last_run.status,
                scheduled_at=last_run.scheduled_at,
                finished_at=last_run.finished_at,
            )
        enabled = sched_enabled_map.get(t.id) or {}
        out.append(
            TemplateSummary(
                template_id=t.id,
                name=t.name,
                description=t.description,
                project_id=t.project_id,
                schedule_count=int(sched_total_map.get(t.id, 0)),
                enabled_schedule_count=int(enabled.get("count", 0)),
                next_run_at=enabled.get("next_run_at"),
                last_run=last_run_payload,
                in_flight_count=int(inflight_map.get(t.id, 0)),
                last_5_statuses=[r.status for r in runs],
            )
        )
    return out


@router.get("/templates/{template_id}", response_model=TemplateResponse)
def get_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _load_owned_template(db, template_id, current_user.id)


@router.patch("/templates/{template_id}", response_model=TemplateResponse)
def update_template(
    template_id: int,
    body: TemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tpl = _load_owned_template(db, template_id, current_user.id)
    patch = body.model_dump(exclude_unset=True)
    if "default_params" in patch and patch["default_params"] is not None:
        # Pydantic returned a TemplateParams; flatten to dict for JSONB.
        params = patch["default_params"]
        if hasattr(params, "model_dump"):
            patch["default_params"] = params.model_dump(exclude_none=True)
    for field, value in patch.items():
        setattr(tpl, field, value)
    tpl.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(tpl)
    return tpl


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tpl = _load_owned_template(db, template_id, current_user.id)
    if tpl.archived_at is None:
        tpl.archived_at = datetime.now(timezone.utc)
        # Disable any active schedules so the worker stops firing them.
        for sch in tpl.schedules:
            sch.enabled = False
        db.commit()


# ---------------------------------------------------------------------------
# Run-now + Save-as-template
# ---------------------------------------------------------------------------

@router.post("/templates/{template_id}/run-now", response_model=RunNowResponse)
def run_template_now(
    template_id: int,
    body: Optional[RunNowRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Enqueue an immediate run. Returns the new template_runs.id so the
    client can poll for completion. The run starts in 'queued' status; the
    worker upgrades it to 'running' → 'succeeded'/'failed'/'empty'."""
    tpl = _load_owned_template(db, template_id, current_user.id)
    if tpl.archived_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Template is archived")

    now = datetime.now(timezone.utc)
    # Pre-create the run row so the client can poll immediately. The worker
    # transitions the status; we mark it 'queued' so the UI shows a placeholder.
    # (The worker also inserts a row if it can't find this one — but creating
    # here means the client always has an id to poll, even if Celery is slow.)
    run = TemplateRun(
        organization_id=ctx.org_id,
        template_id=tpl.id,
        owner_user_id=current_user.id,
        schedule_id=None,
        scheduled_at=now,
        seed_question="(pending substitution)",  # worker overwrites
        status="queued",
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    # Lazy import to keep Celery off the route's hot path.
    from app.workers.template_scheduler_tasks import run_template
    override = (body.override_params.model_dump(exclude_none=True)
                if body and body.override_params else {})
    run_template.apply_async(
        kwargs={
            "template_id": tpl.id,
            "owner_user_id": current_user.id,
            "organization_id": ctx.org_id,
            "scheduled_at_iso": now.isoformat(),
            "schedule_id": None,
            "override_params": override,
        }
    )
    return RunNowResponse(run_id=run.id, status=run.status)


@router.post(
    "/conversations/{conversation_id}/save-as-template",
    response_model=SaveAsTemplateResponse,
)
def save_conversation_as_template(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Extract the first user message from this conversation as a template
    seed. Detects an ISO date range and replaces with `{{date_range}}` so
    the user can re-run with a fresh window. Returns a draft for the user to
    edit in a modal before posting to /api/templates to persist.
    """
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
    ).first()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    first_user_msg = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id, Message.role == "user")
        .order_by(asc(Message.created_at))
        .first()
    )
    if first_user_msg is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conversation has no user messages to save",
        )

    seed_message, detected = _extract_date_range_placeholder(first_user_msg.content)
    suggested_name = (conv.title or "Saved analysis")[:255]

    return SaveAsTemplateResponse(
        name=suggested_name,
        seed_message=seed_message,
        detected_date_range=detected,
        source_conversation_id=conversation_id,
        source_message_id=first_user_msg.id,
    )


# ---------------------------------------------------------------------------
# Schedules
# ---------------------------------------------------------------------------

@router.post(
    "/templates/{template_id}/schedules",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_schedule(
    template_id: int,
    body: ScheduleCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    tpl = _load_owned_template(db, template_id, current_user.id)
    if tpl.archived_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Template is archived")

    # Cadence-specific field validation.
    if body.cadence == "weekly" and body.weekday is None:
        raise HTTPException(status_code=400, detail="weekly cadence requires `weekday`")
    if body.cadence == "monthly" and body.day_of_month is None:
        raise HTTPException(status_code=400, detail="monthly cadence requires `day_of_month`")
    if body.cadence == "custom" and not body.cron_expr:
        raise HTTPException(status_code=400, detail="custom cadence requires `cron_expr`")

    user_tz = current_user.timezone or "America/New_York"
    next_run_at = _compute_initial_next_run_at(
        cadence=body.cadence,
        at_local_time=body.at_local_time,
        weekday=body.weekday,
        day_of_month=body.day_of_month,
        cron_expr=body.cron_expr,
        user_tz=user_tz,
    )

    sch = TemplateSchedule(
        organization_id=ctx.org_id,
        template_id=tpl.id,
        owner_user_id=current_user.id,
        cadence=body.cadence,
        at_local_time=body.at_local_time,
        weekday=body.weekday,
        day_of_month=body.day_of_month,
        cron_expr=body.cron_expr,
        delivery_channels=body.delivery_channels,
        enabled=body.enabled,
        next_run_at=next_run_at,
    )
    db.add(sch)
    db.commit()
    db.refresh(sch)
    return sch


@router.get("/templates/{template_id}/schedules", response_model=List[ScheduleResponse])
def list_schedules(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _load_owned_template(db, template_id, current_user.id)  # auth check
    return db.query(TemplateSchedule).filter(
        TemplateSchedule.template_id == template_id,
        TemplateSchedule.owner_user_id == current_user.id,
    ).order_by(asc(TemplateSchedule.next_run_at)).all()


@router.patch("/template-schedules/{schedule_id}", response_model=ScheduleResponse)
def update_schedule(
    schedule_id: int,
    body: ScheduleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sch = _load_owned_schedule(db, schedule_id, current_user.id)
    patch = body.model_dump(exclude_unset=True)

    # Apply patch then recompute next_run_at if any cadence-affecting field changed.
    cadence_fields = {"cadence", "at_local_time", "weekday", "day_of_month", "cron_expr"}
    needs_recompute = bool(set(patch.keys()) & cadence_fields)

    for field, value in patch.items():
        setattr(sch, field, value)
    sch.updated_at = datetime.now(timezone.utc)

    if needs_recompute:
        user_tz = current_user.timezone or "America/New_York"
        sch.next_run_at = _compute_initial_next_run_at(
            cadence=sch.cadence,
            at_local_time=sch.at_local_time,
            weekday=sch.weekday,
            day_of_month=sch.day_of_month,
            cron_expr=sch.cron_expr,
            user_tz=user_tz,
        )

    db.commit()
    db.refresh(sch)
    return sch


@router.delete("/template-schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    schedule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sch = _load_owned_schedule(db, schedule_id, current_user.id)
    db.delete(sch)
    db.commit()


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

@router.get("/template-runs", response_model=List[TemplateRunResponse])
def list_template_runs(
    template_id: Optional[int] = Query(None, description="Filter by template"),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TemplateRun).filter(TemplateRun.owner_user_id == current_user.id)
    if template_id is not None:
        q = q.filter(TemplateRun.template_id == template_id)
    return q.order_by(desc(TemplateRun.scheduled_at)).limit(limit).all()


@router.get("/template-runs/{run_id}", response_model=TemplateRunResponse)
def get_template_run(
    run_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _load_owned_run(db, run_id, current_user.id)
