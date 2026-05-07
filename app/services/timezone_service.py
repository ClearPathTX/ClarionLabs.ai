"""
Timezone service.

Single source of truth for resolving an organization's timezone and
converting between user-facing date strings (interpreted in the org's
timezone) and the naive-UTC datetime bounds we apply against TIMESTAMP
columns.

Org timezone is stored at ``org.settings["timezone"]`` (managed via
``PUT /saas/settings``). When unset or invalid we fall back to
``America/New_York`` to match historical behavior.
"""

from datetime import date, datetime, timedelta
from typing import Tuple, Union
from zoneinfo import ZoneInfo

from loguru import logger


DEFAULT_TZ = "America/New_York"
_UTC = ZoneInfo("UTC")


def get_org_tz_name(org) -> str:
    """Return the org's IANA timezone name. Falls back to America/New_York."""
    if org is None:
        return DEFAULT_TZ
    return ((org.settings or {}).get("timezone")) or DEFAULT_TZ


def get_org_tz(org) -> ZoneInfo:
    """Return the org's timezone as a ZoneInfo. Falls back to America/New_York."""
    name = get_org_tz_name(org)
    try:
        return ZoneInfo(name)
    except Exception:
        logger.warning(f"Invalid org timezone '{name}'; falling back to {DEFAULT_TZ}")
        return ZoneInfo(DEFAULT_TZ)


def now_in_org_tz(org) -> datetime:
    """Return the current wall-clock time in the org's timezone (aware)."""
    return datetime.now(get_org_tz(org))


def today_in_org_tz(org) -> date:
    """Return today's date as observed in the org's timezone."""
    return now_in_org_tz(org).date()


def parse_org_date_range_to_utc(
    start: Union[str, date],
    end: Union[str, date],
    org,
) -> Tuple[datetime, datetime]:
    """
    Convert a YYYY-MM-DD date range — interpreted as whole calendar days
    in the org's timezone — into half-open naive-UTC datetime bounds
    suitable for ``WHERE col >= start_utc AND col < end_utc`` against
    naive-UTC TIMESTAMP columns.

    Both ``start`` and ``end`` are inclusive calendar days; the returned
    upper bound is exclusive (one day past ``end`` at local midnight).
    """
    tz = get_org_tz(org)
    s = start if isinstance(start, date) else datetime.strptime(start, "%Y-%m-%d").date()
    e = end if isinstance(end, date) else datetime.strptime(end, "%Y-%m-%d").date()
    start_local = datetime.combine(s, datetime.min.time(), tzinfo=tz)
    end_local = datetime.combine(e + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    return (
        start_local.astimezone(_UTC).replace(tzinfo=None),
        end_local.astimezone(_UTC).replace(tzinfo=None),
    )
