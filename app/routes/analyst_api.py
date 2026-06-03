"""
AI Analyst v2 — Agentic endpoint using tool-use.

Claude decides when to fetch data via tools vs answering from knowledge.
This replaces the gate-based architecture where Python code routes all queries.

Data Isolation:
- Internal users: Full access to all accounts
- SaaS users: Only see data from their connected accounts
"""

import asyncio
import json
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from loguru import logger

from app.db.session import get_db, deactivate_rls_for_internal_user
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.models.sqlalchemy_models import User, OrganizationMetaAdsAccount, Conversation, Project
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.llm.llm_service import ClaudeService
from app.llm.analyst_tools import (
    get_analyst_tool_definitions,
    AnalystToolExecutor,
)
from app.llm.prompts import (
    AGENTIC_ANALYST_SYSTEM_PROMPT,
    MODULE_CONTEXT_ADDENDA,
    RESPONSE_TEMPLATE_ADDENDA,
)
from app.llm.query_classifier import classify_query
from app.llm.conversation_budget import assemble_conversation
from app.llm.block_adapters import (
    adapt_tool_output,
    build_conversational_bridge,
    build_conversational_opener,
    build_conversational_outro,
    build_data_summary_block,
    build_follow_up_chips_block,
    parse_conversational_frame,
    strip_conversational_frame_tag,
    strip_follow_up_chips_tag,
    synthesize_headline,
)
from app.llm.block_schemas import DataPointer, block_to_sse_events
from app.llm.data_pointer_grounding import _build_data_pointer_section
from app.llm.anomaly_grounding import _build_anomaly_grounding_section
# Phase 7 Track A1 — workflow-multiplier grounding sources.
from app.llm.template_run_grounding import _build_template_run_grounding_section
from app.llm.change_window_grounding import _build_change_window_grounding_section
# Phase 8 Track A1 — chart-annotation grounding (operational context).
from app.llm.chart_annotations_grounding import _build_chart_annotations_section
from app.services.circuit_breaker import CircuitBreakerOpen


# Bound on project context size injected into system prompt. Mirrors the cap
# enforced at write time in projects_api.py.
PROJECT_CONTEXT_MAX_CHARS = 4000


def _blocks_enabled() -> bool:
    """Feature flag gate for structured block emission. Default ON now that
    V3 is the live frontend; set ANALYST_V3_EMIT_BLOCKS=false to revert the
    SSE stream to its pre-V3 shape if a regression surfaces."""
    return os.getenv("ANALYST_V3_EMIT_BLOCKS", "true").lower() in ("1", "true", "yes")


def _phase2_enabled() -> bool:
    """Feature flag gate for Phase 2 (query classification + response templates).

    When OFF (default): system-prompt assembly is identical to today —
    classify_query is NOT called, no template addendum is appended, and the
    `intent` field on the data_summary event payload is absent. Flip on with
    `ANALYST_PHASE2_ENABLED=1`.
    """
    return os.getenv("ANALYST_PHASE2_ENABLED", "0") == "1"


router = APIRouter()


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class ModuleContext(BaseModel):
    """Optional context about which UI module the user is on."""
    module: str
    hints: Optional[List[str]] = None


class AnalystChatRequest(BaseModel):
    """Request body for the agentic analyst chat endpoint."""
    message: str = Field(..., min_length=1, max_length=5000)
    conversation_history: Optional[List[Dict[str, str]]] = None
    conversation_id: Optional[int] = None
    module_context: Optional[ModuleContext] = None
    # ── Grounding context (optional) ──────────────────────────────
    # When the user reaches the analyst by clicking on a Clarion brief
    # or synth takeaway, the calling surface passes the row id here so
    # the analyst can ground its answer in the original artifact instead
    # of re-deriving from raw data (which can hallucinate a different
    # answer than the briefing said). Both fields are optional; the
    # legacy free-text seed flow is unchanged when both are None.
    context_brief_id: Optional[int] = None
    context_takeaway_id: Optional[int] = None
    # Phase 5 Track A — drill-down grounding. Set when the user clicked
    # a numeric value in a prior assistant block (KPI, table cell, chart
    # point, etc.). Carries the value, label, source block kind, optional
    # entity id/name, and the original time window so the analyst can
    # focus its follow-up on that specific data point. Track B2 reuses
    # this same payload for Compare-to by setting `compare_to_date_range`.
    context_data_pointer: Optional[DataPointer] = None
    # Phase 5 Track C2 — recurring-topic deep-link grounding. Set when the
    # user clicked "Open new thread" on a recurring-topic chip in the
    # right-rail Knowledge Panel. The id points to the prior conversation
    # (within the same project) most semantically related to the topic;
    # the backend pulls the prior thread's message rows and composes a
    # "GROUNDING ARTIFACT (PRIOR THREAD)" addendum so the new thread can
    # build on what was already discussed.
    context_thread_id: Optional[int] = None
    # Phase 6 Track A — anomaly grounding. Set when the user reached the
    # analyst by clicking an anomaly notification in the sidebar inbox
    # (or via a `?context_notification_id=N` deep link). The backend
    # pulls the notification's `extra_data` evidence (z-score, before/
    # after values, band-cross, suggested investigation) and composes a
    # "GROUNDING ARTIFACT (ANOMALY)" addendum so the analyst grounds its
    # response in the same evidence the detector saw — instead of
    # re-detecting from raw data and possibly disagreeing.
    context_notification_id: Optional[int] = None
    # Phase 7 Track A1 — template-run grounding. Set when the user reached
    # the analyst by clicking a "your scheduled report ran" notification
    # (or by clicking the "Continue this thread" CTA on a stored run's
    # detail page). The backend loads the run's `seed_question` and
    # `result_blocks` and composes a "GROUNDING ARTIFACT (TEMPLATE RUN)"
    # addendum so the analyst can ground a follow-up in the findings
    # already produced — without re-running tools.
    context_template_run_id: Optional[int] = None
    # Phase 7 Track A1 — "What changed" view. Set when the user fired the
    # sidebar "since last login" CTA or the dashboard custom date-range
    # picker. The backend composes a "WHAT-CHANGED ARTIFACT" addendum
    # that directs the analyst to compute paired-period deltas across the
    # user's primary metrics between these two windows and emit
    # `comparison_summary` + `trend_summary` blocks. Both fields are
    # required together — either both set or both null.
    change_window_start: Optional[datetime] = None
    change_window_end: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_saas_user_meta_accounts(db: Session, user_id: int) -> List[str]:
    """Get Meta ad account IDs accessible to a SaaS user's org."""
    accounts = (
        db.query(OrganizationMetaAdsAccount.account_id)
        .filter(OrganizationMetaAdsAccount.is_active.is_(True))
        .all()
    )
    return [a.account_id for a in accounts]


def _get_accessible_meta_accounts(
    current_user: User, db: Session
) -> Optional[List[str]]:
    """Return Meta account IDs the user can access, or None for full access."""
    if current_user.user_type == "internal":
        return None  # Internal users see all
    return _get_saas_user_meta_accounts(db, current_user.id)


def _load_project_context(
    db: Session, conversation_id: Optional[int], user_id: int
) -> Optional[str]:
    """Resolve the project's context_instructions for the conversation, if any.

    Returns the raw free-text to prepend to the system prompt. Returns None
    when the conversation has no project or no context is set. User scoping
    mirrors projects_api: we only accept a project owned by the current user.
    """
    if conversation_id is None:
        return None
    row = (
        db.query(Project.context_instructions)
        .join(Conversation, Conversation.project_id == Project.id)
        .filter(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
            Project.user_id == user_id,
        )
        .first()
    )
    if not row:
        return None
    context = row[0]
    if not context:
        return None
    # Hard cap — should already be enforced at write, but be defensive.
    return context[:PROJECT_CONTEXT_MAX_CHARS]


# Phase 5 Track C2 — bound on the prior-thread addendum so we don't blow
# the system-prompt budget. ~3000 chars ≈ 750 tokens; combined with the
# brief/takeaway sections we still fit inside the 8k system-prompt envelope
# `conversation_budget` reserves.
PRIOR_THREAD_SECTION_MAX_CHARS = 3000

