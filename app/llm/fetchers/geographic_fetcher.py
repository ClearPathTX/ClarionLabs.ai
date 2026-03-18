"""
Geographic Fetcher Mixin.

Provides methods for fetching geographic performance data and
cross-referencing with call origin data.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from loguru import logger


class GeographicFetcherMixin:
    """Mixin providing geographic data fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_geographic_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        customer_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """
        Fetch geographic performance data from the geographic_performance table.

        Returns per-state: impressions, clicks, cost, conversions, CPA.
        Cross-references with call origin data when available.
        """
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching geographic performance data")

            filters = ["g.date >= :start_date", "g.date <= :end_date"]
            params: dict = {"start_date": start_date, "end_date": end_date}

            if getattr(self, 'organization_id', None):
                filters.append("g.organization_id = :org_id")
                params["org_id"] = self.organization_id
            if campaign_ids:
                filters.append("g.campaign_id = ANY(:campaign_ids)")
                params["campaign_ids"] = campaign_ids
            if customer_ids:
                filters.append("g.customer_id = ANY(:customer_ids)")
                params["customer_ids"] = customer_ids

            where_clause = " AND ".join(filters)

            rows = self.db.execute(sa_text(
                "SELECT"
                " g.target_state_name,"
                " g.target_city_name,"
                " SUM(g.impressions) AS impressions,"
                " SUM(g.clicks) AS clicks,"
                " SUM(g.cost_micros) / 1000000.0 AS cost,"
                " SUM(g.conversions) AS conversions,"
                " AVG(g.click_through_rate) AS avg_ctr"
                " FROM geographic_performance g"
                " WHERE " + where_clause +
                " GROUP BY g.target_state_name, g.target_city_name"
                " ORDER BY SUM(g.cost_micros) DESC"
                " LIMIT 50"
            ), params).fetchall()

            results = []
            for row in rows:
                state, city, impressions, clicks, cost, conversions, ctr = row
                cost_val = float(cost) if cost else 0
                conv_val = float(conversions) if conversions else 0

                results.append({
                    "state": state or "Unknown",
                    "city": city or "",
                    "impressions": impressions or 0,
                    "clicks": clicks or 0,
                    "cost": round(cost_val, 2),
                    "conversions": round(conv_val, 2),
                    "ctr": round(float(ctr) * 100, 2) if ctr else 0,
                    "cpa": round(cost_val / conv_val, 2) if conv_val > 0 else None,
                })

            # Cross-reference with call origin data
            # Note: geographic_performance uses full state names (e.g. "Florida")
            # while call_level_data.state may use abbreviations (e.g. "FL").
            # We build a lookup keyed by both formats for robust matching.
            if results:
                call_states = {}
                try:
                    call_params = {"start_date": start_date, "end_date": end_date}
                    org_filter = ""
                    if getattr(self, 'organization_id', None):
                        org_filter = "AND organization_id = :org_id"
                        call_params["org_id"] = self.organization_id
                    call_rows = self.db.execute(sa_text(f"""
                        SELECT state, COUNT(*) as call_count
                        FROM call_level_data
                        WHERE call_datetime >= :start_date
                          AND call_datetime <= :end_date
                          AND state IS NOT NULL
                          {org_filter}
                        GROUP BY state
                    """), call_params).fetchall()
                    # Build lookup keyed by both raw value and upper-cased for case-insensitive matching
                    for r in call_rows:
                        call_states[r[0]] = r[1]
                        call_states[r[0].upper()] = r[1]
                        call_states[r[0].lower()] = r[1]
                except Exception:
                    pass

                # US state name -> abbreviation map for cross-format matching
                state_abbrev = {
                    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
                    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
                    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
                    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
                    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
                    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
                    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
                    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
                    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
                    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
                    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
                    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
                    "wisconsin": "WI", "wyoming": "WY",
                }

                for geo_result in results:
                    state_name = geo_result["state"]
                    # Try direct match first
                    calls = call_states.get(state_name, 0)
                    if not calls:
                        # Try abbreviation lookup (geo has full name, calls have abbreviation)
                        abbrev = state_abbrev.get(state_name.lower(), "")
                        calls = call_states.get(abbrev, 0)
                    if not calls:
                        # Try reverse: geo has abbreviation, calls have full name
                        abbrev_to_name = {v: k for k, v in state_abbrev.items()}
                        full_name = abbrev_to_name.get(state_name.upper(), "")
                        calls = call_states.get(full_name, call_states.get(full_name.title(), 0))
                    geo_result["calls_from_state"] = calls

            logger.info(f"Geographic performance: {len(results)} state/city combinations")
            return results

        except Exception as e:
            logger.error(f"Error fetching geographic performance: {e}")
            self.db.rollback()
            return []
