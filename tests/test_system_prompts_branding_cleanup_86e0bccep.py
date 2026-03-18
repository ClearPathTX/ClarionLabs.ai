"""
Tests for task 86e0bccep — AI Analyst: System Prompts & Branding Cleanup.

Verifies all 6 acceptance criteria:
  1. All "ClearPath" references replaced with "ClarionLabs"
  2. Google Ads prompt includes data isolation rules matching Meta/cross-platform
  3. No real facility names in system prompts — replaced with generic examples
  4. Website builder prompts separated from marketing analyst prompts file
  5. CreativeAnalyzer uses org industry field instead of hardcoded string
  6. System prompt includes guidance for change_events, ads_performance,
     geographic_performance, and conversion_actions

Files tested:
  app/llm/prompts.py
  app/llm/website_builder_prompts.py
  app/llm/creative_analyzer.py
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-prompt-cleanup-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import inspect
import pytest
from unittest.mock import MagicMock, patch

from app.llm.prompts import (
    MARKETING_ANALYST_SYSTEM_PROMPT,
    META_ANALYST_SYSTEM_PROMPT,
    CROSS_PLATFORM_SYSTEM_PROMPT,
)


# ===========================================================================
# Issue 1 — ClearPath → ClarionLabs branding
# ===========================================================================
class TestBrandingCleanup:
    """All system prompts must use ClarionLabs branding, not ClearPath."""

    def test_marketing_prompt_no_clearpath(self):
        assert "ClearPath" not in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "MARKETING_ANALYST_SYSTEM_PROMPT still contains 'ClearPath'"
        )

    def test_marketing_prompt_has_clarionlabs(self):
        assert "ClarionLabs" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "MARKETING_ANALYST_SYSTEM_PROMPT must reference 'ClarionLabs'"
        )

    def test_meta_prompt_no_clearpath(self):
        assert "ClearPath" not in META_ANALYST_SYSTEM_PROMPT

    def test_cross_platform_prompt_no_clearpath(self):
        assert "ClearPath" not in CROSS_PLATFORM_SYSTEM_PROMPT

    def test_prompts_module_no_clearpath(self):
        """Whole module must be free of the old brand name."""
        import app.llm.prompts as prompts_mod
        source = inspect.getsource(prompts_mod)
        assert "ClearPath" not in source, (
            "app/llm/prompts.py still contains 'ClearPath' somewhere"
        )


# ===========================================================================
# Issue 2 — Data isolation rules in Google Ads prompt
# ===========================================================================
class TestDataIsolationRules:
    """MARKETING_ANALYST_SYSTEM_PROMPT must have the same isolation rules
    as the Meta and cross-platform prompts."""

    DATA_ISOLATION_MARKER = "DATA ISOLATION RULES"

    def test_marketing_prompt_has_isolation_rules(self):
        assert self.DATA_ISOLATION_MARKER in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "Google Ads system prompt is missing DATA ISOLATION RULES section"
        )

    def test_meta_prompt_has_isolation_rules(self):
        assert self.DATA_ISOLATION_MARKER in META_ANALYST_SYSTEM_PROMPT

    def test_cross_platform_prompt_has_isolation_rules(self):
        assert self.DATA_ISOLATION_MARKER in CROSS_PLATFORM_SYSTEM_PROMPT

    def test_marketing_prompt_never_reference_other_facilities(self):
        assert "NEVER mention" in MARKETING_ANALYST_SYSTEM_PROMPT

    def test_marketing_prompt_only_discuss_provided_data(self):
        assert "ONLY discuss the specific account" in MARKETING_ANALYST_SYSTEM_PROMPT

    def test_marketing_prompt_violation_warning(self):
        """Should have the same stern violation warning as Meta/cross-platform."""
        assert "VIOLATION OF THESE RULES IS UNACCEPTABLE" in MARKETING_ANALYST_SYSTEM_PROMPT


# ===========================================================================
# Issue 3 — No hardcoded real facility names
# ===========================================================================
class TestNoHardcodedFacilityNames:
    """Real facility names must not appear anywhere in system prompts.
    The key rule: facility names must never be used as OUTPUT EXAMPLES
    (table rows, 'good response' blocks, ad group name examples, etc.).
    They must not appear anywhere in the full prompts module source."""

    REAL_FACILITY_NAMES = [
        "Forward Recovery",
        "Golden Road Recovery",
        "Wellness Haven",
        "Flagler",
        "Spark to Recovery",
        "Quest Behavioral Health",
        "Stone River",
        "Crossroads",
        "New Beginnings",
        "Maple Moon",
    ]

    @pytest.mark.parametrize("facility", REAL_FACILITY_NAMES)
    def test_full_prompts_module_no_facility(self, facility):
        """No real client name should appear anywhere in the prompts module."""
        import app.llm.prompts as prompts_mod
        source = inspect.getsource(prompts_mod)
        assert facility not in source, (
            f"app/llm/prompts.py still contains real client name: '{facility}'"
        )

    def test_marketing_prompt_uses_generic_table_example(self):
        """Table example must use a generic placeholder, not a real name."""
        assert "[Facility Name]" in MARKETING_ANALYST_SYSTEM_PROMPT or \
               "[Example Facility]" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "MARKETING_ANALYST_SYSTEM_PROMPT must use generic placeholder in table example"
        )

    def test_meta_prompt_uses_generic_good_response_example(self):
        """Good-response example must use a generic facility placeholder."""
        assert "[Example Facility]" in META_ANALYST_SYSTEM_PROMPT or \
               "[Facility]" in META_ANALYST_SYSTEM_PROMPT, (
            "META_ANALYST_SYSTEM_PROMPT must use generic placeholder in example response"
        )

    def test_forward_recovery_gone_from_marketing_prompt(self):
        assert "Forward Recovery" not in MARKETING_ANALYST_SYSTEM_PROMPT

    def test_forward_recovery_gone_from_meta_prompt(self):
        assert "Forward Recovery" not in META_ANALYST_SYSTEM_PROMPT

    def test_forward_recovery_gone_from_cross_platform_prompt(self):
        assert "Forward Recovery" not in CROSS_PLATFORM_SYSTEM_PROMPT


# ===========================================================================
# Issue 4 — Website builder prompts separated into their own module
# ===========================================================================
class TestWebsiteBuilderSeparation:
    """Website builder prompts must live in website_builder_prompts.py,
    NOT in prompts.py."""

    def test_prompts_module_has_no_website_builder_system_prompt(self):
        import app.llm.prompts as prompts_mod
        assert not hasattr(prompts_mod, "WEBSITE_BUILDER_SYSTEM_PROMPT"), (
            "WEBSITE_BUILDER_SYSTEM_PROMPT should be removed from prompts.py"
        )

    def test_prompts_module_has_no_section_generation_prompt(self):
        import app.llm.prompts as prompts_mod
        assert not hasattr(prompts_mod, "SECTION_GENERATION_PROMPT")

    def test_prompts_module_has_no_page_generation_prompt(self):
        import app.llm.prompts as prompts_mod
        assert not hasattr(prompts_mod, "PAGE_GENERATION_PROMPT")

    def test_website_builder_module_exists(self):
        """Dedicated module must be importable."""
        from app.llm import website_builder_prompts  # noqa: F401

    def test_website_builder_module_has_system_prompt(self):
        from app.llm.website_builder_prompts import WEBSITE_BUILDER_SYSTEM_PROMPT
        assert len(WEBSITE_BUILDER_SYSTEM_PROMPT) > 100

    def test_website_builder_module_has_helper_functions(self):
        from app.llm import website_builder_prompts
        for fn in ("build_section_prompt", "build_page_prompt",
                   "build_preview_prompt", "build_custom_section_prompt",
                   "build_project_prompt"):
            assert hasattr(website_builder_prompts, fn), (
                f"website_builder_prompts.py is missing function: {fn}"
            )

    def test_website_builder_no_nonexistent_nextjs_version(self):
        """'Next.js 16' doesn't exist — must be corrected to 15."""
        from app.llm.website_builder_prompts import WEBSITE_BUILDER_SYSTEM_PROMPT
        assert "Next.js 16" not in WEBSITE_BUILDER_SYSTEM_PROMPT, (
            "website_builder_prompts.py still references nonexistent 'Next.js 16'"
        )

    def test_website_builder_references_nextjs_15(self):
        from app.llm.website_builder_prompts import WEBSITE_BUILDER_SYSTEM_PROMPT
        assert "Next.js 15" in WEBSITE_BUILDER_SYSTEM_PROMPT

    def test_build_section_prompt_returns_formatted_string(self):
        from app.llm.website_builder_prompts import build_section_prompt
        result = build_section_prompt("hero", {"heading": "Welcome"})
        assert "hero" in result
        assert "Welcome" in result

    def test_build_page_prompt_returns_formatted_string(self):
        from app.llm.website_builder_prompts import build_page_prompt
        result = build_page_prompt(
            "Home", "/", [{"type": "hero"}],
            {"title": "Home Page", "description": "Test"}
        )
        assert "Home" in result
        assert "hero" in result


