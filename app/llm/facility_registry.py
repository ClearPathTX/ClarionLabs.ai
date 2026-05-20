"""
Unified Facility Registry - Single source of truth for all facility/account mappings.

Consolidates:
- Meta Ad Account mappings (from facility_matcher.py META_ACCOUNT_MAPPINGS)
- Google Campaign/Account mappings (from query_parser.py KNOWN_CAMPAIGNS, KNOWN_ACCOUNTS)
- Facility name variations for fuzzy matching (from meta_query_parser.py FACILITY_NAME_VARIATIONS)

Usage:
    registry = FacilityRegistry.get_instance(db_session)
    facility = registry.find_facility("forward recovery")
    meta_ids = registry.get_meta_account_ids("Forward Recovery")
    google_ids = registry.get_google_campaign_ids("Forward Recovery")

---------------------------------------------------------------------------
DEFERRED REFACTOR (Epic 12 follow-up — tracked in TECHNICAL_DEBT.md):

  This module is the LEGACY analyst-side facility-resolution path. It pre-dates
  the multi-facility tenancy model (Epic 12) and conflates two concepts:
    1. Ad-account groupings — the actual job this class does (despite its name)
    2. Treatment-center "facility" rows — the new tenancy primitive (Epic 12)

  The Epic 12 substrate introduced `app/services/facility_resolver.py` (the
  per-org DB-driven `FacilityResolver`) which is the canonical replacement
  for tenant orgs. The 7 importers below (call_analysis_api, cross_platform_
  insights, facility_matcher, google_insights, insights_generator, meta_
  insights, smart_query_parser) still use FacilityRegistry because:
    - It carries 15 hardcoded internal-org mappings (lines 78-217) needed
      for the internal admin org (FACILITY_REGISTRY_DATA).
    - It provides fuzzy-name matching that FacilityResolver doesn't yet.
    - The per-org cache + TTL logic is non-trivial to port.

  Migration plan when this is picked up:
    1. Add fuzzy-name matching to FacilityResolver (or extract to a helper).
    2. Migrate the internal-org hardcoded mappings into seed data on the
       `facility_campaign_overrides` table (Phase 2.5b/c primitives).
    3. One-by-one swap consumers from FacilityRegistry -> FacilityResolver.
    4. Delete this file + its 15 hardcoded mappings.

  Estimated effort: 1-2 weeks across the 7 consumer files. Not a blocker
  for Epic 12 shipping — the read paths work today.
---------------------------------------------------------------------------
"""

import re
import time
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Set
from enum import Enum
from difflib import SequenceMatcher
from sqlalchemy.orm import Session
from loguru import logger

from app.core.constants import INTERNAL_ORG_ID


class Platform(Enum):
    """Advertising platform types."""
    GOOGLE = "google"
    META = "meta"
    BOTH = "both"


@dataclass
class FacilityMapping:
    """Complete mapping for a single facility across all platforms."""
    canonical_name: str  # e.g., "Forward Recovery"
    variations: List[str] = field(default_factory=list)  # e.g., ["forward recovery", "fr", "fwd recovery"]

    # Google Ads identifiers
    google_customer_ids: List[str] = field(default_factory=list)  # Account-level IDs
    google_campaign_ids: List[int] = field(default_factory=list)  # Campaign-level IDs

    # Meta Ads identifiers
    meta_account_ids: List[str] = field(default_factory=list)  # e.g., ["1364220978822205"]

    # GA4 identifiers
    ga4_property_ids: List[str] = field(default_factory=list)  # GA4 property IDs from organization_ga4_accounts

    # Optional metadata
    is_active: bool = True
    notes: Optional[str] = None

    def has_google_data(self) -> bool:
        """Check if this facility has Google Ads data."""
        return bool(self.google_campaign_ids or self.google_customer_ids)

    def has_meta_data(self) -> bool:
        """Check if this facility has Meta Ads data."""
        return bool(self.meta_account_ids)

    def has_ga4_data(self) -> bool:
        """Check if this facility has GA4 property connections."""
        return bool(self.ga4_property_ids)


# =============================================================================
# CONSOLIDATED FACILITY DATA
# =============================================================================
# This is the single source of truth for all facility mappings.
# Data consolidated from:
# - facility_matcher.py META_ACCOUNT_MAPPINGS
# - query_parser.py KNOWN_CAMPAIGNS, KNOWN_ACCOUNTS
# - meta_query_parser.py FACILITY_NAME_VARIATIONS

