"""Anomaly signals — shared helper that summarizes recent anomaly_detected
notification rows as a text section for Clarion-driven summarizers.

Phase 6 originally surfaced anomalies as a separate sidebar inbox in the
analyst. With the fold-in (see docs/SESSION_NOTES_2026-05-11_analyst_v3.md),
the inbox is gone; anomaly evidence is woven into Pulse's daily briefs and
7d/30d takeaways instead.

This module owns:
  - `format_recent_anomalies(...)` — returns a `=== RECENT ANOMALIES ===`
    text section ready to append to the data_text blob a Pulse worker
    sends to Clarion, or returns None when no anomalies fired in the
    window. Callers should append unconditionally and let None mean
    "skip the section entirely".

The shape of each line is deliberately compact so it doesn't dominate the
prompt: one line per anomaly with metric, entity, direction, magnitude,
and confidence. Clarion is instructed (via the synth-takeaways prompt
addendum) to weave these in as evidence for the insights it would
already write, not as a separate section the user sees.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session


# Map `report_type` (as Pulse uses it) -> platform values used in the
# anomaly worker's `extra_data.platform` field. Multiple platforms can
# map to the same Pulse report_type if we later add more sources.
_REPORT_TYPE_PLATFORMS: dict[str, tuple[str, ...]] = {
    "google_ads": ("google_ads",),
    "meta_ads":   ("meta_ads",),
    "sf_leads":   ("salesforce_leads",),
    "sf_opps":    ("salesforce_opps",),
}


def format_recent_anomalies(
    db: Session,
    org_id: str,
    *,
    report_type: str,
    window_days: int,
    max_rows: int = 20,
) -> Optional[str]:
    """Return a text section describing anomalies fired for this org +
    report_type in the trailing `window_days`, or None when there are none.

    Args:
        db: scoped session (org RLS handled by caller, but the query
            also filters by org_id defensively).
        org_id: target organization.
        report_type: one of `google_ads`, `meta_ads`, `sf_leads`, `sf_opps`.
            Unknown values produce None.
        window_days: trailing window. 1 for daily briefs, 7 for the 7d
            takeaway, 30 for the 30d takeaway.
        max_rows: cap on the number of anomaly lines to emit. Keeps
            prompt size predictable for orgs with very noisy outlier
            patterns.

    Returns:
        A multi-line string starting with `=== RECENT ANOMALIES (LAST Nd) ===`
        and ending with a blank line, or None if no rows matched.
    """
    platforms = _REPORT_TYPE_PLATFORMS.get(report_type)
    if not platforms:
        return None

    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    # The anomaly worker writes `notification_type='anomaly_detected'` with
    # all the structured detail in `extra_data` JSONB. We pull the fields
    # we need directly via `->>` accessors and let Postgres do the typing.
    rows = db.execute(
        text(
            """
            SELECT
                title,
                severity,
                created_at,
                extra_data->>'platform'        AS platform,
                extra_data->>'metric'          AS metric,
                extra_data->'entity'->>'name'  AS entity_name,
                extra_data->'entity'->>'type'  AS entity_type,
                extra_data->>'current_value'   AS current_value,
                extra_data->>'baseline_mean'   AS baseline_mean,
                extra_data->>'delta_pct'       AS delta_pct,
                extra_data->>'z_score'         AS z_score,
                extra_data->>'band_before'     AS band_before,
                extra_data->>'band_after'      AS band_after,
                extra_data->>'confidence'      AS confidence
              FROM notifications
             WHERE organization_id = :org_id
               AND notification_type = 'anomaly_detected'
               AND created_at >= :cutoff
               AND extra_data->>'platform' = ANY(:platforms)
             ORDER BY created_at DESC
             LIMIT :max_rows
            """
        ),
        {
            "org_id": org_id,
            "cutoff": cutoff,
            "platforms": list(platforms),
            "max_rows": max_rows,
        },
    ).fetchall()

    if not rows:
        return None

    lines: list[str] = [f"=== RECENT ANOMALIES (LAST {window_days}D) ==="]
    for r in rows:
        entity = r.entity_name or "(unattributed)"
        metric = r.metric or "metric"
        band_shift = ""
        if r.band_before and r.band_after and r.band_before != r.band_after:
            band_shift = f" [{r.band_before} → {r.band_after}]"

        # Format the magnitude as `current vs baseline (Δpct, z=…)`. Each
        # field is pulled as text from JSONB so we cast defensively.
        magnitude = _format_magnitude(
            r.current_value, r.baseline_mean, r.delta_pct, r.z_score
        )
        when = r.created_at.strftime("%b %d") if r.created_at else "?"
        conf = _format_confidence(r.confidence)
        sev = (r.severity or "info").lower()

        lines.append(
            f"  [{when}] {entity} — {metric}: {magnitude}"
            f"{band_shift} (severity={sev}, {conf})"
        )

    lines.append("")  # trailing blank line so the section detaches cleanly
    return "\n".join(lines)


def _format_magnitude(
    current_value: str | None,
    baseline_mean: str | None,
    delta_pct: str | None,
    z_score: str | None,
) -> str:
    """Compact magnitude clause for an anomaly line. Handles missing fields
    by skipping pieces rather than rendering 'None'."""
    parts: list[str] = []
    if current_value is not None:
        try:
            parts.append(f"{float(current_value):,.2f}")
        except (TypeError, ValueError):
            pass
    if baseline_mean is not None:
        try:
            parts.append(f"vs baseline {float(baseline_mean):,.2f}")
        except (TypeError, ValueError):
            pass
    if delta_pct is not None:
        try:
            parts.append(f"Δ{float(delta_pct):+.1f}%")
        except (TypeError, ValueError):
            pass
    if z_score is not None:
        try:
            parts.append(f"z={float(z_score):+.2f}")
        except (TypeError, ValueError):
            pass
    return ", ".join(parts) if parts else "(no magnitude)"


def _format_confidence(conf: str | None) -> str:
    """Render the [0,1] confidence as a short label. The detector writes
    `confidence = |z|/3 * band_severity_weight`, capped at 1.0."""
    if conf is None:
        return "conf=?"
    try:
        c = float(conf)
        return f"conf={c:.2f}"
    except (TypeError, ValueError):
        return "conf=?"
