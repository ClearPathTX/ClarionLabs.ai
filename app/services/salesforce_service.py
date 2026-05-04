"""
Salesforce Integration Service

Handles all Salesforce API interactions for the Power Dialer:
- Activity logging (creating Tasks for call attempts)
- Lead status updates and note syncing
- Lead ID lookup by phone number
- Status picklist retrieval

Design principles:
- All operations are async and non-blocking
- Failures are logged but never interrupt dialer operations
- Uses JWT Bearer flow with service account (shared across all dialer users)
- Creates its own database sessions for background tasks
"""

import asyncio
import time
import jwt
from datetime import datetime
from typing import Optional, Dict, List, Tuple
import re

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import PowerDialerLead


class SalesforceAPIError(Exception):
    """Raised when Salesforce API calls fail"""
    pass


# Cache for the access token
# worker-safe: per-worker fragmentation = N× JWT-bearer token fetches per
# expiry cycle. SF allows plenty. Move to Redis in Phase 3 when we add
# higher worker counts (4+) — at that point the token-refresh rate
# starts to matter.
_token_cache: Dict[str, any] = {
    "access_token": None,
    "instance_url": None,
    "expires_at": 0
}

# In-process cache mapping rep email → Salesforce User Id. Populated lazily
# on first claim/keep-in-dialer submission per rep, then reused for the
# lifetime of the worker. Email is a stable identity for the rep's SF login
# in this org (every rep logs into Salesforce with their company email).
_sf_user_id_cache: Dict[str, str] = {}

# Salesforce Short_Call_Note__c is a 255-char field. We append timestamped
# entries; if existing content + the new entry overflow 255, the PATCH 400s
# with STRING_TOO_LONG and the rep silently loses their note.
SHORT_CALL_NOTE_MAX_LEN = 255


def is_salesforce_configured() -> bool:
    """Check if Salesforce JWT Bearer flow is configured."""
    return bool(
        settings.SALESFORCE_CONSUMER_KEY
        and settings.SALESFORCE_USERNAME
        and settings.SALESFORCE_PRIVATE_KEY
    )


async def get_salesforce_access_token() -> Tuple[str, str]:
    """
    Get a valid Salesforce access token using JWT Bearer flow.

    Uses cached token if still valid, otherwise requests a new one.

    Returns:
        Tuple of (access_token, instance_url)

    Raises:
        SalesforceAPIError: If authentication fails
    """
    global _token_cache

    # Check if we have a valid cached token (with 5 min buffer)
    if (_token_cache["access_token"]
        and _token_cache["instance_url"]
        and _token_cache["expires_at"] > time.time() + 300):
        return (_token_cache["access_token"], _token_cache["instance_url"])

    # Validate required settings
    if not settings.SALESFORCE_CONSUMER_KEY:
        raise SalesforceAPIError("SALESFORCE_CONSUMER_KEY not configured")
    if not settings.SALESFORCE_USERNAME:
        raise SalesforceAPIError("SALESFORCE_USERNAME not configured")
    if not settings.SALESFORCE_PRIVATE_KEY:
        raise SalesforceAPIError("SALESFORCE_PRIVATE_KEY_CONTENT not configured")

    # Build JWT claim
    now = int(time.time())
    claim = {
        "iss": settings.SALESFORCE_CONSUMER_KEY,
        "sub": settings.SALESFORCE_USERNAME,
        "aud": settings.SALESFORCE_LOGIN_URL,
        "exp": now + 300  # 5 minute expiry
    }

    # Parse private key (handle escaped newlines from env var)
    private_key = settings.SALESFORCE_PRIVATE_KEY.replace("\\n", "\n")

    # Sign JWT
    try:
        assertion = jwt.encode(claim, private_key, algorithm="RS256")
    except Exception as e:
        raise SalesforceAPIError(f"Failed to sign JWT: {e}")

    # Request access token
    token_url = f"{settings.SALESFORCE_LOGIN_URL}/services/oauth2/token"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                token_url,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion
                }
            )

            if response.status_code != 200:
                error_text = response.text
                logger.error(f"Salesforce JWT auth failed: {response.status_code} - {error_text}")
                raise SalesforceAPIError(f"Authentication failed: {error_text}")

            data = response.json()
            access_token = data["access_token"]
            instance_url = getattr(settings, 'SALESFORCE_INSTANCE_URL', None) or data.get("instance_url")

            # Cache the token (Salesforce JWT tokens are valid for ~2 hours)
            _token_cache["access_token"] = access_token
            _token_cache["instance_url"] = instance_url
            _token_cache["expires_at"] = now + 7200  # 2 hours

            logger.info(f"Salesforce JWT auth successful, instance: {instance_url}")
            return (access_token, instance_url)

    except httpx.RequestError as e:
        raise SalesforceAPIError(f"Network error during authentication: {e}")


