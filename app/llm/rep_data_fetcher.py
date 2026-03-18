"""
Rep Performance Data Fetcher for AI Analyst.

Queries rep_daily_stats and dialer_call_attempts tables to provide
rep performance data for Claude analysis. Follows GA4DataFetcher pattern.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Any
from sqlalchemy import text
from sqlalchemy.orm import Session
from loguru import logger


class RepDataFetcher:
    """
    Fetches rep/dialer performance data for AI analysis.

    Provides per-rep call metrics, speed-to-call measurements,
    hourly distributions, and facility breakdowns.
    """

    def __init__(self, db: Session, organization_id: Optional[str] = None):
        self.db = db
        self.organization_id = organization_id

    def fetch_rep_summary(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        rep_ids: Optional[List[int]] = None,
        limit: int = 30,
    ) -> Dict[str, Any]:
        """
        Fetch aggregated rep performance metrics from rep_daily_stats.

        Returns per-rep: total_calls, answer_rate, transfer_rate,
        avg_ring_time, avg_talk_time, completion_rate.
        """
        try:
            if not end_date:
                end_date = datetime.now(timezone.utc)
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching rep summary ({start_date.date()} to {end_date.date()})")

            rep_filter = ""
            org_filter = ""
            params: dict = {
                "start_date": start_date.date() if hasattr(start_date, 'date') else start_date,
                "end_date": end_date.date() if hasattr(end_date, 'date') else end_date,
                "limit": limit,
            }

            if rep_ids:
                rep_filter = "AND rds.rep_id = ANY(:rep_ids)"
                params["rep_ids"] = rep_ids

            org_filter = ""
            if self.organization_id:
                org_filter = " AND rds.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(text(
                "SELECT"
                " rds.rep_id,"
                " rds.rep_name,"
                " SUM(rds.total_calls) AS total_calls,"
                " SUM(rds.calls_answered) AS calls_answered,"
                " SUM(rds.calls_transferred) AS calls_transferred,"
                " SUM(rds.calls_completed) AS calls_completed,"
                " SUM(rds.no_answers) AS no_answers,"
                " SUM(rds.voicemails) AS voicemails,"
                " AVG(rds.answer_rate) AS avg_answer_rate,"
                " AVG(rds.transfer_rate) AS avg_transfer_rate,"
                " AVG(rds.completion_rate) AS avg_completion_rate,"
                " AVG(rds.avg_ring_time) AS avg_ring_time,"
                " AVG(rds.avg_wait_time) AS avg_wait_time,"
                " AVG(rds.avg_talk_time) AS avg_talk_time,"
                " SUM(rds.total_session_time_seconds) AS total_session_time,"
                " SUM(rds.unique_leads_called) AS unique_leads_called,"
                " COUNT(DISTINCT rds.stat_date) AS days_active"
                " FROM rep_daily_stats rds"
                " WHERE rds.stat_date >= :start_date"
                " AND rds.stat_date <= :end_date"
                " " + rep_filter
                + org_filter +
                " GROUP BY rds.rep_id, rds.rep_name"
                " ORDER BY SUM(rds.total_calls) DESC"
                " LIMIT :limit"
            ), params).fetchall()

            reps = []
            totals = {
                "total_calls": 0, "calls_answered": 0, "calls_transferred": 0,
                "unique_leads": 0, "reps_active": len(rows),
            }

            for row in rows:
                (rep_id, rep_name, total_calls, answered, transferred, completed,
                 no_answers, voicemails, answer_rate, transfer_rate, completion_rate,
                 ring_time, wait_time, talk_time, session_time, leads_called, days_active) = row

                total_calls = total_calls or 0
                totals["total_calls"] += total_calls
                totals["calls_answered"] += (answered or 0)
                totals["calls_transferred"] += (transferred or 0)
                totals["unique_leads"] += (leads_called or 0)

                reps.append({
                    "rep_id": rep_id,
                    "name": rep_name or f"Rep #{rep_id}",
                    "total_calls": total_calls,
                    "calls_answered": answered or 0,
                    "calls_transferred": transferred or 0,
                    "calls_completed": completed or 0,
                    "no_answers": no_answers or 0,
                    "voicemails": voicemails or 0,
                    "answer_rate": round(float(answer_rate), 1) if answer_rate else 0,
                    "transfer_rate": round(float(transfer_rate), 1) if transfer_rate else 0,
                    "completion_rate": round(float(completion_rate), 1) if completion_rate else 0,
                    "avg_ring_time_seconds": round(float(ring_time)) if ring_time else 0,
                    "avg_wait_time_seconds": round(float(wait_time)) if wait_time else 0,
                    "avg_talk_time_seconds": round(float(talk_time)) if talk_time else 0,
                    "total_session_hours": round(float(session_time or 0) / 3600, 1),
                    "unique_leads_called": leads_called or 0,
                    "days_active": days_active or 0,
                })

            if totals["total_calls"] > 0:
                totals["overall_answer_rate"] = round(
                    totals["calls_answered"] / totals["total_calls"] * 100, 1
                )
                totals["overall_transfer_rate"] = round(
                    totals["calls_transferred"] / totals["calls_answered"] * 100, 1
                ) if totals["calls_answered"] else 0
            else:
                totals["overall_answer_rate"] = 0
                totals["overall_transfer_rate"] = 0

            logger.info(f"Rep summary: {len(reps)} reps, {totals['total_calls']} total calls")
            return {"reps": reps, "totals": totals}

        except Exception as e:
            logger.warning(f"Error fetching rep summary: {e}")
            return {}

    def fetch_rep_hourly_distribution(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """
        Fetch hourly call distribution across all reps.

        Uses calls_by_hour JSONB from rep_daily_stats to identify
        peak calling hours and staffing gaps.
        """
        try:
            if not end_date:
                end_date = datetime.now(timezone.utc)
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching rep hourly distribution ({start_date.date()} to {end_date.date()})")

            params = {
                "start_date": start_date.date() if hasattr(start_date, 'date') else start_date,
                "end_date": end_date.date() if hasattr(end_date, 'date') else end_date,
            }
            org_filter = ""
            if self.organization_id:
                org_filter = "AND organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(text(f"""
                SELECT calls_by_hour
                FROM rep_daily_stats
                WHERE stat_date >= :start_date
                  AND stat_date <= :end_date
                  AND calls_by_hour IS NOT NULL
                  {org_filter}
            """), params).fetchall()

            # Aggregate across all rows
            hourly_totals: Dict[str, int] = {}
            for (calls_by_hour,) in rows:
                if calls_by_hour and isinstance(calls_by_hour, dict):
                    for hour_str, count in calls_by_hour.items():
                        hourly_totals[hour_str] = hourly_totals.get(hour_str, 0) + (count or 0)

            if not hourly_totals:
                return []

            results = []
            for hour in range(24):
                hour_str = str(hour)
                calls = hourly_totals.get(hour_str, 0)
                results.append({
                    "hour": hour,
                    "hour_label": f"{hour:02d}:00",
                    "total_calls": calls,
                })

            total = sum(r["total_calls"] for r in results)
            if total > 0:
                for r in results:
                    r["pct_of_total"] = round(r["total_calls"] / total * 100, 1)

            peak_hour = max(results, key=lambda x: x["total_calls"])
            logger.info(f"Hourly distribution: peak at {peak_hour['hour_label']} with {peak_hour['total_calls']} calls")
            return results

        except Exception as e:
            logger.warning(f"Error fetching hourly distribution: {e}")
            return []

    def fetch_speed_to_call(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        facility_name: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """
        Calculate speed-to-call: time from lead creation to first call attempt.

        Joins power_dialer_leads.created_at to MIN(dialer_call_attempts.started_at)
        per lead to measure response time.
        """
        try:
            if not end_date:
                end_date = datetime.now(timezone.utc)
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching speed-to-call ({start_date.date()} to {end_date.date()})")

            facility_filter = ""
            org_filter_dca = ""
            org_filter_pdl = ""
            params: dict = {
                "start_date": start_date,
                "end_date": end_date,
            }

            if facility_name:
                facility_filter = "AND pdl.facility_name ILIKE :facility_name"
                params["facility_name"] = f"%{facility_name}%"

            if self.organization_id:
                org_filter_dca = " AND dca.organization_id = :org_id"
                org_filter_pdl = " AND pdl.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(text(
                "WITH lead_first_call AS ("
                " SELECT"
                " dca.lead_id,"
                " MIN(dca.started_at) AS first_call_at"
                " FROM dialer_call_attempts dca"
                " WHERE dca.started_at >= :start_date"
                " AND dca.started_at <= :end_date"
                " AND dca.lead_id IS NOT NULL"
                " " + org_filter_dca +
                " GROUP BY dca.lead_id"
                " )"
                " SELECT"
                " pdl.facility_name,"
                " COUNT(*) AS leads_with_calls,"
                " AVG(EXTRACT(EPOCH FROM (lfc.first_call_at - pdl.created_at)) / 60.0) AS avg_response_minutes,"
                " PERCENTILE_CONT(0.5) WITHIN GROUP ("
                " ORDER BY EXTRACT(EPOCH FROM (lfc.first_call_at - pdl.created_at)) / 60.0"
                " ) AS median_response_minutes,"
                " PERCENTILE_CONT(0.9) WITHIN GROUP ("
                " ORDER BY EXTRACT(EPOCH FROM (lfc.first_call_at - pdl.created_at)) / 60.0"
                " ) AS p90_response_minutes,"
                " MIN(EXTRACT(EPOCH FROM (lfc.first_call_at - pdl.created_at)) / 60.0) AS fastest_response_minutes,"
                " MAX(EXTRACT(EPOCH FROM (lfc.first_call_at - pdl.created_at)) / 60.0) AS slowest_response_minutes"
                " FROM power_dialer_leads pdl"
                " INNER JOIN lead_first_call lfc ON lfc.lead_id = pdl.id"
                " WHERE pdl.created_at >= :start_date"
                " AND pdl.created_at <= :end_date"
                " AND (lfc.first_call_at - pdl.created_at) > INTERVAL '0 seconds'"
                " AND (lfc.first_call_at - pdl.created_at) < INTERVAL '7 days'"
                " " + facility_filter
                + org_filter_pdl +
                " GROUP BY pdl.facility_name"
                " ORDER BY COUNT(*) DESC"
            ), params).fetchall()

            if not rows:
                return {}

            facilities = []
            total_leads = 0
            weighted_response = 0.0

            for row in rows:
                (fac_name, leads, avg_min, median_min, p90_min, fastest, slowest) = row
                leads = leads or 0
                avg_min = float(avg_min) if avg_min else 0
                total_leads += leads
                weighted_response += avg_min * leads

                facilities.append({
                    "facility_name": fac_name or "Unknown",
                    "leads_with_calls": leads,
                    "avg_response_minutes": round(avg_min, 1),
                    "median_response_minutes": round(float(median_min), 1) if median_min else 0,
                    "p90_response_minutes": round(float(p90_min), 1) if p90_min else 0,
                    "fastest_response_minutes": round(float(fastest), 1) if fastest else 0,
                    "slowest_response_minutes": round(float(slowest), 1) if slowest else 0,
                })

            overall_avg = round(weighted_response / total_leads, 1) if total_leads else 0

            result = {
                "overall_avg_response_minutes": overall_avg,
                "total_leads_measured": total_leads,
                "by_facility": facilities,
            }

            logger.info(
                f"Speed to call: avg {overall_avg} min across {total_leads} leads, "
                f"{len(facilities)} facilities"
            )
            return result

        except Exception as e:
            logger.warning(f"Error fetching speed to call: {e}")
            return {}

    def fetch_facility_rep_breakdown(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """
        Fetch per-facility rep performance using calls_by_facility JSONB
        and transfers_by_facility JSONB from rep_daily_stats.
        """
        try:
            if not end_date:
                end_date = datetime.now(timezone.utc)
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching facility rep breakdown ({start_date.date()} to {end_date.date()})")

            params = {
                "start_date": start_date.date() if hasattr(start_date, 'date') else start_date,
                "end_date": end_date.date() if hasattr(end_date, 'date') else end_date,
            }
            org_filter = ""
            if self.organization_id:
                org_filter = "AND rds.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(text(f"""
                SELECT
                    rds.rep_id,
                    rds.rep_name,
                    rds.calls_by_facility,
                    rds.transfers_by_facility
                FROM rep_daily_stats rds
                WHERE rds.stat_date >= :start_date
                  AND rds.stat_date <= :end_date
                  AND rds.calls_by_facility IS NOT NULL
                  {org_filter}
            """), params).fetchall()

            # Aggregate: facility → {calls, transfers} across all days/reps
            facility_stats: Dict[str, Dict[str, int]] = {}
            for (rep_id, rep_name, calls_json, transfers_json) in rows:
                if calls_json and isinstance(calls_json, dict):
                    for fac, count in calls_json.items():
                        if fac not in facility_stats:
                            facility_stats[fac] = {"calls": 0, "transfers": 0}
                        facility_stats[fac]["calls"] += (count or 0)
                if transfers_json and isinstance(transfers_json, dict):
                    for fac, count in transfers_json.items():
                        if fac in facility_stats:
                            facility_stats[fac]["transfers"] += (count or 0)

            results = []
            for fac_name, stats in sorted(facility_stats.items(), key=lambda x: x[1]["calls"], reverse=True):
                calls = stats["calls"]
                transfers = stats["transfers"]
                results.append({
                    "facility_name": fac_name,
                    "total_calls": calls,
                    "total_transfers": transfers,
                    "transfer_rate": round(transfers / calls * 100, 1) if calls else 0,
                })

            logger.info(f"Facility rep breakdown: {len(results)} facilities")
            return results

        except Exception as e:
            logger.warning(f"Error fetching facility rep breakdown: {e}")
            return []

    def fetch_comprehensive_rep_data(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        rep_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Fetch all rep data sources in one call.

        Returns a dict suitable for merging into the Claude context.
        Mirrors GA4DataFetcher.fetch_comprehensive_ga4_data() pattern.
        """
        result = {}

        summary = self.fetch_rep_summary(start_date, end_date, rep_ids)
        if summary:
            result["rep_summary"] = summary

        speed = self.fetch_speed_to_call(start_date, end_date)
        if speed:
            result["speed_to_call"] = speed

        hourly = self.fetch_rep_hourly_distribution(start_date, end_date)
        if hourly:
            result["rep_hourly_distribution"] = hourly

        facility_breakdown = self.fetch_facility_rep_breakdown(start_date, end_date)
        if facility_breakdown:
            result["rep_facility_breakdown"] = facility_breakdown

        if result:
            logger.info(
                f"Rep data fetched: {len(summary.get('reps', []))} reps, "
                f"speed-to-call: {speed.get('overall_avg_response_minutes', 'N/A')} min avg"
            )

        return result
