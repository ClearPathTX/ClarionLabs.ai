"""Phase 7 Track A1 — template scheduler worker.

Two Celery tasks back the workflow-multiplier surface:

- ``tick_template_schedules`` — beat fires every minute. Selects rows in
  ``template_schedules`` where ``enabled=true AND next_run_at <= now()``,
  enqueues ``run_template`` per row, advances ``next_run_at`` for the next
  cron firing in the user's timezone. Quiet-hours suppression reuses the
  Phase 6 anomaly worker's ``_is_in_quiet_hours`` helper.

- ``run_template`` — per-row executor. Substitutes parameters into the
  template's seed message (whitelist substitution per D6), then drives the
  agentic Claude tool-use loop with the same tool set the analyst chat
  uses. Captures emitted blocks + final text into ``template_runs``,
  writes a ``Notification`` row with ``notification_type='template_run_complete'``.

The worker never opens a streaming HTTP response — it runs the same
``ClaudeService.stream_insight`` machinery synchronously inside the Celery
task and collects the yielded chunks.

Reuses without modification:
- ``app.workers.anomaly_detection_tasks._is_in_quiet_hours`` for TZ math
- ``app.llm.llm_service.ClaudeService`` for the Anthropic call
- ``app.llm.analyst_tools.AnalystToolExecutor`` and ``get_analyst_tool_definitions``
- ``app.llm.block_adapters.executor_to_blocks`` for capturing structured blocks
"""
from __future__ import annotations

import asyncio
import json
import re
from calendar import monthrange
from datetime import date, datetime, time as time_cls, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_unscoped_session
from app.workers.celery_app import celery_app
from app.workers.anomaly_detection_tasks import _is_in_quiet_hours


# ---------------------------------------------------------------------------
# Tunables / constants
# ---------------------------------------------------------------------------

_DEFAULT_USER_TZ = "America/New_York"

# How many schedule rows we process per tick. The tick fires every minute,
# so a backlog of 500 rows clears in 8 minutes even if every single one is
# due at the same instant. Production cap; raise if a customer schedules
# extreme volumes.
_TICK_BATCH_SIZE = 500

# Safety cap on tool-use rounds inside a single template run. Mirrors the
# default in `ClaudeService.stream_insight`.
_MAX_TOOL_ROUNDS = 5


# ---------------------------------------------------------------------------
# Top-level Celery tasks
# ---------------------------------------------------------------------------

@celery_app.task(
    name="app.workers.template_scheduler_tasks.tick_template_schedules",
    bind=True,
    max_retries=2,
    soft_time_limit=50,  # tick fires every minute; never let one tick run > tick interval
)
def tick_template_schedules(self) -> dict[str, Any]:
    """Every-minute beat task. Enqueues per-row ``run_template`` for due rows."""
    started = datetime.now(timezone.utc)
    summary = {"due_rows": 0, "enqueued": 0, "skipped_quiet": 0, "errors": 0}

    db = get_unscoped_session()
    try:
        # SKIP LOCKED keeps two concurrent ticks (e.g. during a rolling deploy)
        # from double-enqueuing the same schedule.
        due = db.execute(
            text(
                """
                SELECT
                    s.id, s.organization_id, s.template_id, s.owner_user_id,
                    s.cadence, s.at_local_time, s.weekday, s.day_of_month,
                    s.cron_expr, s.next_run_at,
                    COALESCE(u.timezone, :default_tz) AS timezone,
                    p.quiet_hours
                  FROM template_schedules s
                  JOIN users u ON u.id = s.owner_user_id
             LEFT JOIN user_preferences p ON p.user_id = s.owner_user_id
                 WHERE s.enabled = true
                   AND s.next_run_at <= now()
                 ORDER BY s.next_run_at
                 LIMIT :batch
                FOR UPDATE OF s SKIP LOCKED
                """
            ),
            {"default_tz": _DEFAULT_USER_TZ, "batch": _TICK_BATCH_SIZE},
        ).fetchall()
        summary["due_rows"] = len(due)

        for row in due:
            try:
                advanced = _process_due_schedule(db, row)
                if advanced == "enqueued":
                    summary["enqueued"] += 1
                elif advanced == "skipped_quiet":
                    summary["skipped_quiet"] += 1
            except Exception as e:  # pragma: no cover — never let one bad row break the batch
                summary["errors"] += 1
                logger.warning(
                    f"template scheduler tick failed for schedule={row.id}: {e!r}"
                )

        db.commit()
    finally:
        db.close()

    elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
    logger.info(f"template scheduler tick complete in {elapsed_ms}ms | {summary}")
    return summary


