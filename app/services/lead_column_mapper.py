"""
Lead Column Mapper Service.

Handles transformation of Meta Ads lead data from Google Sheets:
- Strips Meta Ads prefixes (l:, ag:, as:, c:, f:, p:)
- Normalizes phone numbers to E.164 format
- Normalizes state names to 2-letter codes
- Maps incoming webhook payloads to database fields
"""

import re
from typing import Dict, Any, Optional, Tuple
from datetime import datetime
from loguru import logger


# =============================================================================
# PREFIX STRIPPING
# =============================================================================

# Meta Ads ID prefixes that need to be stripped
PREFIX_MAP = {
    'id': 'l:',           # l:814220214765488 → 814220214765488
    'ad_id': 'ag:',       # ag:23851407564400796 → 23851407564400796
    'adset_id': 'as:',    # as:23851407564410796 → 23851407564410796
    'campaign_id': 'c:',  # c:23850979891130796 → 23850979891130796
    'form_id': 'f:',      # f:2241015843061336 → 2241015843061336
    'phone_number': 'p:', # p:+14423321412 → +14423321412
}


def strip_prefix(value: str, field_name: str) -> str:
    """
    Strip Meta Ads prefix from a field value if applicable.

    Args:
        value: The raw value from the sheet
        field_name: The field name to check for prefix mapping

    Returns:
        Value with prefix stripped, or original value if no prefix
    """
    if not value:
        return value

    value = str(value).strip()

    # Check if this field has a known prefix
    prefix = PREFIX_MAP.get(field_name)
    if prefix and value.startswith(prefix):
        return value[len(prefix):]

    return value


# =============================================================================
# STATE NORMALIZATION
# =============================================================================

# Full state names to 2-letter codes
STATE_NAME_TO_CODE = {
    'alabama': 'AL', 'alaska': 'AK', 'arizona': 'AZ', 'arkansas': 'AR',
    'california': 'CA', 'colorado': 'CO', 'connecticut': 'CT', 'delaware': 'DE',
    'florida': 'FL', 'georgia': 'GA', 'hawaii': 'HI', 'idaho': 'ID',
    'illinois': 'IL', 'indiana': 'IN', 'iowa': 'IA', 'kansas': 'KS',
    'kentucky': 'KY', 'louisiana': 'LA', 'maine': 'ME', 'maryland': 'MD',
    'massachusetts': 'MA', 'michigan': 'MI', 'minnesota': 'MN', 'mississippi': 'MS',
    'missouri': 'MO', 'montana': 'MT', 'nebraska': 'NE', 'nevada': 'NV',
    'new hampshire': 'NH', 'new jersey': 'NJ', 'new mexico': 'NM', 'new york': 'NY',
    'north carolina': 'NC', 'north dakota': 'ND', 'ohio': 'OH', 'oklahoma': 'OK',
    'oregon': 'OR', 'pennsylvania': 'PA', 'rhode island': 'RI', 'south carolina': 'SC',
    'south dakota': 'SD', 'tennessee': 'TN', 'texas': 'TX', 'utah': 'UT',
    'vermont': 'VT', 'virginia': 'VA', 'washington': 'WA', 'west virginia': 'WV',
    'wisconsin': 'WI', 'wyoming': 'WY', 'district of columbia': 'DC',
    'puerto rico': 'PR', 'guam': 'GU', 'virgin islands': 'VI',
}

# Valid 2-letter state codes
VALID_STATE_CODES = set(STATE_NAME_TO_CODE.values())


def normalize_state(state: str) -> Optional[str]:
    """
    Normalize state to 2-letter code.

    Handles:
    - Full state names (Indiana → IN)
    - Mixed case codes (ca → CA)
    - Already normalized codes (CA → CA)

    Args:
        state: Raw state value from sheet

    Returns:
        2-letter state code or original value if can't normalize
    """
    if not state:
        return None

    state = str(state).strip()

    # Check if it's already a valid 2-letter code
    upper_state = state.upper()
    if upper_state in VALID_STATE_CODES:
        return upper_state

    # Try to map full name to code
    lower_state = state.lower()
    if lower_state in STATE_NAME_TO_CODE:
        return STATE_NAME_TO_CODE[lower_state]

    # Return original if we can't normalize (might be international)
    logger.warning(f"Could not normalize state: {state}")
    return state