# ===========================================================================
# Issue 5 — CreativeAnalyzer uses org industry, not hardcoded string
# ===========================================================================
class TestCreativeAnalyzerIndustryParam:
    """CreativeAnalyzer must accept an industry param and use it in all prompts."""

    def test_init_accepts_industry_param(self):
        sig = inspect.signature(__import__(
            "app.llm.creative_analyzer", fromlist=["CreativeAnalyzer"]
        ).CreativeAnalyzer.__init__)
        assert "industry" in sig.parameters, (
            "CreativeAnalyzer.__init__ must accept an 'industry' parameter"
        )

    def test_default_industry_is_behavioral_health(self):
        sig = inspect.signature(__import__(
            "app.llm.creative_analyzer", fromlist=["CreativeAnalyzer"]
        ).CreativeAnalyzer.__init__)
        default = sig.parameters["industry"].default
        assert default == "behavioral health", (
            f"Default industry should be 'behavioral health', got: '{default}'"
        )

    def test_source_uses_self_industry_not_hardcoded(self):
        from app.llm import creative_analyzer
        source = inspect.getsource(creative_analyzer)
        assert "behavioral health/addiction treatment facility" not in source, (
            "creative_analyzer.py still has hardcoded 'behavioral health/addiction treatment facility'"
        )

    def test_source_uses_self_industry_variable(self):
        from app.llm import creative_analyzer
        source = inspect.getsource(creative_analyzer)
        assert "self.industry" in source

    def test_analyze_creative_prompt_uses_industry(self):
        """The industry string is injected into the analyze_creative prompt."""
        from app.llm import creative_analyzer
        source = inspect.getsource(creative_analyzer.CreativeAnalyzer.analyze_creative)
        assert "self.industry" in source

    def test_compare_creatives_prompt_uses_industry(self):
        from app.llm import creative_analyzer
        source = inspect.getsource(creative_analyzer.CreativeAnalyzer.compare_creatives)
        assert "self.industry" in source

    def test_quick_score_prompt_uses_industry(self):
        from app.llm import creative_analyzer
        source = inspect.getsource(creative_analyzer.CreativeAnalyzer.quick_score)
        assert "self.industry" in source

    def test_custom_industry_stored_on_instance(self):
        from app.llm.creative_analyzer import CreativeAnalyzer
        with patch("app.llm.creative_analyzer.Anthropic"):
            analyzer = CreativeAnalyzer(industry="mental health")
            assert analyzer.industry == "mental health"

    def test_behavioral_health_industry_is_default_on_instance(self):
        from app.llm.creative_analyzer import CreativeAnalyzer
        with patch("app.llm.creative_analyzer.Anthropic"):
            analyzer = CreativeAnalyzer()
            assert analyzer.industry == "behavioral health"

    def test_meta_analyst_api_passes_industry_to_analyzer(self):
        """meta_analyst_api.py must read ctx.organization.industry and pass it."""
        import app.routes.meta_analyst_api as api_mod
        source = inspect.getsource(api_mod)
        assert "organization.industry" in source, (
            "meta_analyst_api.py must read org.industry from TenantContext"
        )
        assert "CreativeAnalyzer(industry=" in source, (
            "meta_analyst_api.py must pass industry= to CreativeAnalyzer"
        )

    def test_meta_analyst_api_has_fallback_to_behavioral_health(self):
        import app.routes.meta_analyst_api as api_mod
        source = inspect.getsource(api_mod)
        assert '"behavioral health"' in source or "'behavioral health'" in source, (
            "meta_analyst_api.py must fall back to 'behavioral health' when org.industry is None"
        )


