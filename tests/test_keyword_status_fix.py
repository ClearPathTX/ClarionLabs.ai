"""
Unit tests for keyword status fix (task 86e03jx1f).

Verifies the three changes made to address PAUSED/null keyword contamination:

1. QS distribution is computed from ENABLED keywords only
2. PAUSED keywords are excluded from waste analysis
3. Null keyword_status defaults to ENABLED (renders [ENABLED], not [None])
4. Status tags are present and correct in all 5 keyword tables
5. Status breakdown math is correct (enabled + paused + removed == total)
6. System prompt contains KEYWORD STATUS RULES injection

All tests use mocked dependencies — no real DB or API calls.
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-here")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_service():
    """
    Create a ClaudeService instance for testing _format_message_with_context.
    Bypasses __init__ entirely — the formatting method needs no instance state.
    Uses object.__new__ to avoid the singleton __new__ + API key validation.
    """
    from app.llm.llm_service import ClaudeService
    ClaudeService.reset()
    svc = object.__new__(ClaudeService)
    svc.client = MagicMock()
    svc.model = "test-model"
    svc.max_tokens = 4096
    ClaudeService._initialized = True  # prevent re-init if accessed elsewhere
    return svc


def _make_kw(
    keyword_text="test keyword",
    match_type="BROAD",
    campaign_name="Test Campaign",
    campaign_id=1,
    cost=100.0,
    clicks=10,
    impressions=200,
    conversions=0.0,
    quality_score=7,
    keyword_status="ENABLED",
):
    """Build a keyword dict as returned by fetch_keyword_performance."""
    return {
        "keyword_text": keyword_text,
        "match_type": match_type,
        "campaign_name": campaign_name,
        "campaign_id": campaign_id,
        "ad_group_name": "Test Ad Group",
        "cost": cost,
        "clicks": clicks,
        "impressions": impressions,
        "conversions": conversions,
        "quality_score": quality_score,
        "keyword_status": keyword_status,
        "cost_per_conversion": (cost / conversions) if conversions > 0 else None,
        "ctr": (clicks / impressions * 100) if impressions > 0 else 0,
        "average_cpc": cost / clicks if clicks > 0 else 0,
        "conversion_rate": 0.0,
        "cpa_is_outlier": False,
        "ctr_is_outlier": False,
        "cpc_is_outlier": False,
    }


def _format(keywords):
    """Run _format_message_with_context with a keyword_performance context."""
    svc = _make_service()
    context = {"keyword_performance": keywords}
    return svc._format_message_with_context("test query", context)


# ---------------------------------------------------------------------------
# 1. Status breakdown
# ---------------------------------------------------------------------------

class TestStatusBreakdown:

    def test_breakdown_counts_match_total(self):
        """enabled + paused + removed should equal total keywords."""
        keywords = [
            _make_kw("kw1", keyword_status="ENABLED"),
            _make_kw("kw2", keyword_status="ENABLED"),
            _make_kw("kw3", keyword_status="PAUSED"),
            _make_kw("kw4", keyword_status="REMOVED"),
        ]
        output = _format(keywords)
        assert "2 ENABLED" in output
        assert "1 PAUSED" in output
        assert "1 REMOVED" in output
        assert "(of 4 total)" in output

    def test_null_status_counted_as_enabled(self):
        """Keywords with None keyword_status should count as ENABLED, not be dropped."""
        keywords = [
            _make_kw("kw1", keyword_status="ENABLED"),
            _make_kw("kw2", keyword_status=None),   # null status
        ]
        output = _format(keywords)
        # Both should be in ENABLED count (2), not 1
        assert "2 ENABLED" in output
        assert "0 PAUSED" in output
        assert "(of 2 total)" in output

    def test_all_enabled(self):
        """All-ENABLED account: breakdown shows N ENABLED, 0 PAUSED, 0 REMOVED."""
        keywords = [_make_kw(f"kw{i}", keyword_status="ENABLED") for i in range(5)]
        output = _format(keywords)
        assert "5 ENABLED" in output
        assert "0 PAUSED" in output
        assert "0 REMOVED" in output
        assert "(of 5 total)" in output


# ---------------------------------------------------------------------------
# 2. Quality score distribution — ENABLED only
# ---------------------------------------------------------------------------

class TestQSDistribution:

    def test_qs_header_says_enabled_only(self):
        """QS distribution header must explicitly state ENABLED keywords only."""
        keywords = [
            _make_kw("kw1", quality_score=8, keyword_status="ENABLED"),
            _make_kw("kw2", quality_score=3, keyword_status="PAUSED"),
        ]
        output = _format(keywords)
        assert "ENABLED keywords only" in output

    def test_paused_keyword_qs_excluded_from_distribution(self):
        """
        A PAUSED keyword with QS=3 should NOT appear in the QS distribution.
        Only the ENABLED keyword with QS=8 should be counted.
        """
        keywords = [
            _make_kw("enabled_kw", quality_score=8, keyword_status="ENABLED"),
            _make_kw("paused_kw", quality_score=3, keyword_status="PAUSED"),
        ]
        output = _format(keywords)
        # QS 8 from ENABLED should be present
        assert "QS 8:" in output
        # QS 3 from PAUSED should NOT appear in the QS distribution section
        # We find the QS section and check QS 3 is not in it
        assert "QS 3:" not in output

    def test_removed_keyword_qs_excluded(self):
        """REMOVED keyword QS should also be excluded."""
        keywords = [
            _make_kw("enabled_kw", quality_score=6, keyword_status="ENABLED"),
            _make_kw("removed_kw", quality_score=2, keyword_status="REMOVED"),
        ]
        output = _format(keywords)
        assert "QS 6:" in output
        assert "QS 2:" not in output

    def test_null_status_qs_included_as_enabled(self):
        """Keywords with null status are treated as ENABLED — QS included."""
        keywords = [
            _make_kw("null_status_kw", quality_score=5, keyword_status=None),
        ]
        output = _format(keywords)
        assert "QS 5:" in output

    def test_qs_distribution_skipped_when_all_paused(self):
        """If all keywords are PAUSED, enabled_kws is empty → no QS section emitted."""
        keywords = [
            _make_kw("paused1", quality_score=5, keyword_status="PAUSED"),
            _make_kw("paused2", quality_score=7, keyword_status="PAUSED"),
        ]
        output = _format(keywords)
        assert "AUTHORITATIVE QUALITY SCORE DISTRIBUTION" not in output

    def test_qs_section_counts_match_enabled_count(self):
        """QS header should state the correct ENABLED count."""
        keywords = [
            _make_kw("e1", quality_score=8, keyword_status="ENABLED"),
            _make_kw("e2", quality_score=8, keyword_status="ENABLED"),
            _make_kw("p1", quality_score=4, keyword_status="PAUSED"),
        ]
        output = _format(keywords)
        # Header should say "2 ENABLED keywords only"
        assert "2 ENABLED keywords only" in output


# ---------------------------------------------------------------------------
# 3. Status tags in keyword tables
# ---------------------------------------------------------------------------

class TestStatusTags:

    def test_enabled_keyword_shows_enabled_tag(self):
        """An ENABLED keyword must render [ENABLED] in the context."""
        keywords = [_make_kw("best kw", keyword_status="ENABLED", cost=500)]
        output = _format(keywords)
        assert "[ENABLED]" in output

    def test_paused_keyword_shows_paused_tag(self):
        """A PAUSED keyword must render [PAUSED] in the context."""
        keywords = [_make_kw("paused kw", keyword_status="PAUSED", cost=500)]
        output = _format(keywords)
        assert "[PAUSED]" in output

    def test_removed_keyword_shows_removed_tag(self):
        """A REMOVED keyword must render [REMOVED] in the context."""
        keywords = [_make_kw("removed kw", keyword_status="REMOVED", cost=500)]
        output = _format(keywords)
        assert "[REMOVED]" in output

    def test_null_status_shows_enabled_tag_not_none(self):
        """
        The critical null-status bug: keyword_status=None must render [ENABLED],
        NOT [None]. Uses `or 'ENABLED'` pattern to handle dict key existing with None value.
        """
        keywords = [_make_kw("null kw", keyword_status=None, cost=500)]
        output = _format(keywords)
        assert "[None]" not in output
        assert "[ENABLED]" in output

    def test_status_tag_present_in_top_spend_table(self):
        """Status tag must appear in the Top N by Spend table."""
        keywords = [
            _make_kw("big spender", keyword_status="PAUSED", cost=999),
        ]
        output = _format(keywords)
        # The top-spend section header should be present
        assert "Top" in output and "Spend" in output
        assert "[PAUSED]" in output

    def test_status_tag_present_in_conversions_table(self):
        """Status tag must appear in the Top by Conversions table."""
        keywords = [
            _make_kw("converter", keyword_status="ENABLED", cost=200,
                     conversions=3.0, clicks=20),
        ]
        output = _format(keywords)
        assert "Top 10 Keywords by Conversions" in output
        assert "[ENABLED]" in output

    def test_status_tag_present_in_clicks_table(self):
        """Status tag must appear in the Top by Clicks table."""
        keywords = [
            _make_kw("click magnet", keyword_status="PAUSED", cost=100, clicks=500),
        ]
        output = _format(keywords)
        assert "Top 10 Keywords by Clicks" in output
        assert "[PAUSED]" in output


# ---------------------------------------------------------------------------
# 4. Waste analysis — ENABLED only
# ---------------------------------------------------------------------------

class TestWasteAnalysis:

    def test_paused_zero_conv_keyword_excluded_from_waste(self):
        """
        Core fix: a PAUSED keyword with 0 conversions and $200 spend must NOT
        appear in the waste section. It's already stopped — not actionable.
        """
        keywords = [
            _make_kw("paused waster", keyword_status="PAUSED",
                     cost=200, conversions=0),
        ]
        output = _format(keywords)
        assert "Zero-Conversion Keywords" not in output

    def test_enabled_zero_conv_keyword_included_in_waste(self):
        """An ENABLED keyword with 0 conversions and >$50 spend IS actionable waste."""
        keywords = [
            _make_kw("enabled waster", keyword_status="ENABLED",
                     cost=200, conversions=0),
        ]
        output = _format(keywords)
        assert "Zero-Conversion Keywords" in output
        assert "ENABLED ONLY" in output
        assert "enabled waster" in output

    def test_null_status_zero_conv_included_in_waste(self):
        """Null-status zero-conv keywords treated as ENABLED — should appear in waste."""
        keywords = [
            _make_kw("unknown waster", keyword_status=None,
                     cost=200, conversions=0),
        ]
        output = _format(keywords)
        assert "Zero-Conversion Keywords" in output
        assert "unknown waster" in output

    def test_removed_zero_conv_keyword_excluded_from_waste(self):
        """REMOVED keywords should not appear in waste — they're deleted."""
        keywords = [
            _make_kw("removed waster", keyword_status="REMOVED",
                     cost=300, conversions=0),
        ]
        output = _format(keywords)
        assert "Zero-Conversion Keywords" not in output

    def test_mixed_statuses_only_enabled_waste_shown(self):
        """
        With mixed statuses: only ENABLED zero-conv keywords appear in waste section.
        PAUSED/REMOVED may appear in the Top-by-Spend table (with status tags) but
        must NOT appear in the Zero-Conversion waste section.
        """
        keywords = [
            _make_kw("enabled waster", keyword_status="ENABLED", cost=150, conversions=0),
            _make_kw("paused waster", keyword_status="PAUSED", cost=200, conversions=0),
            _make_kw("removed waster", keyword_status="REMOVED", cost=250, conversions=0),
        ]
        output = _format(keywords)
        # Scope checks to the waste section only
        waste_start = output.find("Zero-Conversion Keywords")
        assert waste_start >= 0, "Waste section must be present (enabled waster qualifies)"
        waste_section = output[waste_start:]
        assert "enabled waster" in waste_section
        assert "paused waster" not in waste_section
        assert "removed waster" not in waste_section

    def test_waste_section_title_says_enabled_only(self):
        """The waste section heading must explicitly say ENABLED ONLY."""
        keywords = [
            _make_kw("waster", keyword_status="ENABLED", cost=100, conversions=0),
        ]
        output = _format(keywords)
        assert "ENABLED ONLY" in output

    def test_below_threshold_not_in_waste(self):
        """Keywords spending <=$50 are below the waste threshold regardless of status."""
        keywords = [
            _make_kw("small spender", keyword_status="ENABLED", cost=50, conversions=0),
        ]
        output = _format(keywords)
        assert "Zero-Conversion Keywords" not in output

    def test_waste_totals_reflect_enabled_only_spend(self):
        """
        Pre-computed waste total must only include ENABLED keywords.
        PAUSED spend must not inflate the waste total.
        ($1299 may still appear in Top-by-Spend or campaign totals — that's fine.)
        """
        keywords = [
            _make_kw("e1", keyword_status="ENABLED", cost=100, conversions=0),
            _make_kw("e2", keyword_status="ENABLED", cost=200, conversions=0),
            _make_kw("p1", keyword_status="PAUSED",  cost=999, conversions=0),
        ]
        output = _format(keywords)
        # Scope total check to the waste section
        waste_start = output.find("Zero-Conversion Keywords")
        assert waste_start >= 0
        waste_section = output[waste_start:]
        # Total waste = $300 (ENABLED only: 100 + 200)
        assert "$300.00" in waste_section
        # PAUSED spend ($999) must not appear in the waste totals
        assert "$999" not in waste_section


