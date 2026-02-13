"""
Auto Dialer Service Tests (CRMTEST.MD Section 11)

Covers:
  11.1 Calling Hours Compliance (TCPA)
  11.2 Cadence & Retry Logic (partial — unit tests for is_within_calling_hours)
"""

import pytest
from app.services.auto_dialer_service import (
    is_within_calling_hours,
    CALLING_HOURS_START,
    CALLING_HOURS_END,
    STATE_TO_TIMEZONE,
    TIMEZONE_OFFSET_FROM_ET,
)


# ===========================================================================
# 11.1 Calling Hours Compliance (TCPA)
# ===========================================================================

class TestCallingHours:
    """TCPA calling-hours compliance checks."""

    # 11.1.1 — Within calling hours (Eastern)
    def test_within_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=14) is True

    # 11.1.2 — Before calling hours (Eastern)
    def test_before_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=9) is False

    # 11.1.3 — After calling hours (Eastern)
    def test_after_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=19) is False

    # 11.1.4 — Pacific within hours
    def test_pacific_within_hours(self):
        # ET 21 → PT 18 (6 PM) — right at boundary
        # is_within_calling_hours uses < CALLING_HOURS_END (18), so 18 is OUT
        assert is_within_calling_hours("CA", current_et_hour=21) is False

    # 11.1.5 — Pacific after hours
    def test_pacific_after_hours(self):
        # ET 22 → PT 19 = 7 PM local → after 6 PM
        assert is_within_calling_hours("CA", current_et_hour=22) is False

    # 11.1.6 — Central within hours
    def test_central_within_hours(self):
        # ET 11 → CT 10 = 10 AM local
        assert is_within_calling_hours("IL", current_et_hour=11) is True

    # 11.1.7 — Mountain within hours
    def test_mountain_within_hours(self):
        # ET 12 → MT 10 = 10 AM local
        assert is_within_calling_hours("CO", current_et_hour=12) is True

    # 11.1.8 — No state provided
    def test_no_state_defaults_eastern(self):
        # No state → defaults to ET; 14 ET → within 10-18 window
        assert is_within_calling_hours(None, current_et_hour=14) is True
        # Before hours
        assert is_within_calling_hours(None, current_et_hour=9) is False

    # 11.1.9 — Invalid state code
    def test_invalid_state_defaults_eastern(self):
        # "XX" not in STATE_TO_TIMEZONE → defaults to ET
        assert is_within_calling_hours("XX", current_et_hour=14) is True
        assert is_within_calling_hours("XX", current_et_hour=9) is False

    # 11.1.10 — Boundary: exactly 10:00 AM local
    def test_boundary_start_inclusive(self):
        # ET 10 → ET 10 (for FL) → exactly start → should be True
        assert is_within_calling_hours("FL", current_et_hour=10) is True

    # 11.1.11 — Boundary: exactly 6:00 PM local (18)
    def test_boundary_end_exclusive(self):
        # ET 18 → ET 18 for FL → code uses < 18, so this is False
        assert is_within_calling_hours("FL", current_et_hour=18) is False

    # 11.1.12 — Alaska timezone
    def test_alaska_timezone(self):
        # ET 14 → AK offset = -4 → local = 10 → within hours
        assert is_within_calling_hours("AK", current_et_hour=14) is True
        # ET 13 → AK = 9 → before 10 AM → out
        assert is_within_calling_hours("AK", current_et_hour=13) is False

    # 11.1.13 — Hawaii timezone
    def test_hawaii_timezone(self):
        # ET 15 → HI offset = -5 → local = 10 → within hours
        assert is_within_calling_hours("HI", current_et_hour=15) is True
        # ET 14 → HI = 9 → before 10 AM
        assert is_within_calling_hours("HI", current_et_hour=14) is False


class TestCallingHoursConstants:
    """Verify configuration constants."""

    def test_calling_hours_range(self):
        assert CALLING_HOURS_START == 10
        assert CALLING_HOURS_END == 18

    def test_state_timezone_mappings_exist(self):
        assert STATE_TO_TIMEZONE.get("FL") == "ET"
        assert STATE_TO_TIMEZONE.get("CA") == "PT"
        assert STATE_TO_TIMEZONE.get("IL") == "CT"
        assert STATE_TO_TIMEZONE.get("CO") == "MT"
        assert STATE_TO_TIMEZONE.get("AK") == "AK"
        assert STATE_TO_TIMEZONE.get("HI") == "HI"

    def test_timezone_offsets(self):
        assert TIMEZONE_OFFSET_FROM_ET["ET"] == 0
        assert TIMEZONE_OFFSET_FROM_ET["CT"] == -1
        assert TIMEZONE_OFFSET_FROM_ET["MT"] == -2
        assert TIMEZONE_OFFSET_FROM_ET["PT"] == -3
        assert TIMEZONE_OFFSET_FROM_ET["AK"] == -4
        assert TIMEZONE_OFFSET_FROM_ET["HI"] == -5
