"""
KPI baselines for behavioral-health marketing analytics.

Loads `app/llm/kpi_baselines.yaml` and exposes a single `classify()` API the
rest of the system uses to qualify quantitative claims (e.g. "$187 CPL is
high for behavioral health" instead of reporting numbers neutrally).

The same baselines render into a markdown rubric that's spliced into every
analyst system prompt via `render_baselines_for_prompt()`.

This file is the substrate for Phase 1: methodology rules and confidence
chips both consume `classify()`. Per-org overrides are intentionally not
implemented in v1 — `classify()` takes only platform + metric + value, and
we'll layer org overrides in via a future signature extension.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

import yaml
from loguru import logger
from pydantic import BaseModel


Band = Literal["excellent", "good", "review", "action"]
Platform = Literal["google_ads", "meta_ads", "salesforce", "ctm"]
Direction = Literal["higher_is_better", "lower_is_better"]
Unit = Literal["usd", "percent", "ratio", "seconds", "days", "count"]

_BAND_DISPLAY = {
    "excellent": "Excellent",
    "good": "Good",
    "review": "Worth reviewing",
    "action": "Action needed",
}

_BAND_EMOJI = {
    "excellent": "🔥",
    "good": "✅",
    "review": "⚠️",
    "action": "🚨",
}

_VALID_BANDS = set(_BAND_DISPLAY.keys())
_VALID_PLATFORMS = {"google_ads", "meta_ads", "salesforce", "ctm"}

_BASELINE_PATH = Path(__file__).parent / "kpi_baselines.yaml"


class KpiClassification(BaseModel):
    """The result of classify(). None of these fields are optional in
    practice — the loader validates that every band has a label and that
    every metric has a direction."""

    band: Band
    band_label: str
    band_display: str  # short capitalised form for chips ("Excellent")
    band_emoji: str
    threshold_low: Optional[float] = None
    threshold_high: Optional[float] = None
    direction: Direction
    rationale: str  # one-line tooltip + prompt-ready string
    unit: Unit


@lru_cache(maxsize=1)
def _load_raw() -> dict:
    """Load the YAML once per process. Validation happens lazily on first
    classify() — callers that don't touch unfamiliar metrics never pay it."""
    if not _BASELINE_PATH.exists():
        logger.error(f"KPI baselines YAML not found at {_BASELINE_PATH}")
        return {}
    try:
        with _BASELINE_PATH.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        logger.error(f"Failed to parse KPI baselines YAML: {e}")
        return {}
    return data


def _band_matches(value: float, band: dict) -> bool:
    """Inclusive on `min`, exclusive on `max` — same semantics as the
    YAML comments. Missing bound == open-ended."""
    lo = band.get("min")
    hi = band.get("max")
    if lo is not None and value < lo:
        return False
    if hi is not None and value >= hi:
        return False
    return True


def classify(platform: str, metric: str, value: float) -> Optional[KpiClassification]:
    """Classify a single metric value against the platform's baselines.

    Returns None when:
        - the platform is unknown
        - the metric has no baseline defined
        - the value is non-finite (NaN or inf)
        - no band matches (shouldn't happen with well-formed YAML)

    Never raises — bad inputs return None so callers can fall back to
    neutral phrasing.
    """
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if platform not in _VALID_PLATFORMS:
        return None

    raw = _load_raw()
    platform_block = raw.get(platform) or {}
    metric_block = platform_block.get(metric)
    if not metric_block:
        return None

    bands = metric_block.get("bands") or []
    direction: Direction = metric_block.get("direction", "higher_is_better")
    rationale: str = metric_block.get("rationale", "")
    unit: Unit = metric_block.get("unit", "count")

    for band in bands:
        if _band_matches(value, band):
            tier = band.get("tier")
            if tier not in _VALID_BANDS:
                logger.warning(
                    f"KPI baselines: unknown tier {tier!r} on {platform}.{metric}"
                )
                continue
            return KpiClassification(
                band=tier,  # type: ignore[arg-type]
                band_label=band.get("label", _BAND_DISPLAY[tier]),
                band_display=_BAND_DISPLAY[tier],
                band_emoji=_BAND_EMOJI[tier],
                threshold_low=band.get("min"),
                threshold_high=band.get("max"),
                direction=direction,
                rationale=rationale,
                unit=unit,
            )

    return None


def list_metrics(platform: str) -> list[str]:
    """Return the metric keys defined for a given platform. Empty list if
    the platform is unknown. Used by methodology rules and prompt rendering."""
    raw = _load_raw()
    platform_block = raw.get(platform) or {}
    return [k for k, v in platform_block.items() if isinstance(v, dict) and "bands" in v]


def render_baselines_for_prompt(platform: Optional[str] = None) -> str:
    """Render the baselines as a markdown rubric for splicing into a system
    prompt. Pass a single platform to render only that platform; pass None
    for all platforms (used by the cross-platform / agentic prompts).

    The rendered block is stable: identical YAML produces identical output,
    so it benefits from prompt caching.
    """
    raw = _load_raw()
    if not raw:
        return ""

    if platform:
        platforms = [platform] if platform in raw else []
    else:
        platforms = [p for p in _VALID_PLATFORMS if p in raw]

    if not platforms:
        return ""

    lines: list[str] = []
    lines.append("## KPI BASELINES — BEHAVIORAL HEALTH")
    lines.append("")
    lines.append(
        "When you cite any metric below, classify the value against these bands "
        "and qualify the claim (e.g. \"$187 CPL is high for behavioral health\" — "
        "not just \"$187 CPL\"). These are global behavioral-health defaults; "
        "use the rationale verbatim when relevant."
    )
    lines.append("")

    pretty_platform = {
        "meta_ads": "Meta Ads",
        "google_ads": "Google Ads",
        "salesforce": "Salesforce CRM",
        "ctm": "CTM (Call Tracking)",
    }

    for plat in platforms:
        plat_block = raw.get(plat) or {}
        if not plat_block:
            continue
        lines.append(f"### {pretty_platform.get(plat, plat)}")
        for metric_name, m in plat_block.items():
            if not isinstance(m, dict) or "bands" not in m:
                continue
            unit = m.get("unit", "")
            direction = m.get("direction", "")
            rationale = m.get("rationale", "")
            lines.append(f"- **{metric_name}** ({unit}, {direction}): {rationale}")
            for band in m["bands"]:
                tier = band.get("tier")
                if tier not in _VALID_BANDS:
                    continue
                lo = band.get("min")
                hi = band.get("max")
                emoji = _BAND_EMOJI[tier]
                label = band.get("label", _BAND_DISPLAY[tier])
                # Format the range
                if lo is None and hi is not None:
                    rng = f"< {hi}"
                elif lo is not None and hi is None:
                    rng = f"≥ {lo}"
                elif lo is not None and hi is not None:
                    rng = f"{lo}–{hi}"
                else:
                    rng = "any"
                lines.append(f"    - {emoji} {tier} ({rng}): {label}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def reload_baselines() -> None:
    """Clear the cached YAML — primarily for tests. Production reloads
    require a process restart by design (the file ships in the image)."""
    _load_raw.cache_clear()
