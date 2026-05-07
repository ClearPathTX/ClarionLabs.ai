"""Tests for app.services.timezone_service."""

from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.services.timezone_service import (
    DEFAULT_TZ,
    get_org_tz,
    get_org_tz_name,
    now_in_org_tz,
    today_in_org_tz,
    parse_org_date_range_to_utc,
)


def _org(tz_name=None, settings=None):
    """Build a minimal org-like object with .settings dict."""
    if settings is None:
        settings = {"timezone": tz_name} if tz_name else {}
    return SimpleNamespace(settings=settings)


# ---------------------------------------------------------------------------
# get_org_tz_name / get_org_tz
# ---------------------------------------------------------------------------


def test_get_org_tz_name_reads_settings():
    org = _org("America/Los_Angeles")
    assert get_org_tz_name(org) == "America/Los_Angeles"


def test_get_org_tz_name_falls_back_when_missing():
    assert get_org_tz_name(_org()) == DEFAULT_TZ
    assert get_org_tz_name(_org(settings=None)) == DEFAULT_TZ
    assert get_org_tz_name(None) == DEFAULT_TZ


def test_get_org_tz_falls_back_for_invalid_name():
    org = _org("Not/A_Real_Zone")
    tz = get_org_tz(org)
    assert tz == ZoneInfo(DEFAULT_TZ)


def test_get_org_tz_returns_zoneinfo():
    tz = get_org_tz(_org("America/Denver"))
    assert tz == ZoneInfo("America/Denver")


# ---------------------------------------------------------------------------
# parse_org_date_range_to_utc
# ---------------------------------------------------------------------------


def test_single_day_in_mst_returns_7h_utc_window():
    """MST is UTC-7. A single calendar day in MST = 07:00 UTC to next 07:00 UTC.

    Pick a date squarely outside DST (early February) so the offset is stable.
    """
    org = _org("America/Denver")
    start_utc, end_utc = parse_org_date_range_to_utc("2026-02-15", "2026-02-15", org)
    assert start_utc == datetime(2026, 2, 15, 7, 0, 0)
    assert end_utc == datetime(2026, 2, 16, 7, 0, 0)


def test_single_day_in_pst_returns_8h_utc_window():
    """PST is UTC-8 outside of DST."""
    org = _org("America/Los_Angeles")
    start_utc, end_utc = parse_org_date_range_to_utc("2026-02-15", "2026-02-15", org)
    assert start_utc == datetime(2026, 2, 15, 8, 0, 0)
    assert end_utc == datetime(2026, 2, 16, 8, 0, 0)


def test_utc_org_returns_naive_midnight_bounds():
    org = _org("UTC")
    start_utc, end_utc = parse_org_date_range_to_utc("2026-05-01", "2026-05-03", org)
    assert start_utc == datetime(2026, 5, 1, 0, 0, 0)
    assert end_utc == datetime(2026, 5, 4, 0, 0, 0)  # half-open: end + 1 day


def test_dst_spring_forward_handled():
    """In Eastern, March 8 2026 is the spring-forward day (clocks jump 02:00→03:00).

    The naive UTC start of the day is still 05:00 UTC (EST, before transition);
    the end of the day is the start of March 9 in ET = 04:00 UTC (EDT now).
    """
    org = _org("America/New_York")
    start_utc, end_utc = parse_org_date_range_to_utc("2026-03-08", "2026-03-08", org)
    assert start_utc == datetime(2026, 3, 8, 5, 0, 0)  # EST→
    assert end_utc == datetime(2026, 3, 9, 4, 0, 0)    # EDT


def test_falls_back_to_default_for_invalid_org_tz():
    org = _org("Bogus/Zone")
    start_utc, end_utc = parse_org_date_range_to_utc("2026-02-15", "2026-02-15", org)
    # Should match America/New_York (UTC-5 in February)
    assert start_utc == datetime(2026, 2, 15, 5, 0, 0)
    assert end_utc == datetime(2026, 2, 16, 5, 0, 0)


def test_accepts_date_objects_directly():
    org = _org("UTC")
    start_utc, end_utc = parse_org_date_range_to_utc(
        date(2026, 5, 1), date(2026, 5, 1), org
    )
    assert start_utc == datetime(2026, 5, 1, 0, 0, 0)
    assert end_utc == datetime(2026, 5, 2, 0, 0, 0)


def test_no_settings_falls_back_to_default():
    """An org with empty settings should still produce a valid range."""
    start_utc, end_utc = parse_org_date_range_to_utc(
        "2026-02-15", "2026-02-15", _org()
    )
    # Defaults to America/New_York: UTC-5 in February
    assert start_utc == datetime(2026, 2, 15, 5, 0, 0)


# ---------------------------------------------------------------------------
# now/today helpers (smoke tests — exact values are wall-clock dependent)
# ---------------------------------------------------------------------------


def test_now_in_org_tz_returns_aware_datetime():
    n = now_in_org_tz(_org("America/Chicago"))
    assert n.tzinfo == ZoneInfo("America/Chicago")


def test_today_in_org_tz_returns_a_date():
    t = today_in_org_tz(_org("America/Los_Angeles"))
    assert isinstance(t, date)