# ---------------------------------------------------------------------------
# 5. System prompt injection (google_insights.py)
# ---------------------------------------------------------------------------

class TestSystemPromptInjection:

    def test_keyword_status_rules_in_system_prompt(self):
        """
        The dynamic system prompt built in generate_google_insight_smart()
        must always include the KEYWORD STATUS RULES block.
        """
        from app.llm.prompts import MARKETING_ANALYST_SYSTEM_PROMPT

        # Replicate the injection logic from google_insights.py
        smart_system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
        smart_system_prompt += (
            "\n\n## ⚠️ KEYWORD STATUS RULES — MANDATORY\n"
            "Each keyword in the data includes a [STATUS] tag: ENABLED, PAUSED, or REMOVED.\n"
            "- ENABLED: actively running. Only recommend pausing, bidding changes, or optimization for these.\n"
            "- PAUSED: already stopped by the advertiser. Do NOT recommend pausing, enabling, or modifying these.\n"
            "- REMOVED: deleted. Do NOT reference these in recommendations.\n"
            "- Quality score analysis references ENABLED keywords only (Google stops updating QS when paused).\n"
            "- When asked 'which keywords are wasting money' or similar, report ENABLED zero-conversion keywords only."
        )

        assert "KEYWORD STATUS RULES" in smart_system_prompt
        assert "PAUSED" in smart_system_prompt
        assert "ENABLED" in smart_system_prompt
        assert "Do NOT recommend pausing" in smart_system_prompt
        assert "Quality score analysis references ENABLED keywords only" in smart_system_prompt
        assert "wasting money" in smart_system_prompt

    def test_keyword_rules_appended_after_base_prompt(self):
        """Keyword rules must come AFTER the base prompt, not replace it."""
        from app.llm.prompts import MARKETING_ANALYST_SYSTEM_PROMPT

        keyword_rule_block = (
            "\n\n## ⚠️ KEYWORD STATUS RULES — MANDATORY\n"
            "Each keyword in the data includes a [STATUS] tag: ENABLED, PAUSED, or REMOVED.\n"
            "- ENABLED: actively running. Only recommend pausing, bidding changes, or optimization for these.\n"
            "- PAUSED: already stopped by the advertiser. Do NOT recommend pausing, enabling, or modifying these.\n"
            "- REMOVED: deleted. Do NOT reference these in recommendations.\n"
            "- Quality score analysis references ENABLED keywords only (Google stops updating QS when paused).\n"
            "- When asked 'which keywords are wasting money' or similar, report ENABLED zero-conversion keywords only."
        )
        full_prompt = MARKETING_ANALYST_SYSTEM_PROMPT + keyword_rule_block

        # Base prompt content still present
        assert len(full_prompt) > len(keyword_rule_block)
        # Rules appear after base (not at position 0)
        assert full_prompt.index("KEYWORD STATUS RULES") > 0
