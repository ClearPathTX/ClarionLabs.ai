"""
API routes for Analyst V3 projects (folders of chat conversations) and the
pinned artifacts attached to them.

A project is a user-owned folder within an organization. It optionally carries
`context_instructions`, a free-text blurb that is prepended to the system
prompt for every thread in the project. Pinned artifacts are structured
response blocks (KPIs, tables, charts, recommendations, etc.) that the user
wants to keep around; the originating tool call is stored in `provenance` so
the artifact can be refreshed on demand.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, inspect as sa_inspect, text as sa_text
from sqlalchemy.orm import Session
from loguru import logger

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    Project,
    PinnedArtifact,
    Conversation,
    User,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
    OrganizationOAuthConnection,
)
from app.core.security import get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context, apply_org_filter
from app.services.audit_service import (
    log_audit,
    get_client_ip,
    ACTION_CREATE,
    ACTION_DELETE,
)

router = APIRouter(prefix="/projects", tags=["projects"])


# Cap context_instructions to keep prompt token cost bounded. 4 KB is roughly
# 1k tokens — enough for rich instructions, small enough to not dominate the
# system prompt budget.
CONTEXT_INSTRUCTIONS_MAX_CHARS = 4000

VALID_ARTIFACT_TYPES = {
    "kpi",
    "table",
    "chart",
    "recommendations",
    "data_summary",
    "headline",
    "takeaways",
    "comparison_summary",
    "trend_summary",
    "methodology_callout",
}


# ---------- Pydantic schemas ----------

class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=20)
    icon: Optional[str] = Field(None, max_length=50)
    context_instructions: Optional[str] = None


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=20)
    icon: Optional[str] = Field(None, max_length=50)
    context_instructions: Optional[str] = None
    is_archived: Optional[bool] = None
    sort_order: Optional[int] = None


class ProjectResponse(BaseModel):
    id: int
    name: str
    color: Optional[str] = None
    icon: Optional[str] = None
    context_instructions: Optional[str] = None
    is_archived: bool
    sort_order: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    thread_count: int = 0
    artifact_count: int = 0

    class Config:
        from_attributes = True


class PinnedArtifactCreate(BaseModel):
    artifact_type: str
    title: str = Field(..., min_length=1, max_length=255)
    subtitle: Optional[str] = Field(None, max_length=500)
    payload: Any
    provenance: Optional[Any] = None
    source_message_id: Optional[int] = None
    source_conversation_id: Optional[int] = None


class PinnedArtifactResponse(BaseModel):
    id: int
    project_id: int
    artifact_type: str
    title: str
    subtitle: Optional[str] = None
    payload: Any
    provenance: Optional[Any] = None
    source_message_id: Optional[int] = None
    source_conversation_id: Optional[int] = None
    pinned_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------- Helpers ----------

def _validate_context(context: Optional[str]) -> Optional[str]:
    if context is None:
        return None
    if len(context) > CONTEXT_INSTRUCTIONS_MAX_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"context_instructions exceeds {CONTEXT_INSTRUCTIONS_MAX_CHARS} characters",
        )
    return context


def _load_project_or_404(
    db: Session,
    project_id: int,
    current_user: User,
    ctx: TenantContext,
) -> Project:
    q = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == current_user.id,
    )
    q = apply_org_filter(q, Project, ctx.org_id)
    project = q.first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _project_to_response(
    project: Project, thread_count: int, artifact_count: int
) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        color=project.color,
        icon=project.icon,
        context_instructions=project.context_instructions,
        is_archived=project.is_archived,
        sort_order=project.sort_order or 0,
        created_at=project.created_at,
        updated_at=project.updated_at,
        thread_count=thread_count,
        artifact_count=artifact_count,
    )


# ---------- Project endpoints ----------

@router.get("/", response_model=List[ProjectResponse])
async def list_projects(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    include_archived: bool = False,
):
    """List the current user's projects within the active organization."""
    try:
        thread_counts_subq = (
            db.query(
                Conversation.project_id.label("project_id"),
                func.count(Conversation.id).label("cnt"),
            )
            .filter(Conversation.user_id == current_user.id)
            .group_by(Conversation.project_id)
            .subquery()
        )
        artifact_counts_subq = (
            db.query(
                PinnedArtifact.project_id.label("project_id"),
                func.count(PinnedArtifact.id).label("cnt"),
            )
            .group_by(PinnedArtifact.project_id)
            .subquery()
        )

        q = (
            db.query(
                Project,
                func.coalesce(thread_counts_subq.c.cnt, 0).label("thread_count"),
                func.coalesce(artifact_counts_subq.c.cnt, 0).label("artifact_count"),
            )
            .outerjoin(
                thread_counts_subq, thread_counts_subq.c.project_id == Project.id
            )
            .outerjoin(
                artifact_counts_subq, artifact_counts_subq.c.project_id == Project.id
            )
            .filter(Project.user_id == current_user.id)
        )
        q = apply_org_filter(q, Project, ctx.org_id)

        if not include_archived:
            q = q.filter(Project.is_archived == False)

        q = q.order_by(Project.sort_order.asc(), desc(Project.updated_at))

        rows = q.all()
        return [
            _project_to_response(project, int(thread_count), int(artifact_count))
            for project, thread_count, artifact_count in rows
        ]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error listing projects")
        raise HTTPException(status_code=500, detail="Error listing projects")


