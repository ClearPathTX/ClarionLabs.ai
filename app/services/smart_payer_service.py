"""
Smart Payer Matching Service for B.E.N.

Uses Stedi's Search Payers API to find the correct trading partner IDs.
This ensures we always use valid, up-to-date payer IDs from Stedi's network.

Features:
- Real-time payer search via Stedi API
- State-based filtering
- Eligibility check support filtering
- Caching to reduce API calls
"""

from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass, field
from loguru import logger
import httpx
import os
import re
from datetime import datetime, timedelta


# Member ID patterns: (regex, payer_name_keyword, confidence_boost)
# Used to identify likely payer from member ID format alone.
MEMBER_ID_PATTERNS: List[Tuple[str, str, int]] = [
    # Medicare MBI: 1 digit, 1 alpha (not S/L/O/I/B/Z), 1 digit, 1 alpha-or-digit, 1 alpha, 1 digit,
    #               1 alpha-or-digit, 1 alpha-or-digit, 2 digits  (e.g. 1EG4-TE5-MK72)
    (r"^[1-9][AC-HJ-NP-RT-Y]\d[AC-HJ-NP-RT-Y0-9][AC-HJ-NP-RT-Y]\d[AC-HJ-NP-RT-Y0-9]{2}\d{2}$", "medicare", 60),
    # UnitedHealthcare: 9-digit all-numeric OR starts with U + alphanumeric
    (r"^\d{9}$", "united", 40),
    (r"^U[A-Z0-9]{6,11}$", "united", 50),
    # Aetna: starts with W
    (r"^W[A-Z0-9]{7,11}$", "aetna", 55),
    # Cigna: starts with U (lower priority than UHC)
    (r"^U\d{9}$", "cigna", 35),
    # BCBS: alpha prefix (1-3 chars) + 8-12 digits  e.g. EXX60039831201, XYZ123456789
    (r"^[A-Z]{1,3}\d{8,12}$", "blue cross", 45),
    # Humana: starts with H
    (r"^H[0-9]{8,10}$", "humana", 50),
    # Medicaid: typically all-numeric, 8-14 digits
    (r"^\d{8,14}$", "medicaid", 25),
]


@dataclass
class PayerInfo:
    """Payer information from Stedi."""
    id: str  # Stedi trading partner ID (e.g., "QDTRP")
    name: str  # Display name (e.g., "Blue Cross Blue Shield of Texas")
    aliases: List[str] = field(default_factory=list)  # Alternative names/IDs
    states: List[str] = field(default_factory=list)  # Operating states
    supports_eligibility: bool = True
    primary_payer_id: str = ""  # Primary EDI payer ID (e.g., "G84980")
    confidence_score: int = 0  # 0-100: how confident we are this is the right payer


class StediPayerCache:
    """Simple cache for Stedi payer search results."""

    def __init__(self, ttl_minutes: int = 60):
        self.ttl = timedelta(minutes=ttl_minutes)
        self._cache: Dict[str, tuple[datetime, Any]] = {}

    def get(self, key: str) -> Optional[Any]:
        if key in self._cache:
            timestamp, value = self._cache[key]
            if datetime.now() - timestamp < self.ttl:
                return value
            del self._cache[key]
        return None

    def set(self, key: str, value: Any):
        self._cache[key] = (datetime.now(), value)

    def clear(self):
        self._cache.clear()


