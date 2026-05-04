"""
Methodology callouts — auto-surfaced data-quality caveats.

Phase 1 Track B. Each rule is a small `(fetched_summary) -> Optional[Callout]`
function that reads a single tool's `fetched_summaries` entry (the dict
appended in AnalystToolExecutor) and decides whether to fire a typed callout.

Why rules instead of letting Claude decide:
- Claude surfaces caveats inconsistently — sometimes flagging a Google
  conversion vs phone-call gap, sometimes omitting it. Users learn to
  distrust silence.
- The trigger conditions here are deterministic: same data → same callout.
  This is the trust-foundation Phase 1 is meant to deliver.

Design notes:
- Rules NEVER raise. Bad input → return None. The `evaluate()` aggregator
  catches per-rule exceptions defensively so a bad rule never breaks the
  block stream.
- Rules consume the `fetched_summaries` entry directly (which has `tool`,
  `platform`, `summary`, `date_range`, etc.) — not the raw tool output.
  This keeps rules cheap and makes them easy to test with synthetic dicts.
- Where a rule depends on a metric being in the "action" band, route through
  Track A's `classify()` so thresholds stay in the YAML, not duplicated here.

Severity vocabulary:
- info     — neutral context ("CTM logs N more calls than Google attributed").
- warn     — actionable but not breaking ("Frequency above 4 — refresh ads").
- critical — affects whether the answer is reliable ("Sync gap detected,
             figures may understate volume").
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from loguru import logger
from pydantic import BaseModel

from app.llm.kpi_baselines import classify


# ---------------------------------------------------------------------------
# Callout payload — the value rules return (mirrors MethodologyCalloutBlock
# fields used by the pydantic block class in block_schemas.py)
# ---------------------------------------------------------------------------

class MethodologyCallout(BaseModel):
    """One fired methodology callout. The block adapter wraps these into
    MethodologyCalloutBlock instances."""

    severity: str  # "info" | "warn" | "critical"
    platform: str  # "google_ads" | "meta_ads" | "salesforce" | "ctm" | "power_dialer"
    body: str
    trigger_rule: str  # rule id for telemetry / test assertions


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _summary(s: Dict[str, Any]) -> Dict[str, Any]:
    """Pull the per-tool summary subdict, tolerating missing/non-dict values."""
    inner = s.get("summary")
    return inner if isinstance(inner, dict) else {}


def _num(value: Any) -> Optional[float]:
    """Coerce a value to float when it's a real number; else None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None  # bool is a subtype of int — exclude it
    if isinstance(value, (int, float)):
        return float(value)
    return None


# ---------------------------------------------------------------------------
# Google Ads rules
# ---------------------------------------------------------------------------

def google_conversions_phone_gap(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when Google's reported conversions undercount what CTM logged.

    Specifically: when `conversions < phone_call_count * 0.8` we tell the
    user that Google's conversion total understates phone activity. The
    pattern is common because CTM tracks every call but Google only counts
    calls that hit its conversion-action thresholds (e.g. 60s+ duration).
    """
    if s.get("tool") != "fetch_google_ads_data":
        return None
    summary = _summary(s)
    conversions = _num(summary.get("total_conversions"))
    phone_calls = _num(summary.get("phone_call_count"))
    if conversions is None or phone_calls is None:
        return None
    if phone_calls <= 0:
        return None
    if conversions >= phone_calls * 0.8:
        return None
    gap = phone_calls - conversions
    pct = round((gap / phone_calls) * 100)
    return MethodologyCallout(
        severity="info",
        platform="google_ads",
        body=(
            f"Google's conversion total understates phone activity. "
            f"CTM logged {int(phone_calls)} calls vs {int(conversions)} "
            f"Google conversions ({pct}% gap)."
        ),
        trigger_rule="google_conversions_phone_gap",
    )


def google_quality_score_drag(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when average Quality Score is in the action band (<5 by default).

    Routes through `classify()` so the threshold lives in the YAML, not here.
    """
    if s.get("tool") != "fetch_google_ads_data":
        return None
    summary = _summary(s)
    qs = _num(summary.get("avg_quality_score"))
    if qs is None:
        return None
    band = classify("google_ads", "quality_score", qs)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="google_ads",
        body=(
            f"Average Quality Score is {qs:.1f}, in the action band — "
            "low scores inflate CPC. Audit underperforming keywords."
        ),
        trigger_rule="google_quality_score_drag",
    )


