"""
Tests for Meta JSONB schema validation.

Covers:
- Valid actions/conversions/video data passes validation
- Malformed data is caught and logged (not silently stored)
- extract_leads_from_actions returns correct counts with priority ordering
- Edge cases: None, empty list, mixed valid/invalid, dict format, int coercion
"""
import pytest
from unittest.mock import patch

from app.schemas.meta_jsonb import (
    MetaActionItem,
    MetaVideoMetricItem,
    validate_actions,
    validate_video_metrics,
    validate_insights_jsonb,
    extract_leads_from_actions,
    LEAD_ACTION_TYPES,
)


# =============================================================================
# MetaActionItem schema tests
# =============================================================================

class TestMetaActionItem:
    def test_valid_action(self):
        item = MetaActionItem(action_type="lead", value="3")
        assert item.action_type == "lead"
        assert item.value == "3"

    def test_int_value_coerced_to_str(self):
        """Meta sometimes returns value as int instead of string."""
        item = MetaActionItem(action_type="lead", value=3)
        assert item.value == "3"

    def test_none_value_coerced_to_zero(self):
        item = MetaActionItem(action_type="lead", value=None)
        assert item.value == "0"

    def test_float_value_coerced(self):
        item = MetaActionItem(action_type="lead", value=3.5)
        assert item.value == "3.5"

    def test_missing_action_type_raises(self):
        with pytest.raises(Exception):
            MetaActionItem(value="3")

    def test_missing_value_raises(self):
        with pytest.raises(Exception):
            MetaActionItem(action_type="lead")


class TestMetaVideoMetricItem:
    def test_valid_video_metric(self):
        item = MetaVideoMetricItem(action_type="video_view", value="150")
        assert item.action_type == "video_view"
        assert item.value == "150"

    def test_int_value_coerced(self):
        item = MetaVideoMetricItem(action_type="video_view", value=150)
        assert item.value == "150"


# =============================================================================
# validate_actions tests
# =============================================================================

class TestValidateActions:
    def test_none_returns_none(self):
        assert validate_actions(None) is None

    def test_valid_actions_list(self):
        data = [
            {"action_type": "lead", "value": "3"},
            {"action_type": "link_click", "value": "45"},
        ]
        result = validate_actions(data)
        assert result is not None
        assert len(result) == 2
        assert result[0]["action_type"] == "lead"
        assert result[0]["value"] == "3"

    def test_not_a_list_returns_none_and_warns(self):
        with patch("app.schemas.meta_jsonb.logger") as mock_logger:
            result = validate_actions("not a list", field_name="actions")
            assert result is None
            mock_logger.warning.assert_called_once()
            assert "expected list" in mock_logger.warning.call_args[0][0]

    def test_dict_instead_of_list_returns_none(self):
        result = validate_actions({"action_type": "lead", "value": "3"})
        assert result is None

    def test_item_not_dict_skipped(self):
        """Non-dict items in the list are skipped, valid ones kept."""
        data = [
            "bad_item",
            {"action_type": "lead", "value": "3"},
        ]
        with patch("app.schemas.meta_jsonb.logger"):
            result = validate_actions(data)
        assert len(result) == 1
        assert result[0]["action_type"] == "lead"

    def test_missing_action_type_skipped(self):
        data = [
            {"value": "3"},  # missing action_type
            {"action_type": "lead", "value": "5"},
        ]
        with patch("app.schemas.meta_jsonb.logger"):
            result = validate_actions(data)
        assert len(result) == 1
        assert result[0]["value"] == "5"

    def test_missing_value_skipped(self):
        data = [
            {"action_type": "lead"},  # missing value
            {"action_type": "click", "value": "10"},
        ]
        with patch("app.schemas.meta_jsonb.logger"):
            result = validate_actions(data)
        assert len(result) == 1
        assert result[0]["action_type"] == "click"

    def test_all_invalid_returns_none(self):
        data = [
            {"bad_key": "bad_value"},
            42,
            "string_item",
        ]
        with patch("app.schemas.meta_jsonb.logger"):
            result = validate_actions(data)
        assert result is None

    def test_empty_list_returns_none(self):
        result = validate_actions([])
        assert result is None

    def test_int_value_coerced_during_validation(self):
        """Meta API sometimes returns value as int — validation should handle it."""
        data = [{"action_type": "lead", "value": 7}]
        result = validate_actions(data)
        assert result[0]["value"] == "7"

    def test_extra_fields_preserved(self):
        """Meta sometimes includes extra keys like '1d_click' — shouldn't break."""
        data = [{"action_type": "lead", "value": "3", "1d_click": "2"}]
        result = validate_actions(data)
        assert result is not None
        assert result[0]["action_type"] == "lead"


# =============================================================================
# validate_video_metrics tests
# =============================================================================

class TestValidateVideoMetrics:
    def test_none_returns_none(self):
        assert validate_video_metrics(None) is None

    def test_valid_video_metrics(self):
        data = [{"action_type": "video_view", "value": "150"}]
        result = validate_video_metrics(data)
        assert len(result) == 1
        assert result[0]["action_type"] == "video_view"

    def test_invalid_item_skipped(self):
        data = [
            {"action_type": "video_view", "value": "150"},
            {"no_type": True},
        ]
        with patch("app.schemas.meta_jsonb.logger"):
            result = validate_video_metrics(data)
        assert len(result) == 1


# =============================================================================
# validate_insights_jsonb tests
# =============================================================================

