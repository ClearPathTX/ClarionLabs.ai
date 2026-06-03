"""
Enhanced Data Fetcher - Active Tables Only

Intelligently fetches data from active database tables based on query context:
1. CampaignPerformance - Authoritative campaign-level spend, conversions, impression share (cost_micros)
2. AdGroupPerformance - Ad group drill-downs with exact cost_micros, status, device, day-of-week
3. KeywordPerformance - Keyword quality scores, bids, performance
4. CallLevelData - Call tracking, transcripts, demographics
5. CRMEnhancement - Lead status, admissions, VOB verification

Note: campaign_performance is the authoritative spend source (uses cost_micros).
ad_group_performance is used for ad-group drill-downs (also uses cost_micros — no approximation).
campaign_performance and conversion_actions are used for KPI calculations
(CPA, conversion tracking) outside this fetcher.

Architecture: Domain-specific fetch methods are implemented as mixins in
app/llm/fetchers/. This facade class inherits from all mixins and provides
the orchestration layer (fetch_comprehensive_data, _determine_tables_needed,
_calculate_comprehensive_summary).
"""

from typing import Dict, List, Optional, Any
from datetime import date as date_type
from sqlalchemy.orm import Session
from loguru import logger

from app.llm.data_budget import DataBudget, pre_aggregate_search_terms
from app.llm.fetch_cache import make_cache_key, cache_get, cache_set
from app.llm.fetchers import (
    CampaignFetcherMixin,
    KeywordFetcherMixin,
    CallFetcherMixin,
    SearchTermFetcherMixin,
    CrmFetcherMixin,
    AdmissionFetcherMixin,
    GeographicFetcherMixin,
    FunnelFetcherMixin,
    AdFetcherMixin,
    ChangeFetcherMixin,
    CTMFetcherMixin,
    SalesforceFetcherMixin,
    CrossAttributionFetcherMixin,
)


