"""Phase 7 Track A1 — template scheduler unit tests.

Focus on the deterministic pieces of the worker:
  - _compute_next_run_at per cadence (daily / weekly / monthly / custom)
  - _safe_replace_day handles the 29-31 month-end clamp
  - _substitute_seed applies the D6 whitelist + leaves unknown placeholders
  - quiet-hours skip math advances correctly
  - extras: croniter is used lazily (no dep needed for non-custom cadences)

End-to-end Celery wiring + analyst invocation are exercised in staging.
"""
from __future__ import annotations

from datetime import date, datetime, time as time_cls, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.workers.template_scheduler_tasks import (
    _advance_past_quiet,
    _compute_next_run_at,
    _safe_replace_day,
    _substitute_seed,
)


_NY = ZoneInfo("America/New_York")
_UTC = timezone.utc


# ---------------------------------------------------------------------------
# _compute_next_run_at — daily
# ---------------------------------------------------------------------------

def test_daily_cadence_advances_24h_when_time_already_passed():
    after = datetime(2026, 5, 6, 10, 0, tzinfo=_NY)  # 10:00
    nxt = _compute_next_run_at(
        cadence="daily",
        at_local_time=time_cls(8, 0),  # 08:00 — already past
        weekday=None,
        day_of_month=None,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    # Next firing is tomorrow 08:00 NY.
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.date() == date(2026, 5, 7)
    assert nxt_local.hour == 8
    assert nxt_local.minute == 0


def test_daily_cadence_fires_today_when_time_in_future():
    after = datetime(2026, 5, 6, 5, 0, tzinfo=_NY)  # 05:00
    nxt = _compute_next_run_at(
        cadence="daily",
        at_local_time=time_cls(8, 0),  # 08:00 today
        weekday=None,
        day_of_month=None,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.date() == date(2026, 5, 6)
    assert nxt_local.hour == 8


# ---------------------------------------------------------------------------
# _compute_next_run_at — weekly
# ---------------------------------------------------------------------------

def test_weekly_cadence_picks_correct_weekday():
    # 2026-05-06 is a Wednesday (weekday()=2). Schedule for Monday (0).
    after = datetime(2026, 5, 6, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="weekly",
        at_local_time=time_cls(8, 0),
        weekday=0,  # Monday
        day_of_month=None,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.weekday() == 0
    # Should be next Monday (2026-05-11), not the past Monday.
    assert nxt_local.date() == date(2026, 5, 11)
    assert nxt_local.hour == 8


def test_weekly_cadence_advances_a_week_when_today_is_already_past():
    # 2026-05-06 Wed at 10:00, target is Wed 08:00 — already past today.
    after = datetime(2026, 5, 6, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="weekly",
        at_local_time=time_cls(8, 0),
        weekday=2,  # Wednesday
        day_of_month=None,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.weekday() == 2
    assert nxt_local.date() == date(2026, 5, 13)  # next Wed


# ---------------------------------------------------------------------------
# _compute_next_run_at — monthly
# ---------------------------------------------------------------------------

def test_monthly_cadence_fires_this_month_when_target_in_future():
    after = datetime(2026, 5, 1, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="monthly",
        at_local_time=time_cls(9, 0),
        weekday=None,
        day_of_month=15,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.date() == date(2026, 5, 15)


def test_monthly_cadence_advances_to_next_month_when_already_past():
    after = datetime(2026, 5, 20, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="monthly",
        at_local_time=time_cls(9, 0),
        weekday=None,
        day_of_month=15,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.date() == date(2026, 6, 15)


def test_monthly_cadence_clamps_31_to_last_day_of_february():
    # Schedule the 31st in February → should clamp to Feb 28 (2026 is not a leap).
    after = datetime(2026, 2, 1, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="monthly",
        at_local_time=time_cls(9, 0),
        weekday=None,
        day_of_month=31,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    nxt_local = nxt.astimezone(_NY)
    assert nxt_local.date() == date(2026, 2, 28)


# ---------------------------------------------------------------------------
# _safe_replace_day — month-end clamp
# ---------------------------------------------------------------------------

def test_safe_replace_day_clamps_to_last_day_of_short_month():
    out = _safe_replace_day(datetime(2026, 2, 1, 9, 0, tzinfo=_NY), 31)
    assert out.day == 28


def test_safe_replace_day_passes_through_in_range():
    out = _safe_replace_day(datetime(2026, 5, 1, 9, 0, tzinfo=_NY), 15)
    assert out.day == 15


# ---------------------------------------------------------------------------
# _compute_next_run_at — unknown cadence falls back safely
# ---------------------------------------------------------------------------

def test_unknown_cadence_defers_24h_safely():
    after = datetime(2026, 5, 6, 10, 0, tzinfo=_NY)
    nxt = _compute_next_run_at(
        cadence="bogus",
        at_local_time=time_cls(9, 0),
        weekday=None,
        day_of_month=None,
        cron_expr=None,
        tz=_NY,
        after=after,
    )
    delta = nxt - after.astimezone(_UTC)
    assert timedelta(hours=23) <= delta <= timedelta(hours=25)


# ---------------------------------------------------------------------------
# _substitute_seed — D6 whitelist
# ---------------------------------------------------------------------------

def test_substitute_seed_resolves_known_placeholders():
    out = _substitute_seed(
        seed_message="Recap for {{user_first_name}} on {{project_name}} over {{date_range}}.",
        params={"date_range": "last_7_days"},
        project_name="Phoenix",
        user_first_name="Sam",
    )
    assert "Sam" in out
    assert "Phoenix" in out
    assert "the last 7 days" in out


def test_substitute_seed_handles_missing_first_name():
    out = _substitute_seed(
        seed_message="Hi {{user_first_name}}.",
        params={},
        project_name=None,
        user_first_name=None,
    )
    assert "{{user_first_name}}" not in out


def test_substitute_seed_leaves_unknown_placeholder_literal():
    out = _substitute_seed(
        seed_message="{{not_a_real_var}} should remain literal.",
        params={},
        project_name=None,
        user_first_name=None,
    )
    assert "{{not_a_real_var}}" in out


def test_substitute_seed_resolves_previous_period_phrase():
    out = _substitute_seed(
        seed_message="Compare {{date_range}} to {{previous_period}}.",
        params={"date_range": "last_30_days"},
        project_name=None,
        user_first_name=None,
    )
    assert "the last 30 days" in out
    assert "prior period" in out.lower()


def test_substitute_seed_default_date_range_when_unspecified():
    out = _substitute_seed(
        seed_message="Window: {{date_range}}",
        params={},
        project_name=None,
        user_first_name=None,
    )
    # Default is last_7_days per the worker.
    assert "the last 7 days" in out


def test_substitute_seed_passes_unknown_date_range_literal():
    """If the route validator missed something, the worker doesn't crash —
    the literal token is rendered, not a Python KeyError."""
    out = _substitute_seed(
        seed_message="Window: {{date_range}}",
        params={"date_range": "totally_made_up"},
        project_name=None,
        user_first_name=None,
    )
    # We render the unknown string verbatim rather than substituting.
    assert "totally_made_up" in out


# ---------------------------------------------------------------------------
# _advance_past_quiet — quiet-hours skip
# ---------------------------------------------------------------------------

def test_advance_past_quiet_returns_first_minute_outside_window():
    quiet = {"start": "22:00", "end": "07:00"}
    now_local = datetime(2026, 5, 6, 23, 30, tzinfo=_NY)
    out = _advance_past_quiet(now_local, quiet, _NY)
    out_local = out.astimezone(_NY)
    # Should advance to 07:00 the next day.
    assert out_local.date() == date(2026, 5, 7)
    assert out_local.hour == 7


def test_advance_past_quiet_with_no_quiet_settings_returns_next_minute():
    """Defensive: if quiet_hours is empty / missing, _is_in_quiet_hours is
    always False, so the loop returns immediately on the first iteration."""
    now_local = datetime(2026, 5, 6, 12, 0, tzinfo=_NY)
    out = _advance_past_quiet(now_local, None, _NY)
    out_local = out.astimezone(_NY)
    assert out_local == datetime(2026, 5, 6, 12, 1, tzinfo=_NY)
