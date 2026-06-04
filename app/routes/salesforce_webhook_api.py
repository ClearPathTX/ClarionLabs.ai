"""
Salesforce Lead Status Webhook - Two-tier allowlist model for dialer sync.

Receives Salesforce Outbound Messages when a lead's Status field changes,
then applies a three-way decision:

1. DNC statuses (SALESFORCE_DNC_STATUSES) → HARD BLOCK
   Sets dialer_status='do_not_call'. Lead is permanently removed.
   Examples: Do Not Call, Not Valid, Deceased

2. Dialable statuses (SALESFORCE_DIALABLE_STATUSES) → NO ACTION
   Lead stays in the dialer queue. These are the statuses where calling is appropriate.
   Examples: Open, Not Answering, Needs Follow Up, Missed Call

3. Everything else → SOFT REMOVE
   Sets dialer_status='contacted'. Lead is removed from active dialing.
   This is the safe-by-default behavior: any new SF status not on the
   dialable allowlist gets blocked without code changes.
   Examples: Pending VOB, Referred Out, Needs Assessment, Admitted

SALESFORCE SETUP (Record-Triggered Flow):
==========================================
1. Flow: Setup > Flows > New Record-Triggered Flow
   - Object: Lead
   - Trigger: "A record is updated"
   - Condition: "Status Is Changed" = True
   - Action: Send Outbound Message

2. Outbound Message (Setup > Outbound Messages):
   - Endpoint URL: https://api.clarionlabs.ai/salesforce/dnc-webhook?secret=YOUR_SALESFORCE_WEBHOOK_SECRET
   - Fields to send: Id, Phone, MobilePhone, Status, FirstName, LastName
   - Send Session ID: unchecked

3. Activate the Flow.
"""

import logging
import re
from xml.etree import ElementTree as ET
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.security import verify_salesforce_webhook
from app.db.session import get_db
from app.models.sqlalchemy_models import PowerDialerLead, LeadMessage
from app.services.salesforce_service import meta_lead_id_variants
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.services.lead_duplicate_sync import sync_lead_status_to_duplicates
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import webhook_payload_limit, log_webhook_failure

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/salesforce",
    tags=["Salesforce Integration"],
)


