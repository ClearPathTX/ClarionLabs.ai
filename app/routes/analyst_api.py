"""
AI Analyst v2 — Agentic endpoint using tool-use.

Claude decides when to fetch data via tools vs answering from knowledge.
This replaces the gate-based architecture where Python code routes all queries.

Data Isolation:
- Internal users: Full access to all accounts
- SaaS users: Only see data from their connected accounts
"""

import json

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
from app.models.sqlalchemy_models import User, OrganizationMetaAdsAccount
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.llm.llm_service import ClaudeService
from app.llm.analyst_tools import (
    get_analyst_tool_definitions,
    AnalystToolExecutor,
)
from app.llm.prompts import AGENTIC_ANALYST_SYSTEM_PROMPT, MODULE_CONTEXT_ADDENDA
from app.services.circuit_breaker import CircuitBreakerOpen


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


def _build_grounding_section(
    db: Session,
    org_id: Optional[str],
    brief_id: Optional[int],
    takeaway_id: Optional[int],
) -> str:
    """Compose a "GROUNDING ARTIFACT" addendum for the system prompt when
    the user reached the analyst by clicking a brief or takeaway. Returns
    an empty string if no ids are supplied or nothing is found.

    The fetched row is scoped to the caller's organization id — this
    function never returns content from another org even if a malicious
    client sends an id from outside their tenant. Errors are swallowed
    silently (we'd rather lose grounding than break the chat).
    """
    if not org_id or (brief_id is None and takeaway_id is None):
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

    if not sections:
        return ""

    return (
        "\n\n## GROUNDING ARTIFACT\n"
        "The user reached you by clicking on a Clarion artifact you produced earlier. "
        "Treat the content below as your own prior write-up. Build on it directly — "
        "expand, justify, or recommend next steps. Do NOT silently re-derive a different "
        "answer from raw data; if you discover the artifact was wrong, say so explicitly "
        "and explain what changed.\n\n"
        + "\n\n---\n\n".join(sections)
    )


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
    _is_rep_admin = current_user.role in ("admin", "rep_admin")

    # Get accessible Meta accounts for org-scoping
    accessible_meta = _get_accessible_meta_accounts(current_user, db)

    # Build conversation history
    conversation_history = None
    if request.conversation_history:
        conversation_history = [
            {"role": msg.get("role", "user"), "content": msg.get("content", "")}
            for msg in request.conversation_history
        ]

    # Initialize tool executor and Claude service
    executor = AnalystToolExecutor(
        db=db,
        organization_id=_org_id,
        user_id=_user_id,
        accessible_meta_accounts=accessible_meta,
        user_type=_user_type,
        is_rep_admin=_is_rep_admin,
    )
    tools = get_analyst_tool_definitions()
    claude_service = ClaudeService()

    # Compose system prompt with module context if provided
    system_prompt = AGENTIC_ANALYST_SYSTEM_PROMPT
    if request.module_context:
        addendum = MODULE_CONTEXT_ADDENDA.get(request.module_context.module, "")
        if addendum:
            system_prompt += f"\n\n## CURRENT USER CONTEXT\n{addendum}"
        if request.module_context.hints:
            system_prompt += "\nAdditional context: " + "; ".join(
                request.module_context.hints
            )

    # Optional grounding — when the user clicked a Clarion brief or takeaway
    # to reach the analyst, inject the original artifact into the system
    # prompt so Clarion expands on it rather than re-deriving. Silent no-op
    # when both ids are absent (preserves the legacy free-text seed flow).
    grounding = _build_grounding_section(
        db,
        _org_id,
        request.context_brief_id,
        request.context_takeaway_id,
    )
    if grounding:
        system_prompt += grounding

    async def event_stream():
        try:
            data_summary_sent = False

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
                        yield (
                            f"data: {json.dumps({'type': 'data_summary', 'data': summary})}\n\n"
                        )
                        data_summary_sent = True

                elif isinstance(event, str) and event:
                    # Send data_summary before first text chunk if not sent yet
                    if executor.fetched_summaries and not data_summary_sent:
                        summary = _build_data_summary(executor.fetched_summaries)
                        yield (
                            f"data: {json.dumps({'type': 'data_summary', 'data': summary})}\n\n"
                        )
                        data_summary_sent = True

                    # Text chunk from Claude
                    yield f"data: {json.dumps({'type': 'content', 'text': event})}\n\n"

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
