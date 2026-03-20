"""
Facebook Messenger Send API Service

Handles sending messages via the Messenger Platform:
- send_message_by_psid: Send to a known user (has PSID from prior interaction)
- send_message_by_phone: Customer Matching for initial welcome (phone + name)

Docs: https://developers.facebook.com/docs/messenger-platform/send-messages
"""

import logging
import os
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)

META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


class FacebookMessengerService:
    """Service for sending Facebook Messenger messages."""

    # Map facility names (lowercase) to env var suffixes
    FACILITY_TOKEN_MAP = {
        "peak path podcast": "PEAK_PATH_PODCAST",
        "peak path health": "PEAK_PATH_HEALTH",
        "bright mission": "BRIGHT_MISSION",
        "new beginnings": "NEW_BEGINNINGS",
        "new beginnings recovery": "NEW_BEGINNINGS",
        "willow bridge": "WILLOW_BRIDGE",
        "crossroads": "CROSSROADS",
        "garden springs": "GARDEN_SPRINGS",
        "stone river": "STONE_RIVER",
        "spark to recovery": "SPARK_TO_RECOVERY",
        "quest behavioral health": "QUEST_BH",
        "quest bh": "QUEST_BH",
        "wellness haven": "WELLNESS_HAVEN",
        "golden road recovery": "GOLDEN_ROAD",
        "golden road": "GOLDEN_ROAD",
        "flagler": "FLAGLER",
        "flagler health": "FLAGLER",
    }

    def __init__(self):
        self.default_token = os.getenv("META_PAGE_ACCESS_TOKEN", "")
        self.app_secret = os.getenv("META_APP_SECRET") or None

    @property
    def is_configured(self) -> bool:
        return bool(self.default_token)

    def get_token_for_facility(self, facility_name: Optional[str] = None) -> str:
        """Look up the Page Access Token for a facility.

        Falls back to the default META_PAGE_ACCESS_TOKEN if no match.
        """
        if facility_name:
            key = facility_name.strip().lower()
            suffix = self.FACILITY_TOKEN_MAP.get(key)
            if suffix:
                token = os.getenv(f"META_PAGE_ACCESS_TOKEN_{suffix}", "")
                if token:
                    return token
                logger.warning(
                    f"Token env var META_PAGE_ACCESS_TOKEN_{suffix} not set, "
                    f"falling back to default for facility '{facility_name}'"
                )
        return self.default_token

    async def send_message_by_psid(
        self,
        psid: str,
        text: str,
        messaging_type: str = "RESPONSE",
        facility_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a message to a user by their Page-Scoped User ID.

        Args:
            psid: The user's Page-Scoped User ID.
            text: Message text to send.
            messaging_type: RESPONSE (within 24h window) or MESSAGE_TAG.
            facility_name: Facility name to look up the correct Page token.

        Returns:
            Dict with success, message_id, recipient_id, or error.
        """
        payload = {
            "messaging_type": messaging_type,
            "recipient": {"id": psid},
            "message": {"text": text},
        }
        token = self.get_token_for_facility(facility_name)
        return await self._send(payload, token=token)

    async def send_message_by_phone(
        self,
        phone_number: str,
        first_name: str,
        last_name: str,
        text: str,
        facility_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a message via Customer Matching (phone number + name).

        This is used for the initial welcome when we don't have a PSID yet.
        The user receives a "message request" they must accept.

        Args:
            facility_name: Facility name to look up the correct Page token.

        Returns:
            Dict with success, message_id, recipient_id (PSID if matched), or error.
        """
        # Normalize phone to E.164
        digits = "".join(c for c in phone_number if c.isdigit())
        if len(digits) == 10:
            digits = "1" + digits
        e164 = f"+{digits}"

        payload = {
            "messaging_type": "UPDATE",
            "recipient": {
                "phone_number": e164,
                "name": {"first_name": first_name, "last_name": last_name},
            },
            "message": {"text": text},
        }
        token = self.get_token_for_facility(facility_name)
        return await self._send(payload, token=token)

    async def _send(self, payload: Dict[str, Any], token: Optional[str] = None) -> Dict[str, Any]:
        """Execute a Send API request with retry logic."""
        url = f"{META_GRAPH_API_BASE}/me/messages"
        params = {"access_token": token or self.default_token}

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    response = await client.post(url, params=params, json=payload)

                if response.status_code == 200:
                    data = response.json()
                    logger.info(
                        f"Messenger message sent: recipient={data.get('recipient_id')}, "
                        f"message_id={data.get('message_id')}"
                    )
                    return {
                        "success": True,
                        "message_id": data.get("message_id"),
                        "recipient_id": data.get("recipient_id"),
                    }

                error_data = response.json().get("error", {})
                error_code = error_data.get("code", 0)
                error_msg = error_data.get("message", response.text)

                # Non-retryable errors
                if error_code in (10, 100, 190, 551):
                    logger.error(
                        f"Messenger API error (non-retryable): code={error_code} {error_msg}"
                    )
                    return {"success": False, "error": error_msg, "error_code": error_code}

                # Rate limit (613) or server error — retry
                if error_code == 613 or response.status_code >= 500:
                    import asyncio
                    wait = 2 ** attempt
                    logger.warning(
                        f"Messenger API rate-limited/error, retrying in {wait}s "
                        f"(attempt {attempt + 1}/3)"
                    )
                    await asyncio.sleep(wait)
                    continue

                # Other errors
                logger.error(f"Messenger API error: {response.status_code} {error_msg}")
                return {"success": False, "error": error_msg, "error_code": error_code}

            except httpx.TimeoutException:
                logger.warning(f"Messenger API timeout (attempt {attempt + 1}/3)")
                if attempt < 2:
                    import asyncio
                    await asyncio.sleep(2 ** attempt)
                    continue
                return {"success": False, "error": "Request timed out after 3 attempts"}

            except Exception as e:
                logger.error(f"Messenger API unexpected error: {e}", exc_info=True)
                return {"success": False, "error": str(e)}

        return {"success": False, "error": "Max retries exceeded"}


# Singleton
_messenger_service: Optional[FacebookMessengerService] = None


def get_fb_messenger_service() -> FacebookMessengerService:
    global _messenger_service
    if _messenger_service is None:
        _messenger_service = FacebookMessengerService()
    return _messenger_service