def _sf_ip_key(request: Request) -> str:
    """Rate-limit key: source IP."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


# =============================================================================
# Pydantic Schemas
# =============================================================================

class KeepInDialerRequest(BaseModel):
    """Request to toggle keep_in_dialer flag for a lead."""
    meta_lead_id: Optional[str] = Field(None, description="Meta lead ID for unique lead identification")
    phone: Optional[str] = Field(None, description="Phone number of the lead (fallback if meta_lead_id not provided)")
    keep_in_dialer: bool = Field(..., description="True to keep in dialer, False to remove")


class KeepInDialerResponse(BaseModel):
    """Response for keep_in_dialer toggle."""
    success: bool
    updated_count: int
    message: str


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

    Returns list of dicts with keys: Phone, MobilePhone, Status, Id, FirstName, LastName, meta_lead_id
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

            # Extract custom meta_lead_id field (Meta_Lead_ID__c in Salesforce)
            for custom_field_name in ['Meta_Lead_ID__c', 'meta_lead_id__c', 'Meta_Lead_Id__c']:
                elem = sobject.find(f'sf:{custom_field_name}', SOAP_NAMESPACES)
                if elem is None:
                    elem = sobject.find(custom_field_name)
                if elem is not None and elem.text:
                    record['meta_lead_id'] = elem.text.strip()
                    break
            else:
                record['meta_lead_id'] = None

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
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(rate_limit(50, 60, key_func=_sf_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
):
    """
    Receive Salesforce Outbound Message for lead status changes.

    Always stores the raw SF status in sf_status_override on matched leads.

    Dialable statuses (the only ones that keep a lead in the queue):
    1. "Attempted Contact"   → dialer_status='scheduled', next_retry_at=now+5min
    2. "Long Term Follow Up" → dialer_status='scheduled', next_retry_at=now+7d
    3. "Open"                → no action; queue's 15-min age gate decides
    (Plus no-SF-status leads, which are handled the same as Open.)

    Everything else is non-dialable:
    - DNC statuses (SALESFORCE_DNC_STATUSES) → hard block: dialer_status='do_not_call'
    - Any other status (Not Answering, Missed Call, Needs Follow Up, etc.)
      → soft remove: dialer_status='contacted', blocked_at=now. Reps must
      explicitly bounce these back via "Attempted Contact" to re-engage.

    Note: SF does not fire an Outbound Message for the default "Open" status
    on lead creation (ISCHANGED returns false on insert). Open-lead age-gating
    is handled in the dialer queue query, not here.

    Always returns 200 with SOAP ACK to prevent Salesforce retries.
    """
    try:
        body = await request.body()
        source_ip = request.client.host if request.client else "unknown"
        logger.info(f"[SF-WEBHOOK] Received Salesforce Outbound Message ({len(body)} bytes), source_ip={source_ip}")
        logger.debug(f"[SF-WEBHOOK] Raw XML: {body[:2000]}")

        records = parse_salesforce_outbound_message(body)
        logger.info(f"[SF-WEBHOOK] Parsed {len(records)} notification(s)")

        # Redis idempotency
        from app.services.cache_service import get_redis_client
        redis_client = get_redis_client()

        dnc_statuses = settings.get_salesforce_dnc_statuses
        hard_blocked_count = 0
        soft_removed_count = 0
        skipped_count = 0
        activated_count = 0
        all_blocked_phones = []

        for record in records:
            status = (record.get('Status') or '').strip().lower()
            raw_status = (record.get('Status') or '').strip()  # Preserve original case for storage
            sf_id = record.get('Id', 'unknown')

            # Redis dedup: skip if we already processed this SF lead + status combo
            dedup_key = f"sf_webhook:{sf_id}:{status}"
            if redis_client:
                try:
                    if redis_client.exists(dedup_key):
                        logger.info(f"[SF-WEBHOOK] Duplicate (Redis): sf_id={sf_id}, status={status}")
                        skipped_count += 1
                        continue
                except Exception as e:
                    logger.warning(f"[SF-WEBHOOK] Redis dedup check failed: {e}")
            name = f"{record.get('FirstName', '') or ''} {record.get('LastName', '') or ''}".strip()
            meta_lead_id = record.get('meta_lead_id')

            logger.info(f"[SF-WEBHOOK] Processing SF Lead {sf_id}: status='{status}', meta_lead_id={meta_lead_id}")

            # Build match filter (shared across all tiers)
            if meta_lead_id:
                id_variants = meta_lead_id_variants(meta_lead_id)
                match_filter = PowerDialerLead.meta_lead_id.in_(id_variants)
                match_desc = f"meta_lead_id={meta_lead_id}"
            else:
                from app.core.pii_encryption import compute_pii_hash
                phone_hashes = []
                for field in ['Phone', 'MobilePhone']:
                    raw_phone = record.get(field)
                    if raw_phone:
                        normalized = normalize_phone_to_e164(raw_phone)
                        if normalized:
                            h = compute_pii_hash(normalized, "phone")
                            if h and h not in phone_hashes:
                                phone_hashes.append(h)

                if not phone_hashes:
                    logger.warning(f"[SF-WEBHOOK] No meta_lead_id or valid phone for SF Lead {sf_id}, skipping")
                    continue

                match_filter = PowerDialerLead.phone_number_hash.in_(phone_hashes)
                match_desc = f"phone_hashes={len(phone_hashes)}"
                logger.warning(f"[SF-WEBHOOK] No meta_lead_id for SF Lead {sf_id}, falling back to phone hash matching")

            # ================================================================
            # SPECIAL CASE: "Attempted Contact" or "Long Term Follow Up"
            #   → (re)schedule lead for dialer
            #     - "attempted contact":   5 min   (rep is actively working this lead)
            #     - "long term follow up": 7 days  (cold-list, don't churn)
            # Age-group bucketing remains driven by the lead's original
            # created_time — we do NOT touch it here, so a long-sitting lead
            # will land in whichever bucket its actual age dictates.
            # ================================================================
            if status in ("attempted contact", "long term follow up"):
                ac_query = db.query(PowerDialerLead).filter(match_filter)
                if not meta_lead_id:
                    ac_query = ac_query.filter(PowerDialerLead.organization_id == CLEARPATH_ORG_ID)
                matching_leads = ac_query.all()

                if not matching_leads:
                    logger.info(f"[SF-WEBHOOK] No matching leads for {match_desc} ({status})")
                    continue

                now = datetime.utcnow()
                if status == "long term follow up":
                    activate_at = now + timedelta(days=7)
                else:
                    activate_at = now + timedelta(minutes=5)
                for lead in matching_leads:
                    lead.sf_status_override = raw_status
                    lead.updated_at = now
                    lead.keep_in_dialer = True
                    lead.dialer_status = 'scheduled'
                    lead.next_retry_at = activate_at
                    lead.blocked_at = None
                    lead.blocked_reason = None
                    lead.attempts = 0
                    activated_count += 1
                    logger.info(
                        f"[SF-WEBHOOK] SCHEDULED lead {lead.id} - "
                        f"'{raw_status}' → will enter queue at {activate_at.isoformat()}, SF ID: {sf_id}"
                    )

                continue

            # ================================================================
            # Tier 2: "Open" — the only non-DNC status that stays dialable.
            # Stores SF status; the dialer queue's 15-min age gate decides
            # when it's pickable. Every other SF status (Not Answering,
            # Missed Call, Needs Follow Up, etc.) falls through to Tier 3.
            # ================================================================
            if status == "open":
                dial_query = db.query(PowerDialerLead).filter(match_filter)
                if not meta_lead_id:
                    dial_query = dial_query.filter(PowerDialerLead.organization_id == CLEARPATH_ORG_ID)
                matching_leads = dial_query.all()

                for lead in matching_leads:
                    lead.sf_status_override = raw_status
                    lead.updated_at = datetime.utcnow()

                logger.info(f"[SF-WEBHOOK] Status 'open' is dialable, stored on {len(matching_leads)} lead(s)")
                skipped_count += 1
                continue

            # ================================================================
            # Tier 1: DNC status — hard block + store SF status
            # ================================================================
            if status in dnc_statuses:
                dnc_query = db.query(PowerDialerLead).filter(
                    match_filter,
                    PowerDialerLead.dialer_status != 'do_not_call',
                )
                if not meta_lead_id:
                    dnc_query = dnc_query.filter(PowerDialerLead.organization_id == CLEARPATH_ORG_ID)
                matching_leads = dnc_query.all()

                if not matching_leads:
                    logger.info(f"[SF-WEBHOOK] No matching dialer leads for {match_desc}")
                    continue

                reason = f"salesforce_dnc:{status}"[:200]
                for lead in matching_leads:
                    lead.dialer_status = 'do_not_call'
                    lead.blocked_at = datetime.utcnow()
                    lead.blocked_reason = reason
                    lead.sf_status_override = raw_status
                    hard_blocked_count += 1
                    logger.info(
                        f"[SF-WEBHOOK] HARD BLOCK lead {lead.id} (meta_lead_id={lead.meta_lead_id}) - "
                        f"SF status: '{status}', SF ID: {sf_id}"
                    )
                    if lead.phone_number:
                        all_blocked_phones.append(lead.phone_number)
                    # Sync to all duplicates across facilities
                    sync_lead_status_to_duplicates(
                        db=db, lead_id=lead.id, phone_number=lead.phone_number,
                        new_status='do_not_call', reason=reason,
                        source_facility=lead.facility_name,
                    )

                continue

            # ================================================================
            # Tier 3: Non-dialable status — soft remove + store SF status
            # ================================================================
            soft_query = db.query(PowerDialerLead).filter(
                match_filter,
                PowerDialerLead.dialer_status.notin_(['do_not_call', 'contacted']),
            )
            if not meta_lead_id:
                soft_query = soft_query.filter(PowerDialerLead.organization_id == CLEARPATH_ORG_ID)
            matching_leads = soft_query.all()

            if not matching_leads:
                logger.info(f"[SF-WEBHOOK] No matching active dialer leads for {match_desc}")
                continue

            reason = f"salesforce_status:{status}"[:200]
            for lead in matching_leads:
                lead.dialer_status = 'contacted'
                lead.blocked_at = datetime.utcnow()
                lead.blocked_reason = reason
                lead.sf_status_override = raw_status
                soft_removed_count += 1
                logger.info(
                    f"[SF-WEBHOOK] SOFT REMOVE lead {lead.id} (meta_lead_id={lead.meta_lead_id}) - "
                    f"SF status: '{status}', SF ID: {sf_id}"
                )
                if lead.phone_number:
                    all_blocked_phones.append(lead.phone_number)
                # Sync to all duplicates across facilities
                sync_lead_status_to_duplicates(
                    db=db, lead_id=lead.id, phone_number=lead.phone_number,
                    new_status='contacted', reason=reason,
                    source_facility=lead.facility_name,
                )

        db.commit()

        # Mark all processed records in Redis for idempotency
        if redis_client:
            for record in records:
                _sf_id = record.get('Id', 'unknown')
                _status = (record.get('Status') or '').strip().lower()
                try:
                    redis_client.setex(f"sf_webhook:{_sf_id}:{_status}", 3600, "1")
                except Exception:
                    pass

        # Update in-memory blocked numbers across all active rep sessions
        if all_blocked_phones:
            _update_in_memory_blocked_numbers(all_blocked_phones, "salesforce_status_change")

        logger.info(
            f"[SF-WEBHOOK] Completed: hard_blocked={hard_blocked_count}, "
            f"soft_removed={soft_removed_count}, activated={activated_count}, "
            f"skipped_dialable={skipped_count}"
        )

    except Exception as e:
        logger.error(f"[SF-WEBHOOK] Error processing webhook: {e}", exc_info=True)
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


@router.post("/keep-in-dialer", response_model=KeepInDialerResponse)
async def salesforce_keep_in_dialer_toggle(
    request: KeepInDialerRequest,
    _auth: str = Depends(verify_salesforce_webhook),
    db: Session = Depends(get_db),
):
    """
    Toggle keep_in_dialer flag for a lead identified by meta_lead_id.

    Called by Salesforce Flow when the Keep_in_Dialer__c checkbox changes.
    Uses meta_lead_id as the unique identifier. Falls back to phone matching
    if meta_lead_id is not provided (for backwards compatibility during backfill).

    Authentication: ?secret=YOUR_SALESFORCE_WEBHOOK_SECRET

    Example Flow POST body:
    {
        "meta_lead_id": "{!$Record.Meta_Lead_ID__c}",
        "phone": "{!$Record.Phone}",
        "keep_in_dialer": {!$Record.Keep_in_Dialer__c}
    }
    """
    try:
        # Match by meta_lead_id (preferred) or fall back to phone
        if request.meta_lead_id:
            id_variants = meta_lead_id_variants(request.meta_lead_id)
            matching_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id.in_(id_variants)
            ).all()
            match_desc = f"meta_lead_id={request.meta_lead_id}"
        elif request.phone:
            from app.core.pii_encryption import compute_pii_hash
            normalized = normalize_phone_to_e164(request.phone)
            phone_hash = compute_pii_hash(normalized if normalized else request.phone, "phone")

            matching_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number_hash == phone_hash,
                PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            ).all()
            match_desc = f"phone_hash={request.phone}"
            logger.warning(f"[SF-KEEP-IN-DIALER] No meta_lead_id provided, falling back to phone hash matching")
        else:
            return KeepInDialerResponse(
                success=False,
                updated_count=0,
                message="Either meta_lead_id or phone must be provided"
            )

        if not matching_leads:
            logger.warning(f"[SF-KEEP-IN-DIALER] No leads found with {match_desc}")
            return KeepInDialerResponse(
                success=True,
                updated_count=0,
                message=f"No leads found with {match_desc}"
            )

        # Update matching lead(s)
        updated_count = 0
        for lead in matching_leads:
            lead.keep_in_dialer = request.keep_in_dialer
            lead.updated_at = datetime.utcnow()
            updated_count += 1
            logger.info(
                f"[SF-KEEP-IN-DIALER] Updated lead {lead.id} (meta_lead_id={lead.meta_lead_id}, "
                f"phone={lead.phone_number}): keep_in_dialer={request.keep_in_dialer}"
            )

        db.commit()

        message = f"{updated_count} lead(s) {'added to' if request.keep_in_dialer else 'removed from'} dialer queue"
        logger.info(f"[SF-KEEP-IN-DIALER] {message}")

        return KeepInDialerResponse(
            success=True,
            updated_count=updated_count,
            message=message
        )

    except Exception as e:
        logger.error(f"[SF-KEEP-IN-DIALER] Error: {e}", exc_info=True)
        db.rollback()
        return KeepInDialerResponse(
            success=False,
            updated_count=0,
            message=f"Error: {str(e)}"
        )


@router.get("/keep-in-dialer-simple", response_model=KeepInDialerResponse)
async def salesforce_keep_in_dialer_simple(
    keep_in_dialer: bool,
    meta_lead_id: Optional[str] = None,
    phone: Optional[str] = None,
    _auth: str = Depends(verify_salesforce_webhook),
    db: Session = Depends(get_db),
):
    """
    Simplified endpoint for toggling keep_in_dialer flag using query parameters.

    Uses meta_lead_id as the unique identifier. Falls back to phone matching
    if meta_lead_id is not provided (for backwards compatibility during backfill).

    Authentication: ?secret=YOUR_SALESFORCE_WEBHOOK_SECRET

    Query Parameters:
    - meta_lead_id: Meta lead ID for unique identification (preferred)
    - phone: Phone number - fallback if meta_lead_id not provided
    - keep_in_dialer: true or false

    Example URL:
    GET /salesforce/keep-in-dialer-simple?meta_lead_id={!$Record.Meta_Lead_ID__c}&keep_in_dialer={!$Record.Keep_In_Dialer_Clarion__c}&secret=YOUR_SECRET
    """
    try:
        # Match by meta_lead_id (preferred) or fall back to phone
        if meta_lead_id:
            id_variants = meta_lead_id_variants(meta_lead_id)
            matching_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id.in_(id_variants)
            ).all()
            match_desc = f"meta_lead_id={meta_lead_id}"
        elif phone:
            phones_to_check = []
            normalized = normalize_phone_to_e164(phone)
            if normalized:
                phones_to_check.append(normalized)
                ten_digit = normalized.replace('+1', '')
                phones_to_check.append(ten_digit)
            else:
                phones_to_check.append(phone)

            matching_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number.in_(phones_to_check),
                PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            ).all()
            match_desc = f"phone={phone}"
            logger.warning(f"[SF-KEEP-IN-DIALER-SIMPLE] No meta_lead_id provided, falling back to phone matching")
        else:
            return KeepInDialerResponse(
                success=False,
                updated_count=0,
                message="Either meta_lead_id or phone must be provided"
            )

        if not matching_leads:
            logger.warning(f"[SF-KEEP-IN-DIALER-SIMPLE] No leads found with {match_desc}")
            return KeepInDialerResponse(
                success=True,
                updated_count=0,
                message=f"No leads found with {match_desc}"
            )

        # Update matching lead(s)
        updated_count = 0
        for lead in matching_leads:
            lead.keep_in_dialer = keep_in_dialer
            lead.updated_at = datetime.utcnow()
            updated_count += 1
            logger.info(
                f"[SF-KEEP-IN-DIALER-SIMPLE] Updated lead {lead.id} (meta_lead_id={lead.meta_lead_id}, "
                f"phone={lead.phone_number}): keep_in_dialer={keep_in_dialer}"
            )

        db.commit()

        message = f"{updated_count} lead(s) {'added to' if keep_in_dialer else 'removed from'} dialer queue"
        logger.info(f"[SF-KEEP-IN-DIALER-SIMPLE] {message}")

        return KeepInDialerResponse(
            success=True,
            updated_count=updated_count,
            message=message
        )

    except Exception as e:
        logger.error(f"[SF-KEEP-IN-DIALER-SIMPLE] Error: {e}", exc_info=True)
        db.rollback()
        return KeepInDialerResponse(
            success=False,
            updated_count=0,
            message=f"Error: {str(e)}"
        )


