"""Phase 8 Track A1 — chart annotations grounding splice.

When the user asks a follow-up about a CPL spike on 5/16, the analyst's
system prompt should carry "user flagged: Phoenix Search budget paused 5/15"
so Clarion stops speculating about audience saturation and explains the
actual operational cause.

This module walks the most recent assistant message in the conversation,
finds blocks that carry a `date_range`, queries annotations whose window
overlaps any of those ranges (org-scoped), and composes a markdown section
spliced into `_assemble_system_prompt` after the Phase 7 change-window
splice.

Read-only: never mutates annotations. Silent no-op on any failure — the
chat surface keeps working without operational context if the lookup fails.

Mirrors the shape of the other grounding modules (anomaly_grounding,
template_run_grounding, change_window_grounding) for consistency.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session


# Cap how many annotations we paste into the system prompt. A noisy org could
# have hundreds across a wide window; we don't want to balloon the prompt.
# 20 is generous — well above what any real analytical conversation surfaces.
_MAX_ANNOTATIONS_INLINE = 20

# Cap on inline description characters so a single verbose annotation can't
# crowd out the others. Per-annotation limit, not total.
_MAX_DESCRIPTION_CHARS = 280


def _build_chart_annotations_section(
    db: Session,
    org_id: Optional[str],
    conversation_id: Optional[int],
) -> str:
    """Compose the OPERATIONAL CONTEXT (USER-FLAGGED EVENTS) prompt addendum.

    Returns "" when:
      - org_id is None (dev / unauthenticated path)
      - conversation_id is None (first turn — no prior chart to anchor on)
      - the most recent assistant message has no blocks with date_range
      - no annotations overlap the relevant windows
      - any DB error (silent fallback)
    """
    if org_id is None or conversation_id is None:
        return ""

    try:
        # Find the most recent assistant message with a non-empty data_summary
        # or a recommendations / blocks payload that carries date ranges. The
        # `data_summary` JSONB is the easiest source — Phase 1 wrote
        # `date_ranges` into it as a list of {start, end} dicts.
        row = db.execute(
            text(
                """
                SELECT id, data_summary, time_window
                  FROM messages
                 WHERE conversation_id = :cid
                   AND organization_id = :org_id
                   AND role = 'assistant'
                   AND (
                        (data_summary IS NOT NULL AND data_summary <> 'null'::jsonb)
                        OR time_window IS NOT NULL
                   )
                 ORDER BY id DESC
                 LIMIT 1
                """
            ),
            {"cid": conversation_id, "org_id": org_id},
        ).first()
    except Exception as e:  # pragma: no cover — never block chat on grounding
        logger.warning(
            f"chart-annotations grounding: message lookup failed "
            f"(conversation={conversation_id}): {e!r}"
        )
        return ""

    if row is None:
        return ""

    windows = _extract_windows(row.data_summary, row.time_window)
    if not windows:
        return ""

    # Compute the union: min(start), max(end) across all windows. This is
    # cheap and conservative — we'd rather pull a few extra annotations and
    # let the model decide which are relevant than miss a critical event.
    union_start = min(w[0] for w in windows)
    union_end = max(w[1] for w in windows)

    try:
        annotations = db.execute(
            text(
                """
                SELECT id, label, description, starts_at, ends_at,
                       platform, entity_type, entity_id, category,
                       author_user_id
                  FROM chart_annotations
                 WHERE organization_id = :org_id
                   AND deleted_at IS NULL
                   AND starts_at <= :window_end
                   AND COALESCE(ends_at, starts_at) >= :window_start
                 ORDER BY starts_at DESC
                 LIMIT :limit
                """
            ),
            {
                "org_id": org_id,
                "window_start": union_start,
                "window_end": union_end,
                "limit": _MAX_ANNOTATIONS_INLINE + 1,  # +1 so we know if we truncated
            },
        ).fetchall()
    except Exception as e:  # pragma: no cover
        logger.warning(
            f"chart-annotations grounding: annotation query failed "
            f"(conversation={conversation_id}): {e!r}"
        )
        return ""

    if not annotations:
        return ""

    truncated = len(annotations) > _MAX_ANNOTATIONS_INLINE
    if truncated:
        annotations = annotations[:_MAX_ANNOTATIONS_INLINE]

    return _render(annotations, truncated=truncated)


def _extract_windows(
    data_summary: Any,
    time_window: Any,
) -> list[tuple[datetime, datetime]]:
    """Pull (start, end) datetime pairs from a message's metadata.

    Sources, in priority order:
      1. ``data_summary['date_ranges']`` — list of {start, end} dicts
         written by Phase 1's tools.
      2. ``time_window`` — single {start, end} dict. Phase 1 Track C wrote
         this as a per-message echo of the resolved range.

    Returns an empty list when neither is present or parseable. ISO-8601
    strings are parsed; raw datetimes pass through; bad values are skipped.
    """
    windows: list[tuple[datetime, datetime]] = []

    # Source 1: data_summary.date_ranges
    if isinstance(data_summary, str):
        try:
            data_summary = json.loads(data_summary)
        except (ValueError, TypeError):
            data_summary = None
    if isinstance(data_summary, dict):
        ranges = data_summary.get("date_ranges")
        if isinstance(ranges, list):
            for entry in ranges:
                pair = _parse_range_entry(entry)
                if pair is not None:
                    windows.append(pair)

    # Source 2: time_window (single range)
    if isinstance(time_window, str):
        try:
            time_window = json.loads(time_window)
        except (ValueError, TypeError):
            time_window = None
    if isinstance(time_window, dict):
        pair = _parse_range_entry(time_window)
        if pair is not None:
            windows.append(pair)

    return windows


def _parse_range_entry(entry: Any) -> Optional[tuple[datetime, datetime]]:
    """Coerce a `{start, end}` (or `{from, to}`) dict into a datetime pair.

    Returns None on any failure — bad shape, missing keys, unparseable
    strings, or end <= start.
    """
    if not isinstance(entry, dict):
        return None
    start = entry.get("start") or entry.get("from")
    end = entry.get("end") or entry.get("to")
    if start is None or end is None:
        return None

    start_dt = _coerce_datetime(start)
    end_dt = _coerce_datetime(end)
    if start_dt is None or end_dt is None:
        return None
    if end_dt < start_dt:
        return None
    return (start_dt, end_dt)


def _coerce_datetime(value: Any) -> Optional[datetime]:
    """Accept ISO-8601 strings or datetime objects. Tz-naive becomes UTC."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    # Python's fromisoformat handles `2026-05-06T12:00:00+00:00` etc.
    # Date-only strings ("2026-05-06") need a time appended.
    if len(s) == 10 and s.count("-") == 2:
        s = s + "T00:00:00+00:00"
    # Trailing "Z" isn't accepted by fromisoformat in Python <3.11; rewrite.
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# Pretty labels for the prompt. These match the UI's displayed labels so the
# model and the user see the same thing.
_CATEGORY_LABEL: dict[str, str] = {
    "campaign_launch": "Campaign launch",
    "budget_change":   "Budget change",
    "pause":           "Pause",
    "site_event":      "Site event",
    "client_change":   "Client change",
    "other":           "Other",
}


