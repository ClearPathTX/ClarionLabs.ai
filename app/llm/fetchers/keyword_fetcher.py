"""
Keyword performance data fetcher mixin.

Handles: fetch_keyword_performance.
"""

from typing import Dict, List, Optional, Tuple
from datetime import date as date_type
from loguru import logger

from app.models.sqlalchemy_models import KeywordPerformance
from app.llm.fetchers._outlier_thresholds import (
    CPA_OUTLIER_THRESHOLD as _CPA_OUTLIER_THRESHOLD,
    CPC_OUTLIER_THRESHOLD as _CPC_OUTLIER_THRESHOLD,
    CTR_MAX_VALID as _CTR_MAX_VALID,
)


class KeywordFetcherMixin:
    """Mixin providing keyword performance data fetching methods."""

    async def fetch_keyword_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000
    ) -> Tuple[List[Dict], int]:
        """Fetch keyword performance data aggregated by keyword text.

        IMPORTANT: This now aggregates metrics across all dates for each keyword,
        giving accurate totals (cost, conversions, clicks) instead of daily snapshots.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING KEYWORD_PERFORMANCE (AGGREGATED)")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            # Fetch keyword rows, deduplicated per (keyword_text, match_type, campaign_id, date).
            #
            # CPTS sync creates one row per (keyword, date) per organization_id it syncs for,
            # leading to duplicate rows across org_ids with identical or inconsistent values.
            # Filtering by organization_id returns an incomplete subset; removing the filter
            # and deduplicating at the DB level via DISTINCT ON gives accurate per-day rows.
            # campaign_ids come from FacilityRegistry (org-scoped), so no org_id filter needed.
            query = self.db.query(KeywordPerformance).filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(KeywordPerformance.campaign_id.in_(campaign_ids))
            elif getattr(self, 'organization_id', None):
                # Fallback: no campaign scope → use org_id to prevent cross-org exposure.
                query = query.filter(KeywordPerformance.organization_id == self.organization_id)

            # DISTINCT ON (keyword_text, match_type, campaign_id, date) — pick the row with
            # highest cost_micros per (keyword, date) combination to get the most complete value.
            query = query.order_by(
                KeywordPerformance.keyword_text,
                KeywordPerformance.match_type,
                KeywordPerformance.campaign_id,
                KeywordPerformance.date,
                KeywordPerformance.cost_micros.desc(),
            ).distinct(
                KeywordPerformance.keyword_text,
                KeywordPerformance.match_type,
                KeywordPerformance.campaign_id,
                KeywordPerformance.date,
            )

            all_keywords = query.all()

            logger.info(f"  Retrieved {len(all_keywords)} deduplicated keyword rows")

            # Aggregate by keyword_text + match_type + campaign_id
            keyword_aggregates = {}
            for k in all_keywords:
                # Create unique key for each keyword variant
                key = (k.keyword_text, k.match_type, k.campaign_id)

                if key not in keyword_aggregates:
                    keyword_aggregates[key] = {
                        'campaign_id': k.campaign_id,
                        'campaign_name': k.campaign_name,
                        'ad_group_name': k.ad_group_name,
                        'keyword_text': k.keyword_text,
                        'match_type': k.match_type,
                        'quality_score': k.quality_score,  # Use most recent
                        'first_quality_score': k.quality_score,  # Track first non-null for trend
                        'keyword_status': k.keyword_status,
                        'impressions': 0,
                        'clicks': 0,
                        'conversions': 0.0,
                        'cost_micros': 0,
                        'conversion_value': 0.0,
                    }

                # Aggregate metrics
                keyword_aggregates[key]['impressions'] += k.impressions or 0
                keyword_aggregates[key]['clicks'] += k.clicks or 0
                keyword_aggregates[key]['conversions'] += float(k.conversions) if k.conversions else 0
                keyword_aggregates[key]['cost_micros'] += k.cost_micros or 0
                keyword_aggregates[key]['conversion_value'] += float(k.conversion_value) if k.conversion_value else 0

                # Track first and last non-null QS for trend computation
                if k.quality_score:
                    if keyword_aggregates[key]['first_quality_score'] is None:
                        keyword_aggregates[key]['first_quality_score'] = k.quality_score
                    keyword_aggregates[key]['quality_score'] = k.quality_score  # stays as most recent

            # Calculate derived metrics and format results
            results = []
            for key, data in keyword_aggregates.items():
                cost = data['cost_micros'] / 1_000_000
                clicks = data['clicks']
                impressions = data['impressions']
                conversions = data['conversions']

                # Calculate derived metrics
                ctr = (clicks / impressions * 100) if impressions > 0 else 0
                avg_cpc = cost / clicks if clicks > 0 else 0
                cpa = cost / conversions if conversions > 0 else None
                conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0

                # Outlier detection
                ctr_is_outlier = ctr > _CTR_MAX_VALID
                cpa_is_outlier = cpa is not None and cpa > _CPA_OUTLIER_THRESHOLD
                cpc_is_outlier = avg_cpc > _CPC_OUTLIER_THRESHOLD

                if ctr_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] Impossible CTR for keyword '{data['keyword_text']}' "
                        f"({data['match_type']}): {ctr:.2f}% (clicks={clicks}, impressions={impressions}). Capping at 100%."
                    )
                    ctr = 100.0
                if cpa_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] CPA outlier for keyword '{data['keyword_text']}' "
                        f"({data['match_type']}): ${cpa:,.2f}. Flagging."
                    )
                if cpc_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] CPC outlier for keyword '{data['keyword_text']}' "
                        f"({data['match_type']}): ${avg_cpc:.2f}. Flagging."
                    )

                # Compute QS trend from first → last non-null value
                first_qs = data.get('first_quality_score')
                last_qs = data['quality_score']
                if first_qs and last_qs:
                    qs_change = last_qs - first_qs
                    qs_trend = "IMPROVING" if qs_change > 0 else "DECLINING" if qs_change < 0 else "STABLE"
                else:
                    qs_change = 0
                    qs_trend = "STABLE"

                results.append({
                    'campaign_id': data['campaign_id'],
                    'campaign_name': data['campaign_name'],
                    'ad_group_name': data['ad_group_name'],
                    'keyword_text': data['keyword_text'],
                    'match_type': data['match_type'],
                    'quality_score': data['quality_score'],
                    'qs_trend': qs_trend,
                    'qs_change': qs_change,
                    'keyword_status': data['keyword_status'],
                    'impressions': impressions,
                    'clicks': clicks,
                    'conversions': round(conversions, 2),
                    'cost': round(cost, 2),
                    'cost_per_conversion': round(cpa, 2) if cpa else None,
                    'ctr': round(ctr, 2),
                    'conversion_rate': round(conversion_rate, 2),
                    'average_cpc': round(avg_cpc, 2),
                    'cpa_is_outlier': cpa_is_outlier,
                    'ctr_is_outlier': ctr_is_outlier,
                    'cpc_is_outlier': cpc_is_outlier,
                })

            # Sort by cost DESC to show highest spend keywords first
            results.sort(key=lambda x: x['cost'], reverse=True)

            # Capture true unique count BEFORE applying the row limit
            total_unique = len(results)

            # Apply limit
            results = results[:limit]

            # Log top keywords for debugging
            if results:
                total_cost = sum(r['cost'] for r in results)
                logger.info(f"  📊 Aggregated to {total_unique} unique keywords (showing top {len(results)})")
                logger.info(f"  💰 Total keyword cost: ${total_cost:,.2f}")
                for kw in results[:5]:
                    logger.info(f"    - {kw['keyword_text']}: ${kw['cost']:,.2f} ({kw['conversions']} conv)")

            logger.info("=" * 80)
            return results, total_unique

        except Exception as e:
            logger.error(f"Error fetching keyword performance: {str(e)}")
            self.db.rollback()
            return [], 0
