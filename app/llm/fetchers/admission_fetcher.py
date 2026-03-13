"""
Admission Fetcher Mixin.

Provides methods for fetching admit attribution data across Google Ads
campaigns, keywords, and search terms.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from sqlalchemy import func, Integer
from loguru import logger

from app.models.sqlalchemy_models import (
    CRMEnhancement,
    CampaignPerformance,
)


class AdmissionFetcherMixin:
    """Mixin providing admission attribution methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_admit_attribution_google(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
    ) -> Dict:
        """
        Cost-per-admit attribution for Google Ads.

        Joins crm_enhancement (admits) -> campaign_performance (spend) on campaign_id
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

            if getattr(self, 'organization_id', None):
                crm_query = crm_query.filter(CRMEnhancement.organization_id == self.organization_id)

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

            if getattr(self, 'organization_id', None):
                spend_query = spend_query.filter(CampaignPerformance.organization_id == self.organization_id)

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
                spend_dollars = float(spend_row[1]) / 1_000_000 if spend_row and spend_row[1] else 0.0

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
            # Best path: CRM.gclid -> CallLevelData.gclid -> CallLevelData.keyword
            from sqlalchemy import text as sa_text

            campaign_clause = " AND crm.campaign_id = ANY(:campaign_ids)" if campaign_ids else ""
            org_filter_crm = ""
            org_filter_cld = ""
            params = {
                "start_date": start_date,
                "end_date": end_date,
            }
            if campaign_ids:
                params["campaign_ids"] = campaign_ids
            if getattr(self, 'organization_id', None):
                org_filter_crm = " AND crm.organization_id = :org_id"
                org_filter_cld = " AND cld.organization_id = :org_id"
                params["org_id"] = self.organization_id

            query_str = (
                "SELECT"
                " cld.keyword,"
                " COUNT(DISTINCT crm.id) AS total_leads,"
                " COUNT(DISTINCT CASE WHEN crm.admitted = true THEN crm.id END) AS admitted,"
                " COUNT(DISTINCT CASE WHEN crm.vob_verified = true THEN crm.id END) AS vob_verified"
                " FROM crm_enhancement crm"
                " JOIN call_level_data cld ON crm.gclid = cld.gclid"
                + org_filter_cld +
                " WHERE crm.lead_created_at >= :start_date"
                " AND crm.lead_created_at <= :end_date"
                " AND cld.keyword IS NOT NULL"
                " AND cld.keyword != ''"
                " AND crm.gclid IS NOT NULL"
                + campaign_clause
                + org_filter_crm +
                " GROUP BY cld.keyword"
                " ORDER BY admitted DESC, total_leads DESC"
                " LIMIT 50"
            )
            rows = self.db.execute(sa_text(query_str), params).fetchall()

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
        to map search terms -> admits.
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

            if getattr(self, 'organization_id', None):
                query = query.filter(CRMEnhancement.organization_id == self.organization_id)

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
