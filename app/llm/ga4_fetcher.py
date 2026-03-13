"""
GA4 Data Fetcher for AI Analyst.

Queries GA4 tables (landing pages, traffic, devices, site search)
and joins via ga4_property_mapping to link GA4 data to Google Ads accounts.
Uses raw SQL since no SQLAlchemy models exist for GA4 tables.
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from sqlalchemy import text
from sqlalchemy.orm import Session
from loguru import logger


class GA4DataFetcher:
    """
    Fetches GA4 website analytics data for AI analysis.

    Links GA4 data to Google Ads accounts via ga4_property_mapping.google_ads_customer_id.
    """

    def __init__(self, db: Session, organization_id: Optional[str] = None):
        self.db = db
        self.organization_id = organization_id

    def fetch_landing_page_performance(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """
        Fetch landing page performance from ga4_landing_pages_extended_daily.

        Returns per-page: sessions, bounce_rate, avg_session_duration,
        conversions, engagement_rate.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching GA4 landing page performance ({start_date.date()} to {end_date.date()})")

            # Build property filter from customer IDs
            property_filter = ""
            org_filter = ""
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}

            if self.organization_id:
                org_filter = "AND lp.organization_id = :org_id"
                params["org_id"] = self.organization_id

            if customer_ids:
                property_filter = """
                    AND lp.property_mapping_id IN (
                        SELECT id FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                    )
                """
                params["customer_ids"] = [str(c) for c in customer_ids]

            rows = self.db.execute(text(f"""
                SELECT
                    lp.landing_page,
                    SUM(lp.sessions) AS sessions,
                    SUM(lp.active_users) AS active_users,
                    SUM(lp.new_users) AS new_users,
                    SUM(lp.engaged_sessions) AS engaged_sessions,
                    AVG(lp.engagement_rate) AS avg_engagement_rate,
                    AVG(lp.avg_session_duration) AS avg_session_duration,
                    AVG(lp.bounce_rate) AS avg_bounce_rate,
                    SUM(lp.conversions) AS conversions
                FROM ga4_landing_pages_extended_daily lp
                WHERE lp.date >= :start_date
                  AND lp.date <= :end_date
                  {org_filter}
                  {property_filter}
                GROUP BY lp.landing_page
                ORDER BY SUM(lp.sessions) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                page, sessions, users, new_users, engaged, eng_rate, avg_dur, bounce, convs = row
                results.append({
                    "landing_page": page,
                    "sessions": sessions or 0,
                    "active_users": users or 0,
                    "new_users": new_users or 0,
                    "engaged_sessions": engaged or 0,
                    "engagement_rate": round(float(eng_rate) * 100, 1) if eng_rate else 0,
                    "avg_session_duration": round(float(avg_dur), 1) if avg_dur else 0,
                    "bounce_rate": round(float(bounce) * 100, 1) if bounce else 0,
                    "conversions": convs or 0,
                    "conversion_rate": round(convs / sessions * 100, 2) if sessions and convs else 0,
                })

            logger.info(f"GA4 landing pages: {len(results)} pages fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 landing pages: {e}")
            return []

    def fetch_traffic_sources(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """
        Fetch traffic source performance from ga4_traffic_daily.

        Returns per-source/medium: sessions, engaged_sessions, conversions.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching GA4 traffic sources ({start_date.date()} to {end_date.date()})")

            property_filter = ""
            org_filter = ""
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}

            if self.organization_id:
                org_filter = "AND t.organization_id = :org_id"
                params["org_id"] = self.organization_id

            if customer_ids:
                property_filter = """
                    AND t.property_mapping_id IN (
                        SELECT id FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                    )
                """
                params["customer_ids"] = [str(c) for c in customer_ids]

            rows = self.db.execute(text(f"""
                SELECT
                    t.session_source,
                    t.session_medium,
                    t.session_default_channel,
                    SUM(t.sessions) AS sessions,
                    SUM(t.active_users) AS active_users,
                    SUM(t.engaged_sessions) AS engaged_sessions,
                    AVG(t.engagement_rate) AS avg_engagement_rate,
                    AVG(t.bounce_rate) AS avg_bounce_rate,
                    SUM(t.conversions) AS conversions
                FROM ga4_traffic_daily t
                WHERE t.date >= :start_date
                  AND t.date <= :end_date
                  {org_filter}
                  {property_filter}
                GROUP BY t.session_source, t.session_medium, t.session_default_channel
                ORDER BY SUM(t.sessions) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                source, medium, channel, sessions, users, engaged, eng_rate, bounce, convs = row
                results.append({
                    "source": source or "(direct)",
                    "medium": medium or "(none)",
                    "channel": channel or "Unknown",
                    "sessions": sessions or 0,
                    "active_users": users or 0,
                    "engaged_sessions": engaged or 0,
                    "engagement_rate": round(float(eng_rate) * 100, 1) if eng_rate else 0,
                    "bounce_rate": round(float(bounce) * 100, 1) if bounce else 0,
                    "conversions": convs or 0,
                })

            logger.info(f"GA4 traffic sources: {len(results)} source/medium combinations")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 traffic sources: {e}")
            return []

    def fetch_device_performance(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """
        Fetch device category performance from ga4_devices_daily.

        Returns per-device (mobile, desktop, tablet): sessions, bounce_rate,
        conversion_rate.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching GA4 device performance ({start_date.date()} to {end_date.date()})")

            property_filter = ""
            org_filter = ""
            params: dict = {"start_date": start_date, "end_date": end_date}

            if self.organization_id:
                org_filter = "AND d.organization_id = :org_id"
                params["org_id"] = self.organization_id

            if customer_ids:
                property_filter = """
                    AND d.property_mapping_id IN (
                        SELECT id FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                    )
                """
                params["customer_ids"] = [str(c) for c in customer_ids]

            rows = self.db.execute(text(f"""
                SELECT
                    d.device_category,
                    SUM(d.sessions) AS sessions,
                    SUM(d.active_users) AS active_users,
                    SUM(d.engaged_sessions) AS engaged_sessions,
                    AVG(d.engagement_rate) AS avg_engagement_rate,
                    AVG(d.avg_session_duration) AS avg_session_duration,
                    AVG(d.bounce_rate) AS avg_bounce_rate,
                    SUM(d.conversions) AS conversions
                FROM ga4_devices_daily d
                WHERE d.date >= :start_date
                  AND d.date <= :end_date
                  {org_filter}
                  {property_filter}
                GROUP BY d.device_category
                ORDER BY SUM(d.sessions) DESC
            """), params).fetchall()

            results = []
            for row in rows:
                device, sessions, users, engaged, eng_rate, avg_dur, bounce, convs = row
                results.append({
                    "device_category": device or "Unknown",
                    "sessions": sessions or 0,
                    "active_users": users or 0,
                    "engaged_sessions": engaged or 0,
                    "engagement_rate": round(float(eng_rate) * 100, 1) if eng_rate else 0,
                    "avg_session_duration": round(float(avg_dur), 1) if avg_dur else 0,
                    "bounce_rate": round(float(bounce) * 100, 1) if bounce else 0,
                    "conversions": convs or 0,
                    "conversion_rate": round(convs / sessions * 100, 2) if sessions and convs else 0,
                })

            logger.info(f"GA4 devices: {len(results)} device categories")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 device performance: {e}")
            return []

    def fetch_site_search(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """
        Fetch on-site search terms from ga4_site_search_daily.

        Returns search terms users typed on the website — intent signals.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching GA4 site search terms ({start_date.date()} to {end_date.date()})")

            property_filter = ""
            org_filter = ""
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}

            if self.organization_id:
                org_filter = "AND s.organization_id = :org_id"
                params["org_id"] = self.organization_id

            if customer_ids:
                property_filter = """
                    AND s.property_mapping_id IN (
                        SELECT id FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                    )
                """
                params["customer_ids"] = [str(c) for c in customer_ids]

            rows = self.db.execute(text(f"""
                SELECT
                    s.search_term,
                    SUM(s.event_count) AS total_searches,
                    SUM(s.total_users) AS total_users
                FROM ga4_site_search_daily s
                WHERE s.date >= :start_date
                  AND s.date <= :end_date
                  AND s.search_term IS NOT NULL
                  AND s.search_term != ''
                  {org_filter}
                  {property_filter}
                GROUP BY s.search_term
                ORDER BY SUM(s.event_count) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                term, searches, users = row
                results.append({
                    "search_term": term,
                    "total_searches": searches or 0,
                    "unique_users": users or 0,
                })

            logger.info(f"GA4 site search: {len(results)} search terms")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 site search: {e}")
            return []

    def fetch_landing_page_attribution(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """
        Landing page attribution: join GA4 sessions to CRM admits via call_level_data.

        GA4 gives sessions/bounce per page. call_level_data.landing_page_url links
        to crm_enhancement.gclid to get lead/admit counts per page.
        Returns per-page: sessions, bounce_rate, leads, admits, session_to_lead_rate.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)

            logger.info(f"Fetching landing page attribution ({start_date.date()} to {end_date.date()})")

            property_filter = ""
            org_filter_ga4 = ""
            org_filter_cld = ""
            org_filter_crm = ""
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}

            if self.organization_id:
                org_filter_ga4 = "AND lp.organization_id = :org_id"
                org_filter_cld = "AND cld.organization_id = :org_id"
                org_filter_crm = "AND ce.organization_id = :org_id"
                params["org_id"] = self.organization_id

            if customer_ids:
                property_filter = """
                    AND lp.property_mapping_id IN (
                        SELECT id FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                    )
                """
                params["customer_ids"] = [str(c) for c in customer_ids]

            rows = self.db.execute(text(f"""
                WITH ga4_pages AS (
                    SELECT
                        lp.landing_page,
                        SUM(lp.sessions) AS sessions,
                        AVG(lp.bounce_rate) AS avg_bounce_rate,
                        AVG(lp.engagement_rate) AS avg_engagement_rate,
                        AVG(lp.avg_session_duration) AS avg_session_duration,
                        SUM(lp.conversions) AS ga4_conversions
                    FROM ga4_landing_pages_extended_daily lp
                    WHERE lp.date >= :start_date
                      AND lp.date <= :end_date
                      {org_filter_ga4}
                      {property_filter}
                    GROUP BY lp.landing_page
                    HAVING SUM(lp.sessions) >= 5
                ),
                page_leads AS (
                    SELECT
                        cld.landing_page_url,
                        COUNT(DISTINCT cld.gclid) AS total_leads,
                        COUNT(DISTINCT CASE WHEN ce.vob_verified = true THEN cld.gclid END) AS vob_leads,
                        COUNT(DISTINCT CASE WHEN ce.admitted = true THEN cld.gclid END) AS admits
                    FROM call_level_data cld
                    INNER JOIN crm_enhancement ce ON ce.gclid = cld.gclid
                    WHERE cld.call_datetime >= :start_date
                      AND cld.call_datetime <= :end_date
                      AND cld.landing_page_url IS NOT NULL
                      AND cld.gclid IS NOT NULL
                      {org_filter_cld}
                      {org_filter_crm}
                    GROUP BY cld.landing_page_url
                )
                SELECT
                    gp.landing_page,
                    gp.sessions,
                    gp.avg_bounce_rate,
                    gp.avg_engagement_rate,
                    gp.avg_session_duration,
                    gp.ga4_conversions,
                    COALESCE(pl.total_leads, 0) AS total_leads,
                    COALESCE(pl.vob_leads, 0) AS vob_leads,
                    COALESCE(pl.admits, 0) AS admits
                FROM ga4_pages gp
                LEFT JOIN page_leads pl ON pl.landing_page_url ILIKE '%%' || gp.landing_page || '%%'
                ORDER BY gp.sessions DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                (page, sessions, bounce, engagement, avg_dur, ga4_conv,
                 leads, vob, admits) = row
                sessions = sessions or 0
                leads = leads or 0
                results.append({
                    "landing_page": page,
                    "sessions": sessions,
                    "bounce_rate": round(float(bounce) * 100, 1) if bounce else 0,
                    "engagement_rate": round(float(engagement) * 100, 1) if engagement else 0,
                    "avg_session_duration": round(float(avg_dur), 1) if avg_dur else 0,
                    "ga4_conversions": ga4_conv or 0,
                    "total_leads": leads,
                    "vob_leads": vob or 0,
                    "admits": admits or 0,
                    "session_to_lead_rate": round(leads / sessions * 100, 2) if sessions else 0,
                    "lead_to_admit_rate": round(admits / leads * 100, 1) if leads else 0,
                })

            logger.info(f"Landing page attribution: {len(results)} pages with lead/admit data")
            return results

        except Exception as e:
            logger.warning(f"Error fetching landing page attribution: {e}")
            return []

    def fetch_comprehensive_ga4_data(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Fetch all GA4 data sources in one call.

        Returns a dict suitable for merging into the Claude context.
        """
        result = {}

        landing_pages = self.fetch_landing_page_performance(customer_ids, start_date, end_date)
        if landing_pages:
            result["ga4_landing_pages"] = landing_pages

        traffic = self.fetch_traffic_sources(customer_ids, start_date, end_date)
        if traffic:
            result["ga4_traffic_sources"] = traffic

        devices = self.fetch_device_performance(customer_ids, start_date, end_date)
        if devices:
            result["ga4_devices"] = devices

        site_search = self.fetch_site_search(customer_ids, start_date, end_date)
        if site_search:
            result["ga4_site_search"] = site_search

        if result:
            logger.info(
                f"GA4 data fetched: {len(landing_pages)} pages, "
                f"{len(traffic)} traffic sources, {len(devices)} devices, "
                f"{len(site_search)} search terms"
            )

        return result
