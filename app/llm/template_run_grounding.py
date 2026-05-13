"""
Template-run grounding — Phase 7 Track A1.

When the user clicks a "your scheduled report ran" notification (or arrives
at the analyst with `?context_template_run_id=N` from the run-detail page or
the recent-runs sidebar), the frontend posts a follow-up request with
`context_template_run_id` set. This module composes the prompt addendum that
tells Clarion: *"the user is following up on the report you ran at <time>;
here are the structured findings you produced; help them dig in."*

Mirrors the shape of `_build_anomaly_grounding_section` (Phase 6 Track A) and
`_build_data_pointer_section` (Phase 5 Track A). The orchestrator
`_assemble_system_prompt` splices our output in next to those.

Read-only: this module never mutates the run row.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session


# Cap how much block JSON we paste into the system prompt. A scheduled run
# can in theory emit dozens of large tables; we don't want the system prompt
# to balloon past the cache window. 8 KB is generous — well above what a
# weekly recap typically produces, well below the prompt cache threshold.
_MAX_BLOCKS_BYTES = 8 * 1024


def _build_template_run_grounding_section(
    db: Session,
    org_id: Optional[str],
    template_run_id: Optional[int],
) -> str:
    """Compose the GROUNDING ARTIFACT (TEMPLATE RUN) prompt addendum.

    Returns an empty string when:
      - template_run_id is None (silent no-op)
      - the run doesn't exist or is in a different org
      - the run hasn't completed (status is not 'succeeded' or 'empty')

    Never raises — composition failures fall back to no-grounding so the
    chat surface keeps working.
    """
    if template_run_id is None:
        return ""

    try:
        params: dict[str, Any] = {"rid": template_run_id}
        if org_id:
            sql = text(
                """
                SELECT
                    tr.id              AS run_id,
                    tr.seed_question   AS seed_question,
                    tr.result_blocks   AS result_blocks,
                    tr.result_text     AS result_text,
                    tr.status          AS status,
                    tr.scheduled_at    AS scheduled_at,
                    tr.finished_at     AS finished_at,
                    t.name             AS template_name,
                    t.description      AS template_description
                  FROM template_runs tr
                  JOIN templates t ON t.id = tr.template_id
                 WHERE tr.id = :rid
                   AND tr.organization_id = :org_id
                """
            )
            params["org_id"] = org_id
        else:
            sql = text(
                """
                SELECT
                    tr.id              AS run_id,
                    tr.seed_question   AS seed_question,
                    tr.result_blocks   AS result_blocks,
                    tr.result_text     AS result_text,
                    tr.status          AS status,
                    tr.scheduled_at    AS scheduled_at,
                    tr.finished_at     AS finished_at,
                    t.name             AS template_name,
                    t.description      AS template_description
                  FROM template_runs tr
                  JOIN templates t ON t.id = tr.template_id
                 WHERE tr.id = :rid
                """
            )
        row = db.execute(sql, params).first()
    except Exception as e:  # pragma: no cover — never block analyst on grounding lookup
        logger.warning(f"template-run grounding lookup failed for run {template_run_id}: {e!r}")
        return ""

    if row is None:
        return ""

    # Only ground on completed runs — a queued/running/failed run has no
    # findings to discuss. Empty runs (status='empty') are still groundable
    # because "no signal in this window" is itself a finding.
    if row.status not in ("succeeded", "empty"):
        return ""

    return _render(
        template_name=row.template_name or "Saved analysis",
        template_description=row.template_description or "",
        seed_question=row.seed_question or "",
        result_text=row.result_text or "",
        result_blocks=row.result_blocks,
        status=row.status,
        scheduled_at=row.scheduled_at,
        finished_at=row.finished_at,
    )


def _render(
    template_name: str,
    template_description: str,
    seed_question: str,
    result_text: str,
    result_blocks: Any,
    status: str,
    scheduled_at: Any,
    finished_at: Any,
) -> str:
    """Render the prompt section. Pure function — easy to unit-test."""
    scheduled_str = _fmt_timestamp(scheduled_at)
    finished_str = _fmt_timestamp(finished_at)

    blocks_summary = _summarize_blocks(result_blocks)

    if status == "empty":
        intro = (
            "The user is following up on a scheduled report that ran but found "
            "no signal in the window. Help them broaden the question, pick a "
            "different window, or investigate why their data was sparse."
        )
    else:
        intro = (
            "The user is following up on a scheduled report you produced. The "
            "structured findings are below. Help them dig deeper into any "
            "specific block, drill into entities, or extend the analysis to a "
            "related metric. Do NOT re-run the same analysis from scratch — "
            "ground your follow-up in the findings already produced."
        )

    lines = [
        "",
        "## GROUNDING ARTIFACT (TEMPLATE RUN)",
        "",
        intro,
        "",
        f"**Template:** {template_name}",
    ]
    if template_description:
        lines.append(f"**Description:** {template_description}")
    lines.extend([
        f"**Original question (with parameters resolved):** {seed_question}",
        f"**Ran at:** {scheduled_str} → finished {finished_str}",
        f"**Status:** {status}",
        "",
        "### What the report produced",
    ])

    if result_text:
        # Cap result_text to a reasonable size — the blocks carry the structure;
        # the prose is supplementary. 2000 chars covers a generous summary.
        snippet = result_text if len(result_text) <= 2000 else result_text[:2000] + " …"
        lines.append(snippet)
        lines.append("")

    if blocks_summary:
        lines.append("### Structured blocks")
        lines.append(blocks_summary)
        lines.append("")

    lines.extend([
        "### How to respond",
        "- Reference specific findings by name when answering follow-ups.",
        "- If the user wants a deeper drill on a specific entity or metric, "
        "use tools — but anchor on the entity already named in the report.",
        "- If the user wants the same analysis on a different window, that's a "
        "fresh run; suggest they re-run the template with a custom window.",
        "",
    ])

    return "\n".join(lines)


def _summarize_blocks(result_blocks: Any) -> str:
    """Summarize a list of structured blocks into a model-readable digest.

    The full block payloads can be large; we want the model to understand the
    SHAPE of the report (which blocks, what each one was about) without dumping
    every numeric cell. Truncates to `_MAX_BLOCKS_BYTES` if necessary.
    """
    if not result_blocks:
        return "_(no structured blocks emitted)_"

    blocks: list[dict[str, Any]]
    if isinstance(result_blocks, str):
        try:
            blocks = json.loads(result_blocks)
        except (ValueError, TypeError):
            return "_(blocks could not be parsed)_"
    elif isinstance(result_blocks, list):
        blocks = result_blocks
    else:
        return "_(blocks in an unexpected shape)_"

    if not blocks:
        return "_(no structured blocks emitted)_"

    summary_lines = []
    for i, blk in enumerate(blocks, start=1):
        if not isinstance(blk, dict):
            continue
        kind = blk.get("block_type") or blk.get("type") or "unknown"
        title = blk.get("title") or blk.get("headline") or blk.get("name") or ""
        if title:
            summary_lines.append(f"{i}. **{kind}** — {title}")
        else:
            summary_lines.append(f"{i}. **{kind}**")

    summary = "\n".join(summary_lines)

    # Append a length-capped JSON dump so the model has the full block data
    # to drill into if needed, but never blows the prompt cache.
    try:
        full_json = json.dumps(blocks, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return summary

    if len(full_json.encode("utf-8")) <= _MAX_BLOCKS_BYTES:
        return summary + "\n\nFull block payload (JSON):\n```json\n" + full_json + "\n```"

    return summary + "\n\n_(full block payload omitted — too large to inline; reference blocks by index when asking the user)_"


def _fmt_timestamp(value: Any) -> str:
    """Render a timestamp as an ISO 8601 string, or em-dash if missing."""
    if value is None:
        return "—"
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)
