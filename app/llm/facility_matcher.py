"""
Facility/Campaign Name Matcher

Intelligently matches user-provided facility names to actual campaign names
in the database using fuzzy matching and aliases.

NOTE: This module now uses FacilityRegistry as the single source of truth
for facility mappings. The legacy META_ACCOUNT_MAPPINGS is kept for
backward compatibility but will be phased out.
"""

import warnings
from typing import List, Dict, Optional, Tuple
from difflib import SequenceMatcher
from sqlalchemy.orm import Session
from loguru import logger

from app.models.sqlalchemy_models import GoogleAdsData, CampaignPerformance, OrganizationMetaAdsAccount, OrganizationGoogleAdsAccount


def _get_legacy_meta_mappings() -> Dict:
    """
    Get legacy META_ACCOUNT_MAPPINGS with deprecation warning.

    DEPRECATED: Use FacilityRegistry instead for all new code.
    This function exists only for backward compatibility.
    """
    warnings.warn(
        "META_ACCOUNT_MAPPINGS is deprecated. Use FacilityRegistry.find_facility_smart() instead. "
        "This will be removed in a future version.",
        DeprecationWarning,
        stacklevel=2
    )
    return META_ACCOUNT_MAPPINGS


# Legacy hardcoded Meta Ad Account mappings (fallback if database unavailable)
# DEPRECATED: Use FacilityRegistry instead. This is kept for backward compatibility only.
# All new code should use: from app.llm.facility_registry import FacilityRegistry, ABBREVIATION_PRIORITY
META_ACCOUNT_MAPPINGS = {
    "forward recovery": {"account_id": "1364220978822205", "name": "Forward Recovery (CP)"},
    "forward recovery cp": {"account_id": "1364220978822205", "name": "Forward Recovery (CP)"},
    "forwardrecovery": {"account_id": "1364220978822205", "name": "Forward Recovery (CP)"},
    "spark to recovery": {"account_id": "1284034163491080", "name": "Spark to Recovery"},
    "spark": {"account_id": "1284034163491080", "name": "Spark to Recovery"},
    "flagler health": {"account_id": "2015927855912915", "name": "Flagler Health"},
    "better health consulting": {"account_id": "1250649376619953", "name": "Better Health Consulting"},
    "better health": {"account_id": "1250649376619953", "name": "Better Health Consulting"},
    "maple moon": {"account_id": "884809327029900", "name": "Maple Moon"},
    "maple moon recovery": {"account_id": "884809327029900", "name": "Maple Moon"},
    "flagler": {"account_id": "1843906386490440", "name": "Flagler"},
    "flagler health and wellness": {"account_id": "620119587830992", "name": "Flagler Health and Wellness"},
    "stone river": {"account_id": "1353055653031891", "name": "Stone River"},
    "crossroads": {"account_id": "1541014343887377", "name": "Crossroads"},
    "cliffside": {"account_id": "837172225683276", "name": "Cliffside Ad"},
    "cliffside ad": {"account_id": "837172225683276", "name": "Cliffside Ad"},
    "new beginnings": {"account_id": "1331164431785692", "name": "New Beginnings"},
    "forward recovery main": {"account_id": "2910650329120616", "name": "Forward Recovery"},
    "quest behavioral health": {"account_id": "595271280243691", "name": "Quest Behavioral Health"},
    "quest": {"account_id": "595271280243691", "name": "Quest Behavioral Health"},
    "la wellness haven": {"account_id": "823482156921775", "name": "LA Wellness Haven"},
    "wellness haven": {"account_id": "823482156921775", "name": "LA Wellness Haven"},
    "golden road recovery": {"account_id": "1467483301334573", "name": "Golden Road Recovery"},
    "golden road": {"account_id": "1467483301334573", "name": "Golden Road Recovery"},
}


