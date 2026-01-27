"""
Salesforce DNC Webhook - Receives Outbound Messages for lead status changes.

When reps mark leads as "Do Not Call" (or other configured DNC statuses) in
Salesforce, this endpoint blocks the lead in the Power Dialer so they are
never called again.

Salesforce Outbound Messages send SOAP XML. We parse it, normalize the phone
number, find matching PowerDialerLeads, and block them via the existing DNC
system (dialer_status='do_not_call' + in-memory _blocked_numbers).

SALESFORCE SETUP:
=================
1. Workflow Rule (Setup > Workflow Rules > New):
   - Object: Lead
   - Criteria: Status equals "Do Not Call" OR "Not Valid" OR "Deceased"
   - Evaluation: "created, and every time it's edited"

2. Outbound Message (Workflow Action):
   - Endpoint URL: https://www.clarionlabs.ai/api/v1/salesforce/dnc-webhook?secret=YOUR_SALESFORCE_WEBHOOK_SECRET
   - Fields to send: Id, Phone, MobilePhone, Status, FirstName, LastName
   - Send Session ID: unchecked

3. Activate the Workflow Rule.

ALTERNATIVE (Salesforce Flow / Lightning):
   Setup > Flows > Record-Triggered Flow on Lead object
   Condition: Status changed to DNC value
   Action: Send Outbound Message (same config as above)
"""

import logging
import re
from xml.etree import ElementTree as ET
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import verify_salesforce_webhook
from app.db.session import get_marketing_db
from app.models.sqlalchemy_models import PowerDialerLead

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/salesforce",
    tags=["Salesforce Integration"],
)


# =============================================================================
# SOAP XML Parsing
# =============================================================================

SOAP_NAMESPACES = {
    'soapenv': 'http://schemas.xmlsoap.org/soap/envelope/',
    'sf': 'urn:sobject.enterprise.soap.sforce.com',
    'out': 'http://soap.sforce.com/2005/09/outbound',
}

# Salesforce expects this ACK response to confirm receipt
SALESFORCE_ACK_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
                  xmlns:out="http://soap.sforce.com/2005/09/outbound">
  <soapenv:Body>
    <out:notificationsResponse>
      <out:Ack>true</out:Ack>
    </out:notificationsResponse>
  </soapenv:Body>
