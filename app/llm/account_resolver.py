"""
Unified Account Resolver for GA4 property resolution.

Replaces duplicated inline subqueries across GA4 fetch methods with a single
cached resolution layer. Resolves organization_id → GA4 property_mapping_ids
via the organization_ga4_accounts → ga4_property_mapping chain.

Resolution chain:
  1. org_id → organization_ga4_accounts (is_active=true) → property_id list
  2. property_ids → ga4_property_mapping.ga4_property_id → mapping id list
  3. Fallback: customer_ids → ga4_property_mapping.google_ads_customer_id → mapping id list
"""

from typing import Dict, List, Optional, Tuple
from sqlalchemy import text
from sqlalchemy.orm import Session
from loguru import logger


class AccountResolver:
    """Resolves org → GA4 property_mapping_ids with per-instance caching."""

    def __init__(self, db: Session, organization_id: Optional[str] = None):
        self.db = db
        self.organization_id = organization_id
        self._property_mapping_ids: Optional[List[int]] = None
        self._account_connections: Optional[List[Dict]] = None

    def get_property_mapping_ids(
        self, customer_ids: Optional[List[int]] = None
    ) -> List[int]:
        """
        Resolve to ga4_property_mapping.id values.

        Primary path: org_id → organization_ga4_accounts → ga4_property_mapping
        Fallback: customer_ids → ga4_property_mapping.google_ads_customer_id
        """
        if self._property_mapping_ids is not None:
            return self._property_mapping_ids

        ids: List[int] = []

        # Primary: org_id → organization_ga4_accounts → ga4_property_mapping
        if self.organization_id:
            try:
                rows = self.db.execute(
                    text("""
                        SELECT pm.id
                        FROM ga4_property_mapping pm
                        JOIN organization_ga4_accounts oga
                          ON pm.ga4_property_id = oga.property_id
                        WHERE oga.organization_id = :org_id
                          AND oga.is_active = true
                          AND pm.is_active = true
                    """),
                    {"org_id": self.organization_id},
                ).fetchall()
                ids = [row[0] for row in rows]
                if ids:
                    logger.debug(
                        f"[AccountResolver] Resolved org {self.organization_id} "
                        f"→ {len(ids)} property_mapping_ids via organization_ga4_accounts"
                    )
            except Exception as exc:
                logger.warning(f"[AccountResolver] org_ga4_accounts lookup failed: {exc}")

        # Fallback: customer_ids → ga4_property_mapping.google_ads_customer_id
        if not ids and customer_ids:
            try:
                rows = self.db.execute(
                    text("""
                        SELECT id
                        FROM ga4_property_mapping
                        WHERE google_ads_customer_id = ANY(:customer_ids)
                          AND is_active = true
                    """),
                    {"customer_ids": [str(c) for c in customer_ids]},
                ).fetchall()
                ids = [row[0] for row in rows]
                if ids:
                    logger.debug(
                        f"[AccountResolver] Resolved {len(customer_ids)} customer_ids "
                        f"→ {len(ids)} property_mapping_ids via google_ads_customer_id fallback"
                    )
            except Exception as exc:
                logger.warning(f"[AccountResolver] customer_id fallback failed: {exc}")

        self._property_mapping_ids = ids
        return ids

    def get_account_connections(self) -> List[Dict]:
        """
        Return the full connection map between Google Ads accounts and GA4 properties.

        Useful for providing Claude with context about which GA4 properties
        correspond to which Google Ads accounts.
        """
        if self._account_connections is not None:
            return self._account_connections

        connections: List[Dict] = []

        if not self.organization_id:
            self._account_connections = connections
            return connections

        try:
            rows = self.db.execute(
                text("""
                    SELECT
                        pm.id AS property_mapping_id,
                        pm.google_ads_customer_id,
                        pm.ga4_property_id,
                        pm.property_name,
                        pm.website_url,
                        oga.property_name AS org_property_name
                    FROM ga4_property_mapping pm
                    JOIN organization_ga4_accounts oga
                      ON pm.ga4_property_id = oga.property_id
                    WHERE oga.organization_id = :org_id
                      AND oga.is_active = true
                      AND pm.is_active = true
                """),
                {"org_id": self.organization_id},
            ).fetchall()

            for row in rows:
                connections.append({
                    "property_mapping_id": row[0],
                    "google_ads_customer_id": row[1],
                    "ga4_property_id": row[2],
                    "property_name": row[3] or row[5],
                    "website_url": row[4],
                })
        except Exception as exc:
            logger.warning(f"[AccountResolver] get_account_connections failed: {exc}")

        self._account_connections = connections
        return connections

    def build_property_filter(
        self,
        alias: str,
        customer_ids: Optional[List[int]] = None,
        params: Optional[Dict] = None,
    ) -> Tuple[str, Dict]:
        """
        Build a SQL WHERE fragment filtering by property_mapping_id.

        Returns (sql_fragment, updated_params) for injection into queries.
        The sql_fragment is empty string if no filter is needed.

        Args:
            alias: Table alias (e.g., "lp", "ts") used in the query
            customer_ids: Fallback customer IDs if org resolution yields nothing
            params: Existing params dict to update (will be mutated)
        """
        if params is None:
            params = {}

        mapping_ids = self.get_property_mapping_ids(customer_ids)

        if not mapping_ids:
            return "", params

        params["_resolver_mapping_ids"] = mapping_ids
        fragment = f"AND {alias}.property_mapping_id = ANY(:_resolver_mapping_ids)"

        return fragment, params
