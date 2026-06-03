"""
Cross-Attribution Fetcher Mixin.

Provides methods for cross-system attribution chains that JOIN data across
Google Ads, CTM call tracking, CRM Enhancement, and Salesforce tables.
Uses raw SQL for complex multi-table joins (following the pattern in
call_fetcher.py:fetch_call_attribution_chain).
"""

from typing import Dict, List
from datetime import date as date_type, timedelta

from loguru import logger


class CrossAttributionFetcherMixin:
    """Mixin providing cross-system attribution chains.

    Expects ``self.db`` (SQLAlchemy Session) and ``self.organization_id``.
    """

    # ------------------------------------------------------------------
    # Google Ads -> Salesforce campaign attribution
    # ------------------------------------------------------------------

    async def fetch_google_ads_to_salesforce_attribution(
        self, start_date: date_type, end_date: date_type
    ) -> List[Dict]:
        """The holy grail: Google Ads spend to SF revenue.

        JOIN: organization_salesforce_campaigns.google_ads_campaign_id
              = CAST(campaign_performance.campaign_id AS VARCHAR)

        Returns per-campaign: google_ads_campaign_id, sf_campaign_name,
        google_ads_spend, sf_lead_count, sf_opp_count, sf_won_count,
        sf_revenue, win_rate.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching Google Ads -> Salesforce attribution")

            org_filter_cp = ""
            org_filter_sf = ""
            params = {
                "start_date": start_date,
                "end_date_exclusive": end_date + timedelta(days=1),
            }
            if getattr(self, "organization_id", None):
                org_filter_cp = "AND cp.organization_id = :org_id"
                org_filter_sf = "AND sf.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(
                sa_text(f"""
                SELECT
                    sf.google_ads_campaign_id,
                    sf.name AS sf_campaign_name,
                    COALESCE(SUM(cp.cost_micros), 0) / 1000000.0 AS google_ads_spend,
                    COALESCE(SUM(cp.clicks), 0) AS google_ads_clicks,
                    COALESCE(sf.number_of_leads, 0) AS sf_lead_count,
                    COALESCE(sf.number_of_opportunities, 0) AS sf_opp_count,
                    COALESCE(sf.number_of_won_opportunities, 0) AS sf_won_count,
                    COALESCE(sf.amount_won_opportunities, 0) AS sf_revenue
                FROM organization_salesforce_campaigns sf
                INNER JOIN campaign_performance cp
                    ON sf.google_ads_campaign_id = CAST(cp.campaign_id AS VARCHAR)
                    {org_filter_cp}
                WHERE sf.google_ads_campaign_id IS NOT NULL
                  AND sf.is_deleted = false
                  AND cp.date >= :start_date
                  AND cp.date < :end_date_exclusive
                  {org_filter_sf}
                GROUP BY
                    sf.google_ads_campaign_id,
                    sf.name,
                    sf.number_of_leads,
                    sf.number_of_opportunities,
                    sf.number_of_won_opportunities,
                    sf.amount_won_opportunities
                ORDER BY google_ads_spend DESC
                LIMIT 50
            """),
                params,
            ).fetchall()

            results = []
            for row in rows:
                (
                    ga_campaign_id,
                    sf_name,
                    spend,
                    clicks,
                    leads,
                    opps,
                    won,
                    revenue,
                ) = row
                results.append(
                    {
                        "google_ads_campaign_id": ga_campaign_id,
                        "sf_campaign_name": sf_name,
                        "google_ads_spend": round(float(spend), 2),
                        "google_ads_clicks": int(clicks),
                        "sf_lead_count": int(leads),
                        "sf_opp_count": int(opps),
                        "sf_won_count": int(won),
                        "sf_revenue": round(float(revenue), 2),
                        "win_rate": round(int(won) / int(opps) * 100, 2)
                        if int(opps) > 0
                        else 0,
                        "cost_per_lead": round(float(spend) / int(leads), 2)
                        if int(leads) > 0
                        else 0,
                        "roas": round(float(revenue) / float(spend), 2)
                        if float(spend) > 0
                        else 0,
                    }
                )

            logger.info(f"Google Ads -> SF attribution: {len(results)} campaigns")
            return results

        except Exception as e:
            logger.error(f"Error fetching Google Ads -> SF attribution: {e}")
            self.db.rollback()
            return []

    # ------------------------------------------------------------------
    # GCLID attribution chain
    # ------------------------------------------------------------------

    async def fetch_gclid_attribution_chain(
        self, start_date: date_type, end_date: date_type, limit: int = 100
    ) -> List[Dict]:
        """Full gclid chain: Google Ads click -> CTM call -> CRM lead -> SF lead.

        JOIN call_level_data.gclid = crm_enhancement.gclid
             = organization_salesforce_leads.gclid

        Returns per-gclid group and aggregated totals.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching GCLID attribution chain")

            org_filter_cld = ""
            org_filter_crm = ""
            org_filter_sf = ""
            params = {
                "start_date": start_date,
                "end_date_exclusive": end_date + timedelta(days=1),
                "limit": limit,
            }
            if getattr(self, "organization_id", None):
                org_filter_cld = "AND cld.organization_id = :org_id"
                org_filter_crm = "AND crm.organization_id = :org_id"
                org_filter_sf = "AND sf.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(
                sa_text(f"""
                SELECT
                    cld.gclid,
                    cld.campaign_id,
                    cld.keyword,
                    MAX(cld.call_outcome) AS call_outcome,
                    CASE WHEN COUNT(cld.call_id) > 0 THEN true ELSE false END AS has_call,
                    CASE WHEN COUNT(crm.id) > 0 THEN true ELSE false END AS has_crm_lead,
                    CASE WHEN COUNT(sf.id) > 0 THEN true ELSE false END AS has_sf_lead,
                    MAX(sf.status) AS sf_status,
                    MAX(CASE WHEN crm.admitted = true THEN 1 ELSE 0 END) AS crm_admitted
                FROM call_level_data cld
                LEFT JOIN crm_enhancement crm
                    ON cld.gclid = crm.gclid AND crm.gclid IS NOT NULL {org_filter_crm}
                LEFT JOIN organization_salesforce_leads sf
                    ON cld.gclid = sf.gclid AND sf.gclid IS NOT NULL AND sf.is_deleted = false {org_filter_sf}
                WHERE cld.gclid IS NOT NULL
                  AND cld.call_datetime >= :start_date
                  AND cld.call_datetime < :end_date_exclusive
                  {org_filter_cld}
                GROUP BY cld.gclid, cld.campaign_id, cld.keyword
                ORDER BY has_sf_lead DESC, has_crm_lead DESC
                LIMIT :limit
            """),
                params,
            ).fetchall()

            chain_rows = []
            total_all_three = 0
            total_call_crm_only = 0
            total_sf_only = 0

            for row in rows:
                (
                    gclid,
                    campaign_id,
                    keyword,
                    call_outcome,
                    has_call,
                    has_crm,
                    has_sf,
                    sf_status,
                    crm_admitted,
                ) = row

                has_call_bool = bool(has_call)
                has_crm_bool = bool(has_crm)
                has_sf_bool = bool(has_sf)

                if has_call_bool and has_crm_bool and has_sf_bool:
                    total_all_three += 1
                elif has_call_bool and has_crm_bool and not has_sf_bool:
                    total_call_crm_only += 1
                elif has_sf_bool and not has_call_bool and not has_crm_bool:
                    total_sf_only += 1

                chain_rows.append(
                    {
                        "gclid": gclid,
                        "campaign_id": campaign_id,
                        "keyword": keyword,
                        "call_outcome": call_outcome,
                        "has_call": has_call_bool,
                        "has_crm_lead": has_crm_bool,
                        "has_sf_lead": has_sf_bool,
                        "sf_status": sf_status,
                        "crm_admitted": bool(crm_admitted),
                    }
                )

            logger.info(
                f"GCLID chain: {len(chain_rows)} gclids, "
                f"{total_all_three} all-three, "
                f"{total_call_crm_only} call+crm only, "
                f"{total_sf_only} sf-only"
            )

            return {
                "chains": chain_rows,
                "summary": {
                    "total_gclids": len(chain_rows),
                    "with_all_three": total_all_three,
                    "call_and_crm_only": total_call_crm_only,
                    "sf_only": total_sf_only,
                },
            }

        except Exception as e:
            logger.error(f"Error fetching GCLID attribution chain: {e}")
            self.db.rollback()
            return []

    # ------------------------------------------------------------------
    # Full funnel attribution
    # ------------------------------------------------------------------

    async def fetch_full_funnel_attribution(
        self, start_date: date_type, end_date: date_type
    ) -> Dict:
        """End-to-end funnel by campaign.

        For each campaign: google_ads_spend, clicks, calls, crm_enhancement,
        sf_leads, sf_opps, sf_won, sf_revenue.

        Uses campaign_performance for spend/clicks, call_level_data for calls,
        crm_enhancement for leads, organization_salesforce_* for SF metrics.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching full funnel attribution")

            org_filter = ""
            params = {
                "start_date": start_date,
                "end_date_exclusive": end_date + timedelta(days=1),
            }
            if getattr(self, "organization_id", None):
                org_filter = "AND cp.organization_id = :org_id"
                params["org_id"] = self.organization_id

            rows = self.db.execute(
                sa_text(f"""
                WITH campaign_spend AS (
                    SELECT
                        cp.campaign_id,
                        MAX(cp.campaign_name) AS campaign_name,
                        SUM(cp.cost_micros) / 1000000.0 AS total_spend,
                        SUM(cp.clicks) AS total_clicks
                    FROM campaign_performance cp
                    WHERE cp.date >= :start_date
                      AND cp.date < :end_date_exclusive
                      {org_filter}
                    GROUP BY cp.campaign_id
                ),
                campaign_calls AS (
                    SELECT
                        cld.campaign_id,
                        COUNT(DISTINCT cld.call_id) AS total_calls
                    FROM call_level_data cld
                    WHERE cld.call_datetime >= :start_date
                      AND cld.call_datetime < :end_date_exclusive
                      {"AND cld.organization_id = :org_id" if getattr(self, "organization_id", None) else ""}
                    GROUP BY cld.campaign_id
                ),
                campaign_crm AS (
                    SELECT
                        crm.campaign_id,
                        COUNT(DISTINCT crm.id) AS crm_enhancement,
                        COUNT(DISTINCT CASE WHEN crm.admitted = true THEN crm.id END) AS crm_admitted
                    FROM crm_enhancement crm
                    WHERE crm.lead_created_at >= :start_date
                      AND crm.lead_created_at < :end_date_exclusive
                      {"AND crm.organization_id = :org_id" if getattr(self, "organization_id", None) else ""}
                    GROUP BY crm.campaign_id
                ),
                campaign_sf AS (
                    SELECT
                        sf.google_ads_campaign_id,
                        COALESCE(sf.number_of_leads, 0) AS sf_leads,
                        COALESCE(sf.number_of_opportunities, 0) AS sf_opps,
                        COALESCE(sf.number_of_won_opportunities, 0) AS sf_won,
                        COALESCE(sf.amount_won_opportunities, 0) AS sf_revenue
                    FROM organization_salesforce_campaigns sf
                    WHERE sf.google_ads_campaign_id IS NOT NULL
                      AND sf.is_deleted = false
                      {"AND sf.organization_id = :org_id" if getattr(self, "organization_id", None) else ""}
                )
                SELECT
                    cs.campaign_id,
                    cs.campaign_name,
                    cs.total_spend,
                    cs.total_clicks,
                    COALESCE(cc.total_calls, 0) AS total_calls,
                    COALESCE(ccr.crm_enhancement, 0) AS crm_enhancement,
                    COALESCE(ccr.crm_admitted, 0) AS crm_admitted,
                    COALESCE(csf.sf_leads, 0) AS sf_leads,
                    COALESCE(csf.sf_opps, 0) AS sf_opps,
                    COALESCE(csf.sf_won, 0) AS sf_won,
                    COALESCE(csf.sf_revenue, 0) AS sf_revenue
                FROM campaign_spend cs
                LEFT JOIN campaign_calls cc ON cs.campaign_id = cc.campaign_id
                LEFT JOIN campaign_crm ccr ON cs.campaign_id = ccr.campaign_id
                LEFT JOIN campaign_sf csf ON CAST(cs.campaign_id AS VARCHAR) = csf.google_ads_campaign_id
                ORDER BY cs.total_spend DESC
                LIMIT 50
            """),
                params,
            ).fetchall()

            campaigns = []
            for row in rows:
                (
                    cid,
                    cname,
                    spend,
                    clicks,
                    calls,
                    crm_enhancement,
                    crm_admitted,
                    sf_leads,
                    sf_opps,
                    sf_won,
                    sf_revenue,
                ) = row
                campaigns.append(
                    {
                        "campaign_id": cid,
                        "campaign_name": cname,
                        "google_ads_spend": round(float(spend), 2),
                        "clicks": int(clicks),
                        "calls": int(calls),
                        "crm_enhancement": int(crm_enhancement),
                        "crm_admitted": int(crm_admitted),
                        "sf_leads": int(sf_leads),
                        "sf_opps": int(sf_opps),
                        "sf_won": int(sf_won),
                        "sf_revenue": round(float(sf_revenue), 2),
                        "cost_per_call": round(float(spend) / int(calls), 2)
                        if int(calls) > 0
                        else 0,
                        "cost_per_crm_lead": round(float(spend) / int(crm_enhancement), 2)
                        if int(crm_enhancement) > 0
                        else 0,
                        "roas": round(float(sf_revenue) / float(spend), 2)
                        if float(spend) > 0
                        else 0,
                    }
                )

            # Totals
            total_spend = sum(c["google_ads_spend"] for c in campaigns)
            total_clicks = sum(c["clicks"] for c in campaigns)
            total_calls = sum(c["calls"] for c in campaigns)
            total_crm = sum(c["crm_enhancement"] for c in campaigns)
            total_sf_leads = sum(c["sf_leads"] for c in campaigns)
            total_sf_won = sum(c["sf_won"] for c in campaigns)
            total_revenue = sum(c["sf_revenue"] for c in campaigns)

            logger.info(f"Full funnel: {len(campaigns)} campaigns")

            return {
                "campaigns": campaigns,
                "totals": {
                    "total_spend": round(total_spend, 2),
                    "total_clicks": total_clicks,
                    "total_calls": total_calls,
                    "total_crm_leads": total_crm,
                    "total_sf_leads": total_sf_leads,
                    "total_sf_won": total_sf_won,
                    "total_sf_revenue": round(total_revenue, 2),
                    "overall_roas": round(total_revenue / total_spend, 2)
                    if total_spend > 0
                    else 0,
                },
            }

        except Exception as e:
            logger.error(f"Error fetching full funnel attribution: {e}")
            self.db.rollback()
            return {}

    # ------------------------------------------------------------------
    # CRM vs Salesforce reconciliation
    # ------------------------------------------------------------------

    async def fetch_crm_salesforce_reconciliation(
        self, start_date: date_type, end_date: date_type
    ) -> Dict:
        """Compare CRM Enhancement vs SF leads for data quality.

        Returns crm_total, sf_total, matched_count (via gclid or lead_id=salesforce_id),
        crm_only_count, sf_only_count, match_rate.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching CRM <-> Salesforce reconciliation")

            org_filter_crm = ""
            org_filter_sf = ""
            params = {
                "start_date": start_date,
                "end_date_exclusive": end_date + timedelta(days=1),
            }
            if getattr(self, "organization_id", None):
                org_filter_crm = "AND crm.organization_id = :org_id"
                org_filter_sf = "AND sf.organization_id = :org_id"
                params["org_id"] = self.organization_id

            row = self.db.execute(
                sa_text(f"""
                WITH crm_set AS (
                    SELECT
                        crm.id,
                        crm.gclid,
                        crm.lead_id
                    FROM crm_enhancement crm
                    WHERE crm.lead_created_at >= :start_date
                      AND crm.lead_created_at < :end_date_exclusive
                      {org_filter_crm}
                ),
                sf_set AS (
                    SELECT
                        sf.id,
                        sf.gclid,
                        sf.salesforce_id
                    FROM organization_salesforce_leads sf
                    WHERE sf.created_date >= :start_date
                      AND sf.created_date < :end_date_exclusive
                      AND sf.is_deleted = false
                      {org_filter_sf}
                ),
                matched AS (
                    SELECT DISTINCT crm.id AS crm_id
                    FROM crm_set crm
                    INNER JOIN sf_set sf ON (
                        (crm.gclid = sf.gclid AND crm.gclid IS NOT NULL)
                        OR (crm.lead_id = sf.salesforce_id AND crm.lead_id IS NOT NULL)
                    )
                )
                SELECT
                    (SELECT COUNT(*) FROM crm_set) AS crm_total,
                    (SELECT COUNT(*) FROM sf_set) AS sf_total,
                    (SELECT COUNT(*) FROM matched) AS matched_count
            """),
                params,
            ).fetchone()

            crm_total = int(row[0]) if row else 0
            sf_total = int(row[1]) if row else 0
            matched = int(row[2]) if row else 0

            crm_only = crm_total - matched
            sf_only = sf_total - matched  # approximate — some SF leads may match by different crm rows
            match_rate = round(matched / crm_total * 100, 2) if crm_total > 0 else 0

            result = {
                "crm_total": crm_total,
                "sf_total": sf_total,
                "matched_count": matched,
                "crm_only_count": crm_only,
                "sf_only_count": sf_only,
                "match_rate": match_rate,
            }

            logger.info(
                f"CRM<->SF reconciliation: {crm_total} CRM, {sf_total} SF, "
                f"{matched} matched ({match_rate}%)"
            )
            return result

        except Exception as e:
            logger.error(f"Error fetching CRM/SF reconciliation: {e}")
            self.db.rollback()
            return {}