class EnhancedDataFetcher(
    CampaignFetcherMixin,
    KeywordFetcherMixin,
    CallFetcherMixin,
    SearchTermFetcherMixin,
    CrmFetcherMixin,
    AdmissionFetcherMixin,
    GeographicFetcherMixin,
    FunnelFetcherMixin,
    AdFetcherMixin,
    ChangeFetcherMixin,
    CTMFetcherMixin,
    SalesforceFetcherMixin,
    CrossAttributionFetcherMixin,
):
    """
    Fetches data from all database tables based on query requirements.

    Automatically determines which tables to query based on:
    - Metrics requested (ROAS, leads, calls, quality scores, etc.)
    - Query type (campaign, keyword, call analysis, etc.)

    Domain-specific fetch methods are provided by mixin classes:
    - CampaignFetcherMixin: campaign performance, google ads, day-of-week
    - KeywordFetcherMixin: keyword performance
    - CallFetcherMixin: call data, call attribution chain
    - SearchTermFetcherMixin: search terms, keyword/negative recommendations
    - CrmFetcherMixin: CRM data, insurance aggregation
    - AdmissionFetcherMixin: admission attribution
    - GeographicFetcherMixin: geographic performance
    - FunnelFetcherMixin: full funnel data
    - AdFetcherMixin: ad group and ads performance
    - ChangeFetcherMixin: change events, conversion actions
    """

    def __init__(
        self,
        db: Session,
        organization_id: Optional[str] = None,
        org_timezone: Optional[str] = None,
    ):
        """Initialize the data fetcher.

        ``org_timezone`` is the IANA name of the organization's configured
        timezone; mixin methods that filter TIMESTAMP columns use it to
        convert YYYY-MM-DD date strings into UTC datetime bounds.
        """
        self.db = db
        self.organization_id = organization_id
        self.org_timezone = org_timezone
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
        override_campaign_ids: Optional[List[int]] = None,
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

        Facility scoping (Epic 12 Phase 3.3): ``override_campaign_ids`` carries
        cross-account campaigns owned by the active facility (from
        ``FacilityResolver.get_facility_campaign_scope``). When BOTH
        ``customer_ids`` and ``override_campaign_ids`` are non-empty, the
        existing fetchers' AND-style WHERE clauses would produce an empty
        intersection. We split into two fetches (one for default accounts,
        one for override campaigns) and merge the results.
        """
        # Facility-aware split: shared-account case requires OR semantics.
        if customer_ids and override_campaign_ids:
            return await self._fetch_with_facility_or(
                customer_ids=customer_ids,
                override_campaign_ids=override_campaign_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                metrics_focus=metrics_focus,
                filters=filters,
                aggregation=aggregation,
                dimensions=dimensions,
                comparisons=comparisons,
                data_budget=data_budget,
            )
        # Facility-only override case: facility owns no whole accounts in this
        # org, only override campaigns. Treat the overrides as the campaign
        # filter — fetchers behave correctly with campaign_ids alone.
        if override_campaign_ids and not customer_ids:
            campaign_ids = list({*(campaign_ids or []), *override_campaign_ids})

        # Check cache first
        cache_key = make_cache_key(
            "google_comprehensive",
            campaign_ids=campaign_ids,
            customer_ids=customer_ids,
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            metrics_focus=tuple(metrics_focus) if metrics_focus else None,
        )
        cached = cache_get(cache_key)
        if cached is not None:
            logger.info("[Cache HIT] google_comprehensive — returning cached result")
            return cached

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

        # Fetch campaign catalog (not date-dependent)
        if 'campaign_catalog' in tables_needed:
            result['campaign_catalog'] = await self.fetch_campaign_catalog(
                customer_ids=customer_ids,
            )

        # Fetch from each table
        if 'campaign_performance' in tables_needed:
            result['campaign_performance'] = await self.fetch_campaign_performance(
                campaign_ids, start_date, end_date, customer_ids=customer_ids
            )

            # FALLBACK: If campaign_performance is empty, try ad_group_performance
            if not result['campaign_performance'] and campaign_ids:
                logger.warning(
                    f"campaign_performance returned no data for campaign_ids={campaign_ids}, "
                    f"falling back to ad_group_performance"
                )
                ag_limit = data_budget.get_row_limit('ad_group_performance')
                ag_result = await self.fetch_ad_group_performance(
                    campaign_ids, start_date, end_date, limit=ag_limit
                )
                if ag_result:
                    logger.info(f"✅ Fallback successful: retrieved {len(ag_result)} records from ad_group_performance")
                    result['ad_group_performance'] = ag_result

        if 'keyword_performance' in tables_needed:
            kw_limit = data_budget.get_row_limit('keyword_performance')
            kw_result = await self.fetch_keyword_performance(
                campaign_ids, start_date, end_date, limit=kw_limit
            )
            kw_result = kw_result or []
            # fetch_keyword_performance may return (results, total) legacy or
            # (results, total, rankings) new — handle both for robustness.
            kw_rankings: Dict = {}
            if isinstance(kw_result, tuple):
                if len(kw_result) == 3:
                    kw_data, kw_total, kw_rankings = kw_result
                elif len(kw_result) == 2:
                    kw_data, kw_total = kw_result
                else:
                    kw_data, kw_total = [], 0
            else:
                kw_data, kw_total = kw_result, len(kw_result)
            result['keyword_performance'] = kw_data
            if kw_rankings:
                result['keyword_performance_rankings'] = kw_rankings
            # Record now with true total so truncation message says "150 of 4,988" not "row limit reached"
            data_budget.record_actual('keyword_performance', len(kw_data), kw_total if kw_total > len(kw_data) else 0)

        if 'search_term_performance' in tables_needed:
            st_limit = data_budget.get_row_limit('search_term_performance')
            st_result = await self.fetch_search_term_performance(
                campaign_ids, start_date, end_date, limit=10000  # fetch full set for pre-aggregation
            )
            st_result = st_result or []
            st_rankings: Dict = {}
            if isinstance(st_result, tuple):
                if len(st_result) == 3:
                    raw_search_terms, st_true_total, st_rankings = st_result
                elif len(st_result) == 2:
                    raw_search_terms, st_true_total = st_result
                else:
                    raw_search_terms, st_true_total = [], 0
            else:
                raw_search_terms, st_true_total = st_result, len(st_result)
            aggregated, original_count, _ = pre_aggregate_search_terms(
                raw_search_terms, budget_rows=st_limit
            )
            result['search_term_performance'] = aggregated
            if st_rankings:
                result['search_term_performance_rankings'] = st_rankings
            # Use st_true_total (true DB unique count) rather than original_count (capped at 10k)
            data_budget.record_actual('search_term_performance', len(aggregated), st_true_total or original_count)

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
                campaign_ids, start_date, end_date, customer_ids=customer_ids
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

        if 'campaign_daily_breakdown' in tables_needed:
            daily_limit = data_budget.get_row_limit('campaign_daily_breakdown')
            result['campaign_daily_breakdown'] = await self.fetch_google_daily_breakdown(
                campaign_ids, start_date, end_date,
                customer_ids=customer_ids,
                limit=max(daily_limit, 200),  # floor at 200 rows so 14-day queries fit
            )

        # Salesforce data
        if 'salesforce_data' in tables_needed:
            result['salesforce_leads'] = await self.fetch_salesforce_leads(
                start_date, end_date
            )
            result['salesforce_opportunities'] = await self.fetch_salesforce_opportunities(
                start_date, end_date
            )
            result['salesforce_campaigns'] = await self.fetch_salesforce_campaigns(
                start_date, end_date
            )
            result['salesforce_pipeline'] = await self.fetch_salesforce_pipeline_summary()

        # CTM tracking data
        if 'ctm_data' in tables_needed:
            result['tracking_source_performance'] = await self.fetch_tracking_source_performance(
                start_date, end_date
            )
            result['tracking_number_performance'] = await self.fetch_tracking_number_performance(
                start_date, end_date
            )
            result['first_call_analysis'] = await self.fetch_first_call_analysis(
                start_date, end_date
            )

        # Cross-system attribution
        if 'cross_attribution' in tables_needed:
            result['google_ads_sf_attribution'] = await self.fetch_google_ads_to_salesforce_attribution(
                start_date, end_date
            )
            result['gclid_attribution_chain'] = await self.fetch_gclid_attribution_chain(
                start_date, end_date
            )
            result['full_funnel_attribution'] = await self.fetch_full_funnel_attribution(
                start_date, end_date
            )
            result['crm_sf_reconciliation'] = await self.fetch_crm_salesforce_reconciliation(
                start_date, end_date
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

        # Record actual data sizes for budget tracking.
        # search_term_performance and keyword_performance are already recorded above with
        # true total counts — skip them here so the generic loop doesn't overwrite with sentinel -1.
        _already_recorded = {'search_term_performance', 'keyword_performance'}
        for source_name, source_data in result.items():
            if source_name in ('summary', *_already_recorded):
                continue
            if isinstance(source_data, list):
                row_count = len(source_data)
                # If this source was explicitly budgeted and we hit the row limit exactly,
                # it's almost certainly truncated — flag it so Claude gets a scope warning.
                # Use sentinel -1 (exact total unknown) rather than row_count+1, which
                # would generate a misleading "Showing X of X+1" message.
                sb = data_budget.sources.get(source_name)
                if sb and row_count >= sb.row_limit:
                    data_budget.record_actual(source_name, row_count, -1)
                else:
                    data_budget.record_actual(source_name, row_count)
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

        # Store in cache
        cache_set(cache_key, result)

        return result

    async def _fetch_with_facility_or(
        self,
        *,
        customer_ids: List[int],
        override_campaign_ids: List[int],
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        metrics_focus: Optional[List[str]],
        filters: Optional[Dict],
        aggregation: str,
        dimensions: Optional[List[str]],
        comparisons: Optional[List[Dict]],
        data_budget: Optional[DataBudget],
    ) -> Dict[str, Any]:
        """Merge two scope-restricted fetches into the OR semantics required
        by Epic 12 Phase 3.3 shared-account scoping.

        Run A: customer_ids = default accounts (filter campaigns to user-
               supplied campaign_ids if any).
        Run B: campaign_ids = override campaigns (no customer filter).

        Per-table merge strategy:
          - List values are concatenated (de-duped by primary identity when
            we can detect one — campaign_id / keyword_id / ad_id /
            search_term).
          - Dict values from Run A take precedence; missing keys from Run B
            are added in.
          - The 'summary' block is recomputed from the merged result so the
            org-rollup numbers reflect the union, not run A.
        """
        # Run A: default-account scope
        run_a = await self._fetch_single_scope(
            campaign_ids=campaign_ids,
            customer_ids=customer_ids,
            override_campaign_ids=None,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=metrics_focus,
            filters=filters,
            aggregation=aggregation,
            dimensions=dimensions,
            comparisons=comparisons,
            data_budget=data_budget,
        )
        # Run B: override-campaigns-only scope
        run_b = await self._fetch_single_scope(
            campaign_ids=override_campaign_ids,
            customer_ids=None,
            override_campaign_ids=None,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=metrics_focus,
            filters=filters,
            aggregation=aggregation,
            dimensions=dimensions,
            comparisons=comparisons,
            data_budget=data_budget,
        )
        # Merge run_b into run_a (run_a wins on key collisions for dicts).
        merged = self._merge_facility_runs(run_a, run_b)
        # Recompute the summary so it reflects the merged dataset.
        merged['summary'] = self._calculate_comprehensive_summary(merged)
        return merged

    async def _fetch_single_scope(
        self,
        *,
        campaign_ids: Optional[List[int]],
        customer_ids: Optional[List[int]],
        override_campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        metrics_focus: Optional[List[str]],
        filters: Optional[Dict],
        aggregation: str,
        dimensions: Optional[List[str]],
        comparisons: Optional[List[Dict]],
        data_budget: Optional[DataBudget],
    ) -> Dict[str, Any]:
        """Thin internal alias for fetch_comprehensive_data that avoids the
        recursive split logic. Used only by ``_fetch_with_facility_or``.
        """
        return await self.fetch_comprehensive_data(
            campaign_ids=campaign_ids,
            customer_ids=customer_ids,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=metrics_focus,
            filters=filters,
            aggregation=aggregation,
            dimensions=dimensions,
            comparisons=comparisons,
            data_budget=data_budget,
            override_campaign_ids=override_campaign_ids,
        )

    @staticmethod
    def _merge_facility_runs(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
        """Combine two scope-restricted ``fetch_comprehensive_data`` outputs.

        Lists are concatenated with best-effort de-duplication by a tuple of
        common identity fields. Dicts are shallow-merged with ``a`` winning.
        Scalars from ``a`` win; ``b``'s scalars only fill missing keys.
        """
        identity_fields = (
            "campaign_id", "ad_group_id", "ad_id", "keyword_id",
            "search_term", "customer_id", "id",
        )

        def _row_key(row):
            if not isinstance(row, dict):
                return id(row)
            return tuple(row.get(f) for f in identity_fields)

        merged: Dict[str, Any] = {}
        keys = set(a.keys()) | set(b.keys())
        for k in keys:
            va = a.get(k)
            vb = b.get(k)
            if va is None:
                merged[k] = vb
                continue
            if vb is None:
                merged[k] = va
                continue
            if isinstance(va, list) and isinstance(vb, list):
                seen = set()
                out = []
                for row in [*va, *vb]:
                    rk = _row_key(row)
                    if rk in seen:
                        continue
                    seen.add(rk)
                    out.append(row)
                merged[k] = out
            elif isinstance(va, dict) and isinstance(vb, dict):
                combined = dict(vb)
                combined.update(va)
                merged[k] = combined
            else:
                merged[k] = va  # Run A wins on scalar conflicts.
        return merged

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
            # Default: query all active tables.
            # campaign_performance is the authoritative source for spend/performance metrics.
            # ad_group_performance is queried on-demand for ad-group drill-downs.
            return ['campaign_performance', 'keyword_performance', 'call_data', 'crm_data']

        tables = set()

        # Map metrics to tables.
        # campaign_performance is the authoritative source for all spend/performance metrics:
        #   - Uses cost_micros (exact)
        #   - Has campaign_status, budget_amount, bid_strategy_type, impression_share
        # ad_group_performance is used for ad-group drill-downs (also uses cost_micros).
        # The fallback in fetch_comprehensive_data handles the rare case where
        # campaign_performance returns empty for a specific campaign_id filter.
        metric_table_map = {
            'performance': ['campaign_performance', 'call_data', 'crm_data'],
            'conversions': ['campaign_performance', 'conversion_actions', 'crm_data'],
            'cost': ['campaign_performance'],
            'budget': ['campaign_performance'],
            'roas': ['campaign_performance'],
            'clicks': ['campaign_performance', 'keyword_performance'],
            'impressions': ['campaign_performance'],
            'impression_share': ['campaign_performance'],
            'ctr': ['campaign_performance'],
            'quality': ['keyword_performance'],
            'keywords': ['keyword_performance'],
            'search_terms': ['search_term_performance'],
            'negative_keywords': ['search_term_performance'],  # Negative keyword analysis needs search terms
            'keyword_recommendations': ['search_term_performance'],  # Finding new keywords from search terms
            'ad_groups': ['ad_group_performance'],  # Ad group drill-down — uses cost_micros (exact)
            'ad_copy': ['ads_performance'],
            'ads': ['ads_performance'],
            'calls': ['call_data'],
            'leads': ['crm_data'],
            'admissions': ['crm_data', 'admit_attribution'],
            'changes': ['change_events'],
            'admit': ['admit_attribution', 'crm_data'],
            'admits': ['admit_attribution', 'crm_data'],
            'admission': ['admit_attribution', 'crm_data'],
            'admission_rate': ['admit_attribution', 'crm_data'],
            'cost_per_admit': ['admit_attribution', 'crm_data'],
            'cpa': ['campaign_performance', 'admit_attribution', 'crm_data'],
            'funnel': ['admit_attribution', 'crm_data', 'call_data'],
            'pipeline': ['admit_attribution', 'crm_data', 'call_data'],
            'spend_to_admit': ['admit_attribution', 'crm_data', 'call_data'],
            'roi': ['admit_attribution', 'crm_data', 'campaign_performance'],
            'attribution': ['admit_attribution', 'crm_data', 'call_data'],
            'insurance': ['crm_data', 'conversion_actions'],
            'coverage': ['crm_data', 'conversion_actions'],
            'eligibility': ['crm_data', 'conversion_actions'],
            'deductible': ['crm_data', 'conversion_actions'],
            'vob': ['crm_data', 'conversion_actions'],
            'verification': ['crm_data', 'conversion_actions'],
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
            # Salesforce
            'salesforce': ['salesforce_data'],
            'salesforce_leads': ['salesforce_data'],
            'salesforce_pipeline': ['salesforce_data'],
            'salesforce_campaigns': ['salesforce_data'],
            'sf_status': ['salesforce_data'],
            'sf_leads': ['salesforce_data'],
            'sf_campaigns': ['salesforce_data'],
            'opportunities': ['salesforce_data'],
            'win_rate': ['salesforce_data'],
            'revenue': ['salesforce_data', 'campaign_performance'],
            'forecast': ['salesforce_data'],
            'deals': ['salesforce_data'],
            # CTM tracking
            'tracking_sources': ['ctm_data'],
            'tracking_numbers': ['ctm_data'],
            'call_sources': ['ctm_data'],
            # Cross-attribution
            'cross_attribution': ['cross_attribution', 'salesforce_data', 'call_data', 'crm_data'],
            'full_funnel': ['cross_attribution', 'salesforce_data', 'call_data', 'crm_data', 'campaign_performance'],
            'gclid_chain': ['cross_attribution', 'call_data', 'crm_data'],
            'ad_to_revenue': ['cross_attribution', 'salesforce_data', 'campaign_performance'],
            # Campaign catalog (all campaigns regardless of activity)
            'campaign_catalog': ['campaign_catalog'],
            # Per-day campaign breakdown (one row per date per campaign)
            'daily_breakdown': ['campaign_daily_breakdown'],
            'daily_trends': ['campaign_daily_breakdown'],
            'daily': ['campaign_daily_breakdown'],
        }

        for metric in metrics_focus:
            if metric in metric_table_map:
                tables.update(metric_table_map[metric])

        # Narrow-focus intents that don't need base tables
        narrow_intents = {
            'search_terms', 'negative_keywords', 'keyword_recommendations',
            'changes', 'insurance', 'coverage', 'eligibility', 'deductible',
            'vob', 'verification',
            # Salesforce-only queries don't need Google Ads base tables
            'salesforce', 'salesforce_leads', 'salesforce_pipeline',
            'salesforce_campaigns', 'sf_status', 'sf_leads', 'sf_campaigns',
            'opportunities', 'win_rate', 'forecast', 'deals',
            # CTM-only queries
            'tracking_sources', 'tracking_numbers', 'call_sources',
            # Campaign catalog is metadata-only, no performance tables needed
            'campaign_catalog',
            # Daily breakdown is its own self-contained table (not narrow by default,
            # but don't force base tables when daily_breakdown is the ONLY focus)
            'daily_breakdown', 'daily_trends', 'daily',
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

    def _calculate_comprehensive_summary(self, data: Dict) -> Dict:
        """Calculate summary metrics across all tables."""
        summary = {}

        # Campaign metrics (from campaign_performance OR ad_group_performance fallback)
        campaigns = None
        if 'campaign_performance' in data and data['campaign_performance']:
            campaigns = data['campaign_performance']
        elif 'ad_group_performance' in data and data['ad_group_performance']:
            campaigns = data['ad_group_performance']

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

        # Google Ads "lead" count — sum of conversion_actions whose category is
        # considered a lead action (configurable via GOOGLE_ADS_LEAD_ACTION_CATEGORIES).
        # Fixes PR #183 §3.1: prior cross-platform CPL treated Google leads as
        # PHONE_CALL_LEAD only, excluding SUBMIT_LEAD_FORM.
        conv_actions = data.get('conversion_actions')
        if conv_actions:
            try:
                from app.core.config import settings as _settings
                allowed = set(_settings.google_ads_lead_action_categories)
            except Exception:
                allowed = {"PHONE_CALL_LEAD", "SUBMIT_LEAD_FORM"}

            # conv_actions from change_fetcher is a dict with 'daily_rows'
            rows = []
            if isinstance(conv_actions, dict):
                rows = conv_actions.get('daily_rows') or []
            elif isinstance(conv_actions, list):
                rows = conv_actions

            total_leads = 0.0
            lead_breakdown: Dict[str, float] = {}
            for r in rows:
                cat = (r.get('conversion_action_category') or '').upper()
                if cat in allowed:
                    val = float(r.get('all_conversions') or 0)
                    total_leads += val
                    lead_breakdown[cat] = lead_breakdown.get(cat, 0.0) + val

            if rows:
                summary['total_leads'] = round(total_leads, 2)
                summary['lead_action_categories'] = sorted(allowed)
                summary['leads_by_category'] = {
                    k: round(v, 2) for k, v in lead_breakdown.items()
                }
                if summary.get('total_cost', 0) > 0 and total_leads > 0:
                    summary['overall_cpl'] = round(summary['total_cost'] / total_leads, 2)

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
            quality_scores = [k['quality_score'] for k in keywords if k.get('quality_score')]
            if quality_scores:
                summary['avg_quality_score'] = round(sum(quality_scores) / len(quality_scores), 1)

        # Salesforce metrics
        if 'salesforce_leads' in data and data['salesforce_leads']:
            summary['sf_total_leads'] = data['salesforce_leads'].get('total', 0)
        if 'salesforce_opportunities' in data and data['salesforce_opportunities']:
            summary['sf_pipeline_value'] = data['salesforce_opportunities'].get('total_pipeline_value', 0)
            summary['sf_win_rate'] = data['salesforce_opportunities'].get('win_rate', 0)
        if 'salesforce_pipeline' in data and data['salesforce_pipeline']:
            summary['sf_forecast'] = data['salesforce_pipeline'].get('weighted_forecast', 0)

        return summary
