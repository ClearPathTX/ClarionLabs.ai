"""
Tests: Google Ads lead-definition (PR #183 §3.1 / Workstream B1 bug 4).

Covers the category-filtered "total_leads" field added to
``_calculate_comprehensive_summary`` and the cross-platform comparison that
consumes it:
  * default GOOGLE_ADS_LEAD_ACTION_CATEGORIES includes PHONE_CALL_LEAD +
    SUBMIT_LEAD_FORM (and the other common lead categories)
  * summary aggregates ``all_conversions`` across all lead-category rows
  * summary exposes a per-category breakdown + ``overall_cpl``
  * non-lead categories (e.g. DOWNLOAD) are excluded from the lead count
  * override via settings list works (no PHONE_CALL_LEAD -> form-only total)
  * cross-platform comparison prefers the new ``leads`` value over raw
    ``total_conversions`` when computing CPL/action allocation
"""

import os
import sys
from unittest.mock import MagicMock

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-google-lead-categories-tests-32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

# Stub prometheus_client before app.llm imports — matches other test files.
_prometheus_stub = MagicMock()
_prometheus_stub.Counter = MagicMock(return_value=MagicMock())
_prometheus_stub.Histogram = MagicMock(return_value=MagicMock())
_prometheus_stub.Gauge = MagicMock(return_value=MagicMock())
sys.modules.setdefault("prometheus_client", _prometheus_stub)

import pytest

from app.core.config import settings
from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.cross_platform_insights import CrossPlatformInsightsMixin


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _conv_row(category: str, count: float, name: str = None) -> dict:
    return {
        "campaign_id": 1,
        "conversion_action_id": hash(category) & 0xFFFF,
        "conversion_action_name": name or category,
        "conversion_action_category": category,
        "conversion_action_type": "WEBPAGE",
        "conversion_action_origin": "WEBSITE",
        "primary_for_goal": True,
        "counting_type": "ONE_PER_CLICK",
        "attribution_model": "LAST_CLICK",
        "date": "2026-04-10",
        "all_conversions": count,
        "all_conversions_value": 0,
    }


@pytest.fixture
def dummy_fetcher():
    """EnhancedDataFetcher instance with a mock DB — we only exercise the
    summary calc, which doesn't touch the session."""
    db = MagicMock()
    return EnhancedDataFetcher(db, organization_id="org-test-1")


# ---------------------------------------------------------------------------
# settings — default categories
# ---------------------------------------------------------------------------


class TestDefaultLeadCategories:

    def test_default_includes_phone_call_lead_and_submit_lead_form(self):
        cats = settings.google_ads_lead_action_categories
        assert "PHONE_CALL_LEAD" in cats
        assert "SUBMIT_LEAD_FORM" in cats

    def test_default_is_uppercased_list(self):
        cats = settings.google_ads_lead_action_categories
        assert isinstance(cats, list)
        assert all(c == c.upper() for c in cats)


# ---------------------------------------------------------------------------
# _calculate_comprehensive_summary — lead aggregation
# ---------------------------------------------------------------------------


