"""
Search Term Fetcher Mixin.

Provides methods for fetching search term performance data,
keyword recommendations, and negative keyword recommendations.
"""

from typing import Dict, List, Optional, Tuple
from datetime import date as date_type
from loguru import logger

from app.models.sqlalchemy_models import (
    SearchTermPerformance,
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
)


class SearchTermFetcherMixin:
    """Mixin providing search term data fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_search_term_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000
    ) -> Tuple[List[Dict], int]:
        """
        Fetch search term performance data aggregated by unique search term.

        IMPORTANT: This method now properly:
        1. Filters by ad_network_type = 'SEARCH' (excludes Search Partners)
        2. Aggregates metrics across all dates for each unique search term
        3. Returns accurate totals (cost, conversions, clicks) instead of daily snapshots

        The number of unique search terms will vary based on the date range:
        - 30 days: fewer unique terms
        - 90 days: more unique terms (e.g., ~8,154 for Forward Recovery Sep 22 - Dec 8)
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING SEARCH_TERM_PERFORMANCE (AGGREGATED)")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            # Fetch all search term data with SEARCH network filter (exclude Search Partners)
            query = self.db.query(SearchTermPerformance).filter(
                SearchTermPerformance.date >= start_date,
                SearchTermPerformance.date <= end_date,
                SearchTermPerformance.ad_network_type == 'SEARCH'  # KEY FILTER: Match dashboard
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(SearchTermPerformance.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(SearchTermPerformance.campaign_id.in_(campaign_ids))

            all_search_terms = query.all()

            logger.info(f"  Retrieved {len(all_search_terms)} raw rows from search_term_performance")
            logger.info(f"  Filter: ad_network_type = 'SEARCH' (excluding Search Partners)")

            # Aggregate by unique search_term + campaign_id
            search_term_aggregates = {}
            for s in all_search_terms:
                # Create unique key for each search term per campaign
                key = (s.search_term, s.campaign_id)

                if key not in search_term_aggregates:
                    search_term_aggregates[key] = {
                        'campaign_id': s.campaign_id,
                        'campaign_name': s.campaign_name,
                        'search_term': s.search_term,
                        'keyword_text': s.keyword_text,  # Use most recent
                        'search_term_match_type': s.search_term_match_type,
                        'keyword_match_type': s.keyword_match_type,
                        'impressions': 0,
                        'clicks': 0,
                        'cost_micros': 0,
                        'conversions': 0.0,
                        'conversion_value': 0.0,
                        'days_appeared': 0,
                    }

                # Aggregate metrics
                search_term_aggregates[key]['impressions'] += s.impressions or 0
                search_term_aggregates[key]['clicks'] += s.clicks or 0
                search_term_aggregates[key]['cost_micros'] += s.cost_micros or 0
                search_term_aggregates[key]['conversions'] += float(s.conversions) if s.conversions else 0
                search_term_aggregates[key]['conversion_value'] += float(s.conversions_value) if s.conversions_value else 0
                search_term_aggregates[key]['days_appeared'] += 1

                # Update keyword text to most recent non-null value
                if s.keyword_text:
                    search_term_aggregates[key]['keyword_text'] = s.keyword_text

            # Calculate derived metrics and format results
            results = []
            for key, data in search_term_aggregates.items():
                cost = data['cost_micros'] / 1_000_000
                clicks = data['clicks']
                impressions = data['impressions']
                conversions = data['conversions']
                conversion_value = data['conversion_value']

                # Calculate derived metrics
                ctr = (clicks / impressions * 100) if impressions > 0 else 0
                cpa = cost / conversions if conversions > 0 else None
                conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0

                results.append({
                    'campaign_id': data['campaign_id'],
                    'campaign_name': data['campaign_name'],
                    'search_term': data['search_term'],
                    'keyword_text': data['keyword_text'],
                    'search_term_match_type': data['search_term_match_type'],
                    'keyword_match_type': data['keyword_match_type'],
                    'impressions': impressions,
                    'clicks': clicks,
                    'cost': round(cost, 2),
                    'conversions': round(conversions, 2),
                    'conversion_value': round(conversion_value, 2),
                    'ctr': round(ctr, 2),
                    'cpa': round(cpa, 2) if cpa else None,
                    'conversion_rate': round(conversion_rate, 2),
                    'days_appeared': data['days_appeared'],
                })

            # Sort by cost DESC to show highest spend search terms first
            results.sort(key=lambda x: x['cost'], reverse=True)

            # Capture true unique count BEFORE applying the row limit
            total_unique = len(search_term_aggregates)

            # Apply limit
            results = results[:limit]

            logger.info(f"  Aggregated to {total_unique} unique search terms (showing top {len(results)})")

            if results:
                total_cost = sum(r['cost'] for r in results)
                total_clicks = sum(r['clicks'] for r in results)
                total_conversions = sum(r['conversions'] for r in results)
                logger.info(f"  Total cost: ${total_cost:,.2f}")
                logger.info(f"  Total clicks: {total_clicks:,}")
                logger.info(f"  Total conversions: {total_conversions:.1f}")
                logger.info(f"  Top 5 by cost:")
                for st in results[:5]:
                    logger.info(f"    - '{st['search_term']}': ${st['cost']:,.2f} ({st['conversions']} conv)")

            logger.info("=" * 80)
            return results, total_unique

        except Exception as e:
            logger.error(f"Error fetching search term performance: {str(e)}")
            self.db.rollback()
            return [], 0

    async def fetch_search_term_keyword_recommendations(
        self,
        campaign_ids: Optional[List[int]] = None,
        limit: int = 50
    ) -> List[Dict]:
        """
        Fetch recommended keywords to add from Search Term Keyword Optimizer.

        Returns top keyword opportunities ranked by opportunity_score.
        """
        try:
            logger.info("=" * 80)
            logger.info(f"FETCHING SEARCH_TERM_KEYWORD_RECOMMENDATIONS (limit={limit})")

            query = self.db.query(SearchTermKeywordRecommendation).filter(
                SearchTermKeywordRecommendation.confidence >= 70
            ).order_by(
                SearchTermKeywordRecommendation.opportunity_score.desc()
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(SearchTermKeywordRecommendation.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(SearchTermKeywordRecommendation.campaign_id.in_(campaign_ids))

            recommendations = query.limit(limit).all()

            logger.info(f"  Retrieved {len(recommendations)} keyword opportunity recommendations")

            result = [
                {
                    'search_term': r.search_term,
                    'campaign_id': r.campaign_id,
                    'campaign_name': r.campaign_name,
                    'opportunity_score': float(r.opportunity_score) if r.opportunity_score else 0,
                    'confidence': float(r.confidence) if r.confidence else 0,
                    'estimated_monthly_impact': float(r.estimated_monthly_impact) if r.estimated_monthly_impact else 0,
                    'conversion_rate': float(r.conversion_rate) if r.conversion_rate else 0,
                    'avg_cpa': float(r.avg_cpa) if r.avg_cpa else 0,
                    'search_volume': r.search_volume or 0,
                    'status': r.status or 'pending',
                    'created_at': r.created_at.isoformat() if r.created_at else None,
                    'baseline_category': getattr(r, 'baseline_category', 'emerging')
                }
                for r in recommendations
            ]

            logger.info("=" * 80)
            return result

        except Exception as e:
            logger.error(f"Error fetching search term keyword recommendations: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_search_term_negative_recommendations(
        self,
        campaign_ids: Optional[List[int]] = None,
        limit: int = 50
    ) -> List[Dict]:
        """
        Fetch recommended negative keywords to block.

        Returns top negative keyword opportunities ranked by risk_score.
        """
        try:
            logger.info("=" * 80)
            logger.info(f"FETCHING SEARCH_TERM_NEGATIVE_RECOMMENDATIONS (limit={limit})")

            query = self.db.query(SearchTermNegativeKeywordRecommendation).filter(
                SearchTermNegativeKeywordRecommendation.confidence >= 70
            ).order_by(
                SearchTermNegativeKeywordRecommendation.risk_score.desc()
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(SearchTermNegativeKeywordRecommendation.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(SearchTermNegativeKeywordRecommendation.campaign_id.in_(campaign_ids))

            recommendations = query.limit(limit).all()

            logger.info(f"  Retrieved {len(recommendations)} negative keyword recommendations")

            result = [
                {
                    'search_term': r.search_term,
                    'campaign_id': r.campaign_id,
                    'campaign_name': r.campaign_name,
                    'risk_score': float(r.risk_score) if r.risk_score else 0,
                    'confidence': float(r.confidence) if r.confidence else 0,
                    'estimated_monthly_savings': float(r.estimated_monthly_savings) if r.estimated_monthly_savings else 0,
                    'waste_amount': float(r.waste_amount) if r.waste_amount else 0,
                    'clicks_wasted': r.clicks_wasted or 0,
                    'conversions_lost': r.conversions_lost or 0,
                    'avg_cpa': float(r.avg_cpa) if r.avg_cpa else 0,
                    'status': r.status or 'pending',
                    'created_at': r.created_at.isoformat() if r.created_at else None
                }
                for r in recommendations
            ]

            logger.info("=" * 80)
            return result

        except Exception as e:
            logger.error(f"Error fetching search term negative recommendations: {str(e)}")
            self.db.rollback()
            return []