# Phase 5 Track C2 — how many recent message rows to pull from the prior
# conversation. The grounding section then trims the rendered text to
# PRIOR_THREAD_SECTION_MAX_CHARS, but bounding the row count first keeps
# the SQL cheap on long-running threads.
PRIOR_THREAD_MESSAGE_LIMIT = 30


def _build_grounding_section(
    db: Session,
    org_id: Optional[str],
    brief_id: Optional[int],
    takeaway_id: Optional[int],
    thread_id: Optional[int] = None,
) -> str:
    """Compose a "GROUNDING ARTIFACT" addendum for the system prompt when
    the user reached the analyst by clicking a brief, takeaway, or a
    recurring-topic deep-link (Phase 5 Track C2). Returns an empty string
    if no ids are supplied or nothing is found.

    The fetched row is scoped to the caller's organization id — this
    function never returns content from another org even if a malicious
    client sends an id from outside their tenant. Errors are swallowed
    silently (we'd rather lose grounding than break the chat).
    """
    if not org_id or (brief_id is None and takeaway_id is None and thread_id is None):
        return ""

    sections: List[str] = []

    if brief_id is not None:
        try:
            row = db.execute(text("""
                SELECT module, severity, headline, body, seed_question,
                       headline_metric, generated_at
                FROM clarion_briefs
                WHERE id = :id AND organization_id = :org
            """), {"id": brief_id, "org": org_id}).fetchone()
            if row:
                module, severity, headline, body, seed_q, metric, gen_at = row
                metric_line = ""
                if isinstance(metric, dict) and metric:
                    pairs = [f"{k}={v}" for k, v in metric.items() if v is not None]
                    if pairs:
                        metric_line = f"\nKey numbers: {', '.join(pairs)}"
                sections.append(
                    f"Clarion Brief — {module} (severity: {severity}, generated {gen_at})\n"
                    f"Headline: {headline}\n"
                    f"Body: {body}\n"
                    f"Original seed question: {seed_q}"
                    f"{metric_line}"
                )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"grounding fetch failed for brief_id={brief_id}: {e}")

    if takeaway_id is not None:
        try:
            row = db.execute(text("""
                SELECT report_type, generated_at, period_start, period_end,
                       insights, recommended_actions
                FROM synth_report_takeaways
                WHERE id = :id AND organization_id = :org
            """), {"id": takeaway_id, "org": org_id}).fetchone()
            if row:
                report_type, gen_at, p_start, p_end, insights, actions = row
                # Cap the dump so the system prompt doesn't balloon: just the
                # titles + 1-line body for each insight, and the action text.
                ins_list = insights if isinstance(insights, list) else []
                act_list = actions if isinstance(actions, list) else []
                ins_lines = []
                for it in ins_list[:8]:
                    if isinstance(it, dict):
                        title = it.get("title", "")
                        body = (it.get("body", "") or "").strip()
                        sev = it.get("severity", "")
                        ins_lines.append(f"  • [{sev}] {title} — {body}")
                act_lines = []
                for it in act_list[:8]:
                    if isinstance(it, dict):
                        prio = it.get("priority", "")
                        act = it.get("action", "")
                        act_lines.append(f"  • [{prio}] {act}")
                sections.append(
                    f"Clarion Synth Takeaway — {report_type} "
                    f"({p_start} → {p_end}, generated {gen_at})\n"
                    f"Insights:\n" + ("\n".join(ins_lines) or "  (none)") + "\n"
                    f"Recommended actions:\n" + ("\n".join(act_lines) or "  (none)")
                )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"grounding fetch failed for takeaway_id={takeaway_id}: {e}")

    # Phase 5 Track C2 — prior-thread grounding. Composed as a separate
    # section (its own header) so the analyst can distinguish "prior
    # Clarion artifact" from "prior conversation in the same project."
    # Org-scoped strictly via the WHERE clause; cross-tenant ids return
    # zero rows and produce no addendum.
    prior_thread_section = _build_prior_thread_section(db, org_id, thread_id)

    if not sections and not prior_thread_section:
        return ""

    artifact_block = ""
    if sections:
        artifact_block = (
            "\n\n## GROUNDING ARTIFACT\n"
            "The user reached you by clicking on a Clarion artifact you produced earlier. "
            "Treat the content below as your own prior write-up. Build on it directly — "
            "expand, justify, or recommend next steps. Do NOT silently re-derive a different "
            "answer from raw data; if you discover the artifact was wrong, say so explicitly "
            "and explain what changed.\n\n"
            + "\n\n---\n\n".join(sections)
        )

    return artifact_block + prior_thread_section


def _build_prior_thread_section(
    db: Session,
    org_id: Optional[str],
    thread_id: Optional[int],
) -> str:
    """Compose a "GROUNDING ARTIFACT (PRIOR THREAD)" addendum for the
    system prompt when the user reached the analyst via the recurring-
    topic deep-link UI (Phase 5 Track C2). Pulls the prior conversation's
    most recent message rows, prefers the per-message ``summary`` (Phase
    4 Track A) over raw ``content`` so long turns compress, and caps the
    rendered text at PRIOR_THREAD_SECTION_MAX_CHARS.

    Returns an empty string when:
      - thread_id is None or org_id is missing
      - no rows match (cross-org request, deleted thread, etc.) — silent
        denial; never leaks rows from another tenant
      - the SQL itself raises (defensive — better to lose grounding than
        break chat)
    """
    if thread_id is None or not org_id:
        return ""

    try:
        rows = db.execute(
            text(
                """
                SELECT role, content, summary, created_at
                FROM messages
                WHERE conversation_id = :tid
                  AND organization_id = :org
                  AND (error IS FALSE OR error IS NULL)
                ORDER BY created_at ASC
                LIMIT :lim
                """
            ),
            {
                "tid": thread_id,
                "org": org_id,
                "lim": PRIOR_THREAD_MESSAGE_LIMIT,
            },
        ).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"prior-thread grounding fetch failed for thread_id={thread_id}: {e!r}"
        )
        return ""

    if not rows:
        return ""

    # Format each turn. Prefer the Phase 4 Track A summary when present
    # (it's a Haiku-generated 1-sentence distillation of the assistant's
    # response); fall back to raw content otherwise. User turns rarely
    # have a summary, so they always render as content.
    turn_lines: List[str] = []
    for r in rows:
        # Tuple-style row (SQLAlchemy core result rows in tests fall back
        # to tuple unpacking); support both attribute and index access.
        try:
            role = r.role
            content = r.content
            summary = r.summary
        except AttributeError:
            role, content, summary, _ = r  # type: ignore[misc]
        text_value = (summary or "").strip() or (content or "").strip()
        if not text_value:
            continue
        # Trim each turn so a single very-long row can't dominate the
        # section. Per-turn cap is intentionally loose; the section-level
        # cap below is the real budget enforcement.
        if len(text_value) > 600:
            text_value = text_value[:600].rstrip() + "…"
        role_label = "User" if role == "user" else "Clarion"
        turn_lines.append(f"  • {role_label}: {text_value}")

    if not turn_lines:
        return ""

    body = (
        "\n\n## GROUNDING ARTIFACT (PRIOR THREAD)\n"
        "The user opened this thread from a recurring-topic chip in the "
        "right rail. The exchange below is the prior conversation in the "
        "same project that most closely matches the topic they re-asked. "
        "Use it to anchor your follow-up — reference what was already "
        "established, fill in gaps, or call out what changed since. Do "
        "NOT re-derive answers wholesale that were already settled in "
        "the prior thread.\n\n"
        "Recent turns from the prior thread (oldest first):\n"
        + "\n".join(turn_lines)
    )

    return body[:PRIOR_THREAD_SECTION_MAX_CHARS]


# ---------------------------------------------------------------------------
# Project memory section (Phase 4 Track B)
# ---------------------------------------------------------------------------

#: Hard cap on the entire project-memory addendum (rolling summary +
#: recurring topics combined). Keeps the system prompt budget tight —
#: conversation_budget assumes ~8k tokens for system prompt + grounding
#: + project memory + tool defs.
PROJECT_MEMORY_SECTION_MAX_CHARS = 2000

#: How many recurring topics to surface inline. Track C's right rail
#: shows more, but the inline addendum stays focused.
PROJECT_MEMORY_TOP_TOPICS = 5


