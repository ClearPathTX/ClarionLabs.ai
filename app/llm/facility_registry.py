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

    # Optional metadata
    is_active: bool = True
    notes: Optional[str] = None

    def has_google_data(self) -> bool:
        """Check if this facility has Google Ads data."""
        return bool(self.google_campaign_ids or self.google_customer_ids)

    def has_meta_data(self) -> bool:
        """Check if this facility has Meta Ads data."""
        return bool(self.meta_account_ids)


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
    Singleton registry for all facility mappings.

    Provides:
    - Facility lookup with fuzzy matching
    - Platform-specific ID retrieval
    - Account list generation for query parsers
    """

    _instance: Optional['FacilityRegistry'] = None
    _lock: threading.Lock = threading.Lock()  # Thread safety for singleton

    @classmethod
    def get_instance(cls, db: Optional[Session] = None) -> 'FacilityRegistry':
        """Get singleton instance of FacilityRegistry (thread-safe).

        Automatically refreshes registry data from DB if TTL has expired.
        """
        # Double-checked locking pattern for thread safety
        if cls._instance is None:
            with cls._lock:
                # Check again inside lock to prevent race condition
                if cls._instance is None:
                    cls._instance = cls(db)
        elif db is not None:
            # Update db session if provided
            cls._instance.db = db
        # Auto-refresh from DB if data is stale
        if cls._instance is not None:
            cls._instance.refresh_if_stale()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        with cls._lock:
            cls._instance = None

    # TTL for registry data reload from DB (15 minutes)
    _REGISTRY_TTL_SECONDS = 900

    def __init__(self, db: Optional[Session] = None, registry_data: Optional[List['FacilityMapping']] = None):
        """
        Initialize the FacilityRegistry.

        Args:
            db: Optional SQLAlchemy database session for loading dynamic data
            registry_data: Optional list of FacilityMapping to use instead of
                           hardcoded FACILITY_REGISTRY_DATA (for testing/DI).
        """
        self.db = db
        self._registry_data_override = registry_data
        self._facilities: Dict[str, FacilityMapping] = {}
        self._variation_index: Dict[str, str] = {}  # variation -> canonical_name
        self._loaded_at: float = 0  # epoch timestamp of last load
        self._load_facilities()
        logger.info(f"FacilityRegistry initialized with {len(self._facilities)} facilities")

    def _is_stale(self) -> bool:
        """Check if the registry data is older than TTL and should be reloaded."""
        return (time.time() - self._loaded_at) > self._REGISTRY_TTL_SECONDS

    def refresh_if_stale(self) -> None:
        """Reload registry data from DB if the TTL has expired."""
        if self._is_stale() and self.db:
            logger.info("[FacilityRegistry] TTL expired, reloading from DB")
            self._facilities.clear()
            self._variation_index.clear()
            self._load_facilities()

    def _load_facilities(self) -> None:
        """
        Load facilities: DB first, hardcoded fallback.

        Strategy:
        1. Try to load from DB (facilities + org google/meta accounts)
        2. Always merge hardcoded FACILITY_REGISTRY_DATA to fill gaps
           (variations, campaign IDs not stored in DB)
        3. Record load timestamp for TTL
        """
        db_loaded = False
        if self.db:
            db_loaded = self._load_from_database()

        # Always layer hardcoded data on top (fills variations, campaign IDs, etc.)
        self._merge_hardcoded_data()

        self._loaded_at = time.time()
        source = "DB + hardcoded" if db_loaded else "hardcoded only"
        logger.info(f"[FacilityRegistry] Loaded {len(self._facilities)} facilities ({source})")

    def _load_from_database(self) -> bool:
        """
        Load facility-to-account mappings from the database.

        Queries:
        - facilities table for facility names
        - organization_google_ads_accounts for Google customer IDs
        - organization_meta_ads_accounts for Meta account IDs

        Returns True if DB data was successfully loaded.
        """
        try:
            from app.models.sqlalchemy_models import (
                Facility as FacilityModel,
                OrganizationGoogleAdsAccount,
                OrganizationMetaAdsAccount,
            )

            # Load all active facilities
            db_facilities = self.db.query(FacilityModel).filter(
                FacilityModel.is_active == True
            ).all()

            if not db_facilities:
                logger.info("[FacilityRegistry] No facilities in DB, using hardcoded only")
                return False

            # Build org_id -> google customer IDs map
            google_rows = self.db.query(OrganizationGoogleAdsAccount).filter(
                OrganizationGoogleAdsAccount.is_active == True
            ).all()
            org_google: Dict[str, List[str]] = {}
            for row in google_rows:
                org_google.setdefault(row.organization_id, []).append(str(row.customer_id))

            # Build org_id -> meta account IDs map
            meta_rows = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.is_active == True
            ).all()
            org_meta: Dict[str, List[str]] = {}
            for row in meta_rows:
                org_meta.setdefault(row.organization_id, []).append(row.account_id)

            # Create FacilityMapping for each DB facility
            for fac in db_facilities:
                canonical_lower = fac.name.lower()
                google_ids = org_google.get(fac.organization_id, [])
                meta_ids = org_meta.get(fac.organization_id, [])

                mapping = FacilityMapping(
                    canonical_name=fac.name,
                    variations=[canonical_lower],  # minimal — hardcoded merge adds full list
                    google_customer_ids=google_ids,
                    meta_account_ids=meta_ids,
                    is_active=fac.is_active,
                )
                self._facilities[canonical_lower] = mapping
                self._variation_index[canonical_lower] = canonical_lower

            logger.info(
                f"[FacilityRegistry] Loaded {len(db_facilities)} facilities from DB "
                f"({len(google_rows)} Google accounts, {len(meta_rows)} Meta accounts)"
            )
            return True

        except Exception as e:
            logger.warning(f"[FacilityRegistry] DB load failed, falling back to hardcoded: {e}")
            return False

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

        Args:
            platform: Platform to get accounts for (GOOGLE or META)

        Returns:
            List of {"name": "...", "account_id": "..."} for the specified platform
        """
        # Build hardcoded ID → canonical_name maps so user-facing names always win
        # over internal DB facility names (e.g. "Wellness Haven" over "Quadrant - Seaside Wellness")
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
                        display_name = hardcoded_meta_names.get(account_id, facility.canonical_name)
                        accounts.append({
                            "name": display_name,
                            "account_id": account_id
                        })
            elif platform_val == Platform.GOOGLE.value:
                # For Google, use customer IDs as account IDs
                for customer_id in facility.google_customer_ids:
                    if customer_id not in seen_ids:
                        seen_ids.add(customer_id)
                        display_name = hardcoded_google_names.get(customer_id, facility.canonical_name)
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
