"""Tests for app.llm.kpi_baselines — the substrate Phase 1 trust work
depends on. Verifies classify() returns the right band for representative
values across all four platforms, plus the prompt-rendering helper."""
from __future__ import annotations

import math

import pytest

from app.llm.kpi_baselines import (
    KpiClassification,
    classify,
    list_metrics,
    reload_baselines,
    render_baselines_for_prompt,
)


@pytest.fixture(autouse=True)
def _fresh_cache():
    """Each test starts with a fresh YAML load (the loader caches with
    lru_cache for production efficiency)."""
    reload_baselines()
    yield
    reload_baselines()


# ---------------------------------------------------------------------------
# classify() — happy path across all four platforms
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "platform,metric,value,expected_band",
    [
        # Meta Ads — CPL bands: <30 excellent / 30-50 good / 50-75 review / >=75 action
        ("meta_ads", "cpl", 25, "excellent"),
        ("meta_ads", "cpl", 42, "good"),
        ("meta_ads", "cpl", 60, "review"),
        ("meta_ads", "cpl", 100, "action"),
        ("meta_ads", "cpl", 187, "action"),  # the canonical "$187 CPL" example
        # Meta Ads — CTR (higher_is_better)
        ("meta_ads", "ctr", 0.3, "action"),
        ("meta_ads", "ctr", 0.8, "review"),
        ("meta_ads", "ctr", 1.5, "good"),
        ("meta_ads", "ctr", 3.2, "excellent"),
        # Meta Ads — frequency (lower_is_better)
        ("meta_ads", "frequency", 1.2, "excellent"),
        ("meta_ads", "frequency", 4.5, "action"),  # creative fatigue
        # Google Ads — CPL (different bands than Meta)
        ("google_ads", "cpl", 50, "excellent"),
        ("google_ads", "cpl", 120, "good"),
        ("google_ads", "cpl", 180, "review"),
        ("google_ads", "cpl", 300, "action"),
        # Google Ads — quality_score
        ("google_ads", "quality_score", 3, "action"),
        ("google_ads", "quality_score", 9, "excellent"),
        # Salesforce — VOB conversion
        ("salesforce", "lead_to_vob_rate", 15, "action"),
        ("salesforce", "lead_to_vob_rate", 60, "excellent"),
        # Salesforce — stale_lead_days
        ("salesforce", "stale_lead_days", 1, "excellent"),
        ("salesforce", "stale_lead_days", 14, "action"),
        # CTM — connect_rate
        ("ctm", "connect_rate", 50, "action"),
        ("ctm", "connect_rate", 90, "excellent"),
        # CTM — voicemail_rate (lower_is_better)
        ("ctm", "voicemail_rate", 5, "excellent"),
        ("ctm", "voicemail_rate", 30, "action"),
    ],
)
def test_classify_returns_expected_band(
    platform: str, metric: str, value: float, expected_band: str
):
    result = classify(platform, metric, value)
    assert result is not None, (
        f"Expected a classification for {platform}.{metric}={value}, got None"
    )
    assert result.band == expected_band, (
        f"{platform}.{metric}={value} expected band={expected_band}, got {result.band}"
    )


def test_classify_returns_full_metadata():
    result = classify("meta_ads", "cpl", 100)
    assert result is not None
    assert isinstance(result, KpiClassification)
    assert result.band == "action"
    assert result.direction == "lower_is_better"
    assert result.unit == "usd"
    assert result.rationale  # non-empty
    assert result.band_label  # non-empty
    assert result.band_emoji == "🚨"
    assert result.band_display == "Action needed"


# ---------------------------------------------------------------------------
# classify() — edge cases that must NOT raise
# ---------------------------------------------------------------------------

def test_classify_unknown_platform_returns_none():
    assert classify("tiktok_ads", "cpl", 50) is None


def test_classify_unknown_metric_returns_none():
    assert classify("meta_ads", "made_up_metric", 50) is None


def test_classify_nan_returns_none():
    assert classify("meta_ads", "cpl", float("nan")) is None


def test_classify_inf_returns_none():
    assert classify("meta_ads", "cpl", float("inf")) is None
    assert classify("meta_ads", "cpl", float("-inf")) is None


def test_classify_negative_value_classifies_when_band_allows():
    # CPL of 0 is not realistic but should still classify into the lowest band
    result = classify("meta_ads", "cpl", 0)
    assert result is not None
    assert result.band == "excellent"


def test_classify_boundary_values():
    # min is inclusive, max is exclusive
    # Meta CPL: { good: min=30, max=50 }
    assert classify("meta_ads", "cpl", 30).band == "good"   # type: ignore[union-attr]
    assert classify("meta_ads", "cpl", 49.99).band == "good"  # type: ignore[union-attr]
    assert classify("meta_ads", "cpl", 50).band == "review"  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# list_metrics()
# ---------------------------------------------------------------------------

def test_list_metrics_returns_all_meta_metrics():
    metrics = list_metrics("meta_ads")
    assert "cpl" in metrics
    assert "ctr" in metrics
    assert "frequency" in metrics
    assert "hook_rate" in metrics


def test_list_metrics_unknown_platform_returns_empty():
    assert list_metrics("tiktok_ads") == []


# ---------------------------------------------------------------------------
# render_baselines_for_prompt()
# ---------------------------------------------------------------------------

def test_render_baselines_for_prompt_includes_all_platforms():
    rendered = render_baselines_for_prompt()
    assert "Meta Ads" in rendered
    assert "Google Ads" in rendered
    assert "Salesforce" in rendered
    assert "CTM" in rendered
    assert "KPI BASELINES" in rendered


def test_render_baselines_for_prompt_single_platform():
    rendered = render_baselines_for_prompt("meta_ads")
    assert "Meta Ads" in rendered
    assert "Google Ads" not in rendered
    assert "cpl" in rendered  # metric names appear


def test_render_baselines_for_prompt_unknown_platform_returns_empty():
    assert render_baselines_for_prompt("tiktok_ads") == ""


def test_render_baselines_includes_band_emoji():
    rendered = render_baselines_for_prompt("meta_ads")
    # All four band tiers should appear with their emoji
    assert "🔥" in rendered
    assert "✅" in rendered
    assert "⚠️" in rendered
    assert "🚨" in rendered