class SmartPayerService:
    """
    Smart payer matching service using Stedi's Search Payers API.

    Provides real-time payer search with the correct Stedi trading partner IDs.
    """

    STEDI_API_BASE = "https://healthcare.us.stedi.com/2024-04-01"

    def __init__(self):
        self.api_key = os.getenv("STEDI_API_KEY", "")
        self.cache = StediPayerCache(ttl_minutes=60)

        if not self.api_key:
            logger.warning("STEDI_API_KEY not set - payer search will fail")

    def _get_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Key {self.api_key}",
            "Content-Type": "application/json",
        }

    async def search_payers_async(
        self,
        query: str,
        state: Optional[str] = None,
        limit: int = 20,
    ) -> List[PayerInfo]:
        """
        Search for payers via Stedi API (async version).

        Args:
            query: Search term (e.g., "Blue Shield", "Aetna")
            state: Two-letter state code to filter by
            limit: Maximum results (10-100)

        Returns:
            List of PayerInfo with valid Stedi trading partner IDs
        """
        cache_key = f"{query.lower()}:{state or 'all'}:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            logger.debug(f"Cache hit for payer search: {query}")
            return cached

        params = {
            "query": query,
            "pageSize": min(limit, 100),
            "eligibilityCheck": "SUPPORTED",  # Only return payers that support eligibility
        }

        if state:
            params["operatingStates"] = state.upper()

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{self.STEDI_API_BASE}/payers/search",
                    headers=self._get_headers(),
                    params=params,
                )

                if response.status_code != 200:
                    logger.error(f"Stedi payer search failed: {response.status_code} - {response.text}")
                    return self._get_fallback_payers(query, state)

                data = response.json()
                payers = self._parse_payer_response(data)

                self.cache.set(cache_key, payers)
                logger.info(f"Stedi payer search: '{query}' returned {len(payers)} results")
                return payers

        except Exception as e:
            logger.error(f"Stedi payer search error: {e}")
            return self._get_fallback_payers(query, state)

    def _score_payers(
        self,
        payers: List[PayerInfo],
        state: Optional[str],
        member_id: Optional[str],
    ) -> List[PayerInfo]:
        """
        Score and sort payers by confidence. Higher score = better match.

        Scoring:
          +40  payer operates in the patient's state
          +25  payer is the only state-specific result (unambiguous)
          +50  member ID matches payer's known pattern
        """
        if not state and not member_id:
            return payers

        state_upper = state.upper() if state else None

        # Pre-compute member ID pattern match once
        member_id_boosts: Dict[str, int] = {}
        if member_id:
            member_id_clean = member_id.strip().upper()
            for pattern, keyword, boost in MEMBER_ID_PATTERNS:
                if re.match(pattern, member_id_clean, re.IGNORECASE):
                    for payer in payers:
                        if keyword in payer.name.lower() or any(keyword in a.lower() for a in payer.aliases):
                            member_id_boosts[payer.id] = max(member_id_boosts.get(payer.id, 0), boost)

        # Count how many state-specific payers exist (for "only one" bonus)
        state_specific_count = sum(1 for p in payers if state_upper and state_upper in p.states) if state_upper else 0

        scored = []
        for payer in payers:
            score = 0
            if state_upper and state_upper in payer.states:
                score += 40
                if state_specific_count == 1:
                    score += 25  # Unambiguous state match
            if payer.id in member_id_boosts:
                score += member_id_boosts[payer.id]
            payer.confidence_score = score
            scored.append(payer)

        scored.sort(key=lambda p: p.confidence_score, reverse=True)

        # If member ID was provided and only 1 result came back, it's unambiguous — boost to auto-select
        if member_id and len(scored) == 1:
            scored[0].confidence_score = max(scored[0].confidence_score, 70)

        return scored

    def suggest_payers_for_member_id(
        self,
        member_id: str,
        state: Optional[str] = None,
    ) -> List[PayerInfo]:
        """
        Suggest payers based on member ID pattern alone.

        Returns payers whose known member ID patterns match the given ID,
        optionally filtered/boosted by state.
        """
        member_id_clean = member_id.strip().upper()
        matched_keywords: List[str] = []

        for pattern, keyword, _boost in MEMBER_ID_PATTERNS:
            if re.match(pattern, member_id_clean, re.IGNORECASE):
                if keyword not in matched_keywords:
                    matched_keywords.append(keyword)

        if not matched_keywords:
            return []

        results: Dict[str, PayerInfo] = {}
        for keyword in matched_keywords:
            payers = self.search_payers(keyword, state=state, limit=10)
            for p in payers:
                if p.id not in results:
                    results[p.id] = p

        return self._score_payers(list(results.values()), state, member_id)

    def search_payers(
        self,
        query: str,
        state: Optional[str] = None,
        member_id: Optional[str] = None,
        limit: int = 20,
    ) -> List[PayerInfo]:
        """
        Search for payers via Stedi API (sync version).

        Results are scored and sorted by confidence when state or member_id provided:
          - State-specific payers ranked above national ones
          - Member ID pattern matches ranked highest

        Returns:
            List of PayerInfo sorted by confidence_score descending
        """
        cache_key = f"{query.lower()}:{state or 'all'}:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            logger.debug(f"Cache hit for payer search: {query}")
            payers = cached
        else:
            params = {
                "query": query,
                "pageSize": min(limit, 100),
                "eligibilityCheck": "SUPPORTED",
            }

            if state:
                params["operatingStates"] = state.upper()

            try:
                with httpx.Client(timeout=10.0) as client:
                    response = client.get(
                        f"{self.STEDI_API_BASE}/payers/search",
                        headers=self._get_headers(),
                        params=params,
                    )

                    if response.status_code != 200:
                        logger.error(f"Stedi payer search failed: {response.status_code} - {response.text}")
                        payers = self._get_fallback_payers(query, state)
                    else:
                        data = response.json()
                        payers = self._parse_payer_response(data)
                        self.cache.set(cache_key, payers)
                        logger.info(f"Stedi payer search: '{query}' returned {len(payers)} results")

            except Exception as e:
                logger.error(f"Stedi payer search error: {e}")
                payers = self._get_fallback_payers(query, state)

        return self._score_payers(payers, state, member_id)

    def _parse_payer_response(self, data: Dict) -> List[PayerInfo]:
        """Parse Stedi API response into PayerInfo objects."""
        payers = []

        items = data.get("items", [])
        for item in items:
            # Payer data is nested under "payer" key
            payer_data = item.get("payer", {})
            if not payer_data:
                continue

            # Check if eligibility is supported
            transaction_support = payer_data.get("transactionSupport", {})
            eligibility_status = transaction_support.get("eligibilityCheck", "")
            if eligibility_status != "SUPPORTED":
                continue

            payer = PayerInfo(
                id=payer_data.get("stediId", ""),  # This is the Stedi trading partner ID
                name=payer_data.get("displayName", ""),
                aliases=payer_data.get("aliases", []),
                states=payer_data.get("operatingStates", []),
                supports_eligibility=True,
                primary_payer_id=payer_data.get("primaryPayerId", ""),
            )
            payers.append(payer)

        return payers

    def _get_fallback_payers(self, query: str, state: Optional[str] = None) -> List[PayerInfo]:
        """
        Return common payers as fallback when API fails.
        These are hardcoded with known Stedi IDs from their documentation.
        """
        fallback_payers = [
            # Major national payers with known Stedi IDs
            PayerInfo(id="SKDLN", name="Aetna", states=[], supports_eligibility=True),
            PayerInfo(id="CTTGH", name="Cigna", states=[], supports_eligibility=True),
            PayerInfo(id="EMFYE", name="UnitedHealthcare", states=[], supports_eligibility=True),
            PayerInfo(id="ZCJQD", name="Humana", states=[], supports_eligibility=True),
            # BCBS by state
            PayerInfo(id="QDTRP", name="Blue Cross Blue Shield of Texas", states=["TX"], supports_eligibility=True),
            PayerInfo(id="DTQAZ", name="Blue Cross Blue Shield of Illinois", states=["IL"], supports_eligibility=True),
            PayerInfo(id="UPICO", name="Blue Cross Blue Shield of North Carolina", states=["NC"], supports_eligibility=True),
        ]

        query_lower = query.lower()
        filtered = [p for p in fallback_payers if query_lower in p.name.lower()]

        if state:
            state_upper = state.upper()
            # Prioritize state-specific payers
            filtered.sort(key=lambda p: 0 if state_upper in p.states else 1)

        return filtered if filtered else fallback_payers

    def get_all_payers(self, limit: int = 50) -> List[PayerInfo]:
        """
        Get common payers for initial dropdown.
        Searches for common payer names to populate dropdown.
        """
        cache_key = f"all_payers:{limit}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Search for common payers
        common_searches = ["blue cross", "aetna", "cigna", "united", "humana", "kaiser", "anthem"]
        all_payers: Dict[str, PayerInfo] = {}

        for search in common_searches:
            try:
                payers = self.search_payers(search, limit=10)
                for payer in payers:
                    if payer.id not in all_payers:
                        all_payers[payer.id] = payer
            except Exception as e:
                logger.error(f"Error fetching payers for '{search}': {e}")

        result = sorted(all_payers.values(), key=lambda p: p.name)[:limit]
        self.cache.set(cache_key, result)
        return result

    def get_payer_by_id(self, payer_id: str) -> Optional[PayerInfo]:
        """Get a specific payer by Stedi ID."""
        try:
            payers = self.search_payers(payer_id, limit=1)
            if payers and payers[0].id == payer_id:
                return payers[0]
        except Exception:
            pass
        return None

    def get_payers_for_state(self, state: str, limit: int = 30) -> List[PayerInfo]:
        """Get payers operating in a specific state."""
        return self.search_payers("", state=state, limit=limit)

    def clear_cache(self):
        """Clear the payer cache."""
        self.cache.clear()


# Singleton instance
_smart_payer_service: Optional[SmartPayerService] = None


def get_smart_payer_service() -> SmartPayerService:
    """Get the singleton smart payer service."""
    global _smart_payer_service
    if _smart_payer_service is None:
        _smart_payer_service = SmartPayerService()
    return _smart_payer_service