</soapenv:Envelope>"""


def normalize_phone_to_e164(phone: str) -> Optional[str]:
    """
    Normalize any phone format to E.164 (+1XXXXXXXXXX).

    Handles:
    - (239) 270-6650 -> +12392706650
    - 239-270-6650   -> +12392706650
    - 2392706650     -> +12392706650
    - +12392706650   -> +12392706650
    - 12392706650    -> +12392706650
    """
    if not phone:
        return None
    digits = re.sub(r'\D', '', phone)
    if len(digits) == 10:
        return f"+1{digits}"
    elif len(digits) == 11 and digits.startswith('1'):
        return f"+{digits}"
    return None  # Not a valid US number


def parse_salesforce_outbound_message(xml_body: bytes) -> List[dict]:
    """
    Parse Salesforce Outbound Message SOAP XML.

    Returns list of dicts with keys: Phone, MobilePhone, Status, Id, FirstName, LastName
    """
    results = []
    try:
        root = ET.fromstring(xml_body)

        # Find all Notification elements
        notifications = root.findall('.//out:Notification', SOAP_NAMESPACES)

        for notification in notifications:
            # Try namespaced sObject first, then fall back
            sobject = notification.find('out:sObject', SOAP_NAMESPACES)
            if sobject is None:
                sobject = notification.find('sObject')
            if sobject is None:
                # Try direct children of notification
                sobject = notification
                logger.debug("[SF-DNC] No sObject found, using notification element directly")

            record = {}
            for field_name in ['Phone', 'MobilePhone', 'Status', 'Id', 'FirstName', 'LastName']:
                # Try with sf: namespace prefix
                elem = sobject.find(f'sf:{field_name}', SOAP_NAMESPACES)
                if elem is None:
                    # Try without namespace
                    elem = sobject.find(field_name)
                record[field_name] = elem.text if elem is not None else None

            results.append(record)

    except ET.ParseError as e:
        logger.error(f"[SF-DNC] Failed to parse Salesforce XML: {e}")

    return results


# =============================================================================
# In-Memory Blocked Numbers Update
# =============================================================================

def _update_in_memory_blocked_numbers(phones: List[str], reason: str):
    """
    Update blocked numbers in all active rep dialer sessions.

    This ensures leads are immediately blocked without waiting for
    the next _load_blocked_numbers_from_db() call or server restart.
    Non-fatal — DB is the source of truth.
    """
    try:
        from app.services.auto_dialer_service import RepDialerSessionManager
        manager = RepDialerSessionManager.get_instance_sync()

        for rep_id, service in manager._sessions.items():
            for phone in phones:
                if phone not in service._blocked_numbers:
                    service._blocked_numbers[phone] = reason
                    logger.debug(f"[SF-DNC] Added {phone} to rep {rep_id} blocked numbers")
    except Exception as e:
        # Non-fatal: DB is the source of truth, sessions will reload on restart
        logger.warning(f"[SF-DNC] Could not update in-memory sessions: {e}")


# =============================================================================
# Webhook Endpoint
# =============================================================================

@router.post("/dnc-webhook")
async def salesforce_dnc_webhook(
    request: Request,
    _auth: str = Depends(verify_salesforce_webhook),
    db: Session = Depends(get_marketing_db),
):
    """
    Receive Salesforce Outbound Message for lead status changes.

    When a lead's status matches a configured DNC status (SALESFORCE_DNC_STATUSES),
    the lead is blocked in the Power Dialer:
    - dialer_status set to 'do_not_call'
    - blocked_at and blocked_reason set
    - Phone added to in-memory _blocked_numbers across all active rep sessions

    Always returns 200 with SOAP ACK to prevent Salesforce retries.
    """
    try:
        body = await request.body()
        logger.info(f"[SF-DNC] Received Salesforce Outbound Message ({len(body)} bytes)")
        logger.debug(f"[SF-DNC] Raw XML: {body[:2000]}")

        records = parse_salesforce_outbound_message(body)
        logger.info(f"[SF-DNC] Parsed {len(records)} notification(s)")

        dnc_statuses = settings.get_salesforce_dnc_statuses
        blocked_count = 0
        all_blocked_phones = []

        for record in records:
            status = (record.get('Status') or '').strip().lower()
            sf_id = record.get('Id', 'unknown')
            name = f"{record.get('FirstName', '') or ''} {record.get('LastName', '') or ''}".strip()

            logger.info(f"[SF-DNC] Processing SF Lead {sf_id} ({name}): status='{status}'")

            if status not in dnc_statuses:
                logger.info(f"[SF-DNC] Status '{status}' not in DNC list {dnc_statuses}, skipping")
                continue

            # Try both Phone and MobilePhone fields
            phones_to_check = []
            for field in ['Phone', 'MobilePhone']:
                raw_phone = record.get(field)
                if raw_phone:
                    normalized = normalize_phone_to_e164(raw_phone)
                    if normalized and normalized not in phones_to_check:
                        phones_to_check.append(normalized)

            if not phones_to_check:
                logger.warning(f"[SF-DNC] No valid phone for SF Lead {sf_id}, skipping")
                continue

            # Find matching PowerDialerLeads by phone number
            matching_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number.in_(phones_to_check),
                PowerDialerLead.dialer_status != 'do_not_call',  # Skip already blocked
            ).all()

            if not matching_leads:
                logger.info(f"[SF-DNC] No matching dialer leads for phones {phones_to_check}")
                continue

            # Block each matching lead
            reason = f"salesforce_dnc:{status}"
            for lead in matching_leads:
                lead.dialer_status = 'do_not_call'
                lead.blocked_at = datetime.utcnow()
                lead.blocked_reason = reason
                blocked_count += 1
                logger.info(
                    f"[SF-DNC] Blocked lead {lead.id} ({lead.phone_number}) - "
                    f"SF status: '{status}', SF ID: {sf_id}"
                )

            all_blocked_phones.extend(phones_to_check)

        db.commit()

        # Update in-memory blocked numbers across all active rep sessions
        if all_blocked_phones:
            _update_in_memory_blocked_numbers(all_blocked_phones, "salesforce_dnc")

        logger.info(f"[SF-DNC] Completed: blocked {blocked_count} lead(s)")

    except Exception as e:
        logger.error(f"[SF-DNC] Error processing webhook: {e}", exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass

    # ALWAYS return 200 with SOAP ACK to prevent Salesforce retries
    return Response(
        content=SALESFORCE_ACK_RESPONSE,
        media_type="text/xml",
        status_code=200,
    )
