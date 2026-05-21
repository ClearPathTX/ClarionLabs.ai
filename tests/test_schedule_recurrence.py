"""
Unit tests for app.services.recurrence.expand_rrule.

Pure function under test — no DB, no FastAPI. Covers the RRULE grammar
surface the admin UI will emit (daily, weekdays, weekly with BYDAY,
COUNT, UNTIL, monthly BYMONTHDAY) plus the edge cases that bite at
expansion time (until before dtstart, dtstart already in exclude set,
invalid rule).
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-recurrence-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date

import pytest

from app.services.recurrence import expand_rrule


def test_daily_simple():
    dates = expand_rrule(
        "FREQ=DAILY",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 4),
    )
    assert dates == [date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3), date(2026, 6, 4)]


def test_weekly_byday_weekdays():
    """FREQ=WEEKLY;BYDAY=MO,WE,FR over a 10-day span."""
    # June 1 2026 is a Monday.
    dates = expand_rrule(
        "FREQ=WEEKLY;BYDAY=MO,WE,FR",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 12),
    )
    # M W F M W F over Jun 1-12.
    assert dates == [
        date(2026, 6, 1),
        date(2026, 6, 3),
        date(2026, 6, 5),
        date(2026, 6, 8),
        date(2026, 6, 10),
        date(2026, 6, 12),
    ]


def test_count_limit_in_rule():
    dates = expand_rrule(
        "FREQ=DAILY;COUNT=3",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 30),
    )
    assert dates == [date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3)]


def test_until_in_rule_caps_horizon():
    dates = expand_rrule(
        "FREQ=DAILY;UNTIL=20260603T235959Z",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 30),
    )
    assert dates == [date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3)]


def test_monthly_bymonthday():
    dates = expand_rrule(
        "FREQ=MONTHLY;BYMONTHDAY=15",
        dtstart=date(2026, 6, 1),
        until=date(2026, 9, 30),
    )
    assert dates == [date(2026, 6, 15), date(2026, 7, 15), date(2026, 8, 15), date(2026, 9, 15)]


def test_excludes_existing_dates():
    dates = expand_rrule(
        "FREQ=DAILY",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 5),
        exclude_dates={date(2026, 6, 2), date(2026, 6, 4)},
    )
    assert dates == [date(2026, 6, 1), date(2026, 6, 3), date(2026, 6, 5)]


def test_until_before_dtstart_returns_empty():
    dates = expand_rrule(
        "FREQ=DAILY",
        dtstart=date(2026, 6, 10),
        until=date(2026, 6, 5),
    )
    assert dates == []


def test_accepts_rrule_prefix():
    dates = expand_rrule(
        "RRULE:FREQ=DAILY;COUNT=2",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 10),
    )
    assert dates == [date(2026, 6, 1), date(2026, 6, 2)]


def test_invalid_rule_raises_value_error():
    with pytest.raises(ValueError, match="invalid recurrence rule"):
        expand_rrule(
            "FREQ=NONSENSE;BYDAY=ZZ",
            dtstart=date(2026, 6, 1),
            until=date(2026, 6, 10),
        )


def test_empty_rule_raises_value_error():
    with pytest.raises(ValueError, match="empty recurrence rule"):
        expand_rrule("", dtstart=date(2026, 6, 1), until=date(2026, 6, 10))


def test_idempotent_full_overlap_returns_empty():
    """If every date in the horizon is already materialized, expansion is empty."""
    existing = {date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3)}
    dates = expand_rrule(
        "FREQ=DAILY",
        dtstart=date(2026, 6, 1),
        until=date(2026, 6, 3),
        exclude_dates=existing,
    )
    assert dates == []