def normalize_phone_number(phone: str) -> List[str]:
    """
    Generate variants of a phone number for Salesforce lookup.

    Salesforce may store phone numbers in various formats:
    - E.164: +15551234567
    - 10-digit: 5551234567
    - Formatted: (555) 123-4567

    Args:
        phone: Input phone number

    Returns:
        List of phone number variants to try
    """
    # Strip all non-digit characters
    digits = re.sub(r'\D', '', phone)

    variants = []

    # Add original
    variants.append(phone)

    # Add E.164 format if it looks like a US number
    if len(digits) == 10:
        variants.append(f"+1{digits}")
        variants.append(digits)
    elif len(digits) == 11 and digits.startswith('1'):
        variants.append(f"+{digits}")
        variants.append(digits[1:])  # Without country code

    # Add formatted version
    if len(digits) == 10:
        variants.append(f"({digits[:3]}) {digits[3:6]}-{digits[6:]}")

    return list(set(variants))  # Remove duplicates


async def find_or_query_salesforce_lead_id(
    lead: PowerDialerLead,
    access_token: str,
    instance_url: str,
) -> Optional[str]:
    """
    Get the Salesforce Lead ID for a Power Dialer lead.

    First checks if we've already stored the ID. If not, queries Salesforce by phone.
    Does NOT cache the result to the database — callers are responsible for persisting
    the returned SF lead ID with a short-lived DB session.

    Args:
        lead: PowerDialerLead record (can be detached/expunged from session)
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        Salesforce Lead ID (18 characters) if found, None otherwise
    """
    # Check if we already have the ID stored
    if lead.salesforce_lead_id:
        logger.debug(f"Using cached Salesforce Lead ID for lead {lead.id}: {lead.salesforce_lead_id}")
        return lead.salesforce_lead_id

    # Query Salesforce by phone number + facility for precise matching
    phone_variants = normalize_phone_number(lead.phone_number)
    facility_name = getattr(lead, 'facility_name', None)
    from app.core.pii_masking import mask_phone
    logger.info(f"Querying Salesforce for lead {lead.id} by phone: {mask_phone(lead.phone_number)}, facility: {facility_name}")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            # Build SOQL query to search for Lead by phone
            phone_conditions = " OR ".join([f"Phone = '{p}'" for p in phone_variants])

            # Strategy: Try phone + facility first, then fall back to phone only
            # This handles duplicate leads (same person, multiple facility forms)
            sf_lead_id = None

            if facility_name:
                # Escape single quotes in facility name for SOQL
                safe_facility = facility_name.replace("'", "\\'")
                soql = (
                    f"SELECT Id FROM Lead "
                    f"WHERE ({phone_conditions}) AND Facility__c = '{safe_facility}' "
                    f"ORDER BY CreatedDate DESC LIMIT 1"
                )

                response = await client.get(
                    f"{instance_url}/services/data/v59.0/query",
                    params={"q": soql},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json"
                    }
                )

                if response.status_code == 200:
                    data = response.json()
                    records = data.get("records", [])
                    if records:
                        sf_lead_id = records[0]["Id"]
                        logger.info(f"Found Salesforce Lead by phone+facility for lead {lead.id}: {sf_lead_id}")

            # Fallback: query by phone only if facility match didn't find anything
            if not sf_lead_id:
                soql = f"SELECT Id FROM Lead WHERE ({phone_conditions}) ORDER BY CreatedDate DESC LIMIT 1"

                response = await client.get(
                    f"{instance_url}/services/data/v59.0/query",
                    params={"q": soql},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json"
                    }
                )

                if response.status_code != 200:
                    logger.warning(f"Salesforce Lead query failed for lead {lead.id}: {response.status_code} {response.text}")
                    return None

                data = response.json()
                records = data.get("records", [])

                if not records:
                    logger.info(f"No Salesforce Lead found for lead {lead.id}")
                    return None

                sf_lead_id = records[0]["Id"]
                logger.info(f"Found Salesforce Lead by phone (fallback) for lead {lead.id}: {sf_lead_id}")

            return sf_lead_id

    except Exception as e:
        logger.error(f"Error querying Salesforce Lead by phone for lead {lead.id}: {e}")
        return None


def clean_meta_lead_id(meta_lead_id: Optional[str]) -> Optional[str]:
    """Strip prefixes like 'l:' from meta_lead_id values to get the raw numeric ID."""
    if not meta_lead_id:
        return None
    if meta_lead_id.startswith("l:"):
        return meta_lead_id[2:]
    return meta_lead_id


