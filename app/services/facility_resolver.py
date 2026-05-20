"""Facility resolver service (Epic 12 Phase 2.5).

Single entry point that any code path (Phase 3 read tools, Phase 4 sync
workers, the analyst) calls to answer "given this account/campaign/
lead-source identifier, which facility owns it?"

Two construction paths:

  1. FastAPI dependency (per-request, no cross-request bleed):
       resolver = Depends(get_facility_resolver)
     New instance per HTTP request. Lazy population — only loads the
     facets actually queried during the request.

  2. Worker / sync mode (pre-warmed for bulk operations):
       resolver = FacilityResolver.warm_for_org(db, org_id)
     Builds a fully-prewarmed resolver in 3 SELECTs. Used by sync
     workers and migrations to avoid N+1 lookups across thousands of
     rows.

No TTL, no cross-request cache. The previous `FacilityRegistry` pattern
used a 10-minute singleton; this is deliberately not inherited because
admins editing facility assignments in Phase 2b's UI need the change
to reflect immediately on the next request.

Methods consumed by Phase 3 read paths:
  - get_facility_campaign_scope(facility_id, platform) →
      (default_account_ids, override_campaign_ids)
    Tuple used by Phase 3 to splice `WHERE account_id IN … OR
    campaign_id IN …` clauses for shared-account customers.
  - get_facility_lead_source_scope(facility_id) →
      list[(source_value, filter_field, filter_value)]
    Used by Phase 3 SF lead queries to OR together a multi-row source
    filter.

Methods consumed by Phase 4 sync paths:
  - resolve_account_to_facility(platform, account_id)
  - resolve_campaign_to_facility(platform, account_id, campaign_id)
    Override-aware: campaign-level override wins over account default.
  - resolve_lead_source_to_facility(source_value, filter_context)
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db


# Type aliases for clarity
_AccountKey = tuple[str, str]                   # (platform, account_id)
_CampaignKey = tuple[str, str, str]             # (platform, account_id, campaign_id)
_LeadSourceKey = tuple[str, Optional[str], Optional[str]]  # (source_value, filter_field, filter_value)


class FacilityResolver:
    """Resolves data-source identifiers to facility IDs.

    Per-instance caching only — never shared across requests. Two
    construction paths:
      - Lazy (FastAPI Depends): populate caches on first lookup per kind.
      - Eager (warm_for_org): pre-load all 3 kinds in 3 SELECTs.

    All lookup methods are scoped by `self.organization_id` so a single
    resolver instance can't leak across orgs.
    """

    def __init__(self, db: Session, organization_id: str, prewarmed: bool = False):
        self.db = db
        self.organization_id = organization_id
        # Caches use None as "not yet loaded" so we can distinguish that
        # from "loaded but empty" (which is a valid state for orgs with
        # no overrides). Each cache is loaded once, on first access.
        self._account_to_facility: Optional[dict[_AccountKey, str]] = None
        self._campaign_to_facility: Optional[dict[_CampaignKey, str]] = None
        self._lead_source_rows: Optional[list[tuple[str, Optional[str], Optional[str], str]]] = None
        if prewarmed:
            self._load_account_cache()
            self._load_campaign_cache()
            self._load_lead_source_cache()

    # ── Construction ──────────────────────────────────────────────────────

    @classmethod
    def warm_for_org(cls, db: Session, organization_id: str) -> "FacilityResolver":
        """Build a fully-prewarmed resolver in 3 SELECTs.

        Used by sync workers and migrations that will do thousands of
        lookups across a single org. Per-request callers should use the
        FastAPI `get_facility_resolver` dependency instead.
        """
        return cls(db, organization_id, prewarmed=True)

    # ── Lazy cache loaders ────────────────────────────────────────────────

    def _load_account_cache(self) -> None:
        """Load all (platform, account_id) → facility_id mappings for the org.

        Reads from organization_google_ads_accounts and
        organization_meta_ads_accounts. Skips rows where facility_id IS
        NULL (the account has no facility yet — Phase 4 sync paths will
        attribute it on next ingest).
        """
        cache: dict[_AccountKey, str] = {}

        google_rows = self.db.execute(
            text(
                """
                SELECT customer_id::text, facility_id
                FROM organization_google_ads_accounts
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for customer_id, facility_id in google_rows:
            cache[("google", customer_id)] = facility_id

        meta_rows = self.db.execute(
            text(
                """
                SELECT account_id, facility_id
                FROM organization_meta_ads_accounts
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for account_id, facility_id in meta_rows:
            cache[("meta", account_id)] = facility_id

        self._account_to_facility = cache

    def _load_campaign_cache(self) -> None:
        """Load active campaign-level overrides for the org."""
        cache: dict[_CampaignKey, str] = {}

        rows = self.db.execute(
            text(
                """
                SELECT platform, account_id, campaign_id, facility_id
                FROM facility_campaign_overrides
                WHERE organization_id = :org_id
                  AND is_active = true
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for platform, account_id, campaign_id, facility_id in rows:
            cache[(platform, account_id, campaign_id)] = facility_id

        self._campaign_to_facility = cache

    def _load_lead_source_cache(self) -> None:
        """Load active SF lead-source overrides for the org.

        Stored as a list (not a dict) because resolution depends on
        whether filter_field/filter_value match the caller's context —
        which means we iterate looking for the best match per query.
        Order: more-specific (filter present) rows first so they win
        ties.
        """
        rows = self.db.execute(
            text(
                """
                SELECT source_value, filter_field, filter_value, facility_id
                FROM facility_lead_source_overrides
                WHERE organization_id = :org_id
                  AND is_active = true
                ORDER BY (filter_field IS NULL) ASC, source_value
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        self._lead_source_rows = [
            (source_value, filter_field, filter_value, facility_id)
            for source_value, filter_field, filter_value, facility_id in rows
        ]

    # ── Phase 3 read-path methods ─────────────────────────────────────────

    def get_facility_campaign_scope(
        self, facility_id: str, platform: str
    ) -> tuple[list[str], list[str]]:
        """Return (default_account_ids, override_campaign_ids) for a facility.

        - default_account_ids: ad accounts whose `facility_id` IS this
          facility (the account belongs to it).
        - override_campaign_ids: specific campaigns in OTHER accounts
          that have been explicitly assigned to this facility via the
          campaign-override table.

        Phase 3 SQL splices:
            WHERE account_id IN (:default_account_ids)
               OR campaign_id IN (:override_campaign_ids)
        """
        if self._account_to_facility is None:
            self._load_account_cache()
        if self._campaign_to_facility is None:
            self._load_campaign_cache()

        default_accounts = [
            acct_id
            for (pf, acct_id), f_id in (self._account_to_facility or {}).items()
            if pf == platform and f_id == facility_id
        ]
        override_campaigns = [
            campaign_id
            for (pf, _acct_id, campaign_id), f_id in (self._campaign_to_facility or {}).items()
            if pf == platform and f_id == facility_id
        ]
        return default_accounts, override_campaigns

    def get_facility_lead_source_scope(
        self, facility_id: str
    ) -> list[_LeadSourceKey]:
        """Return SF lead-source overrides routing to this facility.

        Each tuple is (source_value, filter_field, filter_value). The
        caller constructs an OR clause:
            WHERE (source_value = $1 AND (filter_field IS NULL
                                           OR get_field(row, filter_field) = $2))
            OR …
        """
        if self._lead_source_rows is None:
            self._load_lead_source_cache()

        return [
            (source_value, filter_field, filter_value)
            for source_value, filter_field, filter_value, f_id in (self._lead_source_rows or [])
            if f_id == facility_id
        ]

    # ── Phase 4 sync-path methods ─────────────────────────────────────────

    def resolve_account_to_facility(
        self, platform: str, account_id: str
    ) -> Optional[str]:
        """Given a platform + account_id, return the owning facility_id.

        Returns None if the account isn't recognized (sync should treat
        as "use org default" — that's the caller's responsibility).
        """
        if self._account_to_facility is None:
            self._load_account_cache()
        return (self._account_to_facility or {}).get((platform, account_id))

    def resolve_campaign_to_facility(
        self, platform: str, account_id: str, campaign_id: str
    ) -> Optional[str]:
        """Override-aware campaign resolution.

        Order:
          1. campaign-level override (if one exists for this campaign).
          2. account-level default (the account's own facility_id).
          3. None — caller falls back to org default.
        """
        if self._campaign_to_facility is None:
            self._load_campaign_cache()
        override = (self._campaign_to_facility or {}).get(
            (platform, account_id, campaign_id)
        )
        if override:
            return override
        return self.resolve_account_to_facility(platform, account_id)

    def resolve_lead_source_to_facility(
        self,
        source_value: str,
        filter_context: Optional[dict[str, str]] = None,
    ) -> Optional[str]:
        """Look up which facility owns this SF lead-source value.

        filter_context (when provided) is a dict like
        `{"utm_campaign": "laguna_promo"}` that disambiguates when a
        single source_value routes differently based on a 2nd field.

        Resolution:
          - Iterate active overrides for the source_value.
          - For each row: if filter_field is set, require filter_context
            to contain that key with the matching value.
          - First match wins (rows ordered most-specific-first by
            _load_lead_source_cache).
        """
        if self._lead_source_rows is None:
            self._load_lead_source_cache()

        ctx = filter_context or {}
        for sv, ff, fv, f_id in self._lead_source_rows or []:
            if sv != source_value:
                continue
            if ff is None:
                # Unconditional row — matches any context.
                return f_id
            # Conditional row — require the field to be in context and equal.
            if ctx.get(ff) == fv:
                return f_id
        return None


def get_facility_resolver(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> FacilityResolver:
    """FastAPI dependency. New per-request resolver instance.

    Lazy population — caches load on first access of each kind. A
    request that only needs account lookups doesn't pay for lead-source
    cache priming.
    """
    return FacilityResolver(db, tenant.org_id, prewarmed=False)
