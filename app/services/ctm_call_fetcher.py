"""
CTM Call History Fetcher

Pulls call records from CallTrackingMetrics API and matches them to power_dialer_leads
to calculate accurate first call response times.

Also extracts landing page URLs and parses tracking parameters (gclid, search term,
keyword, UTM) for the search term → admit attribution pipeline.
"""

import base64
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

import httpx
from loguru import logger

from app.core.config import settings
from app.utils.url_parser import parse_landing_url


class CTMCallRecord:
    """Represents a single call from CTM API."""

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.call_id = data.get("id")
        self.caller_phone = self._normalize_phone(data.get("caller_number", ""))
        self.call_datetime = self._parse_datetime(data.get("called_at"))
        self.call_duration = data.get("duration", 0) or data.get("talk_time", 0)
        self.is_first_call = data.get("is_new_caller", False)
        self.call_outcome = data.get("call_status", "")
        self.source = data.get("source", "")
        self.caller_name = data.get("cnam", "")

        # Landing page and referrer data
        self.landing_url = data.get("landing_url", "") or data.get("landing", "") or ""
        self.referring_url = data.get("referring_url", "") or data.get("referrer", "") or ""
        self.tracking_number = data.get("tracking_number", "") or ""

        # Caller location
        self.city = data.get("city", "") or ""
        self.state = data.get("state", "") or ""
        self.zip_code = data.get("zip", "") or data.get("zip_code", "") or ""

        # Parse tracking params from landing URL
        self.tracking_params = parse_landing_url(self.landing_url)

    @staticmethod
    def _normalize_phone(phone: str) -> str:
        """Normalize phone number to consistent format."""
        if not phone:
            return ""
        # Remove all non-digits
        digits = "".join(c for c in phone if c.isdigit())
        # Ensure 11 digits (1 + 10 digit number)
        if len(digits) == 10:
            digits = "1" + digits
        return digits

    @staticmethod
    def _parse_datetime(dt_str: str) -> Optional[datetime]:
        """Parse CTM datetime format."""
        if not dt_str:
            return None
        try:
            # Try ISO format first
            return datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
        except Exception:
            try:
                # Try common formats
                return datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
            except Exception:
                try:
                    # Try CTM format: "2026-02-05 09:40 AM -08:00"
                    return datetime.strptime(dt_str, "%Y-%m-%d %I:%M %p %z")
                except Exception:
                    logger.warning(f"Could not parse datetime: {dt_str}")
                    return None


class CTMCallFetcher:
    """Fetches call records from CTM API."""

    def __init__(self, organization_id: Optional[str] = None):
        """
        Args:
            organization_id: Pass to short-circuit fetch_calls() for demo orgs.
                CTM credentials are global (env-driven), so demo sessions would
                otherwise hit the real CTM account.
        """
        self.organization_id = organization_id
        self.base_url = settings.CTM_API_BASE_URL
        self.account_id = settings.CTM_ACCOUNT_ID
        self.auth_token = self._get_auth_token()

        from app.services.demo_service import is_demo_org
        self.is_demo = bool(organization_id and is_demo_org(organization_id))

    def _get_auth_token(self) -> Optional[str]:
        """Get Base64 encoded auth token for CTM API."""
        if settings.CTM_ACCESS_KEY and settings.CTM_SECRET_KEY:
            raw = f"{settings.CTM_ACCESS_KEY}:{settings.CTM_SECRET_KEY}"
            return base64.b64encode(raw.encode()).decode()
        elif settings.CTM_BASIC_AUTH_TOKEN:
            return settings.CTM_BASIC_AUTH_TOKEN
        else:
            logger.error("No CTM API credentials configured")
            return None

    def _get_headers(self) -> Dict[str, str]:
        """Get HTTP headers for CTM API requests."""
        headers = {"Accept": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Basic {self.auth_token}"
        return headers

    def fetch_calls(
        self,
        days: int = 7,
        limit: int = 10000,
        per_page: int = 250,
    ) -> List[CTMCallRecord]:
        """
        Fetch call records from CTM API for the last N days.

        Supports pagination to handle large result sets.

        Args:
            days: Number of days of history to fetch
            limit: Maximum total calls to return
            per_page: Results per API page (max 250)

        Returns:
            List of CTMCallRecord objects
        """
        if self.is_demo:
            logger.info("Skipping CTM API fetch: demo organization")
            return []

        if not self.account_id or not self.auth_token:
            logger.error("CTM credentials not configured")
            return []

        # Calculate date range
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # Format dates for CTM API (YYYY-MM-DD)
        start_str = start_date.strftime("%Y-%m-%d")
        end_str = end_date.strftime("%Y-%m-%d")

        logger.info(f"Fetching CTM calls from {start_str} to {end_str}")

        all_calls = []
        current_page = 1

        while len(all_calls) < limit:
            url = (
                f"{self.base_url}/api/v1/accounts/{self.account_id}/calls.json"
                f"?start_date={start_str}&end_date={end_str}"
                f"&per_page={per_page}&page={current_page}"
            )

            try:
                response = httpx.get(
                    url,
                    headers=self._get_headers(),
                    timeout=30.0
                )

                if response.status_code != 200:
                    logger.error(f"CTM API error: {response.status_code} - {response.text}")
                    break

                data = response.json()
                calls_data = data.get("calls", [])

                if not calls_data:
                    break

                all_calls.extend(CTMCallRecord(call) for call in calls_data)

                # Check if there are more pages
                total_pages = data.get("total_pages", 1)
                if current_page >= total_pages:
                    break

                current_page += 1

            except Exception as e:
                logger.error(f"Error fetching CTM calls page {current_page}: {e}")
                break

        # Trim to limit
        all_calls = all_calls[:limit]
        logger.info(f"Successfully fetched {len(all_calls)} calls from CTM ({current_page} pages)")

        return all_calls

    def get_first_calls_by_phone(
        self,
        days: int = 7
    ) -> Dict[str, CTMCallRecord]:
        """
        Fetch calls and return a dict of first calls grouped by normalized phone number.

        Args:
            days: Number of days of history to fetch

        Returns:
            Dict mapping phone number -> first CTMCallRecord for that phone
        """
        calls = self.fetch_calls(days=days)

        first_calls = {}
        for call in calls:
            if not call.caller_phone:
                continue

            # Keep only the earliest call for each phone number
            if call.caller_phone not in first_calls:
                first_calls[call.caller_phone] = call
            elif call.call_datetime and first_calls[call.caller_phone].call_datetime:
                if call.call_datetime < first_calls[call.caller_phone].call_datetime:
                    first_calls[call.caller_phone] = call

        logger.info(f"Extracted {len(first_calls)} unique first calls from {len(calls)} total calls")

        return first_calls