def _render(annotations: Iterable[Any], truncated: bool = False) -> str:
    """Render the prompt section. Pure function — easy to unit-test.

    Each annotation row is expected to expose attributes:
      label, description, starts_at, ends_at, platform, entity_type,
      entity_id, category, author_user_id
    """
    lines: list[str] = [
        "",
        "## OPERATIONAL CONTEXT (USER-FLAGGED EVENTS)",
        "",
        "The user (or a teammate) has flagged the following events on the "
        "data this conversation discusses. When you explain trends or "
        "anomalies that overlap these windows, **ANCHOR your explanation in "
        "the relevant event(s)** rather than speculating about audience or "
        "creative drivers.",
        "",
    ]

    for ann in annotations:
        starts = _fmt_dt(ann.starts_at)
        if ann.ends_at is not None:
            window_str = f"{starts} → {_fmt_dt(ann.ends_at)}"
        else:
            window_str = starts
        category_label = _CATEGORY_LABEL.get(ann.category, ann.category or "Other")
        scope_bits: list[str] = []
        if ann.platform:
            scope_bits.append(f"platform={ann.platform}")
        if ann.entity_type and ann.entity_id:
            scope_bits.append(f"{ann.entity_type}={ann.entity_id}")
        scope_str = (" (" + ", ".join(scope_bits) + ")") if scope_bits else ""

        lines.append(f"- **[{category_label}]** {window_str}{scope_str} — {ann.label}")
        if ann.description:
            desc = (ann.description or "").strip()
            if len(desc) > _MAX_DESCRIPTION_CHARS:
                desc = desc[: _MAX_DESCRIPTION_CHARS - 1] + "…"
            lines.append(f"    {desc}")

    if truncated:
        lines.append("")
        lines.append(
            f"_(More than {_MAX_ANNOTATIONS_INLINE} annotations overlap this "
            "window — only the most recent are shown above. Mention the "
            "truncation if a missing event would obviously change your "
            "interpretation.)_"
        )
    lines.append("")

    return "\n".join(lines)


def _fmt_dt(value: Any) -> str:
    """Render a datetime as ISO 8601, or em-dash if unparseable."""
    if value is None:
        return "—"
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)
