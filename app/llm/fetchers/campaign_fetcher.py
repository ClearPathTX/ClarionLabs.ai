"""
Campaign performance data fetcher mixin.

Handles: fetch_campaign_performance, fetch_google_ads_data,
fetch_day_of_week_performance, _aggregate_by_campaign.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from collections import defaultdict
from sqlalchemy import func, extract
from loguru import logger

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    GoogleAdsData,
)
from app.llm.fetchers._outlier_thresholds import (
    CPA_OUTLIER_THRESHOLD as _CPA_OUTLIER_THRESHOLD,
    CTR_MAX_VALID as _CTR_MAX_VALID,
)


class CampaignFetcherMixin:
    """Mixin providing campaign performance data fetching methods."""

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

                # Outlier detection — flag but retain so Claude can explicitly acknowledge bad data
                ctr_is_outlier = ctr > _CTR_MAX_VALID
                cpa_is_outlier = cpa > _CPA_OUTLIER_THRESHOLD

                if ctr_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] Impossible CTR for '{r.campaign_name}': {ctr:.2f}% "
                        f"(clicks={total_clicks}, impressions={total_impressions}). Capping at 100%."
                    )
                    ctr = 100.0
                if cpa_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] CPA outlier for '{r.campaign_name}': ${cpa:,.2f} "
                        f"(cost=${total_cost:,.2f}, conversions={total_conversions:.1f}). Flagging."
                    )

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
                    'cpa_is_outlier': cpa_is_outlier,
                    'ctr_is_outlier': ctr_is_outlier,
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

                    cpa_is_outlier = cpa > _CPA_OUTLIER_THRESHOLD
                    ctr_is_outlier = ctr > _CTR_MAX_VALID
                    if ctr_is_outlier:
                        logger.warning(
                            f"[DATA QUALITY] Impossible CTR for ad group '{ag['ad_group_name']}': {ctr:.2f}%. Capping at 100%."
                        )
                        ctr = 100.0
                    if cpa_is_outlier:
                        logger.warning(
                            f"[DATA QUALITY] CPA outlier for ad group '{ag['ad_group_name']}': ${cpa:,.2f}. Flagging."
                        )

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
                        'cpa_is_outlier': cpa_is_outlier,
                        'ctr_is_outlier': ctr_is_outlier,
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

                # Do NOT use stored click_through_rate — it's a per-row value and the last
                # row's stored CTR would overwrite the aggregated result. CTR is computed
                # from aggregated clicks/impressions after the loop instead.
                if row.conversions_from_interactions_rate:
                    campaigns_dict[cid]['conversion_rate'] = float(row.conversions_from_interactions_rate)
                if row.return_on_ad_spend:
                    campaigns_dict[cid]['roas'] = float(row.return_on_ad_spend)
                if row.engagement_rate:
                    campaigns_dict[cid]['engagement_rate'] = float(row.engagement_rate)
                if row.search_impression_share:
                    campaigns_dict[cid]['search_impression_share'] = float(row.search_impression_share)

            # Compute CTR from aggregated clicks/impressions — never from stored per-row CTR.
            # ctr_is_outlier MUST be evaluated before capping so we don't lose the signal.
            for cid, camp in campaigns_dict.items():
                imp = camp['impressions']
                clk = camp['clicks']
                ctr = (clk / imp * 100) if imp > 0 else 0.0
                ctr_is_outlier = ctr > _CTR_MAX_VALID  # capture before capping
                if ctr_is_outlier:
                    logger.warning(
                        f"[DATA QUALITY] Impossible CTR for campaign {cid}: {ctr:.2f}% "
                        f"(clicks={clk}, impressions={imp}). Capping at 100%."
                    )
                    ctr = 100.0
                camp['ctr'] = round(ctr, 2)
                camp['ctr_is_outlier'] = ctr_is_outlier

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

            # Flag CPA outliers now that costs are populated.
            # ctr_is_outlier was already set in the CTR loop above — do not re-derive here.
            for cid, camp in campaigns_dict.items():
                cost = camp['cost']
                conv = camp['conversions']
                cpa = (cost / conv) if conv > 0 else 0.0
                camp['cpa'] = round(cpa, 2)
                camp['cpa_is_outlier'] = cpa > _CPA_OUTLIER_THRESHOLD
                if camp['cpa_is_outlier']:
                    logger.warning(
                        f"[DATA QUALITY] CPA outlier for campaign {cid}: ${cpa:,.2f} "
                        f"(cost=${cost:,.2f}, conversions={conv:.1f}). Flagging."
                    )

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
