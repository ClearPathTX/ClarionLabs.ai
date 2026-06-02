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

IMPORTANT: Pending transfers are stored in Redis, not in-memory.  The dialer
(which stores the transfer) and the CTM webhook (which matches it) can land on
different ECS tasks behind the ALB, so a shared store is required.
"""

import base64
import json
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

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


TRANSFER_TTL = 120
MATCH_WINDOW = 60

_REDIS_KEY_PREFIX = "ctm:pending_transfer:"


def _redis_key(normalized_phone: str) -> str:
    return f"{_REDIS_KEY_PREFIX}{normalized_phone}"


def _get_redis_client():
    """Return the shared Redis client used by the dialer, or None if unavailable."""
    try:
        from app.services.dialer_redis_store import get_dialer_store
        return get_dialer_store().client
    except Exception as e:
        logger.warning(f"[CTM] Redis client unavailable: {e}")
        return None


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

    payload = {
        "from_number": normalized,
        "lead_phone": lead_phone,
        "lead_name": lead_name,
        "lead_state": lead_state,
        "facility": facility,
        "call_sid": call_sid,
        "source": source,
        "rep_name": rep_name,
        "timestamp": time.time(),
    }

    client = _get_redis_client()
    if client is None:
        logger.error(
            f"[CTM] Cannot store pending transfer for {normalized}: Redis unavailable"
        )
        return

    try:
        key = _redis_key(normalized)
        pipe = client.pipeline()
        pipe.rpush(key, json.dumps(payload))
        pipe.expire(key, TRANSFER_TTL)
        pipe.execute()
    except Exception as e:
        logger.error(f"[CTM] Failed to store pending transfer in Redis: {e}")
        return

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

    client = _get_redis_client()
    if client is None:
        logger.warning(f"[CTM] Cannot match transfer for {normalized}: Redis unavailable")
        return None

    key = _redis_key(normalized)

    # LPOP atomically claims the oldest pending transfer — only one webhook
    # handler across all ECS tasks can match a given entry.
    while True:
        try:
            raw = client.lpop(key)
        except Exception as e:
            logger.error(f"[CTM] Redis LPOP failed for {normalized}: {e}")
            return None

        if not raw:
            sys.stderr.write(
                f"[CTM] No matching transfer found for caller={normalized} "
                f"(pending count: 0)\n"
            )
            sys.stderr.flush()
            return None

        try:
            data = json.loads(raw)
        except Exception as e:
            logger.warning(f"[CTM] Corrupt pending transfer payload for {normalized}: {e}")
            continue

        age = now - data.get("timestamp", 0)
        if age > MATCH_WINDOW:
            # Too old — discard and try the next entry.  Don't return expired.
            continue

        transfer = PendingTransfer(
            from_number=normalized,
            lead_phone=data.get("lead_phone", ""),
            lead_name=data.get("lead_name"),
            lead_state=data.get("lead_state"),
            facility=data.get("facility"),
            call_sid=data.get("call_sid", ""),
            source=data.get("source"),
            rep_name=data.get("rep_name"),
            timestamp=data.get("timestamp", 0),
            matched=True,
        )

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


def _ctm_basic_auth_header() -> Optional[str]:
    """Build the `Authorization: Basic <token>` value from configured creds."""
    if settings.CTM_ACCESS_KEY and settings.CTM_SECRET_KEY:
        raw = f"{settings.CTM_ACCESS_KEY}:{settings.CTM_SECRET_KEY}"
        return base64.b64encode(raw.encode()).decode()
    if settings.CTM_BASIC_AUTH_TOKEN:
        return settings.CTM_BASIC_AUTH_TOKEN
    return None


# =============================================================================
# Per-account credentials
# =============================================================================
#
# The Meta -> CTM module supports multiple CTM accounts. The default account is
# env-backed (settings.CTM_*); connected accounts store their keys encrypted in
# organization_ctm_accounts. Functions that hit the CTM API accept an optional
# `creds`; when None they fall back to the env account (legacy behavior), so
# existing callers — e.g. the dialer's update_ctm_call — are unaffected.


@dataclass(frozen=True)
class CtmCredentials:
    """Resolved credentials for one CTM account."""
    account_id: str
    auth_token: str  # pre-computed Basic token (base64 of access:secret)
    base_url: str = ""

    @property
    def _base(self) -> str:
        return self.base_url or settings.CTM_API_BASE_URL


def _env_ctm_credentials() -> Optional[CtmCredentials]:
    """Build CtmCredentials from settings.CTM_* — the legacy default account."""
    token = _ctm_basic_auth_header()
    if not token or not settings.CTM_ACCOUNT_ID:
        return None
    return CtmCredentials(
        account_id=settings.CTM_ACCOUNT_ID,
        auth_token=token,
        base_url=settings.CTM_API_BASE_URL,
    )


def resolve_ctm_credentials(account_row) -> Optional[CtmCredentials]:
    """
    Resolve credentials for an OrganizationCtmAccount row.

    Default row (is_default or no encrypted keys) -> env creds.
    Connected row -> decrypt access/secret keys and build a Basic token.
    Returns None if creds are missing or a decrypt fails — callers should log
    and skip that account rather than crash (one bad account must not abort a
    multi-account sync batch).
    """
    if account_row is None:
        return _env_ctm_credentials()
    if getattr(account_row, "is_default", False) or not account_row.encrypted_access_key:
        return _env_ctm_credentials()

    from app.core.encryption import decrypt_token

    try:
        access = decrypt_token(account_row.encrypted_access_key)
        secret = decrypt_token(account_row.encrypted_secret_key)
    except Exception as e:
        logger.error(f"[CTM] failed to decrypt creds for account {account_row.id}: {e}")
        return None
    if not access or not secret:
        logger.error(f"[CTM] empty creds after decrypt for account {account_row.id}")
        return None

    raw = f"{access}:{secret}"
    return CtmCredentials(
        account_id=account_row.ctm_account_id,
        auth_token=base64.b64encode(raw.encode()).decode(),
        base_url=settings.CTM_API_BASE_URL,
    )


async def discover_ctm_accounts(
    access_key: str, secret_key: str
) -> tuple[bool, List[Dict[str, Any]]]:
    """
    Look up the CTM account(s) a set of credentials can access.

    Used by the connect flow so the user only has to paste their access/secret
    key — the account id is derived from CTM rather than typed by hand.

    CTM endpoint: GET /api/v1/accounts.json
    Returns (valid, [{"id": <account_id>, "name": <label>}, ...]). On auth or
    connection failure returns (False, []).
    """
    if not access_key or not secret_key:
        return False, []
    token = base64.b64encode(f"{access_key}:{secret_key}".encode()).decode()
    url = f"{settings.CTM_API_BASE_URL}/api/v1/accounts.json"
    headers = {"Authorization": f"Basic {token}"}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(url, headers=headers, params={"per_page": 100})
    except Exception as e:
        logger.warning(f"[CTM] discover_ctm_accounts request failed: {e}")
        return False, []
    if response.status_code != 200:
        logger.warning(
            f"[CTM] discover_ctm_accounts non-200: status={response.status_code} "
            f"body={response.text[:300]}"
        )
        return False, []

    data = response.json() if response.text else {}
    raw_accounts: List[Dict[str, Any]] = []
    if isinstance(data, list):
        raw_accounts = data
    elif isinstance(data, dict):
        for key in ("accounts", "data", "results"):
            value = data.get(key)
            if isinstance(value, list):
                raw_accounts = value
                break

    out: List[Dict[str, Any]] = []
    for a in raw_accounts:
        if not isinstance(a, dict):
            continue
        acct_id = a.get("id") or a.get("account_id") or a.get("uuid")
        if acct_id is None:
            continue
        out.append({
            "id": str(acct_id).strip(),
            "name": a.get("name") or a.get("account_name") or a.get("label"),
        })
    return (len(out) > 0), out


async def validate_and_list_reactors(
    creds: CtmCredentials,
) -> tuple[bool, List[Dict[str, Any]]]:
    """
    Validate a set of CTM credentials by fetching their form reactors.

    Unlike list_ctm_form_reactors (which swallows errors into []), this returns
    (False, []) on an auth/connection failure so the connect endpoint can return
    a 400 "invalid keys" rather than silently saving bad creds.
    """
    if not creds or not creds.auth_token or not creds.account_id:
        return False, []
    base = f"{creds._base}/api/v1/accounts/{creds.account_id}/form_reactors.json"
    headers = {"Authorization": f"Basic {creds.auth_token}"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(base, headers=headers, params={"per_page": 100})
    except Exception as e:
        logger.warning(f"[CTM] validate_and_list_reactors request failed: {e}")
        return False, []
    if response.status_code != 200:
        logger.warning(
            f"[CTM] validate_and_list_reactors non-200: status={response.status_code} "
            f"body={response.text[:300]}"
        )
        return False, []
    data = response.json() if response.text else {}
    reactors: List[Dict[str, Any]] = []
    if isinstance(data, list):
        reactors = data
    elif isinstance(data, dict):
        for key in ("forms", "form_reactors", "formreactors", "data", "results"):
            value = data.get(key)
            if isinstance(value, list):
                reactors = value
                break
    return True, reactors


async def list_ctm_form_reactors(
    creds: Optional[CtmCredentials] = None,
) -> List[Dict[str, Any]]:
    """
    Fetch the list of FormReactors from CTM. Returns an empty list on error.

    CTM endpoint: GET /api/v1/accounts/{account_id}/form_reactors.json
    Handles CTM's cursor-style pagination if present (`next_page` or
    `paging.next_page`). Caller is responsible for normalizing the returned
    dicts (field names vary by CTM tier).

    `creds` selects the CTM account; when None, falls back to the env account.
    """
    creds = creds or _env_ctm_credentials()
    if not creds or not creds.auth_token:
        logger.error("[CTM] No CTM API credentials configured")
        return []
    if not creds.account_id:
        logger.error("[CTM] CTM_ACCOUNT_ID not configured")
        return []

    base = (
        f"{creds._base}/api/v1/accounts/"
        f"{creds.account_id}/form_reactors.json"
    )
    headers = {"Authorization": f"Basic {creds.auth_token}"}

    results: List[Dict[str, Any]] = []
    url: Optional[str] = base
    params: Optional[Dict[str, Any]] = {"per_page": 100}

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Safety cap so a broken cursor can't infinite-loop
            for _ in range(50):
                if not url:
                    break
                response = await client.get(url, headers=headers, params=params)
                if response.status_code != 200:
                    logger.error(
                        f"[CTM] list_ctm_form_reactors failed: "
                        f"status={response.status_code} body={response.text[:500]}"
                    )
                    break

                data = response.json() if response.text else {}
                # CTM returns the list under "forms" on form_reactors.json;
                # accept several shapes defensively for forward compat.
                batch: List[Dict[str, Any]] = []
                if isinstance(data, list):
                    batch = data
                elif isinstance(data, dict):
                    for key in ("forms", "form_reactors", "formreactors", "data", "results"):
                        value = data.get(key)
                        if isinstance(value, list):
                            batch = value
                            break

                results.extend(batch)

                # Pagination — CTM returns next_page as an absolute path like
                # "/api/v1/accounts/{id}/form_reactors?page=2&...".  Some other
                # CTM endpoints expose full URLs or a nested paging object.
                next_raw: Optional[str] = None
                if isinstance(data, dict):
                    paging = data.get("paging") or {}
                    next_raw = (
                        paging.get("next_page")
                        or data.get("next_page_url")
                        or data.get("next_page")
                    )

                if isinstance(next_raw, str) and next_raw:
                    if next_raw.startswith("http"):
                        url = next_raw
                    elif next_raw.startswith("/"):
                        url = f"{creds._base}{next_raw}"
                    else:
                        url = None
                    params = None
                else:
                    url = None
    except Exception as e:
        logger.error(f"[CTM] list_ctm_form_reactors request failed: {e}")
        return []

    return results


async def list_ctm_tracking_sources(
    creds: Optional[CtmCredentials] = None,
) -> List[Dict[str, Any]]:
    """
    Fetch the list of Tracking Sources from CTM. Used to map our FormReactors
    to the tracking-source IDs that CTM tags on activities.

    CTM endpoint: GET /api/v1/accounts/{account_id}/sources.json
    Each returned source carries:
      - id              CTM SID like "TSOF...."   (== activity.source_sid)
      - filter_id       numeric    e.g. 2275191   (== activity.source_id)
      - name            human label              (== activity.source)

    `creds` selects the CTM account; when None, falls back to the env account.
    """
    creds = creds or _env_ctm_credentials()
    if not creds or not creds.auth_token or not creds.account_id:
        return []

    base = (
        f"{creds._base}/api/v1/accounts/"
        f"{creds.account_id}/sources.json"
    )
    headers = {"Authorization": f"Basic {creds.auth_token}"}
    results: List[Dict[str, Any]] = []
    url: Optional[str] = base
    params: Optional[Dict[str, Any]] = {"per_page": 100}

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            for _ in range(50):
                if not url:
                    break
                response = await client.get(url, headers=headers, params=params)
                if response.status_code != 200:
                    logger.error(
                        f"[CTM] list_ctm_tracking_sources non-200: "
                        f"status={response.status_code} body={response.text[:300]}"
                    )
                    break
                data = response.json() if response.text else {}
                batch: List[Dict[str, Any]] = []
                if isinstance(data, list):
                    batch = data
                elif isinstance(data, dict):
                    for key in ("sources", "tracking_sources", "data", "results"):
                        value = data.get(key)
                        if isinstance(value, list):
                            batch = value
                            break
                results.extend(batch)

                next_raw: Optional[str] = None
                if isinstance(data, dict):
                    paging = data.get("paging") or {}
                    next_raw = (
                        paging.get("next_page")
                        or data.get("next_page_url")
                        or data.get("next_page")
                    )
                if isinstance(next_raw, str) and next_raw:
                    if next_raw.startswith("http"):
                        url = next_raw
                    elif next_raw.startswith("/"):
                        url = f"{creds._base}{next_raw}"
                    else:
                        url = None
                    params = None
                else:
                    url = None
    except Exception as e:
        logger.error(f"[CTM] list_ctm_tracking_sources request failed: {e}")
        return []

    return results


async def search_calls_by_phone(
    phone: str,
    creds: Optional[CtmCredentials] = None,
) -> List[Dict[str, Any]]:
    """
    Look up CTM activities (calls, form submissions, texts) by caller phone.

    Answers "is this lead in CTM" independent of whether we forwarded it —
    a lead might exist in CTM via direct submission, manual entry, or a
    different integration. Used by the Leads tab presence column.

    CTM endpoint: GET /api/v1/accounts/{account_id}/calls/search.json
    Returns the list of matching activities, or [] on any failure. Caller
    typically only cares whether the list is non-empty plus the most-recent
    activity's timestamp.

    `creds` selects the CTM account; when None, falls back to the env account.
    """
    if not phone:
        return []
    normalized = _normalize_phone(phone)
    if not normalized:
        return []

    creds = creds or _env_ctm_credentials()
    if not creds or not creds.auth_token or not creds.account_id:
        return []

    url = (
        f"{creds._base}/api/v1/accounts/"
        f"{creds.account_id}/calls/search.json"
    )
    headers = {"Authorization": f"Basic {creds.auth_token}"}
    params = {"caller_number": normalized, "per_page": 50}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers=headers, params=params)
            if response.status_code != 200:
                logger.warning(
                    f"[CTM] search_calls_by_phone {normalized[-4:]} non-200: "
                    f"status={response.status_code} body={response.text[:300]}"
                )
                return []
            data = response.json() if response.text else {}
    except Exception as e:
        logger.warning(f"[CTM] search_calls_by_phone request failed: {e}")
        return []

    # CTM responses vary by tier — accept the common shapes.
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("calls", "activities", "data", "results"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []
