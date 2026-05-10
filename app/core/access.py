"""
Access Tier Resolver

Maps an Organization's subscription state + dunning timestamps to one of
four access tiers. Both the API (via `require_access` in app.core.security)
and the frontend banner read this mapping so they always agree on what a
given org can do right now.

Tiers
-----
- ``full``         — no restriction. Reads + writes work as normal.
- ``banner_only``  — reads + writes still work, but a persistent warning
                     banner is shown. First 3 days of the post-trial grace
                     period.
- ``read_only``    — reads work; writes return 402. Days 4-7 of grace.
- ``locked``       — only billing + auth routes are reachable; everything
                     else is paused. After grace_ends_at, or for canceled /
                     past_due subscriptions.

State machine driving the inputs lives in `app/workers/trial_tasks.py`.

Why a function rather than a column? Because `read_only` flips at a
date-derived threshold (day 3 of grace) that we do not want to babysit
with a worker — the worker only owns the discrete transitions
(``trialing`` → ``grace_period`` → ``trial_expired``). The minute-by-minute
"is this org currently in banner_only or read_only" question is computed
on demand from `trial_ends_at` + `grace_ends_at` so it is always accurate.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional, TypedDict

# Total length of the post-trial soft-landing window. The state machine
# in `app/workers/trial_tasks.py` imports this constant — the access
# module owns it so the lightweight tier resolver does not transitively
# pull in the celery worker module (sentry, redis, beat schedule, etc.).
GRACE_PERIOD_DAYS = 7

# Number of days at the start of the grace period that stay full
# read+write (banner_only). After this threshold, writes are paused
# (read_only). Configured so banner_only + read_only sums to GRACE_PERIOD_DAYS.
GRACE_BANNER_ONLY_DAYS = 3

AccessLevel = Literal["full", "banner_only", "read_only", "locked"]

# Ordering for `>=` comparisons in `require_access`. Higher index ⇒ more
# restrictive. Read endpoints typically require >= banner_only; write
# endpoints require >= read_only's underlying capability (i.e. full).
_TIER_ORDER: tuple[AccessLevel, ...] = ("full", "banner_only", "read_only", "locked")


def _tier_index(level: AccessLevel) -> int:
    return _TIER_ORDER.index(level)


def can_write(level: AccessLevel) -> bool:
    """True when writes are allowed at this tier (full + banner_only)."""
    return level in ("full", "banner_only")


def is_locked(level: AccessLevel) -> bool:
    """True when only billing/auth routes are reachable."""
    return level == "locked"


class AccessSummary(TypedDict):
    """Extra context the frontend banner needs to render the right copy."""

    level: AccessLevel
    # Days until the next deadline (trial end, grace end, or None if N/A).
    # Negative values mean the deadline has already passed but the worker
    # has not transitioned the state yet — caller should treat as 0.
    days_until_next_deadline: Optional[int]
    # ISO-8601 string of the next deadline, or None.
    next_deadline_at: Optional[str]


def get_subscription_access_level(org, now: Optional[datetime] = None) -> AccessLevel:
    """Map an Organization's subscription state to an access tier.

    `org` is duck-typed: anything with `subscription_status`, `trial_ends_at`,
    and `grace_ends_at` attributes works. Pass `now` for tests; defaults to
    `datetime.utcnow()`.

    Falls through to `locked` for unrecognized statuses — the safer side of
    the rail. If a future Stripe webhook starts setting an unfamiliar value,
    operators see lockouts (loud) instead of silent full-access.
    """
    now = now or datetime.utcnow()
    status = (getattr(org, "subscription_status", None) or "").lower()

    if status == "active":
        return "full"

    if status == "trialing":
        return "full"

    if status == "grace_period":
        # Threshold derives from `trial_ends_at` rather than "now minus
        # grace_ends_at" so the day-count is anchored to a fixed event,
        # not a moving target.
        trial_ends_at = getattr(org, "trial_ends_at", None)
        if trial_ends_at is None:
            # Pathological: in grace without a recorded trial end. Be
            # conservative — treat as already past banner_only.
            return "read_only"
        days_into_grace = (now - trial_ends_at).days
        if days_into_grace <= GRACE_BANNER_ONLY_DAYS:
            return "banner_only"
        return "read_only"

    if status == "trial_expired":
        return "locked"

    if status in ("canceled", "past_due"):
        return "locked"

    return "locked"


def get_subscription_access_summary(
    org, now: Optional[datetime] = None
) -> AccessSummary:
    """Tier + the next deadline the frontend should surface.

    The banner copy varies by deadline (e.g. "trial ends in 2 days" vs
    "lockout in 3 days"); resolving both here keeps the API + UI agreeing
    on which clock is ticking.
    """
    now = now or datetime.utcnow()
    level = get_subscription_access_level(org, now=now)
    status = (getattr(org, "subscription_status", None) or "").lower()

    next_deadline_at: Optional[datetime] = None
    if status == "trialing":
        next_deadline_at = getattr(org, "trial_ends_at", None)
    elif status == "grace_period":
        next_deadline_at = getattr(org, "grace_ends_at", None)
    # active / trial_expired / canceled / past_due: no countdown to surface.

    days_until: Optional[int] = None
    if next_deadline_at is not None:
        delta_seconds = (next_deadline_at - now).total_seconds()
        days_until = max(0, int(delta_seconds // 86400))

    return AccessSummary(
        level=level,
        days_until_next_deadline=days_until,
        next_deadline_at=next_deadline_at.isoformat() if next_deadline_at else None,
    )


def meets_minimum(level: AccessLevel, minimum: AccessLevel) -> bool:
    """True when `level` is at least as permissive as `minimum`.

    `minimum` is expressed as the *least permissive* tier still acceptable
    for this operation. Examples:

      meets_minimum("full",         "banner_only") -> True   # full > banner_only
      meets_minimum("banner_only",  "banner_only") -> True
      meets_minimum("read_only",    "banner_only") -> False  # writes blocked
      meets_minimum("locked",       "read_only")   -> False
    """
    return _tier_index(level) <= _tier_index(minimum)


__all__ = [
    "AccessLevel",
    "AccessSummary",
    "GRACE_BANNER_ONLY_DAYS",
    "GRACE_PERIOD_DAYS",
    "can_write",
    "get_subscription_access_level",
    "get_subscription_access_summary",
    "is_locked",
    "meets_minimum",
]
