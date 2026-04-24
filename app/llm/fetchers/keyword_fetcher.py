"""
Keyword performance data fetcher mixin.

Handles: fetch_keyword_performance.
"""

from typing import Any, Dict, List, Optional, Tuple, Union
from datetime import date as date_type
from loguru import logger

from app.models.sqlalchemy_models import KeywordPerformance
from app.llm.fetchers._outlier_thresholds import (
    CPA_OUTLIER_THRESHOLD as _CPA_OUTLIER_THRESHOLD,
    CPC_OUTLIER_THRESHOLD as _CPC_OUTLIER_THRESHOLD,
    CTR_MAX_VALID as _CTR_MAX_VALID,
)


# Ranking array size — Claude only shows top-N samples in context, and
# re-ranking by a different metric (e.g. CPC) needs enough headroom to
# find the true leaders even if they fall outside cost-DESC's top slice.
_RANKING_TOP_N = 20


class KeywordFetcherMixin:
    """Mixin providing keyword performance data fetching methods."""

    async def fetch_keyword_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000,
        include_rankings: bool = True,
    ) -> Union[Tuple[List[Dict], int], Tuple[List[Dict], int, Dict[str, List[Dict]]]]:
        """Fetch keyword performance data aggregated by keyword text.

        IMPORTANT: This now aggregates metrics across all dates for each keyword,
        giving accurate totals (cost, conversions, clicks) instead of daily snapshots.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING KEYWORD_PERFORMANCE (AGGREGATED)")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            # Filter by organization_id first to ensure strict tenant isolation,
            # then optionally narrow by campaign_ids.  The retag task copies
            # identical rows for each org, so org_id filtering is both safe and
            # necessary to avoid counting cross-org duplicates.
            query = self.db.query(KeywordPerformance).filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date,
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(
                    KeywordPerformance.organization_id == self.organization_id
                )

            if campaign_ids:
                query = query.filter(KeywordPerformance.campaign_id.in_(campaign_ids))

            # Order by date ASC so the aggregation loop sees the earliest row
            # first and the latest row last. This makes the QS trend
            # (first_quality_score → quality_score) a true first→last delta
            # instead of an arbitrary-order-dependent value. PR #183, bug 7.
            query = query.order_by(KeywordPerformance.date.asc())

            all_keywords = query.all()

            logger.info(f"  Retrieved {len(all_keywords)} keyword rows")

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

            # Compute pre-sorted top-N rankings BEFORE truncation so Claude
            # never has to re-rank the truncated list. Each ranking includes
            # up to _RANKING_TOP_N entries taken from the FULL aggregation.
            # See ClickUp 86e0tac6e — the analyst was scrambling CPC ranking
            # because it was re-sorting the cost-DESC truncated slice.
            rankings = self._build_keyword_rankings(results)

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
            if include_rankings:
                return results, total_unique, rankings
            return results, total_unique

        except Exception as e:
            logger.error(f"Error fetching keyword performance: {str(e)}")
            self.db.rollback()
            if include_rankings:
                return [], 0, {}
            return [], 0

    @staticmethod
    def _build_keyword_rankings(all_keywords: List[Dict]) -> Dict[str, List[Dict]]:
        """Compute five pre-sorted top-N rankings from the FULL keyword list.

        Each ranking returns the top ``_RANKING_TOP_N`` entries sorted by a
        specific metric. NULL/None values are pushed to the end so they
        never displace a real leader.
        """
        if not all_keywords:
            return {
                '_top_by_cost': [],
                '_top_by_cpc': [],
                '_top_by_cpa': [],
                '_top_by_clicks': [],
                '_top_by_conversions': [],
            }

        # Cost DESC (highest spend first). Non-null/numeric expected.
        top_by_cost = sorted(
            all_keywords,
            key=lambda k: k.get('cost') or 0,
            reverse=True,
        )[:_RANKING_TOP_N]

        # Average CPC DESC, nulls last.
        def _cpc_key(k: Dict) -> Tuple[int, float]:
            v = k.get('average_cpc')
            return (1, 0.0) if v is None else (0, -float(v))

        top_by_cpc = sorted(all_keywords, key=_cpc_key)[:_RANKING_TOP_N]

        # Cost-per-conversion ASC (LOWER CPA is better), nulls last.
        def _cpa_key(k: Dict) -> Tuple[int, float]:
            v = k.get('cost_per_conversion')
            return (1, 0.0) if v is None else (0, float(v))

        top_by_cpa = sorted(all_keywords, key=_cpa_key)[:_RANKING_TOP_N]

        # Clicks DESC.
        top_by_clicks = sorted(
            all_keywords,
            key=lambda k: k.get('clicks') or 0,
            reverse=True,
        )[:_RANKING_TOP_N]

        # Conversions DESC.
        top_by_conversions = sorted(
            all_keywords,
            key=lambda k: k.get('conversions') or 0,
            reverse=True,
        )[:_RANKING_TOP_N]

        return {
            '_top_by_cost': top_by_cost,
            '_top_by_cpc': top_by_cpc,
            '_top_by_cpa': top_by_cpa,
            '_top_by_clicks': top_by_clicks,
            '_top_by_conversions': top_by_conversions,
        }
