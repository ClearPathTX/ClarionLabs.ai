"""
Recurrence expansion for the Schedule module.

Templates store an iCal RRULE string (RFC 5545), a `start_date` (the
pattern's anchor), and an optional `end_date`. This module expands that
into a concrete list of dates over a rolling horizon, skipping any
dates already materialized in `schedule_shift`.

We keep things in naive `date` (not `datetime`) — shift times live in
separate `start_time` / `end_time` columns. RRULE expansion is anchored
at midnight UTC of the start_date for dateutil's benefit, then collapsed
back to a `date`. DST cutovers are not a concern because the times are
stored separately and rendered in the org's local timezone.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Iterable

from dateutil.rrule import rrulestr


def expand_rrule(
    rule: str,
    *,
    dtstart: date,
    until: date,
    exclude_dates: Iterable[date] = (),
) -> list[date]:
    """
    Expand a recurrence rule between ``dtstart`` and ``until`` (inclusive).

    The returned list:
      - Is sorted ascending
      - Excludes any date present in ``exclude_dates`` (used to skip
        already-materialized shifts so re-expansion is idempotent)
      - Respects ``UNTIL`` / ``COUNT`` baked into the RRULE itself
      - Always includes ``dtstart`` if the rule yields it (e.g. weekly
        rules that BYDAY-match dtstart's weekday)

    Raises ``ValueError`` on an invalid RRULE.
    """
    if until < dtstart:
        return []

    rule = (rule or "").strip()
    if not rule:
        raise ValueError("empty recurrence rule")

    # rrulestr is sensitive to the "RRULE:" prefix vs bare body. Accept
    # either by normalizing.
    if rule.upper().startswith("RRULE:"):
        rule_body = rule
    else:
        rule_body = f"RRULE:{rule}"

    anchor = datetime.combine(dtstart, time.min, tzinfo=timezone.utc)
    until_dt = datetime.combine(until, time.max, tzinfo=timezone.utc)

    try:
        rule_obj = rrulestr(rule_body, dtstart=anchor)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"invalid recurrence rule: {exc}") from exc

    excluded = {d for d in exclude_dates}
    out: list[date] = []
    for occurrence in rule_obj:
        if occurrence > until_dt:
            break
        occ_date = occurrence.date()
        if occ_date < dtstart:
            continue
        if occ_date in excluded:
            continue
        out.append(occ_date)
    return out
