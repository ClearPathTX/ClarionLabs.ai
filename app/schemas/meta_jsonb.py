"""
Pydantic schemas for Meta Ads JSONB fields.

Validates the structure of actions, conversions, and video metric data
stored in meta_ads_insights_daily and meta_ads_insights_demographics.

Meta's API returns these as arrays of objects:
    [{"action_type": "lead", "value": "3"}, {"action_type": "link_click", "value": "45"}]

Without validation, schema changes from Meta silently corrupt analytics.
"""
from typing import Any, Dict, List, Optional, Union

from loguru import logger
from pydantic import BaseModel, field_validator


class MetaActionItem(BaseModel):
    """Single action/conversion entry from Meta's API.

    Expected shape:
        {"action_type": "lead", "value": "3"}

    Meta returns `value` as a string, but occasionally as an int.
    We coerce to string for consistency.
    """
    action_type: str
    value: str

    @field_validator("value", mode="before")
    @classmethod
    def coerce_value_to_str(cls, v: Any) -> str:
        if v is None:
            return "0"
        return str(v)


class MetaVideoMetricItem(BaseModel):
    """Single video metric entry from Meta's API.

    Expected shape:
        {"action_type": "video_view", "value": "150"}

    Same structure as actions but used for video-specific metrics.
    """
    action_type: str
    value: str

    @field_validator("value", mode="before")
    @classmethod
    def coerce_value_to_str(cls, v: Any) -> str:
        if v is None:
            return "0"
        return str(v)


# ---------------------------------------------------------------------------
# Known lead action types in priority order.
# Meta reports the same lead under multiple action types — use FIRST match
# to avoid double-counting.
# ---------------------------------------------------------------------------
LEAD_ACTION_TYPES = [
    "lead",                                # Primary canonical lead action
    "onsite_conversion.lead_grouped",      # Grouped lead conversions
    "onsite_web_lead",                     # Web-based lead forms
    "offsite_conversion.fb_pixel_lead",    # Pixel-tracked leads
    "offline_conversion.lead",             # Offline/CRM imported leads
    "omni_complete_registration",          # Registration-based leads
    "complete_registration",               # Legacy registration action
    "leadgen",                             # Legacy leadgen action
    "omni_lead_gen",                       # Omni-channel lead gen
]


def validate_actions(data: Any, field_name: str = "actions") -> Optional[List[Dict[str, str]]]:
    """Validate a JSONB actions/conversions field against the expected schema.

    Returns the validated data as-is if valid, or None if the data is empty.
    Logs warnings for malformed entries but does NOT reject the entire list —
    individual bad items are skipped so partial data is still usable.

    Args:
        data: Raw JSONB value from the database or API response.
        field_name: Column name for logging context.

    Returns:
        List of validated action dicts, or None if empty/null.
    """
    if data is None:
        return None

    if not isinstance(data, list):
        logger.warning(
            f"Meta JSONB validation: {field_name} expected list, got {type(data).__name__}. "
            f"Data: {str(data)[:200]}"
        )
        return None

    validated = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] expected dict, "
                f"got {type(item).__name__}: {str(item)[:100]}"
            )
            continue

        if "action_type" not in item:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] missing 'action_type' key. "
                f"Keys present: {list(item.keys())}"
            )
            continue

        if "value" not in item:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] missing 'value' key for "
                f"action_type='{item.get('action_type')}'"
            )
            continue

        try:
            validated_item = MetaActionItem(**item)
            validated.append(validated_item.model_dump())
        except Exception as e:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] failed validation: {e}. "
                f"Data: {str(item)[:200]}"
            )
            continue

    return validated if validated else None