def google_no_admit_attribution(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when admit-attribution data is missing for Google Ads.

    Without admit_count, comparing Google CPL to other platforms is
    incomplete — CPL doesn't tell you which channel actually drove admits.
    """
    if s.get("tool") != "fetch_google_ads_data":
        return None
    summary = _summary(s)
    if "admit_count" not in summary or summary.get("admit_count") is None:
        return MethodologyCallout(
            severity="info",
            platform="google_ads",
            body=(
                "Admit attribution missing for Google Ads — CPL comparisons "
                "across platforms are incomplete without it."
            ),
            trigger_rule="google_no_admit_attribution",
        )
    return None


# ---------------------------------------------------------------------------
# Meta Ads rules
# ---------------------------------------------------------------------------

def meta_creative_fatigue(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when Meta frequency is in the action band (>4.0 by default)."""
    if s.get("tool") != "fetch_meta_ads_data":
        return None
    summary = _summary(s)
    freq = _num(summary.get("overall_frequency"))
    if freq is None:
        return None
    band = classify("meta_ads", "frequency", freq)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="meta_ads",
        body=(
            f"Frequency is {freq:.2f} — creative fatigue likely. "
            "Refresh assets before CPL drifts further."
        ),
        trigger_rule="meta_creative_fatigue",
    )


def meta_audience_overlap(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when audience_overlap exceeds the action threshold (>30% by default)."""
    if s.get("tool") != "fetch_meta_ads_data":
        return None
    summary = _summary(s)
    overlap = _num(summary.get("audience_overlap"))
    if overlap is None:
        return None
    band = classify("meta_ads", "audience_overlap", overlap)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="meta_ads",
        body=(
            f"Audience overlap is {overlap:.0f}% — ad sets are competing for "
            "the same users. Consolidate or differentiate audiences."
        ),
        trigger_rule="meta_audience_overlap",
    )


def meta_low_ctr(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when Meta CTR is in the action band (<0.5% by default)."""
    if s.get("tool") != "fetch_meta_ads_data":
        return None
    summary = _summary(s)
    ctr = _num(summary.get("overall_ctr"))
    if ctr is None:
        return None
    band = classify("meta_ads", "ctr", ctr)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="meta_ads",
        body=(
            f"Meta CTR is {ctr:.2f}% — low for behavioral health. "
            "Likely a creative or audience-relevance issue."
        ),
        trigger_rule="meta_low_ctr",
    )


# ---------------------------------------------------------------------------
# Salesforce rules
# ---------------------------------------------------------------------------

def salesforce_sync_gap(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when Salesforce sync has missing days in the requested window."""
    if s.get("tool") != "fetch_salesforce_data":
        return None
    summary = _summary(s)
    missing = _num(summary.get("missing_days"))
    if missing is None or missing <= 0:
        return None
    return MethodologyCallout(
        severity="critical",
        platform="salesforce",
        body=(
            f"Salesforce sync has {int(missing)} missing day(s) in this "
            "window — figures may understate lead and admit volume."
        ),
        trigger_rule="salesforce_sync_gap",
    )


def salesforce_owner_variance(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when rep-level admit-rate spread is in the action band (>15pp)."""
    if s.get("tool") != "fetch_salesforce_data":
        return None
    summary = _summary(s)
    variance = _num(summary.get("owner_admit_rate_variance"))
    if variance is None:
        return None
    band = classify("salesforce", "owner_admit_rate_variance", variance)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="salesforce",
        body=(
            f"Admit-rate spread across reps is {variance:.0f}pp — wide variance "
            "suggests training, assignment, or lead-quality imbalance."
        ),
        trigger_rule="salesforce_owner_variance",
    )