class TestSummaryLeadAggregation:

    def test_sums_phone_call_lead_and_submit_lead_form(self, dummy_fetcher):
        data = {
            "campaign_performance": [
                {"impressions": 1000, "clicks": 100, "cost": 500.0,
                 "conversions": 50, "conversion_value": 0},
            ],
            "conversion_actions": {
                "totals_by_action": {},
                "daily_rows": [
                    _conv_row("PHONE_CALL_LEAD", 30, "Calls from ads"),
                    _conv_row("SUBMIT_LEAD_FORM", 12, "Lead Form"),
                ],
            },
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)

        assert summary["total_leads"] == 42
        assert summary["leads_by_category"] == {
            "PHONE_CALL_LEAD": 30,
            "SUBMIT_LEAD_FORM": 12,
        }
        # CPL = 500 / 42
        assert summary["overall_cpl"] == round(500.0 / 42, 2)

    def test_excludes_non_lead_categories(self, dummy_fetcher):
        data = {
            "campaign_performance": [
                {"impressions": 1000, "clicks": 100, "cost": 500.0,
                 "conversions": 50, "conversion_value": 0},
            ],
            "conversion_actions": {
                "totals_by_action": {},
                "daily_rows": [
                    _conv_row("PHONE_CALL_LEAD", 20),
                    _conv_row("DOWNLOAD", 99),  # not a lead
                    _conv_row("PAGE_VIEW", 500),  # not a lead
                ],
            },
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)

        assert summary["total_leads"] == 20
        assert "DOWNLOAD" not in summary["leads_by_category"]
        assert "PAGE_VIEW" not in summary["leads_by_category"]

    def test_case_insensitive_category_match(self, dummy_fetcher):
        """Real Google Ads payloads are always upper-case, but defend against
        lower-case stored values (some legacy data has them)."""
        data = {
            "campaign_performance": [
                {"impressions": 100, "clicks": 10, "cost": 100.0,
                 "conversions": 5, "conversion_value": 0},
            ],
            "conversion_actions": {
                "totals_by_action": {},
                "daily_rows": [
                    _conv_row("phone_call_lead", 5),
                    _conv_row("Submit_Lead_Form", 3),
                ],
            },
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert summary["total_leads"] == 8

    def test_list_form_conversion_actions_also_supported(self, dummy_fetcher):
        """Some code paths pass conversion_actions as a flat list; the
        summary should handle both shapes."""
        data = {
            "campaign_performance": [
                {"impressions": 100, "clicks": 10, "cost": 100.0,
                 "conversions": 5, "conversion_value": 0},
            ],
            "conversion_actions": [
                _conv_row("PHONE_CALL_LEAD", 7),
                _conv_row("SUBMIT_LEAD_FORM", 3),
            ],
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert summary["total_leads"] == 10

    def test_missing_conversion_actions_no_total_leads(self, dummy_fetcher):
        """When conversion_actions isn't fetched, total_leads is absent and
        consumers fall back to total_conversions."""
        data = {
            "campaign_performance": [
                {"impressions": 1000, "clicks": 100, "cost": 500.0,
                 "conversions": 50, "conversion_value": 0},
            ],
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert "total_leads" not in summary
        assert "overall_cpl" not in summary

    def test_no_rows_no_total_leads(self, dummy_fetcher):
        """Empty conversion_actions still shouldn't emit a zero-leads field —
        this avoids a misleading cpl of inf/None."""
        data = {
            "campaign_performance": [
                {"impressions": 1000, "clicks": 100, "cost": 500.0,
                 "conversions": 50, "conversion_value": 0},
            ],
            "conversion_actions": {"totals_by_action": {}, "daily_rows": []},
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert "total_leads" not in summary

    def test_flagler_like_example_counts_form_submits(self, dummy_fetcher):
        """PR #183 §3.1 reproduction: Matt saw ~12 form-submission leads
        excluded. Previously the Google lead count was PHONE_CALL_LEAD only."""
        data = {
            "campaign_performance": [
                {"impressions": 500000, "clicks": 10000, "cost": 80000.0,
                 "conversions": 2000, "conversion_value": 0},
            ],
            "conversion_actions": {
                "totals_by_action": {},
                "daily_rows": [
                    _conv_row("PHONE_CALL_LEAD", 1982, "Call Tracking Lead"),
                    _conv_row("SUBMIT_LEAD_FORM", 12, "Website Form Submit"),
                    _conv_row("DOWNLOAD", 50, "Brochure download"),
                ],
            },
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert summary["total_leads"] == 1994
        assert summary["leads_by_category"]["SUBMIT_LEAD_FORM"] == 12


# ---------------------------------------------------------------------------
# Settings override — verify the category set is actually configurable
# ---------------------------------------------------------------------------


class TestCategoryOverride:

    def test_monkeypatched_settings_restricts_categories(self, monkeypatch, dummy_fetcher):
        """Override to phone-only; form submits should drop out."""
        from app.core import config as config_mod

        # Build a stub settings object with a single-category list.
        class _StubSettings:
            google_ads_lead_action_categories = ["PHONE_CALL_LEAD"]

        monkeypatch.setattr(config_mod, "settings", _StubSettings())

        data = {
            "campaign_performance": [
                {"impressions": 100, "clicks": 10, "cost": 100.0,
                 "conversions": 5, "conversion_value": 0},
            ],
            "conversion_actions": {
                "totals_by_action": {},
                "daily_rows": [
                    _conv_row("PHONE_CALL_LEAD", 10),
                    _conv_row("SUBMIT_LEAD_FORM", 12),
                ],
            },
        }
        summary = dummy_fetcher._calculate_comprehensive_summary(data)
        assert summary["total_leads"] == 10
        assert "SUBMIT_LEAD_FORM" not in summary["leads_by_category"]


# ---------------------------------------------------------------------------
# Cross-platform comparison — new Google `leads` field wired through
# ---------------------------------------------------------------------------


class _CPSubject(CrossPlatformInsightsMixin):
    """Minimal stand-in exposing only what _build_cross_platform_comparison needs."""

    def __init__(self):
        pass


class TestCrossPlatformComparison:

    def test_uses_total_leads_for_cpl_when_available(self):
        """When google summary has total_leads, action_allocation is based
        on leads (category-filtered) rather than raw total_conversions."""
        subject = _CPSubject()
        meta_data = {
            "summary": {
                "total_spend": 10000.0,
                "total_leads": 100,
                "total_impressions": 0,
                "total_clicks": 0,
                "total_reach": 0,
                "overall_cpl": 100.0,
                "overall_ctr": 0,
                "overall_cpm": 0,
                "overall_frequency": 0,
            }
        }
        google_data = {
            "summary": {
                "total_cost": 20000.0,
                # Raw total_conversions includes non-lead actions (e.g.
                # pageviews) — NOT what we want to compare.
                "total_conversions": 5000,
                "total_leads": 200,       # category-filtered
                "overall_cpl": 100.0,     # 20000 / 200
                "overall_cpa": 4.0,       # 20000 / 5000
                "total_impressions": 0,
                "total_clicks": 0,
                "leads_by_category": {"PHONE_CALL_LEAD": 180, "SUBMIT_LEAD_FORM": 20},
                "lead_action_categories": ["PHONE_CALL_LEAD", "SUBMIT_LEAD_FORM"],
                "overall_ctr": 0,
                "overall_roas": 0,
            }
        }

        result = subject._build_cross_platform_comparison(
            meta_data=meta_data, google_data=google_data, days=30, ga4_data=None,
        )

        assert result["google_summary"]["leads"] == 200
        assert result["google_summary"]["cpl"] == 100.0
        # Action allocation must use leads, not raw conversions
        alloc = result["unified_metrics"]["action_allocation"]
        # 100 meta / (100 + 200) = 33.3%
        assert alloc["meta_percent"] == pytest.approx(33.3, abs=0.1)
        assert alloc["google_percent"] == pytest.approx(66.7, abs=0.1)

        # CPL-vs-CPL comparison present (preferred over CPL-vs-CPA)
        assert "cpl_comparison" in result["performance_indicators"]
        cmp = result["performance_indicators"]["cpl_comparison"]
        assert cmp["meta_cpl"] == 100.0
        assert cmp["google_cpl"] == 100.0

    def test_falls_back_to_conversions_when_leads_missing(self):
        """Legacy path: if conversion_actions weren't fetched, fall back to
        total_conversions so we don't crash or report zero."""
        subject = _CPSubject()
        meta_data = {
            "summary": {
                "total_spend": 1000.0,
                "total_leads": 10,
                "total_impressions": 0,
                "total_clicks": 0,
                "total_reach": 0,
                "overall_cpl": 100.0,
            }
        }
        google_data = {
            "summary": {
                "total_cost": 2000.0,
                "total_conversions": 20,  # no total_leads
                "overall_cpa": 100.0,
                "total_impressions": 0,
                "total_clicks": 0,
            }
        }

        result = subject._build_cross_platform_comparison(
            meta_data=meta_data, google_data=google_data, days=30, ga4_data=None,
        )

        # leads defaults to conversions
        assert result["google_summary"]["leads"] == 20
        assert result["google_summary"].get("cpl") is None
        alloc = result["unified_metrics"]["action_allocation"]
        # 10 / 30 = 33.3
        assert alloc["meta_percent"] == pytest.approx(33.3, abs=0.1)
        # CPL-vs-CPL not present (no google cpl); CPL-vs-CPA fallback present.
        assert "cpl_comparison" not in result["performance_indicators"]
        assert "cpl_cpa_comparison" in result["performance_indicators"]