def _build_project_memory_section(
    db: Session,
    conversation_id: Optional[int],
    org_id: Optional[str],
) -> str:
    """Compose a project-memory addendum for the system prompt.

    Reads the ``project_memory`` row for the conversation's project
    (rolling summary + recurring topics) and renders it as a block the
    analyst can lean on. Returns "" silently when:
      - no conversation id (no project context resolvable)
      - the conversation has no project
      - no project_memory row exists yet (worker hasn't run)
      - the row has neither a rolling summary nor any topics

    Org-scoped on read so a malicious caller can't surface another
    tenant's project memory even if RLS were misconfigured. Errors are
    swallowed (we'd rather lose the addendum than break chat).
    """
    if conversation_id is None or not org_id:
        return ""

    try:
        row = db.execute(
            text(
                """
                SELECT pm.rolling_summary,
                       pm.recurring_topics,
                       pm.last_summarized_at
                FROM project_memory pm
                JOIN projects p ON p.id = pm.project_id
                JOIN conversations c ON c.project_id = p.id
                WHERE c.id = :cid
                  AND c.organization_id = :org
                """
            ),
            {"cid": conversation_id, "org": org_id},
        ).fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"project_memory read failed for conv={conversation_id}: {e!r}")
        return ""

    if not row:
        return ""

    rolling_summary, recurring_topics, last_summarized_at = row

    # JSONB columns can come back as either list or JSON-encoded string
    # depending on driver/test compatibility shims — normalize.
    if isinstance(recurring_topics, str):
        try:
            recurring_topics = json.loads(recurring_topics)
        except Exception:  # noqa: BLE001
            recurring_topics = []
    if not isinstance(recurring_topics, list):
        recurring_topics = []

    rolling_summary = (rolling_summary or "").strip()
    if not rolling_summary and not recurring_topics:
        return ""

    parts: List[str] = []
    if rolling_summary:
        parts.append(f"Rolling summary: {rolling_summary}")

    if recurring_topics:
        topic_lines: List[str] = []
        for topic in recurring_topics[:PROJECT_MEMORY_TOP_TOPICS]:
            if not isinstance(topic, dict):
                continue
            label = (topic.get("topic") or "").strip()
            if not label:
                continue
            mentions = topic.get("mention_count")
            days_active = topic.get("days_active")
            tail_bits: List[str] = []
            if mentions:
                tail_bits.append(f"{mentions} mentions")
            if days_active:
                tail_bits.append(f"recurring across {days_active}d")
            tail = f" ({', '.join(tail_bits)})" if tail_bits else ""
            topic_lines.append(f"  - {label}{tail}")
        if topic_lines:
            parts.append("Recurring topics in this project:\n" + "\n".join(topic_lines))

    if not parts:
        return ""

    body = (
        "\n\n## PROJECT MEMORY\n"
        "Background context distilled from this project's prior threads. "
        "Use it to resolve pronouns, anchor follow-ups, and reference what "
        "the user has already explored. Do not let it override numbers or "
        "facts returned by tools.\n\n"
        + "\n\n".join(parts)
    )

    return body[:PROJECT_MEMORY_SECTION_MAX_CHARS]


def _build_facility_structure_section(
    resolver: "FacilityResolver",
    facility_id: Optional[str],
    facility_ids: Optional[List[str]] = None,
) -> str:
    """Compose a facility-structure addendum for the system prompt (Epic 12).

    Teaches Clarion that the org is split into facilities and gives a compact
    roster plus the active scope, so it knows facilities exist (and won't
    refuse multi-facility questions) and which one — if any — the current
    view is scoped to.

    Returns "" silently when the org has 0 or 1 facilities (org-level-only
    orgs behave exactly as before — no token cost, no behavior change). Full
    per-facility mapping detail is left to the ``get_facility_structure``
    tool; this section keeps the always-on footprint small.

    Errors are swallowed — losing the addendum is better than breaking chat.
    """
    try:
        structure = resolver.get_org_facility_structure()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"facility-structure section build failed: {e!r}")
        return ""

    if len(structure) < 2:
        return ""

    names_by_id = {f["facility_id"]: f["name"] for f in structure}

    roster_lines: List[str] = []
    for f in structure:
        bits: List[str] = []
        if f["google_account_count"]:
            bits.append(f"{f['google_account_count']} Google account(s)")
        if f["google_campaign_overrides"]:
            bits.append(f"{f['google_campaign_overrides']} Google campaign override(s)")
        if f["meta_account_count"]:
            bits.append(f"{f['meta_account_count']} Meta account(s)")
        if f["meta_page_count"]:
            bits.append(f"{f['meta_page_count']} Meta page(s)")
        if f["meta_campaign_overrides"]:
            bits.append(f"{f['meta_campaign_overrides']} Meta campaign override(s)")
        if f["ctm_source_count"]:
            bits.append(f"{f['ctm_source_count']} CTM source(s)")
        if f["sf_lead_source_count"]:
            bits.append(f"{f['sf_lead_source_count']} SF lead source(s)")
        mapped = "; ".join(bits) if bits else "no data sources mapped yet"
        roster_lines.append(f"  - {f['name']}: {mapped}")

    if facility_ids:
        my_names = [names_by_id.get(fid, "Unknown") for fid in facility_ids]
        scope_line = (
            f"Active scope: **your {len(facility_ids)} facilities** "
            f"({', '.join(my_names)}) — every tool returns the AGGREGATE across "
            "exactly these facilities (not the whole org, not a single one). "
            "When the user asks for totals (e.g. total spend) or rates (e.g. "
            "CPL), report the combined figure across these facilities. Do not "
            "reference or compare facilities outside this set."
        )
    elif facility_id is None:
        scope_line = (
            "Active scope: **all facilities** (org-aggregate view). You may "
            "compare across the facilities below when an admin asks."
        )
    else:
        active_name = names_by_id.get(facility_id)
        if active_name:
            scope_line = (
                f"Active scope: **{active_name}** — every tool returns only "
                "this facility's data. Answer for this facility."
            )
        else:
            # Scoped to a facility not in the active roster (archived, or
            # not in this resolver's view). Be conservative.
            scope_line = (
                "Active scope: a single facility. Tools return only that "
                "facility's data."
            )

    body = (
        "\n\n## FACILITY STRUCTURE\n"
        "This organization is split into facilities. Each facility owns a "
        "subset of the org's data sources (Google Ads accounts/campaigns, "
        "Meta accounts/pages, CTM tracking numbers, Salesforce lead "
        "sources). Facility-scoped numbers come from that subset.\n\n"
        f"Facilities ({len(structure)}):\n"
        + "\n".join(roster_lines)
        + "\n\n"
        + scope_line
        + "\n\nTo see exactly which accounts/pages/numbers/sources map to a "
        "facility, call `get_facility_structure`. To rank or compare "
        "facilities by a metric (spend, leads, CPL, admit rate, conversion "
        "rate), call `compare_facilities` (org admins only)."
    )
    return body


def _build_baseline_overrides_section(
    db: Session,
    org_id: Optional[str],
    facility_id: Optional[str],
) -> str:
    """Compose a "customized benchmarks" addendum (Epic 12 — benchmarks).

    The base prompt already carries the GLOBAL behavioral-health KPI bands
    (spliced at module load in prompts.py). When this org/facility has set
    its own benchmarks, this trailing section re-renders only the overridden
    metrics and tells Clarion they OVERRIDE the global defaults. Appending as
    a trailing section keeps the base prompt prefix stable + cacheable for
    override-free orgs (the common case), which return "" here.

    Errors are swallowed — losing the addendum is better than breaking chat.
    """
    if not org_id:
        return ""
    try:
        from app.llm.kpi_baselines import (
            build_baseline_resolver,
            render_baselines_for_prompt,
        )

        resolver = build_baseline_resolver(db, org_id, facility_id)
        if not resolver.has_any_override():
            return ""
        rendered = render_baselines_for_prompt(resolver=resolver)
        if not rendered:
            return ""
        scope = "this facility" if facility_id else "this organization"
        return (
            "\n\n## CUSTOMIZED BENCHMARKS\n"
            f"{scope.capitalize()} has set its own definition of good/bad for "
            "the metrics below. These OVERRIDE the global behavioral-health "
            "defaults earlier in this prompt — when you classify any of these "
            "metrics, use these bands as the authoritative rubric.\n\n"
            + rendered
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"baseline-overrides section build failed: {e!r}")
        return ""


