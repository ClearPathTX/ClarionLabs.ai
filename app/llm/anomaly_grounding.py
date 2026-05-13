"""
Anomaly grounding — Phase 6 Track A.

When the user clicks an anomaly notification in the sidebar (or arrives at
the analyst with `?context_notification_id=N` from any other surface), the
frontend posts a follow-up request with `context_notification_id` set. This
module composes the prompt addendum that tells Clarion: "the user just
opened this specific anomaly — explain WHAT changed, WHY it might have, and
WHAT to investigate next."

Mirrors the shape of `_build_grounding_section()` (clarion_briefs /
synth_report_takeaways), `_build_project_memory_section()` (project rolling
summary), and `_build_data_pointer_section()` (Phase 5 numeric drill) in
`app/routes/analyst_api.py`. The orchestrator `_assemble_system_prompt()`
splices our output in next to those.

Read-only: this module never mutates the notification. The caller is
responsible for marking the notification `is_read=True` after the analyst
stream starts (see `analyst_api._mark_anomaly_notification_read`).
"""
from __future__ import annotations

from typing import Any, Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session


def _build_anomaly_grounding_section(
    db: Session,
    org_id: Optional[str],
    notification_id: Optional[int],
) -> str:
    """Compose the GROUNDING ARTIFACT (ANOMALY) prompt addendum.

    Returns an empty string when:
      - notification_id is None (silent no-op)
      - the notification doesn't exist or is in a different org
      - notification_type is not 'anomaly_detected'
      - extra_data is missing or malformed

    Never raises — composition failures fall back to no-grounding so the
    chat surface keeps working.
    """
    if notification_id is None:
        return ""

    try:
        params: dict[str, Any] = {"nid": notification_id}
        # Org isolation when we have a tenant context. RLS would normally
        # cover this but the analyst grounding helpers all double-check
        # explicitly because the worker writes through `get_unscoped_session`.
        if org_id:
            sql = text(
                """
                SELECT title, message, severity, extra_data, created_at
                  FROM notifications
                 WHERE id = :nid
                   AND organization_id = :org_id
                   AND notification_type = 'anomaly_detected'
                """
            )
            params["org_id"] = org_id
        else:
            sql = text(
                """
                SELECT title, message, severity, extra_data, created_at
                  FROM notifications
                 WHERE id = :nid
                   AND notification_type = 'anomaly_detected'
                """
            )
        row = db.execute(sql, params).first()
    except Exception as e:  # pragma: no cover — never block analyst on grounding lookup
        logger.warning(f"anomaly grounding lookup failed for notification {notification_id}: {e!r}")
        return ""

    if row is None:
        return ""

    title = row.title or ""
    message = row.message or ""
    severity = row.severity or "info"
    extra = row.extra_data or {}

    return _render(title, message, severity, extra)


def _render(title: str, message: str, severity: str, extra: dict[str, Any]) -> str:
    """Render the prompt section. Pure function — easy to unit-test."""
    platform = extra.get("platform", "unknown")
    metric_label = extra.get("metric_label") or extra.get("metric") or "metric"
    entity = extra.get("entity") or {}
    entity_name = entity.get("name") or entity.get("id") or "—"
    entity_type = entity.get("type") or "entity"

    current = _fmt(extra.get("current_value"))
    mean = _fmt(extra.get("baseline_mean"))
    stddev = _fmt(extra.get("baseline_stddev"))
    z = _fmt(extra.get("z_score"), digits=2)
    delta_pct = extra.get("delta_pct")
    delta_str = f"{delta_pct:+.1f}%" if isinstance(delta_pct, (int, float)) else "—"
    band_before = extra.get("band_before") or "—"
    band_after = extra.get("band_after") or "—"
    confidence = _fmt(extra.get("confidence"), digits=2)
    window = extra.get("window") or {}
    window_start = window.get("start", "—")
    window_end = window.get("end", "—")
    suggested = extra.get("suggested_investigation") or ""

    lines = [
        "",
        "## GROUNDING ARTIFACT (ANOMALY)",
        "",
        "The user just clicked this anomaly notification. Explain what changed, "
        "why it might have changed, and what to investigate next. Do not "
        "re-derive whether it's an anomaly — the detection has already fired.",
        "",
        f"**Headline:** {title}",
        f"**Severity:** {severity}",
        f"**Detector summary:** {message}",
        "",
        "### Detected change",
        f"- Platform: **{platform}**",
        f"- Metric: **{metric_label}** on {entity_type} **{entity_name}**",
        f"- Current value: **{current}** (vs 14-day baseline mean {mean}, σ {stddev})",
        f"- z-score: **{z}**, change: **{delta_str}**",
        f"- Band: **{band_before} → {band_after}** (worse direction)",
        f"- Confidence: **{confidence}**",
        f"- Detection window: {window_start} → {window_end}",
        "",
        "### How to respond",
        "- Anchor your answer on the SPECIFIC entity and metric above.",
        "- Use tools to pull the daily series (or hourly if available) for "
        "the detection window so you can show the trend, not just today.",
        "- If the metric has plausible drivers (frequency for CPM, audience "
        "fatigue for CTR, keyword bidding for search CPL), inspect them and "
        "name the largest contributor concretely.",
        "- Close with 2-3 concrete next actions the user can take. Do not "
        "include a verdict like \"this is fine\" — the detector decided it "
        "wasn't fine.",
    ]
    if suggested:
        lines.append("")
        lines.append(f"**Suggested investigation:** {suggested}")
    lines.append("")

    return "\n".join(lines)


def _fmt(value: Any, digits: int = 4) -> str:
    """Render a numeric `extra_data` value defensively. Returns the literal
    em-dash for non-finite or missing values so the prompt section never
    contains stray ``None`` text."""
    if value is None:
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    if v != v:  # NaN
        return "—"
    if abs(v) < 1e-4 and v != 0:
        return f"{v:.2e}"
    return f"{round(v, digits)}"