def meta_lead_id_variants(meta_lead_id: Optional[str]) -> List[str]:
    """
    Return all possible formats of a meta_lead_id for matching.

    Some IDs are stored with 'l:' prefix (e.g. 'l:1949079792705115')
    and some without (e.g. '1949079792705115'). Salesforce may store
    either format. This returns both variants for robust matching.
    """
    if not meta_lead_id:
        return []
    cleaned = clean_meta_lead_id(meta_lead_id)
    if not cleaned:
        return []
    return [cleaned, f"l:{cleaned}"]


async def update_salesforce_lead_fields(
    salesforce_lead_id: str,
    fields: Dict[str, any],
    access_token: str,
    instance_url: str
) -> bool:
    """
    Update arbitrary fields on a Salesforce Lead record.

    Args:
        salesforce_lead_id: The Salesforce Lead ID (18-char)
        fields: Dict of field API names to values (e.g. {"Meta_Lead_ID__c": "123", "Insurance__c": "Blue Cross"})
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        True if successful, False otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json=fields,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 204]:
                logger.error(f"Salesforce Lead update failed for {salesforce_lead_id}: {response.status_code} {response.text}")
                return False

            logger.info(f"Updated Salesforce Lead {salesforce_lead_id} with fields: {list(fields.keys())}")
            return True

    except Exception as e:
        logger.error(f"Error updating Salesforce Lead {salesforce_lead_id}: {e}")
        return False


async def find_salesforce_lead_by_meta_id(
    meta_lead_id: str,
    access_token: str,
    instance_url: str
) -> Optional[str]:
    """
    Find a Salesforce Lead by Meta_Lead_ID__c for exact unique matching.

    Args:
        meta_lead_id: The Meta Lead ID to search for
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        Salesforce Lead ID (18-char) if found, None otherwise
    """
    try:
        variants = meta_lead_id_variants(meta_lead_id)
        if not variants:
            return None

        # Build OR condition to match both 'l:123' and '123' formats in Salesforce
        conditions = " OR ".join([f"Meta_Lead_ID__c = '{v.replace(chr(39), chr(92)+chr(39))}'" for v in variants])
        soql = f"SELECT Id FROM Lead WHERE ({conditions}) LIMIT 1"

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": soql},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code != 200:
                logger.warning(f"Salesforce Meta_Lead_ID__c query failed: {response.status_code} {response.text}")
                return None

            records = response.json().get("records", [])
            if records:
                sf_id = records[0]["Id"]
                logger.debug(f"Found Salesforce Lead by Meta_Lead_ID__c={meta_lead_id}: {sf_id}")
                return sf_id

            return None

    except Exception as e:
        logger.error(f"Error querying Salesforce by Meta_Lead_ID__c={meta_lead_id}: {e}")
        return None


# Keywords indicating the key holds a provider/carrier NAME (not yes/no)
_PROVIDER_KEYWORDS = ["insurance_provider", "insurance_carrier"]
# Patterns for yes/no insurance questions — skip these as provider names
_YESNO_PATTERNS = ["do_you_actively", "do_you_have", "do_you_know"]


def _clean_insurance_value(value) -> Optional[str]:
    """Clean an insurance value from form_responses."""
    if value and isinstance(value, str) and value.strip():
        return value.strip().replace("_", " ")
    return None


def extract_insurance_provider(form_responses: Optional[Dict]) -> Optional[str]:
    """
    Extract insurance provider from form_responses JSONB.

    Uses a multi-pass dynamic approach to handle varying field names
    across different Meta lead forms:
      1. Exact known keys (highest confidence)
      2. Dynamic match on keys containing "insurance_provider" or "insurance_carrier"
      3. Keys about "who provides your insurance" (often has the provider name)
      4. Any key containing "insurance" that isn't a yes/no question

    Args:
        form_responses: JSONB dict from PowerDialerLead.form_responses

    Returns:
        Insurance provider string (cleaned) or None
    """
    if not form_responses or not isinstance(form_responses, dict):
        return None

    # Pass 1: Exact known keys (highest confidence)
    for key in [
        "who_is_your_insurance_provider?",
        "who_is_your_insurance_provider",
        "who_is_your_insurance_carrier?",
        "who_is_your_insurance_carrier",
        "insurance_provider",
    ]:
        result = _clean_insurance_value(form_responses.get(key))
        if result:
            return result

    # Pass 2: Dynamic — any key containing "insurance_provider" or "insurance_carrier"
    for key, value in form_responses.items():
        lower_key = key.lower()
        if any(kw in lower_key for kw in _PROVIDER_KEYWORDS):
            result = _clean_insurance_value(value)
            if result:
                return result

    # Pass 3: "who provides your insurance" (often has provider name like "medicare / medicaid")
    for key, value in form_responses.items():
        if "provides_your_insurance" in key.lower() or "provides your insurance" in key.lower():
            result = _clean_insurance_value(value)
            if result:
                return result

    # Pass 4: Any key containing "insurance" that isn't a yes/no question
    for key, value in form_responses.items():
        lower_key = key.lower()
        if "insurance" in lower_key:
            if any(skip in lower_key for skip in _YESNO_PATTERNS):
                continue
            result = _clean_insurance_value(value)
            if result:
                return result

    return None


async def sync_insurance_to_salesforce(
    lead: PowerDialerLead,
    access_token: str,
    instance_url: str,
    marketing_db: Session
) -> Optional[str]:
    """
    Find the matching Salesforce lead, cache its ID, and push Insurance__c if available.

    1. Find SF lead by Meta_Lead_ID__c (then phone fallback)
    2. Cache salesforce_lead_id back to our DB (always, even without insurance)
    3. If insurance data exists, push Insurance__c + Meta_Lead_ID__c to SF

    Args:
        lead: PowerDialerLead record with meta_lead_id and form_responses
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL
        marketing_db: Marketing database session (for caching SF lead ID)

    Returns:
        Salesforce Lead ID if found, None otherwise
    """
    if not lead.meta_lead_id:
        return None

    try:
        # Mark that we've attempted a sync (for retry logic)
        # Only set on first attempt — don't update on retries
        if not lead.salesforce_sync_attempted_at:
            lead.salesforce_sync_attempted_at = datetime.utcnow()
            try:
                marketing_db.commit()
            except Exception:
                marketing_db.rollback()

        # 1. Find by Meta_Lead_ID__c (set by instant workflow)
        sf_lead_id = await find_salesforce_lead_by_meta_id(
            lead.meta_lead_id, access_token, instance_url
        )

        # 2. Fall back to phone + most recent if Meta_Lead_ID__c not yet in SF
        if not sf_lead_id:
            sf_lead_id = await find_or_query_salesforce_lead_id(
                lead, access_token, instance_url
            )

        if not sf_lead_id:
            logger.info(f"SF-SYNC: No Salesforce Lead found for lead {lead.id} (meta_lead_id={lead.meta_lead_id})")
            return None

        # 3. Cache salesforce_lead_id back to our DB (always, even without insurance)
        try:
            lead.salesforce_lead_id = sf_lead_id
            lead.salesforce_instance_url = instance_url
            lead.salesforce_link_source = "sync"
            lead.salesforce_last_sync_at = datetime.utcnow()
            marketing_db.commit()
            logger.info(f"SF-SYNC: Cached SF lead ID {sf_lead_id} on PowerDialerLead {lead.id}")
        except Exception as db_err:
            logger.warning(f"SF-SYNC: Failed to cache SF lead ID on lead {lead.id}: {db_err}")
            try:
                marketing_db.rollback()
            except Exception:
                pass

        # 4. Push insurance to SF if available
        insurance = extract_insurance_provider(lead.form_responses)
        if not insurance:
            logger.debug(f"SF-SYNC: No insurance data for lead {lead.id}, SF link cached only")
            return sf_lead_id

        update_fields = {"Insurance__c": insurance}
        cleaned_meta_id = clean_meta_lead_id(lead.meta_lead_id)
        if cleaned_meta_id:
            update_fields["Meta_Lead_ID__c"] = cleaned_meta_id

        success = await update_salesforce_lead_fields(
            sf_lead_id, update_fields, access_token, instance_url
        )

        if success:
            logger.info(f"SF-SYNC: Updated Lead {sf_lead_id} Insurance__c={insurance}")
        else:
            logger.warning(f"SF-SYNC: Failed to update Insurance__c on Lead {sf_lead_id} for lead {lead.id}")

        return sf_lead_id

    except Exception as e:
        logger.error(f"SF-SYNC: Error syncing lead {lead.id} to Salesforce: {e}")
        return None


async def create_salesforce_task(
    salesforce_lead_id: str,
    subject: str,
    description: str,
    call_duration_seconds: Optional[int],
    access_token: str,
    instance_url: str
) -> bool:
    """
    Create a Task activity in Salesforce.

    Args:
        salesforce_lead_id: The Salesforce Lead ID (WhoId)
        subject: Task subject line
        description: Task description/body
        call_duration_seconds: Call duration in seconds
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        True if successful, False otherwise
    """
    try:
        task_data = {
            "WhoId": salesforce_lead_id,
            "Subject": subject,
            "Status": "Completed",
            "Description": description,
            "ActivityDate": datetime.utcnow().date().isoformat(),
            "TaskSubtype": "Call"  # Mark as call activity
        }

        # Add call duration if available
        if call_duration_seconds is not None:
            task_data["CallDurationInSeconds"] = call_duration_seconds

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{instance_url}/services/data/v59.0/sobjects/Task",
                json=task_data,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 201]:
                error_text = response.text
                logger.error(f"Salesforce Task creation failed: {response.status_code} {error_text}")
                # Check if entity was deleted - caller should clear cached ID and retry
                if "ENTITY_IS_DELETED" in error_text:
                    raise SalesforceAPIError("ENTITY_IS_DELETED")
                return False

            result = response.json()
            task_id = result.get("id")
            logger.info(f"Created Salesforce Task {task_id} for Lead {salesforce_lead_id}")
            return True

    except SalesforceAPIError:
        raise  # Re-raise to let caller handle
    except Exception as e:
        logger.error(f"Error creating Salesforce Task: {e}")
        return False


async def get_lead_status_picklist(
    access_token: str,
    instance_url: str
) -> List[Dict[str, str]]:
    """
    Retrieve the available Lead Status picklist values from Salesforce.

    Args:
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        List of dicts with 'value' and 'label' keys
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/describe",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code != 200:
                logger.error(f"Salesforce Lead describe failed: {response.status_code}")
                return []

            data = response.json()

            # Find the Status field
            for field in data.get("fields", []):
                if field.get("name") == "Status":
                    picklist_values = field.get("picklistValues", [])
                    # Filter to only active values
                    active_values = [
                        {"value": pv["value"], "label": pv["label"]}
                        for pv in picklist_values
                        if pv.get("active", False)
                    ]
                    logger.info(f"Retrieved {len(active_values)} Lead status values from Salesforce")
                    return active_values

            logger.warning("Status field not found in Lead describe response")
            return []

    except Exception as e:
        logger.error(f"Error fetching Lead status picklist: {e}")
        return []