def salesforce_low_vob_rate(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when lead→VOB conversion is in the action band (<20% by default)."""
    if s.get("tool") != "fetch_salesforce_data":
        return None
    summary = _summary(s)
    rate = _num(summary.get("lead_to_vob_rate"))
    if rate is None:
        return None
    band = classify("salesforce", "lead_to_vob_rate", rate)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="salesforce",
        body=(
            f"Lead→VOB rate is {rate:.0f}% — low for behavioral health. "
            "Likely a lead-quality or rep follow-up issue."
        ),
        trigger_rule="salesforce_low_vob_rate",
    )


# ---------------------------------------------------------------------------
# CTM rules
# ---------------------------------------------------------------------------

def ctm_after_hours_demand(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when after-hours call volume is in the action band (>40% by default).

    The plan suggests >30% as the threshold, but the YAML's review band starts
    at 25 and action at 40 — we route through `classify()` and fire on action
    so the YAML stays the source of truth.
    """
    if s.get("tool") != "fetch_ctm_data":
        return None
    summary = _summary(s)
    pct = _num(summary.get("after_hours_volume_pct"))
    if pct is None:
        return None
    band = classify("ctm", "after_hours_volume_pct", pct)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="ctm",
        body=(
            f"{pct:.0f}% of calls land outside business hours — major missed-"
            "demand signal. Extend coverage or add 24/7 routing."
        ),
        trigger_rule="ctm_after_hours_demand",
    )


def ctm_voicemail_leak(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when voicemail rate is in the action band (>=25% by default)."""
    if s.get("tool") != "fetch_ctm_data":
        return None
    summary = _summary(s)
    rate = _num(summary.get("voicemail_rate"))
    if rate is None:
        return None
    band = classify("ctm", "voicemail_rate", rate)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="warn",
        platform="ctm",
        body=(
            f"{rate:.0f}% of calls hit voicemail — staffing or routing gap. "
            "Live-pickup rate is the single biggest lever on lead quality."
        ),
        trigger_rule="ctm_voicemail_leak",
    )


def ctm_low_connect_rate(s: Dict[str, Any]) -> Optional[MethodologyCallout]:
    """Fires when connect rate is in the action band (<60% by default)."""
    if s.get("tool") != "fetch_ctm_data":
        return None
    summary = _summary(s)
    rate = _num(summary.get("connect_rate"))
    if rate is None:
        return None
    band = classify("ctm", "connect_rate", rate)
    if band is None or band.band != "action":
        return None
    return MethodologyCallout(
        severity="critical",
        platform="ctm",
        body=(
            f"Connect rate is {rate:.0f}% — major leakage. Below 60% means "
            "callers are dropping before reaching a live agent."
        ),
        trigger_rule="ctm_low_connect_rate",
    )


# ---------------------------------------------------------------------------
# Rule registry + evaluator
# ---------------------------------------------------------------------------

RuleFn = Callable[[Dict[str, Any]], Optional[MethodologyCallout]]

RULES: List[RuleFn] = [
    # Google Ads
    google_conversions_phone_gap,
    google_quality_score_drag,
    google_no_admit_attribution,
    # Meta Ads
    meta_creative_fatigue,
    meta_audience_overlap,
    meta_low_ctr,
    # Salesforce
    salesforce_sync_gap,
    salesforce_owner_variance,
    salesforce_low_vob_rate,
    # CTM
    ctm_after_hours_demand,
    ctm_voicemail_leak,
    ctm_low_connect_rate,
]


def evaluate(fetched_summary: Dict[str, Any]) -> List[MethodologyCallout]:
    """Run every rule against a single fetched_summary entry.

    Returns a (possibly empty) list of fired callouts. Defensive against
    individual rule errors — a bad rule logs a warning and is skipped.
    """
    if not isinstance(fetched_summary, dict):
        return []
    fired: List[MethodologyCallout] = []
    for rule in RULES:
        try:
            result = rule(fetched_summary)
        except Exception as e:  # never break the block stream
            logger.warning(
                f"Methodology rule {rule.__name__} raised: {e}. Skipping."
            )
            continue
        if result is not None:
            fired.append(result)
    return fired