def validate_video_metrics(data: Any, field_name: str = "video_metric") -> Optional[List[Dict[str, str]]]:
    """Validate a JSONB video metrics field.

    Same structure as actions but logged separately for clarity.
    """
    if data is None:
        return None

    if not isinstance(data, list):
        logger.warning(
            f"Meta JSONB validation: {field_name} expected list, got {type(data).__name__}. "
            f"Data: {str(data)[:200]}"
        )
        return None

    validated = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] expected dict, "
                f"got {type(item).__name__}: {str(item)[:100]}"
            )
            continue

        if "action_type" not in item:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] missing 'action_type' key. "
                f"Keys present: {list(item.keys())}"
            )
            continue

        if "value" not in item:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] missing 'value' key for "
                f"action_type='{item.get('action_type')}'"
            )
            continue

        try:
            validated_item = MetaVideoMetricItem(**item)
            validated.append(validated_item.model_dump())
        except Exception as e:
            logger.warning(
                f"Meta JSONB validation: {field_name}[{i}] failed validation: {e}. "
                f"Data: {str(item)[:200]}"
            )
            continue

    return validated if validated else None


def validate_insights_jsonb(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate all JSONB fields in a Meta insights row before DB insertion.

    Takes a dict of column_name -> raw_value for the JSONB fields and returns
    validated versions. Use this at the ingestion boundary.

    Args:
        data: Dict with any of the 14 JSONB column names as keys.

    Returns:
        Dict with validated values (invalid entries stripped, warnings logged).
    """
    action_fields = [
        "actions", "action_values", "cost_per_action_type",
        "conversions", "conversion_values",
    ]
    video_fields = [
        "video_play_actions", "video_p25_watched", "video_p50_watched",
        "video_p75_watched", "video_p100_watched", "video_thruplay",
        "video_avg_time_watched", "video_continuous_2sec", "cost_per_thruplay",
    ]

    validated = {}
    for field in action_fields:
        if field in data:
            validated[field] = validate_actions(data[field], field_name=field)

    for field in video_fields:
        if field in data:
            validated[field] = validate_video_metrics(data[field], field_name=field)

    return validated


def extract_video_metric_value(jsonb_field: Any) -> float:
    """Extract the numeric value from a video metric JSONB field.

    Meta stores video metrics as action-type arrays:
        [{"action_type": "video_view", "value": "450"}]

    Sums all numeric values (some accounts report multiple entries).

    Args:
        jsonb_field: Raw JSONB value (list of dicts, or None).

    Returns:
        Float total (0.0 if field is None or malformed).
    """
    if not jsonb_field:
        return 0.0

    total = 0.0
    try:
        if isinstance(jsonb_field, list):
            for item in jsonb_field:
                if isinstance(item, dict):
                    try:
                        total += float(item.get("value", 0) or 0)
                    except (TypeError, ValueError):
                        pass
        elif isinstance(jsonb_field, dict):
            for v in jsonb_field.values():
                try:
                    total += float(v or 0)
                except (TypeError, ValueError):
                    pass
    except Exception as e:
        logger.warning(f"Error extracting video metric value: {e}")

    return total


def extract_leads_from_actions(actions: Any) -> int:
    """Extract lead count from a JSONB actions field.

    IMPORTANT: Meta reports the same lead under multiple action types
    (lead, onsite_conversion.lead_grouped, offsite_*_add_meta_leads, etc.)
    We ONLY use the FIRST match from the priority list to avoid double-counting.

    This is the single source of truth — replaces the 3 duplicated versions in:
      - app/routes/meta_api.py
      - app/routes/saas_meta_api.py
      - app/llm/fetchers/meta_creative_fetcher.py

    Args:
        actions: Raw JSONB value (list of dicts, dict, or None).

    Returns:
        Integer lead count (0 if no leads found or data is invalid).
    """
    if not actions:
        return 0

    try:
        if isinstance(actions, list):
            for lead_type in LEAD_ACTION_TYPES:
                for action in actions:
                    if isinstance(action, dict) and action.get("action_type") == lead_type:
                        return int(action.get("value", 0))
        elif isinstance(actions, dict):
            for lead_type in LEAD_ACTION_TYPES:
                if lead_type in actions:
                    return int(actions[lead_type])
    except (TypeError, ValueError) as e:
        logger.warning(f"Error extracting leads from actions: {e}")

    return 0