class FacilityMatcher:
    """
    Matches facility names from queries to actual campaign names in database.

    Handles:
    - Fuzzy matching (typos, partial names)
    - Common aliases
    - Case-insensitive matching

    NOTE: This class now uses FacilityRegistry internally as the single source
    of truth. Legacy methods are kept for backward compatibility.
    """

    def __init__(self, db: Session):
        """
        Initialize the facility matcher.

        Args:
            db: SQLAlchemy database session
        """
        self.db = db
        self._campaign_cache = None
        self._meta_account_cache = None
        self._registry = None  # Lazy-loaded FacilityRegistry
        logger.info("FacilityMatcher initialized")

    @property
    def registry(self):
        """Get or create FacilityRegistry instance."""
        if self._registry is None:
            from app.llm.facility_registry import FacilityRegistry
            self._registry = FacilityRegistry.get_instance(self.db)
        return self._registry

    def _get_meta_accounts_from_db(self) -> Dict[str, Dict]:
        """
        Load Meta accounts from database with caching.

        Returns:
            Dict mapping lowercase name variations to account info.
            Falls back to hardcoded META_ACCOUNT_MAPPINGS on error.
        """
        if self._meta_account_cache is not None:
            return self._meta_account_cache

        try:
            accounts = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.is_active == True
            ).all()

            if not accounts:
                logger.warning("No Meta accounts found in database, using hardcoded fallback")
                self._meta_account_cache = META_ACCOUNT_MAPPINGS
                return self._meta_account_cache

            # Build mapping with multiple name variations for fuzzy matching
            mapping = {}
            for acc in accounts:
                account_data = {
                    "account_id": acc.account_id,
                    "name": acc.account_name
                }

                if not acc.account_name:
                    continue

                # Add exact name (lowercase)
                name_lower = acc.account_name.lower()
                mapping[name_lower] = account_data

                # Add normalized version (no spaces/special chars)
                normalized = name_lower.replace(" ", "").replace("-", "").replace("_", "")
                mapping[normalized] = account_data

                # Add common short versions (first two words)
                words = name_lower.split()
                if len(words) >= 2:
                    mapping[" ".join(words[:2])] = account_data
                if len(words) >= 1:
                    mapping[words[0]] = account_data

            # Merge with hardcoded for any manual aliases not in DB
            for key, value in META_ACCOUNT_MAPPINGS.items():
                if key not in mapping:
                    mapping[key] = value

            self._meta_account_cache = mapping
            logger.info(f"Loaded {len(accounts)} Meta accounts from database ({len(mapping)} name variations)")
            return self._meta_account_cache

        except Exception as e:
            logger.error(f"Error loading Meta accounts from DB: {e}, using hardcoded fallback")
            self._meta_account_cache = META_ACCOUNT_MAPPINGS
            return self._meta_account_cache

    def match_facilities(self, facility_names: List[str]) -> List[Dict]:
        """
        Match facility names to campaign IDs and names.

        Returns ALL matching campaigns above the confidence threshold,
        not just the best match.  Also expands results to include every
        campaign that shares the same Google Ads customer_id as a matched
        campaign, so generically-named campaigns like "Competitor Campaign"
        are correctly attributed to the right facility.

        Args:
            facility_names: List of facility names from query

        Returns:
            List of matched campaigns with confidence scores
        """
        if not facility_names:
            return []

        # Get all unique campaigns from database
        campaigns = self._get_all_campaigns()

        # Build customer_id → [all campaigns] index for fast expansion
        customer_campaigns: Dict[int, List[Dict]] = {}
        for c in campaigns:
            cid = c.get('customer_id')
            if cid:
                customer_campaigns.setdefault(cid, []).append(c)

        # Also check OrganizationGoogleAdsAccount so facility names that
        # don't appear in any campaign name can still be resolved via
        # the account's customer_name field.
        try:
            gads_accounts = self.db.query(
                OrganizationGoogleAdsAccount.customer_id,
                OrganizationGoogleAdsAccount.customer_name,
            ).filter(OrganizationGoogleAdsAccount.is_active == True).all()
            account_name_to_customer: Dict[str, int] = {
                a.customer_name.lower(): a.customer_id
                for a in gads_accounts if a.customer_name
            }
        except Exception:
            account_name_to_customer = {}

        matched_campaigns = []
        seen_campaign_ids = set()

        for facility_name in facility_names:
            # 1. Name-based fuzzy match against campaign names
            all_matches = self._find_all_matches(facility_name, campaigns)

            # 2. If no name match, try matching against Google Ads account names
            if not all_matches:
                fname_lower = facility_name.lower()
                for acct_name, cust_id in account_name_to_customer.items():
                    if fname_lower in acct_name or acct_name in fname_lower:
                        for c in customer_campaigns.get(cust_id, []):
                            all_matches.append({**c, 'confidence': 0.85, 'match_type': 'customer_name'})
                        break

            for match in all_matches:
                if match['campaign_id'] not in seen_campaign_ids:
                    matched_campaigns.append(match)
                    seen_campaign_ids.add(match['campaign_id'])

            # 3. Expand: add all other campaigns sharing the same customer_id
            matched_customer_ids = {
                m.get('customer_id') for m in all_matches if m.get('customer_id')
            }
            for cust_id in matched_customer_ids:
                for sibling in customer_campaigns.get(cust_id, []):
                    if sibling['campaign_id'] not in seen_campaign_ids:
                        matched_campaigns.append({
                            **sibling,
                            'confidence': 0.85,
                            'match_type': 'same_account',
                        })
                        seen_campaign_ids.add(sibling['campaign_id'])

        return matched_campaigns

    def _get_all_campaigns(self) -> List[Dict]:
        """
        Get all unique campaigns from database.

        Returns:
            List of campaign dictionaries
        """
        # Cache campaigns to avoid repeated database queries
        if self._campaign_cache is not None:
            return self._campaign_cache

        # Start with known campaigns (using actual IDs from database)
        # Priority order matters - more specific matches first
        # Note: Campaigns with placeholder IDs (0) will be looked up dynamically from DB
        known_campaigns = [
            {'campaign_id': 23224330689, 'campaign_name': 'Flagler_CPTS | Search | 2025'},
            {'campaign_id': 23027192055, 'campaign_name': 'ForwardRecovery|CPTS | Search Campaign'},
            {'campaign_id': 23027192055, 'campaign_name': 'ForwardRecovery'},  # Alias for same campaign
            {'campaign_id': 23027192055, 'campaign_name': 'Forward Recovery'},  # Another alias
            {'campaign_id': 20941867162, 'campaign_name': 'Golden Road Recovery | CPTS'},
            {'campaign_id': 22113903976, 'campaign_name': 'Golden Road Recovery Pmax | CPTS'},
            # Kratom NB - customer_id 3330954191 (Magnified/VP/SA account)
            # campaign_id will be dynamically found from database
        ]

        try:
            # Always fetch from google_ads_data to capture customer_id per campaign
            campaigns = self.db.query(
                GoogleAdsData.campaign_id,
                GoogleAdsData.campaign_name,
                GoogleAdsData.customer_id,
            ).distinct().all()

            # Also try campaign_performance for any campaigns not in google_ads_data
            try:
                cp_campaigns = self.db.query(
                    CampaignPerformance.campaign_id,
                    CampaignPerformance.campaign_name,
                ).distinct().all()
                cp_ids = {c.campaign_id for c in campaigns}
                extra = [c for c in cp_campaigns if c.campaign_id not in cp_ids]
                campaigns = list(campaigns) + extra
            except Exception:
                pass

            db_campaigns = [
                {
                    'campaign_id': c.campaign_id,
                    'campaign_name': c.campaign_name,
                    'customer_id': getattr(c, 'customer_id', None),
                }
                for c in campaigns if c.campaign_name
            ]

            # Merge known campaigns with database campaigns
            all_campaigns = known_campaigns.copy()
            existing_ids = {c['campaign_id'] for c in known_campaigns}

            for campaign in db_campaigns:
                if campaign['campaign_id'] not in existing_ids:
                    all_campaigns.append(campaign)

            self._campaign_cache = all_campaigns

            logger.info(f"Loaded {len(self._campaign_cache)} unique campaigns (including {len(known_campaigns)} known)")
            return self._campaign_cache

        except Exception as e:
            logger.error(f"Error fetching campaigns: {str(e)}, using known campaigns only")
            self._campaign_cache = known_campaigns
            return self._campaign_cache

    def _find_best_match(
        self,
        facility_name: str,
        campaigns: List[Dict]
    ) -> Optional[Dict]:
        """
        Find the best matching campaign for a facility name.

        Args:
            facility_name: Facility name from query
            campaigns: List of campaign dictionaries

        Returns:
            Best match with confidence score, or None
        """
        if not campaigns:
            return None

        # Use FacilityRegistry for smart facility lookup (preferred over hardcoded handling)
        facility_lower = facility_name.lower().strip()

        # Try registry-based smart lookup first (includes abbreviation priority)
        try:
            from app.llm.facility_registry import FacilityRegistry, Platform, ABBREVIATION_PRIORITY

            # Check if this is a known abbreviation
            if facility_lower in ABBREVIATION_PRIORITY:
                canonical = ABBREVIATION_PRIORITY[facility_lower]
                registry = self.registry
                facility_mapping = registry.find_facility(canonical)

                if facility_mapping:
                    mapping, confidence = facility_mapping
                    # Get the first campaign ID for this facility
                    if mapping.google_campaign_ids:
                        return {
                            'campaign_id': mapping.google_campaign_ids[0],
                            'campaign_name': f'{mapping.canonical_name} | Primary Campaign',
                            'matched_name': facility_name,
                            'confidence': 1.0,
                            'match_type': 'registry_abbreviation'
                        }

            # Try smart facility lookup
            result = self.registry.find_facility_smart(facility_name, Platform.GOOGLE)
            if result:
                facility_mapping, confidence = result
                if facility_mapping.google_campaign_ids:
                    logger.info(f"Registry match for '{facility_name}' → '{facility_mapping.canonical_name}'")
                    return {
                        'campaign_id': facility_mapping.google_campaign_ids[0],
                        'campaign_name': f'{facility_mapping.canonical_name} | Primary Campaign',
                        'matched_name': facility_name,
                        'confidence': confidence,
                        'match_type': 'registry'
                    }
        except Exception as e:
            logger.debug(f"Registry lookup failed for '{facility_name}': {e}, falling back to fuzzy matching")

        # Special handling for Kratom NB campaign
        # Campaign is under customer_id 3330954191 (Magnified/VP/SA account)
        # Use fuzzy matching to find the actual campaign since it's in the DB
        if 'kratom' in facility_lower:
            logger.info(f"Special handling for Kratom variant: '{facility_name}'")
            # Find the actual Kratom campaign from database
            for campaign in campaigns:
                if 'kratom' in campaign['campaign_name'].lower():
                    logger.info(f"Found Kratom campaign: {campaign}")
                    return {
                        'campaign_id': campaign['campaign_id'],
                        'campaign_name': campaign['campaign_name'],
                        'matched_name': facility_name,
                        'confidence': 1.0,
                        'match_type': 'exact'
                    }
            # If not found in cache, return None and let customer_id filter handle it
            logger.warning(f"Kratom campaign not found in cache, will rely on customer_id filter")
            return None

        best_match = None
        best_score = 0.0
        threshold = 0.6  # Minimum confidence threshold

        for campaign in campaigns:
            campaign_name = campaign['campaign_name']

            # Calculate similarity score
            score = self._calculate_similarity(facility_name, campaign_name)

            if score > best_score:
                best_score = score
                best_match = {
                    **campaign,
                    'matched_name': facility_name,
                    'confidence': round(score, 2),
                    'match_type': self._determine_match_type(score)
                }

        # Only return if confidence is above threshold
        if best_score >= threshold:
            logger.info(
                f"Matched '{facility_name}' to '{best_match['campaign_name']}' "
                f"(confidence: {best_score:.2f})"
            )
            return best_match

        logger.warning(
            f"No confident match found for '{facility_name}' "
            f"(best score: {best_score:.2f})"
        )
        return None

    def _find_all_matches(
        self,
        facility_name: str,
        campaigns: List[Dict],
        threshold: float = 0.6
    ) -> List[Dict]:
        """
        Find ALL matching campaigns for a facility name above threshold.

        This is the key method for ISS-007 fix - returns ALL campaigns
        that match the search term, not just the single best match.

        Args:
            facility_name: Facility name from query
            campaigns: List of campaign dictionaries
            threshold: Minimum confidence threshold (default 0.6)

        Returns:
            List of all matches above threshold, sorted by confidence
        """
        if not campaigns:
            return []

        facility_lower = facility_name.lower().strip()
        matches = []
        seen_campaign_ids = set()

        for campaign in campaigns:
            campaign_name = campaign['campaign_name']
            campaign_id = campaign['campaign_id']

            # Skip if we've already matched this campaign_id
            if campaign_id in seen_campaign_ids:
                continue

            # Calculate similarity score
            score = self._calculate_similarity(facility_name, campaign_name)

            if score >= threshold:
                matches.append({
                    **campaign,
                    'matched_name': facility_name,
                    'confidence': round(score, 2),
                    'match_type': self._determine_match_type(score)
                })
                seen_campaign_ids.add(campaign_id)

        # Sort by confidence descending
        matches.sort(key=lambda x: x['confidence'], reverse=True)

        if matches:
            logger.info(
                f"Found {len(matches)} campaigns matching '{facility_name}': "
                f"{[m['campaign_name'] for m in matches]}"
            )
        else:
            logger.warning(f"No matches found for '{facility_name}' above threshold {threshold}")

        return matches

    def _calculate_similarity(self, query: str, target: str) -> float:
        """
        Calculate similarity score between query and target strings.

        Uses multiple matching strategies:
        1. Exact match (case-insensitive)
        2. Contains match
        3. Fuzzy match (SequenceMatcher)
        4. Split campaign names by | and match parts (e.g., "ForwardRecovery|CPTS")

        Args:
            query: User's facility name
            target: Campaign name from database

        Returns:
            Similarity score between 0 and 1
        """
        query_lower = query.lower().strip()
        target_lower = target.lower().strip()

        # Normalize: remove spaces/dashes for better matching (e.g., "wellnesshaven" matches "wellness haven")
        query_normalized = query_lower.replace(" ", "").replace("-", "").replace("_", "")
        target_normalized = target_lower.replace(" ", "").replace("-", "").replace("_", "")

        # Split target by | and try matching against each part (e.g., "ForwardRecovery|CPTS" -> ["forwardrecovery", "cpts"])
        target_parts = [part.strip() for part in target_lower.split("|")]
        target_parts_normalized = [part.replace(" ", "").replace("-", "").replace("_", "") for part in target_parts]

        # Exact match
        if query_lower == target_lower:
            return 1.0

        # Normalized exact match (ignoring spaces/dashes)
        if query_normalized == target_normalized:
            return 0.95

        # Check if query matches any part of the campaign name (for names like "ForwardRecovery|CPTS")
        for part_normalized, part_original in zip(target_parts_normalized, target_parts):
            if query_normalized == part_normalized:
                return 0.95
            if query_normalized in part_normalized and len(query_normalized) > 3:
                return 0.9
            if part_normalized in query_normalized and len(part_normalized) > 3:
                return 0.85

        # Normalized contains matching
        if query_normalized in target_normalized:
            return 0.9
        if target_normalized in query_normalized:
            return 0.85

        # Original contains matching (for backwards compatibility)
        if query_lower in target_lower:
            return 0.85
        if target_lower in query_lower:
            return 0.8

        # Fuzzy match using SequenceMatcher (try both original and normalized)
        fuzzy_score = SequenceMatcher(None, query_lower, target_lower).ratio()
        fuzzy_normalized = SequenceMatcher(None, query_normalized, target_normalized).ratio()

        # Also try fuzzy matching against each part of the campaign name
        for part_normalized, part_original in zip(target_parts_normalized, target_parts):
            part_fuzzy = SequenceMatcher(None, query_normalized, part_normalized).ratio()
            fuzzy_normalized = max(fuzzy_normalized, part_fuzzy)

        fuzzy_score = max(fuzzy_score, fuzzy_normalized)

        # Word-level matching (for multi-word names)
        query_words = set(query_lower.split())
        target_words = set(target_lower.split())

        if query_words and target_words:
            word_overlap = len(query_words & target_words) / len(query_words | target_words)
            # Combine fuzzy and word scores
            combined_score = (fuzzy_score * 0.6) + (word_overlap * 0.4)
            return max(fuzzy_score, combined_score)

        return fuzzy_score

    def _determine_match_type(self, score: float) -> str:
        """Determine match type based on confidence score."""
        if score >= 0.95:
            return 'exact'
        elif score >= 0.8:
            return 'high'
        elif score >= 0.6:
            return 'medium'
        else:
            return 'low'

    def search_campaigns(
        self,
        search_term: str,
        limit: int = 10
    ) -> List[Dict]:
        """
        Search for campaigns matching a search term.

        Useful for autocomplete or suggestions.

        Args:
            search_term: Search query
            limit: Maximum results to return

        Returns:
            List of matching campaigns with scores
        """
        campaigns = self._get_all_campaigns()
        scored_campaigns = []

        for campaign in campaigns:
            score = self._calculate_similarity(search_term, campaign['campaign_name'])

            if score >= 0.3:  # Lower threshold for search
                scored_campaigns.append({
                    **campaign,
                    'score': round(score, 2)
                })

        # Sort by score descending
        scored_campaigns.sort(key=lambda x: x['score'], reverse=True)

        return scored_campaigns[:limit]

    def get_all_facility_names(self) -> List[str]:
        """
        Get list of all facility/campaign names.

        Useful for frontend autocomplete.

        Returns:
            List of campaign names
        """
        campaigns = self._get_all_campaigns()
        return [c['campaign_name'] for c in campaigns]

    def match_meta_accounts(self, facility_names: List[str]) -> List[Dict]:
        """
        Match facility names to Meta ad account IDs.

        Now uses database-driven mappings with hardcoded fallback.

        Args:
            facility_names: List of facility names from query

        Returns:
            List of matched Meta accounts with confidence scores
        """
        if not facility_names:
            return []

        # Get accounts from database (with caching)
        account_mappings = self._get_meta_accounts_from_db()

        matched_accounts = []

        for name in facility_names:
            name_lower = name.lower().strip()

            # Direct match in account mappings
            if name_lower in account_mappings:
                matched_accounts.append({
                    **account_mappings[name_lower],
                    "matched_name": name,
                    "confidence": 1.0,
                    "match_type": "exact"
                })
                logger.info(f"Exact Meta match for '{name}': {account_mappings[name_lower]['name']}")
                continue

            # Fuzzy match against all known Meta account names
            best_match = None
            best_score = 0.0

            for key, value in account_mappings.items():
                score = self._calculate_similarity(name_lower, key)
                if score > best_score:
                    best_score = score
                    best_match = {
                        **value,
                        "matched_name": name,
                        "confidence": round(score, 2),
                        "match_type": self._determine_match_type(score)
                    }

            # Only add if confidence is above threshold
            if best_match and best_score >= 0.6:
                matched_accounts.append(best_match)
                logger.info(
                    f"Fuzzy Meta match for '{name}': {best_match['name']} "
                    f"(confidence: {best_score:.2f})"
                )
            else:
                logger.warning(f"No Meta account match found for '{name}'")

        return matched_accounts

    def get_all_meta_accounts(self) -> List[Dict]:
        """
        Get list of all known Meta ad accounts.

        Uses FacilityRegistry as the primary source, with database fallback.

        Returns:
            List of Meta account dictionaries
        """
        try:
            # Use FacilityRegistry as primary source
            from app.llm.facility_registry import Platform
            return self.registry.get_available_accounts_for_parser(Platform.META)
        except Exception as e:
            logger.warning(f"Error getting Meta accounts from registry: {e}")

        # Fallback: Try database
        try:
            accounts = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.is_active == True
            ).all()
            if accounts:
                return [
                    {
                        "account_id": acc.account_id,
                        "name": acc.account_name
                    }
                    for acc in accounts
                ]
        except Exception as e:
            logger.warning(f"Error fetching Meta accounts from DB: {e}")

        # Final fallback to legacy hardcoded mappings
        seen_ids = set()
        accounts = []
        for name, data in META_ACCOUNT_MAPPINGS.items():
            if data["account_id"] not in seen_ids:
                seen_ids.add(data["account_id"])
                accounts.append({
                    "account_id": data["account_id"],
                    "name": data["name"]
                })
        return accounts
