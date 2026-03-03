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
    GoogleAdsData,
    CampaignPerformance,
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

        return {
            "total_keywords": len(keyword_data),
            "average_quality_score": round(avg_quality_score, 1),
            "keywords_with_conversions": len([k for k in keyword_data if k.get("conversions", 0) > 0])
        }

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

        Checks GoogleAdsData and CampaignPerformance via max(date), and
        KeywordPerformance via max(updated_at) which has an onupdate trigger.

        Returns:
            Dict with latest_data_date, last_synced_at, data_age_hours,
            freshness_status ('fresh' | 'stale' | 'very_stale' | 'unknown'),
            and freshness_warning (str or None).
        """
        try:
            # Each sub-query returns the max data date for the relevant table.
            # CampaignPerformance.updated_at has no onupdate trigger so we use
            # max(date) across all three tables for consistency.

            gads_q = self.db.query(
                func.max(GoogleAdsData.date).label("latest")
            )
            if campaign_ids:
                gads_q = gads_q.filter(GoogleAdsData.campaign_id.in_(campaign_ids))

            cp_q = self.db.query(
                func.max(CampaignPerformance.date).label("latest")
            )
            if campaign_ids:
                cp_q = cp_q.filter(CampaignPerformance.campaign_id.in_(campaign_ids))
            elif customer_ids:
                cp_q = cp_q.filter(CampaignPerformance.customer_id.in_(customer_ids))

            kp_q = self.db.query(
                func.max(KeywordPerformance.updated_at).label("latest")
            )
            if campaign_ids:
                kp_q = kp_q.filter(KeywordPerformance.campaign_id.in_(campaign_ids))
            elif customer_ids:
                kp_q = kp_q.filter(KeywordPerformance.customer_id.in_(customer_ids))

            # Collect non-null results and take the most recent
            candidates = []
            for q in (gads_q, cp_q, kp_q):
                row = q.first()
                if row and row.latest:
                    candidates.append(row.latest)

            if not candidates:
                return {
                    "latest_data_date": None,
                    "last_synced_at": None,
                    "data_age_hours": None,
                    "freshness_status": "unknown",
                    "freshness_warning": "Unable to determine data freshness",
                }

            latest = max(candidates)

            # Normalise to UTC-aware datetime for age calculation
            sync_time = latest if isinstance(latest, datetime) else datetime.combine(latest, datetime.min.time())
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
                    else f"Data is {round(hours_old / 24, 1)} days old"
                ),
            }

        except Exception as e:
            logger.warning(f"Error getting Google data freshness: {e}")
            return {
                "latest_data_date": None,
                "last_synced_at": None,
                "data_age_hours": None,
                "freshness_status": "unknown",
                "freshness_warning": "Unable to determine data freshness",
            }
