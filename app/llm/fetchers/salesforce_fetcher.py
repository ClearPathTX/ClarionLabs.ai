"""
Salesforce Fetcher Mixin.

Provides methods for fetching Salesforce CRM data including leads,
opportunities, campaigns, accounts, pipeline summaries, and lead lifecycle
analysis. All data is returned in aggregated form — no raw PII is exposed.
"""

from typing import Dict, List
from datetime import date as date_type, timedelta

from sqlalchemy import func
from loguru import logger

from app.models.sqlalchemy_models import (
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    OrganizationSalesforceCampaign,
    OrganizationSalesforceAccount,
)


class SalesforceFetcherMixin:
    """Mixin providing Salesforce CRM data for AI Analyst.

    Expects ``self.db`` (SQLAlchemy Session) and ``self.organization_id``.
    """

    # ------------------------------------------------------------------
    # Leads
    # ------------------------------------------------------------------

    async def fetch_salesforce_leads(
        self, start_date: date_type, end_date: date_type, limit: int = 200
    ) -> Dict:
        """Fetch SF leads with aggregated metrics.

        Returns total count, status distribution, lead_source breakdown,
        conversion counts, and stage_status distribution.  No raw PII.
        """
        try:
            query = self.db.query(OrganizationSalesforceLead).filter(
                OrganizationSalesforceLead.created_date >= start_date,
                OrganizationSalesforceLead.created_date < end_date + timedelta(days=1),
                OrganizationSalesforceLead.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceLead.organization_id == self.organization_id
                )

            leads = query.limit(limit).all()
            total = len(leads)

            # Status distribution
            status_dist: Dict[str, int] = {}
            for lead in leads:
                s = lead.status or "Unknown"
                status_dist[s] = status_dist.get(s, 0) + 1

            # Lead source breakdown
            source_dist: Dict[str, int] = {}
            for lead in leads:
                src = lead.lead_source or "Unknown"
                source_dist[src] = source_dist.get(src, 0) + 1

            # Stage status distribution
            stage_dist: Dict[str, int] = {}
            for lead in leads:
                st = lead.stage_status or "Unknown"
                stage_dist[st] = stage_dist.get(st, 0) + 1

            converted = sum(1 for l in leads if l.is_converted)

            return {
                "total_leads": total,
                "converted_count": converted,
                "conversion_rate": round(converted / total * 100, 2) if total else 0,
                "status_distribution": status_dist,
                "lead_source_distribution": source_dist,
                "stage_status_distribution": stage_dist,
            }

        except Exception as e:
            logger.error(f"Error fetching Salesforce leads: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Opportunities
    # ------------------------------------------------------------------

    async def fetch_salesforce_opportunities(
        self, start_date: date_type, end_date: date_type, limit: int = 200
    ) -> Dict:
        """Fetch SF opportunities with pipeline metrics.

        Returns total count, pipeline by stage_name, win rate, avg deal size,
        total pipeline value, probability-weighted forecast, close_date distribution.
        """
        try:
            query = self.db.query(OrganizationSalesforceOpportunity).filter(
                OrganizationSalesforceOpportunity.created_date >= start_date,
                OrganizationSalesforceOpportunity.created_date < end_date + timedelta(days=1),
                OrganizationSalesforceOpportunity.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceOpportunity.organization_id == self.organization_id
                )

            opps = query.limit(limit).all()
            total = len(opps)

            # Pipeline by stage
            pipeline_by_stage: Dict[str, Dict] = {}
            for opp in opps:
                stage = opp.stage_name or "Unknown"
                if stage not in pipeline_by_stage:
                    pipeline_by_stage[stage] = {"count": 0, "total_amount": 0.0}
                pipeline_by_stage[stage]["count"] += 1
                pipeline_by_stage[stage]["total_amount"] += float(opp.amount or 0)

            closed = sum(1 for o in opps if o.is_closed)
            won = sum(1 for o in opps if o.is_won)
            amounts = [float(o.amount) for o in opps if o.amount is not None]
            total_pipeline = sum(amounts)
            avg_deal = round(total_pipeline / len(amounts), 2) if amounts else 0

            # Probability-weighted forecast
            forecast = sum(
                float(o.amount or 0) * float(o.probability or 0) / 100.0
                for o in opps
            )

            # Close date distribution (by month)
            close_date_dist: Dict[str, int] = {}
            for opp in opps:
                if opp.close_date:
                    month_key = opp.close_date.strftime("%Y-%m")
                    close_date_dist[month_key] = close_date_dist.get(month_key, 0) + 1

            return {
                "total_opportunities": total,
                "pipeline_by_stage": pipeline_by_stage,
                "closed_count": closed,
                "won_count": won,
                "win_rate": round(won / closed * 100, 2) if closed else 0,
                "avg_deal_size": avg_deal,
                "total_pipeline_value": round(total_pipeline, 2),
                "weighted_forecast": round(forecast, 2),
                "close_date_distribution": close_date_dist,
            }

        except Exception as e:
            logger.error(f"Error fetching Salesforce opportunities: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Campaigns
    # ------------------------------------------------------------------

    async def fetch_salesforce_campaigns(
        self, start_date: date_type, end_date: date_type, limit: int = 100
    ) -> Dict:
        """Fetch SF campaigns with cost and attribution metrics.

        Returns active campaign count, total budgeted vs actual cost,
        per-campaign details including google_ads_campaign_id for cross-attribution.
        """
        try:
            query = self.db.query(OrganizationSalesforceCampaign).filter(
                OrganizationSalesforceCampaign.created_date >= start_date,
                OrganizationSalesforceCampaign.created_date < end_date + timedelta(days=1),
                OrganizationSalesforceCampaign.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceCampaign.organization_id == self.organization_id
                )

            campaigns = query.limit(limit).all()
            total = len(campaigns)
            active_count = sum(1 for c in campaigns if c.is_active)
            total_budgeted = sum(float(c.budgeted_cost or 0) for c in campaigns)
            total_actual = sum(float(c.actual_cost or 0) for c in campaigns)

            campaign_details = []
            for c in campaigns:
                campaign_details.append({
                    "salesforce_id": c.salesforce_id,
                    "name": c.name,
                    "campaign_type": c.campaign_type,
                    "status": c.status,
                    "is_active": c.is_active,
                    "budgeted_cost": float(c.budgeted_cost or 0),
                    "actual_cost": float(c.actual_cost or 0),
                    "number_of_leads": c.number_of_leads or 0,
                    "number_of_converted_leads": c.number_of_converted_leads or 0,
                    "number_of_opportunities": c.number_of_opportunities or 0,
                    "number_of_won_opportunities": c.number_of_won_opportunities or 0,
                    "amount_all_opportunities": float(c.amount_all_opportunities or 0),
                    "amount_won_opportunities": float(c.amount_won_opportunities or 0),
                    "google_ads_campaign_id": c.google_ads_campaign_id,
                })

            return {
                "total_campaigns": total,
                "active_campaigns": active_count,
                "total_budgeted_cost": round(total_budgeted, 2),
                "total_actual_cost": round(total_actual, 2),
                "campaigns": campaign_details,
            }

        except Exception as e:
            logger.error(f"Error fetching Salesforce campaigns: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Accounts (aggregated — no raw company names)
    # ------------------------------------------------------------------

    async def fetch_salesforce_accounts(self, limit: int = 100) -> Dict:
        """Fetch SF account aggregates.

        Returns count by account_type, count by industry, total annual_revenue.
        No raw company names in aggregate mode.
        """
        try:
            query = self.db.query(OrganizationSalesforceAccount).filter(
                OrganizationSalesforceAccount.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceAccount.organization_id == self.organization_id
                )

            accounts = query.limit(limit).all()
            total = len(accounts)

            # By type
            type_dist: Dict[str, int] = {}
            for a in accounts:
                t = a.account_type or "Unknown"
                type_dist[t] = type_dist.get(t, 0) + 1

            # By industry
            industry_dist: Dict[str, int] = {}
            for a in accounts:
                ind = a.industry or "Unknown"
                industry_dist[ind] = industry_dist.get(ind, 0) + 1

            total_revenue = sum(float(a.annual_revenue or 0) for a in accounts)

            return {
                "total_accounts": total,
                "by_account_type": type_dist,
                "by_industry": industry_dist,
                "total_annual_revenue": round(total_revenue, 2),
            }

        except Exception as e:
            logger.error(f"Error fetching Salesforce accounts: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Pipeline summary (no date filter — current snapshot)
    # ------------------------------------------------------------------

    async def fetch_salesforce_pipeline_summary(self) -> Dict:
        """Aggregated pipeline view across all open and closed opportunities.

        Returns opportunities grouped by stage (count, total value, avg probability),
        overall win rate, avg deal size, open pipeline value, closed-won value, forecast.
        """
        try:
            query = self.db.query(OrganizationSalesforceOpportunity).filter(
                OrganizationSalesforceOpportunity.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceOpportunity.organization_id == self.organization_id
                )

            opps = query.all()
            total = len(opps)

            # Group by stage
            stages: Dict[str, Dict] = {}
            for opp in opps:
                stage = opp.stage_name or "Unknown"
                if stage not in stages:
                    stages[stage] = {"count": 0, "total_value": 0.0, "probabilities": []}
                stages[stage]["count"] += 1
                stages[stage]["total_value"] += float(opp.amount or 0)
                if opp.probability is not None:
                    stages[stage]["probabilities"].append(float(opp.probability))

            stage_summary = {}
            for stage, data in stages.items():
                probs = data["probabilities"]
                stage_summary[stage] = {
                    "count": data["count"],
                    "total_value": round(data["total_value"], 2),
                    "avg_probability": round(sum(probs) / len(probs), 2) if probs else 0,
                }

            closed = [o for o in opps if o.is_closed]
            won = [o for o in opps if o.is_won]
            open_opps = [o for o in opps if not o.is_closed]

            total_closed_won = sum(float(o.amount or 0) for o in won)
            total_open_pipeline = sum(float(o.amount or 0) for o in open_opps)
            all_amounts = [float(o.amount) for o in opps if o.amount is not None]
            avg_deal = round(sum(all_amounts) / len(all_amounts), 2) if all_amounts else 0

            forecast = sum(
                float(o.amount or 0) * float(o.probability or 0) / 100.0
                for o in open_opps
            )

            return {
                "total_opportunities": total,
                "stage_summary": stage_summary,
                "overall_win_rate": round(len(won) / len(closed) * 100, 2) if closed else 0,
                "avg_deal_size": avg_deal,
                "total_open_pipeline": round(total_open_pipeline, 2),
                "total_closed_won_value": round(total_closed_won, 2),
                "weighted_forecast": round(forecast, 2),
            }

        except Exception as e:
            logger.error(f"Error fetching Salesforce pipeline summary: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Lead lifecycle analysis
    # ------------------------------------------------------------------

    async def fetch_lead_lifecycle(
        self, start_date: date_type, end_date: date_type
    ) -> Dict:
        """SF lead lifecycle analysis.

        Returns total leads, converted count, conversion rate, average time to
        convert, and breakdown of converted destinations (accounts, contacts, opps).
        """
        try:
            query = self.db.query(OrganizationSalesforceLead).filter(
                OrganizationSalesforceLead.created_date >= start_date,
                OrganizationSalesforceLead.created_date < end_date + timedelta(days=1),
                OrganizationSalesforceLead.is_deleted == False,  # noqa: E712
            )

            if getattr(self, "organization_id", None):
                query = query.filter(
                    OrganizationSalesforceLead.organization_id == self.organization_id
                )

            leads = query.all()
            total = len(leads)
            converted = [l for l in leads if l.is_converted]
            converted_count = len(converted)

            # Average time to convert (days)
            conversion_days = []
            for lead in converted:
                if lead.converted_date and lead.created_date:
                    delta = lead.converted_date - lead.created_date
                    conversion_days.append(delta.total_seconds() / 86400.0)

            avg_time_to_convert = (
                round(sum(conversion_days) / len(conversion_days), 2)
                if conversion_days
                else None
            )

            # Converted breakdown
            created_accounts = sum(
                1 for l in converted if l.converted_account_id is not None
            )
            created_contacts = sum(
                1 for l in converted if l.converted_contact_id is not None
            )
            created_opportunities = sum(
                1 for l in converted if l.converted_opportunity_id is not None
            )

            return {
                "total_leads": total,
                "converted_count": converted_count,
                "conversion_rate": round(converted_count / total * 100, 2) if total else 0,
                "avg_days_to_convert": avg_time_to_convert,
                "converted_to_accounts": created_accounts,
                "converted_to_contacts": created_contacts,
                "converted_to_opportunities": created_opportunities,
            }

        except Exception as e:
            logger.error(f"Error fetching lead lifecycle: {e}")
            self.db.rollback()
            return {}
