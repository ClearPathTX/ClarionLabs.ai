"""Tests for app.llm.methodology_rules — the auto-surfaced data-quality
callouts shipped in Phase 1 Track B.

Each rule is parametrized with (a) a fetched-summary dict that meets its
trigger and (b) one or more dicts that should NOT fire it (missing data,
opposite-direction values, wrong tool name). Rules must never raise.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

from app.llm.methodology_rules import (
    MethodologyCallout,
    RULES,
    evaluate,
    ctm_after_hours_demand,
    ctm_low_connect_rate,
    ctm_voicemail_leak,
    google_conversions_phone_gap,
    google_no_admit_attribution,
    google_quality_score_drag,
    meta_audience_overlap,
    meta_creative_fatigue,
    meta_low_ctr,
    salesforce_low_vob_rate,
    salesforce_owner_variance,
    salesforce_sync_gap,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fs(tool: str, **summary_kwargs: Any) -> Dict[str, Any]:
    """Build a synthetic fetched_summary dict shaped like what
    AnalystToolExecutor appends to fetched_summaries."""
    return {
        "tool": tool,
        "platform": "test",
        "summary": dict(summary_kwargs),
    }


# ---------------------------------------------------------------------------
# Per-rule fires-when-triggered + stays-silent-otherwise
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "rule, triggering_summary, trigger_id",
    [
        # Google: conversions far below CTM phone calls (gap > 20%)
        (
            google_conversions_phone_gap,
            _fs("fetch_google_ads_data", total_conversions=10, phone_call_count=50),
            "google_conversions_phone_gap",
        ),
        # Google: avg quality score in action band
        (
            google_quality_score_drag,
            _fs("fetch_google_ads_data", avg_quality_score=3),
            "google_quality_score_drag",
        ),
        # Google: admit_count missing — fires when key absent
        (
            google_no_admit_attribution,
            _fs("fetch_google_ads_data", total_cost=1000),
            "google_no_admit_attribution",
        ),
        # Meta: frequency in action band (>=4.0)
        (
            meta_creative_fatigue,
            _fs("fetch_meta_ads_data", overall_frequency=4.5),
            "meta_creative_fatigue",
        ),
        # Meta: audience overlap > 30
        (
            meta_audience_overlap,
            _fs("fetch_meta_ads_data", audience_overlap=42),
            "meta_audience_overlap",
        ),
        # Meta: CTR in action band (<0.5)
        (
            meta_low_ctr,
            _fs("fetch_meta_ads_data", overall_ctr=0.3),
            "meta_low_ctr",
        ),
        # Salesforce: missing days
        (
            salesforce_sync_gap,
            _fs("fetch_salesforce_data", missing_days=3),
            "salesforce_sync_gap",
        ),
        # Salesforce: owner variance > 15
        (
            salesforce_owner_variance,
            _fs("fetch_salesforce_data", owner_admit_rate_variance=22),
            "salesforce_owner_variance",
        ),
        # Salesforce: lead_to_vob_rate in action band (<20)
        (
            salesforce_low_vob_rate,
            _fs("fetch_salesforce_data", lead_to_vob_rate=12),
            "salesforce_low_vob_rate",
        ),
        # CTM: after-hours volume in action band (>=40)
        (
            ctm_after_hours_demand,
            _fs("fetch_ctm_data", after_hours_volume_pct=55),
            "ctm_after_hours_demand",
        ),
        # CTM: voicemail rate in action band (>=25)
        (
            ctm_voicemail_leak,
            _fs("fetch_ctm_data", voicemail_rate=30),
            "ctm_voicemail_leak",
        ),
        # CTM: connect rate in action band (<60)
        (
            ctm_low_connect_rate,
            _fs("fetch_ctm_data", connect_rate=45),
            "ctm_low_connect_rate",
        ),
    ],
)
def test_rule_fires_under_trigger(rule, triggering_summary, trigger_id):
    result = rule(triggering_summary)
    assert result is not None, (
        f"{rule.__name__} should have fired for {triggering_summary}"
    )
    assert isinstance(result, MethodologyCallout)
    assert result.trigger_rule == trigger_id
    assert result.body  # non-empty
    assert result.severity in ("info", "warn", "critical")


@pytest.mark.parametrize(
    "rule, silent_summary",
    [
        # Wrong tool — every rule should ignore
        (google_conversions_phone_gap, _fs("fetch_meta_ads_data", total_conversions=1, phone_call_count=10)),
        (google_quality_score_drag, _fs("fetch_meta_ads_data", avg_quality_score=2)),
        (google_no_admit_attribution, _fs("fetch_meta_ads_data")),
        (meta_creative_fatigue, _fs("fetch_google_ads_data", overall_frequency=10)),
        (meta_audience_overlap, _fs("fetch_google_ads_data", audience_overlap=99)),
        (meta_low_ctr, _fs("fetch_google_ads_data", overall_ctr=0.1)),
        (salesforce_sync_gap, _fs("fetch_meta_ads_data", missing_days=10)),
        (salesforce_owner_variance, _fs("fetch_meta_ads_data", owner_admit_rate_variance=99)),
        (salesforce_low_vob_rate, _fs("fetch_meta_ads_data", lead_to_vob_rate=1)),
        (ctm_after_hours_demand, _fs("fetch_meta_ads_data", after_hours_volume_pct=99)),
        (ctm_voicemail_leak, _fs("fetch_meta_ads_data", voicemail_rate=99)),
        (ctm_low_connect_rate, _fs("fetch_meta_ads_data", connect_rate=1)),

        # Right tool but no triggering data
        (google_conversions_phone_gap, _fs("fetch_google_ads_data")),
        (google_conversions_phone_gap, _fs("fetch_google_ads_data", total_conversions=50, phone_call_count=50)),  # no gap
        (google_conversions_phone_gap, _fs("fetch_google_ads_data", total_conversions=50, phone_call_count=0)),  # zero phone calls
        (google_quality_score_drag, _fs("fetch_google_ads_data", avg_quality_score=9)),  # excellent band
        (google_quality_score_drag, _fs("fetch_google_ads_data")),
        (google_no_admit_attribution, _fs("fetch_google_ads_data", admit_count=12)),  # admit data present

        (meta_creative_fatigue, _fs("fetch_meta_ads_data", overall_frequency=1.2)),  # excellent band
        (meta_creative_fatigue, _fs("fetch_meta_ads_data")),
        (meta_audience_overlap, _fs("fetch_meta_ads_data", audience_overlap=5)),  # excellent band
        (meta_low_ctr, _fs("fetch_meta_ads_data", overall_ctr=3.5)),  # excellent band

        (salesforce_sync_gap, _fs("fetch_salesforce_data", missing_days=0)),
        (salesforce_sync_gap, _fs("fetch_salesforce_data")),
        (salesforce_owner_variance, _fs("fetch_salesforce_data", owner_admit_rate_variance=3)),  # excellent
        (salesforce_low_vob_rate, _fs("fetch_salesforce_data", lead_to_vob_rate=60)),  # excellent

        (ctm_after_hours_demand, _fs("fetch_ctm_data", after_hours_volume_pct=10)),  # excellent
        (ctm_voicemail_leak, _fs("fetch_ctm_data", voicemail_rate=5)),  # excellent
        (ctm_low_connect_rate, _fs("fetch_ctm_data", connect_rate=92)),  # excellent
    ],
)
def test_rule_silent_when_not_triggered(rule, silent_summary):
    result = rule(silent_summary)
    assert result is None, (
        f"{rule.__name__} should have been silent for {silent_summary}, got {result}"
    )


# ---------------------------------------------------------------------------
# evaluate() — aggregator
# ---------------------------------------------------------------------------

def test_evaluate_returns_empty_when_no_rules_trigger():
    result = evaluate(_fs("fetch_meta_ads_data", overall_frequency=1.0, audience_overlap=5))
    assert result == []


def test_evaluate_returns_multiple_callouts_when_multiple_trigger():
    summary = _fs(
        "fetch_meta_ads_data",
        overall_frequency=4.5,        # meta_creative_fatigue
        audience_overlap=42,           # meta_audience_overlap
        overall_ctr=0.2,               # meta_low_ctr
    )
    result = evaluate(summary)
    triggers = sorted(c.trigger_rule for c in result)
    assert triggers == sorted(
        ["meta_creative_fatigue", "meta_audience_overlap", "meta_low_ctr"]
    )


def test_evaluate_handles_non_dict_input():
    assert evaluate(None) == []  # type: ignore[arg-type]
    assert evaluate("not a dict") == []  # type: ignore[arg-type]
    assert evaluate(42) == []  # type: ignore[arg-type]


def test_evaluate_tolerates_missing_summary_key():
    # No "summary" key at all — rules should silently no-op for tools
    # that only fire on positive data (Meta/Salesforce/CTM rules).
    # NB: google_no_admit_attribution intentionally fires when admit data
    # is absent, so we use a non-Google tool here.
    assert evaluate({"tool": "fetch_meta_ads_data"}) == []


def test_evaluate_tolerates_non_dict_summary():
    # Some upstream weirdness could put a list there.
    assert evaluate({"tool": "fetch_meta_ads_data", "summary": []}) == []


def test_evaluate_does_not_raise_on_bad_rule(monkeypatch):
    """A rule that raises is logged + skipped — never breaks the pipeline."""
    def bad_rule(_s: Dict[str, Any]) -> Optional[MethodologyCallout]:
        raise RuntimeError("boom")

    # Patch the registry to include the bad rule alongside a good one.
    from app.llm import methodology_rules as mr

    new_rules: List = list(RULES) + [bad_rule]
    monkeypatch.setattr(mr, "RULES", new_rules)

    # Should still surface the legitimate fire and not raise.
    result = evaluate(_fs("fetch_meta_ads_data", overall_frequency=4.5))
    triggers = [c.trigger_rule for c in result]
    assert "meta_creative_fatigue" in triggers


# ---------------------------------------------------------------------------
# Coverage sanity — make sure we shipped meaningful coverage per platform
# ---------------------------------------------------------------------------

def test_rule_count_meets_phase1_target():
    # Phase 1 Track B targets 10-15 rules across platforms.
    assert 10 <= len(RULES) <= 20


def test_each_platform_has_at_least_two_rules():
    platforms_covered = {
        "fetch_google_ads_data": [
            r for r in RULES
            if r(_fs("fetch_google_ads_data")) is not None
            or r.__name__.startswith("google_")
        ],
        "fetch_meta_ads_data": [r for r in RULES if r.__name__.startswith("meta_")],
        "fetch_salesforce_data": [r for r in RULES if r.__name__.startswith("salesforce_")],
        "fetch_ctm_data": [r for r in RULES if r.__name__.startswith("ctm_")],
    }
    for platform, rules in platforms_covered.items():
        assert len(rules) >= 2, f"{platform} needs at least 2 rules, got {len(rules)}"