async def update_lead_status(
    salesforce_lead_id: str,
    status: str,
    access_token: str,
    instance_url: str
) -> bool:
    """
    Update the Status field on a Salesforce Lead.

    Args:
        salesforce_lead_id: The Salesforce Lead ID
        status: New status value (must be valid picklist value)
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        True if successful, False otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json={"Status": status},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 204]:
                logger.error(f"Salesforce Lead status update failed: {response.status_code} {response.text}")
                return False

            logger.info(f"Updated Salesforce Lead {salesforce_lead_id} status to: {status}")
            return True

    except Exception as e:
        logger.error(f"Error updating Salesforce Lead status: {e}")
        return False


async def get_lead_disposition_picklist(
    access_token: str,
    instance_url: str
) -> List[Dict[str, str]]:
    """
    Retrieve active picklist values for the custom Lead.Disposition__c field.

    Used by the claim modal's Disposition dropdown. Mirrors
    get_lead_status_picklist() but targets the custom Disposition__c
    field specific to this org (confirmed via describe: 50 active values).
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/describe",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code != 200:
                logger.error(f"Salesforce Lead describe failed: {response.status_code}")
                return []

            data = response.json()
            for field in data.get("fields", []):
                if field.get("name") == "Disposition__c":
                    picklist_values = field.get("picklistValues", [])
                    active_values = [
                        {"value": pv["value"], "label": pv["label"]}
                        for pv in picklist_values
                        if pv.get("active", False)
                    ]
                    logger.info(f"Retrieved {len(active_values)} Lead disposition values from Salesforce")
                    return active_values

            logger.warning("Disposition__c field not found in Lead describe response")
            return []

    except Exception as e:
        logger.error(f"Error fetching Lead disposition picklist: {e}")
        return []