# =============================================================================
# PHONE NORMALIZATION
# =============================================================================

def normalize_phone_number(phone: str) -> Tuple[str, str]:
    """
    Normalize phone number to E.164 format.

    Args:
        phone: Raw phone value (may have 'p:' prefix)

    Returns:
        Tuple of (normalized_phone, raw_phone)
        - normalized: E.164 format (+1XXXXXXXXXX)
        - raw: Original value for debugging
    """
    if not phone:
        return '', ''

    raw = str(phone).strip()

    # Strip p: prefix if present
    cleaned = strip_prefix(raw, 'phone_number')

    # Extract digits only
    digits = re.sub(r'\D', '', cleaned)

    # Handle US numbers
    if len(digits) == 10:
        # Add +1 country code
        normalized = f"+1{digits}"
    elif len(digits) == 11 and digits.startswith('1'):
        # Already has country code
        normalized = f"+{digits}"
    elif len(digits) > 11 and digits.startswith('1'):
        # Has country code and extra digits, truncate
        normalized = f"+{digits[:11]}"
    elif cleaned.startswith('+'):
        # Already has + sign, keep as-is
        normalized = cleaned
    else:
        # Unknown format, add + if not present
        normalized = f"+{digits}" if digits else ''

    return normalized, raw


# =============================================================================
# DATETIME PARSING
# =============================================================================

def parse_datetime(value: Any) -> Optional[datetime]:
    """
    Parse various datetime formats from Meta Ads.

    Handles:
    - ISO format: 2025-12-03T14:15:29-05:00
    - ISO with Z: 2025-12-03T14:15:29Z
    - Date only: 2025-12-03

    Args:
        value: Raw datetime value

    Returns:
        Parsed datetime or None if parsing fails
    """
    if not value:
        return None

    if isinstance(value, datetime):
        return value

    try:
        value_str = str(value).strip()

        # Handle Z timezone
        if value_str.endswith('Z'):
            value_str = value_str[:-1] + '+00:00'

        # Try ISO format
        return datetime.fromisoformat(value_str)
    except (ValueError, TypeError) as e:
        logger.warning(f"Could not parse datetime '{value}': {e}")
        return None


# =============================================================================
# BOOLEAN PARSING
# =============================================================================

def parse_boolean(value: Any) -> bool:
    """
    Parse boolean from various formats.

    Args:
        value: Raw value ('true', 'false', True, False, '1', '0', etc.)

    Returns:
        Boolean value
    """
    if value is None:
        return False

    if isinstance(value, bool):
        return value

    str_value = str(value).lower().strip()
    return str_value in ('true', '1', 'yes', 'y')


# =============================================================================
# FORM RESPONSES EXTRACTION
# =============================================================================

# Standard columns that go into dedicated database fields (not form_responses)
STANDARD_COLUMNS = {
    # Sheet identification
    'sheet_name',
    # Meta Ads IDs
    'id', 'lead_id', 'meta_lead_id',
    'form_id', 'ad_id', 'adset_id', 'campaign_id',
    # Ad names
    'ad_name', 'adset_name', 'campaign_name', 'form_name',
    # Contact info
    'full_name', 'phone_number', 'phone', 'mobile', 'cell',
    'email', 'email_address',
    # Location
    'state', 'city', 'zip', 'zip_code',
    # Metadata
    'created_time', 'platform', 'is_organic',
    # Status
    'lead_status',
}


def clean_form_response_key(key: str) -> str:
    """
    Clean a form response key for storage.

    Converts column headers like "Who are you seeking help for?"
    to clean keys like "who_are_you_seeking_help_for"

    Args:
        key: Raw column header from sheet

    Returns:
        Cleaned key suitable for JSONB storage
    """
    # Convert to lowercase
    cleaned = key.lower().strip()
    # Replace spaces and special chars with underscores
    cleaned = re.sub(r'[^a-z0-9]+', '_', cleaned)
    # Remove leading/trailing underscores
    cleaned = cleaned.strip('_')
    return cleaned