class TestValidateInsightsJsonb:
    def test_validates_action_fields(self):
        data = {
            "actions": [{"action_type": "lead", "value": "3"}],
            "conversions": [{"action_type": "purchase", "value": "1"}],
        }
        result = validate_insights_jsonb(data)
        assert result["actions"][0]["action_type"] == "lead"
        assert result["conversions"][0]["action_type"] == "purchase"

    def test_validates_video_fields(self):
        data = {
            "video_play_actions": [{"action_type": "video_view", "value": "100"}],
            "video_thruplay": [{"action_type": "video_view", "value": "50"}],
        }
        result = validate_insights_jsonb(data)
        assert result["video_play_actions"][0]["value"] == "100"
        assert result["video_thruplay"][0]["value"] == "50"

    def test_missing_fields_not_in_output(self):
        """Only fields present in input appear in output."""
        data = {"actions": [{"action_type": "lead", "value": "3"}]}
        result = validate_insights_jsonb(data)
        assert "actions" in result
        assert "conversions" not in result
        assert "video_play_actions" not in result

    def test_empty_dict(self):
        result = validate_insights_jsonb({})
        assert result == {}

    def test_all_14_fields(self):
        """Smoke test that all 14 JSONB fields are recognized."""
        entry = [{"action_type": "test", "value": "1"}]
        data = {
            "actions": entry, "action_values": entry,
            "cost_per_action_type": entry, "conversions": entry,
            "conversion_values": entry, "video_play_actions": entry,
            "video_p25_watched": entry, "video_p50_watched": entry,
            "video_p75_watched": entry, "video_p100_watched": entry,
            "video_thruplay": entry, "video_avg_time_watched": entry,
            "video_continuous_2sec": entry, "cost_per_thruplay": entry,
        }
        result = validate_insights_jsonb(data)
        assert len(result) == 14


# =============================================================================
# extract_leads_from_actions tests
# =============================================================================

class TestExtractLeadsFromActions:
    def test_none_returns_zero(self):
        assert extract_leads_from_actions(None) == 0

    def test_empty_list_returns_zero(self):
        assert extract_leads_from_actions([]) == 0

    def test_basic_lead(self):
        actions = [{"action_type": "lead", "value": "3"}]
        assert extract_leads_from_actions(actions) == 3

    def test_leadgen_action(self):
        actions = [{"action_type": "leadgen", "value": "5"}]
        assert extract_leads_from_actions(actions) == 5

    def test_omni_lead_gen(self):
        actions = [{"action_type": "omni_lead_gen", "value": "2"}]
        assert extract_leads_from_actions(actions) == 2

    def test_grouped_lead(self):
        actions = [{"action_type": "onsite_conversion.lead_grouped", "value": "4"}]
        assert extract_leads_from_actions(actions) == 4

    def test_pixel_lead(self):
        actions = [{"action_type": "offsite_conversion.fb_pixel_lead", "value": "6"}]
        assert extract_leads_from_actions(actions) == 6

    def test_priority_order_lead_wins_over_grouped(self):
        """'lead' has higher priority than 'onsite_conversion.lead_grouped'."""
        actions = [
            {"action_type": "onsite_conversion.lead_grouped", "value": "10"},
            {"action_type": "lead", "value": "3"},
        ]
        assert extract_leads_from_actions(actions) == 3

    def test_priority_order_no_double_counting(self):
        """Even if multiple lead types exist, only the highest priority is returned."""
        actions = [
            {"action_type": "lead", "value": "5"},
            {"action_type": "onsite_conversion.lead_grouped", "value": "5"},
            {"action_type": "offsite_conversion.fb_pixel_lead", "value": "5"},
        ]
        assert extract_leads_from_actions(actions) == 5

    def test_no_lead_action_returns_zero(self):
        actions = [
            {"action_type": "link_click", "value": "100"},
            {"action_type": "post_engagement", "value": "50"},
        ]
        assert extract_leads_from_actions(actions) == 0

    def test_int_value_works(self):
        """Value stored as int instead of string."""
        actions = [{"action_type": "lead", "value": 7}]
        assert extract_leads_from_actions(actions) == 7

    def test_dict_format(self):
        """Some older data may be stored as dict instead of list."""
        actions = {"lead": "3", "link_click": "45"}
        assert extract_leads_from_actions(actions) == 3

    def test_dict_format_no_leads(self):
        actions = {"link_click": "45", "post_engagement": "20"}
        assert extract_leads_from_actions(actions) == 0

    def test_malformed_value_returns_zero(self):
        """Non-numeric value should not crash, returns 0."""
        actions = [{"action_type": "lead", "value": "not_a_number"}]
        assert extract_leads_from_actions(actions) == 0

    def test_mixed_valid_invalid_items(self):
        """Valid lead action mixed with garbage items."""
        actions = [
            "not_a_dict",
            {"action_type": "lead", "value": "4"},
        ]
        assert extract_leads_from_actions(actions) == 4

    def test_complete_registration_fallback(self):
        actions = [{"action_type": "complete_registration", "value": "2"}]
        assert extract_leads_from_actions(actions) == 2


# =============================================================================
# LEAD_ACTION_TYPES completeness
# =============================================================================

class TestLeadActionTypes:
    def test_all_known_types_present(self):
        """Ensure the priority list covers all known lead action types."""
        expected = {
            "lead", "onsite_conversion.lead_grouped", "onsite_web_lead",
            "offsite_conversion.fb_pixel_lead", "offline_conversion.lead",
            "omni_complete_registration", "complete_registration",
            "leadgen", "omni_lead_gen",
        }
        assert set(LEAD_ACTION_TYPES) == expected

    def test_lead_is_highest_priority(self):
        assert LEAD_ACTION_TYPES[0] == "lead"
