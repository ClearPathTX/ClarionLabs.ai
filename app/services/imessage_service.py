"""
iMessage Service for Self-Hosted Mac Mini Fleet

Provides:
- Phone assignment (permanent lead-to-phone binding)
- Message queueing with pacing
- HTTP calls to Mac Mini APIs
- Inbound message processing
"""
import logging
import re
import uuid
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sqlalchemy_models import (
    IMessagePhone, IMessageQueue, PowerDialerLead, LeadMessage, MessageTemplate, Facility
)
from app.services.imessage_exceptions import (
    IMessageError,
    IMessagePhoneUnavailableError,
    IMessageNetworkError,
    IMessageDeliveryError,
    IMessageRateLimitError,
    IMessageInvalidPhoneError,
    IMessagePhoneUnhealthyError,
)

logger = logging.getLogger(__name__)


class IMessageService:
    """Service for self-hosted iMessage via Mac Mini fleet"""

    def __init__(self, db: Session):
        self.db = db
        self.timeout = 30.0

    def _normalize_phone(self, phone: str) -> str:
        """Normalize phone to E.164 format"""
        if not phone:
            raise IMessageInvalidPhoneError(phone or "empty")

        cleaned = re.sub(r"[^\d+]", "", phone)

        if not cleaned.startswith("+"):
            if len(cleaned) == 10:
                cleaned = "+1" + cleaned
            elif len(cleaned) == 11 and cleaned.startswith("1"):
                cleaned = "+" + cleaned
            else:
                raise IMessageInvalidPhoneError(phone)

        digits = cleaned[1:]
        if not (10 <= len(digits) <= 15):
            raise IMessageInvalidPhoneError(phone)

        return cleaned

    def assign_phone_to_lead(self, lead: PowerDialerLead) -> Optional[IMessagePhone]:
        """
        Assign a phone permanently to a lead using round-robin with load balancing.
        Called once when lead is created. Assignment is permanent.

        Selection priority:
        1. Active and healthy phones
        2. Fewest assigned leads (load balancing)
        """
        if lead.imessage_phone_id:
            # Already assigned - return existing phone
            return self.db.query(IMessagePhone).filter(
                IMessagePhone.id == lead.imessage_phone_id
            ).first()

        # Find available phone with fewest leads assigned (load balancing)
        phone = self.db.query(IMessagePhone).filter(
            IMessagePhone.is_active == True,
            IMessagePhone.is_healthy == True,
        ).order_by(
            IMessagePhone.leads_assigned.asc(),  # Fewest leads first
        ).first()

        if not phone:
            logger.warning(f"No healthy phones available for lead {lead.id}")
            return None

        # Assign phone to lead
        lead.imessage_phone_id = phone.id
        phone.leads_assigned += 1
        self.db.commit()

        logger.info(f"Assigned phone {phone.phone_number} ({phone.hostname}) to lead {lead.id}")
        return phone

    def get_phone_for_lead(self, lead_id: int) -> Optional[IMessagePhone]:
        """Get the assigned phone for a lead"""
        lead = self.db.query(PowerDialerLead).filter(
            PowerDialerLead.id == lead_id
        ).first()

        if not lead or not lead.imessage_phone_id:
            return None

        return self.db.query(IMessagePhone).filter(
            IMessagePhone.id == lead.imessage_phone_id
        ).first()

    def queue_message(
        self,
        lead_id: int,
        content: str,
        media_url: Optional[str] = None,
        triggered_by: str = 'manual',
        sent_by_user_id: Optional[int] = None,
        priority: int = 0,
        scheduled_for: Optional[datetime] = None,
    ) -> IMessageQueue:
        """
        Queue a message for paced sending.
        Does NOT send immediately - Celery worker processes queue.
        """
        lead = self.db.query(PowerDialerLead).filter(
            PowerDialerLead.id == lead_id
        ).first()

        if not lead:
            raise ValueError(f"Lead {lead_id} not found")

        # Ensure lead has assigned phone
        if not lead.imessage_phone_id:
            phone = self.assign_phone_to_lead(lead)
            if not phone:
                raise IMessagePhoneUnavailableError()

        # Normalize the destination phone
        to_phone = self._normalize_phone(lead.phone_number)

        # Create queue entry
        queue_entry = IMessageQueue(
            lead_id=lead_id,
            phone_id=lead.imessage_phone_id,
            content=content,
            media_url=media_url,
            to_phone=to_phone,
            status='queued',
            priority=priority,
            scheduled_for=scheduled_for,
            triggered_by=triggered_by,
            sent_by_user_id=sent_by_user_id,
        )

        self.db.add(queue_entry)
        self.db.commit()
        self.db.refresh(queue_entry)

        logger.info(f"Queued message {queue_entry.id} for lead {lead_id} (triggered_by={triggered_by})")
        return queue_entry

    async def send_message_now(self, queue_entry: IMessageQueue) -> Dict[str, Any]:
        """
        Actually send a message via Mac Mini API.
        Called by Celery worker, not directly by routes.

        Returns dict with message_id and status.
        """
        phone = self.db.query(IMessagePhone).filter(
            IMessagePhone.id == queue_entry.phone_id
        ).first()

        if not phone:
            raise IMessageError(
                f"Phone {queue_entry.phone_id} not found",
                "Messaging phone not found"
            )

        if not phone.is_healthy:
            raise IMessagePhoneUnhealthyError(phone.hostname, phone.last_error)

        # Check daily limit
        if phone.messages_today >= phone.max_messages_per_day:
            raise IMessageRateLimitError(
                phone.id, phone.messages_today, phone.max_messages_per_day
            )

        # Build payload for Mac Mini API
        payload = {
            "to": queue_entry.to_phone,
            "message": queue_entry.content,
        }
        if queue_entry.media_url:
            payload["media_url"] = queue_entry.media_url

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{phone.api_url}/send",
                    json=payload,
                    headers={"Content-Type": "application/json"}
                )

                if response.status_code == 200:
                    result = response.json()

                    # Update phone stats
                    phone.messages_today += 1
                    phone.messages_total += 1
                    phone.consecutive_failures = 0
                    phone.is_healthy = True
                    phone.last_health_check = datetime.utcnow()

                    # Update queue entry
                    queue_entry.status = 'sent'
                    queue_entry.processed_at = datetime.utcnow()
                    queue_entry.attempt_count += 1

                    # Create LeadMessage record for conversation history
                    lead_message = LeadMessage(
                        lead_id=queue_entry.lead_id,
                        direction='outbound',
                        content=queue_entry.content,
                        media_url=queue_entry.media_url,
                        provider='imessage',
                        imessage_phone_id=phone.id,
                        sendblue_message_id=result.get('message_id'),  # Reuse field for external ID
                        status='sent',
                        to_phone=queue_entry.to_phone,
                        sent_by_user_id=queue_entry.sent_by_user_id,
                        sent_at=datetime.utcnow(),
                    )
                    self.db.add(lead_message)
                    self.db.flush()
                    queue_entry.lead_message_id = lead_message.id

                    self.db.commit()

                    logger.info(f"Sent message {queue_entry.id} via {phone.hostname} to {queue_entry.to_phone}")
                    return {
                        "success": True,
                        "message_id": result.get('message_id'),
                        "lead_message_id": lead_message.id,
                    }
                else:
                    error_msg = response.text
                    logger.error(f"Mac Mini {phone.hostname} returned {response.status_code}: {error_msg}")
                    raise IMessageDeliveryError(queue_entry.to_phone, error_msg)

        except httpx.RequestError as e:
            # Network error - mark phone unhealthy after repeated failures
            phone.consecutive_failures += 1
            phone.last_error = str(e)
            if phone.consecutive_failures >= 3:
                phone.is_healthy = False
                logger.warning(f"Phone {phone.hostname} marked unhealthy after 3 consecutive failures")
            self.db.commit()

            raise IMessageNetworkError(phone.hostname, str(e))

    async def poll_inbound_messages(self, phone: IMessagePhone) -> List[Dict[str, Any]]:
        """
        Poll Mac Mini for new inbound messages.
        Called by Celery worker on schedule.
        """
        try:
            params = {}
            if phone.last_health_check:
                params["since"] = phone.last_health_check.isoformat()

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{phone.api_url}/messages/inbound",
                    params=params
                )

                if response.status_code == 200:
                    phone.is_healthy = True
                    phone.consecutive_failures = 0
                    phone.last_health_check = datetime.utcnow()
                    self.db.commit()

                    return response.json().get('messages', [])
                else:
                    logger.warning(f"Poll failed for {phone.hostname}: {response.status_code}")
                    return []

        except httpx.RequestError as e:
            phone.consecutive_failures += 1
            if phone.consecutive_failures >= 3:
                phone.is_healthy = False
            phone.last_error = str(e)
            self.db.commit()

            logger.error(f"Poll error for {phone.hostname}: {e}")
            return []

    def process_inbound_message(
        self,
        from_phone: str,
        content: str,
        phone: IMessagePhone,
        message_id: Optional[str] = None,
        media_url: Optional[str] = None,
        received_at: Optional[datetime] = None,
    ) -> Optional[LeadMessage]:
        """
        Process an inbound message polled from Mac Mini.
        Match to lead and create LeadMessage record.
        """
        # Normalize phone number
        try:
            from_phone_clean = self._normalize_phone(from_phone)
        except IMessageInvalidPhoneError:
            logger.warning(f"Invalid inbound phone format: {from_phone}")
            from_phone_clean = from_phone  # Use as-is

        # Find lead by phone number (try normalized first, then raw)
        lead = self.db.query(PowerDialerLead).filter(
            PowerDialerLead.phone_number == from_phone_clean
        ).order_by(PowerDialerLead.created_at.desc()).first()

        if not lead:
            # Try without normalization
            lead = self.db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_raw == from_phone
            ).order_by(PowerDialerLead.created_at.desc()).first()

        if not lead:
            logger.warning(f"No lead found for inbound from {from_phone}")
            return None

        # Check for duplicate message
        if message_id:
            existing = self.db.query(LeadMessage).filter(
                LeadMessage.sendblue_message_id == message_id
            ).first()
            if existing:
                logger.debug(f"Skipping duplicate message {message_id}")
                return existing

        # Create LeadMessage record
        lead_message = LeadMessage(
            lead_id=lead.id,
            direction='inbound',
            content=content,
            media_url=media_url,
            provider='imessage',
            imessage_phone_id=phone.id,
            sendblue_message_id=message_id,
            status='received',
            from_phone=from_phone,
            is_read=False,
            created_at=received_at or datetime.utcnow(),
        )
        self.db.add(lead_message)
        self.db.commit()

        logger.info(f"Processed inbound message from {from_phone} for lead {lead.id}")
        return lead_message

    async def health_check(self, phone: IMessagePhone) -> bool:
        """Check if a Mac Mini is healthy"""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{phone.api_url}/health")

                if response.status_code == 200:
                    phone.is_healthy = True
                    phone.consecutive_failures = 0
                    phone.last_health_check = datetime.utcnow()
                    self.db.commit()
                    return True
                else:
                    phone.consecutive_failures += 1
                    if phone.consecutive_failures >= 3:
                        phone.is_healthy = False
                    self.db.commit()
                    return False

        except httpx.RequestError as e:
            phone.consecutive_failures += 1
            phone.last_error = str(e)
            if phone.consecutive_failures >= 3:
                phone.is_healthy = False
            self.db.commit()
            return False


