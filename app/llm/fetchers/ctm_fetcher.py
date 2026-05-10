"""
CTM (Call Tracking Metrics) fetcher mixin for the AI Analyst data pipeline.

Provides methods for fetching CTM-specific analytics from call_level_data,
including tracking source performance, tracking number performance,
CTM account summaries, first-call analysis, and source attribution.
"""

from typing import Dict, List, Optional
from datetime import date as date_type, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, case, cast, Integer as SQLInteger
from loguru import logger

from app.models.sqlalchemy_models import CallLevelData


_UTC = ZoneInfo("UTC")
_DEFAULT_TZ = "America/New_York"


def _to_utc_bounds(start: date_type, end: date_type, tz_name: Optional[str]):
    """Convert calendar-day bounds in the org's TZ into naive-UTC datetimes."""
    try:
        tz = ZoneInfo(tz_name or _DEFAULT_TZ)
    except Exception:
        tz = ZoneInfo(_DEFAULT_TZ)
    start_local = datetime.combine(start, datetime.min.time(), tzinfo=tz)
    end_local = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    return (
        start_local.astimezone(_UTC).replace(tzinfo=None),
        end_local.astimezone(_UTC).replace(tzinfo=None),
    )


class CTMFetcherMixin:
    """Mixin providing CTM tracking analytics from call_level_data."""

    async def fetch_tracking_source_performance(
        self,
        start_date: date_type,
        end_date: date_type,
        limit: int = 50,
    ) -> List[Dict]:
        """
        Aggregate call metrics grouped by tracking_source.

        Returns list of dicts with tracking_source, call_count, avg_duration,
        total_duration, and outcome breakdown. Filters to inbound qualified calls.
        """
        try:
            QUALIFIED_DURATION = 30
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            filters = [
                CallLevelData.call_datetime >= _start_utc,
                CallLevelData.call_datetime < _end_utc,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION,
                CallLevelData.tracking_source.isnot(None),
            ]
            if getattr(self, 'organization_id', None):
                filters.append(CallLevelData.organization_id == self.organization_id)

            rows = (
                self.db.query(
                    CallLevelData.tracking_source,
                    func.count(CallLevelData.call_id).label('call_count'),
                    func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                    func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                )
                .filter(*filters)
                .group_by(CallLevelData.tracking_source)
                .order_by(func.count(CallLevelData.call_id).desc())
                .limit(limit)
                .all()
            )

            results = []
            for row in rows:
                results.append({
                    'tracking_source': row.tracking_source,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(float(row.avg_duration), 2) if row.avg_duration else 0,
                    'total_duration_seconds': int(row.total_duration or 0),
                })

            logger.info(f"Tracking source performance: {len(results)} sources")
            return results

        except Exception as e:
            logger.error(f"Error fetching tracking source performance: {e}")
            self.db.rollback()
            return []

    async def fetch_tracking_number_performance(
        self,
        start_date: date_type,
        end_date: date_type,
        limit: int = 50,
    ) -> List[Dict]:
        """
        Aggregate call metrics grouped by tracking_number.

        Returns list of dicts with tracking_number, call_count, avg_duration,
        total_duration.
        """
        try:
            QUALIFIED_DURATION = 30
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            filters = [
                CallLevelData.call_datetime >= _start_utc,
                CallLevelData.call_datetime < _end_utc,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION,
                CallLevelData.tracking_number.isnot(None),
            ]
            if getattr(self, 'organization_id', None):
                filters.append(CallLevelData.organization_id == self.organization_id)

            rows = (
                self.db.query(
                    CallLevelData.tracking_number,
                    func.count(CallLevelData.call_id).label('call_count'),
                    func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                    func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                )
                .filter(*filters)
                .group_by(CallLevelData.tracking_number)
                .order_by(func.count(CallLevelData.call_id).desc())
                .limit(limit)
                .all()
            )

            results = []
            for row in rows:
                results.append({
                    'tracking_number': row.tracking_number,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(float(row.avg_duration), 2) if row.avg_duration else 0,
                    'total_duration_seconds': int(row.total_duration or 0),
                })

            logger.info(f"Tracking number performance: {len(results)} numbers")
            return results

        except Exception as e:
            logger.error(f"Error fetching tracking number performance: {e}")
            self.db.rollback()
            return []

    async def fetch_ctm_account_summary(
        self,
        start_date: date_type,
        end_date: date_type,
    ) -> Dict:
        """
        Summary of CTM accounts with call volumes per ctm_account_id.

        Returns dict with total_accounts and per-account call counts.
        """
        try:
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            filters = [
                CallLevelData.call_datetime >= _start_utc,
                CallLevelData.call_datetime < _end_utc,
                CallLevelData.ctm_account_id.isnot(None),
            ]
            if getattr(self, 'organization_id', None):
                filters.append(CallLevelData.organization_id == self.organization_id)

            rows = (
                self.db.query(
                    CallLevelData.ctm_account_id,
                    func.count(CallLevelData.call_id).label('call_count'),
                    func.min(CallLevelData.call_datetime).label('first_call'),
                    func.max(CallLevelData.call_datetime).label('last_call'),
                )
                .filter(*filters)
                .group_by(CallLevelData.ctm_account_id)
                .order_by(func.count(CallLevelData.call_id).desc())
                .all()
            )

            accounts = []
            for row in rows:
                accounts.append({
                    'ctm_account_id': row.ctm_account_id,
                    'call_count': row.call_count,
                    'first_call': row.first_call.isoformat() if row.first_call else None,
                    'last_call': row.last_call.isoformat() if row.last_call else None,
                })

            logger.info(f"CTM account summary: {len(accounts)} accounts")
            return {
                'total_accounts': len(accounts),
                'accounts': accounts,
            }

        except Exception as e:
            logger.error(f"Error fetching CTM account summary: {e}")
            self.db.rollback()
            return {'total_accounts': 0, 'accounts': []}

    async def fetch_first_call_analysis(
        self,
        start_date: date_type,
        end_date: date_type,
    ) -> Dict:
        """
        Analyze first-time vs repeat callers using is_first_call.

        Returns dict with first_call_count, repeat_call_count, first_call_rate,
        and avg duration comparison.
        """
        try:
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            filters = [
                CallLevelData.call_datetime >= _start_utc,
                CallLevelData.call_datetime < _end_utc,
                CallLevelData.direction == 'inbound',
                CallLevelData.is_first_call.isnot(None),
            ]
            if getattr(self, 'organization_id', None):
                filters.append(CallLevelData.organization_id == self.organization_id)

            rows = (
                self.db.query(
                    CallLevelData.is_first_call,
                    func.count(CallLevelData.call_id).label('call_count'),
                    func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                )
                .filter(*filters)
                .group_by(CallLevelData.is_first_call)
                .all()
            )

            first_count = 0
            repeat_count = 0
            first_avg_dur = 0.0
            repeat_avg_dur = 0.0

            for row in rows:
                if row.is_first_call:
                    first_count = row.call_count
                    first_avg_dur = round(float(row.avg_duration), 2) if row.avg_duration else 0
                else:
                    repeat_count = row.call_count
                    repeat_avg_dur = round(float(row.avg_duration), 2) if row.avg_duration else 0

            total = first_count + repeat_count

            logger.info(f"First call analysis: {first_count} first, {repeat_count} repeat")
            return {
                'first_call_count': first_count,
                'repeat_call_count': repeat_count,
                'total_calls': total,
                'first_call_rate': round(first_count / total * 100, 2) if total > 0 else 0,
                'first_call_avg_duration': first_avg_dur,
                'repeat_call_avg_duration': repeat_avg_dur,
            }

        except Exception as e:
            logger.error(f"Error fetching first call analysis: {e}")
            self.db.rollback()
            return {
                'first_call_count': 0,
                'repeat_call_count': 0,
                'total_calls': 0,
                'first_call_rate': 0,
                'first_call_avg_duration': 0,
                'repeat_call_avg_duration': 0,
            }

    async def fetch_source_attribution(
        self,
        start_date: date_type,
        end_date: date_type,
        limit: int = 50,
    ) -> List[Dict]:
        """
        Attribution by ga_source/ga_medium/ga_campaign from call_level_data.

        Returns list of dicts grouped by ga_source + ga_medium with call counts
        and avg duration. Uses GA parameters embedded in call records.
        """
        try:
            QUALIFIED_DURATION = 30
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            filters = [
                CallLevelData.call_datetime >= _start_utc,
                CallLevelData.call_datetime < _end_utc,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION,
                CallLevelData.ga_source.isnot(None),
            ]
            if getattr(self, 'organization_id', None):
                filters.append(CallLevelData.organization_id == self.organization_id)

            rows = (
                self.db.query(
                    CallLevelData.ga_source,
                    CallLevelData.ga_medium,
                    CallLevelData.ga_campaign,
                    func.count(CallLevelData.call_id).label('call_count'),
                    func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                )
                .filter(*filters)
                .group_by(
                    CallLevelData.ga_source,
                    CallLevelData.ga_medium,
                    CallLevelData.ga_campaign,
                )
                .order_by(func.count(CallLevelData.call_id).desc())
                .limit(limit)
                .all()
            )

            results = []
            for row in rows:
                results.append({
                    'ga_source': row.ga_source,
                    'ga_medium': row.ga_medium,
                    'ga_campaign': row.ga_campaign,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(float(row.avg_duration), 2) if row.avg_duration else 0,
                })

            logger.info(f"Source attribution: {len(results)} source/medium combinations")
            return results

        except Exception as e:
            logger.error(f"Error fetching source attribution: {e}")
            self.db.rollback()
            return []
