"""
Tests for task 86e0bccv0 — AI Analyst: Parser, Conversation Context & Cross-Platform Gaps

Covers the five acceptance criteria:
  1. _extract_interests() removed from MetaQueryParser
  2. ConversationContext tracks Google Ads customer IDs and campaign IDs
  3. Follow-up queries inherit Google Ads context from prior turns
  4. Cross-platform comparison returns a clear message for single-platform orgs
  5. Hardcoded facility names removed from meta_query_parser.py

Plus the helper improvements:
  6. is_conversational_query — no false positives, correct true positives
  7. detect_response_style — correctly detected and returned
"""

import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Stub optional packages not available in the test environment
# ---------------------------------------------------------------------------
_STUBS = [
    "prometheus_client",
    "opentelemetry",
    "opentelemetry.context",
    "opentelemetry.trace",
    "opentelemetry.sdk",
    "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export",
    "opentelemetry.sdk.resources",
    "opentelemetry.exporter",
    "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto",
    "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation",
    "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _s in _STUBS:
    if _s not in sys.modules:
        sys.modules[_s] = MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-86e0bccv0-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import pytest  # noqa: E402


# ===========================================================================
# AC1 — _extract_interests() removed from MetaQueryParser
# ===========================================================================

class TestExtractInterestsRemoved:
    """MetaQueryParser must not have a broken _extract_interests() no-op."""

    def test_meta_query_parser_has_no_extract_interests(self):
        """_extract_interests was a no-op that returned [] unconditionally; it must be gone."""
        from app.llm.meta_query_parser import MetaQueryParser
        parser = MetaQueryParser()
        assert not hasattr(parser, "_extract_interests"), (
            "_extract_interests() still exists — it was a no-op and should have been removed"
        )

    def test_meta_query_parser_still_works_without_it(self):
        """MetaQueryParser core methods still function after removal."""
        from app.llm.meta_query_parser import MetaQueryParser
        parser = MetaQueryParser()
        from app.llm.meta_query_parser import Platform
        assert parser.detect_platform("how are my facebook ads doing?") == Platform.META
        assert parser.detect_platform("compare google vs meta") == Platform.BOTH


# ===========================================================================
# AC2 — ConversationContext tracks Google Ads IDs
# ===========================================================================

class TestConversationContextGoogleAdsFields:
    """ConversationContext must have last_customer_ids and last_campaign_ids."""

    def _make_context(self, **kwargs):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext(**kwargs)

    def test_last_customer_ids_field_exists_with_empty_default(self):
        ctx = self._make_context()
        assert hasattr(ctx, "last_customer_ids")
        assert ctx.last_customer_ids == []

    def test_last_campaign_ids_field_exists_with_empty_default(self):
        ctx = self._make_context()
        assert hasattr(ctx, "last_campaign_ids")
        assert ctx.last_campaign_ids == []

    def test_has_context_true_when_customer_ids_set(self):
        ctx = self._make_context(last_customer_ids=["3362544966"])
        assert ctx.has_context() is True

    def test_has_context_true_when_campaign_ids_set(self):
        ctx = self._make_context(last_campaign_ids=[22396777377])
        assert ctx.has_context() is True

    def test_has_context_false_when_only_google_fields_empty(self):
        """Confirm no regression — empty Google fields alone don't trigger has_context."""
        ctx = self._make_context()
        assert ctx.has_context() is False

    def test_to_dict_includes_customer_ids(self):
        ctx = self._make_context(last_customer_ids=["3362544966"])
        d = ctx.to_dict()
        assert "last_customer_ids" in d
        assert d["last_customer_ids"] == ["3362544966"]

    def test_to_dict_includes_campaign_ids(self):
        ctx = self._make_context(last_campaign_ids=[22396777377, 22687149356])
        d = ctx.to_dict()
        assert "last_campaign_ids" in d
        assert d["last_campaign_ids"] == [22396777377, 22687149356]


# ===========================================================================
# AC3 — build_data_summary captures Google Ads IDs for follow-up scoping
# ===========================================================================

class TestBuildDataSummaryGoogleAdsIds:
    """
    ConversationContextExtractor.build_data_summary() must capture
    customer_ids and campaign_ids from campaign_performance so follow-up
    queries can re-use the same scope.
    """

    def _build(self, data):
        from app.llm.conversation_context import ConversationContextExtractor
        return ConversationContextExtractor.build_data_summary(data)

    def test_captures_campaign_ids_from_campaign_performance(self):
        data = {
            "campaign_performance": [
                {"campaign_id": 22396777377, "customer_id": 3362544966, "campaign_name": "Competitor"},
                {"campaign_id": 22687149356, "customer_id": 3362544966, "campaign_name": "Search"},
            ]
        }
        summary = self._build(data)
        assert "campaign_ids" in summary
        assert set(summary["campaign_ids"]) == {22396777377, 22687149356}

    def test_captures_customer_ids_from_campaign_performance(self):
        data = {
            "campaign_performance": [
                {"campaign_id": 22396777377, "customer_id": 3362544966, "campaign_name": "Competitor"},
            ]
        }
        summary = self._build(data)
        assert "customer_ids" in summary
        assert summary["customer_ids"] == ["3362544966"]

    def test_campaign_performance_takes_priority_over_ad_group(self):
        """campaign_performance sets campaign_ids first; ad_group_performance must not overwrite."""
        data = {
            "campaign_performance": [
                {"campaign_id": 111, "customer_id": 999, "campaign_name": "Camp A"},
            ],
            "ad_group_performance": [
                {"campaign_id": 222, "customer_id": 888, "campaign_name": "Camp B"},
            ],
        }
        summary = self._build(data)
        # campaign_ids set from campaign_performance — must be 111, not 222
        assert summary["campaign_ids"] == [111]
        assert summary["customer_ids"] == ["999"]

    def test_no_campaign_performance_returns_no_google_ids(self):
        summary = self._build({"keyword_performance": []})
        assert "campaign_ids" not in summary
        assert "customer_ids" not in summary

    def test_missing_customer_id_rows_are_skipped(self):
        data = {
            "campaign_performance": [
                {"campaign_id": 111, "campaign_name": "No customer_id row"},  # missing customer_id
                {"campaign_id": 222, "customer_id": 3362544966, "campaign_name": "Has customer_id"},
            ]
        }
        summary = self._build(data)
        assert summary["customer_ids"] == ["3362544966"]


# ===========================================================================
# AC4 — Cross-platform comparison: single-platform early return
# ===========================================================================

class TestCrossPlatformSinglePlatformGuard:
    """
    generate_cross_platform_insight() must return a clear message when
    the org only has one platform connected, without fetching any data.
    """

    def _run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def _make_mixin_with_platforms(self, has_meta: bool, has_google: bool):
        """Build a CrossPlatformInsightsMixin with mocked facility_matcher."""
        from app.llm.cross_platform_insights import CrossPlatformInsightsMixin

        mixin = CrossPlatformInsightsMixin.__new__(CrossPlatformInsightsMixin)

        mock_matcher = MagicMock()
        mock_matcher.get_all_meta_accounts.return_value = (
            [{"account_id": "823482156921775", "name": "Wellness Haven"}] if has_meta else []
        )
        mock_matcher.get_available_google_accounts.return_value = (
            [{"customer_id": "3362544966", "name": "Wellness Haven"}] if has_google else []
        )
        mock_matcher.find_facilities_in_text = MagicMock(return_value=[])
        mock_matcher.match_meta_accounts = MagicMock(return_value=[])
        mock_matcher.match_facilities = MagicMock(return_value=[])
        mixin.facility_matcher = mock_matcher

        # Registry stub (needed by the method)
        mock_registry = MagicMock()
        mock_registry.find_facilities_in_text.return_value = []
        mixin._registry = mock_registry

        return mixin

    def test_google_only_org_returns_clear_message(self):
        mixin = self._make_mixin_with_platforms(has_meta=False, has_google=True)
        result = self._run(
            mixin.generate_cross_platform_insight(
                user_message="Compare my Google and Meta performance",
                organization_id="wh-org-uuid",
            )
        )
        response = result["response"]
        assert "Meta Ads" in response, "Message must name the missing platform"
        assert "Google Ads" in response, "Message must name the present platform"
        assert "cross-platform" in response.lower() or "comparison" in response.lower()

    def test_meta_only_org_returns_clear_message(self):
        mixin = self._make_mixin_with_platforms(has_meta=True, has_google=False)
        result = self._run(
            mixin.generate_cross_platform_insight(
                user_message="Compare my Google and Meta performance",
                organization_id="wh-org-uuid",
            )
        )
        response = result["response"]
        assert "Google Ads" in response, "Message must name the missing platform"
        assert "Meta Ads" in response, "Message must name the present platform"

    def test_no_data_fetch_attempted_for_single_platform_org(self):
        """The data fetcher must not be called when only one platform is connected."""
        mixin = self._make_mixin_with_platforms(has_meta=False, has_google=True)

        # data_fetcher should never be touched
        mock_fetcher = MagicMock()
        mock_fetcher.fetch_comprehensive_data = AsyncMock()
        mixin.data_fetcher = mock_fetcher

        self._run(
            mixin.generate_cross_platform_insight(
                user_message="Compare platforms",
                organization_id="wh-org-uuid",
            )
        )

        mock_fetcher.fetch_comprehensive_data.assert_not_called()

    def test_both_platforms_present_proceeds_past_guard(self):
        """When both platforms are connected, the guard must NOT early-return."""
        mixin = self._make_mixin_with_platforms(has_meta=True, has_google=True)

        # Attach a data_fetcher that raises to confirm we got past the guard
        mock_fetcher = MagicMock()
        mock_fetcher.fetch_comprehensive_data = AsyncMock(side_effect=RuntimeError("past-guard"))
        mixin.data_fetcher = mock_fetcher

        with pytest.raises(RuntimeError, match="past-guard"):
            self._run(
                mixin.generate_cross_platform_insight(
                    user_message="Compare platforms",
                    organization_id="wh-org-uuid",
                )
            )


# ===========================================================================
# AC5 — Hardcoded facility names removed from meta_query_parser
# ===========================================================================

class TestHardcodedFacilityNamesRemoved:
    """FACILITY_NAME_VARIATIONS and extract_facility_names must not exist."""

    def test_facility_name_variations_dict_removed(self):
        import app.llm.meta_query_parser as mqp
        assert not hasattr(mqp, "FACILITY_NAME_VARIATIONS"), (
            "FACILITY_NAME_VARIATIONS still exists — hardcoded facility names were not removed"
        )

    def test_extract_facility_names_function_removed(self):
        import app.llm.meta_query_parser as mqp
        assert not hasattr(mqp, "extract_facility_names"), (
            "extract_facility_names() still exists — hardcoded facility matching was not removed"
        )


# ===========================================================================
# is_conversational_query — correctness tests
# ===========================================================================

class TestIsConversationalQuery:
    """
    is_conversational_query() must:
    - Return False when there is no prior context (cold start)
    - Return True for clear reformatting/brevity follow-ups with context
    - Return False whenever a data signal is present (even in reformatting requests)
    - Return False when the parser detected an explicit facility
    - Return False when the parser has high-confidence data intent
    """

    def _ctx_with_data(self):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext(
            last_facilities=["Wellness Haven"],
            last_campaign_ids=[22396777377],
        )

    def _empty_ctx(self):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext()

    def _call(self, message, ctx, parsed=None):
        from app.llm.conversation_context import is_conversational_query
        return is_conversational_query(message, parsed, ctx)

    # --- True positives (should be conversational) ---

    def test_shorter_with_context_is_conversational(self):
        assert self._call("Can you make that shorter?", self._ctx_with_data()) is True

    def test_summarize_that_with_context_is_conversational(self):
        assert self._call("Summarize that", self._ctx_with_data()) is True

    def test_tldr_with_context_is_conversational(self):
        assert self._call("tldr", self._ctx_with_data()) is True

    def test_explain_that_with_context_is_conversational(self):
        assert self._call("Can you explain that?", self._ctx_with_data()) is True

    def test_bullet_points_with_context_is_conversational(self):
        assert self._call("Put that in bullet points", self._ctx_with_data()) is True

    # --- Cold start (must return False) ---

    def test_cold_start_returns_false(self):
        """Without prior context there is nothing to reference — must fetch data."""
        assert self._call("Can you make that shorter?", self._empty_ctx()) is False

    # --- Data signal overrides (must return False) ---

    def test_shorten_with_date_signal_is_not_conversational(self):
        """'shorter summary of last week's spend' needs new data."""
        assert self._call(
            "Give me a shorter summary of last week's spend",
            self._ctx_with_data()
        ) is False

    def test_simplify_with_cost_word_is_not_conversational(self):
        """'simplify that last response about cost' — 'cost' is a data signal."""
        assert self._call(
            "Can you simplify that last response about cost?",
            self._ctx_with_data()
        ) is False

    def test_shorten_with_campaign_keyword_is_not_conversational(self):
        assert self._call(
            "Shorter breakdown by campaign",
            self._ctx_with_data()
        ) is False

    # --- Parser signals (must return False) ---

    def test_parser_detected_facility_is_not_conversational(self):
        parsed = MagicMock()
        parsed.facilities = ["Forward Recovery"]
        parsed.intent = "performance"
        parsed.confidence = 0.9
        assert self._call("Summarize that for Forward Recovery", self._ctx_with_data(), parsed) is False

    def test_high_confidence_data_intent_is_not_conversational(self):
        parsed = MagicMock()
        parsed.facilities = []
        parsed.intent = "performance"
        parsed.confidence = 0.80
        assert self._call("Summarize that", self._ctx_with_data(), parsed) is False

    def test_low_confidence_data_intent_allows_conversational(self):
        """Below 0.75 confidence + no facility → still conversational if signal present."""
        parsed = MagicMock()
        parsed.facilities = []
        parsed.intent = "performance"
        parsed.confidence = 0.60
        assert self._call("Can you make that shorter?", self._ctx_with_data(), parsed) is True


# ===========================================================================
# detect_response_style — style hint extraction
# ===========================================================================

class TestDetectResponseStyle:
    """detect_response_style() must correctly identify brevity, format, tone requests."""

    def _call(self, message):
        from app.llm.conversation_context import detect_response_style
        return detect_response_style(message)

    def test_default_style_all_normal(self):
        result = self._call("How are my campaigns doing?")
        assert result == {"length": "normal", "format": "auto", "tone": "normal"}

    def test_shorter_sets_brief_length(self):
        assert self._call("Make it shorter")["length"] == "brief"

    def test_tldr_sets_brief_length(self):
        assert self._call("tl;dr")["length"] == "brief"

    def test_brief_sets_brief_length(self):
        assert self._call("Give me a brief summary")["length"] == "brief"

    def test_bullet_points_sets_bullets_format(self):
        assert self._call("Put that in bullet points")["format"] == "bullets"

    def test_list_it_out_sets_bullets_format(self):
        assert self._call("list them out")["format"] == "bullets"

    def test_simplify_sets_simple_tone(self):
        assert self._call("Can you simplify that?")["tone"] == "simple"

    def test_eli5_sets_simple_tone(self):
        assert self._call("eli5")["tone"] == "simple"

    def test_plain_english_sets_simple_tone(self):
        assert self._call("Explain in plain english")["tone"] == "simple"

    def test_combined_brief_and_bullets(self):
        result = self._call("Give me a brief bullet point summary")
        assert result["length"] == "brief"
        assert result["format"] == "bullets"


# ---------------------------------------------------------------------------
# 8. is_general_conversational_followup
# ---------------------------------------------------------------------------

class TestIsGeneralConversationalFollowup:
    """Tests for the broad conversational follow-up detector."""

    def _ctx_with_data(self):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext(
            last_facilities=["Wellness Haven"],
            last_campaign_ids=[22396777377],
            last_data_summary={"campaigns_shown": ["Campaign A", "Campaign B"], "campaign_count": 3},
        )

    def _ctx_no_data_summary(self):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext(
            last_facilities=["Wellness Haven"],
            last_campaign_ids=[22396777377],
        )

    def _empty_ctx(self):
        from app.llm.conversation_context import ConversationContext
        return ConversationContext()

    def _call(self, message, ctx):
        from app.llm.conversation_context import is_general_conversational_followup
        return is_general_conversational_followup(message, ctx)

    # --- True positives: should be detected as conversational follow-ups ---

    def test_what_campaigns_followup(self):
        assert self._call("what campaigns did you get this information from?", self._ctx_with_data()) is True

    def test_which_ones_performing_worst(self):
        assert self._call("which ones are performing the worst?", self._ctx_with_data()) is True

    def test_can_you_break_that_down(self):
        assert self._call("can you break that down?", self._ctx_with_data()) is True

    def test_break_down_with_campaign_keyword_blocked(self):
        """'campaign' is a data signal, so this gets blocked — correct behavior."""
        assert self._call("can you break that down by campaign?", self._ctx_with_data()) is False

    def test_why_is_that_high(self):
        assert self._call("why is that so high?", self._ctx_with_data()) is True

    def test_what_would_you_recommend(self):
        assert self._call("what would you recommend based on that?", self._ctx_with_data()) is True

    def test_thanks(self):
        assert self._call("thanks, that helps", self._ctx_with_data()) is True

    def test_explain_that(self):
        assert self._call("can you explain that differently?", self._ctx_with_data()) is True

    def test_where_did_you_get_that(self):
        assert self._call("where did you get that data?", self._ctx_with_data()) is True

    def test_tell_me_more(self):
        assert self._call("tell me more about those campaigns", self._ctx_with_data()) is True

    def test_based_on_this(self):
        assert self._call("based on this, what should we do?", self._ctx_with_data()) is True

    # --- False negatives: data signals should block conversational path ---

    def test_data_signal_blocks_spend(self):
        """Query with data signal 'spend' + 'last week' should NOT be conversational."""
        assert self._call("can you break that down by campaign spend last week?", self._ctx_with_data()) is False

    def test_data_signal_blocks_yesterday(self):
        assert self._call("what campaigns did you see yesterday?", self._ctx_with_data()) is False

    # --- Cold start: no data summary → False ---

    def test_no_data_summary_returns_false(self):
        assert self._call("what campaigns did you get this from?", self._ctx_no_data_summary()) is False

    def test_empty_context_returns_false(self):
        assert self._call("what campaigns did you get this from?", self._empty_ctx()) is False

    # --- Non-matching messages ---

    def test_plain_data_query_not_matched(self):
        """A plain data query with no follow-up signals should not match."""
        assert self._call("How are my Meta ads performing?", self._ctx_with_data()) is False