def get_imessage_service(db: Session) -> IMessageService:
    """Factory function to get iMessage service instance"""
    return IMessageService(db)


def substitute_template_placeholders(
    template: str,
    full_name: Optional[str] = None,
    facility_name: Optional[str] = None,
    phone_number: Optional[str] = None,
    transfer_number: Optional[str] = None,
    **extra_fields,
) -> str:
    """Substitute placeholders in message template"""
    result = template
    first_name = full_name.split()[0] if full_name and full_name.strip() else ""

    replacements = {
        "{{full_name}}": full_name or "",
        "{{first_name}}": first_name,
        "{{facility_name}}": facility_name or "",
        "{{phone}}": phone_number or "",
        "{{transfer_number}}": transfer_number or "",
    }

    for key, value in extra_fields.items():
        replacements[f"{{{{{key}}}}}"] = str(value) if value else ""

    for placeholder, value in replacements.items():
        result = result.replace(placeholder, value)

    return result


def get_welcome_template(
    db: Session,
    facility_name: Optional[str] = None,
    form_id: Optional[str] = None,
) -> Optional[MessageTemplate]:
    """
    Get the best matching welcome message template.

    Priority (highest to lowest):
    1. form_id + facility_name (both match)
    2. form_id only (facility is NULL)
    3. facility_name only (form_id is NULL)
    4. Default (both NULL)
    """
    # Try exact match first
    if form_id and facility_name:
        template = db.query(MessageTemplate).filter(
            MessageTemplate.form_id == form_id,
            MessageTemplate.facility_name == facility_name,
            MessageTemplate.is_active == True,
        ).order_by(MessageTemplate.priority.desc()).first()
        if template:
            return template

    # Try form_id only
    if form_id:
        template = db.query(MessageTemplate).filter(
            MessageTemplate.form_id == form_id,
            MessageTemplate.facility_name.is_(None),
            MessageTemplate.is_active == True,
        ).order_by(MessageTemplate.priority.desc()).first()
        if template:
            return template

    # Try facility_name only
    if facility_name:
        template = db.query(MessageTemplate).filter(
            MessageTemplate.facility_name == facility_name,
            MessageTemplate.form_id.is_(None),
            MessageTemplate.is_active == True,
        ).order_by(MessageTemplate.priority.desc()).first()
        if template:
            return template

    # Default fallback
    return db.query(MessageTemplate).filter(
        MessageTemplate.facility_name.is_(None),
        MessageTemplate.form_id.is_(None),
        MessageTemplate.is_active == True,
    ).order_by(MessageTemplate.priority.desc()).first()


def get_facility_transfer_number(db: Session, facility_name: str) -> Optional[str]:
    """Get transfer number for a facility"""
    facility = db.query(Facility).filter(
        Facility.name == facility_name,
        Facility.is_active == True,
    ).first()
    return facility.transfer_number if facility else None
