"""
Context Builder Mixin

Utility methods for building aggregated metrics and overview statistics
from campaign and keyword data. Used by InsightsGenerator.
"""

from typing import Dict, Any, List


class ContextBuilderMixin:
    """Mixin providing context-building helpers for aggregating campaign metrics."""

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
