"""
Enhanced Data Fetcher - Active Tables Only

Intelligently fetches data from 4 active database tables based on query context:
1. GoogleAdsData - Campaign & ad group metrics, ROAS, conversions
2. KeywordPerformance - Keyword quality scores, bids, performance
3. CallLevelData - Call tracking, transcripts, demographics
4. CRMEnhancement - Lead status, admissions, VOB verification

Note: campaign_performance and conversion_actions tables are not used (empty/no data).
"""

from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, date as date_type
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, extract, Integer
from loguru import logger

from app.models.sqlalchemy_models import (
    KeywordPerformance,
    GoogleAdsData,
    CallLevelData,
    CRMEnhancement,
    CampaignPerformance,
    SearchTermPerformance,
    AdGroupPerformance,
    AdsPerformance,
    ConversionAction,
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
    GoogleAdsChangeEvent
)
from app.llm.data_budget import DataBudget, pre_aggregate_search_terms


class EnhancedDataFetcher:
    """
    Fetches data from all database tables based on query requirements.

    Automatically determines which tables to query based on:
    - Metrics requested (ROAS, leads, calls, quality scores, etc.)
    - Query type (campaign, keyword, call analysis, etc.)
    """

    def __init__(self, db: Session):
        """Initialize the data fetcher."""
        self.db = db
        logger.info("EnhancedDataFetcher initialized")

    async def fetch_comprehensive_data(
        self,
        campaign_ids: Optional[List[int]] = None,
        customer_ids: Optional[List[int]] = None,
        start_date: date_type = None,
        end_date: date_type = None,
        metrics_focus: List[str] = None,
        filters: Optional[Dict] = None,
        aggregation: str = 'average',
        dimensions: List[str] = None,
        comparisons: List[Dict] = None,
        data_budget: Optional[DataBudget] = None,
    ) -> Dict[str, Any]:
        """
        Fetch data from all relevant tables with enhanced filtering and aggregations.

        Args:
            campaign_ids: Optional campaign IDs to filter
            customer_ids: Optional customer/account IDs to filter (for account-level queries)
            start_date: Start date for data
            end_date: End date for data
            metrics_focus: Which metrics are requested (determines tables)
            filters: Enhanced filters from query parser (states, ZIP codes, keywords, outcomes, duration thresholds)
            aggregation: Aggregation type ('average', 'median', 'max', 'min', 'total', 'count')
            dimensions: List of dimensions to group by (['state', 'keyword', 'landing_page', 'outcome'])
            comparisons: Comparison operators for top_n limiting
            data_budget: Optional DataBudget for token-aware data limits

        Returns:
            Dictionary with data from all relevant tables
        """
        # Log filtering parameters
        if customer_ids:
            logger.info(f"Filtering by customer_ids (accounts): {customer_ids}")
        if campaign_ids:
            logger.info(f"Filtering by campaign_ids: {campaign_ids}")
        else:
            logger.info("No campaign_ids filter - fetching data from ALL campaigns")
        result = {}

        # Determine which tables to query based on metrics
        tables_needed = self._determine_tables_needed(metrics_focus)

        # Build data budget if not provided
        if data_budget is None:
            data_budget = DataBudget.for_query(
                tables_needed=tables_needed,
                metrics_focus=metrics_focus,
            )

        logger.info(f"Fetching data from tables: {tables_needed}")
        if filters:
            logger.info(f"Applying enhanced filters: {filters}")
        if aggregation:
            logger.info(f"Aggregation type: {aggregation}")
        if dimensions:
            logger.info(f"Dimensions (GROUP BY): {dimensions}")
        if comparisons:
            logger.info(f"Comparisons: {comparisons}")

        # Fetch from each table
        if 'campaign_performance' in tables_needed:
            result['campaign_performance'] = await self.fetch_campaign_performance(
                campaign_ids, start_date, end_date, customer_ids=customer_ids
            )

            # FALLBACK: If campaign_performance is empty, try google_ads_data
            if not result['campaign_performance'] and campaign_ids:
                logger.warning(
                    f"campaign_performance returned no data for campaign_ids={campaign_ids}, "
                    f"falling back to google_ads_data"
                )
                # Always fetch google_ads_data as fallback when campaign_performance is empty
                return_ad_groups = 'ad_groups' in (metrics_focus or [])
                google_ads_result = await self.fetch_google_ads_data(
                    campaign_ids, start_date, end_date, return_ad_groups=return_ad_groups
                )
                if google_ads_result:
                    logger.info(f"✅ Fallback successful: retrieved {len(google_ads_result)} records from google_ads_data")
                    result['google_ads_data'] = google_ads_result

        if 'google_ads_data' in tables_needed:
            # Check if ad_groups metric is requested
            return_ad_groups = 'ad_groups' in (metrics_focus or [])
            result['google_ads_data'] = await self.fetch_google_ads_data(
                campaign_ids, start_date, end_date, return_ad_groups=return_ad_groups
            )

        if 'keyword_performance' in tables_needed:
            kw_limit = data_budget.get_row_limit('keyword_performance')
            result['keyword_performance'] = await self.fetch_keyword_performance(
                campaign_ids, start_date, end_date, limit=kw_limit
            )

        if 'search_term_performance' in tables_needed:
            st_limit = data_budget.get_row_limit('search_term_performance')
            raw_search_terms = await self.fetch_search_term_performance(
                campaign_ids, start_date, end_date, limit=10000  # fetch full set for pre-aggregation
            )
            aggregated, original_count, _ = pre_aggregate_search_terms(
                raw_search_terms, budget_rows=st_limit
            )
            result['search_term_performance'] = aggregated
            data_budget.record_actual('search_term_performance', len(aggregated), original_count)

        if 'ad_group_performance' in tables_needed:
            ag_limit = data_budget.get_row_limit('ad_group_performance')
            result['ad_group_performance'] = await self.fetch_ad_group_performance(
                campaign_ids, start_date, end_date, limit=ag_limit
            )

        if 'ads_performance' in tables_needed:
            ads_limit = data_budget.get_row_limit('ads_performance')
            result['ads_performance'] = await self.fetch_ads_performance(
                campaign_ids, start_date, end_date, limit=ads_limit
            )

        if 'conversion_actions' in tables_needed:
            result['conversion_actions'] = await self.fetch_conversion_actions(
                campaign_ids, start_date, end_date
            )

        if 'change_events' in tables_needed:
            ce_limit = data_budget.get_row_limit('change_events')
            result['change_events'] = await self.fetch_change_events(
                campaign_ids, start_date, end_date, customer_ids=customer_ids,
                limit=ce_limit
            )

        if 'call_data' in tables_needed:
            call_limit = data_budget.get_row_limit('call_data')
            result['call_data'] = await self.fetch_call_data(
                campaign_ids, start_date, end_date,
                limit=call_limit,
                filters=filters,
                aggregation=aggregation,
                dimensions=dimensions,
                comparisons=comparisons
            )

        if 'crm_data' in tables_needed:
            result['crm_data'] = await self.fetch_crm_data(
                campaign_ids, start_date, end_date
            )

        if 'admit_attribution' in tables_needed:
            result['admit_attribution'] = await self.fetch_admit_attribution_google(
                campaign_ids, start_date, end_date, customer_ids=customer_ids
            )
            result['keyword_admit_attribution'] = await self.fetch_keyword_admit_attribution(
                campaign_ids, start_date, end_date
            )
            result['search_term_admit_attribution'] = await self.fetch_search_term_admit_attribution(
                campaign_ids, start_date, end_date
            )
            result['call_attribution_chain'] = await self.fetch_call_attribution_chain(
                campaign_ids, start_date, end_date
            )

        if 'geographic_performance' in tables_needed:
            result['geographic_performance'] = await self.fetch_geographic_performance(
                campaign_ids, start_date, end_date, customer_ids=customer_ids
            )

        # Fetch day-of-week aggregated data if dimension is requested
        if dimensions and 'day_of_week' in dimensions:
            logger.info("Fetching day-of-week aggregated data from ad_group_performance")
            result['day_of_week_performance'] = await self.fetch_day_of_week_performance(
                campaign_ids, start_date, end_date
            )

        # Aggregate data by dimensions if specified (e.g., "by campaign")
        if dimensions and 'campaign' in dimensions:
            logger.info(f"Aggregating campaign_performance data by campaign dimension")
            if 'campaign_performance' in result and result['campaign_performance']:
                result['campaign_performance'] = self._aggregate_by_campaign(
                    result['campaign_performance'], aggregation or 'average'
                )
                logger.info(f"Aggregated to {len(result['campaign_performance'])} campaign-level records")

        # Fetch search term recommendations if that metric is requested
        if 'keyword_recommendations' in (metrics_focus or []):
            result['search_term_keyword_recommendations'] = await self.fetch_search_term_keyword_recommendations(
                campaign_ids=campaign_ids,
                limit=50
            )

        if 'negative_keywords' in (metrics_focus or []):
            result['search_term_negative_recommendations'] = await self.fetch_search_term_negative_recommendations(
                campaign_ids=campaign_ids,
                limit=50
            )

        # Record actual data sizes for budget tracking
        for source_name, source_data in result.items():
            if source_name == 'summary':
                continue
            if isinstance(source_data, list):
                data_budget.record_actual(source_name, len(source_data))
            elif isinstance(source_data, dict):
                # call_data, crm_data return dicts — estimate row count from inner lists
                inner_rows = source_data.get('total_calls', len(source_data))
                data_budget.record_actual(source_name, inner_rows if isinstance(inner_rows, int) else 1)

        # Log token usage per data source
        data_budget.log_token_usage()

        # Attach budget metadata for downstream truncation warnings
        result['_data_budget'] = data_budget

        # Calculate cross-table metrics
        result['summary'] = self._calculate_comprehensive_summary(result)

        return result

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

            if campaign_ids:
                query = query.filter(SearchTermKeywordRecommendation.campaign_id.in_(campaign_ids))

            recommendations = query.limit(limit).all()

            logger.info(f"  ✅ Retrieved {len(recommendations)} keyword opportunity recommendations")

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

            if campaign_ids:
                query = query.filter(SearchTermNegativeKeywordRecommendation.campaign_id.in_(campaign_ids))

            recommendations = query.limit(limit).all()

            logger.info(f"  ✅ Retrieved {len(recommendations)} negative keyword recommendations")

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

    def _determine_tables_needed(self, metrics_focus: List[str]) -> List[str]:
        """
        Determine which database tables to query based on metrics requested.

        Uses relevance scoring to skip data sources that don't match query intent.
        Sources directly requested by metrics are always included. Base sources
        (campaign_performance, call_data) are included unless the query is
        narrowly focused on a specific domain (e.g., only search terms).

        Returns list of table names to query.
        """
        if not metrics_focus:
            # Default: query all active tables
            return ['campaign_performance', 'google_ads_data', 'keyword_performance', 'call_data', 'crm_data']

        tables = set()

        # Map metrics to tables
        metric_table_map = {
            'performance': ['campaign_performance', 'google_ads_data', 'call_data', 'crm_data'],
            'conversions': ['campaign_performance', 'conversion_actions', 'crm_data'],
            'cost': ['campaign_performance', 'google_ads_data'],
            'budget': ['campaign_performance'],
            'roas': ['campaign_performance', 'google_ads_data'],
            'clicks': ['campaign_performance', 'google_ads_data', 'keyword_performance'],
            'impressions': ['campaign_performance', 'google_ads_data'],
            'impression_share': ['campaign_performance'],
            'ctr': ['campaign_performance', 'google_ads_data'],
            'quality': ['keyword_performance'],
            'keywords': ['keyword_performance'],
            'search_terms': ['search_term_performance'],
            'negative_keywords': ['search_term_performance'],  # Negative keyword analysis needs search terms
            'keyword_recommendations': ['search_term_performance'],  # Finding new keywords from search terms
            'ad_groups': ['ad_group_performance', 'google_ads_data'],
            'ad_copy': ['ads_performance'],
            'ads': ['ads_performance'],
            'calls': ['call_data'],
            'leads': ['crm_data'],
            'admissions': ['crm_data', 'admit_attribution'],
            'changes': ['change_events'],
            'admit': ['admit_attribution', 'crm_data'],
            'admission': ['admit_attribution', 'crm_data'],
            'cost_per_admit': ['admit_attribution', 'crm_data'],
            'cpa': ['admit_attribution', 'crm_data'],
            'funnel': ['admit_attribution', 'crm_data', 'call_data'],
            'roi': ['admit_attribution', 'crm_data', 'campaign_performance'],
            'attribution': ['admit_attribution', 'crm_data', 'call_data'],
            'insurance': ['crm_data'],
            'coverage': ['crm_data'],
            'eligibility': ['crm_data'],
            'deductible': ['crm_data'],
            'vob': ['crm_data'],
            'verification': ['crm_data'],
            'landing_page': ['call_data'],
            'bounce_rate': ['call_data'],
            'website': ['call_data'],
            'traffic': ['call_data'],
            'session': ['call_data'],
            'device': ['call_data'],
            'site_search': ['call_data'],
            'geographic': ['geographic_performance', 'call_data'],
            'state': ['geographic_performance', 'call_data'],
            'city': ['geographic_performance', 'call_data'],
            'location': ['geographic_performance', 'call_data'],
            'region': ['geographic_performance', 'call_data'],
            'where': ['geographic_performance', 'call_data'],
        }

        for metric in metrics_focus:
            if metric in metric_table_map:
                tables.update(metric_table_map[metric])

        # Narrow-focus intents that don't need base tables
        narrow_intents = {
            'search_terms', 'negative_keywords', 'keyword_recommendations',
            'changes', 'insurance', 'coverage', 'eligibility', 'deductible',
            'vob', 'verification',
        }
        is_narrow = all(m in narrow_intents for m in metrics_focus)

        if not is_narrow:
            # Always include campaign_performance as base (most comprehensive)
            tables.add('campaign_performance')
            # For better insights, always include call_data
            tables.add('call_data')
        else:
            logger.info(f"[Budget] Narrow-focus query ({metrics_focus}), skipping base tables")

        return list(tables)

    async def fetch_google_ads_data(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        return_ad_groups: bool = False
    ) -> List[Dict]:
        """Fetch campaign/ad group data from google_ads_data table.

        Args:
            campaign_ids: Optional list of campaign IDs to filter
            start_date: Start date for filtering
            end_date: End date for filtering
            return_ad_groups: If True, return raw ad group level data instead of aggregating by campaign
        """
        try:
            logger.info("=" * 80)
            logger.info(f"FETCHING GOOGLE_ADS_DATA (ad_groups={return_ad_groups})")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(GoogleAdsData).filter(
                GoogleAdsData.date >= start_date,
                GoogleAdsData.date <= end_date
            )

            if campaign_ids:
                query = query.filter(GoogleAdsData.campaign_id.in_(campaign_ids))

            google_ads_data = query.all()

            logger.info(f"  ✅ Retrieved {len(google_ads_data)} rows from google_ads_data")

            # If ad group data requested, aggregate by ad_group_id
            if return_ad_groups:
                ad_groups_dict = {}
                for row in google_ads_data:
                    ag_id = row.ad_group_id
                    if ag_id not in ad_groups_dict:
                        ad_groups_dict[ag_id] = {
                            'ad_group_id': ag_id,
                            'ad_group_name': row.ad_group_name,
                            'campaign_id': row.campaign_id,
                            'campaign_name': row.campaign_name,
                            'impressions': 0,
                            'clicks': 0,
                            'conversions': 0.0,
                            'conversion_value': 0.0,
                            'cost': 0.0,
                            'engagements': 0,
                            'max_ctr': 0.0,  # Track maximum CTR seen
                        }

                    # Aggregate metrics
                    ad_groups_dict[ag_id]['impressions'] += row.impressions or 0
                    ad_groups_dict[ag_id]['clicks'] += row.clicks or 0
                    ad_groups_dict[ag_id]['conversions'] += float(row.conversions) if row.conversions else 0
                    ad_groups_dict[ag_id]['conversion_value'] += float(row.conversion_value) if row.conversion_value else 0
                    # Note: Cost will be fetched from KeywordPerformance table (actual cost data)
                    ad_groups_dict[ag_id]['engagements'] += row.engagements or 0

                    # Track maximum CTR from all daily records
                    if row.click_through_rate:
                        ad_groups_dict[ag_id]['max_ctr'] = max(
                            ad_groups_dict[ag_id]['max_ctr'],
                            float(row.click_through_rate)
                        )

                # Fetch actual costs from GoogleAdsData (average_cost_per_click * clicks) for each ad group
                logger.info("  💰 Fetching actual costs from GoogleAdsData for ad groups...")
                for ag_id in ad_groups_dict.keys():
                    # Calculate cost as sum of (average_cost_per_click * clicks) for each day
                    total_cost_result = self.db.query(
                        func.sum(GoogleAdsData.average_cost_per_click * GoogleAdsData.clicks)
                    ).filter(
                        GoogleAdsData.ad_group_id == ag_id,
                        GoogleAdsData.date >= start_date,
                        GoogleAdsData.date <= end_date
                    ).scalar()

                    if total_cost_result:
                        ad_groups_dict[ag_id]['cost'] = float(total_cost_result)
                        logger.info(f"    Ad Group {ag_id}: ${ad_groups_dict[ag_id]['cost']:,.2f}")

                # Calculate final metrics for each ad group
                result = []
                for ag in ad_groups_dict.values():
                    # Calculate overall CTR from aggregated clicks and impressions
                    ctr = 0.0
                    if ag['impressions'] > 0:
                        ctr = (ag['clicks'] / ag['impressions']) * 100  # Convert to percentage

                    # Calculate CPA
                    cpa = 0.0
                    if ag['conversions'] > 0:
                        cpa = ag['cost'] / ag['conversions']

                    # Calculate ROAS
                    roas = 0.0
                    if ag['cost'] > 0:
                        roas = ag['conversion_value'] / ag['cost']

                    result.append({
                        'ad_group_id': ag['ad_group_id'],
                        'ad_group_name': ag['ad_group_name'],
                        'campaign_id': ag['campaign_id'],
                        'campaign_name': ag['campaign_name'],
                        'impressions': ag['impressions'],
                        'clicks': ag['clicks'],
                        'conversions': ag['conversions'],
                        'conversion_value': ag['conversion_value'],
                        'cost': ag['cost'],
                        'ctr': ctr,
                        'cpa': cpa,
                        'roas': roas,
                    })

                logger.info(f"  📊 Returning {len(result)} aggregated ad group records")
                logger.info("=" * 80)
                return result

            # Otherwise, group by campaign_id and aggregate metrics
            campaigns_dict = {}
            for row in google_ads_data:
                cid = row.campaign_id
                if cid not in campaigns_dict:
                    campaigns_dict[cid] = {
                        'campaign_id': cid,
                        'campaign_name': row.campaign_name,
                        'campaign_status': 'ACTIVE',  # GoogleAdsData doesn't have status
                        'campaign_type': 'SEARCH',  # Default assumption
                        'date': row.date.isoformat() if row.date else None,
                        'impressions': 0,
                        'clicks': 0,
                        'conversions': 0.0,
                        'cost': 0.0,
                        'conversion_value': 0.0,
                        'ctr': 0.0,
                        'cpa': 0.0,
                        'roas': 0.0,
                        'conversion_rate': 0.0,
                        'engagement_rate': 0.0,
                        'search_impression_share': 0.0,
                    }

                # Aggregate metrics
                campaigns_dict[cid]['impressions'] += row.impressions or 0
                campaigns_dict[cid]['clicks'] += row.clicks or 0
                campaigns_dict[cid]['conversions'] += float(row.conversions) if row.conversions else 0
                campaigns_dict[cid]['conversion_value'] += float(row.conversion_value) if row.conversion_value else 0
                # Note: Cost will be fetched from KeywordPerformance table (actual cost data)
                # GoogleAdsData doesn't have accurate cost column
                campaigns_dict[cid]['engagements'] = row.engagements or 0

                # Use averages for rates
                if row.click_through_rate:
                    campaigns_dict[cid]['ctr'] = float(row.click_through_rate)
                if row.conversions_from_interactions_rate:
                    campaigns_dict[cid]['conversion_rate'] = float(row.conversions_from_interactions_rate)
                if row.return_on_ad_spend:
                    campaigns_dict[cid]['roas'] = float(row.return_on_ad_spend)
                if row.engagement_rate:
                    campaigns_dict[cid]['engagement_rate'] = float(row.engagement_rate)
                if row.search_impression_share:
                    campaigns_dict[cid]['search_impression_share'] = float(row.search_impression_share)

            # Fetch actual costs from GoogleAdsData (average_cost_per_click * clicks)
            logger.info("  💰 Fetching actual costs from GoogleAdsData...")
            for cid in campaigns_dict.keys():
                # Calculate cost as sum of (average_cost_per_click * clicks) for each day
                total_cost_result = self.db.query(
                    func.sum(GoogleAdsData.average_cost_per_click * GoogleAdsData.clicks)
                ).filter(
                    GoogleAdsData.campaign_id == cid,
                    GoogleAdsData.date >= start_date,
                    GoogleAdsData.date <= end_date
                ).scalar()

                if total_cost_result:
                    campaigns_dict[cid]['cost'] = float(total_cost_result)
                    logger.info(f"    Campaign {cid}: ${campaigns_dict[cid]['cost']:,.2f}")

            # Calculate and log totals
            result = list(campaigns_dict.values())
            if result:
                total_impressions = sum(c['impressions'] for c in result)
                total_clicks = sum(c['clicks'] for c in result)
                total_conversions = sum(c['conversions'] for c in result)
                total_cost = sum(c['cost'] for c in result)

                logger.info(f"  📊 Aggregated {len(campaigns_dict)} campaigns:")
                logger.info(f"    - Total Impressions: {total_impressions:,}")
                logger.info(f"    - Total Clicks: {total_clicks:,}")
                logger.info(f"    - Total Conversions: {total_conversions}")
                logger.info(f"    - Total Cost: ${total_cost:,.2f}")
                logger.info("=" * 80)

            return result

        except Exception as e:
            logger.error(f"Error fetching from google_ads_data: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_keyword_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000
    ) -> List[Dict]:
        """Fetch keyword performance data aggregated by keyword text.

        IMPORTANT: This now aggregates metrics across all dates for each keyword,
        giving accurate totals (cost, conversions, clicks) instead of daily snapshots.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING KEYWORD_PERFORMANCE (AGGREGATED)")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            # First, fetch all keyword data for the date range
            query = self.db.query(KeywordPerformance).filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(KeywordPerformance.campaign_id.in_(campaign_ids))

            all_keywords = query.all()

            logger.info(f"  Retrieved {len(all_keywords)} raw keyword rows")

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

                # Update quality score to most recent non-null value
                if k.quality_score:
                    keyword_aggregates[key]['quality_score'] = k.quality_score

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

                results.append({
                    'campaign_id': data['campaign_id'],
                    'campaign_name': data['campaign_name'],
                    'ad_group_name': data['ad_group_name'],
                    'keyword_text': data['keyword_text'],
                    'match_type': data['match_type'],
                    'quality_score': data['quality_score'],
                    'keyword_status': data['keyword_status'],
                    'impressions': impressions,
                    'clicks': clicks,
                    'conversions': round(conversions, 2),
                    'cost': round(cost, 2),
                    'cost_per_conversion': round(cpa, 2) if cpa else None,
                    'ctr': round(ctr, 2),
                    'conversion_rate': round(conversion_rate, 2),
                    'average_cpc': round(avg_cpc, 2),
                })

            # Sort by cost DESC to show highest spend keywords first
            results.sort(key=lambda x: x['cost'], reverse=True)

            # Apply limit
            results = results[:limit]

            # Log top keywords for debugging
            if results:
                total_cost = sum(r['cost'] for r in results)
                logger.info(f"  📊 Aggregated to {len(results)} unique keywords")
                logger.info(f"  💰 Total keyword cost: ${total_cost:,.2f}")
                for kw in results[:5]:
                    logger.info(f"    - {kw['keyword_text']}: ${kw['cost']:,.2f} ({kw['conversions']} conv)")

            logger.info("=" * 80)
            return results

        except Exception as e:
            logger.error(f"Error fetching keyword performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_call_data(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000,
        filters: Optional[Dict] = None,
        aggregation: str = 'average',
        dimensions: List[str] = None,
        comparisons: List[Dict] = None
    ) -> Dict:
        """
        Fetch call tracking data with enhanced filtering, aggregations, and grouping.

        Args:
            campaign_ids: Optional campaign IDs to filter
            start_date: Start date for data
            end_date: End date for data
            limit: Maximum number of calls to return
            filters: Enhanced filters from query parser:
                - states: List of state abbreviations (e.g., ['FL', 'CA'])
                - zip_codes: List of ZIP codes
                - keywords: List of keywords
                - outcomes: List of call outcomes (e.g., ['completed', 'qualified'])
                - duration_min: Minimum call duration in seconds
                - duration_max: Maximum call duration in seconds
            aggregation: Aggregation type ('average', 'median', 'max', 'min', 'total', 'count')
            dimensions: List of dimensions to group by (['state', 'keyword', 'landing_page', 'outcome', 'city', 'zip_code'])
            comparisons: Comparison operators for top_n limiting

        Returns:
            Dictionary with call data and metrics
        """
        try:
            # Build base query with date filters
            query = self.db.query(CallLevelData).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date
            )

            if campaign_ids:
                query = query.filter(CallLevelData.campaign_id.in_(campaign_ids))

            # Apply enhanced filters from parsed query
            if filters:
                # State filter
                if filters.get('states'):
                    query = query.filter(CallLevelData.state.in_(filters['states']))
                    logger.info(f"Filtering by states: {filters['states']}")

                # ZIP code filter
                if filters.get('zip_codes'):
                    query = query.filter(CallLevelData.zip_code.in_(filters['zip_codes']))
                    logger.info(f"Filtering by ZIP codes: {filters['zip_codes']}")

                # Keyword filter
                if filters.get('keywords'):
                    query = query.filter(CallLevelData.keyword.in_(filters['keywords']))
                    logger.info(f"Filtering by keywords: {filters['keywords']}")

                # Outcome filter
                if filters.get('outcomes'):
                    query = query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))
                    logger.info(f"Filtering by outcomes: {filters['outcomes']}")

                # Duration filters (from comparison operators)
                if filters.get('duration_min') is not None:
                    query = query.filter(CallLevelData.call_duration_seconds >= filters['duration_min'])
                    logger.info(f"Filtering by min duration: {filters['duration_min']}s")

                if filters.get('duration_max') is not None:
                    query = query.filter(CallLevelData.call_duration_seconds <= filters['duration_max'])
                    logger.info(f"Filtering by max duration: {filters['duration_max']}s")

            # Determine top_n limit from comparisons
            top_n_limit = None
            if comparisons:
                for comparison in comparisons:
                    if comparison.get('operator') == 'top_n':
                        top_n_limit = comparison.get('value', limit)
                        logger.info(f"Applying top_n limit: {top_n_limit}")
                        break

            # Handle dynamic grouping by dimensions
            if dimensions and len(dimensions) > 0:
                logger.info(f"Building dynamic aggregation query with dimensions: {dimensions}")
                return await self._fetch_aggregated_call_data(
                    query, dimensions, aggregation, top_n_limit or limit, start_date, end_date
                )

            # ISS-009 FIX: Get TRUE totals BEFORE applying limit
            # This ensures accurate reporting even when sample is limited
            total_calls_query = self.db.query(
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration')
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date
            )

            if campaign_ids:
                total_calls_query = total_calls_query.filter(CallLevelData.campaign_id.in_(campaign_ids))

            # Apply same filters to count query
            if filters:
                if filters.get('states'):
                    total_calls_query = total_calls_query.filter(CallLevelData.state.in_(filters['states']))
                if filters.get('zip_codes'):
                    total_calls_query = total_calls_query.filter(CallLevelData.zip_code.in_(filters['zip_codes']))
                if filters.get('keywords'):
                    total_calls_query = total_calls_query.filter(CallLevelData.keyword.in_(filters['keywords']))
                if filters.get('outcomes'):
                    total_calls_query = total_calls_query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))
                if filters.get('duration_min') is not None:
                    total_calls_query = total_calls_query.filter(CallLevelData.call_duration_seconds >= filters['duration_min'])
                if filters.get('duration_max') is not None:
                    total_calls_query = total_calls_query.filter(CallLevelData.call_duration_seconds <= filters['duration_max'])

            totals_result = total_calls_query.one()
            total_calls = totals_result.total_calls or 0
            total_duration = int(totals_result.total_duration or 0)
            avg_duration = float(totals_result.avg_duration or 0)

            logger.info(f"Call data TRUE totals: {total_calls} calls, {total_duration}s total duration, {avg_duration:.2f}s avg")

            # No grouping - fetch individual calls (limited sample for detailed analysis)
            calls = query.limit(top_n_limit or limit).all()

            logger.info(f"Fetched {len(calls)} call records (sample from {total_calls} total)")

            # ISS-009 FIX: Get accurate outcome counts using GROUP BY query
            outcome_query = self.db.query(
                CallLevelData.call_outcome,
                func.count(CallLevelData.call_id).label('count')
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date
            )

            if campaign_ids:
                outcome_query = outcome_query.filter(CallLevelData.campaign_id.in_(campaign_ids))

            # Apply same filters as main query
            if filters:
                if filters.get('states'):
                    outcome_query = outcome_query.filter(CallLevelData.state.in_(filters['states']))
                if filters.get('outcomes'):
                    outcome_query = outcome_query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))

            outcome_results = outcome_query.group_by(CallLevelData.call_outcome).all()
            outcomes = {(row.call_outcome or 'Unknown'): row.count for row in outcome_results}

            # Demographics
            gender_dist = {}
            age_groups = {'18-24': 0, '25-34': 0, '35-44': 0, '45-54': 0, '55+': 0, 'Unknown': 0}

            for call in calls:
                # Gender distribution
                gender = call.caller_gender or 'Unknown'
                gender_dist[gender] = gender_dist.get(gender, 0) + 1

                # Age distribution
                age = call.caller_age
                if age:
                    if age < 25:
                        age_groups['18-24'] += 1
                    elif age < 35:
                        age_groups['25-34'] += 1
                    elif age < 45:
                        age_groups['35-44'] += 1
                    elif age < 55:
                        age_groups['45-54'] += 1
                    else:
                        age_groups['55+'] += 1
                else:
                    age_groups['Unknown'] += 1

            # State-level aggregation for accurate call time analysis
            state_query = self.db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration_seconds'),
                func.sum(CallLevelData.call_duration_seconds).label('total_duration_seconds')
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date,
                CallLevelData.state.isnot(None)  # Exclude null states
            )

            if campaign_ids:
                state_query = state_query.filter(CallLevelData.campaign_id.in_(campaign_ids))

            state_metrics_raw = state_query.group_by(CallLevelData.state).all()

            # Format state metrics sorted by average duration (descending)
            state_metrics = [
                {
                    'state': row.state,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(row.avg_duration_seconds, 2) if row.avg_duration_seconds else 0,
                    'total_duration_seconds': row.total_duration_seconds or 0
                }
                for row in state_metrics_raw
            ]
            # Sort by average duration descending
            state_metrics.sort(key=lambda x: x['avg_duration_seconds'], reverse=True)

            # City-level aggregation for geographic insights
            city_query = self.db.query(
                CallLevelData.city,
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration_seconds')
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date,
                CallLevelData.city.isnot(None),
                CallLevelData.state.isnot(None)
            )

            if campaign_ids:
                city_query = city_query.filter(CallLevelData.campaign_id.in_(campaign_ids))

            city_metrics_raw = city_query.group_by(
                CallLevelData.city,
                CallLevelData.state
            ).order_by(
                func.count(CallLevelData.call_id).desc()
            ).limit(20).all()

            city_metrics = [
                {
                    'city': row.city,
                    'state': row.state,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(row.avg_duration_seconds, 2) if row.avg_duration_seconds else 0
                }
                for row in city_metrics_raw
            ]

            return {
                'total_calls': total_calls,
                'total_duration_seconds': total_duration,
                'average_duration_seconds': round(avg_duration, 2),
                'call_outcomes': outcomes,
                'gender_distribution': gender_dist,
                'age_distribution': age_groups,
                'state_metrics': state_metrics,  # NEW: State-level call duration analysis
                'city_metrics': city_metrics,    # NEW: City-level call analysis
                'calls': [
                    {
                        'call_id': c.call_id,
                        'campaign_id': c.campaign_id,
                        'datetime': c.call_datetime.isoformat() if c.call_datetime else None,
                        'duration_seconds': c.call_duration_seconds,
                        'outcome': c.call_outcome,
                        'gender': c.caller_gender,
                        'age': c.caller_age,
                        'gclid': c.gclid,
                        'keyword': c.keyword,
                        'search_term': c.search_term,
                        'landing_page_url': c.landing_page_url,
                        'tracking_number': getattr(c, 'tracking_number', None),
                        'city': c.city,
                        'state': c.state,
                    }
                    for c in calls[:50]  # Sample of calls
                ]
            }

        except Exception as e:
            logger.error(f"Error fetching call data: {str(e)}")
            self.db.rollback()
            return {}

    async def fetch_call_attribution_chain(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> List[Dict]:
        """
        Build full attribution chains: keyword → click → call → lead → admit.

        Joins call_level_data (via gclid) → crm_enhancement to trace calls
        through to lead outcomes.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching call attribution chains")

            rows = self.db.execute(sa_text("""
                SELECT
                    cld.keyword,
                    cld.search_term,
                    cld.landing_page_url,
                    cld.campaign_id,
                    COUNT(DISTINCT cld.call_id) AS total_calls,
                    COUNT(DISTINCT crm.id) AS leads_from_calls,
                    COUNT(DISTINCT CASE WHEN crm.vob_verified = true THEN crm.id END) AS vob_verified,
                    COUNT(DISTINCT CASE WHEN crm.admitted = true THEN crm.id END) AS admitted,
                    AVG(cld.call_duration_seconds) AS avg_call_duration
                FROM call_level_data cld
                LEFT JOIN crm_enhancement crm ON cld.gclid = crm.gclid AND crm.gclid IS NOT NULL
                WHERE cld.call_datetime >= :start_date
                  AND cld.call_datetime <= :end_date
                  AND cld.gclid IS NOT NULL
                  {campaign_filter}
                GROUP BY cld.keyword, cld.search_term, cld.landing_page_url, cld.campaign_id
                ORDER BY admitted DESC, leads_from_calls DESC, total_calls DESC
                LIMIT 50
            """.format(
                campaign_filter="AND cld.campaign_id = ANY(:campaign_ids)" if campaign_ids else ""
            )), {
                "start_date": start_date,
                "end_date": end_date,
                **({"campaign_ids": campaign_ids} if campaign_ids else {}),
            }).fetchall()

            results = []
            for row in rows:
                keyword, search_term, landing_page, cid, calls, leads, vob, admits, avg_dur = row
                results.append({
                    "keyword": keyword,
                    "search_term": search_term,
                    "landing_page_url": landing_page,
                    "campaign_id": cid,
                    "total_calls": calls,
                    "leads_from_calls": leads,
                    "vob_verified": vob or 0,
                    "admitted": admits or 0,
                    "avg_call_duration": round(float(avg_dur), 1) if avg_dur else 0,
                    "call_to_lead_rate": round(leads / calls * 100, 2) if calls else 0,
                    "lead_to_admit_rate": round((admits or 0) / leads * 100, 2) if leads else 0,
                })

            logger.info(f"Call attribution chains: {len(results)} keyword/search_term combinations")
            return results

        except Exception as e:
            logger.error(f"Error fetching call attribution chains: {e}")
            self.db.rollback()
            return []

    async def _fetch_aggregated_call_data(
        self,
        base_query,
        dimensions: List[str],
        aggregation: str,
        limit: int,
        start_date: date_type,
        end_date: date_type
    ) -> Dict:
        """
        Fetch call data with dynamic GROUP BY and aggregation support.

        Supports:
        - Dimensions: state, keyword, landing_page, outcome, city, zip_code, campaign
        - Aggregations: average, median, max, min, total, count
        """
        from sqlalchemy import desc, asc, text

        # Map dimension names to CallLevelData columns
        dimension_column_map = {
            'state': CallLevelData.state,
            'keyword': CallLevelData.keyword,
            'landing_page': CallLevelData.landing_page_url,
            'outcome': CallLevelData.call_outcome,
            'city': CallLevelData.city,
            'zip_code': CallLevelData.zip_code,
            'campaign': CallLevelData.campaign_id,
        }

        # Build GROUP BY columns
        group_columns = []
        for dim in dimensions:
            if dim in dimension_column_map:
                group_columns.append(dimension_column_map[dim])
            else:
                logger.warning(f"Unknown dimension: {dim}, skipping")

        if not group_columns:
            logger.error("No valid group columns found, returning empty result")
            return {}

        # Build aggregation expressions
        if aggregation == 'median':
            # Use PostgreSQL PERCENTILE_CONT for median calculation
            # PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY call_duration_seconds)
            agg_expr = func.percentile_cont(0.5).within_group(
                CallLevelData.call_duration_seconds
            ).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'max':
            agg_expr = func.max(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'min':
            agg_expr = func.min(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = asc
        elif aggregation == 'total':
            agg_expr = func.sum(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'count':
            agg_expr = func.count(CallLevelData.call_id).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        else:  # average (default)
            agg_expr = func.avg(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc

        # Build the aggregation query
        agg_query = self.db.query(
            *group_columns,
            agg_expr,
            func.count(CallLevelData.call_id).label('call_count')
        )

        # Apply the same filters as base_query
        # Extract filters from base_query.whereclause
        if hasattr(base_query, 'whereclause') and base_query.whereclause is not None:
            agg_query = agg_query.filter(base_query.whereclause)
        else:
            # Manually apply date and campaign filters
            agg_query = agg_query.filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date
            )

        # Group by dimensions
        agg_query = agg_query.group_by(*group_columns)

        # Order by aggregated value (descending for most aggregations)
        agg_query = agg_query.order_by(order_direction(text(order_column)))

        # Apply limit
        agg_query = agg_query.limit(limit)

        # Execute query
        results = agg_query.all()

        logger.info(f"Aggregated query returned {len(results)} rows")

        # Format results based on dimensions
        aggregated_data = []
        for row in results:
            row_dict = {}
            for i, dim in enumerate(dimensions):
                if dim in dimension_column_map:
                    row_dict[dim] = row[i]
            row_dict['aggregated_value'] = round(float(row.aggregated_value), 2) if row.aggregated_value else 0
            row_dict['call_count'] = row.call_count
            aggregated_data.append(row_dict)

        # Calculate completion rate if outcome is a dimension
        if 'outcome' in dimensions:
            total_calls_in_results = sum(r['call_count'] for r in aggregated_data)
            for row_dict in aggregated_data:
                row_dict['percentage'] = round(row_dict['call_count'] / total_calls_in_results * 100, 2) if total_calls_in_results > 0 else 0

        # Build response
        return {
            'aggregation_type': aggregation,
            'dimensions': dimensions,
            'aggregated_data': aggregated_data,
            'total_groups': len(aggregated_data),
            'aggregation_description': f"{aggregation} of call_duration_seconds grouped by {', '.join(dimensions)}"
        }

    async def fetch_crm_data(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type
    ) -> Dict:
        """Fetch CRM/lead data."""
        try:
            query = self.db.query(CRMEnhancement).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date
            )

            if campaign_ids:
                query = query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            leads = query.all()

            total_leads = len(leads)
            vob_verified = sum(1 for l in leads if l.vob_verified)
            admitted = sum(1 for l in leads if l.admitted)

            # Status distribution
            status_dist = {}
            for lead in leads:
                status = lead.status or 'Unknown'
                status_dist[status] = status_dist.get(status, 0) + 1

            # Insurance / B.E.N. aggregation
            insurance_data = self._aggregate_insurance_data(leads)

            result = {
                'total_leads': total_leads,
                'vob_verified': vob_verified,
                'vob_verification_rate': round(vob_verified / total_leads * 100, 2) if total_leads > 0 else 0,
                'admitted': admitted,
                'admission_rate': round(admitted / total_leads * 100, 2) if total_leads > 0 else 0,
                'status_distribution': status_dist,
                'leads_per_campaign': self._group_by_campaign(leads),
            }

            if insurance_data:
                result['insurance'] = insurance_data

            return result

        except Exception as e:
            logger.error(f"Error fetching CRM data: {str(e)}")
            self.db.rollback()
            return {}

    def _aggregate_insurance_data(self, leads: List) -> Optional[Dict]:
        """Aggregate B.E.N. insurance data from CRM leads."""
        try:
            leads_with_coverage = [l for l in leads if l.ben_coverage_status]
            if not leads_with_coverage:
                return None

            total = len(leads)
            active = sum(1 for l in leads_with_coverage if l.ben_coverage_status and (l.ben_coverage_status or '').strip().lower() == 'active')
            inactive = len(leads_with_coverage) - active

            # Deductible stats
            deductibles = [
                float(l.ben_deductible_remaining)
                for l in leads_with_coverage
                if l.ben_deductible_remaining is not None
            ]
            avg_deductible = round(sum(deductibles) / len(deductibles), 2) if deductibles else None

            # Out-of-pocket remaining
            oop_values = [
                float(l.ben_oop_remaining)
                for l in leads_with_coverage
                if l.ben_oop_remaining is not None
            ]
            avg_oop = round(sum(oop_values) / len(oop_values), 2) if oop_values else None

            # Coverage rate by campaign
            coverage_by_campaign = {}
            for lead in leads:
                cname = lead.campaign_name or 'Unknown'
                if cname not in coverage_by_campaign:
                    coverage_by_campaign[cname] = {'total': 0, 'active': 0, 'admitted': 0}
                coverage_by_campaign[cname]['total'] += 1
                if lead.ben_coverage_status and 'active' in (lead.ben_coverage_status or '').lower():
                    coverage_by_campaign[cname]['active'] += 1
                if lead.admitted:
                    coverage_by_campaign[cname]['admitted'] += 1

            campaign_insurance = []
            for cname, data in coverage_by_campaign.items():
                if data['total'] > 0:
                    campaign_insurance.append({
                        'campaign_name': cname,
                        'total_leads': data['total'],
                        'active_coverage': data['active'],
                        'coverage_rate': round(data['active'] / data['total'] * 100, 1),
                        'admitted': data['admitted'],
                        'admit_rate_with_coverage': round(
                            data['admitted'] / data['active'] * 100, 1
                        ) if data['active'] > 0 else 0,
                    })

            campaign_insurance.sort(key=lambda c: c['coverage_rate'], reverse=True)

            # Admission rate: insured vs uninsured
            insured_admits = sum(
                1 for l in leads
                if l.admitted and l.ben_coverage_status and (l.ben_coverage_status or '').strip().lower() == 'active'
            )
            uninsured_admits = sum(
                1 for l in leads
                if l.admitted and (not l.ben_coverage_status or (l.ben_coverage_status or '').strip().lower() != 'active')
            )

            return {
                'leads_checked': len(leads_with_coverage),
                'coverage_rate': round(active / total * 100, 1) if total > 0 else 0,
                'active_coverage': active,
                'inactive_coverage': inactive,
                'avg_deductible_remaining': avg_deductible,
                'avg_oop_remaining': avg_oop,
                'insured_admit_count': insured_admits,
                'uninsured_admit_count': uninsured_admits,
                'coverage_by_campaign': campaign_insurance,
            }
        except Exception as e:
            logger.warning(f"Error aggregating insurance data: {e}")
            return None

    async def fetch_admit_attribution_google(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
    ) -> Dict:
        """
        Cost-per-admit attribution for Google Ads.

        Joins crm_enhancement (admits) → campaign_performance (spend) on campaign_id
        to compute per-campaign: admits, spend, cost_per_admit, leads, lead_to_admit_rate.
        """
        try:
            from sqlalchemy import text as sa_text, cast, Float

            logger.info("Fetching Google Ads admit attribution")

            # ---- Per-campaign admit counts from CRM ----
            crm_query = self.db.query(
                CRMEnhancement.campaign_id,
                CRMEnhancement.campaign_name,
                func.count(CRMEnhancement.id).label("total_leads"),
                func.sum(
                    func.cast(CRMEnhancement.vob_verified, Integer)
                ).label("vob_verified"),
                func.sum(
                    func.cast(CRMEnhancement.admitted, Integer)
                ).label("admitted"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date,
                CRMEnhancement.campaign_id.isnot(None),
            )

            if campaign_ids:
                crm_query = crm_query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            crm_query = crm_query.group_by(
                CRMEnhancement.campaign_id, CRMEnhancement.campaign_name
            )
            crm_rows = crm_query.all()

            if not crm_rows:
                logger.info("No CRM leads with campaign_id found for attribution")
                return {}

            # Collect campaign IDs that have CRM data
            crm_campaign_ids = [r[0] for r in crm_rows if r[0]]

            # ---- Per-campaign spend from campaign_performance ----
            spend_query = self.db.query(
                CampaignPerformance.campaign_id,
                func.sum(CampaignPerformance.cost_micros).label("total_cost_micros"),
                func.sum(CampaignPerformance.clicks).label("total_clicks"),
                func.sum(CampaignPerformance.impressions).label("total_impressions"),
                func.sum(CampaignPerformance.conversions).label("total_conversions"),
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date,
                CampaignPerformance.campaign_id.in_(crm_campaign_ids),
            )

            if customer_ids:
                spend_query = spend_query.filter(
                    CampaignPerformance.customer_id.in_(customer_ids)
                )

            spend_query = spend_query.group_by(CampaignPerformance.campaign_id)
            spend_rows = {r[0]: r for r in spend_query.all()}

            # ---- Combine ----
            campaigns = []
            totals = {"leads": 0, "admitted": 0, "vob_verified": 0, "spend": 0.0}

            for row in crm_rows:
                cid, cname, leads_count, vob, admits = row
                spend_row = spend_rows.get(cid)
                spend_dollars = (spend_row[1] / 1_000_000) if spend_row and spend_row[1] else 0.0

                cost_per_admit = round(spend_dollars / admits, 2) if admits else None
                lead_to_admit = round(admits / leads_count * 100, 2) if leads_count else 0

                campaigns.append({
                    "campaign_id": cid,
                    "campaign_name": cname or "Unknown",
                    "leads": leads_count,
                    "vob_verified": vob or 0,
                    "admitted": admits or 0,
                    "spend": round(spend_dollars, 2),
                    "cost_per_admit": cost_per_admit,
                    "lead_to_admit_rate": lead_to_admit,
                    "cost_per_lead": round(spend_dollars / leads_count, 2) if leads_count and spend_dollars else None,
                })

                totals["leads"] += leads_count
                totals["admitted"] += admits or 0
                totals["vob_verified"] += vob or 0
                totals["spend"] += spend_dollars

            campaigns.sort(key=lambda c: c["admitted"] or 0, reverse=True)

            totals["cost_per_admit"] = (
                round(totals["spend"] / totals["admitted"], 2)
                if totals["admitted"] else None
            )
            totals["lead_to_admit_rate"] = (
                round(totals["admitted"] / totals["leads"] * 100, 2)
                if totals["leads"] else 0
            )

            logger.info(
                f"Admit attribution: {totals['admitted']} admits from "
                f"{totals['leads']} leads across {len(campaigns)} campaigns, "
                f"overall CPA=${totals['cost_per_admit']}"
            )

            return {
                "campaigns": campaigns,
                "totals": totals,
            }

        except Exception as e:
            logger.error(f"Error fetching admit attribution (Google): {e}")
            self.db.rollback()
            return {}

    async def fetch_keyword_admit_attribution(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> List[Dict]:
        """
        Keyword-level admit attribution.

        Joins crm_enhancement (via ad_group_name or call_level_data keyword)
        to keyword_performance for cost-per-admit by keyword.
        """
        try:
            logger.info("Fetching keyword-level admit attribution")

            # CRM leads have ad_group_name but not keyword directly.
            # CallLevelData has keyword + gclid, and CRM has gclid.
            # Best path: CRM.gclid → CallLevelData.gclid → CallLevelData.keyword
            from sqlalchemy import text as sa_text

            rows = self.db.execute(sa_text("""
                SELECT
                    cld.keyword,
                    COUNT(DISTINCT crm.id) AS total_leads,
                    COUNT(DISTINCT CASE WHEN crm.admitted = true THEN crm.id END) AS admitted,
                    COUNT(DISTINCT CASE WHEN crm.vob_verified = true THEN crm.id END) AS vob_verified
                FROM crm_enhancement crm
                JOIN call_level_data cld ON crm.gclid = cld.gclid
                WHERE crm.lead_created_at >= :start_date
                  AND crm.lead_created_at <= :end_date
                  AND cld.keyword IS NOT NULL
                  AND cld.keyword != ''
                  AND crm.gclid IS NOT NULL
                  {campaign_filter}
                GROUP BY cld.keyword
                ORDER BY admitted DESC, total_leads DESC
                LIMIT 50
            """.format(
                campaign_filter="AND crm.campaign_id = ANY(:campaign_ids)" if campaign_ids else ""
            )), {
                "start_date": start_date,
                "end_date": end_date,
                **({"campaign_ids": campaign_ids} if campaign_ids else {}),
            }).fetchall()

            results = []
            for row in rows:
                keyword, leads_count, admits, vob = row
                results.append({
                    "keyword": keyword,
                    "leads": leads_count,
                    "admitted": admits,
                    "vob_verified": vob,
                    "lead_to_admit_rate": round(admits / leads_count * 100, 2) if leads_count else 0,
                })

            logger.info(f"Keyword attribution: {len(results)} keywords with lead data")
            return results

        except Exception as e:
            logger.error(f"Error fetching keyword admit attribution: {e}")
            self.db.rollback()
            return []

    async def fetch_search_term_admit_attribution(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> List[Dict]:
        """
        Search-term-level admit attribution.

        Uses crm_enhancement.search_term (populated by search term attribution)
        to map search terms → admits.
        """
        try:
            logger.info("Fetching search-term-level admit attribution")

            query = self.db.query(
                CRMEnhancement.search_term,
                func.count(CRMEnhancement.id).label("total_leads"),
                func.sum(
                    func.cast(CRMEnhancement.admitted, Integer)
                ).label("admitted"),
                func.sum(
                    func.cast(CRMEnhancement.vob_verified, Integer)
                ).label("vob_verified"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date,
                CRMEnhancement.search_term.isnot(None),
                CRMEnhancement.search_term != '',
            )

            if campaign_ids:
                query = query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            query = query.group_by(CRMEnhancement.search_term).order_by(
                func.sum(
                    func.cast(CRMEnhancement.admitted, Integer)
                ).desc(),
                func.count(CRMEnhancement.id).desc(),
            ).limit(50)

            rows = query.all()

            results = []
            for row in rows:
                search_term, leads_count, admits, vob = row
                results.append({
                    "search_term": search_term,
                    "leads": leads_count,
                    "admitted": admits or 0,
                    "vob_verified": vob or 0,
                    "lead_to_admit_rate": round((admits or 0) / leads_count * 100, 2) if leads_count else 0,
                })

            logger.info(f"Search term attribution: {len(results)} terms with lead data")
            return results

        except Exception as e:
            logger.error(f"Error fetching search term admit attribution: {e}")
            self.db.rollback()
            return []

    async def fetch_geographic_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """
        Fetch geographic performance data from the geographic_performance table.

        Returns per-state: impressions, clicks, cost, conversions, CPA.
        Cross-references with call origin data when available.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching geographic performance data")

            filters = ["g.date >= :start_date", "g.date <= :end_date"]
            params: dict = {"start_date": start_date, "end_date": end_date}

            if campaign_ids:
                filters.append("g.campaign_id = ANY(:campaign_ids)")
                params["campaign_ids"] = campaign_ids
            if customer_ids:
                filters.append("g.customer_id = ANY(:customer_ids)")
                params["customer_ids"] = customer_ids

            where_clause = " AND ".join(filters)

            rows = self.db.execute(sa_text(f"""
                SELECT
                    g.target_state_name,
                    g.target_city_name,
                    SUM(g.impressions) AS impressions,
                    SUM(g.clicks) AS clicks,
                    SUM(g.cost_micros) / 1000000.0 AS cost,
                    SUM(g.conversions) AS conversions,
                    AVG(g.click_through_rate) AS avg_ctr
                FROM geographic_performance g
                WHERE {where_clause}
                GROUP BY g.target_state_name, g.target_city_name
                ORDER BY SUM(g.cost_micros) DESC
                LIMIT 50
            """), params).fetchall()

            results = []
            for row in rows:
                state, city, impressions, clicks, cost, conversions, ctr = row
                cost_val = float(cost) if cost else 0
                conv_val = float(conversions) if conversions else 0

                results.append({
                    "state": state or "Unknown",
                    "city": city or "",
                    "impressions": impressions or 0,
                    "clicks": clicks or 0,
                    "cost": round(cost_val, 2),
                    "conversions": round(conv_val, 2),
                    "ctr": round(float(ctr) * 100, 2) if ctr else 0,
                    "cpa": round(cost_val / conv_val, 2) if conv_val > 0 else None,
                })

            # Cross-reference with call origin data
            # Note: geographic_performance uses full state names (e.g. "Florida")
            # while call_level_data.state may use abbreviations (e.g. "FL").
            # We build a lookup keyed by both formats for robust matching.
            if results:
                call_states = {}
                try:
                    call_rows = self.db.execute(sa_text("""
                        SELECT state, COUNT(*) as call_count
                        FROM call_level_data
                        WHERE call_datetime >= :start_date
                          AND call_datetime <= :end_date
                          AND state IS NOT NULL
                        GROUP BY state
                    """), {"start_date": start_date, "end_date": end_date}).fetchall()
                    # Build lookup keyed by both raw value and upper-cased for case-insensitive matching
                    for r in call_rows:
                        call_states[r[0]] = r[1]
                        call_states[r[0].upper()] = r[1]
                        call_states[r[0].lower()] = r[1]
                except Exception:
                    pass

                # US state name → abbreviation map for cross-format matching
                state_abbrev = {
                    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
                    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
                    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
                    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
                    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
                    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
                    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
                    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
                    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
                    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
                    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
                    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
                    "wisconsin": "WI", "wyoming": "WY",
                }

                for geo_result in results:
                    state_name = geo_result["state"]
                    # Try direct match first
                    calls = call_states.get(state_name, 0)
                    if not calls:
                        # Try abbreviation lookup (geo has full name, calls have abbreviation)
                        abbrev = state_abbrev.get(state_name.lower(), "")
                        calls = call_states.get(abbrev, 0)
                    if not calls:
                        # Try reverse: geo has abbreviation, calls have full name
                        abbrev_to_name = {v: k for k, v in state_abbrev.items()}
                        full_name = abbrev_to_name.get(state_name.upper(), "")
                        calls = call_states.get(full_name, call_states.get(full_name.title(), 0))
                    geo_result["calls_from_state"] = calls

            logger.info(f"Geographic performance: {len(results)} state/city combinations")
            return results

        except Exception as e:
            logger.error(f"Error fetching geographic performance: {e}")
            self.db.rollback()
            return []

    def _group_by_campaign(self, leads: List) -> Dict:
        """Group leads by campaign."""
        by_campaign = {}
        for lead in leads:
            campaign_name = lead.campaign_name or 'Unknown'
            if campaign_name not in by_campaign:
                by_campaign[campaign_name] = 0
            by_campaign[campaign_name] += 1
        return by_campaign

    def _calculate_comprehensive_summary(self, data: Dict) -> Dict:
        """Calculate summary metrics across all tables."""
        summary = {}

        # Campaign metrics (from campaign_performance OR google_ads_data)
        campaigns = None
        if 'campaign_performance' in data and data['campaign_performance']:
            campaigns = data['campaign_performance']
        elif 'google_ads_data' in data and data['google_ads_data']:
            campaigns = data['google_ads_data']

        if campaigns:
            summary['total_impressions'] = sum(c.get('impressions', 0) for c in campaigns)
            summary['total_clicks'] = sum(c.get('clicks', 0) for c in campaigns)
            summary['total_cost'] = round(sum(c.get('cost', 0) for c in campaigns), 2)
            summary['total_conversions'] = sum(c.get('conversions', 0) for c in campaigns)
            summary['total_conversion_value'] = round(sum(c.get('conversion_value', 0) for c in campaigns), 2)

            if summary['total_impressions'] > 0:
                summary['overall_ctr'] = round(summary['total_clicks'] / summary['total_impressions'] * 100, 2)
            if summary['total_cost'] > 0:
                summary['overall_roas'] = round(summary['total_conversion_value'] / summary['total_cost'], 2)
            if summary['total_conversions'] > 0:
                summary['overall_cpa'] = round(summary['total_cost'] / summary['total_conversions'], 2)

        # Call metrics
        if 'call_data' in data and data['call_data']:
            summary['total_calls'] = data['call_data'].get('total_calls', 0)
            summary['avg_call_duration'] = data['call_data'].get('average_duration_seconds', 0)

        # CRM metrics
        if 'crm_data' in data and data['crm_data']:
            summary['total_leads'] = data['crm_data'].get('total_leads', 0)
            summary['admission_rate'] = data['crm_data'].get('admission_rate', 0)
            summary['vob_verification_rate'] = data['crm_data'].get('vob_verification_rate', 0)

        # Keyword metrics
        if 'keyword_performance' in data and data['keyword_performance']:
            keywords = data['keyword_performance']
            quality_scores = [k['quality_score'] for k in keywords if k['quality_score']]
            if quality_scores:
                summary['avg_quality_score'] = round(sum(quality_scores) / len(quality_scores), 1)

        return summary

    async def fetch_campaign_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
        limit: int = 2000
    ) -> List[Dict]:
        """
        Fetch comprehensive campaign performance data AGGREGATED BY CAMPAIGN.

        Returns one row per campaign with totals for the date range, including
        calculated conversion_rate for filtering.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING CAMPAIGN_PERFORMANCE (AGGREGATED)")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs (Accounts): {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            # Use aggregation query to get totals per campaign
            query = self.db.query(
                CampaignPerformance.customer_id,
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
                func.max(CampaignPerformance.campaign_status).label('campaign_status'),
                func.max(CampaignPerformance.campaign_type).label('campaign_type'),
                func.max(CampaignPerformance.campaign_budget_amount).label('budget_amount'),
                func.max(CampaignPerformance.campaign_budget_type).label('budget_type'),
                func.max(CampaignPerformance.bidding_strategy_type).label('bid_strategy_type'),
                func.sum(CampaignPerformance.impressions).label('total_impressions'),
                func.sum(CampaignPerformance.clicks).label('total_clicks'),
                func.sum(CampaignPerformance.cost_micros).label('total_cost_micros'),
                func.sum(CampaignPerformance.conversions).label('total_conversions'),
                func.sum(CampaignPerformance.conversion_value).label('total_conversion_value'),
                func.avg(CampaignPerformance.search_impression_share).label('avg_search_impression_share'),
                func.avg(CampaignPerformance.optimization_score).label('avg_optimization_score'),
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date
            )

            # Filter by customer_id (account) if specified
            if customer_ids:
                query = query.filter(CampaignPerformance.customer_id.in_(customer_ids))
                logger.info(f"  ✅ Applied customer_id filter: {customer_ids}")

            if campaign_ids:
                query = query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))

            # Group by campaign
            query = query.group_by(
                CampaignPerformance.customer_id,
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name
            ).order_by(func.sum(CampaignPerformance.cost_micros).desc()).limit(limit)

            results = query.all()

            logger.info(f"  ✅ Retrieved {len(results)} unique campaigns (aggregated)")
            logger.info("=" * 80)

            campaigns = []
            for r in results:
                total_clicks = int(r.total_clicks) if r.total_clicks else 0
                total_conversions = float(r.total_conversions) if r.total_conversions else 0.0
                total_cost = float(r.total_cost_micros) / 1_000_000 if r.total_cost_micros else 0.0
                total_impressions = int(r.total_impressions) if r.total_impressions else 0

                # Calculate conversion rate (conversions / clicks * 100)
                conversion_rate = (total_conversions / float(total_clicks) * 100) if total_clicks > 0 else 0.0
                # Calculate CTR
                ctr = (float(total_clicks) / float(total_impressions) * 100) if total_impressions > 0 else 0.0
                # Calculate CPA
                cpa = (total_cost / total_conversions) if total_conversions > 0 else 0.0

                campaigns.append({
                    'customer_id': r.customer_id,
                    'campaign_id': r.campaign_id,
                    'campaign_name': r.campaign_name,
                    'campaign_status': r.campaign_status,
                    'campaign_type': r.campaign_type,
                    'budget_amount': float(r.budget_amount) if r.budget_amount else 0,
                    'budget_type': r.budget_type,
                    'bid_strategy_type': r.bid_strategy_type,
                    'impressions': total_impressions,
                    'clicks': total_clicks,
                    'cost': total_cost,
                    'conversions': total_conversions,
                    'conversion_value': float(r.total_conversion_value) if r.total_conversion_value else 0,
                    'conversion_rate': round(conversion_rate, 3),  # As percentage (e.g., 0.21 means 0.21%)
                    'ctr': round(ctr, 2),
                    'cpa': round(cpa, 2),
                    'search_impression_share': float(r.avg_search_impression_share) if r.avg_search_impression_share else 0,
                    'optimization_score': float(r.avg_optimization_score) if r.avg_optimization_score else 0,
                })

            # Log top campaigns by spend for debugging
            logger.info("Top 5 campaigns by spend:")
            for c in campaigns[:5]:
                logger.info(f"  - {c['campaign_name']}: ${c['cost']:,.2f} spend, {c['conversions']:.1f} conv, {c['conversion_rate']:.3f}% conv rate")

            return campaigns

        except Exception as e:
            logger.error(f"Error fetching campaign performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_search_term_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000
    ) -> List[Dict]:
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

            # Apply limit
            results = results[:limit]

            # Log summary for debugging
            if results:
                unique_terms = len(search_term_aggregates)
                total_cost = sum(r['cost'] for r in results)
                total_clicks = sum(r['clicks'] for r in results)
                total_conversions = sum(r['conversions'] for r in results)

                logger.info(f"  📊 Aggregated to {unique_terms} unique search terms")
                logger.info(f"  💰 Total cost: ${total_cost:,.2f}")
                logger.info(f"  🖱️ Total clicks: {total_clicks:,}")
                logger.info(f"  ✅ Total conversions: {total_conversions:.1f}")

                # Show top 5 for debugging
                logger.info(f"  Top 5 by cost:")
                for st in results[:5]:
                    logger.info(f"    - '{st['search_term']}': ${st['cost']:,.2f} ({st['conversions']} conv)")

            logger.info("=" * 80)
            return results

        except Exception as e:
            logger.error(f"Error fetching search term performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_ad_group_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 1000
    ) -> List[Dict]:
        """Fetch ad group performance data."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING AD_GROUP_PERFORMANCE")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(AdGroupPerformance).filter(
                AdGroupPerformance.date >= start_date,
                AdGroupPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(AdGroupPerformance.campaign_id.in_(campaign_ids))

            ad_groups = query.order_by(
                AdGroupPerformance.conversions.desc().nullslast()
            ).limit(limit).all()

            logger.info(f"  ✅ Retrieved {len(ad_groups)} rows from ad_group_performance")
            logger.info("=" * 80)

            return [
                {
                    'campaign_id': ag.campaign_id,
                    'campaign_name': ag.campaign_name,
                    'ad_group_id': ag.ad_group_id,
                    'ad_group_name': ag.ad_group_name,
                    'ad_group_status': ag.ad_group_status,
                    'date': ag.date.isoformat() if ag.date else None,
                    'target_roas': float(ag.target_roas) if ag.target_roas else None,
                    'impressions': ag.impressions or 0,
                    'clicks': ag.clicks or 0,
                    'cost': float(ag.cost_micros / 1_000_000) if ag.cost_micros else 0,
                    'conversions': float(ag.conversions) if ag.conversions else 0,
                    'conversion_value': float(ag.conversion_value) if ag.conversion_value else 0,
                    'ctr': float(ag.click_through_rate) if ag.click_through_rate else 0,
                    'cpa': float(ag.cost_per_conversion) if ag.cost_per_conversion else None,
                    'roas': float(ag.roas) if ag.roas else 0,
                    'device': ag.device,
                    'day_of_week': ag.day_of_week,
                }
                for ag in ad_groups
            ]

        except Exception as e:
            logger.error(f"Error fetching ad group performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_ads_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 1000
    ) -> List[Dict]:
        """Fetch individual ad performance data."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING ADS_PERFORMANCE")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(AdsPerformance).filter(
                AdsPerformance.date >= start_date,
                AdsPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(AdsPerformance.campaign_id.in_(campaign_ids))

            ads = query.order_by(
                AdsPerformance.conversions.desc().nullslast()
            ).limit(limit).all()

            logger.info(f"  ✅ Retrieved {len(ads)} rows from ads_performance")
            logger.info("=" * 80)

            return [
                {
                    'campaign_id': ad.campaign_id,
                    'campaign_name': ad.campaign_name,
                    'ad_id': ad.ad_id,
                    'ad_type': ad.ad_type,
                    'ad_status': ad.ad_status,
                    'ad_strength': ad.ad_strength,
                    'headline': ad.text_ad_headline,
                    'description_1': ad.text_ad_description_1,
                    'description_2': ad.text_ad_description_2,
                    'date': ad.date.isoformat() if ad.date else None,
                    'impressions': ad.impressions or 0,
                    'clicks': ad.clicks or 0,
                    'cost': float(ad.cost_micros / 1_000_000) if ad.cost_micros else 0,
                    'conversions': float(ad.conversions) if ad.conversions else 0,
                    'conversion_value': float(ad.conversion_value) if ad.conversion_value else 0,
                    'ctr': float(ad.click_through_rate) if ad.click_through_rate else 0,
                    'cpa': float(ad.cost_per_conversion) if ad.cost_per_conversion else None,
                    'device': ad.device,
                }
                for ad in ads
            ]

        except Exception as e:
            logger.error(f"Error fetching ads performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_conversion_actions(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type
    ) -> List[Dict]:
        """Fetch conversion actions data."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING CONVERSION_ACTIONS")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(ConversionAction).filter(
                ConversionAction.date >= start_date,
                ConversionAction.date <= end_date
            )

            # Note: conversion_actions doesn't have campaign_id filter in some schemas
            # Remove this filter if it causes issues
            if campaign_ids and hasattr(ConversionAction, 'campaign_id'):
                query = query.filter(ConversionAction.campaign_id.in_(campaign_ids))

            conversions = query.all()

            logger.info(f"  ✅ Retrieved {len(conversions)} rows from conversion_actions")
            logger.info("=" * 80)

            return [
                {
                    'conversion_action_id': c.conversion_action_id,
                    'conversion_action_name': c.conversion_action_name,
                    'conversion_action_category': c.conversion_action_category,
                    'conversion_action_type': c.conversion_action_type,
                    'conversion_action_origin': c.conversion_action_origin,
                    'primary_for_goal': c.primary_for_goal,
                    'counting_type': c.counting_type,
                    'attribution_model': c.attribution_model,
                    'date': c.date.isoformat() if c.date else None,
                    'all_conversions': float(c.all_conversions) if c.all_conversions else 0,
                    'all_conversions_value': float(c.all_conversions_value) if c.all_conversions_value else 0,
                }
                for c in conversions
            ]

        except Exception as e:
            logger.error(f"Error fetching conversion actions: {str(e)}")
            self.db.rollback()  # Rollback failed transaction
            return []

    async def fetch_change_events(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
        limit: int = 200
    ) -> List[Dict]:
        """Fetch Google Ads change history events."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING GOOGLE_ADS_CHANGE_EVENTS")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(GoogleAdsChangeEvent).filter(
                GoogleAdsChangeEvent.change_date_time >= start_date,
                GoogleAdsChangeEvent.change_date_time <= end_date
            )

            if campaign_ids:
                query = query.filter(GoogleAdsChangeEvent.campaign_id.in_(campaign_ids))

            if customer_ids:
                query = query.filter(GoogleAdsChangeEvent.customer_id.in_(customer_ids))

            query = query.order_by(GoogleAdsChangeEvent.change_date_time.desc()).limit(limit)

            events = query.all()

            logger.info(f"  ✅ Retrieved {len(events)} change events")
            logger.info("=" * 80)

            return [
                {
                    'change_date_time': e.change_date_time.isoformat() if e.change_date_time else None,
                    'change_resource_type': e.change_resource_type,
                    'resource_change_operation': e.resource_change_operation,
                    'user_email': e.user_email,
                    'client_type': e.client_type,
                    'campaign_id': e.campaign_id,
                    'campaign_name': e.campaign_name,
                    'ad_group_id': e.ad_group_id,
                    'ad_group_name': e.ad_group_name,
                    'asset_id': e.asset_id,
                    'asset_name': e.asset_name,
                    'changed_fields': e.changed_fields,
                    'old_resource': e.old_resource_json,
                    'new_resource': e.new_resource_json,
                }
                for e in events
            ]

        except Exception as e:
            logger.error(f"Error fetching change events: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_day_of_week_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type
    ) -> List[Dict]:
        """
        Fetch campaign performance aggregated by day of week.
        Uses EXTRACT(DOW FROM date) on campaign_performance table to calculate
        day-of-week from actual dates, since the day_of_week column is not populated.

        PostgreSQL EXTRACT(DOW FROM date) returns: 0=Sunday, 1=Monday, ..., 6=Saturday
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING DAY-OF-WEEK PERFORMANCE")
            logger.info(f"  Date Range: {start_date} to {end_date}")
            if campaign_ids:
                logger.info(f"  Campaign IDs: {campaign_ids}")

            # Extract day of week from date column (0=Sunday, 1=Monday, ..., 6=Saturday)
            dow_extract = extract('dow', CampaignPerformance.date)

            query = self.db.query(
                dow_extract.label('day_num'),
                func.sum(CampaignPerformance.clicks).label('total_clicks'),
                func.sum(CampaignPerformance.impressions).label('total_impressions'),
                func.sum(CampaignPerformance.cost_micros).label('total_cost'),
                func.sum(CampaignPerformance.conversions).label('total_conversions'),
                func.sum(CampaignPerformance.conversion_value).label('total_conv_value')
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))

            query = query.group_by(dow_extract).order_by(dow_extract)

            results = query.all()

            logger.info(f"  Retrieved day-of-week data for {len(results)} days")
            logger.info("=" * 80)

            # Map day numbers to names (PostgreSQL: 0=Sunday, 1=Monday, ..., 6=Saturday)
            day_names = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

            # Define day order for sorting (Monday first)
            day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

            # Convert to dictionaries and calculate metrics
            data = []
            for row in results:
                day_name = day_names[int(row.day_num)]
                total_cost = float(row.total_cost or 0) / 1_000_000  # Convert micros to dollars
                total_clicks = int(row.total_clicks or 0)
                total_impressions = int(row.total_impressions or 0)
                total_conversions = float(row.total_conversions or 0)
                total_conv_value = float(row.total_conv_value or 0)

                data.append({
                    "day": day_name,
                    "clicks": total_clicks,
                    "impressions": total_impressions,
                    "cost": round(total_cost, 2),
                    "conversions": round(total_conversions, 2),
                    "conversion_value": round(total_conv_value, 2),
                    "ctr": round((total_clicks / total_impressions * 100), 2) if total_impressions > 0 else 0,
                    "conversion_rate": round((total_conversions / total_clicks * 100), 2) if total_clicks > 0 else 0,
                    "cpc": round((total_cost / total_clicks), 2) if total_clicks > 0 else 0,
                    "roas": round((total_conv_value / total_cost), 2) if total_cost > 0 else 0
                })

            # Sort by day order (Monday first)
            data.sort(key=lambda x: day_order.index(x['day']) if x['day'] in day_order else 999)

            return data

        except Exception as e:
            logger.error(f"Error fetching day-of-week performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_full_funnel(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> Dict[str, Any]:
        """
        Build full-funnel view: Spend → Clicks → Calls → Leads → VOBs → Admits.

        Combines campaign_performance (spend/clicks), call_level_data (calls),
        and crm_enhancement (leads/vob/admits) into staged funnel with
        conversion rates and cost-per-stage.
        """
        try:
            logger.info(f"Fetching Google Ads full funnel ({start_date} to {end_date})")

            # Stage 1: Spend + Clicks from campaign_performance
            ads_query = self.db.query(
                func.sum(CampaignPerformance.impressions).label("impressions"),
                func.sum(CampaignPerformance.clicks).label("clicks"),
                func.sum(CampaignPerformance.cost_micros).label("cost_micros"),
                func.sum(CampaignPerformance.conversions).label("conversions"),
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date,
            )
            if campaign_ids:
                ads_query = ads_query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))
            ads_row = ads_query.one_or_none()

            impressions = int(ads_row.impressions or 0) if ads_row else 0
            clicks = int(ads_row.clicks or 0) if ads_row else 0
            spend = float(ads_row.cost_micros or 0) / 1_000_000 if ads_row else 0
            ga_conversions = float(ads_row.conversions or 0) if ads_row else 0

            # Stage 2: Calls from call_level_data
            calls_query = self.db.query(
                func.count(CallLevelData.call_id).label("total_calls"),
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date,
            )
            if campaign_ids:
                calls_query = calls_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            calls_row = calls_query.one_or_none()
            total_calls = int(calls_row.total_calls or 0) if calls_row else 0

            # Stage 3: Leads, VOBs, Admits from crm_enhancement
            crm_query = self.db.query(
                func.count(CRMEnhancement.id).label("total_leads"),
                func.sum(func.cast(CRMEnhancement.vob_verified == True, Integer)).label("vob_count"),
                func.sum(func.cast(CRMEnhancement.admitted == True, Integer)).label("admit_count"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date,
            )
            if campaign_ids:
                crm_query = crm_query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))
            crm_row = crm_query.one_or_none()

            leads = int(crm_row.total_leads or 0) if crm_row else 0
            vobs = int(crm_row.vob_count or 0) if crm_row else 0
            admits = int(crm_row.admit_count or 0) if crm_row else 0

            funnel = {
                "platform": "google",
                "spend": round(spend, 2),
                "impressions": impressions,
                "clicks": clicks,
                "ga_conversions": ga_conversions,
                "calls": total_calls,
                "leads": leads,
                "vobs": vobs,
                "admits": admits,
                "conversion_rates": {
                    "impression_to_click": round(clicks / impressions * 100, 2) if impressions else 0,
                    "click_to_call": round(total_calls / clicks * 100, 2) if clicks else 0,
                    "click_to_lead": round(leads / clicks * 100, 2) if clicks else 0,
                    "lead_to_vob": round(vobs / leads * 100, 1) if leads else 0,
                    "vob_to_admit": round(admits / vobs * 100, 1) if vobs else 0,
                    "lead_to_admit": round(admits / leads * 100, 1) if leads else 0,
                },
                "cost_per_stage": {
                    "cost_per_click": round(spend / clicks, 2) if clicks else 0,
                    "cost_per_call": round(spend / total_calls, 2) if total_calls else 0,
                    "cost_per_lead": round(spend / leads, 2) if leads else 0,
                    "cost_per_vob": round(spend / vobs, 2) if vobs else 0,
                    "cost_per_admit": round(spend / admits, 2) if admits else 0,
                },
            }

            logger.info(
                f"Google funnel: ${spend:,.0f} spend → {clicks:,} clicks → "
                f"{total_calls:,} calls → {leads} leads → {vobs} VOBs → {admits} admits"
            )
            return funnel

        except Exception as e:
            logger.error(f"Error fetching Google full funnel: {e}")
            self.db.rollback()
            return {}

    async def fetch_insurance_by_campaign(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 30,
    ) -> List[Dict]:
        """
        Group CRM insurance data by campaign to show which campaigns
        attract insured vs uninsured leads.

        Returns per-campaign: total_leads, insured_count, coverage_rate,
        avg_deductible, insured_admit_rate, overall_admit_rate.
        """
        try:
            logger.info(f"Fetching insurance-by-campaign ({start_date} to {end_date})")

            query = self.db.query(
                CRMEnhancement.campaign_id,
                CRMEnhancement.campaign_name,
                func.count(CRMEnhancement.id).label("total_leads"),
                func.count(
                    func.nullif(CRMEnhancement.ben_is_active, False)
                ).label("insured_count"),
                func.avg(CRMEnhancement.ben_deductible_remaining).label("avg_deductible"),
                func.avg(CRMEnhancement.ben_oop_remaining).label("avg_oop"),
                func.sum(
                    func.cast(CRMEnhancement.admitted == True, Integer)
                ).label("total_admits"),
                func.sum(
                    func.cast(
                        and_(CRMEnhancement.admitted == True, CRMEnhancement.ben_is_active == True),
                        Integer,
                    )
                ).label("insured_admits"),
                func.sum(
                    func.cast(CRMEnhancement.vob_verified == True, Integer)
                ).label("vob_count"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date,
                CRMEnhancement.campaign_id.isnot(None),
            )

            if campaign_ids:
                query = query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            query = query.group_by(
                CRMEnhancement.campaign_id,
                CRMEnhancement.campaign_name,
            ).order_by(func.count(CRMEnhancement.id).desc()).limit(limit)

            rows = query.all()

            results = []
            for row in rows:
                total = row.total_leads or 0
                insured = row.insured_count or 0
                admits = row.total_admits or 0
                insured_admits = row.insured_admits or 0

                results.append({
                    "campaign_id": row.campaign_id,
                    "campaign_name": row.campaign_name or f"Campaign #{row.campaign_id}",
                    "total_leads": total,
                    "insured_count": insured,
                    "coverage_rate": round(insured / total * 100, 1) if total else 0,
                    "avg_deductible": round(float(row.avg_deductible), 2) if row.avg_deductible else None,
                    "avg_oop_remaining": round(float(row.avg_oop), 2) if row.avg_oop else None,
                    "total_admits": admits,
                    "insured_admits": insured_admits,
                    "overall_admit_rate": round(admits / total * 100, 1) if total else 0,
                    "insured_admit_rate": round(insured_admits / insured * 100, 1) if insured else 0,
                    "vob_count": row.vob_count or 0,
                })

            logger.info(f"Insurance by campaign: {len(results)} campaigns")
            return results

        except Exception as e:
            logger.error(f"Error fetching insurance by campaign: {e}")
            self.db.rollback()
            return []

    def _aggregate_by_campaign(self, records: List[Dict], aggregation: str = 'average') -> List[Dict]:
        """
        Aggregate daily campaign records into campaign-level summaries.
        Used when dimensions=['campaign'] is specified.

        Args:
            records: List of daily campaign performance records
            aggregation: Type of aggregation ('average', 'sum', 'total')

        Returns:
            List of aggregated campaign-level records
        """
        from collections import defaultdict

        campaigns = defaultdict(lambda: {
            'clicks': [],
            'impressions': [],
            'cost': [],
            'conversions': [],
            'conversion_value': [],
            'search_impression_share': [],
            'search_top_impression_share': [],
            'search_absolute_top_impression_share': [],
            'top_impression_percentage': [],
            'absolute_top_impression_percentage': [],
            'campaign_name': None,
            'campaign_id': None
        })

        # Group records by campaign_id
        for record in records:
            campaign_id = record.get('campaign_id')
            if not campaign_id:
                continue

            camp = campaigns[campaign_id]

            # Store campaign identifiers
            if not camp['campaign_name']:
                camp['campaign_name'] = record.get('campaign_name')
                camp['campaign_id'] = campaign_id

            # Collect values for aggregation
            camp['clicks'].append(record.get('clicks', 0))
            camp['impressions'].append(record.get('impressions', 0))
            camp['cost'].append(record.get('cost', 0))
            camp['conversions'].append(record.get('conversions', 0))
            camp['conversion_value'].append(record.get('conversion_value', 0))

            # Impression share fields
            sis = record.get('search_impression_share', 0)
            if sis > 0:
                camp['search_impression_share'].append(sis)

            stis = record.get('search_top_impression_share', 0)
            if stis > 0:
                camp['search_top_impression_share'].append(stis)

            satis = record.get('search_absolute_top_impression_share', 0)
            if satis > 0:
                camp['search_absolute_top_impression_share'].append(satis)

            tip = record.get('top_impression_percentage', 0)
            if tip > 0:
                camp['top_impression_percentage'].append(tip)

            atip = record.get('absolute_top_impression_percentage', 0)
            if atip > 0:
                camp['absolute_top_impression_percentage'].append(atip)

        # Aggregate values
        aggregated = []
        for campaign_id, data in campaigns.items():
            total_clicks = sum(data['clicks'])
            total_impressions = sum(data['impressions'])
            total_cost = sum(data['cost'])
            total_conversions = sum(data['conversions'])
            total_conv_value = sum(data['conversion_value'])

            # Average impression share values (only non-zero values)
            avg_sis = sum(data['search_impression_share']) / len(data['search_impression_share']) if data['search_impression_share'] else 0
            avg_stis = sum(data['search_top_impression_share']) / len(data['search_top_impression_share']) if data['search_top_impression_share'] else 0
            avg_satis = sum(data['search_absolute_top_impression_share']) / len(data['search_absolute_top_impression_share']) if data['search_absolute_top_impression_share'] else 0
            avg_tip = sum(data['top_impression_percentage']) / len(data['top_impression_percentage']) if data['top_impression_percentage'] else 0
            avg_atip = sum(data['absolute_top_impression_percentage']) / len(data['absolute_top_impression_percentage']) if data['absolute_top_impression_percentage'] else 0

            aggregated.append({
                'campaign_id': campaign_id,
                'campaign_name': data['campaign_name'],
                'clicks': total_clicks,
                'impressions': total_impressions,
                'cost': round(total_cost, 2),
                'conversions': round(total_conversions, 2),
                'conversion_value': round(total_conv_value, 2),
                'ctr': round((total_clicks / total_impressions * 100), 2) if total_impressions > 0 else 0,
                'conversion_rate': round((total_conversions / total_clicks * 100), 2) if total_clicks > 0 else 0,
                'cpc': round((total_cost / total_clicks), 2) if total_clicks > 0 else 0,
                'cost_per_conversion': round((total_cost / total_conversions), 2) if total_conversions > 0 else 0,
                'roas': round((total_conv_value / total_cost), 2) if total_cost > 0 else 0,
                # Impression share metrics (averaged)
                'search_impression_share': round(avg_sis, 6),
                'search_top_impression_share': round(avg_stis, 6),
                'search_absolute_top_impression_share': round(avg_satis, 6),
                'top_impression_percentage': round(avg_tip, 6),
                'absolute_top_impression_percentage': round(avg_atip, 6),
                'data_points': len(data['clicks'])
            })

        # Sort by impressions descending
        aggregated.sort(key=lambda x: x['impressions'], reverse=True)

        return aggregated