def extract_form_responses(payload: Dict[str, Any]) -> Dict[str, str]:
    """
    Extract non-standard columns as form responses.

    Any column not in STANDARD_COLUMNS is considered a form response
    (custom form question like "Do you have insurance?").

    Args:
        payload: Raw payload from Zapier

    Returns:
        Dict of cleaned form response keys to values
    """
    logger.info("=" * 80)
    logger.info("EXTRACTING FORM RESPONSES")
    logger.info(f"Payload keys: {list(payload.keys())}")

    form_responses = {}
    skipped_standard = []
    skipped_empty = []

    for key, value in payload.items():
        # Skip standard columns
        key_lower = key.lower().strip()
        if key_lower in STANDARD_COLUMNS:
            skipped_standard.append(key)
            continue

        # Skip empty values
        if value is None or (isinstance(value, str) and not value.strip()):
            skipped_empty.append(f"{key}={value}")
            continue

        # Clean the key and store the value
        cleaned_key = clean_form_response_key(key)
        if cleaned_key:
            form_responses[cleaned_key] = str(value).strip()
            logger.info(f"  ✓ Captured form response: {cleaned_key} = {str(value).strip()[:50]}")
        else:
            logger.warning(f"  ✗ Cleaned key is empty for: {key}")

    logger.info(f"Skipped {len(skipped_standard)} standard columns: {skipped_standard}")
    logger.info(f"Skipped {len(skipped_empty)} empty values: {skipped_empty}")
    logger.info(f"Final form_responses: {form_responses}")
    logger.info(f"Returning: {'None (empty)' if not form_responses else f'{len(form_responses)} responses'}")
    logger.info("=" * 80)

    return form_responses if form_responses else None


# =============================================================================
# MAIN MAPPING FUNCTION
# =============================================================================

def map_zapier_payload_to_lead(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Map incoming Zapier webhook payload to PowerDialerLeadCreate fields.

    Args:
        payload: Raw payload from Zapier webhook

    Returns:
        Dict ready for PowerDialerLeadCreate schema
    """
    sheet_name = payload.get('sheet_name', '').strip()

    # Normalize phone number
    phone_raw = payload.get('phone_number', '')
    phone_normalized, phone_original = normalize_phone_number(phone_raw)

    # Build mapped data
    mapped = {
        # Sheet/facility identification
        'sheet_name': sheet_name,
        'facility_name': payload.get('facility_name', '').strip() or None,
        'facility_transfer_number': payload.get('facility_transfer_number', '').strip() or None,

        # Meta IDs (strip prefixes)
        'meta_lead_id': strip_prefix(payload.get('id', ''), 'id'),
        'form_id': strip_prefix(payload.get('form_id', ''), 'form_id'),
        'ad_id': strip_prefix(payload.get('ad_id', ''), 'ad_id'),
        'adset_id': strip_prefix(payload.get('adset_id', ''), 'adset_id'),
        'campaign_id': strip_prefix(payload.get('campaign_id', ''), 'campaign_id'),

        # Ad info
        'ad_name': payload.get('ad_name'),
        'adset_name': payload.get('adset_name'),
        'campaign_name': payload.get('campaign_name'),
        'form_name': payload.get('form_name'),

        # Contact info
        'full_name': payload.get('full_name'),
        'phone_number': phone_normalized,
        'phone_raw': phone_original,

        # Location
        'state': normalize_state(payload.get('state', '')),

        # Metadata
        'created_time': parse_datetime(payload.get('created_time')),
        'platform': payload.get('platform'),
        'is_organic': parse_boolean(payload.get('is_organic')),

        # Status
        'meta_lead_status': payload.get('lead_status'),
        'dialer_status': 'new',

        # Form responses (custom form questions)
        'form_responses': extract_form_responses(payload),
    }

    # Clean up None/empty values for string fields
    for key in ['meta_lead_id', 'form_id', 'ad_id', 'adset_id', 'campaign_id',
                'ad_name', 'adset_name', 'campaign_name', 'form_name',
                'full_name', 'state', 'platform', 'meta_lead_status',
                'facility_name', 'facility_transfer_number']:
        if mapped.get(key) == '':
            mapped[key] = None

    return mapped
