"""
CTM (CallTrackingMetrics) Webhook Handshake Service

When the dialer transfers a call to CTM, this service updates the CTM call record
with the lead's real name so the rep can identify who's calling.

Flow:
1. Before transfer: store_pending_transfer() saves lead info keyed by from_number
2. CTM receives call and fires "beginning of call" webhook to our server
3. match_transfer() finds the matching pending transfer by from_number + timestamp
4. update_ctm_call() calls CTM API to update the call record name

Since the caller ID is now the lead's actual phone number (via <Dial callerId>),
updating the contact name is safe — it only affects that lead's contact record.
"""

import asyncio
import base64
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import httpx
from loguru import logger

from app.core.config import settings


@dataclass
class PendingTransfer:
    """A transfer that's about to happen — stored until CTM's webhook arrives."""
    from_number: str          # Lead's phone number (now used as caller ID)
    lead_phone: str           # Actual lead phone number
    lead_name: Optional[str]  # Lead's full name
    lead_state: Optional[str] # Lead's state
    facility: Optional[str]   # Facility name
    call_sid: str             # Twilio call SID
    source: Optional[str] = None   # "dialer" for auto-dialer calls
    rep_name: Optional[str] = None # Rep name for CTM message display
    timestamp: float = field(default_factory=time.time)
    matched: bool = False


_pending_transfers: Dict[str, List[PendingTransfer]] = {}
_lock = asyncio.Lock()

TRANSFER_TTL = 120
MATCH_WINDOW = 60


def store_pending_transfer(
    from_number: str,
    lead_phone: str,
    lead_name: Optional[str] = None,
    lead_state: Optional[str] = None,
    facility: Optional[str] = None,
    call_sid: str = "",
    source: Optional[str] = None,
    rep_name: Optional[str] = None,
):
    normalized = _normalize_phone(from_number)

    transfer = PendingTransfer(
        from_number=normalized,
        lead_phone=lead_phone,
        lead_name=lead_name,
        lead_state=lead_state,
        facility=facility,
        call_sid=call_sid,
        source=source,
        rep_name=rep_name,
    )

    if normalized not in _pending_transfers:
        _pending_transfers[normalized] = []
    _pending_transfers[normalized].append(transfer)

    _cleanup_expired()

    from app.core.pii_masking import mask_phone, mask_name
    sys.stderr.write(
        f"[CTM] Stored pending transfer: from={mask_phone(normalized)}, "
        f"lead={mask_name(lead_name)} ({mask_phone(lead_phone)}), facility={facility}\n"
    )
    sys.stderr.flush()
    logger.info(
        f"[CTM] Stored pending transfer: from={mask_phone(normalized)}, "
        f"lead={mask_name(lead_name)} ({mask_phone(lead_phone)}), facility={facility}"
    )


def match_transfer(caller_number: str) -> Optional[PendingTransfer]:
    normalized = _normalize_phone(caller_number)
    now = time.time()

    transfers = _pending_transfers.get(normalized, [])
    for transfer in transfers:
        if transfer.matched:
            continue
        age = now - transfer.timestamp
        if age <= MATCH_WINDOW:
            transfer.matched = True
            from app.core.pii_masking import mask_phone, mask_name
            sys.stderr.write(
                f"[CTM] Matched transfer: from={mask_phone(normalized)} -> "
                f"lead={mask_name(transfer.lead_name)} ({mask_phone(transfer.lead_phone)}), "
                f"age={age:.1f}s\n"
            )
            sys.stderr.flush()
            logger.info(
                f"[CTM] Matched transfer: from={mask_phone(normalized)} -> "
                f"lead={mask_name(transfer.lead_name)} ({mask_phone(transfer.lead_phone)}), "
                f"age={age:.1f}s"
            )
            return transfer

    sys.stderr.write(
        f"[CTM] No matching transfer found for caller={normalized} "
        f"(pending count: {len(transfers)})\n"
    )
    sys.stderr.flush()
    return None


async def update_ctm_call(
    ctm_call_id: str,
    caller_name: Optional[str] = None,
    lead_state: Optional[str] = None,
    facility: Optional[str] = None,
    source: Optional[str] = None,
    rep_name: Optional[str] = None,
) -> bool:
    """
    Update a CTM call record with the lead's name and notes.

    Uses POST /api/v1/accounts/{account_id}/calls/{call_id}/modify.json

    Now that caller ID is the lead's actual phone number, updating "name"
    is safe — it only affects that lead's contact record, not shared Twilio numbers.
    """
    if settings.CTM_ACCESS_KEY and settings.CTM_SECRET_KEY:
        raw_creds = f"{settings.CTM_ACCESS_KEY}:{settings.CTM_SECRET_KEY}"
        auth_token = base64.b64encode(raw_creds.encode()).decode()
    elif settings.CTM_BASIC_AUTH_TOKEN:
        auth_token = settings.CTM_BASIC_AUTH_TOKEN
    else:
        logger.error("[CTM] No CTM API credentials configured")
        return False

    if not settings.CTM_ACCOUNT_ID:
        logger.error("[CTM] CTM_ACCOUNT_ID not configured")
        return False

    url = (
        f"{settings.CTM_API_BASE_URL}/api/v1/accounts/"
        f"{settings.CTM_ACCOUNT_ID}/calls/{ctm_call_id}/modify.json"
    )

    payload = {}
    if caller_name:
        payload["name"] = caller_name

    # Add context in notes
    notes_parts = []
    if lead_state:
        notes_parts.append(f"State: {lead_state}")
    if facility:
        notes_parts.append(f"Facility: {facility}")
    if notes_parts:
        payload["notes"] = " | ".join(notes_parts)

    # Tag dialer calls with a message so reps can identify them in CTM
    if source == "dialer":
        dialer_msg = f"Auto Dialer - {rep_name}" if rep_name else "Auto Dialer"
        payload["message"] = dialer_msg

    if not payload:
        logger.warning("[CTM] No fields to update — skipping API call")
        return False

    try:
        headers = {"Authorization": f"Basic {auth_token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, json=payload, headers=headers)

        if response.status_code in (200, 201, 204):
            sys.stderr.write(
                f"[CTM] Updated call {ctm_call_id}: name={caller_name}, "
                f"notes={payload.get('notes', '')} (status={response.status_code})\n"
            )
            sys.stderr.flush()
            logger.info(f"[CTM] Updated call {ctm_call_id}: name={caller_name}")
            return True
        else:
            sys.stderr.write(
                f"[CTM] Failed to update call {ctm_call_id}: "
                f"status={response.status_code}, body={response.text}\n"
            )
            sys.stderr.flush()
            logger.error(
                f"[CTM] Failed to update call {ctm_call_id}: "
                f"status={response.status_code}, body={response.text}"
            )
            return False

    except Exception as e:
        logger.error(f"[CTM] API request failed for call {ctm_call_id}: {e}")
        return False


def _normalize_phone(number: str) -> str:
    if not number:
        return ""
    digits = "".join(c for c in number if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    return digits


def _cleanup_expired():
    now = time.time()
    for key in list(_pending_transfers.keys()):
        _pending_transfers[key] = [
            t for t in _pending_transfers[key]
            if (now - t.timestamp) < TRANSFER_TTL
        ]
        if not _pending_transfers[key]:
            del _pending_transfers[key]