async def update_lead_disposition(
    salesforce_lead_id: str,
    disposition: str,
    access_token: str,
    instance_url: str
) -> bool:
    """Update the custom Disposition__c field on a Salesforce Lead."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json={"Disposition__c": disposition},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 204]:
                logger.error(f"Salesforce Lead disposition update failed: {response.status_code} {response.text}")
                return False

            logger.info(f"Updated Salesforce Lead {salesforce_lead_id} Disposition__c to: {disposition}")
            return True

    except Exception as e:
        logger.error(f"Error updating Salesforce Lead disposition: {e}")
        return False


async def update_lead_keep_in_dialer(
    salesforce_lead_id: str,
    keep_in_dialer: bool,
    access_token: str,
    instance_url: str
) -> bool:
    """
    Update the Keep_In_Dialer_Clarion__c checkbox field on a Salesforce Lead.

    Args:
        salesforce_lead_id: The Salesforce Lead ID
        keep_in_dialer: Boolean value for the checkbox
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        True if successful, False otherwise
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json={"Keep_In_Dialer_Clarion__c": keep_in_dialer},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 204]:
                logger.error(f"Salesforce Keep_In_Dialer_Clarion__c update failed: {response.status_code} {response.text}")
                return False

            logger.info(f"Updated Salesforce Lead {salesforce_lead_id} Keep_In_Dialer_Clarion__c to: {keep_in_dialer}")
            return True

    except Exception as e:
        logger.error(f"Error updating Salesforce Keep_In_Dialer_Clarion__c: {e}")
        return False