@celery_app.task(
    name="app.workers.template_scheduler_tasks.run_template",
    bind=True,
    max_retries=0,  # failures are recorded as template_runs.status='failed'; next firing retries
    soft_time_limit=600,
)
def run_template(
    self,
    template_id: int,
    owner_user_id: int,
    organization_id: str,
    scheduled_at_iso: str,
    schedule_id: Optional[int] = None,
    override_params: Optional[dict] = None,
) -> dict[str, Any]:
    """Per-row executor. Inserts a template_runs row, runs the analyst, persists."""
    db = get_unscoped_session()
    try:
        return asyncio.run(
            _run_template_async(
                db=db,
                template_id=template_id,
                owner_user_id=owner_user_id,
                organization_id=organization_id,
                scheduled_at=datetime.fromisoformat(scheduled_at_iso),
                schedule_id=schedule_id,
                override_params=override_params or {},
            )
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Tick — per-row processing
# ---------------------------------------------------------------------------

def _process_due_schedule(db: Session, row: Any) -> str:
    """Decide whether to enqueue, advance ``next_run_at``, persist."""
    tz_name = row.timezone or _DEFAULT_USER_TZ
    quiet_hours = row.quiet_hours

    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(_DEFAULT_USER_TZ)

    now_local = datetime.now(tz)
    if _is_in_quiet_hours(now_local, quiet_hours):
        # Defer past quiet-hours: advance to the next minute outside the window.
        # Worst case the next tick re-evaluates and enqueues then — cheap.
        new_next = _advance_past_quiet(now_local, quiet_hours, tz)
        db.execute(
            text(
                "UPDATE template_schedules "
                "   SET next_run_at = :next, updated_at = now() "
                " WHERE id = :id"
            ),
            {"next": new_next, "id": row.id},
        )
        return "skipped_quiet"

    # Enqueue the run. The tick is sync; the actual analyst invocation runs
    # in another worker via .apply_async so the tick stays under its 50s limit
    # even with hundreds of due rows.
    run_template.apply_async(
        kwargs={
            "template_id": row.template_id,
            "owner_user_id": row.owner_user_id,
            "organization_id": row.organization_id,
            "scheduled_at_iso": row.next_run_at.isoformat(),
            "schedule_id": row.id,
        }
    )

    # Advance next_run_at by computing the next firing per cadence.
    new_next = _compute_next_run_at(
        cadence=row.cadence,
        at_local_time=row.at_local_time,
        weekday=row.weekday,
        day_of_month=row.day_of_month,
        cron_expr=row.cron_expr,
        tz=tz,
        after=now_local + timedelta(minutes=1),
    )
    db.execute(
        text(
            "UPDATE template_schedules "
            "   SET last_run_at = now(), next_run_at = :next, updated_at = now() "
            " WHERE id = :id"
        ),
        {"next": new_next, "id": row.id},
    )
    return "enqueued"


def _advance_past_quiet(
    now_local: datetime,
    quiet_hours: Optional[dict],
    tz: ZoneInfo,
) -> datetime:
    """Walk forward minute-by-minute until we leave the quiet window.

    Bounded by 24h so a malformed quiet_hours can't loop forever. If we somehow
    don't escape in 24h, we punt forward 24h and let the next tick try again.
    """
    cur = now_local + timedelta(minutes=1)
    for _ in range(24 * 60):
        if not _is_in_quiet_hours(cur, quiet_hours):
            return cur.astimezone(timezone.utc)
        cur += timedelta(minutes=1)
    return (now_local + timedelta(hours=24)).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# next_run_at computation per cadence
# ---------------------------------------------------------------------------

def _compute_next_run_at(
    cadence: str,
    at_local_time: time_cls,
    weekday: Optional[int],
    day_of_month: Optional[int],
    cron_expr: Optional[str],
    tz: ZoneInfo,
    after: datetime,
) -> datetime:
    """Return the next firing in UTC.

    The `after` datetime is in the user's TZ — we compute the next moment
    *strictly after* it. Defaults handle the edge cases (29-31 day-of-month
    collapse to last-day-of-month per ISO Pendulum convention).
    """
    if cadence == "daily":
        candidate = after.replace(
            hour=at_local_time.hour,
            minute=at_local_time.minute,
            second=0,
            microsecond=0,
        )
        if candidate <= after:
            candidate = candidate + timedelta(days=1)
        return candidate.astimezone(timezone.utc)

    if cadence == "weekly":
        target_dow = weekday if weekday is not None else 0  # default Monday
        cur_dow = after.weekday()
        days_ahead = (target_dow - cur_dow) % 7
        candidate = after.replace(
            hour=at_local_time.hour,
            minute=at_local_time.minute,
            second=0,
            microsecond=0,
        ) + timedelta(days=days_ahead)
        if candidate <= after:
            candidate = candidate + timedelta(days=7)
        return candidate.astimezone(timezone.utc)

    if cadence == "monthly":
        target_dom = day_of_month if day_of_month is not None else 1
        # Try this month first; if the day has already passed, advance.
        candidate = _safe_replace_day(
            after.replace(
                hour=at_local_time.hour,
                minute=at_local_time.minute,
                second=0,
                microsecond=0,
            ),
            target_dom,
        )
        if candidate <= after:
            # Advance to next month, clamping to last-day.
            year = after.year + (1 if after.month == 12 else 0)
            month = 1 if after.month == 12 else after.month + 1
            last = monthrange(year, month)[1]
            day = min(target_dom, last)
            candidate = datetime(
                year, month, day,
                at_local_time.hour, at_local_time.minute, 0, 0, tzinfo=tz,
            )
        return candidate.astimezone(timezone.utc)

    if cadence == "custom":
        # `croniter` is the only path that needs the dependency. Imported
        # lazily so a missing dep only breaks custom-cadence schedules, not
        # the tick worker itself.
        try:
            from croniter import croniter
        except ImportError:  # pragma: no cover — packaging gap
            logger.error(
                "croniter not installed — custom-cadence schedule cannot advance. "
                "Falling back to +24h to avoid lockup."
            )
            return (after + timedelta(hours=24)).astimezone(timezone.utc)

        if not cron_expr:
            # Defensive: schedule shouldn't have made it past validation,
            # but if it did, defer 24h rather than crash.
            return (after + timedelta(hours=24)).astimezone(timezone.utc)

        nxt = croniter(cron_expr, after).get_next(datetime)
        # croniter returns a naive datetime in the same TZ as `after`.
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=tz)
        return nxt.astimezone(timezone.utc)

    # Unknown cadence — shouldn't happen because the route validates, but
    # we never want a bad row to lock up the tick.
    logger.warning(f"unknown cadence {cadence!r} — deferring 24h")
    return (after + timedelta(hours=24)).astimezone(timezone.utc)


