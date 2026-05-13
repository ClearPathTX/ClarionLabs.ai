"""
Change-window grounding — Phase 7 Track A1.

When the user fires the "What changed" view (either the sidebar "since last
login" CTA or the dashboard custom date-range picker), the frontend posts a
chat request with `change_window_start` + `change_window_end` set. This
module composes the prompt addendum that tells Clarion to compute deltas
across all the user's primary metrics between those two windows and emit
`comparison_summary` + `trend_summary` blocks.

**This is a pure prompt addendum.** No DB lookup. No new BlockType.
The "What changed" view rides Phase 5's Compare-to substrate at the
*response* level rather than the per-tile level.

Mirrors the shape of the other grounding modules in `app/llm/`. The
orchestrator `_assemble_system_prompt` splices our output in next to those.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


# Threshold below which the model is told to omit a metric from the report.
# 10% movement is generally too small to act on; surfacing every tiny wobble
# would clutter the response. The threshold is in the prompt — the model
# decides per-metric.
_DELTA_THRESHOLD_PCT = 10.0


def _build_change_window_grounding_section(
    window_start: Optional[datetime],
    window_end: Optional[datetime],
) -> str:
    """Compose the WHAT-CHANGED ARTIFACT prompt addendum.

    Returns an empty string when:
      - either timestamp is None
      - end <= start (zero or negative window)
      - either timestamp is not a datetime

    Never raises — composition failures fall back to no-grounding so the
    chat surface keeps working with the user's free-form question.
    """
    if window_start is None or window_end is None:
        return ""
    if not isinstance(window_start, datetime) or not isinstance(window_end, datetime):
        return ""
    if window_end <= window_start:
        return ""

    return _render(window_start, window_end)


def _render(window_start: datetime, window_end: datetime) -> str:
    """Render the prompt section. Pure function — easy to unit-test."""
    span = window_end - window_start
    days = max(1, span.days)
    hours = round(span.total_seconds() / 3600.0)

    # Render in a friendly absolute form so the model never has to math timestamps.
    start_str = _fmt_iso(window_start)
    end_str = _fmt_iso(window_end)

    if days == 1 and hours <= 36:
        span_str = f"about {hours} hours"
    elif days < 7:
        span_str = f"{days} days"
    elif days < 60:
        weeks = round(days / 7.0, 1)
        span_str = f"{days} days (~{weeks} weeks)"
    else:
        months = round(days / 30.4, 1)
        span_str = f"{days} days (~{months} months)"

    lines = [
        "",
        "## WHAT-CHANGED ARTIFACT",
        "",
        "The user wants a paired-period delta analysis between two specific "
        "time points. Anchor the entire response on these two windows — do "
        "NOT free-style on a different range.",
        "",
        f"**Period A (the 'before' window):** ending {start_str}",
        f"**Period B (the 'after' window):** ending {end_str}",
        f"**Span between A and B:** {span_str}",
        "",
        "### Required behavior",
        "- Use existing tools to fetch the same primary metrics for BOTH "
        "windows: ad spend, sessions, conversions / leads, ROAS, pipeline "
        "value if a CRM is connected. Source whatever the user has access "
        "to; do not fabricate metrics from sources they're not connected to.",
        f"- For each metric whose change exceeds **{_DELTA_THRESHOLD_PCT:.0f}%** "
        "in either direction, emit a `comparison_summary` block with the "
        "before/after values, the absolute delta, and the percentage change. "
        "Skip metrics that moved less than the threshold — too much noise.",
        "- Emit ONE `trend_summary` block at the end summarizing the macro "
        "shift: \"spend held steady, conversion volume dropped, lead quality "
        "improved\" — that flavor.",
        "- If a metric source is unavailable for one window (e.g. the user "
        "didn't have Meta connected during Period A), omit that metric "
        "silently. Do not flag the gap as a finding.",
        "- Lead with the most material change. The user wants to know what "
        "matters first, not an exhaustive list.",
        "",
        "### Tone",
        "- This is an absence-aware catch-up surface — the user is often "
        "returning after time away. Keep findings concrete and skimmable.",
        "- If NOTHING moved meaningfully between the two windows, say so "
        "explicitly: \"Quiet window — nothing material moved.\" That's a "
        "useful finding too.",
        "",
    ]

    return "\n".join(lines)


def _fmt_iso(value: datetime) -> str:
    """Render a datetime as ISO 8601, ensuring tz-aware values are normalized.

    Naive datetimes are treated as UTC for display purposes — by the time the
    request reaches the analyst, the frontend has already passed ISO strings.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()