async def append_to_lead_description(
    salesforce_lead_id: str,
    notes: str,
    access_token: str,
    instance_url: str
) -> Dict[str, any]:
    """
    Append notes to the Lead's Call Note field (Short_Call_Note__c) in Salesforce.

    First fetches the current Call Note, then appends the new notes with a
    timestamp. The Salesforce field is 255 chars total; if appending would
    overflow we truncate the rep's new note (with an explicit "…(truncated)"
    suffix) so SF still accepts the PATCH and the rep's lead-status /
    disposition updates are not orphaned by a STRING_TOO_LONG rejection.

    Returns a structured result instead of a bare bool so the caller can
    surface partial-write outcomes to the rep UI:
        {
            "success": bool,
            "truncated": bool,    # the rep's note was shortened to fit 255
            "chars_dropped": int, # how much was cut (0 if not truncated)
            "error": Optional[str]  # reason on failure
        }
    """
    # Use the custom Call Note field instead of Description (which doesn't exist)
    NOTE_FIELD = "Short_Call_Note__c"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            # First, fetch current Call Note
            response = await client.get(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                params={"fields": NOTE_FIELD},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            current_notes = ""
            if response.status_code != 200:
                # Log the error but continue - we'll just set the notes instead of appending
                logger.warning(f"Failed to fetch Lead {NOTE_FIELD}: {response.status_code} {response.text}")
            else:
                data = response.json()
                current_notes = data.get(NOTE_FIELD, "") or ""

            # Build the candidate updated value.
            timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
            header = f"\n\n--- Power Dialer Call Notes ({timestamp}) ---\n"
            updated_notes = current_notes + header + notes
            truncated = False
            chars_dropped = 0

            if len(updated_notes) > SHORT_CALL_NOTE_MAX_LEN:
                # How much room is left after current_notes + header?
                budget = SHORT_CALL_NOTE_MAX_LEN - len(current_notes) - len(header)
                suffix = "…(truncated)"

                if budget > len(suffix):
                    # Trim the rep's note to fit, leaving room for the suffix.
                    keep = budget - len(suffix)
                    truncated_notes = notes[:keep] + suffix
                    chars_dropped = len(notes) - keep
                    updated_notes = current_notes + header + truncated_notes
                    truncated = True
                    logger.warning(
                        f"Truncated call note for Lead {salesforce_lead_id}: "
                        f"dropped {chars_dropped} chars to fit 255-char Short_Call_Note__c"
                    )
                else:
                    # No room to append even a truncated entry alongside existing
                    # notes — overwrite with just the rep's latest note instead of
                    # silently failing. This is the "existing notes already at
                    # ceiling" edge case.
                    overwrite_budget = SHORT_CALL_NOTE_MAX_LEN - len(header) - len(suffix)
                    if overwrite_budget <= 0:
                        # Header itself doesn't fit — extremely unlikely (header
                        # is ~52 chars). Bail rather than write a malformed entry.
                        return {
                            "success": False,
                            "truncated": False,
                            "chars_dropped": 0,
                            "error": "Salesforce Call Note field cannot fit a timestamped entry",
                        }
                    truncated_notes = notes[:overwrite_budget] + suffix
                    chars_dropped = len(current_notes) + (len(notes) - overwrite_budget)
                    updated_notes = header + truncated_notes
                    truncated = True
                    logger.warning(
                        f"Overwrote call note for Lead {salesforce_lead_id}: "
                        f"existing notes plus new entry exceeded 255 chars"
                    )

            # Update the Lead
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json={NOTE_FIELD: updated_notes},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                }
            )

            if response.status_code not in [200, 204]:
                logger.error(f"Failed to update Lead {NOTE_FIELD}: {response.status_code} {response.text}")
                return {
                    "success": False,
                    "truncated": False,
                    "chars_dropped": 0,
                    "error": f"Salesforce rejected the call note update ({response.status_code})",
                }

            logger.info(
                f"Appended notes to Salesforce Lead {salesforce_lead_id} {NOTE_FIELD}"
                + (f" (truncated, dropped {chars_dropped} chars)" if truncated else "")
            )
            return {
                "success": True,
                "truncated": truncated,
                "chars_dropped": chars_dropped,
                "error": None,
            }

    except Exception as e:
        logger.error(f"Error appending to Lead {NOTE_FIELD}: {e}")
        return {
            "success": False,
            "truncated": False,
            "chars_dropped": 0,
            "error": str(e),
        }