def _safe_replace_day(dt: datetime, day: int) -> datetime:
    """Replace dt.day, clamping to the last day of the month."""
    last = monthrange(dt.year, dt.month)[1]
    return dt.replace(day=min(day, last))


# ---------------------------------------------------------------------------
# run_template — per-row analyst invocation
# ---------------------------------------------------------------------------

async def _run_template_async(
    db: Session,
    template_id: int,
    owner_user_id: int,
    organization_id: str,
    scheduled_at: datetime,
    schedule_id: Optional[int],
    override_params: dict,
) -> dict[str, Any]:
    """Substitute params, run the analyst, persist a template_runs row + notification."""
    # Pull template + user metadata for substitution.
    meta_row = db.execute(
        text(
            """
            SELECT
                t.id, t.name, t.description, t.seed_message,
                t.system_prompt_addendum, t.default_params, t.frozen_block_kinds,
                t.project_id,
                p.name AS project_name,
                u.first_name AS user_first_name
              FROM templates t
              JOIN users u ON u.id = t.owner_user_id
         LEFT JOIN projects p ON p.id = t.project_id
             WHERE t.id = :tid
               AND t.archived_at IS NULL
            """
        ),
        {"tid": template_id},
    ).first()

    if meta_row is None:
        logger.warning(f"run_template: template {template_id} not found / archived; skipping")
        return {"status": "skipped", "reason": "missing_template"}

    # Build the resolved seed_question with whitelist substitution.
    params = dict(meta_row.default_params or {})
    params.update(override_params or {})
    seed_question = _substitute_seed(
        seed_message=meta_row.seed_message,
        params=params,
        project_name=meta_row.project_name,
        user_first_name=meta_row.user_first_name,
    )

    # Insert the run row in 'running' state so the UI can render a placeholder.
    started_at = datetime.now(timezone.utc)
    run_id = db.execute(
        text(
            """
            INSERT INTO template_runs
                (organization_id, template_id, owner_user_id, schedule_id,
                 scheduled_at, started_at, seed_question, status)
            VALUES
                (:org, :tid, :uid, :sid, :scheduled, :started, :seed, 'running')
            RETURNING id
            """
        ),
        {
            "org": organization_id,
            "tid": template_id,
            "uid": owner_user_id,
            "sid": schedule_id,
            "scheduled": scheduled_at,
            "started": started_at,
            "seed": seed_question,
        },
    ).scalar()
    db.commit()

    # Drive the analyst end-to-end. Failures persist as status='failed'.
    try:
        result_text, result_blocks, tool_call_log = await _drive_analyst(
            db=db,
            organization_id=organization_id,
            owner_user_id=owner_user_id,
            seed_question=seed_question,
            system_prompt_addendum=meta_row.system_prompt_addendum,
            frozen_block_kinds=meta_row.frozen_block_kinds,
        )

        # Empty when Claude produced no prose AND no blocks (tool failure cascade,
        # or the analyst legitimately had nothing to say).
        status = "succeeded" if (result_text or result_blocks) else "empty"

        db.execute(
            text(
                """
                UPDATE template_runs
                   SET result_text = :rt,
                       result_blocks = CAST(:rb AS jsonb),
                       tool_call_log = CAST(:tl AS jsonb),
                       finished_at = now(),
                       status = :st,
                       updated_at = now()
                 WHERE id = :rid
                """
            ),
            {
                "rt": result_text or None,
                "rb": json.dumps(result_blocks) if result_blocks else None,
                "tl": json.dumps(tool_call_log) if tool_call_log else None,
                "st": status,
                "rid": run_id,
            },
        )
        # Update the schedule's last_run_status so the editor UI can show
        # the most recent outcome at a glance.
        if schedule_id is not None:
            db.execute(
                text(
                    "UPDATE template_schedules SET last_run_status = :st, updated_at = now() WHERE id = :sid"
                ),
                {"st": status, "sid": schedule_id},
            )

        # Notification surfaces the result in-app. Severity 'info' on success;
        # 'warning' on empty (the user might want to broaden the question).
        severity = "warning" if status == "empty" else "info"
        title = (
            f"\"{meta_row.name}\" ran but found no signal"
            if status == "empty"
            else f"\"{meta_row.name}\" is ready"
        )
        message = (
            "The scheduled report ran successfully but no key metrics moved. "
            "Open it to broaden the question or pick a different window."
            if status == "empty"
            else "Your scheduled analysis is in. Open it to review the findings or ask follow-ups."
        )
        _insert_notification(
            db=db,
            organization_id=organization_id,
            user_id=owner_user_id,
            title=title,
            message=message,
            severity=severity,
            template_run_id=run_id,
            template_id=template_id,
            template_name=meta_row.name,
            status=status,
            scheduled_at=scheduled_at,
        )
        db.commit()
        logger.info(
            f"run_template id={run_id} template={template_id} status={status} "
            f"blocks={len(result_blocks) if result_blocks else 0}"
        )
        return {"run_id": run_id, "status": status}

    except Exception as e:
        logger.exception(f"run_template id={run_id} template={template_id} crashed: {e!r}")
        db.execute(
            text(
                """
                UPDATE template_runs
                   SET error_message = :err,
                       finished_at = now(),
                       status = 'failed',
                       updated_at = now()
                 WHERE id = :rid
                """
            ),
            {"err": str(e)[:2000], "rid": run_id},
        )
        if schedule_id is not None:
            db.execute(
                text(
                    "UPDATE template_schedules SET last_run_status = 'failed', updated_at = now() WHERE id = :sid"
                ),
                {"sid": schedule_id},
            )
        _insert_notification(
            db=db,
            organization_id=organization_id,
            user_id=owner_user_id,
            title=f"\"{meta_row.name}\" failed to run",
            message=(
                f"The scheduled analysis encountered an error. "
                f"It will retry on its next firing. ({str(e)[:200]})"
            ),
            severity="warning",
            template_run_id=run_id,
            template_id=template_id,
            template_name=meta_row.name,
            status="failed",
            scheduled_at=scheduled_at,
        )
        db.commit()
        return {"run_id": run_id, "status": "failed", "error": str(e)[:500]}


