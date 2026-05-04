"""
Campaign performance data fetcher mixin.

Handles: fetch_campaign_performance, fetch_day_of_week_performance, _aggregate_by_campaign.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from collections import defaultdict
from sqlalchemy import func, extract
from loguru import logger

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    GoogleAdsCampaign,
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

            # Step 1: Filter by organization_id + customer/campaign IDs.
            #
            # Data is org-scoped via the retag task which copies sentinel data
            # into each SaaS org with unique constraints. Filtering by
            # organization_id is the correct isolation boundary.
            base_q = self.db.query(CampaignPerformance).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date,
            )

            # Always filter by org_id for tenant isolation
            if getattr(self, 'organization_id', None):
                base_q = base_q.filter(
                    CampaignPerformance.organization_id == self.organization_id
                )

            if customer_ids:
                base_q = base_q.filter(CampaignPerformance.customer_id.in_(customer_ids))
                logger.info(f"  ✅ Applied customer_id filter: {customer_ids}")
            if campaign_ids:
                base_q = base_q.filter(CampaignPerformance.campaign_id.in_(campaign_ids))

            deduped = base_q.subquery()

            # Step 2: Aggregate the deduplicated rows to one row per campaign.
            query = self.db.query(
                deduped.c.customer_id,
                deduped.c.campaign_id,
                deduped.c.campaign_name,
                func.max(deduped.c.campaign_status).label('campaign_status'),
                func.max(deduped.c.campaign_type).label('campaign_type'),
                func.max(deduped.c.campaign_budget_amount).label('budget_amount'),
                func.max(deduped.c.campaign_budget_type).label('budget_type'),
                func.max(deduped.c.bidding_strategy_type).label('bid_strategy_type'),
                func.sum(deduped.c.impressions).label('total_impressions'),
                func.sum(deduped.c.clicks).label('total_clicks'),
                func.sum(deduped.c.cost_micros).label('total_cost_micros'),
                func.sum(deduped.c.conversions).label('total_conversions'),
                func.sum(deduped.c.conversion_value).label('total_conversion_value'),
                func.avg(deduped.c.search_impression_share).label('avg_search_impression_share'),
                func.avg(deduped.c.search_top_impression_share).label('avg_search_top_impression_share'),
                func.avg(deduped.c.search_absolute_top_impression_share).label('avg_search_absolute_top_impression_share'),
                func.avg(deduped.c.top_impression_percentage).label('avg_top_impression_percentage'),
                func.avg(deduped.c.absolute_top_impression_percentage).label('avg_absolute_top_impression_percentage'),
                func.avg(deduped.c.optimization_score).label('avg_optimization_score'),
                func.sum(deduped.c.interactions).label('total_interactions'),
                func.avg(deduped.c.value_per_conversion).label('avg_value_per_conversion'),
            ).group_by(
                deduped.c.customer_id,
                deduped.c.campaign_id,
                deduped.c.campaign_name,
            ).order_by(func.sum(deduped.c.cost_micros).desc()).limit(limit)

            results = query.all()

            logger.info(f"  ✅ Retrieved {len(results)} unique campaigns (aggregated)")

            # Build catalog status map from google_ads_campaigns for accurate
            # current status (campaign_performance stores a snapshot at sync time
            # which may be stale — e.g. still says ENABLED after a campaign is paused).
            catalog_status = {}
            if getattr(self, 'organization_id', None):
                catalog_q = self.db.query(
                    GoogleAdsCampaign.campaign_id,
                    GoogleAdsCampaign.campaign_status,
                ).filter(
                    GoogleAdsCampaign.organization_id == self.organization_id,
                )
                if customer_ids:
                    catalog_q = catalog_q.filter(
                        GoogleAdsCampaign.customer_id.in_(customer_ids)
                    )
                for row in catalog_q.all():
                    catalog_status[row.campaign_id] = row.campaign_status
                logger.info(f"  Loaded {len(catalog_status)} catalog statuses")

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

                # Prefer catalog status (current) over performance-row status (stale snapshot)
                status = catalog_status.get(r.campaign_id, r.campaign_status)

                campaigns.append({
                    'customer_id': r.customer_id,
                    'campaign_id': r.campaign_id,
                    'campaign_name': r.campaign_name,
                    'campaign_status': status,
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
                    'search_top_impression_share': float(r.avg_search_top_impression_share) if r.avg_search_top_impression_share else 0,
                    'search_absolute_top_impression_share': float(r.avg_search_absolute_top_impression_share) if r.avg_search_absolute_top_impression_share else 0,
                    'top_impression_percentage': float(r.avg_top_impression_percentage) if r.avg_top_impression_percentage else 0,
                    'absolute_top_impression_percentage': float(r.avg_absolute_top_impression_percentage) if r.avg_absolute_top_impression_percentage else 0,
                    'interactions': int(r.total_interactions) if r.total_interactions else 0,
                    'value_per_conversion': round(float(r.avg_value_per_conversion), 2) if r.avg_value_per_conversion else 0,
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

            if getattr(self, 'organization_id', None):
                query = query.filter(CampaignPerformance.organization_id == self.organization_id)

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

    async def fetch_campaign_catalog(
        self,
        customer_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """
        Fetch the campaign catalog from google_ads_campaigns table.

        Returns one row per campaign with current metadata (status, budget,
        bidding strategy, channel type, serving status). This is NOT date-
        segmented — it reflects the latest state of every campaign in the
        account regardless of whether the campaign had any recent activity.

        Use this to answer "what campaigns exist?" or to enrich performance
        data with always-current metadata.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING CAMPAIGN CATALOG (google_ads_campaigns)")
            logger.info(f"  Customer IDs: {customer_ids}")

            query = self.db.query(GoogleAdsCampaign)

            # Tenant isolation
            if getattr(self, 'organization_id', None):
                query = query.filter(
                    GoogleAdsCampaign.organization_id == self.organization_id
                )

            if customer_ids:
                query = query.filter(GoogleAdsCampaign.customer_id.in_(customer_ids))
                logger.info(f"  Applied customer_id filter: {customer_ids}")

            query = query.order_by(GoogleAdsCampaign.campaign_name)
            results = query.all()

            logger.info(f"  Retrieved {len(results)} campaigns from catalog")
            logger.info("=" * 80)

            campaigns = []
            for r in results:
                budget_dollars = (
                    float(r.campaign_budget_amount_micros) / 1_000_000
                    if r.campaign_budget_amount_micros
                    else 0
                )
                campaigns.append({
                    'customer_id': r.customer_id,
                    'campaign_id': r.campaign_id,
                    'campaign_name': r.campaign_name,
                    'campaign_status': r.campaign_status,
                    'serving_status': r.serving_status,
                    'advertising_channel_type': r.advertising_channel_type,
                    'bidding_strategy_type': r.bidding_strategy_type,
                    'daily_budget': budget_dollars,
                    'budget_type': r.campaign_budget_type,
                    'start_date': r.start_date,
                    'end_date': r.end_date,
                    'target_roas': r.target_roas,
                    'optimization_score': r.optimization_score,
                    'last_synced': (
                        r.updated_at.isoformat() if r.updated_at else None
                    ),
                })

            # Log summary
            enabled = sum(
                1 for c in campaigns if c['campaign_status'] == 'ENABLED'
            )
            paused = sum(
                1 for c in campaigns if c['campaign_status'] == 'PAUSED'
            )
            removed = sum(
                1 for c in campaigns if c['campaign_status'] == 'REMOVED'
            )
            logger.info(
                f"  Campaign catalog: {enabled} ENABLED, "
                f"{paused} PAUSED, {removed} REMOVED"
            )

            return campaigns

        except Exception as e:
            logger.error(f"Error fetching campaign catalog: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_google_daily_breakdown(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
        limit: int = 2000,
    ) -> List[Dict]:
        """
        Fetch per-day Google Ads campaign performance.

        Groups `campaign_performance` rows by (date, campaign_id) and returns
        one row per day per campaign with spend, clicks, conversions, and
        impressions. Mirrors the Meta _fetch_daily_trends pattern but keeps
        campaign-level granularity so "daily performance" questions can
        surface per-campaign daily rows rather than an account-level aggregate.
        """
        try:
            logger.info("=" * 80)
            logger.info("FETCHING GOOGLE ADS DAILY BREAKDOWN")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(
                CampaignPerformance.date,
                CampaignPerformance.customer_id,
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
                func.sum(CampaignPerformance.impressions).label("impressions"),
                func.sum(CampaignPerformance.clicks).label("clicks"),
                func.sum(CampaignPerformance.cost_micros).label("cost_micros"),
                func.sum(CampaignPerformance.conversions).label("conversions"),
                func.sum(CampaignPerformance.conversion_value).label("conversion_value"),
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date,
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(
                    CampaignPerformance.organization_id == self.organization_id
                )

            if customer_ids:
                query = query.filter(
                    CampaignPerformance.customer_id.in_(customer_ids)
                )
            if campaign_ids:
                query = query.filter(
                    CampaignPerformance.campaign_id.in_(campaign_ids)
                )

            query = query.group_by(
                CampaignPerformance.date,
                CampaignPerformance.customer_id,
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
            ).order_by(
                CampaignPerformance.date.asc(),
                func.sum(CampaignPerformance.cost_micros).desc(),
            ).limit(limit)

            rows = query.all()

            results: List[Dict] = []
            for r in rows:
                clicks = int(r.clicks or 0)
                impressions = int(r.impressions or 0)
                cost = float(r.cost_micros) / 1_000_000 if r.cost_micros else 0.0
                conversions = float(r.conversions or 0)
                conv_value = float(r.conversion_value or 0)

                ctr = (clicks / impressions * 100) if impressions > 0 else 0.0
                cpc = (cost / clicks) if clicks > 0 else 0.0
                cpa = (cost / conversions) if conversions > 0 else 0.0
                conv_rate = (conversions / clicks * 100) if clicks > 0 else 0.0

                results.append({
                    "date": r.date.isoformat() if r.date else None,
                    "customer_id": r.customer_id,
                    "campaign_id": r.campaign_id,
                    "campaign_name": r.campaign_name,
                    "impressions": impressions,
                    "clicks": clicks,
                    "cost": round(cost, 2),
                    "conversions": round(conversions, 2),
                    "conversion_value": round(conv_value, 2),
                    "ctr": round(ctr, 2),
                    "cpc": round(cpc, 2),
                    "cpa": round(cpa, 2),
                    "conversion_rate": round(conv_rate, 3),
                })

            logger.info(f"  Retrieved {len(results)} daily rows")
            logger.info("=" * 80)

            return results

        except Exception as e:
            logger.error(f"Error fetching Google daily breakdown: {str(e)}")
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
