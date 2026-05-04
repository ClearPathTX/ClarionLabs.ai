"""
Meta campaign & ad-set performance data fetcher mixin.

Handles: _fetch_campaign_performance, _get_campaign_leads,
_batch_fetch_leads_by_campaign, _fetch_adset_performance,
_fetch_daily_trends, _fetch_account_summary,
search_campaign_by_name, search_adset_by_name.
"""

from datetime import datetime
from typing import Dict, List, Optional, Any
from sqlalchemy import func, and_, desc
from loguru import logger

from app.models.sqlalchemy_models import (
    OrganizationMetaAdsAccount,
    MetaAdsCampaign,
    MetaAdsAdSet,
    MetaAdsAd,
    MetaAdsInsightsDaily,
)


class MetaCampaignFetcherMixin:
    """
    Mixin that provides campaign-level, ad-set-level, daily-trend,
    and account-summary fetching for Meta Ads data.

    Expects the consuming class to set ``self.db`` (a SQLAlchemy Session)
    and to provide ``self._extract_leads_from_actions`` and
    ``self._summarize_targeting`` methods.
    """

    def _fetch_account_summary(
        self,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Fetch account-level summary."""
        try:
            query = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.is_active == True
            )
            if getattr(self, 'organization_id', None):
                query = query.filter(OrganizationMetaAdsAccount.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(OrganizationMetaAdsAccount.account_id.in_(account_ids))

            accounts = query.all()

            return [
                {
                    "account_id": acc.account_id,
                    "name": acc.account_name,
                    "currency": None,
                    "timezone": None,
                    "status": "active" if acc.is_active else "inactive"
                }
                for acc in accounts
            ]
        except Exception as e:
            logger.error(f"Error fetching account summary: {e}")
            return []

    def _batch_fetch_leads_by_campaign(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all campaigns in ONE query (fixes N+1 problem).
        Performance: O(N) queries → O(1) query
        """
        try:
            query = self.db.query(
                MetaAdsAd.campaign_id,
                MetaAdsInsightsDaily.actions
            ).join(
                MetaAdsInsightsDaily, and_(
                    MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
                    MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            campaign_leads: Dict[str, int] = {}
            for row in query.all():
                leads = self._extract_leads_from_actions(row.actions)
                campaign_leads[row.campaign_id] = campaign_leads.get(row.campaign_id, 0) + leads
            return campaign_leads
        except Exception as e:
            logger.error(f"Error batch fetching campaign leads: {e}")
            return {}

    def _batch_fetch_leads_by_adset(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all ad sets in ONE query (fixes N+1 problem).

        Mirrors ``_batch_fetch_leads_by_campaign`` but groups by
        ``MetaAdsAd.adset_id`` so ad-set-level performance can surface
        leads and cost-per-lead. See ClickUp 86e0va88c.

        Performance: O(N) queries → O(1) query.
        """
        try:
            query = self.db.query(
                MetaAdsAd.adset_id,
                MetaAdsInsightsDaily.actions
            ).join(
                MetaAdsInsightsDaily, and_(
                    MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
                    MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            adset_leads: Dict[str, int] = {}
            for row in query.all():
                if not row.adset_id:
                    continue
                leads = self._extract_leads_from_actions(row.actions)
                adset_leads[row.adset_id] = adset_leads.get(row.adset_id, 0) + leads
            return adset_leads
        except Exception as e:
            logger.error(f"Error batch fetching ad-set leads: {e}")
            return {}

    def _fetch_campaign_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch campaign-level performance metrics."""
        try:
            # OPTIMIZATION: Batch fetch all leads in ONE query (fixes N+1)
            campaign_leads_map = self._batch_fetch_leads_by_campaign(
                account_ids, campaign_ids, start_date, end_date
            )

            # Join campaigns with daily insights
            # NOTE: org_id filter must be on ALL joined tables to prevent
            # cross-org cartesian products (campaign_id/ad_id are shared across orgs).
            org_id = getattr(self, 'organization_id', None)

            query = self.db.query(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("avg_frequency")
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id,
                    MetaAdsAd.organization_id == MetaAdsCampaign.organization_id,
                )
            ).join(
                MetaAdsInsightsDaily, and_(
                    MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
                    MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget
            ).order_by(desc(func.sum(MetaAdsInsightsDaily.spend)))

            if org_id:
                query = query.filter(MetaAdsCampaign.organization_id == org_id)
            if account_ids:
                query = query.filter(MetaAdsCampaign.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsCampaign.campaign_id.in_(campaign_ids))

            rows = query.all()

            campaigns = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)
                reach = int(row.reach or 0)

                # Use pre-fetched leads map (O(1) lookup instead of N+1 queries)
                leads = campaign_leads_map.get(row.campaign_id, 0)

                campaigns.append({
                    "campaign_id": row.campaign_id,
                    "name": row.name,
                    "objective": row.objective,
                    "status": row.status,
                    "daily_budget": float(row.daily_budget) if row.daily_budget else None,
                    "lifetime_budget": float(row.lifetime_budget) if row.lifetime_budget else None,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "reach": reach,
                    "frequency": round(float(row.avg_frequency or 0), 2),
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0,
                    "cpm": round(spend / impressions * 1000, 2) if impressions > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None
                })

            return campaigns
        except Exception as e:
            logger.error(f"Error fetching campaign performance: {e}")
            return []

    def _get_campaign_leads(
        self,
        campaign_id: str,
        start_date: datetime,
        end_date: datetime
    ) -> int:
        """Get lead count for a campaign from actions JSONB."""
        try:
            # Query insights and sum leads from actions field
            insights = self.db.query(MetaAdsInsightsDaily).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsAd.campaign_id == campaign_id,
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).all()

            total_leads = 0
            for insight in insights:
                total_leads += self._extract_leads_from_actions(insight.actions)

            return total_leads
        except Exception as e:
            logger.error(f"Error getting campaign leads: {e}")
            return 0

    def _fetch_adset_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        limit: int = 500,
    ) -> List[Dict]:
        """Fetch ad set level performance with targeting info."""
        try:
            # OPTIMIZATION: Batch fetch ad-set leads in ONE query (mirrors
            # campaign-level batching). ClickUp 86e0va88c — without this,
            # leads/CPL were missing from ad-set output.
            adset_leads_map = self._batch_fetch_leads_by_adset(
                account_ids, campaign_ids, start_date, end_date
            )

            query = self.db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.status,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach")
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.adset_id == MetaAdsAdSet.adset_id,
                    MetaAdsAd.organization_id == MetaAdsAdSet.organization_id,
                )
            ).join(
                MetaAdsInsightsDaily, and_(
                    MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
                    MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.status
            )

            # Apply filters before order_by and limit
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAdSet.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAdSet.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAdSet.campaign_id.in_(campaign_ids))

            # Now apply order and limit
            query = query.order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            rows = query.all()

            ad_sets = []
            for row in rows:
                targeting_summary = self._summarize_targeting(row.targeting)
                spend = float(row.spend or 0)
                leads = adset_leads_map.get(row.adset_id, 0)

                ad_sets.append({
                    "adset_id": row.adset_id,
                    "name": row.name,
                    "campaign_id": row.campaign_id,
                    "optimization_goal": row.optimization_goal,
                    "billing_event": row.billing_event,
                    "status": row.status,
                    "targeting_summary": targeting_summary,
                    "spend": round(spend, 2),
                    "impressions": int(row.impressions or 0),
                    "clicks": int(row.clicks or 0),
                    "reach": int(row.reach or 0),
                    "leads": leads,
                    "cpl": round(spend / leads, 2) if leads > 0 else None,
                })

            return ad_sets
        except Exception as e:
            logger.error(f"Error fetching ad set performance: {e}")
            return []

    def _fetch_daily_trends(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch daily aggregated metrics for trend analysis."""
        try:
            query = self.db.query(
                MetaAdsInsightsDaily.date,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("frequency")
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id,
                    MetaAdsAd.organization_id == MetaAdsInsightsDaily.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(MetaAdsInsightsDaily.date).order_by(MetaAdsInsightsDaily.date)

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsInsightsDaily.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            rows = query.all()

            return [
                {
                    "date": row.date.isoformat() if row.date else None,
                    "spend": round(float(row.spend or 0), 2),
                    "impressions": int(row.impressions or 0),
                    "clicks": int(row.clicks or 0),
                    "reach": int(row.reach or 0),
                    "frequency": round(float(row.frequency or 0), 2)
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error fetching daily trends: {e}")
            return []

    def search_campaign_by_name(
        self,
        campaign_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for campaigns by name across accounts.

        Args:
            campaign_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with campaign info and account details
        """
        try:
            query = self.db.query(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.account_id,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                OrganizationMetaAdsAccount.account_name.label("account_name")
            ).outerjoin(
                OrganizationMetaAdsAccount, OrganizationMetaAdsAccount.account_id == MetaAdsCampaign.account_id
            ).filter(
                MetaAdsCampaign.name.ilike(f"%{campaign_name}%")
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsCampaign.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsCampaign.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "campaign_id": row.campaign_id,
                    "campaign_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "objective": row.objective,
                    "status": row.status
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching campaigns by name: {e}")
            return []

    def search_adset_by_name(
        self,
        adset_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for ad sets by name across accounts.

        Args:
            adset_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with ad set info and account details
        """
        try:
            query = self.db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.account_id,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.status,
                OrganizationMetaAdsAccount.account_name.label("account_name")
            ).outerjoin(
                OrganizationMetaAdsAccount, OrganizationMetaAdsAccount.account_id == MetaAdsAdSet.account_id
            ).filter(
                MetaAdsAdSet.name.ilike(f"%{adset_name}%")
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAdSet.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAdSet.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "adset_id": row.adset_id,
                    "adset_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "campaign_id": row.campaign_id,
                    "status": row.status
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching ad sets by name: {e}")
            return []