# ===========================================================================
# Issue 6 — Missing prompt guidance sections
# ===========================================================================
class TestMissingPromptGuidance:
    """MARKETING_ANALYST_SYSTEM_PROMPT must contain guidance for all four
    data types that llm_service may inject into context."""

    def test_has_change_events_section(self):
        assert "change_events" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "No guidance for change_events in MARKETING_ANALYST_SYSTEM_PROMPT"
        )

    def test_change_events_mentions_timeline(self):
        assert "timeline" in MARKETING_ANALYST_SYSTEM_PROMPT.lower()

    def test_has_ads_performance_section(self):
        assert "ads_performance" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "No guidance for ads_performance in MARKETING_ANALYST_SYSTEM_PROMPT"
        )

    def test_ads_performance_distinguishes_from_ad_group(self):
        """Must clarify ads_performance is ad-level, not ad-group-level."""
        assert "ad-level" in MARKETING_ANALYST_SYSTEM_PROMPT or \
               "ad level" in MARKETING_ANALYST_SYSTEM_PROMPT.lower()

    def test_has_geographic_performance_section(self):
        assert "geographic_performance" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "No guidance for geographic_performance in MARKETING_ANALYST_SYSTEM_PROMPT"
        )

    def test_geographic_performance_mentions_location_exclusion(self):
        assert "location exclusion" in MARKETING_ANALYST_SYSTEM_PROMPT.lower() or \
               "exclusion" in MARKETING_ANALYST_SYSTEM_PROMPT.lower()

    def test_has_conversion_actions_section(self):
        assert "conversion_actions" in MARKETING_ANALYST_SYSTEM_PROMPT, (
            "No guidance for conversion_actions in MARKETING_ANALYST_SYSTEM_PROMPT"
        )

    def test_conversion_actions_differentiates_action_types(self):
        """Must tell Claude not to aggregate all conversion actions together."""
        assert "separately" in MARKETING_ANALYST_SYSTEM_PROMPT.lower() or \
               "each one" in MARKETING_ANALYST_SYSTEM_PROMPT.lower()

    def test_conversion_actions_ranks_by_value(self):
        """Must guide Claude on business value ordering (calls > form fills)."""
        assert "calls" in MARKETING_ANALYST_SYSTEM_PROMPT.lower() and \
               "form" in MARKETING_ANALYST_SYSTEM_PROMPT.lower()

    def test_all_four_guidance_sections_present(self):
        """Consolidated check — all four data types must have guidance."""
        missing = []
        for section in ("change_events", "ads_performance",
                        "geographic_performance", "conversion_actions"):
            if section not in MARKETING_ANALYST_SYSTEM_PROMPT:
                missing.append(section)
        assert not missing, f"Missing guidance for: {missing}"