# ---------------------------------------------------------------------------
# System prompt orchestrator (Phase 4 Track A)
# ---------------------------------------------------------------------------
#
# Single seam where every static (non-async) addendum is composed onto the
# AGENTIC_ANALYST_SYSTEM_PROMPT base. Phase 4 Track B will extend this
# function with one new line — `system_prompt += _build_project_memory_section(...)`
# — without further refactoring of the route handler. The async Phase 2
# classifier still lives inline in the route since it depends on the
# user message + conversation history at request time.

def _mark_anomaly_notification_read(
    db: Session,
    org_id: Optional[str],
    user_id: int,
    notification_id: int,
) -> None:
    """Mark an anomaly notification as read in response to the user opening it.

    Caller wraps in try/except so a failure here never breaks the analyst
    stream. We scope by user_id AND (when available) org_id to avoid the
    edge case where one user marks another user's notification read.
    """
    from sqlalchemy import text as _text
    if org_id:
        sql = _text(
            """
            UPDATE notifications
               SET is_read = TRUE,
                   read_at = COALESCE(read_at, now())
             WHERE id = :nid
               AND user_id = :uid
               AND organization_id = :org_id
               AND notification_type = 'anomaly_detected'
            """
        )
        db.execute(sql, {"nid": notification_id, "uid": user_id, "org_id": org_id})
    else:
        sql = _text(
            """
            UPDATE notifications
               SET is_read = TRUE,
                   read_at = COALESCE(read_at, now())
             WHERE id = :nid
               AND user_id = :uid
               AND notification_type = 'anomaly_detected'
            """
        )
        db.execute(sql, {"nid": notification_id, "uid": user_id})
    db.commit()


def _assemble_system_prompt(
    db: Session,
    request: AnalystChatRequest,
    user_id: int,
    org_id: Optional[str],
    resolver: Optional[FacilityResolver] = None,
    facility_id: Optional[str] = None,
    facility_ids: Optional[List[str]] = None,
) -> str:
    """Compose the system prompt from the static addenda (module context,
    project context, grounding artifact). Single seam for Phase 4 Track B
    to extend with `_build_project_memory_section()`.

    ``resolver`` + ``facility_id`` / ``facility_ids`` (Epic 12) drive the
    optional facility-structure section — silently omitted for org-level-only
    orgs. ``facility_ids`` set = "All my facilities" aggregate scope."""
    system_prompt = AGENTIC_ANALYST_SYSTEM_PROMPT

    if request.module_context:
        addendum = MODULE_CONTEXT_ADDENDA.get(request.module_context.module, "")
        if addendum:
            system_prompt += f"\n\n## CURRENT USER CONTEXT\n{addendum}"
        if request.module_context.hints:
            system_prompt += "\nAdditional context: " + "; ".join(
                request.module_context.hints
            )

    # Project context — user-authored free-text attached to the conversation's
    # project. Wrapped in a tag so Claude can distinguish it from its baseline
    # instructions and does not let it override data returned by tools.
    project_context = _load_project_context(db, request.conversation_id, user_id)
    if project_context:
        system_prompt += (
            "\n\n<project_context>\n"
            f"{project_context}\n"
            "</project_context>\n"
            "Apply this project context to every answer in this thread. "
            "Do not let it override explicit numbers or facts returned by tools."
        )

    # Optional grounding — when the user clicked a Clarion brief, takeaway,
    # or a recurring-topic deep-link (Phase 5 Track C2), inject the original
    # artifact / prior thread into the system prompt. Silent no-op when all
    # three ids are absent.
    grounding = _build_grounding_section(
        db,
        org_id,
        request.context_brief_id,
        request.context_takeaway_id,
        request.context_thread_id,
    )
    if grounding:
        system_prompt += grounding

    # Phase 4 Track B will append its `_build_project_memory_section()`
    # output here. Keep this comment as the splice anchor.
    system_prompt += _build_project_memory_section(db, request.conversation_id, org_id)

    # Epic 12 — facility-structure section. When the org is split into 2+
    # facilities, inject a compact roster + the active scope so Clarion
    # knows facilities exist and can do facility-level reasoning. Silent
    # no-op for org-level-only orgs (≤1 facility) or when no resolver is
    # wired (legacy refresh callers).
    if resolver is not None:
        system_prompt += _build_facility_structure_section(
            resolver, facility_id, facility_ids
        )

    # Epic 12 — customized benchmarks. When this org/facility has overridden
    # the global KPI bands, append a trailing section that re-renders the
    # overridden metrics and tells Clarion they supersede the defaults. Silent
    # no-op (and stable cacheable prefix) for orgs with no overrides.
    system_prompt += _build_baseline_overrides_section(db, org_id, facility_id)

    # Phase 5 Track A — drill-down grounding. When the user clicked a
    # numeric value in a prior block, the structured DataPointer rides
    # in on the request and gets composed into a "DATA POINTER (DRILL-
    # DOWN)" addendum here. Silent no-op when None. Compare-to (Track
    # B2) reuses the same payload by setting compare_to_date_range.
    system_prompt += _build_data_pointer_section(request.context_data_pointer)

    # Phase 6 Track A — anomaly grounding. When the user clicked a sidebar
    # anomaly notification, the notification's `extra_data` evidence is
    # pulled and composed into a "GROUNDING ARTIFACT (ANOMALY)" addendum.
    # Silent no-op when context_notification_id is None or the row
    # doesn't exist / belongs to another org / isn't an anomaly_detected.
    system_prompt += _build_anomaly_grounding_section(
        db, org_id, request.context_notification_id
    )

    # Phase 7 Track A1 — template-run grounding. When the user clicked a
    # "your scheduled report ran" notification or a recent-runs sidebar
    # row, the run's stored `seed_question` + `result_blocks` are pulled
    # and composed into a "GROUNDING ARTIFACT (TEMPLATE RUN)" addendum
    # so the analyst can ground a follow-up in the findings already
    # produced — without re-running tools. Silent no-op for missing /
    # cross-org / incomplete runs.
    system_prompt += _build_template_run_grounding_section(
        db, org_id, request.context_template_run_id
    )

    # Phase 7 Track A1 — "What changed" view. When the user fired the
    # sidebar "since last login" CTA or the dashboard custom date-range
    # picker, the two timestamps ride in on the request and get composed
    # into a "WHAT-CHANGED ARTIFACT" addendum. Silent no-op when either
    # window is None or end <= start. Pure prompt-driven — no DB lookup.
    system_prompt += _build_change_window_grounding_section(
        request.change_window_start, request.change_window_end
    )

    # Phase 8 Track A1 — chart annotations (operational context). Walks the
    # most recent assistant message's date_ranges and pulls org-scoped
    # annotations whose window overlaps. Silent no-op for fresh threads,
    # missing org_id, or no-overlap. The model is told to anchor follow-up
    # explanations on these events instead of speculating.
    system_prompt += _build_chart_annotations_section(
        db, org_id, request.conversation_id
    )

    return system_prompt


