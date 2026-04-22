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

    # Window is now 8 AM – 11 PM local (8–23 half-open). Blocked: <8 and ≥23.

    # 11.1.1 — Within calling hours (Eastern, midday)
    def test_within_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=14) is True

    # 11.1.2 — Before calling hours (Eastern): 7 AM is too early
    def test_before_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=7) is False

    # 11.1.3 — After calling hours (Eastern): 11 PM onward is blocked
    def test_after_hours_eastern(self):
        assert is_within_calling_hours("FL", current_et_hour=23) is False
        # 7 PM local — under the old 10–18 rule this was False, under the new
        # 8–23 rule reps can dial FL at 7 PM ET.
        assert is_within_calling_hours("FL", current_et_hour=19) is True

    # 11.1.4 — Pacific still within hours when ET is 21 (PT=18 / 6 PM)
    def test_pacific_within_hours(self):
        assert is_within_calling_hours("CA", current_et_hour=21) is True

    # 11.1.5 — Pacific boundary: ET 2 AM → PT 23 (11 PM sharp) — blocked
    def test_pacific_at_cutoff(self):
        # ET 2 → PT -1 → wraps to 23 → exactly CALLING_HOURS_END → False
        assert is_within_calling_hours("CA", current_et_hour=2) is False

    # 11.1.6 — Central within hours
    def test_central_within_hours(self):
        # ET 11 → CT 10 = 10 AM local
        assert is_within_calling_hours("IL", current_et_hour=11) is True

    # 11.1.7 — Mountain within hours
    def test_mountain_within_hours(self):
        # ET 12 → MT 10 = 10 AM local
        assert is_within_calling_hours("CO", current_et_hour=12) is True

    # 11.1.8 — No state provided (defaults to ET)
    def test_no_state_defaults_eastern(self):
        assert is_within_calling_hours(None, current_et_hour=14) is True
        # 7 AM is before 8 AM → blocked
        assert is_within_calling_hours(None, current_et_hour=7) is False

    # 11.1.9 — Invalid state code defaults to ET
    def test_invalid_state_defaults_eastern(self):
        assert is_within_calling_hours("XX", current_et_hour=14) is True
        assert is_within_calling_hours("XX", current_et_hour=7) is False

    # 11.1.10 — Boundary: exactly 8:00 AM local (inclusive)
    def test_boundary_start_inclusive(self):
        assert is_within_calling_hours("FL", current_et_hour=8) is True

    # 11.1.11 — Boundary: exactly 11:00 PM local (exclusive — half-open)
    def test_boundary_end_exclusive(self):
        assert is_within_calling_hours("FL", current_et_hour=23) is False
        # 10:59 PM still allowed — prior minute is the last dial window
        assert is_within_calling_hours("FL", current_et_hour=22) is True

    # 11.1.12 — Alaska timezone
    def test_alaska_timezone(self):
        # ET 14 → AK offset = -4 → local = 10 → within hours
        assert is_within_calling_hours("AK", current_et_hour=14) is True
        # ET 11 → AK = 7 → before 8 AM → blocked
        assert is_within_calling_hours("AK", current_et_hour=11) is False

    # 11.1.13 — Hawaii timezone
    def test_hawaii_timezone(self):
        # ET 15 → HI offset = -5 → local = 10 → within hours
        assert is_within_calling_hours("HI", current_et_hour=15) is True
        # ET 12 → HI = 7 → before 8 AM → blocked
        assert is_within_calling_hours("HI", current_et_hour=12) is False


class TestCallingHoursConstants:
    """Verify configuration constants."""

    def test_calling_hours_range(self):
        # Window: 8 AM through 10:59 PM local, half-open interval [8, 23).
        # Blocked entirely between 11 PM and 7:59 AM local.
        assert CALLING_HOURS_START == 8
        assert CALLING_HOURS_END == 23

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
