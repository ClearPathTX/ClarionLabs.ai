"""
Salesforce Fetcher Mixin.

Provides methods for fetching Salesforce CRM data including leads,
opportunities, campaigns, accounts, pipeline summaries, and lead lifecycle
analysis. All data is returned in aggregated form — no raw PII is exposed.

When an OrgSFContext is provided, data is normalized through the org's
configured stage mappings and lead source groups (funnel-aware mode).
"""

from collections import defaultdict
from typing import Any, Dict, List, Optional
from datetime import date as date_type, timedelta

from sqlalchemy import func
from loguru import logger

from app.models.sqlalchemy_models import (
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    OrganizationSalesforceCampaign,
    OrganizationSalesforceAccount,
)
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES


class SalesforceFetcherMixin:
    """Mixin providing Salesforce CRM data for AI Analyst.

    Expects ``self.db`` (SQLAlchemy Session) and ``self.organization_id``.
    """

    # ------------------------------------------------------------------
    # Leads
    # ------------------------------------------------------------------

    async def fetch_salesforce_leads(
        self, start_date: date_type, end_date: date_type, limit: int = 200,
        sf_context: Optional[Any] = None,
    ) -> Dict:
        """Fetch SF leads with aggregated metrics.

        When sf_context is provided, returns funnel-mapped distributions using
        the org's configured stage and source mappings. Otherwise returns raw
        picklist distributions for backward compatibility.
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
            converted = sum(1 for l in leads if l.is_converted)

            result: Dict[str, Any] = {
                "total_leads": total,
                "converted_count": converted,
                "conversion_rate": round(converted / total * 100, 2) if total else 0,
            }

            if sf_context:
                # Funnel-mapped mode
                from app.services.sf_mapping_context import (
                    apply_cumulative_funnel,
                    resolve_lead_funnel_stage,
                )

                funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
                source_groups: Dict[str, int] = defaultdict(int)

                for lead in leads:
                    # B1 (PR #183 §2.1): pick the more-advanced stage between
                    # status/stage_status. A short-circuit `status or stage_status`
                    # dropped leads whose status mapped to an early stage while
                    # stage_status mapped to a later stage.
                    # B2 (PR #183 §3.3): count leads whose status maps to "new"
                    # (condition is `if fs:`, not `if fs and fs != "new":`).
                    fs = resolve_lead_funnel_stage(
                        sf_context.lead_value_to_funnel, lead.status, lead.stage_status,
                    )
                    if fs and fs in funnel:
                        funnel[fs] += 1
                    group = sf_context.source_value_to_group.get(lead.lead_source, "other") if lead.lead_source else "other"
                    source_groups[group] += 1

                # NOTE: funnel["new"] now reflects the raw count of leads whose
                # status maps to the "new" funnel stage — NOT total leads created.
                # apply_cumulative_funnel rolls up pending_vob/viable_vob/pitched
                # but leaves "new" untouched, so the raw new-stage count is
                # preserved.
                apply_cumulative_funnel(funnel)

                # Conversion rates
                _div = lambda n, d: round(n / d * 100, 2) if d else 0.0
                result["funnel_distribution"] = {
                    k: {"count": funnel[k], "label": SYNTH_FUNNEL_STAGES[k]["label"], "rate": _div(funnel[k], total)}
                    for k in SYNTH_FUNNEL_STAGES
                }
                result["conversion_metrics"] = {
                    "vob_rate": _div(funnel.get("pending_vob", 0), total),
                    "viable_rate": _div(funnel.get("viable_vob", 0), total),
                    "admit_rate": _div(funnel.get("admitted", 0), total),
                }
                result["source_group_distribution"] = {
                    g: {"count": c, "label": sf_context.source_group_labels.get(g, g.replace("_", " ").title())}
                    for g, c in sorted(source_groups.items(), key=lambda x: x[1], reverse=True)
                }
            else:
                # Raw mode (backward compat)
                status_dist: Dict[str, int] = {}
                source_dist: Dict[str, int] = {}
                stage_dist: Dict[str, int] = {}
                for lead in leads:
                    s = lead.status or "Unknown"
                    status_dist[s] = status_dist.get(s, 0) + 1
                    src = lead.lead_source or "Unknown"
                    source_dist[src] = source_dist.get(src, 0) + 1
                    st = lead.stage_status or "Unknown"
                    stage_dist[st] = stage_dist.get(st, 0) + 1

                result["status_distribution"] = status_dist
                result["lead_source_distribution"] = source_dist
                result["stage_status_distribution"] = stage_dist

            return result

        except Exception as e:
            logger.error(f"Error fetching Salesforce leads: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # Opportunities
    # ------------------------------------------------------------------

    async def fetch_salesforce_opportunities(
        self, start_date: date_type, end_date: date_type, limit: int = 200,
        sf_context: Optional[Any] = None,
    ) -> Dict:
        """Fetch SF opportunities with pipeline metrics.

        When sf_context is provided, returns funnel-mapped stage distribution.
        Otherwise returns raw stage_name distribution.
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

            closed = sum(1 for o in opps if o.is_closed)
            won = sum(1 for o in opps if o.is_won)
            amounts = [float(o.amount) for o in opps if o.amount is not None]
            total_pipeline = sum(amounts)
            avg_deal = round(total_pipeline / len(amounts), 2) if amounts else 0

            forecast = sum(
                float(o.amount or 0) * float(o.probability or 0) / 100.0
                for o in opps
            )

            result: Dict[str, Any] = {
                "total_opportunities": total,
                "closed_count": closed,
                "won_count": won,
                "win_rate": round(won / closed * 100, 2) if closed else 0,
                "avg_deal_size": avg_deal,
                "total_pipeline_value": round(total_pipeline, 2),
                "weighted_forecast": round(forecast, 2),
            }

            if sf_context:
                from app.services.sf_mapping_context import apply_cumulative_funnel

                funnel_counts = {k: 0 for k in SYNTH_FUNNEL_STAGES}
                funnel_amounts = {k: 0.0 for k in SYNTH_FUNNEL_STAGES}
                for opp in opps:
                    fs = sf_context.opp_value_to_funnel.get(opp.stage_name)
                    amt = float(opp.amount or 0)
                    if fs and fs != "new" and fs in funnel_counts:
                        funnel_counts[fs] += 1
                        funnel_amounts[fs] += amt

                funnel_counts["new"] = total
                funnel_amounts["new"] = total_pipeline
                apply_cumulative_funnel(funnel_counts)

                _div = lambda n, d: round(n / d * 100, 2) if d else 0.0
                result["funnel_distribution"] = {
                    k: {
                        "count": funnel_counts[k],
                        "amount": round(funnel_amounts.get(k, 0), 2),
                        "label": SYNTH_FUNNEL_STAGES[k]["label"],
                        "rate": _div(funnel_counts[k], total),
                    }
                    for k in SYNTH_FUNNEL_STAGES
                }
                result["conversion_metrics"] = {
                    "admit_rate": _div(funnel_counts.get("admitted", 0), total),
                }
            else:
                pipeline_by_stage: Dict[str, Dict] = {}
                for opp in opps:
                    stage = opp.stage_name or "Unknown"
                    if stage not in pipeline_by_stage:
                        pipeline_by_stage[stage] = {"count": 0, "total_amount": 0.0}
                    pipeline_by_stage[stage]["count"] += 1
                    pipeline_by_stage[stage]["total_amount"] += float(opp.amount or 0)
                result["pipeline_by_stage"] = pipeline_by_stage

                close_date_dist: Dict[str, int] = {}
                for opp in opps:
                    if opp.close_date:
                        month_key = opp.close_date.strftime("%Y-%m")
                        close_date_dist[month_key] = close_date_dist.get(month_key, 0) + 1
                result["close_date_distribution"] = close_date_dist

            return result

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

    # ------------------------------------------------------------------
    # Funnel-aware methods (require OrgSFContext)
    # ------------------------------------------------------------------

    async def fetch_salesforce_funnel(
        self, sf_context: Any, start_date: date_type, end_date: date_type,
    ) -> Dict:
        """Combined lead funnel view with conversion rates.

        Returns the 6-stage funnel with cumulative counts, rates,
        and stage-to-stage conversion rates.
        """
        leads_data = await self.fetch_salesforce_leads(
            start_date, end_date, limit=50000, sf_context=sf_context,
        )
        opps_data = await self.fetch_salesforce_opportunities(
            start_date, end_date, limit=50000, sf_context=sf_context,
        )

        result: Dict[str, Any] = {
            "leads": {
                "total": leads_data.get("total_leads", 0),
                "converted_count": leads_data.get("converted_count", 0),
                "conversion_rate": leads_data.get("conversion_rate", 0),
                "funnel": leads_data.get("funnel_distribution", {}),
                "conversion_metrics": leads_data.get("conversion_metrics", {}),
            },
            "opportunities": {
                "total": opps_data.get("total_opportunities", 0),
                "won_count": opps_data.get("won_count", 0),
                "win_rate": opps_data.get("win_rate", 0),
                "avg_deal_size": opps_data.get("avg_deal_size", 0),
                "total_pipeline_value": opps_data.get("total_pipeline_value", 0),
                "funnel": opps_data.get("funnel_distribution", {}),
            },
        }

        # Stage-to-stage conversion rates (from leads funnel)
        funnel = leads_data.get("funnel_distribution", {})
        _get = lambda stage: funnel.get(stage, {}).get("count", 0)
        _div = lambda n, d: round(n / d * 100, 2) if d else 0.0
        result["stage_conversions"] = {
            "new_to_pending_vob": _div(_get("pending_vob"), _get("new")),
            "pending_vob_to_viable_vob": _div(_get("viable_vob"), _get("pending_vob")),
            "viable_vob_to_pitched": _div(_get("pitched"), _get("viable_vob")),
            "pitched_to_admitted": _div(_get("admitted"), _get("pitched")),
        }

        return result

    async def fetch_salesforce_source_breakdown(
        self, sf_context: Any, start_date: date_type, end_date: date_type,
        source_group_filter: Optional[str] = None,
    ) -> Dict:
        """Funnel broken down by lead source group.

        Each source group gets its own funnel counts + admit rate.
        Optionally filter to a single group.
        """
        from app.services.sf_mapping_context import (
            apply_cumulative_funnel,
            resolve_lead_funnel_stage,
        )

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

            if source_group_filter:
                source_vals = sf_context.get_source_values_for_group(source_group_filter)
                if source_vals:
                    query = query.filter(OrganizationSalesforceLead.lead_source.in_(source_vals))

            leads = query.all()

            # Group by source → funnel stage
            groups: Dict[str, Dict[str, int]] = defaultdict(lambda: {k: 0 for k in SYNTH_FUNNEL_STAGES})
            group_totals: Dict[str, int] = defaultdict(int)

            for lead in leads:
                group = sf_context.source_value_to_group.get(lead.lead_source, "other") if lead.lead_source else "other"
                group_totals[group] += 1
                # B1 (PR #183 §2.1): pick the more-advanced stage so a lead
                # with `status='Open'` + `stage_status='Closed'` is counted
                # toward admitted instead of being silently dropped.
                # B2 (PR #183 §3.3): count leads whose status maps to "new".
                fs = resolve_lead_funnel_stage(
                    sf_context.lead_value_to_funnel, lead.status, lead.stage_status,
                )
                if fs and fs in SYNTH_FUNNEL_STAGES:
                    groups[group][fs] += 1

            # Apply cumulative funnel per group.
            # NOTE: funnel["new"] now reflects leads whose status maps to the
            # "new" funnel stage (not total leads in the group). The cumulative
            # rollup does not touch "new", so the raw new-stage count is
            # preserved. Conversion-rate denominators still use group_totals[gn]
            # (= total leads in the group) for admit_rate etc.
            _div = lambda n, d: round(n / d * 100, 2) if d else 0.0
            breakdown = []
            for gn in sorted(group_totals, key=lambda g: group_totals[g], reverse=True):
                funnel = groups[gn]
                apply_cumulative_funnel(funnel)
                breakdown.append({
                    "group_name": gn,
                    "group_label": sf_context.source_group_labels.get(gn, gn.replace("_", " ").title()),
                    "total": group_totals[gn],
                    "admitted": funnel.get("admitted", 0),
                    "admit_rate": _div(funnel.get("admitted", 0), group_totals[gn]),
                    "funnel": {
                        k: {"count": funnel[k], "label": SYNTH_FUNNEL_STAGES[k]["label"]}
                        for k in SYNTH_FUNNEL_STAGES
                    },
                })

            return {
                "total_leads": sum(group_totals.values()),
                "source_groups": breakdown,
                "available_groups": [
                    {"value": g["value"], "label": g["label"]}
                    for g in sf_context.source_groups
                ],
            }

        except Exception as e:
            logger.error(f"Error fetching source breakdown: {e}")
            self.db.rollback()
            return {}
