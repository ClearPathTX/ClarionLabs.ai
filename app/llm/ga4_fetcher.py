"""
GA4 Data Fetcher for AI Analyst.

Queries all 19 GA4 daily tables and joins via ga4_property_mapping to link
GA4 data to organizations and Google Ads accounts. Uses raw SQL since no
SQLAlchemy models exist for GA4 tables.

Property resolution is handled by AccountResolver, which resolves
organization_id → property_mapping_ids via organization_ga4_accounts.
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.orm import Session
from loguru import logger

from app.llm.account_resolver import AccountResolver

_DEFAULT_TZ = "America/New_York"


class GA4DataFetcher:
    """
    Fetches GA4 website analytics data for AI analysis.

    Links GA4 data to organizations via AccountResolver, which resolves
    org_id → property_mapping_ids through organization_ga4_accounts.
    Falls back to google_ads_customer_id matching when no org GA4 accounts exist.
    """

    def __init__(
        self,
        db: Session,
        organization_id: Optional[str] = None,
        resolver: Optional[AccountResolver] = None,
        org_timezone: Optional[str] = None,
    ):
        self.db = db
        self.organization_id = organization_id
        self.org_timezone = org_timezone
        self.resolver = resolver or AccountResolver(db, organization_id)

    def _default_dates(
        self,
        start_date: Optional[datetime],
        end_date: Optional[datetime],
        days: int = 30,
    ):
        """Return (start_date, end_date) with defaults filled in.

        "Today" is anchored to the org's configured timezone so that the
        default lookback window matches what the user means by "last 30
        days" rather than UTC's last 30 days. The helpers downstream
        compare against naive timestamps, so we strip tzinfo before
        returning.
        """
        if not end_date:
            try:
                tz = ZoneInfo(self.org_timezone or _DEFAULT_TZ)
            except ZoneInfoNotFoundError:
                tz = ZoneInfo(_DEFAULT_TZ)
            end_date = datetime.now(tz).replace(tzinfo=None)
        if not start_date:
            start_date = end_date - timedelta(days=days)
        return start_date, end_date

    def _build_filters(
        self,
        alias: str,
        params: dict,
        customer_ids: Optional[List[int]] = None,
    ) -> str:
        """
        Build org_id + property_mapping_id filter fragments.

        Returns SQL fragment string (may be empty). Mutates params dict.
        """
        fragments = ""

        if self.organization_id:
            # Check if table has organization_id column — all GA4 daily tables do
            fragments += f"\n                  AND {alias}.organization_id = :org_id"
            params["org_id"] = self.organization_id

        # Use resolver for property_mapping_id filter
        prop_fragment, params = self.resolver.build_property_filter(
            alias, customer_ids, params
        )
        if prop_fragment:
            fragments += f"\n                  {prop_fragment}"

        return fragments

    # =========================================================================
    # Original 5 methods (refactored to use AccountResolver)
    # =========================================================================

    def fetch_landing_page_performance(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch landing page performance from ga4_landing_pages_extended_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            logger.info(f"Fetching GA4 landing page performance ({start_date.date()} to {end_date.date()})")

            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("lp", params, customer_ids)

            rows = self.db.execute(text(
                "SELECT"
                " lp.landing_page,"
                " SUM(lp.sessions) AS sessions,"
                " SUM(lp.active_users) AS active_users,"
                " SUM(lp.new_users) AS new_users,"
                " SUM(lp.engaged_sessions) AS engaged_sessions,"
                " AVG(lp.engagement_rate) AS avg_engagement_rate,"
                " AVG(lp.avg_session_duration) AS avg_session_duration,"
                " AVG(lp.bounce_rate) AS avg_bounce_rate,"
                " SUM(lp.conversions) AS conversions"
                " FROM ga4_landing_pages_extended_daily lp"
                " WHERE lp.date >= :start_date"
                " AND lp.date <= :end_date"
                " " + filters +
                " GROUP BY lp.landing_page"
                " ORDER BY SUM(lp.sessions) DESC"
                " LIMIT :limit"
            ), params).fetchall()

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
        """Fetch traffic source performance from ga4_traffic_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            logger.info(f"Fetching GA4 traffic sources ({start_date.date()} to {end_date.date()})")

            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("t", params, customer_ids)

            rows = self.db.execute(text(
                "SELECT"
                " t.session_source,"
                " t.session_medium,"
                " t.session_default_channel,"
                " SUM(t.sessions) AS sessions,"
                " SUM(t.active_users) AS active_users,"
                " SUM(t.engaged_sessions) AS engaged_sessions,"
                " AVG(t.engagement_rate) AS avg_engagement_rate,"
                " AVG(t.bounce_rate) AS avg_bounce_rate,"
                " SUM(t.conversions) AS conversions"
                " FROM ga4_traffic_daily t"
                " WHERE t.date >= :start_date"
                " AND t.date <= :end_date"
                " " + filters +
                " GROUP BY t.session_source, t.session_medium, t.session_default_channel"
                " ORDER BY SUM(t.sessions) DESC"
                " LIMIT :limit"
            ), params).fetchall()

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
        """Fetch device category performance from ga4_devices_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            logger.info(f"Fetching GA4 device performance ({start_date.date()} to {end_date.date()})")

            params: dict = {"start_date": start_date, "end_date": end_date}
            filters = self._build_filters("d", params, customer_ids)

            rows = self.db.execute(text(
                "SELECT"
                " d.device_category,"
                " SUM(d.sessions) AS sessions,"
                " SUM(d.active_users) AS active_users,"
                " SUM(d.engaged_sessions) AS engaged_sessions,"
                " AVG(d.engagement_rate) AS avg_engagement_rate,"
                " AVG(d.avg_session_duration) AS avg_session_duration,"
                " AVG(d.bounce_rate) AS avg_bounce_rate,"
                " SUM(d.conversions) AS conversions"
                " FROM ga4_devices_daily d"
                " WHERE d.date >= :start_date"
                " AND d.date <= :end_date"
                " " + filters +
                " GROUP BY d.device_category"
                " ORDER BY SUM(d.sessions) DESC"
            ), params).fetchall()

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
        """Fetch on-site search terms from ga4_site_search_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            logger.info(f"Fetching GA4 site search terms ({start_date.date()} to {end_date.date()})")

            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("s", params, customer_ids)

            rows = self.db.execute(text(
                "SELECT"
                " s.search_term,"
                " SUM(s.event_count) AS total_searches,"
                " SUM(s.total_users) AS total_users"
                " FROM ga4_site_search_daily s"
                " WHERE s.date >= :start_date"
                " AND s.date <= :end_date"
                " AND s.search_term IS NOT NULL"
                " AND s.search_term != ''"
                " " + filters +
                " GROUP BY s.search_term"
                " ORDER BY SUM(s.event_count) DESC"
                " LIMIT :limit"
            ), params).fetchall()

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
        """Landing page attribution: join GA4 sessions to CRM admits via call_level_data."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            logger.info(f"Fetching landing page attribution ({start_date.date()} to {end_date.date()})")

            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            ga4_filters = self._build_filters("lp", params, customer_ids)

            # CRM/CLD org filters (separate aliases)
            org_filter_cld = ""
            org_filter_crm = ""
            if self.organization_id:
                org_filter_cld = "AND cld.organization_id = :org_id"
                org_filter_crm = "AND ce.organization_id = :org_id"

            rows = self.db.execute(text(
                "WITH ga4_pages AS ("
                " SELECT"
                " lp.landing_page,"
                " SUM(lp.sessions) AS sessions,"
                " AVG(lp.bounce_rate) AS avg_bounce_rate,"
                " AVG(lp.engagement_rate) AS avg_engagement_rate,"
                " AVG(lp.avg_session_duration) AS avg_session_duration,"
                " SUM(lp.conversions) AS ga4_conversions"
                " FROM ga4_landing_pages_extended_daily lp"
                " WHERE lp.date >= :start_date"
                " AND lp.date <= :end_date"
                " " + ga4_filters +
                " GROUP BY lp.landing_page"
                " HAVING SUM(lp.sessions) >= 5"
                " ),"
                " page_leads AS ("
                " SELECT"
                " cld.landing_page_url,"
                " COUNT(DISTINCT cld.gclid) AS total_leads,"
                " COUNT(DISTINCT CASE WHEN ce.vob_verified = true THEN cld.gclid END) AS vob_leads,"
                " COUNT(DISTINCT CASE WHEN ce.admitted = true THEN cld.gclid END) AS admits"
                " FROM call_level_data cld"
                " INNER JOIN crm_enhancement ce ON ce.gclid = cld.gclid"
                " WHERE cld.call_datetime >= :start_date"
                " AND cld.call_datetime <= :end_date"
                " AND cld.landing_page_url IS NOT NULL"
                " AND cld.gclid IS NOT NULL"
                " " + org_filter_cld +
                " " + org_filter_crm +
                " GROUP BY cld.landing_page_url"
                " )"
                " SELECT"
                " gp.landing_page,"
                " gp.sessions,"
                " gp.avg_bounce_rate,"
                " gp.avg_engagement_rate,"
                " gp.avg_session_duration,"
                " gp.ga4_conversions,"
                " COALESCE(pl.total_leads, 0) AS total_leads,"
                " COALESCE(pl.vob_leads, 0) AS vob_leads,"
                " COALESCE(pl.admits, 0) AS admits"
                " FROM ga4_pages gp"
                " LEFT JOIN page_leads pl ON pl.landing_page_url ILIKE '%%' || gp.landing_page || '%%'"
                " ORDER BY gp.sessions DESC"
                " LIMIT :limit"
            ), params).fetchall()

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

    # =========================================================================
    # New GA4 fetch methods (15 tables)
    # =========================================================================

    def fetch_summary(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """Fetch daily summary metrics from ga4_summary_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date}
            filters = self._build_filters("s", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    s.date,
                    SUM(s.total_sessions) AS total_sessions,
                    SUM(s.active_users) AS active_users,
                    SUM(s.new_users) AS new_users,
                    SUM(s.total_page_views) AS total_page_views,
                    AVG(s.avg_session_duration) AS avg_session_duration,
                    AVG(s.engagement_rate) AS engagement_rate,
                    AVG(s.bounce_rate) AS bounce_rate,
                    SUM(s.total_conversions) AS total_conversions
                FROM ga4_summary_daily s
                WHERE s.date >= :start_date
                  AND s.date <= :end_date
                  {filters}
                GROUP BY s.date
                ORDER BY s.date DESC
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "date": row[0].isoformat() if row[0] else None,
                    "total_sessions": row[1] or 0,
                    "active_users": row[2] or 0,
                    "new_users": row[3] or 0,
                    "total_page_views": row[4] or 0,
                    "avg_session_duration": round(float(row[5]), 1) if row[5] else 0,
                    "engagement_rate": round(float(row[6]) * 100, 1) if row[6] else 0,
                    "bounce_rate": round(float(row[7]) * 100, 1) if row[7] else 0,
                    "total_conversions": row[8] or 0,
                })

            logger.info(f"GA4 summary: {len(results)} days fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 summary: {e}")
            return []

    def fetch_pages(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch page-level metrics from ga4_pages_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("p", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    p.page_path,
                    p.page_title,
                    SUM(p.screen_page_views) AS page_views,
                    SUM(p.sessions) AS sessions,
                    SUM(p.active_users) AS active_users,
                    AVG(p.bounce_rate) AS bounce_rate,
                    SUM(p.entrances) AS entrances,
                    SUM(p.exits) AS exits
                FROM ga4_pages_daily p
                WHERE p.date >= :start_date
                  AND p.date <= :end_date
                  {filters}
                GROUP BY p.page_path, p.page_title
                ORDER BY SUM(p.screen_page_views) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "page_path": row[0],
                    "page_title": row[1],
                    "page_views": row[2] or 0,
                    "sessions": row[3] or 0,
                    "active_users": row[4] or 0,
                    "bounce_rate": round(float(row[5]) * 100, 1) if row[5] else 0,
                    "entrances": row[6] or 0,
                    "exits": row[7] or 0,
                })

            logger.info(f"GA4 pages: {len(results)} pages fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 pages: {e}")
            return []

    def fetch_geo(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch geographic performance from ga4_geo_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("g", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    g.country,
                    g.region,
                    g.city,
                    SUM(g.sessions) AS sessions,
                    SUM(g.active_users) AS active_users,
                    SUM(g.engaged_sessions) AS engaged_sessions,
                    SUM(g.conversions) AS conversions
                FROM ga4_geo_daily g
                WHERE g.date >= :start_date
                  AND g.date <= :end_date
                  {filters}
                GROUP BY g.country, g.region, g.city
                ORDER BY SUM(g.sessions) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "country": row[0],
                    "region": row[1],
                    "city": row[2],
                    "sessions": row[3] or 0,
                    "active_users": row[4] or 0,
                    "engaged_sessions": row[5] or 0,
                    "conversions": row[6] or 0,
                })

            logger.info(f"GA4 geo: {len(results)} locations fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 geo: {e}")
            return []

    def fetch_events(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch event metrics from ga4_events_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("e", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    e.event_name,
                    e.is_key_event,
                    SUM(e.event_count) AS event_count,
                    SUM(e.total_users) AS total_users,
                    SUM(e.conversions) AS conversions
                FROM ga4_events_daily e
                WHERE e.date >= :start_date
                  AND e.date <= :end_date
                  {filters}
                GROUP BY e.event_name, e.is_key_event
                ORDER BY SUM(e.event_count) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "event_name": row[0],
                    "is_key_event": row[1],
                    "event_count": row[2] or 0,
                    "total_users": row[3] or 0,
                    "conversions": row[4] or 0,
                })

            logger.info(f"GA4 events: {len(results)} event types fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 events: {e}")
            return []

    def fetch_acquisition(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch user acquisition data from ga4_acquisition_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("a", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    a.first_user_source,
                    a.first_user_medium,
                    a.first_user_campaign,
                    a.first_user_channel_group,
                    SUM(a.new_users) AS new_users,
                    SUM(a.engaged_sessions) AS engaged_sessions,
                    AVG(a.engagement_rate) AS engagement_rate,
                    SUM(a.conversions) AS conversions
                FROM ga4_acquisition_daily a
                WHERE a.date >= :start_date
                  AND a.date <= :end_date
                  {filters}
                GROUP BY a.first_user_source, a.first_user_medium, a.first_user_campaign, a.first_user_channel_group
                ORDER BY SUM(a.new_users) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "first_user_source": row[0],
                    "first_user_medium": row[1],
                    "first_user_campaign": row[2],
                    "first_user_channel_group": row[3],
                    "new_users": row[4] or 0,
                    "engaged_sessions": row[5] or 0,
                    "engagement_rate": round(float(row[6]) * 100, 1) if row[6] else 0,
                    "conversions": row[7] or 0,
                })

            logger.info(f"GA4 acquisition: {len(results)} sources fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 acquisition: {e}")
            return []

    def fetch_user_types(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """Fetch new vs returning user metrics from ga4_user_types_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date}
            # ga4_user_types_daily does not have organization_id — filter by property_mapping_id only
            prop_fragment, params = self.resolver.build_property_filter("u", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    u.new_vs_returning,
                    SUM(u.sessions) AS sessions,
                    SUM(u.active_users) AS active_users,
                    SUM(u.engaged_sessions) AS engaged_sessions,
                    AVG(u.engagement_rate) AS engagement_rate,
                    AVG(u.bounce_rate) AS bounce_rate,
                    SUM(u.conversions) AS conversions
                FROM ga4_user_types_daily u
                WHERE u.date >= :start_date
                  AND u.date <= :end_date
                  {prop_fragment}
                GROUP BY u.new_vs_returning
                ORDER BY SUM(u.sessions) DESC
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "new_vs_returning": row[0],
                    "sessions": row[1] or 0,
                    "active_users": row[2] or 0,
                    "engaged_sessions": row[3] or 0,
                    "engagement_rate": round(float(row[4]) * 100, 1) if row[4] else 0,
                    "bounce_rate": round(float(row[5]) * 100, 1) if row[5] else 0,
                    "conversions": row[6] or 0,
                })

            logger.info(f"GA4 user types: {len(results)} segments fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 user types: {e}")
            return []

    def fetch_hourly_patterns(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """Fetch hourly traffic patterns from ga4_hourly_patterns_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date}
            # ga4_hourly_patterns_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("h", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    h.hour,
                    h.day_of_week_name,
                    SUM(h.sessions) AS sessions,
                    SUM(h.active_users) AS active_users,
                    SUM(h.conversions) AS conversions
                FROM ga4_hourly_patterns_daily h
                WHERE h.date >= :start_date
                  AND h.date <= :end_date
                  {prop_fragment}
                GROUP BY h.hour, h.day_of_week_name
                ORDER BY SUM(h.sessions) DESC
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "hour": row[0],
                    "day_of_week": row[1],
                    "sessions": row[2] or 0,
                    "active_users": row[3] or 0,
                    "conversions": row[4] or 0,
                })

            logger.info(f"GA4 hourly patterns: {len(results)} hour/day combinations fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 hourly patterns: {e}")
            return []

    def fetch_scroll_depth(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch scroll depth metrics from ga4_scroll_depth_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            # ga4_scroll_depth_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("sd", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    sd.page_path,
                    sd.percent_scrolled,
                    SUM(sd.event_count) AS event_count,
                    SUM(sd.total_users) AS total_users
                FROM ga4_scroll_depth_daily sd
                WHERE sd.date >= :start_date
                  AND sd.date <= :end_date
                  {prop_fragment}
                GROUP BY sd.page_path, sd.percent_scrolled
                ORDER BY SUM(sd.event_count) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "page_path": row[0],
                    "percent_scrolled": row[1],
                    "event_count": row[2] or 0,
                    "total_users": row[3] or 0,
                })

            logger.info(f"GA4 scroll depth: {len(results)} page/depth combinations fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 scroll depth: {e}")
            return []

    def fetch_file_downloads(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch file download events from ga4_file_downloads_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            # ga4_file_downloads_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("fd", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    fd.file_name,
                    fd.file_extension,
                    fd.page_path,
                    SUM(fd.event_count) AS event_count,
                    SUM(fd.total_users) AS total_users
                FROM ga4_file_downloads_daily fd
                WHERE fd.date >= :start_date
                  AND fd.date <= :end_date
                  {prop_fragment}
                GROUP BY fd.file_name, fd.file_extension, fd.page_path
                ORDER BY SUM(fd.event_count) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "file_name": row[0],
                    "file_extension": row[1],
                    "page_path": row[2],
                    "event_count": row[3] or 0,
                    "total_users": row[4] or 0,
                })

            logger.info(f"GA4 file downloads: {len(results)} files fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 file downloads: {e}")
            return []

    def fetch_outbound_clicks(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch outbound click events from ga4_outbound_clicks_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            # ga4_outbound_clicks_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("oc", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    oc.link_domain,
                    oc.link_url,
                    oc.page_path,
                    SUM(oc.event_count) AS event_count,
                    SUM(oc.total_users) AS total_users
                FROM ga4_outbound_clicks_daily oc
                WHERE oc.date >= :start_date
                  AND oc.date <= :end_date
                  {prop_fragment}
                GROUP BY oc.link_domain, oc.link_url, oc.page_path
                ORDER BY SUM(oc.event_count) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "link_domain": row[0],
                    "link_url": row[1],
                    "page_path": row[2],
                    "event_count": row[3] or 0,
                    "total_users": row[4] or 0,
                })

            logger.info(f"GA4 outbound clicks: {len(results)} links fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 outbound clicks: {e}")
            return []

    def fetch_video_engagement(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch video engagement metrics from ga4_video_engagement_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            # ga4_video_engagement_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("v", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    v.video_title,
                    v.page_path,
                    SUM(v.video_starts) AS video_starts,
                    SUM(v.video_completions) AS video_completions,
                    SUM(v.total_users) AS total_users,
                    AVG(v.avg_video_percent) AS avg_video_percent
                FROM ga4_video_engagement_daily v
                WHERE v.date >= :start_date
                  AND v.date <= :end_date
                  {prop_fragment}
                GROUP BY v.video_title, v.page_path
                ORDER BY SUM(v.video_starts) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "video_title": row[0],
                    "page_path": row[1],
                    "video_starts": row[2] or 0,
                    "video_completions": row[3] or 0,
                    "total_users": row[4] or 0,
                    "avg_video_percent": round(float(row[5]), 1) if row[5] else 0,
                })

            logger.info(f"GA4 video engagement: {len(results)} videos fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 video engagement: {e}")
            return []

    def fetch_content_groups(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch content group metrics from ga4_content_groups_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("cg", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    cg.content_group,
                    cg.content_type,
                    SUM(cg.screen_page_views) AS page_views,
                    SUM(cg.sessions) AS sessions,
                    SUM(cg.conversions) AS conversions
                FROM ga4_content_groups_daily cg
                WHERE cg.date >= :start_date
                  AND cg.date <= :end_date
                  {filters}
                GROUP BY cg.content_group, cg.content_type
                ORDER BY SUM(cg.screen_page_views) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "content_group": row[0],
                    "content_type": row[1],
                    "page_views": row[2] or 0,
                    "sessions": row[3] or 0,
                    "conversions": row[4] or 0,
                })

            logger.info(f"GA4 content groups: {len(results)} groups fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 content groups: {e}")
            return []

    def fetch_languages(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 20,
    ) -> List[Dict]:
        """Fetch language metrics from ga4_languages_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("l", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    l.language,
                    l.language_code,
                    SUM(l.sessions) AS sessions,
                    SUM(l.active_users) AS active_users,
                    SUM(l.conversions) AS conversions
                FROM ga4_languages_daily l
                WHERE l.date >= :start_date
                  AND l.date <= :end_date
                  {filters}
                GROUP BY l.language, l.language_code
                ORDER BY SUM(l.sessions) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "language": row[0],
                    "language_code": row[1],
                    "sessions": row[2] or 0,
                    "active_users": row[3] or 0,
                    "conversions": row[4] or 0,
                })

            logger.info(f"GA4 languages: {len(results)} languages fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 languages: {e}")
            return []

    def fetch_referrers(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[Dict]:
        """Fetch referrer data from ga4_referrers_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            filters = self._build_filters("r", params, customer_ids)

            rows = self.db.execute(text(f"""
                SELECT
                    r.referrer_domain,
                    r.page_referrer,
                    SUM(r.sessions) AS sessions,
                    SUM(r.active_users) AS active_users,
                    SUM(r.conversions) AS conversions
                FROM ga4_referrers_daily r
                WHERE r.date >= :start_date
                  AND r.date <= :end_date
                  {filters}
                GROUP BY r.referrer_domain, r.page_referrer
                ORDER BY SUM(r.sessions) DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "referrer_domain": row[0],
                    "page_referrer": row[1],
                    "sessions": row[2] or 0,
                    "active_users": row[3] or 0,
                    "conversions": row[4] or 0,
                })

            logger.info(f"GA4 referrers: {len(results)} referrers fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 referrers: {e}")
            return []

    def fetch_google_ads_bridge(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch GA4 ↔ Google Ads bridge data from ga4_google_ads_daily."""
        try:
            start_date, end_date = self._default_dates(start_date, end_date)
            params: dict = {"start_date": start_date, "end_date": end_date, "limit": limit}
            # ga4_google_ads_daily does not have organization_id
            prop_fragment, params = self.resolver.build_property_filter("ga", customer_ids, params)

            rows = self.db.execute(text(f"""
                SELECT
                    ga.date,
                    ga.google_ads_campaign_name,
                    ga.google_ads_campaign_id,
                    ga.google_ads_ad_group_name,
                    ga.google_ads_ad_group_id,
                    ga.google_ads_keyword_text,
                    ga.sessions,
                    ga.active_users,
                    ga.engaged_sessions,
                    ga.conversions,
                    ga.google_ads_clicks,
                    ga.google_ads_impressions,
                    ga.google_ads_cost,
                    ga.bounce_rate
                FROM ga4_google_ads_daily ga
                WHERE ga.date >= :start_date
                  AND ga.date <= :end_date
                  {prop_fragment}
                ORDER BY ga.date DESC, ga.sessions DESC
                LIMIT :limit
            """), params).fetchall()

            results = []
            for row in rows:
                results.append({
                    "date": row[0].isoformat() if row[0] else None,
                    "campaign_name": row[1],
                    "campaign_id": row[2],
                    "ad_group_name": row[3],
                    "ad_group_id": row[4],
                    "keyword_text": row[5],
                    "sessions": row[6] or 0,
                    "active_users": row[7] or 0,
                    "engaged_sessions": row[8] or 0,
                    "conversions": row[9] or 0,
                    "clicks": row[10] or 0,
                    "impressions": row[11] or 0,
                    "cost": round(float(row[12]), 2) if row[12] else 0,
                    "bounce_rate": round(float(row[13]) * 100, 1) if row[13] else 0,
                })

            logger.info(f"GA4 Google Ads bridge: {len(results)} rows fetched")
            return results

        except Exception as e:
            logger.warning(f"Error fetching GA4 Google Ads bridge: {e}")
            return []

    # =========================================================================
    # Comprehensive fetch (orchestrator)
    # =========================================================================

    # Map of table keys → (method_name, result_key)
    _TABLE_METHODS = {
        "landing_pages": ("fetch_landing_page_performance", "ga4_landing_pages"),
        "traffic_sources": ("fetch_traffic_sources", "ga4_traffic_sources"),
        "devices": ("fetch_device_performance", "ga4_devices"),
        "site_search": ("fetch_site_search", "ga4_site_search"),
        "landing_page_attribution": ("fetch_landing_page_attribution", "ga4_landing_page_attribution"),
        "summary": ("fetch_summary", "ga4_summary"),
        "pages": ("fetch_pages", "ga4_pages"),
        "geo": ("fetch_geo", "ga4_geo"),
        "events": ("fetch_events", "ga4_events"),
        "acquisition": ("fetch_acquisition", "ga4_acquisition"),
        "user_types": ("fetch_user_types", "ga4_user_types"),
        "hourly_patterns": ("fetch_hourly_patterns", "ga4_hourly_patterns"),
        "scroll_depth": ("fetch_scroll_depth", "ga4_scroll_depth"),
        "file_downloads": ("fetch_file_downloads", "ga4_file_downloads"),
        "outbound_clicks": ("fetch_outbound_clicks", "ga4_outbound_clicks"),
        "video_engagement": ("fetch_video_engagement", "ga4_video_engagement"),
        "content_groups": ("fetch_content_groups", "ga4_content_groups"),
        "languages": ("fetch_languages", "ga4_languages"),
        "referrers": ("fetch_referrers", "ga4_referrers"),
        "google_ads_bridge": ("fetch_google_ads_bridge", "ga4_google_ads_bridge"),
    }

    # Default tables when no specific set is requested
    _DEFAULT_TABLES = ["landing_pages", "traffic_sources", "devices", "site_search", "summary"]

    def fetch_comprehensive_ga4_data(
        self,
        customer_ids: Optional[List[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        tables_needed: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Fetch multiple GA4 data sources in one call.

        Args:
            customer_ids: Google Ads customer IDs for property resolution fallback
            start_date: Start of date range
            end_date: End of date range
            tables_needed: List of table keys to fetch (see _TABLE_METHODS).
                          If None, fetches the default set (original 4 + summary).

        Returns a dict suitable for merging into the Claude context.
        """
        tables = tables_needed or self._DEFAULT_TABLES
        result = {}
        fetched_counts = []

        for table_key in tables:
            if table_key not in self._TABLE_METHODS:
                logger.warning(f"Unknown GA4 table key: {table_key}")
                continue

            method_name, result_key = self._TABLE_METHODS[table_key]
            method = getattr(self, method_name)
            data = method(customer_ids, start_date, end_date)
            if data:
                result[result_key] = data
                fetched_counts.append(f"{result_key}={len(data)}")

        if result:
            logger.info(f"GA4 comprehensive fetch: {', '.join(fetched_counts)}")

        return result