async def resolve_sf_user_id_by_email(
    email: str,
    access_token: str,
    instance_url: str,
) -> Optional[str]:
    """
    Look up a Salesforce User Id by email. Cached in-process per worker.

    Returns None if the user doesn't exist in Salesforce, is inactive, or
    the SOQL query fails. None is also cached (negative cache) to avoid
    repeated lookups for reps who don't have a SF login.
    """
    if not email:
        return None

    cache_key = email.strip().lower()
    if cache_key in _sf_user_id_cache:
        return _sf_user_id_cache[cache_key] or None

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            # Escape single quotes in email for SOQL.
            soql_email = cache_key.replace("'", "\\'")
            response = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": f"SELECT Id FROM User WHERE Email = '{soql_email}' AND IsActive = true LIMIT 1"},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            if response.status_code != 200:
                logger.warning(f"SF User lookup by email failed: {response.status_code} {response.text}")
                # Don't cache transient failures — let the next request retry.
                return None

            records = response.json().get("records") or []
            sf_user_id = records[0]["Id"] if records else ""
            _sf_user_id_cache[cache_key] = sf_user_id
            if sf_user_id:
                logger.info(f"Resolved SF User Id for {email}: {sf_user_id}")
            else:
                logger.info(f"No active SF User found for {email} — owner reassignment will be skipped")
            return sf_user_id or None

    except Exception as e:
        logger.error(f"Error resolving SF User Id for {email}: {e}")
        return None


