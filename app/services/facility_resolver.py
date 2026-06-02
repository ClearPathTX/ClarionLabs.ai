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
        # CTM tracking-number → facility cache. The key is the formatted
        # phone number as it appears on call_level_data.tracking_number;
        # the value is the owning facility from organization_ctm_tracking_numbers.
        self._tracking_to_facility: Optional[dict[str, str]] = None
        # CTM tracking-SOURCE → facility cache. The key is the
        # `call_level_data.tracking_source` label (e.g. "Epiphany Wellness
        # Centers - Meta"); the value is the owning facility from
        # `ctm_source_facility_mappings`. This is the dimension the Settings
        # facility-mapper actually writes (by source label), distinct from the
        # tracking-NUMBER mapping above. CTM dashboard scoping uses this.
        self._source_to_facility: Optional[dict[str, str]] = None
        # Meta page_id → facility cache. Backed by organization_meta_pages.
        # facility_id (the dimension the Settings "Meta Pages" mapper writes).
        # Meta leadgen leads carry a page_id, so this is the most complete key
        # for scoping the Leads tab (every lead has a page; not all have a
        # campaign). Value is the owning facility; only mapped rows.
        self._meta_page_to_facility: Optional[dict[str, str]] = None
        # GA4 property_mapping_id → facility cache (Epic 12 Phase F). The
        # ga4_*_daily tables key off property_mapping_id (FK to
        # ga4_property_mapping.id); facility ownership lives on
        # organization_ga4_accounts.facility_id, joined by GA4 property id.
        # Value is the owning facility; only mapped (facility_id NOT NULL) rows.
        self._ga4_property_mapping_to_facility: Optional[dict[int, str]] = None
        if prewarmed:
            self._load_account_cache()
            self._load_campaign_cache()
            self._load_lead_source_cache()
            self._load_tracking_cache()
            self._load_source_cache()
            self._load_meta_page_cache()
            self._load_ga4_cache()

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

        # `customer_id` is BIGINT in Postgres but TEXT-keyed in the cache.
        # Cast in Python (not via `::text` in SQL) so the same query works
        # under SQLite (where the `::text` cast collides with SQLAlchemy's
        # `text()` named-param parser — `:text` is treated as a bind).
        google_rows = self.db.execute(
            text(
                """
                SELECT customer_id, facility_id
                FROM organization_google_ads_accounts
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for customer_id, facility_id in google_rows:
            cache[("google", str(customer_id))] = facility_id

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

    def _load_tracking_cache(self) -> None:
        """Load active CTM tracking numbers → facility mapping for the org.

        `call_level_data.tracking_number` carries the formatted phone
        number as written by the CTM sync. We join through the matching
        `organization_ctm_tracking_numbers.phone_number` row to derive
        facility at read time, instead of stamping `call_level_data`
        with a facility column.

        Skip rows where `facility_id IS NULL` — that tracking number
        isn't assigned to a facility yet, so a derivation lookup should
        return None (caller decides how to treat NULL: include in all-
        facilities aggregate, exclude in specific-facility queries).
        """
        cache: dict[str, str] = {}
        rows = self.db.execute(
            text(
                """
                SELECT phone_number, facility_id
                FROM organization_ctm_tracking_numbers
                WHERE organization_id = :org_id
                  AND is_active = true
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for phone_number, facility_id in rows:
            if phone_number:
                cache[phone_number] = facility_id

        self._tracking_to_facility = cache

    def _load_source_cache(self) -> None:
        """Load CTM tracking-SOURCE → facility mapping for the org.

        `call_level_data.tracking_source` carries the source label CTM emits
        (e.g. "Epiphany Wellness Centers - Meta"). The facility assignment is
        written by the Settings facility-mapper into `ctm_source_facility_mappings`
        keyed by (organization_id, tracking_source) — a different dimension from
        the tracking-NUMBER mapping. The CTM dashboard scopes by this.

        Skip rows where facility_id IS NULL (unassigned source → derivation
        returns None: included in all-facilities aggregate, excluded in
        specific-facility queries).
        """
        cache: dict[str, str] = {}
        rows = self.db.execute(
            text(
                """
                SELECT tracking_source, facility_id
                FROM ctm_source_facility_mappings
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for tracking_source, facility_id in rows:
            if tracking_source:
                cache[tracking_source] = facility_id

        self._source_to_facility = cache

    def _load_meta_page_cache(self) -> None:
        """Load Meta page_id → facility mapping for the org.

        Backed by `organization_meta_pages.facility_id` — the dimension the
        Settings "Meta Pages" mapper writes. Meta leadgen leads
        (`organization_meta_leads.page_id`) carry a page id, so this is the
        most complete facility key for the Leads tab. Skip unmapped
        (facility_id IS NULL) rows.
        """
        cache: dict[str, str] = {}
        rows = self.db.execute(
            text(
                """
                SELECT page_id, facility_id
                FROM organization_meta_pages
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for page_id, facility_id in rows:
            if page_id:
                cache[str(page_id)] = facility_id

        self._meta_page_to_facility = cache

    def _load_ga4_cache(self) -> None:
        """Load GA4 property_mapping_id → facility_id for the org (Phase F).

        The ga4_*_daily fact tables filter by `property_mapping_id` (FK to
        ga4_property_mapping.id). Facility ownership is recorded on
        organization_ga4_accounts.facility_id, keyed by the GA4 property id —
        so we join organization_ga4_accounts.property_id ==
        ga4_property_mapping.ga4_property_id (both scoped to the org) to derive
        which property_mapping rows belong to each facility. Skip unmapped
        (facility_id IS NULL) rows — those resolve to None (caller treats as
        include-in-aggregate / exclude-in-specific, same as the CTM cache).
        """
        cache: dict[int, str] = {}
        rows = self.db.execute(
            text(
                """
                SELECT m.id, a.facility_id
                FROM ga4_property_mapping m
                JOIN organization_ga4_accounts a
                  ON a.property_id = m.ga4_property_id
                 AND a.organization_id = m.organization_id
                WHERE m.organization_id = :org_id
                  AND a.facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        for mapping_id, facility_id in rows:
            if mapping_id is not None:
                cache[int(mapping_id)] = facility_id

        self._ga4_property_mapping_to_facility = cache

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

    def resolve_campaign_id_to_facility(
        self, platform: str, campaign_id: str
    ) -> Optional[str]:
        """Resolve a facility from a campaign_id alone (no account_id known).

        Epic 12 Phase D — the anomaly detector carries only (platform,
        campaign_id) on a candidate, not the account. The campaign-override
        cache is keyed (platform, account_id, campaign_id); we scan it for any
        entry matching (platform, campaign_id) and return that facility. This
        only finds CAMPAIGN-LEVEL OVERRIDES — a campaign that lives on a
        facility-owned account (no explicit override) isn't resolvable without
        the account, and returns None (the notification stays org-level, which
        is the safe default). Account-type entities should use
        resolve_account_to_facility directly with the account id.
        """
        if self._campaign_to_facility is None:
            self._load_campaign_cache()
        for (pf, _acct_id, c_id), f_id in (self._campaign_to_facility or {}).items():
            if pf == platform and c_id == campaign_id:
                return f_id
        return None

    def resolve_tracking_number_to_facility(
        self, phone_number: str
    ) -> Optional[str]:
        """Resolve a CTM tracking number (formatted phone) to its facility.

        Used by `app/services/facility_derivation.py::derive_call_facility`
        to derive the facility for `call_level_data` rows at read time.

        Returns None if the tracking number isn't assigned to a facility
        (the mapping row is missing or facility_id IS NULL). Callers in
        all-facilities mode should treat None as "visible"; callers in
        specific-facility mode should treat None as "filtered out".
        """
        if not phone_number:
            return None
        if self._tracking_to_facility is None:
            self._load_tracking_cache()
        return (self._tracking_to_facility or {}).get(phone_number)

    def get_facility_tracking_numbers(
        self, facility_id: str
    ) -> list[str]:
        """Return the formatted phone numbers routed to this facility.

        Used by derivation helpers that need an `IN (...)` filter over
        the facility's CTM tracking numbers (cheaper than a JOIN when
        the facility owns ≤100 numbers — which is the common case).
        """
        if self._tracking_to_facility is None:
            self._load_tracking_cache()
        return [
            phone_number
            for phone_number, f_id in (self._tracking_to_facility or {}).items()
            if f_id == facility_id
        ]

    def get_facility_tracking_sources(
        self, facility_id: str
    ) -> list[str]:
        """Return the CTM tracking-SOURCE labels routed to this facility.

        Backed by `ctm_source_facility_mappings` (the dimension the Settings
        facility-mapper writes). Used by the CTM dashboard to scope
        `call_level_data.tracking_source IN (...)`. Empty list = no sources
        mapped → caller yields zero rows for a specific facility.
        """
        if self._source_to_facility is None:
            self._load_source_cache()
        return [
            source
            for source, f_id in (self._source_to_facility or {}).items()
            if f_id == facility_id
        ]

    def get_facility_meta_pages(
        self, facility_id: str
    ) -> list[str]:
        """Return the Meta page_ids assigned to this facility.

        Backed by `organization_meta_pages` (the Settings "Meta Pages" mapper).
        Used to scope `organization_meta_leads.page_id IN (...)`. Empty list =
        no pages mapped.
        """
        if self._meta_page_to_facility is None:
            self._load_meta_page_cache()
        return [
            page_id
            for page_id, f_id in (self._meta_page_to_facility or {}).items()
            if f_id == facility_id
        ]

    def get_facility_ga4_property_mapping_ids(
        self, facility_id: str
    ) -> list[int]:
        """Return the ga4_property_mapping.id values routed to this facility.

        Epic 12 Phase F — used to scope the /ga4/* dashboard endpoints, whose
        ga4_*_daily fact tables filter by `property_mapping_id`. A facility
        with no GA4 property mapped returns [] (callers apply a zero-rows
        sentinel rather than leaking the org's GA4 data).
        """
        if self._ga4_property_mapping_to_facility is None:
            self._load_ga4_cache()
        return [
            mapping_id
            for mapping_id, f_id in (self._ga4_property_mapping_to_facility or {}).items()
            if f_id == facility_id
        ]

    # ── Reverse view (analyst grounding — Epic 12) ────────────────────────

    def get_org_facility_structure(self) -> list[dict]:
        """Reverse view: each active facility with the data sources mapped to it.

        Built by inverting the already-warmed account / campaign-override /
        lead-source / tracking caches and bucketing by facility_id — no
        extra queries against the mapping tables (one extra SELECT each for
        the facility roster and Meta pages, which aren't cached elsewhere).

        Consumed by the analyst's facility-structure prompt section and the
        ``get_facility_structure`` tool so Clarion can explain what rolls up
        to each facility and do facility-level comparisons.

        Returns an empty list when the org has 0 or 1 facilities — the
        caller decides whether to omit the section / short-circuit the tool.
        Lists of names/numbers are capped so the payload stays compact.
        """
        # Facility roster — single org-scoped query. is_default was dropped
        # in migration 234; org-level attribution is facility_id IS NULL.
        facility_rows = self.db.execute(
            text(
                """
                SELECT id, name
                FROM facilities
                WHERE organization_id = :org_id
                  AND is_active = true
                ORDER BY name
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()
        if len(facility_rows) < 2:
            return []

        # Prime the caches we invert below.
        if self._account_to_facility is None:
            self._load_account_cache()
        if self._campaign_to_facility is None:
            self._load_campaign_cache()
        if self._lead_source_rows is None:
            self._load_lead_source_cache()
        # CTM facility mapping is by tracking SOURCE (ctm_source_facility_mappings),
        # not number — that's the dimension Settings writes and the dashboard
        # scopes by. Report sources so the analyst's roster matches reality.
        if self._source_to_facility is None:
            self._load_source_cache()

        # Meta pages aren't in any cache — small org-scoped lookup.
        meta_page_rows = self.db.execute(
            text(
                """
                SELECT facility_id, page_name
                FROM organization_meta_pages
                WHERE organization_id = :org_id
                  AND facility_id IS NOT NULL
                """
            ),
            {"org_id": self.organization_id},
        ).fetchall()

        _CAP = 25  # keep example lists compact for the prompt / tool payload

        structure: list[dict] = []
        for fac_id, fac_name in facility_rows:
            google_accounts = [
                acct_id
                for (pf, acct_id), f_id in (self._account_to_facility or {}).items()
                if pf == "google" and f_id == fac_id
            ]
            meta_accounts = [
                acct_id
                for (pf, acct_id), f_id in (self._account_to_facility or {}).items()
                if pf == "meta" and f_id == fac_id
            ]
            google_campaign_overrides = sum(
                1
                for (pf, _a, _c), f_id in (self._campaign_to_facility or {}).items()
                if pf == "google" and f_id == fac_id
            )
            meta_campaign_overrides = sum(
                1
                for (pf, _a, _c), f_id in (self._campaign_to_facility or {}).items()
                if pf == "meta" and f_id == fac_id
            )
            ctm_sources = [
                src
                for src, f_id in (self._source_to_facility or {}).items()
                if f_id == fac_id
            ]
            sf_lead_sources = sorted(
                {
                    sv
                    for sv, _ff, _fv, f_id in (self._lead_source_rows or [])
                    if f_id == fac_id
                }
            )
            meta_pages = [pn for f_id, pn in meta_page_rows if f_id == fac_id and pn]

            structure.append(
                {
                    "facility_id": fac_id,
                    "name": fac_name,
                    "google_accounts": google_accounts[:_CAP],
                    "google_account_count": len(google_accounts),
                    "google_campaign_overrides": google_campaign_overrides,
                    "meta_accounts": meta_accounts[:_CAP],
                    "meta_account_count": len(meta_accounts),
                    "meta_campaign_overrides": meta_campaign_overrides,
                    "meta_pages": meta_pages[:_CAP],
                    "meta_page_count": len(meta_pages),
                    "ctm_sources": ctm_sources[:_CAP],
                    "ctm_source_count": len(ctm_sources),
                    "sf_lead_sources": sf_lead_sources[:_CAP],
                    "sf_lead_source_count": len(sf_lead_sources),
                }
            )
        return structure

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
