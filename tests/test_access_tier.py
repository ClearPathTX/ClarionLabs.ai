"""
Tests for app.core.access — subscription tier resolver.

Pure unit tests; no DB / FastAPI client. Uses a duck-typed Org stub so we
can exercise every state + grace-period boundary without spinning up the
full SQLAlchemy model.
"""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.core.access import (
    GRACE_BANNER_ONLY_DAYS,
    GRACE_PERIOD_DAYS,
    can_write,
    get_subscription_access_level,
    get_subscription_access_summary,
    is_locked,
    meets_minimum,
)


# Reference "now" for every test — keeps assertions readable.
NOW = datetime(2026, 5, 4, 12, 0, 0)


def _org(
    status: str,
    trial_ends_at: datetime | None = None,
    grace_ends_at: datetime | None = None,
):
    return SimpleNamespace(
        subscription_status=status,
        trial_ends_at=trial_ends_at,
        grace_ends_at=grace_ends_at,
    )


# ---------------------------------------------------------------------------
# Status → tier mapping
# ---------------------------------------------------------------------------


def test_active_is_full():
    assert get_subscription_access_level(_org("active"), now=NOW) == "full"


def test_trialing_is_full():
    org = _org("trialing", trial_ends_at=NOW + timedelta(days=5))
    assert get_subscription_access_level(org, now=NOW) == "full"


def test_grace_first_day_is_banner_only():
    # 12 hours past trial_ends_at → still day 0 of grace
    org = _org(
        "grace_period",
        trial_ends_at=NOW - timedelta(hours=12),
        grace_ends_at=NOW + timedelta(days=GRACE_PERIOD_DAYS - 1),
    )
    assert get_subscription_access_level(org, now=NOW) == "banner_only"


def test_grace_at_exact_threshold_still_banner_only():
    # Exactly GRACE_BANNER_ONLY_DAYS days in — boundary is inclusive
    org = _org(
        "grace_period",
        trial_ends_at=NOW - timedelta(days=GRACE_BANNER_ONLY_DAYS),
        grace_ends_at=NOW + timedelta(days=GRACE_PERIOD_DAYS - GRACE_BANNER_ONLY_DAYS),
    )
    assert get_subscription_access_level(org, now=NOW) == "banner_only"


def test_grace_one_day_past_threshold_is_read_only():
    org = _org(
        "grace_period",
        trial_ends_at=NOW - timedelta(days=GRACE_BANNER_ONLY_DAYS + 1),
        grace_ends_at=NOW + timedelta(days=GRACE_PERIOD_DAYS - GRACE_BANNER_ONLY_DAYS - 1),
    )
    assert get_subscription_access_level(org, now=NOW) == "read_only"


def test_grace_with_no_trial_ends_at_falls_to_read_only():
    """Pathological: in grace without a trial-end timestamp.

    We can't compute the threshold, so be conservative — treat as past
    banner_only. Loud (writes blocked) is better than silently allowing
    writes for an org we can't categorize.
    """
    org = _org("grace_period", trial_ends_at=None, grace_ends_at=NOW + timedelta(days=2))
    assert get_subscription_access_level(org, now=NOW) == "read_only"


def test_trial_expired_is_locked():
    assert get_subscription_access_level(_org("trial_expired"), now=NOW) == "locked"


def test_canceled_is_locked():
    assert get_subscription_access_level(_org("canceled"), now=NOW) == "locked"


def test_past_due_is_locked():
    assert get_subscription_access_level(_org("past_due"), now=NOW) == "locked"


def test_unknown_status_falls_through_to_locked():
    """Defense in depth — unfamiliar Stripe status defaults to locked, not full."""
    assert get_subscription_access_level(_org("zombie_state"), now=NOW) == "locked"


def test_none_status_is_locked():
    assert get_subscription_access_level(_org(None), now=NOW) == "locked"


def test_status_is_case_insensitive():
    assert get_subscription_access_level(_org("ACTIVE"), now=NOW) == "full"
    assert get_subscription_access_level(_org("TrialExpired"), now=NOW) == "locked"


# ---------------------------------------------------------------------------
# Summary helper
# ---------------------------------------------------------------------------


def test_summary_trialing_counts_days_to_trial_end():
    org = _org("trialing", trial_ends_at=NOW + timedelta(days=5, hours=2))
    summary = get_subscription_access_summary(org, now=NOW)
    assert summary["level"] == "full"
    assert summary["days_until_next_deadline"] == 5
    assert summary["next_deadline_at"] is not None


def test_summary_grace_counts_days_to_grace_end():
    grace_end = NOW + timedelta(days=2)
    org = _org(
        "grace_period",
        trial_ends_at=NOW - timedelta(days=1),
        grace_ends_at=grace_end,
    )
    summary = get_subscription_access_summary(org, now=NOW)
    assert summary["level"] == "banner_only"
    assert summary["days_until_next_deadline"] == 2
    assert summary["next_deadline_at"] == grace_end.isoformat()


def test_summary_active_has_no_deadline():
    summary = get_subscription_access_summary(_org("active"), now=NOW)
    assert summary["level"] == "full"
    assert summary["days_until_next_deadline"] is None
    assert summary["next_deadline_at"] is None


def test_summary_locked_has_no_deadline():
    summary = get_subscription_access_summary(_org("trial_expired"), now=NOW)
    assert summary["level"] == "locked"
    assert summary["days_until_next_deadline"] is None
    assert summary["next_deadline_at"] is None


def test_summary_past_deadline_clamps_at_zero():
    """Worker hasn't run yet, deadline already passed — UI shouldn't show negative days."""
    org = _org("trialing", trial_ends_at=NOW - timedelta(hours=4))
    summary = get_subscription_access_summary(org, now=NOW)
    assert summary["days_until_next_deadline"] == 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "level,expected",
    [
        ("full", True),
        ("banner_only", True),
        ("read_only", False),
        ("locked", False),
    ],
)
def test_can_write(level, expected):
    assert can_write(level) is expected


@pytest.mark.parametrize(
    "level,expected",
    [
        ("full", False),
        ("banner_only", False),
        ("read_only", False),
        ("locked", True),
    ],
)
def test_is_locked(level, expected):
    assert is_locked(level) is expected


def test_meets_minimum_full_clears_everything():
    assert meets_minimum("full", "full")
    assert meets_minimum("full", "banner_only")
    assert meets_minimum("full", "read_only")


def test_meets_minimum_banner_only_clears_writes_threshold():
    assert meets_minimum("banner_only", "banner_only")
    assert not meets_minimum("banner_only", "full")


def test_meets_minimum_read_only_blocked_for_writes():
    # A write endpoint that requires `banner_only` should reject `read_only`.
    assert not meets_minimum("read_only", "banner_only")
    assert meets_minimum("read_only", "read_only")


def test_meets_minimum_locked_blocked_for_everything_except_locked():
    assert not meets_minimum("locked", "full")
    assert not meets_minimum("locked", "banner_only")
    assert not meets_minimum("locked", "read_only")
    assert meets_minimum("locked", "locked")
