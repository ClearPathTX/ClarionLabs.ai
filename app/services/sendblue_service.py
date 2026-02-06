"""
SendBlue API Service for iMessage/SMS Messaging
Handles sending welcome messages to new leads via SendBlue API
"""
import logging
import re
from typing import Optional, Dict, Any
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.message_provider_exceptions import (
    SendBlueError,
    SendBlueAPIKeyError,
    SendBlueRateLimitError,
    SendBlueTimeoutError,
    SendBlueInvalidPhoneError,
    SendBlueNetworkError,
)

logger = logging.getLogger(__name__)


class SendBlueService:
    """Service for SendBlue iMessage/SMS API operations"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        from_number: Optional[str] = None,
    ):
        self.api_key = api_key or getattr(settings, "SENDBLUE_API_KEY", None)
        self.secret_key = secret_key or getattr(settings, "SENDBLUE_SECRET_KEY", None)
        self.base_url = getattr(settings, "SENDBLUE_API_URL", "https://api.sendblue.co/api")
        self.from_number = from_number or getattr(settings, "SENDBLUE_FROM_NUMBER", None)

        if not self.api_key or not self.secret_key:
            logger.warning("SendBlue API credentials not configured")

    def _check_credentials(self):
        if not self.api_key or not self.secret_key:
            raise SendBlueAPIKeyError()

    def _get_headers(self) -> Dict[str, str]:
        return {
            "sb-api-key-id": self.api_key,
            "sb-api-secret-key": self.secret_key,
            "Content-Type": "application/json",
        }

    def _validate_phone(self, phone: str) -> str:
        if not phone:
            raise SendBlueInvalidPhoneError(phone or "empty")

        cleaned = re.sub(r"[^\d+]", "", phone)

        if not cleaned.startswith("+"):
            if len(cleaned) == 10:
                cleaned = "+1" + cleaned
            elif len(cleaned) == 11 and cleaned.startswith("1"):
                cleaned = "+" + cleaned
            else:
                raise SendBlueInvalidPhoneError(phone)

        digits = cleaned[1:]
        if not (10 <= len(digits) <= 15):
            raise SendBlueInvalidPhoneError(phone)

        return cleaned

    async def send_message(
        self,
        to_phone: str,
        content: str,
        media_url: Optional[str] = None,
        from_number: Optional[str] = None,
        status_callback: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._check_credentials()
        to_phone = self._validate_phone(to_phone)

        payload = {"number": to_phone, "content": content}

        if media_url:
            payload["media_url"] = media_url

        sender = from_number or self.from_number
        if sender:
            payload["from_number"] = self._validate_phone(sender)

        if status_callback:
            payload["status_callback"] = status_callback

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.base_url}/send-message",
                    json=payload,
                    headers=self._get_headers(),
                )

                if response.status_code == 401:
                    raise SendBlueAPIKeyError()
                elif response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 60))
                    raise SendBlueRateLimitError(retry_after)
                elif response.status_code == 400:
                    error_data = response.json()
                    logger.error(f"SendBlue 400 error response: {error_data}")
                    error_msg = error_data.get("message", error_data.get("error", str(error_data)))
                    raise SendBlueError(f"Bad request: {error_msg}", f"Message failed: {error_msg}")

                response.raise_for_status()
                data = response.json()
                logger.info(f"SendBlue message sent to {to_phone}: {data.get('message_handle', 'unknown')}")
                return data

        except SendBlueError:
            raise
        except httpx.TimeoutException:
            raise SendBlueTimeoutError()
        except httpx.NetworkError as e:
            raise SendBlueNetworkError(str(e))
        except httpx.HTTPStatusError as e:
            raise SendBlueError(f"HTTP error: {str(e)}", "Failed to send message.")
        except Exception as e:
            raise SendBlueError(f"Unexpected error: {str(e)}", "An unexpected error occurred.")


def substitute_template_placeholders(
    template: str,
    full_name: Optional[str] = None,
    facility_name: Optional[str] = None,
    phone_number: Optional[str] = None,
    **extra_fields,
) -> str:
    result = template
    first_name = full_name.split()[0] if full_name and full_name.strip() else ""

    replacements = {
        "{{full_name}}": full_name or "",
        "{{first_name}}": first_name,
        "{{facility_name}}": facility_name or "",
        "{{phone}}": phone_number or "",
    }

    for key, value in extra_fields.items():
        replacements[f"{{{{{key}}}}}"] = str(value) if value else ""

    for placeholder, value in replacements.items():
        result = result.replace(placeholder, value)

    return result


async def send_lead_welcome_message(
    db: Session,
    lead_id: int,
    phone_number: str,
    full_name: Optional[str] = None,
    facility_name: Optional[str] = None,
    form_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    from app.models.sqlalchemy_models import MessageTemplate, PowerDialerLead, LeadMessage
    from app.db.session import AppSessionLocal
    from app.models.sqlalchemy_models import Facility

    try:
        template = None

        # Use app database session for message templates
        with AppSessionLocal() as app_db:
            if form_id and facility_name:
                template = app_db.query(MessageTemplate).filter(
                    MessageTemplate.form_id == form_id,
                    MessageTemplate.facility_name == facility_name,
                    MessageTemplate.is_active == True,
                ).order_by(MessageTemplate.priority.desc()).first()

            if not template and form_id:
                template = app_db.query(MessageTemplate).filter(
                    MessageTemplate.form_id == form_id,
                    MessageTemplate.facility_name.is_(None),
                    MessageTemplate.is_active == True,
                ).order_by(MessageTemplate.priority.desc()).first()

            if not template and facility_name:
                template = app_db.query(MessageTemplate).filter(
                    MessageTemplate.facility_name == facility_name,
                    MessageTemplate.form_id.is_(None),
                    MessageTemplate.is_active == True,
                ).order_by(MessageTemplate.priority.desc()).first()

            if not template:
                template = app_db.query(MessageTemplate).filter(
                    MessageTemplate.facility_name.is_(None),
                    MessageTemplate.form_id.is_(None),
                    MessageTemplate.is_active == True,
                ).order_by(MessageTemplate.priority.desc()).first()

            if not template:
                logger.info(f"No message template found for lead {lead_id}")
                return None

            # Get transfer number from Facility table
            transfer_number = None
            if facility_name:
                facility = app_db.query(Facility).filter(
                    Facility.name == facility_name
                ).first()
                if facility:
                    transfer_number = facility.transfer_number

            # Store template data before closing session
            template_content = template.content
            template_media_url = template.media_url

        message_content = substitute_template_placeholders(
            template_content,
            full_name=full_name,
            facility_name=facility_name,
            phone_number=phone_number,
            transfer_number=transfer_number or "",
        )

        # Try Mac mini fleet first if enabled
        result = None
        provider = None

        from app.core.config import settings
        if settings.MAC_MINI_ENABLED:
            try:
                from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
                fleet = get_mac_mini_fleet_manager()

                logger.info(f"Attempting to send welcome message via Mac mini to lead {lead_id}")
                result = await fleet.send_message(
                    to_phone=phone_number,
                    content=message_content,
                    media_url=template_media_url,
                )
                provider = "mac_mini"

                logger.info(f"Welcome message sent via Mac mini device {result.get('device_id')} to lead {lead_id}")

            except Exception as e:
                logger.warning(f"Mac mini fleet failed for lead {lead_id}, falling back to SendBlue: {e}")
                provider = None
                result = None

        # SendBlue fallback or primary if Mac mini failed/disabled
        if not result:
            service = get_sendblue_service()
            result = await service.send_message(
                to_phone=phone_number,
                content=message_content,
                media_url=template_media_url,
            )
            provider = "sendblue"
            logger.info(f"Welcome message sent via SendBlue to lead {lead_id}: {result.get('message_handle')}")

        # Update lead with welcome message info
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if lead:
            lead.welcome_message_id = result.get("message_id") or result.get("message_handle")
            lead.welcome_message_sent_at = datetime.utcnow()
            lead.welcome_message_status = result.get("status", "sent")
            db.commit()

        # Also store in lead_messages table for conversation history in UI
        try:
            with AppSessionLocal() as app_db:
                lead_message = LeadMessage(
                    lead_id=lead_id,
                    direction="outbound",
                    content=message_content,
                    media_url=template_media_url,
                    message_provider=provider,
                    message_provider_id=result.get("message_id") or result.get("message_handle"),
                    mac_mini_device_id=result.get("device_id") if provider == "mac_mini" else None,
                    mac_mini_phone_number=result.get("from_phone") if provider == "mac_mini" else None,
                    status=result.get("status", "sent"),
                    to_phone=phone_number,
                    sent_by_user_id=None,  # Auto-welcome, not sent by a user
                )
                app_db.add(lead_message)
                app_db.commit()
                logger.info(f"LeadMessage created for welcome message to lead {lead_id}")
        except Exception as e:
            logger.error(f"Failed to create LeadMessage for lead {lead_id}: {e}")

        return result

    except SendBlueError as e:
        logger.error(f"SendBlue error for lead {lead_id}: {e.technical_msg}")
        try:
            lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
            if lead:
                lead.welcome_message_status = "failed"
                lead.welcome_message_error = e.user_msg
                db.commit()
        except Exception:
            pass
        return None

    except Exception as e:
        logger.error(f"Unexpected error sending welcome message to lead {lead_id}: {e}")
        return None


_sendblue_service: Optional[SendBlueService] = None


def get_sendblue_service() -> SendBlueService:
    global _sendblue_service
    if _sendblue_service is None:
        _sendblue_service = SendBlueService()
    return _sendblue_service