async def update_lead_owner(
    salesforce_lead_id: str,
    new_owner_user_id: str,
    access_token: str,
    instance_url: str,
) -> bool:
    """
    Reassign a Salesforce Lead's OwnerId.

    Used when a rep submits a status / disposition / call note from the
    claim modal — they implicitly become the lead's owner so their team's
    SF reports reflect engagement attribution correctly.
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/Lead/{salesforce_lead_id}",
                json={"OwnerId": new_owner_user_id},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            if response.status_code not in [200, 204]:
                logger.error(
                    f"Salesforce Lead OwnerId update failed for {salesforce_lead_id}: "
                    f"{response.status_code} {response.text}"
                )
                return False
            logger.info(f"Updated Salesforce Lead {salesforce_lead_id} OwnerId to: {new_owner_user_id}")
            return True
    except Exception as e:
        logger.error(f"Error updating Salesforce Lead OwnerId: {e}")
        return False


async def create_task_with_notes(
    salesforce_lead_id: str,
    notes: str,
    access_token: str,
    instance_url: str
) -> bool:
    """
    Create a Task with call log notes in Salesforce.

    Args:
        salesforce_lead_id: The Salesforce Lead ID
        notes: Call log notes
        access_token: Valid Salesforce access token
        instance_url: Salesforce instance URL

    Returns:
        True if successful, False otherwise
    """
    return await create_salesforce_task(
        salesforce_lead_id=salesforce_lead_id,
        subject="Power Dialer Call Notes",
        description=notes,
        call_duration_seconds=None,
        access_token=access_token,
        instance_url=instance_url
    )


async def log_call_to_salesforce_background(
    lead_id: int,
    rep_name: str,
    attempt_number: int,
    outcome: str,
    duration_seconds: Optional[int],
    facility_name: Optional[str],
    campaign_name: Optional[str]
) -> None:
    """
    Background task to log a call attempt to Salesforce.

    This is the main entry point for automatic activity logging.
    Creates a Task in Salesforce with call details.

    Args:
        lead_id: Power Dialer lead ID
        rep_name: Rep display name
        attempt_number: Which attempt this is (1, 2, 3, etc.)
        outcome: Human-readable call outcome (e.g., "No Answer", "Connected", "Voicemail")
        duration_seconds: Call duration in seconds
        facility_name: Facility name if available
        campaign_name: Campaign name if available

    Note:
        This runs as a background task and should never raise exceptions.
        All errors are logged but do not propagate.
    """
    marketing_db = None

    try:
        # Check if feature is enabled
        if not getattr(settings, 'SALESFORCE_ACTIVITY_LOGGING_ENABLED', True):
            logger.debug("Salesforce activity logging is disabled")
            return

        # Check if Salesforce is configured
        if not is_salesforce_configured():
            logger.debug("Salesforce JWT not configured, skipping activity log")
            return

        # Create database session
        marketing_db = get_unscoped_session()

        # Get the lead
        lead = marketing_db.query(PowerDialerLead).filter_by(id=lead_id).first()
        if not lead:
            logger.warning(f"Lead {lead_id} not found for Salesforce logging")
            return

        # Get Salesforce access token via JWT Bearer flow
        try:
            access_token, instance_url = await get_salesforce_access_token()
        except SalesforceAPIError as e:
            logger.warning(f"Failed to get Salesforce token: {e}")
            return

        # Find Salesforce Lead ID: try meta_lead_id first, then phone+facility fallback
        sf_lead_id = None

        if lead.meta_lead_id:
            sf_lead_id = await find_salesforce_lead_by_meta_id(
                lead.meta_lead_id, access_token, instance_url
            )
            if sf_lead_id:
                logger.info(f"SF-ACTIVITY: Found SF Lead by meta_lead_id={lead.meta_lead_id}: {sf_lead_id}")
                # Cache for future use
                if not lead.salesforce_lead_id:
                    lead.salesforce_lead_id = sf_lead_id
                    lead.salesforce_instance_url = instance_url
                    lead.salesforce_link_source = "meta_lead_id"
                    marketing_db.commit()

        if not sf_lead_id:
            sf_lead_id = await find_or_query_salesforce_lead_id(
                lead, access_token, instance_url
            )
            if sf_lead_id and not lead.salesforce_lead_id:
                lead.salesforce_lead_id = sf_lead_id
                lead.salesforce_instance_url = instance_url
                lead.salesforce_link_source = "api"
                marketing_db.commit()

        if not sf_lead_id:
            logger.info(f"Lead {lead_id} not found in Salesforce, skipping activity log")
            return

        # Use DB attempts (authoritative) instead of passed-in value which may be stale
        db_attempts = lead.attempts or 0
        if db_attempts > 0 and db_attempts != attempt_number:
            logger.info(f"SF-ACTIVITY: Using DB attempts ({db_attempts}) over in-memory ({attempt_number}) for lead {lead_id}")

        # Build task description
        description_parts = [
            f"Rep: {rep_name}",
            f"Attempt: #{db_attempts}",
            f"Outcome: {outcome}"
        ]

        if facility_name:
            description_parts.append(f"Facility: {facility_name}")

        if campaign_name:
            description_parts.append(f"Campaign: {campaign_name}")

        if duration_seconds:
            minutes = duration_seconds // 60
            seconds = duration_seconds % 60
            description_parts.append(f"Duration: {minutes}m {seconds}s")

        description = "\n".join(description_parts)

        # Create the Task in Salesforce
        try:
            success = await create_salesforce_task(
                salesforce_lead_id=sf_lead_id,
                subject="Power Dialer Call Attempt",
                description=description,
                call_duration_seconds=duration_seconds,
                access_token=access_token,
                instance_url=instance_url
            )
        except SalesforceAPIError as e:
            if "ENTITY_IS_DELETED" in str(e):
                # The cached Salesforce Lead ID is stale - clear it and retry
                logger.warning(f"SF-ACTIVITY: Lead {lead_id} has stale SF ID {sf_lead_id}, clearing cache and retrying")
                lead.salesforce_lead_id = None
                lead.salesforce_instance_url = None
                marketing_db.commit()

                # Re-query Salesforce: try meta_lead_id first, then phone+facility
                sf_lead_id = None
                if lead.meta_lead_id:
                    sf_lead_id = await find_salesforce_lead_by_meta_id(
                        lead.meta_lead_id, access_token, instance_url
                    )
                if not sf_lead_id:
                    sf_lead_id = await find_or_query_salesforce_lead_id(
                        lead, access_token, instance_url
                    )
                    if sf_lead_id:
                        lead.salesforce_lead_id = sf_lead_id
                        lead.salesforce_instance_url = instance_url
                        lead.salesforce_link_source = "api"
                        marketing_db.commit()

                if sf_lead_id:
                    # Retry with the new ID
                    try:
                        success = await create_salesforce_task(
                            salesforce_lead_id=sf_lead_id,
                            subject="Power Dialer Call Attempt",
                            description=description,
                            call_duration_seconds=duration_seconds,
                            access_token=access_token,
                            instance_url=instance_url
                        )
                    except SalesforceAPIError:
                        success = False
                else:
                    logger.info(f"SF-ACTIVITY: Lead {lead_id} not found in Salesforce after re-query")
                    success = False
            else:
                success = False

        if success:
            # Update last synced timestamp
            lead.salesforce_last_sync_at = datetime.utcnow()
            marketing_db.commit()
            logger.info(f"SF-ACTIVITY: Successfully logged call for lead {lead_id} to Salesforce")
        else:
            logger.warning(f"SF-ACTIVITY: Failed to log call for lead {lead_id} to Salesforce")

    except Exception as e:
        logger.error(f"SF-ACTIVITY: Unexpected error logging call for lead {lead_id}: {e}")

    finally:
        # Always close database session
        if marketing_db:
            try:
                marketing_db.close()
            except:
                pass