@router.post("/", response_model=ProjectResponse)
async def create_project(
    body: ProjectCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new project owned by the current user."""
    try:
        project = Project(
            organization_id=ctx.org_id,
            user_id=current_user.id,
            name=body.name,
            color=body.color,
            icon=body.icon,
            context_instructions=_validate_context(body.context_instructions),
        )
        db.add(project)
        db.flush()

        log_audit(
            db,
            ctx.org_id,
            current_user.id,
            ACTION_CREATE,
            "Project",
            resource_id=str(project.id),
            ip_address=get_client_ip(request),
        )

        response = _project_to_response(project, thread_count=0, artifact_count=0)
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Error creating project")
        raise HTTPException(status_code=500, detail="Error creating project")


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    project = _load_project_or_404(db, project_id, current_user, ctx)

    thread_count = (
        db.query(func.count(Conversation.id))
        .filter(
            Conversation.project_id == project_id,
            Conversation.user_id == current_user.id,
        )
        .scalar()
        or 0
    )
    artifact_count = (
        db.query(func.count(PinnedArtifact.id))
        .filter(PinnedArtifact.project_id == project_id)
        .scalar()
        or 0
    )
    return _project_to_response(project, int(thread_count), int(artifact_count))


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: int,
    body: ProjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    try:
        project = _load_project_or_404(db, project_id, current_user, ctx)

        if body.name is not None:
            project.name = body.name
        if body.color is not None:
            project.color = body.color
        if body.icon is not None:
            project.icon = body.icon
        if body.context_instructions is not None:
            project.context_instructions = _validate_context(body.context_instructions)
        if body.is_archived is not None:
            project.is_archived = body.is_archived
        if body.sort_order is not None:
            project.sort_order = body.sort_order
        project.updated_at = datetime.now(timezone.utc)

        snapshot = {
            "project": project,
        }
        db.commit()

        thread_count = (
            db.query(func.count(Conversation.id))
            .filter(
                Conversation.project_id == project_id,
                Conversation.user_id == current_user.id,
            )
            .scalar()
            or 0
        )
        artifact_count = (
            db.query(func.count(PinnedArtifact.id))
            .filter(PinnedArtifact.project_id == project_id)
            .scalar()
            or 0
        )
        return _project_to_response(
            snapshot["project"], int(thread_count), int(artifact_count)
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception(f"Error updating project {project_id}")
        raise HTTPException(status_code=500, detail="Error updating project")


@router.delete("/{project_id}")
async def archive_project(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Soft-archive the project. Conversations inside keep working — their
    project_id becomes SET-NULL via FK cascade only if the project is
    fully deleted, which this endpoint does NOT do. We archive rather than
    hard-delete to preserve chat history."""
    try:
        project = _load_project_or_404(db, project_id, current_user, ctx)
        project.is_archived = True
        project.updated_at = datetime.now(timezone.utc)
        log_audit(
            db,
            ctx.org_id,
            current_user.id,
            ACTION_DELETE,
            "Project",
            resource_id=str(project_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        return {"message": "Project archived"}
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception(f"Error archiving project {project_id}")
        raise HTTPException(status_code=500, detail="Error archiving project")


# ---------- Pinned artifact endpoints ----------

@router.get("/{project_id}/artifacts", response_model=List[PinnedArtifactResponse])
async def list_artifacts(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    artifact_type: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
):
    _load_project_or_404(db, project_id, current_user, ctx)

    q = db.query(PinnedArtifact).filter(PinnedArtifact.project_id == project_id)
    q = apply_org_filter(q, PinnedArtifact, ctx.org_id)
    if artifact_type:
        q = q.filter(PinnedArtifact.artifact_type == artifact_type)
    q = q.order_by(desc(PinnedArtifact.created_at)).limit(limit)

    return [PinnedArtifactResponse.from_orm(a) for a in q.all()]


@router.post("/{project_id}/artifacts", response_model=PinnedArtifactResponse)
async def pin_artifact(
    project_id: int,
    body: PinnedArtifactCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    try:
        _load_project_or_404(db, project_id, current_user, ctx)

        if body.artifact_type not in VALID_ARTIFACT_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"artifact_type must be one of {sorted(VALID_ARTIFACT_TYPES)}",
            )

        # If a source_message_id is supplied, confirm the user owns the
        # originating conversation. This prevents cross-user pinning.
        if body.source_message_id is not None or body.source_conversation_id is not None:
            conv_id = body.source_conversation_id
            if conv_id is None and body.source_message_id is not None:
                from app.models.sqlalchemy_models import Message

                msg_row = (
                    db.query(Message.conversation_id)
                    .filter(Message.id == body.source_message_id)
                    .first()
                )
                conv_id = msg_row[0] if msg_row else None
            if conv_id is not None:
                conv_q = db.query(Conversation).filter(
                    Conversation.id == conv_id,
                    Conversation.user_id == current_user.id,
                )
                conv_q = apply_org_filter(conv_q, Conversation, ctx.org_id)
                if not conv_q.first():
                    raise HTTPException(
                        status_code=404, detail="Source conversation not found"
                    )

        artifact = PinnedArtifact(
            organization_id=ctx.org_id,
            project_id=project_id,
            source_message_id=body.source_message_id,
            source_conversation_id=body.source_conversation_id,
            artifact_type=body.artifact_type,
            title=body.title,
            subtitle=body.subtitle,
            payload=body.payload,
            provenance=body.provenance,
            pinned_by_user_id=current_user.id,
        )
        db.add(artifact)
        db.flush()

        log_audit(
            db,
            ctx.org_id,
            current_user.id,
            ACTION_CREATE,
            "PinnedArtifact",
            resource_id=str(artifact.id),
            ip_address=get_client_ip(request),
        )

        response = PinnedArtifactResponse.from_orm(artifact)
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception(f"Error pinning artifact to project {project_id}")
        raise HTTPException(status_code=500, detail="Error pinning artifact")


@router.post(
    "/{project_id}/artifacts/{artifact_id}/refresh",
    response_model=PinnedArtifactResponse,
)
async def refresh_artifact(
    project_id: int,
    artifact_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Re-run the tool that produced this artifact and update its payload in
    place. Reads the stored `provenance.tool_name` + `provenance.tool_input`,
    invokes the same handler on AnalystToolExecutor, runs the same block
    adapter, then picks the block whose (artifact_type, title) matches the
    pinned one. If nothing matches we leave the payload alone and surface a
    409 — the user can decide whether to unpin or keep the snapshot.
    """
    # Local imports — these touch the LLM stack and are heavy to load at
    # module import time.
    from app.db.session import deactivate_rls_for_internal_user
    from app.llm.analyst_tools import AnalystToolExecutor
    from app.llm.block_adapters import adapt_tool_output
    from app.models.sqlalchemy_models import OrganizationMetaAdsAccount

    try:
        _load_project_or_404(db, project_id, current_user, ctx)

        q = db.query(PinnedArtifact).filter(
            PinnedArtifact.id == artifact_id,
            PinnedArtifact.project_id == project_id,
        )
        q = apply_org_filter(q, PinnedArtifact, ctx.org_id)
        artifact = q.first()
        if not artifact:
            raise HTTPException(status_code=404, detail="Artifact not found")

        # Verdict-style blocks (takeaways, conversational frame) are
        # synthesized per-turn by Claude, not derived from a single tool
        # output. Refresh can't regenerate the verbal verdict without
        # replaying the whole conversation turn, so it's not a meaningful
        # action for these block types. The frontend hides the refresh
        # button for them, but we guard here too in case an old client
        # still sends the request.
        non_refreshable = {
            "takeaways",
            "conversational_opener",
            "conversational_bridge",
            "conversational_outro",
        }
        if artifact.artifact_type in non_refreshable:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This verdict can't be refreshed — re-ask the analyst "
                    "in a fresh thread to get an updated read."
                ),
            )

        prov = artifact.provenance or {}
        tool_name = (prov or {}).get("tool_name")
        tool_input = (prov or {}).get("tool_input") or {}
        if not tool_name:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This artifact has no provenance and cannot be refreshed. "
                    "Re-pin it from a fresh thread to enable refresh."
                ),
            )

        # Match the stream handler's RLS dance for internal users.
        deactivate_rls_for_internal_user(db, current_user)

        # Resolve accessible Meta accounts the same way analyst_api does.
        accessible_meta: Optional[List[str]] = None
        if getattr(current_user, "user_type", "saas") != "internal":
            accessible_meta = [
                a.account_id
                for a in db.query(OrganizationMetaAdsAccount.account_id)
                .filter(OrganizationMetaAdsAccount.is_active.is_(True))
                .all()
            ]

        # `is_rep_admin` controls internal Power Dialer KPI tools. Capability-
        # first (SaaS-org `dialer.kpi.view`), with Clarion-internal fallback.
        from app.core.security import user_has_capability
        _is_rep_admin = user_has_capability(current_user, "dialer.kpi.view", db) or (
            getattr(current_user, "user_type", "internal") == "internal"
            and current_user.role in ("admin", "rep_admin")
        )
        executor = AnalystToolExecutor(
            db=db,
            organization_id=ctx.org_id,
            user_id=current_user.id,
            accessible_meta_accounts=accessible_meta,
            user_type=getattr(current_user, "user_type", "saas"),
            is_rep_admin=_is_rep_admin,
            org_timezone=(ctx.organization.settings or {}).get("timezone") or "America/New_York",
        )

        # Map tool name → handler. We deliberately bypass execute() because we
        # don't have a Claude tool_use block to wrap — we just want the dict.
        handler_map = {
            "fetch_google_ads_data": executor._handle_google_ads,
            "fetch_meta_ads_data": executor._handle_meta_ads,
            "fetch_ga4_website_data": executor._handle_ga4,
            "search_call_notes": executor._handle_call_notes,
            "fetch_salesforce_data": executor._handle_salesforce,
            "fetch_dialer_analytics": executor._handle_dialer_analytics,
            "get_available_ad_accounts": executor._handle_get_ad_accounts,
        }
        handler = handler_map.get(tool_name)
        if not handler:
            raise HTTPException(
                status_code=409,
                detail=f"Unknown tool '{tool_name}' in artifact provenance.",
            )

        await handler(tool_input)

        # The handler appended raw output. Adapters then project that into
        # blocks of the same kind we pinned originally.
        if not executor.raw_tool_outputs:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Refreshing returned no data. The underlying tool may have "
                    "no results for this period."
                ),
            )
        latest_output = executor.raw_tool_outputs[-1]
        candidate_blocks = adapt_tool_output(latest_output)

        # Pick the block whose type + title matches the pinned artifact.
        target_type = artifact.artifact_type
        target_title = artifact.title
        match = next(
            (
                b
                for b in candidate_blocks
                if b.block_type == target_type and b.title == target_title
            ),
            None,
        )
        if match is None:
            # Loosen the match: same type, ignore title. Still nothing → 409.
            match = next(
                (b for b in candidate_blocks if b.block_type == target_type),
                None,
            )
        if match is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Refreshed data is missing a matching block. The tool "
                    "may not have returned this section in the new run."
                ),
            )

        # Strip envelope fields from the new block to match the stored payload
        # shape (we only store type-specific data in `payload`).
        new_dump = match.model_dump()
        new_payload = {
            k: v
            for k, v in new_dump.items()
            if k not in {"block_id", "block_type", "title", "subtitle"}
        }

        artifact.payload = new_payload
        if match.subtitle:
            artifact.subtitle = match.subtitle
        artifact.updated_at = datetime.now(timezone.utc)
        response = PinnedArtifactResponse.from_orm(artifact)
        db.commit()
        return response

    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception(f"Error refreshing artifact {artifact_id}")
        raise HTTPException(status_code=500, detail="Error refreshing artifact")


# ---------- Knowledge Panel composite endpoint ----------

# Health buckets exposed to the frontend. Mirrors the analyst V3 right-rail
# data contract: a connection is either "connected" (recent successful sync),
# "stale" (no successful sync in STALE_HOURS), or "disconnected" (never
# connected, OAuth removed, or active failures). The KnowledgeCanvas renders
# a single dot per source; we don't need a finer status taxonomy here.
KNOWLEDGE_PANEL_STALE_HOURS = 48
KNOWLEDGE_PANEL_FAILING_THRESHOLD = 3

# Stable order of sources so the right rail renders them deterministically.
KNOWLEDGE_PANEL_SOURCES = ("google_ads", "meta_ads", "salesforce", "ctm")


class RecurringTopic(BaseModel):
    topic: str
    last_seen: Optional[str] = None
    mention_count: int = 0
    thread_ids: List[int] = Field(default_factory=list)


class KnowledgePanelResponse(BaseModel):
    pinned_artifacts: List[PinnedArtifactResponse]
    recurring_topics: List[RecurringTopic]
    data_source_health: Dict[str, str]


def _bucket_account_health(
    is_active: bool,
    sync_enabled: bool,
    consecutive_failures: Optional[int],
    last_sync_at: Optional[datetime],
) -> str:
    """Collapse the existing connection-health rubric into the three buckets
    the right-rail renders. Mirrors `connection_health_tasks._get_account_health`
    semantics — kept inline so the frontend stays decoupled from worker code."""
    if not is_active or not sync_enabled:
        return "disconnected"

    failures = consecutive_failures or 0
    if failures >= KNOWLEDGE_PANEL_FAILING_THRESHOLD:
        return "disconnected"

    if last_sync_at is None:
        return "stale"

    # `last_sync_at` may be tz-aware or naive depending on driver. Compare in
    # UTC to avoid mixing.
    now = datetime.utcnow()
    last = last_sync_at.replace(tzinfo=None) if last_sync_at.tzinfo else last_sync_at
    if (now - last) > timedelta(hours=KNOWLEDGE_PANEL_STALE_HOURS):
        return "stale"
    return "connected"


def _bucket_oauth_health(conn: OrganizationOAuthConnection) -> str:
    """OAuth-only services (CTM, Salesforce) — no per-account sync timestamps
    so we lean on `is_connected` / `is_healthy` and `last_health_check`."""
    if not conn.is_connected:
        return "disconnected"
    if conn.is_healthy is False:
        return "disconnected"
    last_check = conn.last_health_check
    if last_check is None:
        return "stale"
    now = datetime.utcnow()
    last = last_check.replace(tzinfo=None) if last_check.tzinfo else last_check
    if (now - last) > timedelta(hours=KNOWLEDGE_PANEL_STALE_HOURS):
        return "stale"
    return "connected"


def _aggregate_source_status(
    statuses: List[str], any_present: bool
) -> str:
    """When an org has multiple accounts for one source, we surface the
    healthiest status — if any account is connected, the source is connected.
    Stale beats disconnected. With no accounts at all the source reports as
    disconnected so the rail explains absence rather than hiding it."""
    if not any_present:
        return "disconnected"
    if "connected" in statuses:
        return "connected"
    if "stale" in statuses:
        return "stale"
    return "disconnected"


def _compute_data_source_health(db: Session, org_id: str) -> Dict[str, str]:
    """Return one bucket per source in KNOWLEDGE_PANEL_SOURCES."""
    health: Dict[str, str] = {}

    google_accounts = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(OrganizationGoogleAdsAccount.organization_id == org_id)
        .all()
    )
    google_statuses = [
        _bucket_account_health(
            a.is_active, a.sync_enabled, a.consecutive_failures, a.last_sync_at
        )
        for a in google_accounts
    ]
    health["google_ads"] = _aggregate_source_status(
        google_statuses, any_present=bool(google_accounts)
    )

    meta_accounts = (
        db.query(OrganizationMetaAdsAccount)
        .filter(OrganizationMetaAdsAccount.organization_id == org_id)
        .all()
    )
    meta_statuses = [
        _bucket_account_health(
            a.is_active, a.sync_enabled, a.consecutive_failures, a.last_sync_at
        )
        for a in meta_accounts
    ]
    health["meta_ads"] = _aggregate_source_status(
        meta_statuses, any_present=bool(meta_accounts)
    )

    # CTM + Salesforce live in the unified OAuth table (see
    # connection_health_tasks._check_org_connections for the canonical reading).
    for service in ("salesforce", "ctm"):
        conns = (
            db.query(OrganizationOAuthConnection)
            .filter(
                OrganizationOAuthConnection.organization_id == org_id,
                OrganizationOAuthConnection.service == service,
            )
            .all()
        )
        statuses = [_bucket_oauth_health(c) for c in conns]
        health[service] = _aggregate_source_status(statuses, any_present=bool(conns))

    # Defensive: ensure every expected key is present even if a model query
    # raised earlier and got swallowed.
    for key in KNOWLEDGE_PANEL_SOURCES:
        health.setdefault(key, "disconnected")

    return health


def _load_recurring_topics(db: Session, project_id: int) -> List[RecurringTopic]:
    """Read recurring topics from `project_memory.recurring_topics`.

    Track B owns the `project_memory` table + nightly worker that populates
    `recurring_topics`. Track C is shipping in parallel, so this endpoint must
    run cleanly on a database where the table doesn't exist yet (or has no
    row for this project) — return an empty list in that case.
    """
    try:
        bind = db.get_bind()
        inspector = sa_inspect(bind)
        if not inspector.has_table("project_memory"):
            return []
    except Exception:
        # Defensive: if introspection fails for any reason (RLS quirks, etc.)
        # treat it as "table absent" and move on. We never want this composite
        # endpoint to 500 because Track B hasn't shipped.
        return []

    try:
        row = db.execute(
            sa_text(
                "SELECT recurring_topics FROM project_memory "
                "WHERE project_id = :pid LIMIT 1"
            ),
            {"pid": project_id},
        ).first()
    except Exception:
        logger.exception(
            f"Failed to read project_memory.recurring_topics for project {project_id}"
        )
        return []

    if not row:
        return []
    raw = row[0]
    if not raw:
        return []

    # JSONB columns come back as Python lists/dicts via the psycopg driver.
    # Strings are possible if a row was inserted by an older code path; tolerate.
    if isinstance(raw, str):
        import json

        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []

    topics: List[RecurringTopic] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        topic = item.get("topic")
        if not topic or not isinstance(topic, str):
            continue
        last_seen = item.get("last_seen")
        if isinstance(last_seen, datetime):
            last_seen = last_seen.isoformat()
        elif last_seen is not None and not isinstance(last_seen, str):
            last_seen = str(last_seen)
        thread_ids_raw = item.get("thread_ids") or []
        thread_ids: List[int] = []
        if isinstance(thread_ids_raw, list):
            for tid in thread_ids_raw:
                try:
                    thread_ids.append(int(tid))
                except (TypeError, ValueError):
                    continue
        try:
            mention_count = int(item.get("mention_count") or 0)
        except (TypeError, ValueError):
            mention_count = 0
        topics.append(
            RecurringTopic(
                topic=topic,
                last_seen=last_seen,
                mention_count=mention_count,
                thread_ids=thread_ids,
            )
        )
    return topics


@router.get(
    "/{project_id}/knowledge-panel",
    response_model=KnowledgePanelResponse,
)
async def get_knowledge_panel(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Composite payload for the Analyst V3 right-rail Knowledge Panel.

    One round-trip per panel render. Sections:

    - `pinned_artifacts` — existing PinnedArtifact rows, newest first.
    - `recurring_topics` — Track B's `project_memory.recurring_topics` JSONB,
      defensively returning [] if the table or row is absent.
    - `data_source_health` — connected/stale/disconnected per source for
      Google Ads, Meta, Salesforce, and CTM, derived from the same columns
      `connection_health_tasks` writes.
    """
    try:
        _load_project_or_404(db, project_id, current_user, ctx)

        # Pinned artifacts — same query shape as list_artifacts, capped to a
        # reasonable rail-sized window. Org filter MUST be applied before
        # order_by/limit; SQLAlchemy rejects filter() on a query that
        # already has limit/offset applied.
        artifact_q = db.query(PinnedArtifact).filter(
            PinnedArtifact.project_id == project_id
        )
        artifact_q = apply_org_filter(artifact_q, PinnedArtifact, ctx.org_id)
        artifact_q = artifact_q.order_by(desc(PinnedArtifact.created_at)).limit(50)
        pinned = [PinnedArtifactResponse.from_orm(a) for a in artifact_q.all()]

        recurring_topics = _load_recurring_topics(db, project_id)

        try:
            data_source_health = _compute_data_source_health(db, ctx.org_id)
        except Exception:
            logger.exception(
                f"Failed to compute data source health for org {ctx.org_id}"
            )
            data_source_health = {key: "disconnected" for key in KNOWLEDGE_PANEL_SOURCES}

        return KnowledgePanelResponse(
            pinned_artifacts=pinned,
            recurring_topics=recurring_topics,
            data_source_health=data_source_health,
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception(
            f"Error building knowledge panel for project {project_id}"
        )
        raise HTTPException(status_code=500, detail="Error loading knowledge panel")


@router.delete("/{project_id}/artifacts/{artifact_id}")
async def unpin_artifact(
    project_id: int,
    artifact_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    try:
        _load_project_or_404(db, project_id, current_user, ctx)

        q = db.query(PinnedArtifact).filter(
            PinnedArtifact.id == artifact_id,
            PinnedArtifact.project_id == project_id,
        )
        q = apply_org_filter(q, PinnedArtifact, ctx.org_id)
        artifact = q.first()
        if not artifact:
            raise HTTPException(status_code=404, detail="Artifact not found")

        db.delete(artifact)
        log_audit(
            db,
            ctx.org_id,
            current_user.id,
            ACTION_DELETE,
            "PinnedArtifact",
            resource_id=str(artifact_id),
            ip_address=get_client_ip(request),
        )
        db.commit()
        return {"message": "Artifact unpinned"}
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception(f"Error unpinning artifact {artifact_id}")
        raise HTTPException(status_code=500, detail="Error unpinning artifact")


# ---------- Recurring-topic deep-link (Phase 5 Track C2) ----------

# Cosine-similarity floor for the recurring-topic best-thread lookup. Below
# this value we return null so the frontend falls back to the existing
# seed-composer behavior instead of opening a tangentially-related thread.
# Mirrors the working threshold the Phase 4 Track B nightly worker uses for
# topic clustering.
RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR = 0.55


class BestThreadResponse(BaseModel):
    """Response body for the recurring-topic best-thread lookup. ``thread_id``
    is null when no thread in the project clears the similarity floor — the
    frontend falls back to seed-composer behavior in that case."""
    thread_id: Optional[int] = None


@router.get(
    "/{project_id}/recurring-topics/{topic}/best-thread",
    response_model=BestThreadResponse,
)
async def best_thread_for_recurring_topic(
    project_id: int,
    topic: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Return the conversation_id within ``project_id`` whose assistant
    messages are most semantically related to ``topic``.

    Reuses the Phase 4 Track B semantic-search machinery (cosine similarity
    over ``messages.embedding``, grouped by conversation_id, top-k by max
    similarity). When no thread clears the similarity floor, returns
    ``{thread_id: null}`` and the frontend falls back to seeding the
    current composer with "Tell me more about ${topic}".

    Org-scoped strictly: the project ownership check + the SQL's
    ``organization_id`` predicate together guarantee a malicious
    ``project_id`` from another tenant returns null instead of leaking
    a thread id.
    """
    # Project ownership + tenant scoping. Raises 404 if the project belongs
    # to another user / org.
    _load_project_or_404(db, project_id, current_user, ctx)

    cleaned = (topic or "").strip()
    if not cleaned:
        return BestThreadResponse(thread_id=None)
    # Bound the input to keep embedding cost predictable. Recurring topic
    # labels are short by construction (<60 chars) — anything longer is
    # likely a malformed query and gets truncated rather than rejected.
    if len(cleaned) > 200:
        cleaned = cleaned[:200]

    # Embed the topic. The embedding service is async + lazy-imports the
    # OpenAI client; failures here (no API key, network blip) just collapse
    # to "no good match" — the fallback path is functional.
    try:
        from app.llm.embedding_service import EmbeddingService

        svc = EmbeddingService()
        query_vec = await svc.embed_text(cleaned)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"best_thread_for_recurring_topic: embed failed for "
            f"project={project_id} topic={cleaned!r}: {e!r}"
        )
        return BestThreadResponse(thread_id=None)

    if not query_vec:
        return BestThreadResponse(thread_id=None)

    embedding_str = "[" + ",".join(str(x) for x in query_vec) + "]"

    # Cosine-similarity search over the project's assistant message
    # embeddings. Group to one row per conversation (best-similarity
    # match), order DESC, take the top winner. Both predicates
    # (project_id + organization_id) are required for tenant safety.
    try:
        sql = sa_text(
            """
            SELECT
                c.id AS conversation_id,
                MAX(1 - (m.embedding <=> :embedding_str::vector)) AS similarity
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE c.project_id = :pid
              AND c.organization_id = :org
              AND m.embedding IS NOT NULL
              AND m.role = 'assistant'
            GROUP BY c.id
            ORDER BY similarity DESC
            LIMIT 1
            """
        )
        row = db.execute(
            sql,
            {
                "embedding_str": embedding_str,
                "pid": project_id,
                "org": ctx.org_id,
            },
        ).fetchone()
    except Exception as e:  # noqa: BLE001
        # Most common in test/dev where pgvector isn't loaded into the
        # local database — fall through to the no-match path so the
        # frontend's fallback still works.
        logger.warning(
            f"best_thread_for_recurring_topic: similarity query failed "
            f"for project={project_id}: {e!r}"
        )
        return BestThreadResponse(thread_id=None)

    if not row:
        return BestThreadResponse(thread_id=None)

    try:
        sim = float(row.similarity if hasattr(row, "similarity") else row[1])
        thread_id = int(row.conversation_id if hasattr(row, "conversation_id") else row[0])
    except (TypeError, ValueError):
        return BestThreadResponse(thread_id=None)

    if sim < RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR:
        return BestThreadResponse(thread_id=None)

    return BestThreadResponse(thread_id=thread_id)