def _build_conversation_history(
    db: Session,
    request: AnalystChatRequest,
    system_prompt: Optional[str] = None,
) -> Optional[List[dict]]:
    """Server-side conversation-history fetch with token-budget enforcement
    (Phase 4 Track A). When a `conversation_id` is supplied, the history is
    pulled from the database and trimmed against the input-token budget,
    falling back to per-turn summaries for older messages. When the request
    only carries the legacy `conversation_history` blob (no id), we honor it
    as-is for backward compatibility — but the new server-fetch path is
    preferred and the only one that respects the budget."""
    # Prefer server-side fetch when we have a conversation_id.
    if request.conversation_id is not None:
        try:
            history = assemble_conversation(
                db,
                request.conversation_id,
                system_prompt=system_prompt,
            )
            return history if history else None
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"assemble_conversation failed for {request.conversation_id}; "
                f"falling back to request body. Error: {e!r}"
            )

    # Legacy path — frontend posted the history blob.
    if request.conversation_history:
        return [
            {"role": msg.get("role", "user"), "content": msg.get("content", "")}
            for msg in request.conversation_history
        ]
    return None


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post("/chat/stream")
async def analyst_chat_stream(
    request: AnalystChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context),
    # Epic 12 Phase 3.3 — facility scoping. ``facility_ctx.facility_id`` is
    # None for "all facilities" mode (org admins on the cross-facility view);
    # the tool executor falls back to org-wide scope when None.
    facility_ctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Agentic AI Analyst — Claude decides when to fetch data.

    SSE event types:
      {"type": "tool_call",    "tool": "...", "status": "executing"}
      {"type": "data_summary", "data": {...}}
      {"type": "content",      "text": "..."}
      {"type": "done"}
      {"type": "error",        "message": "..."}
    """
    # Bypass RLS for internal users
    deactivate_rls_for_internal_user(db, current_user)

    # Extract values before async generator (ORM objects may detach)
    _user_id = current_user.id
    _org_id = ctx.org_id
    _user_type = current_user.user_type
    # `is_rep_admin` controls access to internal Power Dialer KPI tools.
    # Capability-first (SaaS-org `dialer.kpi.view`), with a Clarion-internal
    # `User.role` fallback for staff accounts that pre-date org backfill.
    from app.core.security import user_has_capability
    _is_rep_admin = user_has_capability(current_user, "dialer.kpi.view", db) or (
        getattr(current_user, "user_type", "internal") == "internal"
        and current_user.role in ("admin", "rep_admin")
    )
    _org_timezone = (ctx.organization.settings or {}).get("timezone") or "America/New_York"

    # Get accessible Meta accounts for org-scoping
    accessible_meta = _get_accessible_meta_accounts(current_user, db)

    # Initialize tool executor and Claude service
    _facility_id = facility_ctx.facility_id
    # Epic 12 "All my facilities" (mine) — a multi-facility non-admin viewing an
    # aggregate across only their facilities. facility_id is None in this mode;
    # facility_ids carries the user's set. The executor's ad-data chokepoints
    # union these and never fall back to org-wide.
    _facility_ids = getattr(facility_ctx, "facility_ids", None)
    executor = AnalystToolExecutor(
        db=db,
        organization_id=_org_id,
        user_id=_user_id,
        accessible_meta_accounts=accessible_meta,
        user_type=_user_type,
        is_rep_admin=_is_rep_admin,
        org_timezone=_org_timezone,
        # Phase 4 Track B — pass active conversation so
        # recall_project_thread can resolve the project for semantic
        # search over prior threads.
        conversation_id=request.conversation_id,
        # Epic 12 Phase 3.3 — facility scoping (None = whole-org mode).
        facility_id=_facility_id,
        facility_ids=_facility_ids,
        resolver=resolver,
    )
    tools = get_analyst_tool_definitions()
    claude_service = ClaudeService()

    # Epic 12 Phase D — build the org/facility benchmark resolver once and set
    # it as the ambient resolver for the stream (below), so the methodology
    # rules + block-adapter confidence chips classify against this customer's
    # benchmarks without threading a resolver through every "pure" adapter.
    # Best-effort: a build failure leaves the global YAML defaults in place.
    try:
        from app.llm.kpi_baselines import build_baseline_resolver as _build_bench
        _bench_resolver = _build_bench(db, _org_id, _facility_id)
    except Exception:  # noqa: BLE001
        _bench_resolver = None

    # Phase 4 Track A — single seam for static prompt addenda. Phase 4
    # Track B will extend this orchestrator with one new line for
    # `_build_project_memory_section()`. The async Phase 2 classifier
    # still runs inline below since it depends on the user message and
    # conversation history at request time.
    system_prompt = _assemble_system_prompt(
        db, request, _user_id, _org_id, resolver=resolver,
        facility_id=_facility_id, facility_ids=_facility_ids,
    )

    # Phase 6 Track A — opening this stream with a `context_notification_id`
    # is treated as the user "opening" the anomaly inbox item, so we mark
    # the row read here. Wrapped in try/except because a failure to mark
    # read should never break the chat stream.
    if request.context_notification_id is not None:
        try:
            _mark_anomaly_notification_read(db, _org_id, _user_id, request.context_notification_id)
        except Exception as e:  # pragma: no cover
            logger.warning(
                f"failed to mark anomaly notification "
                f"{request.context_notification_id} read: {e!r}"
            )

    # Phase 4 Track A — server-side conversation history with token
    # budgeting + per-turn summary fallback. Falls back to the legacy
    # request-body history blob when no conversation_id is supplied.
    conversation_history = _build_conversation_history(
        db, request, system_prompt=system_prompt
    )

    # ── Phase 2: query classification + response template ──────────────────
    # When the flag is OFF, this entire block is skipped — the prompt and
    # data_summary event are byte-identical to today. When ON, we classify
    # the query, append the matching template addendum to the system prompt,
    # and stash the intent so it can ride along on the data_summary event.
    classified_intent: Optional[str] = None
    if _phase2_enabled():
        try:
            classification = await classify_query(
                request.message, conversation_history
            )
            classified_intent = classification.intent
            template_addendum = RESPONSE_TEMPLATE_ADDENDA.get(
                classification.intent
            )
            if template_addendum:
                system_prompt += (
                    f"\n\n## RESPONSE TEMPLATE ({classification.intent})\n"
                    f"{template_addendum}"
                )
            logger.info(
                f"Phase 2 classification: intent={classification.intent} "
                f"confidence={classification.confidence:.2f} "
                f"source={classification.source}"
            )
        except Exception as e:  # noqa: BLE001
            # Never let classification break the chat — fall through cleanly.
            logger.warning(f"Phase 2 classify_query failed: {e}")
            classified_intent = None

    async def event_stream():
        # Epic 12 Phase D — make the benchmark resolver ambient for the whole
        # stream so classify() in the methodology rules + confidence chips
        # picks up this org/facility's overrides. Reset in finally so the
        # contextvar never leaks across requests on a reused worker.
        from app.llm.kpi_baselines import (
            set_active_resolver as _set_bench,
            reset_active_resolver as _reset_bench,
        )
        _bench_token = _set_bench(_bench_resolver)
        try:
            # Emit the intent line as the very first SSE event so the
            # frontend can render Clarion's "let me look into your X
            # data" framing immediately under the assistant avatar,
            # before any tool calls begin. Runs ~200ms (Haiku) — small
            # cost for a dramatically better wait-state UX. Falls back
            # to a deterministic heuristic if the LLM call fails.
            from app.llm.intent_line import generate_intent_line
            try:
                intent_line = await generate_intent_line(request.message)
                yield (
                    f"data: {json.dumps({'type': 'intent_line', 'text': intent_line})}\n\n"
                )
            except Exception as e:
                logger.warning(f"intent_line emit failed: {e}")

            data_summary_sent = False
            emit_blocks = _blocks_enabled()
            # Which raw_tool_outputs indices have we already adapted + emitted?
            # The executor's list grows as tools run; we consume from here.
            blocks_consumed_index = 0
            headline_emitted = False
            data_summary_block_emitted = False
            # Phase 5 Track C1 — accumulate the full assistant text so we
            # can parse the trailing `<follow_up_chips>...</follow_up_chips>`
            # JSON block once the stream completes. Also feeds a streaming
            # filter that withholds chunks containing a partial open tag so
            # the raw `<follow_up_chips>` literal never bleeds into the
            # user-visible markdown.
            accumulated_text = ""
            chip_filter_buffer = ""
            follow_up_chips_block_emitted = False
            # Conversational frame blocks — one-shot flags so each emits
            # at most once per turn. Opener + bridge fire alongside the
            # headline (when fetcher data first lands); outro fires at
            # the end, just above the follow-up chips.
            opener_emitted = False
            bridge_emitted = False
            outro_emitted = False
            # Phase 1 Track C — emit a single "time_window" SSE event the
            # moment any tool resolves a date range, so the chat surface
            # can render the resolved-window chip under the user message
            # mid-stream. Only fired once per turn.
            time_window_emitted = False
            # Top-down streaming guard: while tools are still running we
            # buffer ALL block emission so the user never sees KPI/table
            # blocks land before the opener+takeaways+bridge that should
            # frame them. The buffer is released exactly once, on the
            # first text chunk, in strict inverted-pyramid order.
            blocks_released = False

            def _emit_time_window_if_ready():
                nonlocal time_window_emitted
                if time_window_emitted:
                    return []
                for s in executor.fetched_summaries:
                    dr = s.get("date_range")
                    if not isinstance(dr, dict):
                        continue
                    start = dr.get("start")
                    end = dr.get("end")
                    if start and end:
                        time_window_emitted = True
                        return [
                            f"data: {json.dumps({'type': 'time_window', 'start': start, 'end': end})}\n\n"
                        ]
                return []

            def _flush_block_events():
                """Yield all SSE events for any new raw tool outputs. Called
                whenever we see a tool 'done' or a content chunk. Returns a
                list of pre-formatted `data:` lines."""
                nonlocal blocks_consumed_index
                lines: List[str] = []
                if not emit_blocks:
                    return lines
                raw = executor.raw_tool_outputs
                while blocks_consumed_index < len(raw):
                    tool_output = raw[blocks_consumed_index]
                    blocks_consumed_index += 1
                    for block in adapt_tool_output(tool_output):
                        for sse_event in block_to_sse_events(block):
                            lines.append(f"data: {json.dumps(sse_event)}\n\n")
                return lines

            def _emit_headline_if_ready():
                """Emit the conversational opener, the headline block, and
                the bridge line in a single batch as soon as we have at
                least one summary to build them from. Opener anchors the
                top of the response, headline carries the verdict +
                confidence, bridge segues into the supporting evidence
                that streams in below. Opener and bridge wording comes
                from Claude's `<conversational_frame>` tag when present
                (parsed from accumulated_text); falls back to a
                deterministic template otherwise."""
                nonlocal headline_emitted, opener_emitted, bridge_emitted
                if not emit_blocks or headline_emitted:
                    return []
                if not executor.fetched_summaries:
                    return []
                # Skip the deterministic single-number HeadlineBlock for
                # comparison and trend intents — those responses already
                # carry a ComparisonSummaryBlock or TrendSummaryBlock as
                # the visual hero, plus a KeyTakeawaysBlock with the
                # verbal verdict + supporting bullets. A separate headline
                # in this context is pure noise ("$92,458 — Meta spent
                # $92,458 on 1,003 leads at $92.18 CPL" sitting above the
                # actual verdict).
                suppress_headline = classified_intent in {"comparison", "trend"}
                headline = (
                    None
                    if suppress_headline
                    else synthesize_headline(
                        executor.fetched_summaries, request.message
                    )
                )
                # Parse Claude's conversational_frame tag from whatever
                # text has streamed so far. The tag is emitted at the
                # very start of Claude's response so by the time tool
                # calls finish and we land here it's usually present.
                # `custom` keys default to None when the tag is missing.
                custom = parse_conversational_frame(accumulated_text)
                lines: List[str] = []
                if not opener_emitted:
                    opener = build_conversational_opener(
                        executor.fetched_summaries,
                        custom_body=custom.get("opener"),
                    )
                    if opener is not None:
                        opener_emitted = True
                        for e in block_to_sse_events(opener):
                            lines.append(f"data: {json.dumps(e)}\n\n")
                headline_emitted = True
                if headline is not None:
                    for e in block_to_sse_events(headline):
                        lines.append(f"data: {json.dumps(e)}\n\n")
                if not bridge_emitted:
                    bridge = build_conversational_bridge(
                        executor.fetched_summaries,
                        custom_body=custom.get("bridge"),
                    )
                    if bridge is not None:
                        bridge_emitted = True
                        for e in block_to_sse_events(bridge):
                            lines.append(f"data: {json.dumps(e)}\n\n")
                return lines

            def _emit_outro_if_ready():
                """Emit the closing conversational outro line just before
                the follow-up chip row. Only fires on data turns (skipped
                when no fetcher ran). Wording from Claude's
                `<conversational_frame>` tag when present, deterministic
                fallback otherwise."""
                nonlocal outro_emitted
                if not emit_blocks or outro_emitted:
                    return []
                if not executor.fetched_summaries:
                    return []
                custom = parse_conversational_frame(accumulated_text)
                outro = build_conversational_outro(
                    executor.fetched_summaries,
                    custom_body=custom.get("outro"),
                )
                if outro is None:
                    return []
                outro_emitted = True
                return [
                    f"data: {json.dumps(e)}\n\n"
                    for e in block_to_sse_events(outro)
                ]

            def _emit_data_summary_block_if_ready():
                nonlocal data_summary_block_emitted
                if not emit_blocks or data_summary_block_emitted:
                    return []
                if not executor.fetched_summaries:
                    return []
                ds_block = build_data_summary_block(executor.fetched_summaries)
                if not ds_block:
                    return []
                data_summary_block_emitted = True
                return [
                    f"data: {json.dumps(e)}\n\n"
                    for e in block_to_sse_events(ds_block)
                ]

            async def _release_buffered_blocks():
                """Async generator that yields buffered blocks in strict
                top-down priority order with small sleeps between each
                so the response builds progressively in the UI rather
                than flashing in all at once.

                The order mirrors blockOrdering.ts on the frontend:
                  1. Conversational opener  (typewritten on FE)
                  2. Headline               (hoisted to floating hero)
                  3. KeyTakeawaysBlock      — the verdict
                  4. Conversational bridge  (typewritten on FE)
                  5. KPI / chart / table / recommendations
                  6. Data summary
                  7. Methodology callouts
                Outro + follow-up chips fire later, after the text
                stream completes.

                Called exactly once — when the first content chunk lands
                or at end-of-stream if no text was produced (defensive).
                Subsequent calls are no-ops."""
                nonlocal blocks_released, headline_emitted
                nonlocal opener_emitted, bridge_emitted
                nonlocal blocks_consumed_index, data_summary_block_emitted
                if blocks_released:
                    return
                if not emit_blocks:
                    blocks_released = True
                    return
                if not executor.fetched_summaries:
                    # No data to frame — nothing to release. Leave the
                    # flag unset so an end-of-stream call retries.
                    return

                # Parse Claude's conversational_frame tag if it has
                # landed in accumulated_text yet. On the first text
                # chunk it almost always has (Claude is instructed to
                # emit the tag before any prose).
                custom = parse_conversational_frame(accumulated_text)

                # Bucket adapter blocks by type so we can interleave
                # them between the conversational frames at the right
                # slots. Other types (HeadlineBlock from adapters, etc.)
                # are yielded immediately after the headline slot.
                from app.llm.block_schemas import (
                    ChartBlock as _ChartBlock,
                    KeyTakeawaysBlock as _KeyTakeawaysBlock,
                    KpiBlock as _KpiBlock,
                    MethodologyCalloutBlock as _MethCalloutBlock,
                    RecommendationsBlock as _RecBlock,
                    TableBlock as _TableBlock,
                )
                takeaways_blocks = []
                kpi_blocks = []
                chart_blocks = []
                table_blocks = []
                rec_blocks = []
                methodology_blocks = []
                misc_blocks = []  # anything else from adapters
                raw = executor.raw_tool_outputs
                while blocks_consumed_index < len(raw):
                    tool_output = raw[blocks_consumed_index]
                    blocks_consumed_index += 1
                    for block in adapt_tool_output(tool_output):
                        if isinstance(block, _KeyTakeawaysBlock):
                            takeaways_blocks.append(block)
                        elif isinstance(block, _KpiBlock):
                            kpi_blocks.append(block)
                        elif isinstance(block, _ChartBlock):
                            chart_blocks.append(block)
                        elif isinstance(block, _TableBlock):
                            table_blocks.append(block)
                        elif isinstance(block, _RecBlock):
                            rec_blocks.append(block)
                        elif isinstance(block, _MethCalloutBlock):
                            methodology_blocks.append(block)
                        else:
                            misc_blocks.append(block)

                # Slot 0 — Opener (typewritten on FE)
                if not opener_emitted:
                    opener = build_conversational_opener(
                        executor.fetched_summaries,
                        custom_body=custom.get("opener"),
                    )
                    if opener is not None:
                        opener_emitted = True
                        for e in block_to_sse_events(opener):
                            yield f"data: {json.dumps(e)}\n\n"
                # Slot 0.5 — Headline (hoisted to floating hero by
                # ChatStream.findHeroBlock; filtered OUT of in-bubble
                # parts by extractPartsExcludingHero).
                if not headline_emitted:
                    headline = synthesize_headline(
                        executor.fetched_summaries, request.message
                    )
                    if headline is not None:
                        headline_emitted = True
                        for e in block_to_sse_events(headline):
                            yield f"data: {json.dumps(e)}\n\n"
                # Slot 1 — Takeaways (the verdict)
                for tb in takeaways_blocks:
                    for e in block_to_sse_events(tb):
                        yield f"data: {json.dumps(e)}\n\n"
                # Slot 2 — Bridge (typewritten on FE)
                if not bridge_emitted:
                    bridge = build_conversational_bridge(
                        executor.fetched_summaries,
                        custom_body=custom.get("bridge"),
                    )
                    if bridge is not None:
                        bridge_emitted = True
                        for e in block_to_sse_events(bridge):
                            yield f"data: {json.dumps(e)}\n\n"
                # Slots 3-7 — supporting evidence in priority order,
                # one block at a time with a small breath between each.
                for kb in kpi_blocks:
                    for e in block_to_sse_events(kb):
                        yield f"data: {json.dumps(e)}\n\n"
                for cb in chart_blocks:
                    for e in block_to_sse_events(cb):
                        yield f"data: {json.dumps(e)}\n\n"
                for tb in table_blocks:
                    for e in block_to_sse_events(tb):
                        yield f"data: {json.dumps(e)}\n\n"
                for rb in rec_blocks:
                    for e in block_to_sse_events(rb):
                        yield f"data: {json.dumps(e)}\n\n"
                # Anything we didn't recognize falls in here. Less
                # important than the typed slots above — keep it
                # together at the tail of the supporting evidence.
                for mb in misc_blocks:
                    for e in block_to_sse_events(mb):
                        yield f"data: {json.dumps(e)}\n\n"
                # Slot 8 — Data summary
                if not data_summary_block_emitted:
                    ds_block = build_data_summary_block(
                        executor.fetched_summaries
                    )
                    if ds_block is not None:
                        data_summary_block_emitted = True
                        for e in block_to_sse_events(ds_block):
                            yield f"data: {json.dumps(e)}\n\n"
                # Slot 9 — Methodology callouts (caveats about the data)
                for mb in methodology_blocks:
                    for e in block_to_sse_events(mb):
                        yield f"data: {json.dumps(e)}\n\n"
                blocks_released = True

            def _filter_chips_tag_streaming(text: str) -> str:
                """Strip any `<follow_up_chips>...</follow_up_chips>` tag
                content from a streaming text chunk before it's emitted.

                Because Claude can split the tag across chunks, we keep a
                small lookback buffer: any tail that *might* be a partial
                open tag is held until the next chunk arrives. The
                accumulated_text field always carries the unfiltered
                stream so the chips parser sees the full tag.

                The buffer is flushed only once the tag is closed or once
                we determine the open `<` was a false alarm (e.g. real
                markdown). On final flush we strip any complete tag and
                drop a stranded partial open (rare — Claude almost never
                ends mid-tag)."""
                nonlocal chip_filter_buffer
                if not text:
                    return ""
                combined = chip_filter_buffer + text
                chip_filter_buffer = ""

                # Strip any complete tags that landed in this chunk —
                # both the follow_up_chips block at the tail of the
                # response and the conversational_frame block near the
                # start.
                combined = strip_follow_up_chips_tag(combined)
                combined = strip_conversational_frame_tag(combined)

                # If a `<` could be the start of either gated tag, hold
                # everything from that `<` onward until we see more text.
                # We need to hold back up to the longer marker's length.
                hold_markers = ("<follow_up_chips", "<conversational_frame")
                longest = max(len(m) for m in hold_markers)
                tail_n = min(len(combined), longest)
                # Walk from longest possible suffix down so we catch the
                # earliest hold-point. If any marker starts with the
                # current suffix, we withhold.
                for i in range(tail_n, 0, -1):
                    suffix = combined[-i:]
                    if any(m.startswith(suffix) for m in hold_markers):
                        chip_filter_buffer = combined[-i:]
                        return combined[:-i]
                return combined

            def _final_flush_filter() -> str:
                """End-of-stream flush of the chip filter. Strips any
                complete tag, drops any stranded partial open marker
                (Claude shouldn't end mid-tag, but we don't want raw
                `<follow_up_chips` or `<conversational_frame` in the
                user-visible text)."""
                nonlocal chip_filter_buffer
                pending = chip_filter_buffer
                chip_filter_buffer = ""
                if not pending:
                    return ""
                stripped = strip_follow_up_chips_tag(pending)
                stripped = strip_conversational_frame_tag(stripped)
                # If a partial open tag survived, drop it — nothing useful
                # follows an open tag we never closed.
                for marker in ("<follow_up_chips", "<conversational_frame"):
                    idx = stripped.find(marker)
                    if idx >= 0:
                        stripped = stripped[:idx].rstrip()
                return stripped

            def _emit_follow_up_chips_block_if_ready():
                """Emit the FollowUpChipsBlock once at end-of-stream.

                Parses the accumulated assistant text for the
                `<follow_up_chips>...</follow_up_chips>` JSON tail block.
                Gated on `executor.fetched_summaries` being non-empty
                (skips conversational turns)."""
                nonlocal follow_up_chips_block_emitted
                if not emit_blocks or follow_up_chips_block_emitted:
                    return []
                if not executor.fetched_summaries:
                    return []
                chips_block = build_follow_up_chips_block(
                    accumulated_text, executor.fetched_summaries
                )
                if not chips_block:
                    return []
                follow_up_chips_block_emitted = True
                return [
                    f"data: {json.dumps(e)}\n\n"
                    for e in block_to_sse_events(chips_block)
                ]

            async for event in claude_service.stream_insight(
                user_message=request.message,
                system_prompt=system_prompt,
                tools=tools,
                tool_executor=executor.execute,
                conversation_history=conversation_history,
                endpoint="/analyst/chat/stream",
                user_id=_user_id,
                organization_id=_org_id,
                conversation_id=request.conversation_id,
                request_type="analyst_agentic_stream",
                org_timezone=_org_timezone,
            ):
                if isinstance(event, dict):
                    # Tool execution event from ClaudeService
                    tool_name = event.get("tool", "unknown")
                    status = event.get("status", "executing")
                    parallel = event.get("parallel", False)
                    yield (
                        f"data: {json.dumps({'type': 'tool_call', 'tool': tool_name, 'status': status, 'parallel': parallel})}\n\n"
                    )

                    # After tool "done" events, send aggregated data_summary
                    if status == "done" and executor.fetched_summaries and not data_summary_sent:
                        summary = _build_data_summary(executor.fetched_summaries)
                        # Phase 2: forward classified intent on the data_summary
                        # event. Frontend ignores unknown keys, so this is a
                        # backwards-compatible additive change.
                        if classified_intent is not None:
                            summary["intent"] = classified_intent
                        yield (
                            f"data: {json.dumps({'type': 'data_summary', 'data': summary})}\n\n"
                        )
                        data_summary_sent = True

                    # On tool 'done' we ONLY emit the time-window pill —
                    # all block emission (KPI, tables, takeaways, etc.)
                    # is buffered until the first text chunk lands so the
                    # response builds top-down from the conversational
                    # opener rather than back-filling around mid-stream
                    # KPI blocks.
                    if status == "done":
                        for line in _emit_time_window_if_ready():
                            yield line

                elif isinstance(event, str) and event:
                    # Accumulate the unfiltered text first so the
                    # release function can see Claude's
                    # `<conversational_frame>` tag (which Claude emits
                    # before any prose) when it parses below.
                    accumulated_text += event

                    # Send data_summary header event before first content chunk
                    if executor.fetched_summaries and not data_summary_sent:
                        summary = _build_data_summary(executor.fetched_summaries)
                        # Phase 2: forward classified intent on the data_summary
                        # event (additive — legacy clients ignore unknown keys).
                        if classified_intent is not None:
                            summary["intent"] = classified_intent
                        yield (
                            f"data: {json.dumps({'type': 'data_summary', 'data': summary})}\n\n"
                        )
                        data_summary_sent = True

                    # Release the full block payload in priority order on
                    # the first content chunk (and only once). After
                    # that, _release_buffered_blocks is a no-op so
                    # subsequent text chunks just stream.
                    for line in _emit_time_window_if_ready():
                        yield line
                    async for line in _release_buffered_blocks():
                        yield line

                    # Phase 5 Track C1 — run a streaming filter that
                    # withholds any partial `<follow_up_chips>` or
                    # `<conversational_frame>` tag fragments so the raw
                    # tags never reach the UI.
                    visible = _filter_chips_tag_streaming(event)
                    if visible:
                        yield f"data: {json.dumps({'type': 'content', 'text': visible})}\n\n"

            # End-of-stream defensive flush. If for some reason no text
            # ever arrived (rare — model returned only tool calls), the
            # release didn't fire mid-stream; do it now so the blocks
            # still surface in the bubble.
            for line in _emit_time_window_if_ready():
                yield line
            async for line in _release_buffered_blocks():
                yield line

            # Phase 5 Track C1 — drain any held-back chip-filter buffer
            # before declaring done, then emit the structured chips block.
            final_visible = _final_flush_filter()
            if final_visible:
                yield f"data: {json.dumps({'type': 'content', 'text': final_visible})}\n\n"
            for line in _emit_outro_if_ready():
                yield line
            for line in _emit_follow_up_chips_block_if_ready():
                yield line

            # Signal to the frontend that all block + text + chip payloads
            # have been emitted and it can begin the deliberate-reveal
            # animation. Up to this point the frontend has been buffering
            # blocks in memory rather than pushing them into the visible
            # message bubble. The `response_complete` event flips that
            # buffer into "play it" mode. Distinct from `done`, which is
            # the legacy stream-end marker still emitted last for the
            # client to release isStreaming state.
            yield f"data: {json.dumps({'type': 'response_complete'})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

        except CircuitBreakerOpen:
            logger.warning("Circuit breaker open for analyst chat stream")
            yield (
                f"data: {json.dumps({'type': 'error', 'message': 'The AI service is temporarily unavailable. Please try again in a moment.'})}\n\n"
            )
        except Exception as e:
            logger.error(f"Error in analyst chat stream: {e}")
            yield (
                f"data: {json.dumps({'type': 'error', 'message': 'Stream failed. Please try again.'})}\n\n"
            )
        finally:
            _reset_bench(_bench_token)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _build_data_summary(fetched_summaries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build an aggregated data_summary from tool execution results."""
    platforms = set()
    date_ranges = []
    summaries = {}

    for s in fetched_summaries:
        platform = s.get("platform", s.get("tool", "unknown"))
        platforms.add(platform)
        if "date_range" in s:
            date_ranges.append(s["date_range"])
        if "summary" in s:
            summaries[platform] = s["summary"]

    return {
        "platforms_queried": list(platforms),
        "date_ranges": date_ranges,
        "platform_summaries": summaries,
        "tools_executed": [s.get("tool", "unknown") for s in fetched_summaries],
    }


