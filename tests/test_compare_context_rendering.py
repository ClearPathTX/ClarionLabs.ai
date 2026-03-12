"""
Test: _format_message_with_context renders comparison context (bug 86e03k72g)

Verifies that period_1/period_2 and campaign_<id> context keys are actually
rendered into the Claude prompt — the gap that existed even after the routing
fix in commit 948366f.

These tests call _format_message_with_context directly with a real ClaudeService
instance (no mocking of the formatter), so they catch rendering regressions that
mock-only tests miss.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-rendering-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-key")

from unittest.mock import MagicMock
import pytest

from app.llm.llm_service import ClaudeService


@pytest.fixture
def svc():
    """
    Thin callable that wraps _format_message_with_context.

    The method doesn't reference self, so we can call it unbound with a
    MagicMock as the receiver — no Anthropic client or singleton needed.
    """
    mock_self = MagicMock(spec=ClaudeService)

    def _call(message, context_data):
        return ClaudeService._format_message_with_context(mock_self, message, context_data)

    return _call


# ---------------------------------------------------------------------------
# Time period comparison rendering
# ---------------------------------------------------------------------------
class TestTimePeriodRendering:
    """period_1 / period_2 context keys must appear in the Claude prompt."""

    def test_section_header_present(self, svc):
        """Comparison section header is injected."""
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("compare periods", ctx)
        assert "TIME PERIOD COMPARISON" in out

    def test_period_1_label_present(self, svc):
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("q", ctx)
        assert "PERIOD 1" in out

    def test_period_2_label_present(self, svc):
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("q", ctx)
        assert "PERIOD 2" in out

    def test_period_1_spend_rendered(self, svc):
        """Period 1 total_cost appears formatted in the output."""
        ctx = {
            "period_1": {"total_cost": 12345.67, "total_clicks": 500, "total_impressions": 10000,
                         "total_conversions": 8, "overall_ctr": 5.0, "overall_cpa": 1543.21,
                         "overall_roas": 0.0},
            "period_2": {},
        }
        out = svc("q", ctx)
        assert "12,345.67" in out

    def test_period_2_spend_rendered(self, svc):
        """Period 2 total_cost appears formatted in the output."""
        ctx = {
            "period_1": {},
            "period_2": {"total_cost": 9876.54, "total_clicks": 400, "total_impressions": 8000,
                         "total_conversions": 6, "overall_ctr": 5.0, "overall_cpa": 1646.09,
                         "overall_roas": 0.0},
        }
        out = svc("q", ctx)
        assert "9,876.54" in out

    def test_both_periods_distinct(self, svc):
        """Both period spend values are present and distinct."""
        ctx = {
            "period_1": {"total_cost": 1000.00, "total_clicks": 100, "total_impressions": 5000,
                         "total_conversions": 3, "overall_ctr": 2.0, "overall_cpa": 333.33,
                         "overall_roas": 0.0},
            "period_2": {"total_cost": 2000.00, "total_clicks": 200, "total_impressions": 10000,
                         "total_conversions": 7, "overall_ctr": 2.0, "overall_cpa": 285.71,
                         "overall_roas": 0.0},
        }
        out = svc("q", ctx)
        assert "1,000.00" in out
        assert "2,000.00" in out

    def test_ctr_rendered(self, svc):
        ctx = {
            "period_1": {"overall_ctr": 4.72},
            "period_2": {"overall_ctr": 3.88},
        }
        out = svc("q", ctx)
        assert "4.72" in out
        assert "3.88" in out

    def test_zero_values_render_safely(self, svc):
        """Empty dicts (no data) must not crash — zero-fill gracefully."""
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("q", ctx)
        assert "PERIOD 1" in out
        assert "0" in out  # zero-filled metrics appear

    def test_do_not_estimate_warning_present(self, svc):
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("q", ctx)
        assert "Do not estimate" in out or "do not estimate" in out.lower()

    def test_user_message_preserved(self, svc):
        """The original question must still appear at the top."""
        ctx = {"period_1": {}, "period_2": {}}
        out = svc("how did last month compare?", ctx)
        assert "how did last month compare?" in out


# ---------------------------------------------------------------------------
# Campaign comparison rendering
# ---------------------------------------------------------------------------
class TestCampaignComparisonRendering:
    """campaign_<id> context keys must appear in the Claude prompt."""

    def test_section_header_present(self, svc):
        ctx = {"campaign_111": {}, "campaign_222": {}}
        out = svc("compare campaigns", ctx)
        assert "CAMPAIGN COMPARISON" in out

    def test_campaign_id_labels_present(self, svc):
        ctx = {"campaign_111": {}, "campaign_222": {}}
        out = svc("q", ctx)
        assert "111" in out
        assert "222" in out

    def test_campaign_spend_rendered(self, svc):
        ctx = {
            "campaign_101": {"total_cost": 5500.25, "total_clicks": 300, "total_impressions": 6000,
                             "total_conversions": 4, "overall_ctr": 5.0, "overall_cpa": 1375.06,
                             "overall_roas": 0.0},
            "campaign_202": {"total_cost": 3300.75, "total_clicks": 200, "total_impressions": 4000,
                             "total_conversions": 2, "overall_ctr": 5.0, "overall_cpa": 1650.38,
                             "overall_roas": 0.0},
        }
        out = svc("q", ctx)
        assert "5,500.25" in out
        assert "3,300.75" in out

    def test_three_campaigns_all_rendered(self, svc):
        ctx = {
            "campaign_1": {"total_cost": 100.0},
            "campaign_2": {"total_cost": 200.0},
            "campaign_3": {"total_cost": 300.0},
        }
        out = svc("q", ctx)
        assert "100.00" in out
        assert "200.00" in out
        assert "300.00" in out

    def test_zero_values_render_safely(self, svc):
        ctx = {"campaign_999": {}, "campaign_888": {}}
        out = svc("q", ctx)
        assert "CAMPAIGN COMPARISON" in out

    def test_user_message_preserved(self, svc):
        ctx = {"campaign_111": {}, "campaign_222": {}}
        out = svc("which campaign performs better?", ctx)
        assert "which campaign performs better?" in out


# ---------------------------------------------------------------------------
# Isolation: comparison renderer does not fire for unrelated context shapes
# ---------------------------------------------------------------------------
class TestComparisonRendererIsolation:

    def test_summary_context_not_treated_as_comparison(self, svc):
        """A normal Google Ads summary context must not trigger comparison renderer."""
        ctx = {"summary": {"total_cost": 999.0, "total_clicks": 50}, "campaigns": []}
        out = svc("q", ctx)
        assert "TIME PERIOD COMPARISON" not in out
        assert "CAMPAIGN COMPARISON" not in out

    def test_mixed_keys_with_period_1_2_triggers_time_period(self, svc):
        """If period_1 and period_2 both present, time-period renderer fires."""
        ctx = {"period_1": {"total_cost": 500.0}, "period_2": {"total_cost": 400.0},
               "some_other_key": "irrelevant"}
        out = svc("q", ctx)
        assert "TIME PERIOD COMPARISON" in out
        assert "CAMPAIGN COMPARISON" not in out
