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

from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field
from loguru import logger
import httpx
import os
from datetime import datetime, timedelta
from functools import lru_cache


@dataclass
class PayerInfo:
    """Payer information from Stedi."""
    id: str  # Stedi trading partner ID (e.g., "QDTRP")
    name: str  # Display name (e.g., "Blue Cross Blue Shield of Texas")
    aliases: List[str] = field(default_factory=list)  # Alternative names/IDs
    states: List[str] = field(default_factory=list)  # Operating states
    supports_eligibility: bool = True
    primary_payer_id: str = ""  # Primary EDI payer ID (e.g., "G84980")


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

    def search_payers(
        self,
        query: str,
        state: Optional[str] = None,
        member_id: Optional[str] = None,
        limit: int = 20,
    ) -> List[PayerInfo]:
        """
        Search for payers via Stedi API (sync version).

        Args:
            query: Search term (e.g., "Blue Shield", "Aetna")
            state: Two-letter state code to filter by
            member_id: Member ID (currently unused, for future pattern matching)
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
                    return self._get_fallback_payers(query, state)

                data = response.json()
                payers = self._parse_payer_response(data)

                self.cache.set(cache_key, payers)
                logger.info(f"Stedi payer search: '{query}' returned {len(payers)} results")
                return payers

        except Exception as e:
            logger.error(f"Stedi payer search error: {e}")
            return self._get_fallback_payers(query, state)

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