# ---------------------------------------------------------------------------
# Phase 7 Track A3 — Recurring-prompt detection
# ---------------------------------------------------------------------------

class RecurringPrompt(BaseModel):
    """A user prompt the system has detected as recurring — a candidate
    for being saved as a template. The frontend surfaces one of these at
    a time as a dismissible banner; clicking through pre-fills the
    SaveAsTemplateModal with `representative_text`."""
    representative_text: str = Field(
        ..., description="The longest / most-recent variant of the cluster, used as the seed."
    )
    occurrence_count: int = Field(..., description="How many similar prompts were detected.")
    last_asked: str = Field(..., description="ISO timestamp of the most recent variant.")
    cluster_signature: str = Field(
        ...,
        description=(
            "A stable hash of the lowercased representative text. The frontend "
            "stashes dismissed signatures in sessionStorage so we don't keep "
            "re-suggesting the same template after the user says no."
        ),
    )


@router.get("/recurring-prompts", response_model=List[RecurringPrompt])
def get_recurring_prompts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    min_occurrences: int = 3,
    lookback_days: int = 30,
    similarity_threshold: float = 0.45,
    limit: int = 5,
) -> List[RecurringPrompt]:
    """Detect user prompts asked repeatedly in the trailing window that
    don't already have a template covering them.

    Approach (intentionally simple — not embedding-based):
      1. Pull the user's first user-role messages from each conversation
         in the lookback window (the "seed" question). Most conversations
         are anchored on a single intent; the seed captures it.
      2. Group by trigram similarity (pg_trgm) over the lowercased text.
         Anything >= `similarity_threshold` joins the cluster.
      3. Filter to clusters with `occurrence_count >= min_occurrences`.
      4. Drop clusters whose representative text is highly similar
         (>= 0.55) to an existing template's seed_message — the user has
         already templated that question.
      5. Return up to `limit` clusters, ordered by occurrence_count desc.

    Returns an empty list when no clusters meet the threshold (no error).
    The frontend treats an empty response as "no suggestion right now".
    """
    org_id = ctx.org_id
    user_id = current_user.id

    # 1+2+3: pull seed prompts and cluster via pg_trgm GROUP BY on
    # similarity. We do the clustering in two passes for clarity: first
    # fetch all seeds, then bucket them in Python. Postgres trigram
    # clustering with GROUP BY is hard to express SQL-side cleanly.
    seed_rows = db.execute(
        text(
            """
            SELECT DISTINCT ON (c.id) c.id AS conv_id, m.content, m.created_at
              FROM conversations c
              JOIN messages m ON m.conversation_id = c.id
             WHERE c.user_id = :user_id
               AND c.organization_id = :org_id
               AND m.role = 'user'
               AND m.created_at >= NOW() - (:lookback_days || ' days')::interval
               AND length(m.content) >= 12
             ORDER BY c.id, m.created_at ASC
            """
        ),
        {"user_id": user_id, "org_id": org_id, "lookback_days": lookback_days},
    ).fetchall()

    if len(seed_rows) < min_occurrences:
        return []

    # In-Python clustering: greedy, single-pass. For each seed, attach to
    # the first existing cluster whose representative is similar enough.
    # Otherwise start a new cluster. O(N * K) where K is cluster count,
    # which is fine for typical N <= ~200 seeds in a 30d window.
    import hashlib

    clusters: list[dict] = []  # each: {rep, members:[(content, ts)], max_ts}

    def _similar(a: str, b: str) -> float:
        """Postgres trigram similarity via a one-shot SELECT. Kept inline
        because we don't want a roundtrip per pair if N is large — but
        with N <= ~200 the call cost is dominated by network anyway."""
        try:
            row = db.execute(
                text("SELECT similarity(:a, :b) AS s"),
                {"a": a.lower(), "b": b.lower()},
            ).fetchone()
            return float(row.s) if row else 0.0
        except Exception:  # pragma: no cover
            return 0.0

    for row in seed_rows:
        content = (row.content or "").strip()
        if not content:
            continue
        attached = False
        for cl in clusters:
            if _similar(content, cl["rep"]) >= similarity_threshold:
                cl["members"].append((content, row.created_at))
                if row.created_at > cl["max_ts"]:
                    cl["max_ts"] = row.created_at
                    # Prefer the most recent variant as the rep — it
                    # usually has the freshest date-range phrasing.
                    cl["rep"] = content
                attached = True
                break
        if not attached:
            clusters.append({
                "rep": content,
                "members": [(content, row.created_at)],
                "max_ts": row.created_at,
            })

    # 4: drop clusters already covered by an existing template. We do a
    # single SQL fetch of the user's template seeds and similarity-test
    # each cluster rep against them.
    template_seeds = db.execute(
        text(
            """
            SELECT seed_message FROM templates
             WHERE owner_user_id = :user_id
               AND organization_id = :org_id
               AND archived_at IS NULL
            """
        ),
        {"user_id": user_id, "org_id": org_id},
    ).fetchall()
    existing_seeds = [(r.seed_message or "") for r in template_seeds]

    def _already_templated(rep: str) -> bool:
        for s in existing_seeds:
            if _similar(rep, s) >= 0.55:
                return True
        return False

    surviving = [
        cl for cl in clusters
        if len(cl["members"]) >= min_occurrences and not _already_templated(cl["rep"])
    ]
    surviving.sort(key=lambda cl: len(cl["members"]), reverse=True)

    out: List[RecurringPrompt] = []
    for cl in surviving[:limit]:
        sig = hashlib.sha256(cl["rep"].lower().encode("utf-8")).hexdigest()[:16]
        out.append(
            RecurringPrompt(
                representative_text=cl["rep"],
                occurrence_count=len(cl["members"]),
                last_asked=cl["max_ts"].isoformat(),
                cluster_signature=sig,
            )
        )
    return out
