"""
Context Builder Mixin

Utility methods for building aggregated metrics and overview statistics
from campaign and keyword data. Used by InsightsGenerator.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from loguru import logger
from sqlalchemy import func

from app.models.sqlalchemy_models import (
    AdGroupPerformance,
    CampaignPerformance,
    GoogleAdsCampaign,
    KeywordPerformance,
)


class ContextBuilderMixin:
    """Mixin providing context-building helpers for aggregating campaign metrics."""

    def _calculate_confidence_score(
        self,
        data_points: int = 0,
        campaigns_analyzed: int = 0,
        days: int = 0,
        has_cost_data: bool = False,
        has_conversion_data: bool = False,
        data_warnings: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Calculate a confidence score for an AI insight based on data availability.

        Scoring factors:
        - Data volume (# of data points)
        - Campaign breadth (# of campaigns)
        - Time window (days of data)
        - Metric completeness (cost, conversion data present)
        - Data warnings (penalties for known data gaps)

        Returns:
            Dict with score (0.0–1.0), level (Low/Medium/High), label, and factors list.
        """
        score = 0.0
        factors = []

        # --- Data volume (up to 0.35) ---
        if data_points >= 500:
            score += 0.35
            factors.append(f"{data_points:,} data points")
        elif data_points >= 100:
            score += 0.25
            factors.append(f"{data_points:,} data points")
        elif data_points >= 20:
            score += 0.15
            factors.append(f"{data_points} data points")
        elif data_points > 0:
            score += 0.05
            factors.append(f"{data_points} data points (limited)")

        # --- Campaign breadth (up to 0.25) ---
        if campaigns_analyzed >= 10:
            score += 0.25
            factors.append(f"{campaigns_analyzed} campaigns analyzed")
        elif campaigns_analyzed >= 3:
            score += 0.15
            factors.append(f"{campaigns_analyzed} campaigns analyzed")
        elif campaigns_analyzed >= 2:
            score += 0.08
            factors.append(f"{campaigns_analyzed} campaigns analyzed")
        elif campaigns_analyzed == 1:
            score += 0.05
            factors.append("1 campaign analyzed")

        # --- Time window (up to 0.20) ---
        if days >= 30:
            score += 0.20
            factors.append(f"{days}-day window")
        elif days >= 14:
            score += 0.13
            factors.append(f"{days}-day window")
        elif days >= 7:
            score += 0.08
            factors.append(f"{days}-day window")
        elif days > 0:
            score += 0.03
            factors.append(f"{days}-day window (short)")

        # --- Metric completeness (up to 0.20) ---
        completeness = 0.0
        if has_cost_data:
            completeness += 0.10
            factors.append("spend data available")
        if has_conversion_data:
            completeness += 0.10
            factors.append("conversion data available")
        score += completeness

        # --- Penalties for data warnings ---
        if data_warnings:
            penalty = min(0.15, len(data_warnings) * 0.05)
            score = max(0.0, score - penalty)
            factors.append(f"{len(data_warnings)} data warning(s)")

        score = round(min(score, 1.0), 2)

        if score >= 0.70:
            level = "High"
            label = "High Confidence"
        elif score >= 0.40:
            level = "Medium"
            label = "Medium Confidence"
        else:
            level = "Low"
            label = "Low Confidence"

        return {
            "score": score,
            "level": level,
            "label": label,
            "factors": factors,
        }

    def _calculate_aggregate_metrics(self, campaign_data: List[Dict]) -> Dict[str, Any]:
        """Calculate aggregate metrics from campaign data."""
        if not campaign_data:
            return {}

        total_impressions = sum(c.get("impressions", 0) for c in campaign_data)
        total_clicks = sum(c.get("clicks", 0) for c in campaign_data)
        total_conversions = sum(c.get("conversions", 0) for c in campaign_data)
        total_cost = sum(c.get("cost", 0) for c in campaign_data)
        total_value = sum(c.get("conversion_value", 0) for c in campaign_data)

        return {
            "total_impressions": total_impressions,
            "total_clicks": total_clicks,
            "total_conversions": total_conversions,
            "total_cost": round(total_cost, 2),
            "total_conversion_value": round(total_value, 2),
            "overall_ctr": round(total_clicks / total_impressions * 100, 2) if total_impressions > 0 else 0,
            "overall_cpa": round(total_cost / total_conversions, 2) if total_conversions > 0 else 0,
            "overall_roas": round(total_value / total_cost, 2) if total_cost > 0 else 0
        }

    def _summarize_keyword_performance(self, keyword_data: List[Dict]) -> Dict[str, Any]:
        """Summarize keyword performance data."""
        if not keyword_data:
            return {}

        quality_scores = [k.get("quality_score") for k in keyword_data if k.get("quality_score")]
        avg_quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0
        missing_qs = len(keyword_data) - len(quality_scores)

        result = {
            "total_keywords": len(keyword_data),
            "average_quality_score": round(avg_quality_score, 1),
            "keywords_with_conversions": len([k for k in keyword_data if k.get("conversions", 0) > 0])
        }
        if missing_qs > 0:
            result["keywords_missing_quality_score"] = missing_qs
        return result

    def _generate_overview_stats(self, campaign_data: List[Dict]) -> Dict[str, Any]:
        """Generate overview statistics."""
        if not campaign_data:
            return {"message": "No data available for the specified period"}

        unique_campaigns = set(c.get("campaign_id") for c in campaign_data)
        metrics = self._calculate_aggregate_metrics(campaign_data)

        return {
            "total_campaigns": len(unique_campaigns),
            "data_points": len(campaign_data),
            **metrics
        }

    def _get_google_data_freshness(
        self,
        campaign_ids: Optional[List[int]] = None,
        customer_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Query the most recent sync timestamp across Google Ads tables and return
        a freshness descriptor matching the shape used by MetaDataFetcher.

        Checks AdGroupPerformance and CampaignPerformance via max(date), and
        KeywordPerformance via max(updated_at) which has an onupdate trigger.

        When customer_ids are provided, also returns a per_account breakdown so
        callers can surface staleness for individual accounts even when the global
        max date looks fresh (e.g. one healthy account masking three stale ones).

        Returns:
            Dict with latest_data_date, last_synced_at, data_age_hours,
            freshness_status ('fresh' | 'stale' | 'very_stale' | 'unknown'),
            freshness_warning (str or None), and optionally per_account dict
            keyed by customer_id with the same shape per entry.
        """
        def _freshness_for(cust_id=None, camp_ids=None) -> Dict[str, Any]:
            """Compute freshness for a single account or campaign set."""
            candidates = []

            gads_q = self.db.query(func.max(AdGroupPerformance.date).label("latest"))
            if camp_ids:
                gads_q = gads_q.filter(AdGroupPerformance.campaign_id.in_(camp_ids))
            row = gads_q.first()
            if row and row.latest:
                candidates.append(row.latest)

            cp_q = self.db.query(func.max(CampaignPerformance.date).label("latest"))
            if camp_ids:
                cp_q = cp_q.filter(CampaignPerformance.campaign_id.in_(camp_ids))
            elif cust_id is not None:
                cp_q = cp_q.filter(CampaignPerformance.customer_id == cust_id)
            row = cp_q.first()
            if row and row.latest:
                candidates.append(row.latest)

            kp_q = self.db.query(func.max(KeywordPerformance.updated_at).label("latest"))
            if camp_ids:
                kp_q = kp_q.filter(KeywordPerformance.campaign_id.in_(camp_ids))
            elif cust_id is not None:
                kp_q = kp_q.filter(KeywordPerformance.customer_id == cust_id)
            row = kp_q.first()
            if row and row.latest:
                candidates.append(row.latest)

            # Campaign catalog freshness (google_ads_campaigns.updated_at)
            cat_q = self.db.query(
                func.max(GoogleAdsCampaign.updated_at).label("latest")
            )
            if camp_ids:
                cat_q = cat_q.filter(
                    GoogleAdsCampaign.campaign_id.in_(camp_ids)
                )
            elif cust_id is not None:
                cat_q = cat_q.filter(
                    GoogleAdsCampaign.customer_id == cust_id
                )
            cat_row = cat_q.first()
            if cat_row and cat_row.latest:
                candidates.append(cat_row.latest)

            if not candidates:
                return {
                    "latest_data_date": None,
                    "last_synced_at": None,
                    "data_age_hours": None,
                    "freshness_status": "unknown",
                    "freshness_warning": "Unable to determine data freshness",
                }

            latest = max(candidates)
            sync_time = latest if isinstance(latest, datetime) else datetime.combine(latest, datetime.min.time())
            if sync_time.tzinfo is None:
                sync_time = sync_time.replace(tzinfo=timezone.utc)

            now = datetime.now(timezone.utc)
            hours_old = (now - sync_time).total_seconds() / 3600
            latest_date = latest.date() if isinstance(latest, datetime) else latest

            result = {
                "latest_data_date": latest_date.isoformat(),
                "last_synced_at": sync_time.isoformat(),
                "data_age_hours": round(hours_old, 1),
                "freshness_status": (
                    "fresh" if hours_old < 24
                    else "stale" if hours_old < 72
                    else "very_stale"
                ),
                "freshness_warning": (
                    None if hours_old < 24
                    else f"Data is {round(hours_old / 24, 1)} days old"
                ),
            }

            # Add catalog sync timestamp when available
            if cat_row and cat_row.latest:
                cat_ts = cat_row.latest
                cat_time = (
                    cat_ts
                    if isinstance(cat_ts, datetime)
                    else datetime.combine(cat_ts, datetime.min.time())
                )
                if cat_time.tzinfo is None:
                    cat_time = cat_time.replace(tzinfo=timezone.utc)
                result["catalog_synced_at"] = cat_time.isoformat()

            return result

        try:
            # Global result — same as before for backward compatibility.
            # Uses max(date) across all filtered rows, so one fresh account can
            # mask stale ones. Per-account breakdown below fixes that.
            global_result = _freshness_for(camp_ids=campaign_ids)

            # Per-account breakdown: one entry per customer_id so callers can
            # detect accounts that stopped syncing even when the global is fresh.
            if customer_ids:
                per_account = {}
                for cust_id in customer_ids:
                    per_account[cust_id] = _freshness_for(cust_id=cust_id)
                    logger.debug(
                        f"[Freshness] account {cust_id}: "
                        f"{per_account[cust_id].get('latest_data_date')} "
                        f"({per_account[cust_id].get('data_age_hours')}h old)"
                    )
                global_result["per_account"] = per_account

            return global_result

        except Exception as e:
            logger.warning(f"Error getting Google data freshness: {e}")
            return {
                "latest_data_date": None,
                "last_synced_at": None,
                "data_age_hours": None,
                "freshness_status": "unknown",
                "freshness_warning": "Unable to determine data freshness",
            }

    def _get_ga4_data_freshness(
        self,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Query the most recent date from ga4_summary_daily for an organization
        and return a freshness descriptor using the same shape as
        _get_google_data_freshness().

        Uses raw SQL since ga4_summary_daily has no SQLAlchemy model.
        """
        from sqlalchemy import text

        try:
            sql = text(
                "SELECT MAX(date) AS latest FROM ga4_summary_daily "
                "WHERE organization_id = :org_id"
            )
            row = self.db.execute(sql, {"org_id": organization_id}).first()

            if not row or not row.latest:
                return {
                    "latest_data_date": None,
                    "last_synced_at": None,
                    "data_age_hours": None,
                    "freshness_status": "unknown",
                    "freshness_warning": "No GA4 data available",
                }

            latest = row.latest
            sync_time = (
                latest if isinstance(latest, datetime)
                else datetime.combine(latest, datetime.min.time())
            )
            if sync_time.tzinfo is None:
                sync_time = sync_time.replace(tzinfo=timezone.utc)

            now = datetime.now(timezone.utc)
            hours_old = (now - sync_time).total_seconds() / 3600
            latest_date = latest.date() if isinstance(latest, datetime) else latest

            return {
                "latest_data_date": latest_date.isoformat(),
                "last_synced_at": sync_time.isoformat(),
                "data_age_hours": round(hours_old, 1),
                "freshness_status": (
                    "fresh" if hours_old < 24
                    else "stale" if hours_old < 72
                    else "very_stale"
                ),
                "freshness_warning": (
                    None if hours_old < 24
                    else f"GA4 data is {round(hours_old / 24, 1)} days old"
                ),
            }

        except Exception as e:
            logger.warning(f"Error getting GA4 data freshness: {e}")
            return {
                "latest_data_date": None,
                "last_synced_at": None,
                "data_age_hours": None,
                "freshness_status": "unknown",
                "freshness_warning": "Unable to determine GA4 data freshness",
            }

    def _get_salesforce_data_freshness(
        self,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Query the most recent synced_at from organization_salesforce_leads
        for an organization. Returns same shape as _get_google_data_freshness().
        """
        from sqlalchemy import text

        try:
            sql = text(
                "SELECT MAX(synced_at) AS latest FROM organization_salesforce_leads "
                "WHERE organization_id = :org_id"
            )
            row = self.db.execute(sql, {"org_id": organization_id}).first()

            if not row or not row.latest:
                return {
                    "latest_data_date": None,
                    "last_synced_at": None,
                    "data_age_hours": None,
                    "freshness_status": "unknown",
                    "freshness_warning": "No Salesforce data available",
                }

            latest = row.latest
            sync_time = (
                latest if isinstance(latest, datetime)
                else datetime.combine(latest, datetime.min.time())
            )
            if sync_time.tzinfo is None:
                sync_time = sync_time.replace(tzinfo=timezone.utc)

            now = datetime.now(timezone.utc)
            hours_old = (now - sync_time).total_seconds() / 3600
            latest_date = latest.date() if isinstance(latest, datetime) else latest

            return {
                "latest_data_date": latest_date.isoformat(),
                "last_synced_at": sync_time.isoformat(),
                "data_age_hours": round(hours_old, 1),
                "freshness_status": (
                    "fresh" if hours_old < 24
                    else "stale" if hours_old < 72
                    else "very_stale"
                ),
                "freshness_warning": (
                    None if hours_old < 24
                    else f"Salesforce data is {round(hours_old / 24, 1)} days old"
                ),
            }

        except Exception as e:
            logger.warning(f"Error getting Salesforce data freshness: {e}")
            return {
                "latest_data_date": None,
                "last_synced_at": None,
                "data_age_hours": None,
                "freshness_status": "unknown",
                "freshness_warning": "Unable to determine Salesforce data freshness",
            }

    def _get_ctm_data_freshness(
        self,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Query the most recent call_datetime from call_level_data
        for an organization. Returns same shape as _get_google_data_freshness().
        """
        from sqlalchemy import text

        try:
            sql = text(
                "SELECT MAX(call_datetime) AS latest FROM call_level_data "
                "WHERE organization_id = :org_id"
            )
            row = self.db.execute(sql, {"org_id": organization_id}).first()

            if not row or not row.latest:
                return {
                    "latest_data_date": None,
                    "last_synced_at": None,
                    "data_age_hours": None,
                    "freshness_status": "unknown",
                    "freshness_warning": "No CTM call data available",
                }

            latest = row.latest
            sync_time = (
                latest if isinstance(latest, datetime)
                else datetime.combine(latest, datetime.min.time())
            )
            if sync_time.tzinfo is None:
                sync_time = sync_time.replace(tzinfo=timezone.utc)

            now = datetime.now(timezone.utc)
            hours_old = (now - sync_time).total_seconds() / 3600
            latest_date = latest.date() if isinstance(latest, datetime) else latest

            return {
                "latest_data_date": latest_date.isoformat(),
                "last_synced_at": sync_time.isoformat(),
                "data_age_hours": round(hours_old, 1),
                "freshness_status": (
                    "fresh" if hours_old < 24
                    else "stale" if hours_old < 72
                    else "very_stale"
                ),
                "freshness_warning": (
                    None if hours_old < 24
                    else f"CTM data is {round(hours_old / 24, 1)} days old"
                ),
            }

        except Exception as e:
            logger.warning(f"Error getting CTM data freshness: {e}")
            return {
                "latest_data_date": None,
                "last_synced_at": None,
                "data_age_hours": None,
                "freshness_status": "unknown",
                "freshness_warning": "Unable to determine CTM data freshness",
            }