FACILITY_REGISTRY_DATA: List[FacilityMapping] = [
    FacilityMapping(
        canonical_name="Forward Recovery",
        variations=[
            "forward recovery", "forwardrecovery", "forward-recovery",
            "forward_recovery", "fwd recovery", "fr", "forward reovery",
            "forward recovery cp", "forward recovery main"
        ],
        google_customer_ids=["4505060346"],
        google_campaign_ids=[23027192055, 17389923009, 17389923006, 17389923003, 17810381443],  # CPTS + legacy S|FR campaigns
        meta_account_ids=["1364220978822205", "2910650329120616"],
    ),
    FacilityMapping(
        canonical_name="Flagler",
        variations=[
            "flagler", "flaggler", "flager", "flaglar", "fhw",
            "flagler health", "flagler wellness", "flagler health and wellness",
            "flagler_cpts", "flagler cpts"
        ],
        google_customer_ids=["5700925913", "9149218445"],
        google_campaign_ids=[22481697740, 23224330689, 22433802200, 22557113227, 23079167941],  # Main Flagler + CPTS + NonBranded + Mental Health
        meta_account_ids=["2015927855912915", "1843906386490440", "620119587830992"],
    ),
    FacilityMapping(
        canonical_name="Golden Road Recovery",
        variations=[
            "golden road", "goldenroad", "golden-road", "gr recovery",
            "golden road recovery", "golden_road"
        ],
        google_customer_ids=["4777502421"],
        google_campaign_ids=[20941867162, 22734031656, 22729992654, 22733863878, 22739979973, 22735582955],  # CPTS + Search campaigns
        meta_account_ids=["1467483301334573"],
    ),
    FacilityMapping(
        canonical_name="Wellness Haven",
        variations=[
            "wellness haven", "wellnesshaven", "wellness-haven",
            "la wellness haven", "la wellness", "lawellness",
            "wellness haven la"
        ],
        google_customer_ids=["3362544966"],
        google_campaign_ids=[22396777377, 22687149356, 23388542847],  # Leads-Search CPTS, Target Audience, Competitor
        meta_account_ids=["823482156921775"],
    ),
    FacilityMapping(
        canonical_name="Maple Moon",
        variations=[
            "maple moon", "maplemoon", "maple-moon", "mm recovery",
            "maple moon recovery"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["884809327029900"],
    ),
    FacilityMapping(
        canonical_name="Spark to Recovery",
        variations=[
            "spark to recovery", "sparktorecovery", "spark recovery",
            "s2r", "spark"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["1284034163491080"],
    ),
    FacilityMapping(
        canonical_name="Stone River",
        variations=[
            "stone river", "stoneriver", "stone-river", "sr recovery"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["1353055653031891"],
    ),
    FacilityMapping(
        canonical_name="Crossroads",
        variations=[
            "crossroads", "cross roads", "cross-roads", "crossroad"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["1541014343887377"],
    ),
    FacilityMapping(
        canonical_name="Cliffside",
        variations=[
            "cliffside", "cliff side", "cliff-side", "cliffside ad"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["837172225683276"],
    ),
    FacilityMapping(
        canonical_name="New Beginnings",
        variations=[
            "new beginnings", "newbeginnings", "new-beginnings", "nb recovery"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["1331164431785692"],
    ),
    FacilityMapping(
        canonical_name="Quest Behavioral Health",
        variations=[
            "quest", "quest behavioral", "quest health",
            "quest behavioral health"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["595271280243691"],
    ),
    FacilityMapping(
        canonical_name="Better Health Consulting",
        variations=[
            "better health", "betterhealth", "better-health", "bhc",
            "better health consulting"
        ],
        google_customer_ids=[],
        google_campaign_ids=[],
        meta_account_ids=["1250649376619953"],
    ),
    # Google-only accounts (from query_parser.py KNOWN_ACCOUNTS)
    FacilityMapping(
        canonical_name="Magnified",
        variations=[
            "magnified", "vp account", "sa account", "kratom"
        ],
        google_customer_ids=["3330954191"],
        google_campaign_ids=[],
        meta_account_ids=[],
    ),
    FacilityMapping(
        canonical_name="CPTS Search",
        variations=[
            "cpts search", "cpts search account", "cpts"
        ],
        google_customer_ids=["7525788799"],
        google_campaign_ids=[],
        meta_account_ids=[],
    ),
]


# =============================================================================
# ABBREVIATION PRIORITY MAPPINGS
# =============================================================================
# Short abbreviations (2-4 chars) that should have priority matching.
# These override fuzzy matching to prevent false positives from short strings.
# Order of matching: abbreviation priority → variation index → fuzzy matching

ABBREVIATION_PRIORITY: Dict[str, str] = {
    # Two-letter abbreviations (highest priority - must be exact)
    "fr": "Forward Recovery",
    "gr": "Golden Road Recovery",
    "mm": "Maple Moon",
    "sr": "Stone River",
    "nb": "New Beginnings",
    "wh": "Wellness Haven",

    # Three-letter abbreviations
    "fwd": "Forward Recovery",
    "bhc": "Better Health Consulting",
    "fhw": "Flagler",
    "s2r": "Spark to Recovery",

    # Common short variations that need exact matching
    "spark": "Spark to Recovery",
    "golden": "Golden Road Recovery",
    "quest": "Quest Behavioral Health",
    "maple": "Maple Moon",
    "stone": "Stone River",
    "wellness": "Wellness Haven",
    "cliffside": "Cliffside",
    "crossroads": "Crossroads",
    "flagler": "Flagler",
    "forward": "Forward Recovery",
}


class FacilityRegistry:
    """
    Per-org registry for ad account mappings.

    NOTE: "Facility" in this class's naming is a historical artifact. It refers
    to ad account groupings (Google Ads customer IDs, Meta ad account IDs), NOT
    the power-dialer ``facilities`` table (treatment centers with NPI codes).
    A rename to AccountRegistry is planned but deferred due to 20+ consumer files.

    For SaaS organizations: builds mappings dynamically from
    organization_google_ads_accounts + organization_meta_ads_accounts.
    For internal/admin org: uses hardcoded FACILITY_REGISTRY_DATA fallback.

    The ``organizations`` table is the source of truth for account groupings.
    The ``facilities`` table is NEVER queried by this class.

    Provides:
    - Account lookup with fuzzy matching
    - Platform-specific ID retrieval
    - Account list generation for query parsers (org-scoped, no data leakage)
    """

    # Per-org cache: org_id (or "_global") -> FacilityRegistry instance
    _instances: Dict[str, 'FacilityRegistry'] = {}
    _lock: threading.Lock = threading.Lock()

    # Internal org sentinel — facilities under this org use hardcoded mappings.
    # Sourced from app/core/constants.py so the literal stays in one place.
    _INTERNAL_ORG: str = INTERNAL_ORG_ID

    @classmethod
    def get_instance(cls, db: Optional[Session] = None, organization_id: Optional[str] = None) -> 'FacilityRegistry':
        """Get per-org instance of FacilityRegistry (thread-safe).

        Args:
            db: SQLAlchemy session for DB-backed loading.
            organization_id: SaaS org UUID. When provided, returns a registry
                scoped exclusively to that org's linked accounts. Pass None
                to get the global/admin registry (hardcoded data only).
        """
        cache_key = str(organization_id) if organization_id else "_global"

        with cls._lock:
            instance = cls._instances.get(cache_key)
            if instance is None:
                instance = cls(db, organization_id=organization_id)
                cls._instances[cache_key] = instance
            elif db is not None:
                instance.db = db  # update session while holding the lock

        instance.refresh_if_stale()
        return instance

    @classmethod
    def reset_instance(cls, organization_id: Optional[str] = None) -> None:
        """Reset cached instance(s).

        Args:
            organization_id: If provided, reset only that org's instance.
                             If None, reset all instances (e.g., for testing).
        """
        with cls._lock:
            if organization_id is None:
                cls._instances.clear()
            else:
                cls._instances.pop(str(organization_id), None)

    # TTL for registry data reload from DB (10 minutes)
    _REGISTRY_TTL_SECONDS = 600

    def __init__(
        self,
        db: Optional[Session] = None,
        registry_data: Optional[List['FacilityMapping']] = None,
        organization_id: Optional[str] = None,
    ):
        """
        Initialize the FacilityRegistry.

        Args:
            db: Optional SQLAlchemy database session for loading dynamic data
            registry_data: Optional list of FacilityMapping to use instead of
                           hardcoded FACILITY_REGISTRY_DATA (for testing/DI).
            organization_id: SaaS org UUID for per-org scoping. None = global.
        """
        self.db = db
        self.organization_id = str(organization_id) if organization_id else None
        self._registry_data_override = registry_data
        self._facilities: Dict[str, FacilityMapping] = {}
        self._variation_index: Dict[str, str] = {}  # variation -> canonical_name
        # Maps ad account IDs to their platform-specific display names
        # (e.g., OrganizationMetaAdsAccount.account_name, OrganizationGoogleAdsAccount.customer_name)
        self._account_display_names: Dict[str, str] = {}
        self._loaded_at: float = 0  # epoch timestamp of last load
        self._load_facilities()
        logger.info(f"FacilityRegistry initialized with {len(self._facilities)} facilities "
                    f"(org={self.organization_id or 'global'})")

    def _is_stale(self) -> bool:
        """Check if the registry data is older than TTL and should be reloaded."""
        return (time.time() - self._loaded_at) > self._REGISTRY_TTL_SECONDS

    def refresh_if_stale(self) -> None:
        """Reload registry data from DB if the TTL has expired."""
        if self._is_stale() and self.db:
            logger.info("[FacilityRegistry] TTL expired, reloading from DB")
            self._facilities.clear()
            self._variation_index.clear()
            self._account_display_names.clear()
            self._load_facilities()

    def _load_facilities(self) -> None:
        """
        Load facilities: DB first, hardcoded fallback.

        Strategy:
        - SaaS org (organization_id set, not internal sentinel):
          Load exclusively from DB (org's linked Google/Meta accounts).
          Hardcoded data is NOT merged — avoids data leakage between orgs.
          Falls back to hardcoded only if DB returns nothing.
        - Global/internal org (organization_id=None or sentinel):
          Load from DB then merge hardcoded FACILITY_REGISTRY_DATA on top
          (fills variations, campaign IDs not stored in DB).
        """
        _is_saas_org = (
            self.organization_id is not None
            and self.organization_id != self._INTERNAL_ORG
        )

        db_loaded = False
        if self.db:
            db_loaded = self._load_from_database()

        if _is_saas_org and db_loaded:
            # Pure DB-driven: no hardcoded data mixed in for SaaS orgs
            source = "DB (org-scoped)"
        else:
            # Global / internal org: merge hardcoded data to fill gaps
            self._merge_hardcoded_data()
            source = "DB + hardcoded" if db_loaded else "hardcoded only"

        self._loaded_at = time.time()
        logger.info(f"[FacilityRegistry] Loaded {len(self._facilities)} facilities ({source})")

    def _load_from_database(self) -> bool:
        """
        Load facility-to-account mappings from the database.

        Routes to the appropriate loader based on org context:
        - SaaS org: _load_saas_org_from_database() — org-scoped, no cross-tenant data
        - Global/internal: loads all facilities + maps by organization_id

        Returns True if DB data was successfully loaded.
        """
        try:
            from app.models.sqlalchemy_models import (
                Organization,
                OrganizationGoogleAdsAccount,
                OrganizationMetaAdsAccount,
                OrganizationGA4Account,
            )

            # SaaS org path: build registry from org's linked accounts only
            _is_saas_org = (
                self.organization_id is not None
                and self.organization_id != self._INTERNAL_ORG
            )
            if _is_saas_org:
                return self._load_saas_org_from_database(
                    OrganizationGoogleAdsAccount, OrganizationMetaAdsAccount, OrganizationGA4Account
                )

            # Global/internal org path: load all organizations + map to ad accounts.
            # Uses the organizations table (NOT the facilities table, which is
            # power-dialer-only and has no relationship to ad accounts).
            db_orgs = self.db.query(Organization).filter(
                Organization.status == 'active'
            ).all()

            if not db_orgs:
                logger.info("[FacilityRegistry] No active organizations in DB, using hardcoded only")
                return False

            # Build org_id → google customer IDs map, excluding internal org
            google_rows = self.db.query(OrganizationGoogleAdsAccount).filter(
                OrganizationGoogleAdsAccount.is_active == True,
                OrganizationGoogleAdsAccount.organization_id != self._INTERNAL_ORG,
            ).all()
            org_google: Dict[str, List[str]] = {}
            for row in google_rows:
                org_google.setdefault(str(row.organization_id), []).append(str(row.customer_id))
                # Store platform-specific display name for account
                if row.customer_name:
                    self._account_display_names[str(row.customer_id)] = row.customer_name

            # Build org_id → meta account IDs map (same internal-org exclusion)
            meta_rows = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.is_active == True,
                OrganizationMetaAdsAccount.organization_id != self._INTERNAL_ORG,
            ).all()
            org_meta: Dict[str, List[str]] = {}
            for row in meta_rows:
                org_meta.setdefault(str(row.organization_id), []).append(str(row.account_id))
                # Store platform-specific display name for account
                if row.account_name:
                    self._account_display_names[str(row.account_id)] = row.account_name

            # Build org_id → GA4 property IDs map
            ga4_rows = self.db.query(OrganizationGA4Account).filter(
                OrganizationGA4Account.is_active == True,
                OrganizationGA4Account.organization_id != self._INTERNAL_ORG,
            ).all()
            org_ga4: Dict[str, List[str]] = {}
            for row in ga4_rows:
                org_ga4.setdefault(str(row.organization_id), []).append(str(row.property_id))

            # Create FacilityMapping for each organization (keyed by org name)
            for org in db_orgs:
                canonical_lower = org.name.lower().strip()
                google_ids = org_google.get(str(org.id), [])
                meta_ids = org_meta.get(str(org.id), [])
                ga4_ids = org_ga4.get(str(org.id), [])

                mapping = FacilityMapping(
                    canonical_name=org.name,
                    variations=[canonical_lower],  # minimal — hardcoded merge adds full list
                    google_customer_ids=google_ids,
                    meta_account_ids=meta_ids,
                    ga4_property_ids=ga4_ids,
                    is_active=True,
                )
                self._facilities[canonical_lower] = mapping
                self._variation_index[canonical_lower] = canonical_lower

            logger.info(
                f"[FacilityRegistry] Loaded {len(db_orgs)} organizations from DB "
                f"({len(google_rows)} Google accounts, {len(meta_rows)} Meta accounts, {len(ga4_rows)} GA4 properties)"
            )
            return True

        except Exception as e:
            logger.warning(f"[FacilityRegistry] DB load failed, falling back to hardcoded: {e}")
            return False

    def _load_saas_org_from_database(
        self,
        GoogleAdsAccount,
        MetaAdsAccountModel,
        GA4AccountModel=None,
    ) -> bool:
        """
        Build per-org registry using organizations.name as the canonical
        facility name, with all linked Google + Meta accounts grouped under it.

        Uses organizations.name (not ad-platform display names) as the
        authoritative canonical name — it is managed through the SaaS admin UI
        and is independent of whatever labels the ad APIs happen to return.

        One org = one FacilityMapping. No fuzzy grouping between account names.

        Returns True if the org exists and has at least one linked account.
        """
        from app.models.sqlalchemy_models import Organization

        org = self.db.query(Organization).filter(
            Organization.id == self.organization_id
        ).first()

        if not org:
            logger.warning(
                f"[FacilityRegistry] Org {self.organization_id} not found in organizations table"
            )
            return False

        google_rows = self.db.query(GoogleAdsAccount).filter(
            GoogleAdsAccount.organization_id == self.organization_id,
            GoogleAdsAccount.is_active == True,
        ).all()

        meta_rows = self.db.query(MetaAdsAccountModel).filter(
            MetaAdsAccountModel.organization_id == self.organization_id,
            MetaAdsAccountModel.is_active == True,
        ).all()

        ga4_rows = []
        if GA4AccountModel:
            ga4_rows = self.db.query(GA4AccountModel).filter(
                GA4AccountModel.organization_id == self.organization_id,
                GA4AccountModel.is_active == True,
            ).all()

        if not google_rows and not meta_rows and not ga4_rows:
            # A SaaS org with zero connections is a successful (empty) DB load,
            # not a failure. Returning True prevents _load_facilities() from
            # falling back to _merge_hardcoded_data(), which would leak the
            # global FACILITY_REGISTRY_DATA (other tenants' account IDs) to
            # this org.
            logger.info(
                f"[FacilityRegistry] No active accounts for org {self.organization_id} ({org.name})"
            )
            return True

        canonical_name = org.name
        canonical_lower = canonical_name.lower().strip()
        google_ids = [str(row.customer_id) for row in google_rows]
        meta_ids = [str(row.account_id) for row in meta_rows]
        ga4_ids = [str(row.property_id) for row in ga4_rows]

        # Store platform-specific display names for each ad account
        for row in google_rows:
            if row.customer_name:
                self._account_display_names[str(row.customer_id)] = row.customer_name
        for row in meta_rows:
            if row.account_name:
                self._account_display_names[str(row.account_id)] = row.account_name

        variations = self._derive_name_variations(canonical_name, org.slug or "")

        mapping = FacilityMapping(
            canonical_name=canonical_name,
            variations=variations,
            google_customer_ids=google_ids,
            google_campaign_ids=[],  # campaign IDs resolved at query time from campaign_performance
            meta_account_ids=meta_ids,
            ga4_property_ids=ga4_ids,
        )

        self._facilities[canonical_lower] = mapping
        for v in variations:
            vl = v.lower().strip()
            self._variation_index[vl] = canonical_lower
            normalized = vl.replace(" ", "").replace("-", "").replace("_", "")
            self._variation_index[normalized] = canonical_lower

        logger.info(
            f"[FacilityRegistry] Org {self.organization_id} → '{canonical_name}': "
            f"{len(google_ids)} Google account(s), {len(meta_ids)} Meta account(s)"
        )
        return True

    @staticmethod
    def _derive_name_variations(name: str, slug: str = "") -> List[str]:
        """
        Generate search variations from an organization name + URL slug.

        Produces:
        - Lowercase name                  ("wellness haven")
        - No-space concatenation          ("wellnesshaven")
        - Hyphenated form                 ("wellness-haven")
        - Slug-derived forms              (from organizations.slug)
        - Initials for multi-word names   ("wh" for "Wellness Haven")

        Deliberately minimal — avoids aggressive word-stripping that could
        create false collisions across tenants (e.g. "recovery" alone).
        """
        name_lower = name.lower().strip()
        words = name_lower.split()

        seen: set = set()
        result: List[str] = []

        def add(v: str) -> None:
            v = v.strip()
            if v and v not in seen:
                seen.add(v)
                result.append(v)

        add(name_lower)                         # "wellness haven"
        add(name_lower.replace(" ", ""))        # "wellnesshaven"
        add(name_lower.replace(" ", "-"))       # "wellness-haven"

        if slug:
            slug_lower = slug.lower().strip()
            add(slug_lower)                     # from organizations.slug
            add(slug_lower.replace("-", " "))   # slug with spaces restored

        # Initials — only for 2+ word names (1-letter initials are too ambiguous)
        if len(words) >= 2:
            add("".join(w[0] for w in words if w))  # "wh"

        return result

    def _merge_hardcoded_data(self) -> None:
        """
        Merge hardcoded FACILITY_REGISTRY_DATA into the registry.

        If registry_data was injected via __init__ (for testing), uses that
        instead of the module-level FACILITY_REGISTRY_DATA.

        For each facility:
        - If already loaded from DB, merge variations + campaign IDs
        - If not in DB, add it as a new entry
        """
        source = self._registry_data_override if self._registry_data_override is not None else FACILITY_REGISTRY_DATA
        for facility in source:
            canonical_lower = facility.canonical_name.lower()

            if canonical_lower in self._facilities:
                # Merge: add any hardcoded IDs / variations not already present
                existing = self._facilities[canonical_lower]

                for v in facility.variations:
                    if v not in existing.variations:
                        existing.variations.append(v)

                for cid in facility.google_customer_ids:
                    if cid not in existing.google_customer_ids:
                        existing.google_customer_ids.append(cid)

                for cid in facility.google_campaign_ids:
                    if cid not in existing.google_campaign_ids:
                        existing.google_campaign_ids.append(cid)

                for mid in facility.meta_account_ids:
                    if mid not in existing.meta_account_ids:
                        existing.meta_account_ids.append(mid)
            else:
                # Not in DB — add the full hardcoded entry
                self._facilities[canonical_lower] = facility

            # Index all variations for fast lookup
            target = self._facilities[canonical_lower]
            for variation in target.variations:
                variation_lower = variation.lower().strip()
                self._variation_index[variation_lower] = canonical_lower
                normalized = variation_lower.replace(" ", "").replace("-", "").replace("_", "")
                self._variation_index[normalized] = canonical_lower

    def find_facility(
        self,
        query: str,
        platform: Optional[Platform] = None,
        min_confidence: float = 0.6
    ) -> Optional[Tuple[FacilityMapping, float]]:
        """
        Find facility by name with fuzzy matching.

        Args:
            query: Facility name to search for
            platform: Optional platform filter (only return facilities with data for this platform)
            min_confidence: Minimum confidence score (0.0-1.0)

        Returns:
            Tuple of (FacilityMapping, confidence_score) or None
        """
        query_lower = query.lower().strip()
        query_normalized = query_lower.replace(" ", "").replace("-", "").replace("_", "")

        # 1. Exact match in variation index
        if query_lower in self._variation_index:
            canonical = self._variation_index[query_lower]
            facility = self._facilities[canonical]
            if self._matches_platform(facility, platform):
                return (facility, 1.0)

        # 2. Normalized exact match
        if query_normalized in self._variation_index:
            canonical = self._variation_index[query_normalized]
            facility = self._facilities[canonical]
            if self._matches_platform(facility, platform):
                return (facility, 0.95)

        # 3. Fuzzy matching
        best_match = None
        best_score = 0.0

        for canonical_lower, facility in self._facilities.items():
            if not self._matches_platform(facility, platform):
                continue

            # Check canonical name
            score = self._calculate_similarity(query_lower, canonical_lower)
            if score > best_score:
                best_score = score
                best_match = facility

            # Check all variations
            for variation in facility.variations:
                variation_lower = variation.lower()
                score = self._calculate_similarity(query_lower, variation_lower)
                if score > best_score:
                    best_score = score
                    best_match = facility

        if best_match and best_score >= min_confidence:
            return (best_match, best_score)

        return None

    def find_facility_by_abbreviation(self, query: str) -> Optional[FacilityMapping]:
        """
        Fast lookup for known abbreviations before fuzzy matching.

        Args:
            query: Potential abbreviation (e.g., "GR", "FR", "s2r")

        Returns:
            FacilityMapping if abbreviation matches, None otherwise
        """
        query_lower = query.lower().strip()

        # Check priority abbreviations first
        if query_lower in ABBREVIATION_PRIORITY:
            canonical_name = ABBREVIATION_PRIORITY[query_lower]
            canonical_lower = canonical_name.lower()
            if canonical_lower in self._facilities:
                return self._facilities[canonical_lower]

        return None

    def find_facility_smart(
        self,
        query: str,
        platform: Optional[Platform] = None,
        min_confidence: float = 0.6
    ) -> Optional[Tuple[FacilityMapping, float]]:
        """
        Smart facility lookup with abbreviation priority.

        Order of matching:
        1. Abbreviation priority lookup (exact) - returns 1.0 confidence
        2. Variation index (exact) - returns 1.0 confidence
        3. Fuzzy matching (fallback) - returns calculated confidence

        Args:
            query: Facility name or abbreviation to search for
            platform: Optional platform filter
            min_confidence: Minimum confidence for fuzzy matching

        Returns:
            Tuple of (FacilityMapping, confidence_score) or None
        """
        # 1. Try abbreviation priority first (highest priority)
        abbrev_match = self.find_facility_by_abbreviation(query)
        if abbrev_match and self._matches_platform(abbrev_match, platform):
            logger.debug(f"Abbreviation match: '{query}' → '{abbrev_match.canonical_name}'")
            return (abbrev_match, 1.0)  # Perfect confidence for abbreviation match

        # 2. Fall back to standard find_facility logic
        return self.find_facility(query, platform, min_confidence)

    def _matches_platform(self, facility: FacilityMapping, platform: Optional[Platform]) -> bool:
        """Check if facility has data for the specified platform."""
        if platform is None:
            return True
        if platform == Platform.GOOGLE:
            return facility.has_google_data()
        if platform == Platform.META:
            return facility.has_meta_data()
        if platform == Platform.BOTH:
            return facility.has_google_data() and facility.has_meta_data()
        return True

    def _calculate_similarity(self, query: str, target: str) -> float:
        """Calculate similarity score between two strings."""
        query_lower = query.lower().strip()
        target_lower = target.lower().strip()

        # Exact match
        if query_lower == target_lower:
            return 1.0

        # Normalized exact match
        query_norm = query_lower.replace(" ", "").replace("-", "").replace("_", "")
        target_norm = target_lower.replace(" ", "").replace("-", "").replace("_", "")
        if query_norm == target_norm:
            return 0.95

        # Contains match
        if query_norm in target_norm or target_norm in query_norm:
            return 0.85

        # Fuzzy match
        return SequenceMatcher(None, query_norm, target_norm).ratio()

    def get_meta_account_ids(self, canonical_name: str) -> List[str]:
        """Get Meta account IDs for a facility."""
        canonical_lower = canonical_name.lower()
        if canonical_lower in self._facilities:
            return self._facilities[canonical_lower].meta_account_ids

        # Try to find by variation
        if canonical_lower in self._variation_index:
            actual_canonical = self._variation_index[canonical_lower]
            return self._facilities[actual_canonical].meta_account_ids

        return []

    def get_google_campaign_ids(self, canonical_name: str) -> List[int]:
        """Get Google campaign IDs for a facility."""
        canonical_lower = canonical_name.lower()
        if canonical_lower in self._facilities:
            return self._facilities[canonical_lower].google_campaign_ids

        # Try to find by variation
        if canonical_lower in self._variation_index:
            actual_canonical = self._variation_index[canonical_lower]
            return self._facilities[actual_canonical].google_campaign_ids

        return []

    def get_google_customer_ids(self, canonical_name: str) -> List[str]:
        """Get Google customer IDs for a facility."""
        canonical_lower = canonical_name.lower()
        if canonical_lower in self._facilities:
            return self._facilities[canonical_lower].google_customer_ids

        # Try to find by variation
        if canonical_lower in self._variation_index:
            actual_canonical = self._variation_index[canonical_lower]
            return self._facilities[actual_canonical].google_customer_ids

        return []

    def get_all_facilities(self, platform: Optional[Platform] = None) -> List[FacilityMapping]:
        """Get all facilities, optionally filtered by platform."""
        facilities = list(self._facilities.values())

        if platform is not None:
            facilities = [f for f in facilities if self._matches_platform(f, platform)]

        return facilities

    def get_available_accounts_for_parser(self, platform: Platform) -> List[Dict[str, str]]:
        """
        Get accounts formatted for SmartQueryParser.

        Returns platform-specific ad account names when available
        (OrganizationMetaAdsAccount.account_name / OrganizationGoogleAdsAccount.customer_name).
        Falls back to hardcoded canonical names for the internal org, then to org name.

        Args:
            platform: Platform to get accounts for (GOOGLE or META)

        Returns:
            List of {"name": "...", "account_id": "..."} for the specified platform
        """
        # Build hardcoded ID → canonical_name maps so hardcoded names win for internal org
        src = self._registry_data_override or FACILITY_REGISTRY_DATA
        hardcoded_google_names: Dict[str, str] = {}  # customer_id → canonical_name
        hardcoded_meta_names: Dict[str, str] = {}    # account_id  → canonical_name
        for hc in src:
            for cid in hc.google_customer_ids:
                hardcoded_google_names[cid] = hc.canonical_name
            for mid in hc.meta_account_ids:
                hardcoded_meta_names[mid] = hc.canonical_name

        accounts = []
        seen_ids: Set[str] = set()

        # Compare by value so callers using either Platform enum class work correctly
        platform_val = platform.value if hasattr(platform, "value") else str(platform)

        for facility in self._facilities.values():
            if platform_val == Platform.META.value:
                for account_id in facility.meta_account_ids:
                    if account_id not in seen_ids:
                        seen_ids.add(account_id)
                        # Priority: DB account_name > hardcoded name > org name
                        display_name = (
                            self._account_display_names.get(account_id)
                            or hardcoded_meta_names.get(account_id)
                            or facility.canonical_name
                        )
                        accounts.append({
                            "name": display_name,
                            "account_id": account_id
                        })
            elif platform_val == Platform.GOOGLE.value:
                # For Google, use customer IDs as account IDs
                for customer_id in facility.google_customer_ids:
                    if customer_id not in seen_ids:
                        seen_ids.add(customer_id)
                        # Priority: DB customer_name > hardcoded name > org name
                        display_name = (
                            self._account_display_names.get(customer_id)
                            or hardcoded_google_names.get(customer_id)
                            or facility.canonical_name
                        )
                        accounts.append({
                            "name": display_name,
                            "account_id": customer_id
                        })
                # Also include campaign IDs as a separate entry if no customer ID
                if not facility.google_customer_ids:
                    for campaign_id in facility.google_campaign_ids:
                        campaign_id_str = str(campaign_id)
                        if campaign_id_str not in seen_ids:
                            seen_ids.add(campaign_id_str)
                            accounts.append({
                                "name": facility.canonical_name,
                                "account_id": campaign_id_str
                            })

        return accounts

    def get_facility_by_meta_account_id(self, account_id: str) -> Optional[FacilityMapping]:
        """Find facility by Meta account ID."""
        for facility in self._facilities.values():
            if account_id in facility.meta_account_ids:
                return facility
        return None

    def get_facility_by_google_campaign_id(self, campaign_id: int) -> Optional[FacilityMapping]:
        """Find facility by Google campaign ID."""
        for facility in self._facilities.values():
            if campaign_id in facility.google_campaign_ids:
                return facility
        return None

    def get_facility_by_google_customer_id(self, customer_id: str) -> Optional[FacilityMapping]:
        """Find facility by Google customer ID."""
        for facility in self._facilities.values():
            if customer_id in facility.google_customer_ids:
                return facility
        return None

    def find_facilities_in_text(self, text: str) -> List[str]:
        """
        Extract facility names mentioned in free-form text.

        Scans the input text for any known facility names or variations
        registered in this registry. Returns canonical facility names.

        This replaces the regex-based extract_facilities() from the legacy
        QueryParser with a data-driven approach using the registry's
        known facility names and variations.

        Args:
            text: Free-form text (e.g., user query) to scan for facility mentions

        Returns:
            List of canonical facility names found in the text
        """
        if not text:
            return []

        text_lower = text.lower()
        text_normalized = text_lower.replace("-", " ").replace("_", " ")
        found: Dict[str, float] = {}  # canonical_name -> best match score

        for variation_lower, canonical_lower in self._variation_index.items():
            facility = self._facilities[canonical_lower]
            canonical_name = facility.canonical_name

            # Skip very short variations (< 3 chars) to avoid false positives
            if len(variation_lower) < 3:
                continue

            # Check if variation appears in the text using word boundary matching
            # This prevents "forward" matching inside "straightforward"
            pattern = r'\b' + re.escape(variation_lower) + r'\b'
            if re.search(pattern, text_lower) or re.search(pattern, text_normalized):
                # Track the longest/best match per facility
                current_score = found.get(canonical_name, 0)
                if len(variation_lower) > current_score:
                    found[canonical_name] = len(variation_lower)

        # Return canonical names sorted by match quality (longest match first)
        return sorted(found.keys(), key=lambda k: found[k], reverse=True)