# ---------------------------------------------------------------------------
# Driving the analyst
# ---------------------------------------------------------------------------

async def _drive_analyst(
    db: Session,
    organization_id: str,
    owner_user_id: int,
    seed_question: str,
    system_prompt_addendum: Optional[str],
    frozen_block_kinds: Optional[list],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Run a single Claude turn with tools enabled. Return (text, blocks, tool_log)."""
    # Imports kept local — startup time of the worker stays fast even when
    # this code path is rarely hit (only fires on scheduled / run-now).
    from app.llm.analyst_tools import AnalystToolExecutor, get_analyst_tool_definitions
    from app.llm.block_adapters import (
        adapt_tool_output,
        build_data_summary_block,
        synthesize_headline,
    )
    from app.llm.llm_service import ClaudeService
    from app.llm.prompts import AGENTIC_ANALYST_SYSTEM_PROMPT
    from app.models.sqlalchemy_models import User
    from app.routes.analyst_api import _get_accessible_meta_accounts

    # Load the user so the same accessibility helper the chat-stream uses
    # works without modification.
    user = db.query(User).filter(User.id == owner_user_id).first()
    if user is None:
        raise RuntimeError(f"owner user {owner_user_id} not found")

    accessible_meta = _get_accessible_meta_accounts(user, db)

    # `is_rep_admin` unlocks internal Power Dialer KPI tools for the
    # scheduled-template run. Capability-first (SaaS-org `dialer.kpi.view`)
    # with a Clarion-internal `User.role` fallback for legacy staff accounts.
    from app.core.security import user_has_capability
    _is_rep_admin = user_has_capability(user, "dialer.kpi.view", db) or (
        getattr(user, "user_type", "internal") == "internal"
        and getattr(user, "role", None) in ("admin", "rep_admin")
    )
    executor = AnalystToolExecutor(
        db=db,
        organization_id=organization_id,
        user_id=owner_user_id,
        accessible_meta_accounts=accessible_meta,
        user_type=getattr(user, "user_type", "saas") or "saas",
        is_rep_admin=_is_rep_admin,
        conversation_id=None,
    )
    tools = get_analyst_tool_definitions()
    claude_service = ClaudeService()

    system_prompt = AGENTIC_ANALYST_SYSTEM_PROMPT
    if system_prompt_addendum:
        system_prompt += f"\n\n## TEMPLATE INSTRUCTIONS\n{system_prompt_addendum}"
    if frozen_block_kinds:
        kinds = ", ".join(str(k) for k in frozen_block_kinds if isinstance(k, str))
        if kinds:
            system_prompt += (
                f"\n\n## REQUIRED OUTPUT BLOCKS\n"
                f"This is a saved template — your response should always emit these "
                f"block types when the data permits: {kinds}."
            )

    # Tool-execution callback: pass `executor.execute` directly the same
    # way `analyst_chat_stream` does. The earlier wrapper that called
    # `executor.execute_tool(tool_use_block)` was wrong on both the
    # method name AND the arg shape — `AnalystToolExecutor.execute`
    # takes a LIST of tool_use blocks (it parallelizes via asyncio.gather
    # when more than one tool is requested in a round) and there is no
    # `execute_tool` method. Caused every template run to fail with
    # AttributeError before any tool was invoked.

    accumulated_text_parts: list[str] = []
    tool_call_log: list[dict[str, Any]] = []

    async for event in claude_service.stream_insight(
        user_message=seed_question,
        system_prompt=system_prompt,
        conversation_history=[],
        tools=tools,
        tool_executor=executor.execute,
        max_tool_rounds=_MAX_TOOL_ROUNDS,
        endpoint="/template-scheduler/run-template",
        user_id=owner_user_id,
        organization_id=organization_id,
        request_type="template_run",
    ):
        if isinstance(event, dict):
            # Tool execution event — log for debugging, don't append to prose.
            tool_call_log.append(
                {
                    "type": event.get("type"),
                    "tool": event.get("tool") or event.get("tool_name"),
                    "status": event.get("status"),
                }
            )
        elif isinstance(event, str):
            accumulated_text_parts.append(event)

    result_text = "".join(accumulated_text_parts).strip()

    # Compose the structured-block list the same way the chat-stream does:
    # one headline (if there's something to say), per-tool adapter outputs,
    # and a data-summary block to anchor provenance. Each step is best-effort
    # — if any one of them throws we keep the others.
    result_blocks: list[dict[str, Any]] = []

    if executor.fetched_summaries:
        try:
            headline = synthesize_headline(executor.fetched_summaries, seed_question)
            if headline:
                result_blocks.append(_block_to_dict(headline))
        except Exception as e:  # pragma: no cover — best-effort
            logger.warning(f"synthesize_headline failed in template run: {e!r}")

    raw_outputs = getattr(executor, "raw_tool_outputs", None) or []
    for tool_output in raw_outputs:
        try:
            for block in adapt_tool_output(tool_output) or []:
                result_blocks.append(_block_to_dict(block))
        except Exception as e:  # pragma: no cover — per-tool failures don't kill the run
            logger.warning(
                f"adapt_tool_output failed for tool={tool_output.get('tool')!r}: {e!r}"
            )

    if executor.fetched_summaries:
        try:
            ds_block = build_data_summary_block(executor.fetched_summaries)
            if ds_block:
                result_blocks.append(_block_to_dict(ds_block))
        except Exception as e:  # pragma: no cover — best-effort
            logger.warning(f"build_data_summary_block failed in template run: {e!r}")

    return result_text, result_blocks, tool_call_log


def _block_to_dict(block: Any) -> dict[str, Any]:
    """Coerce a Pydantic block (or already-dict) into the JSONB-storable shape."""
    if isinstance(block, dict):
        return block
    # Pydantic v2 first, fall back to v1.
    if hasattr(block, "model_dump"):
        return block.model_dump(mode="json", exclude_none=True)
    if hasattr(block, "dict"):
        return block.dict(exclude_none=True)
    # Last resort — best-effort json round trip.
    return json.loads(json.dumps(block, default=str))


# ---------------------------------------------------------------------------
# Whitelist parameter substitution (D6)
# ---------------------------------------------------------------------------

_DATE_RANGE_PRESETS: dict[str, str] = {
    "last_7_days": "the last 7 days",
    "last_14_days": "the last 14 days",
    "last_30_days": "the last 30 days",
    "this_month": "this calendar month",
    "last_month": "last calendar month",
    "this_quarter": "this calendar quarter",
}

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def _substitute_seed(
    seed_message: str,
    params: dict[str, Any],
    project_name: Optional[str],
    user_first_name: Optional[str],
) -> str:
    """Apply the D6 whitelist substitution. Anything outside the whitelist is
    left literal — no Jinja, no eval, no surprises."""
    date_range_key = (params.get("date_range") or "last_7_days")
    date_range_str = _DATE_RANGE_PRESETS.get(date_range_key, date_range_key)

    # `previous_period` is one window-length earlier. We don't compute exact
    # dates server-side — the analyst's tools resolve "the prior period" from
    # context. Render a phrase that's unambiguous to the model.
    previous_period_str = f"the equivalent prior period before {date_range_str}"

    substitutions = {
        "date_range": date_range_str,
        "previous_period": previous_period_str,
        "project_name": project_name or "this project",
        "user_first_name": user_first_name or "there",
    }

    def _replace(match: re.Match) -> str:
        key = match.group(1)
        if key in substitutions:
            return substitutions[key]
        # Whitelist miss — leave the literal placeholder. Better visible than silent.
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, seed_message)


# ---------------------------------------------------------------------------
# Notification helper
# ---------------------------------------------------------------------------

def _insert_notification(
    db: Session,
    organization_id: str,
    user_id: int,
    title: str,
    message: str,
    severity: str,
    template_run_id: int,
    template_id: int,
    template_name: str,
    status: str,
    scheduled_at: datetime,
) -> None:
    """Write a Notification row pointing at the template_runs row.

    notification_type is 'template_run_complete' regardless of run status —
    the UI distinguishes succeeded / empty / failed via extra_data.status.
    No new Notification.notification_type schema constraint (the column is
    free-form String(50)).
    """
    extra = {
        "template_run_id": template_run_id,
        "template_id": template_id,
        "template_name": template_name,
        "status": status,
        "scheduled_at": scheduled_at.isoformat(),
    }
    db.execute(
        text(
            """
            INSERT INTO notifications
                (organization_id, user_id, title, message, notification_type,
                 severity, is_read, extra_data, created_at)
            VALUES
                (:org, :uid, :title, :message, 'template_run_complete',
                 :severity, false, CAST(:extra AS jsonb), now())
            """
        ),
        {
            "org": organization_id,
            "uid": user_id,
            "title": title[:255],
            "message": message,
            "severity": severity,
            "extra": json.dumps(extra),
        },
    )
