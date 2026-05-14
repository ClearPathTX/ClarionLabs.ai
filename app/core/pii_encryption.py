"""
PII/PHI Encryption utilities for HIPAA-compliant data at rest.

Uses Fernet symmetric encryption (AES-128-CBC with HMAC-SHA256) for PII/PHI fields.
HMAC-SHA256 hash columns enable exact-match search on encrypted data.

Separate key lifecycle from OAuth encryption (app/core/encryption.py).

Key config:
    PII_ENCRYPTION_KEY          — current Fernet key (base64, 32 bytes)
    PII_ENCRYPTION_KEY_PREVIOUS — previous key for rotation
    PII_HASH_KEY                — HMAC-SHA256 key for deterministic search hashes

Usage:
    from app.core.pii_encryption import encrypt_pii, decrypt_pii, compute_pii_hash

    encrypted = encrypt_pii("John Doe")
    plaintext = decrypt_pii(encrypted)
    hash_val  = compute_pii_hash("5551234567", "phone")
"""

import hashlib
import hmac
import json
import re
from typing import Optional, List, Tuple

from cryptography.fernet import Fernet, InvalidToken
from loguru import logger

from app.core.config import settings

# Fernet cipher instances (lazy-init)
_pii_fernet_current: Optional[Fernet] = None
_pii_fernet_previous: Optional[Fernet] = None
_pii_initialized: bool = False


def _initialize_pii_fernets() -> Tuple[Optional[Fernet], Optional[Fernet]]:
    """Initialize Fernet cipher instances for PII encryption."""
    global _pii_fernet_current, _pii_fernet_previous, _pii_initialized

    if _pii_initialized:
        return _pii_fernet_current, _pii_fernet_previous

    _pii_initialized = True

    key = getattr(settings, "PII_ENCRYPTION_KEY", None)
    if key:
        try:
            _pii_fernet_current = Fernet(key.encode())
            logger.info("PII encryption initialized with primary key")
        except Exception as e:
            logger.error(f"Failed to initialize PII encryption key: {e}")
            _pii_fernet_current = None
    else:
        logger.warning(
            "PII_ENCRYPTION_KEY not configured. PII encryption is DISABLED."
        )

    prev_key = getattr(settings, "PII_ENCRYPTION_KEY_PREVIOUS", None)
    if prev_key:
        try:
            _pii_fernet_previous = Fernet(prev_key.encode())
            logger.info("PII encryption initialized with rotation key (previous)")
        except Exception as e:
            logger.error(f"Failed to initialize previous PII encryption key: {e}")
            _pii_fernet_previous = None

    return _pii_fernet_current, _pii_fernet_previous


def _get_pii_fernet() -> Optional[Fernet]:
    """Get the current PII Fernet cipher instance."""
    current, _ = _initialize_pii_fernets()
    return current


def _get_all_pii_fernets() -> List[Fernet]:
    """Get all PII Fernet instances (current + previous) for decryption."""
    current, previous = _initialize_pii_fernets()
    fernets = []
    if current:
        fernets.append(current)
    if previous:
        fernets.append(previous)
    return fernets


def _is_production() -> bool:
    """Check if running in production environment."""
    return getattr(settings, "ENVIRONMENT", "development") == "production"


def is_pii_encrypted(value: str) -> bool:
    """Check if a value is Fernet-encrypted by validating token structure.

    Fernet tokens are url-safe base64 with structure:
        version (1 byte) + timestamp (8 bytes) + IV (16 bytes) + ciphertext (>=16 bytes) + HMAC (32 bytes)
    Minimum decoded size = 73 bytes → minimum base64 size ≈ 100 chars.
    All Fernet tokens encode to base64 starting with "gAAAAA".
    """
    if not value or not isinstance(value, str):
        return False
    if not value.startswith("gAAAAA"):
        return False
    try:
        import base64
        decoded = base64.urlsafe_b64decode(value)
        # Fernet token: version(1) + timestamp(8) + IV(16) + block(>=16) + HMAC(32) = 73 min
        if len(decoded) < 73:
            return False
        # Version byte must be 0x80
        return decoded[0] == 0x80
    except Exception:
        return False


def encrypt_pii(plaintext: str) -> str:
    """
    Encrypt a PII/PHI string value for storage.

    Returns plaintext unchanged if PII_ENCRYPTION_KEY is not configured
    (backward compatible for dev/test environments).
    """
    if not plaintext:
        return plaintext

    fernet = _get_pii_fernet()
    if fernet is None:
        return plaintext

    try:
        return fernet.encrypt(plaintext.encode()).decode()
    except Exception as e:
        logger.error(f"Failed to encrypt PII value: {e}")
        if _is_production():
            raise RuntimeError(f"PII encryption failed in production: {e}")
        return plaintext


def decrypt_pii(ciphertext: str) -> Optional[str]:
    """
    Decrypt a PII/PHI string value.

    Supports key rotation (tries current then previous key).
    Handles legacy plaintext gracefully (returns as-is).

    Returns None (not ciphertext) when decryption fails — we must never expose
    raw Fernet tokens to API consumers or the frontend.  Callers should treat
    a None result as "data temporarily inaccessible" and surface a placeholder.
    """
    if not ciphertext:
        return ciphertext

    if not is_pii_encrypted(ciphertext):
        # Plaintext value (stored before encryption was enabled) — return as-is.
        return ciphertext

    fernets = _get_all_pii_fernets()
    if not fernets:
        # Encryption key is not configured in this environment.
        # Return None — do NOT expose the raw ciphertext.
        logger.warning("decrypt_pii: no Fernet key configured; returning None for encrypted value")
        return None

    for i, fernet in enumerate(fernets):
        try:
            decrypted = fernet.decrypt(ciphertext.encode())
            if i > 0:
                logger.info("PII value decrypted with previous key (rotation in progress)")
            return decrypted.decode()
        except InvalidToken:
            continue
        except Exception as e:
            logger.error(f"Unexpected error decrypting PII value: {e}")
            continue

    # All Fernet instances failed — key mismatch or corrupted token.
    # Return None — do NOT expose the raw ciphertext to the caller.
    logger.warning("decrypt_pii: all keys failed; returning None. Check PII_ENCRYPTION_KEY matches the key used to encrypt this data.")
    return None


def encrypt_pii_json(data) -> str:
    """
    Encrypt a dict/list (e.g. JSONB payload) as a single encrypted blob.

    Serializes to JSON string, then encrypts. Returns the encrypted string.
    If data is None, returns None. If encryption is unavailable, returns JSON string.
    """
    if data is None:
        return None

    json_str = json.dumps(data, default=str)

    fernet = _get_pii_fernet()
    if fernet is None:
        return json_str

    try:
        return fernet.encrypt(json_str.encode()).decode()
    except Exception as e:
        logger.error(f"Failed to encrypt PII JSON: {e}")
        if _is_production():
            raise RuntimeError(f"PII JSON encryption failed in production: {e}")
        return json_str


def decrypt_pii_json(ciphertext: str):
    """
    Decrypt an encrypted JSON blob back to a dict/list.

    Handles:
    - Fernet-encrypted blobs (decrypt then parse JSON)
    - Plain JSON strings (parse directly — backward compat)
    - None values
    """
    if ciphertext is None:
        return None

    # If it's encrypted, decrypt first
    if is_pii_encrypted(ciphertext):
        fernets = _get_all_pii_fernets()
        for fernet in fernets:
            try:
                decrypted = fernet.decrypt(ciphertext.encode()).decode()
                return json.loads(decrypted)
            except InvalidToken:
                continue
            except Exception as e:
                logger.error(f"Error decrypting PII JSON: {e}")
                continue
        logger.warning("Failed to decrypt PII JSON with any key, returning raw")
        return ciphertext

    # Not encrypted — try parsing as plain JSON (backward compat)
    try:
        return json.loads(ciphertext)
    except (json.JSONDecodeError, TypeError):
        return ciphertext


def _normalize_phone(phone: str) -> str:
    """Normalize phone number to canonical 10-digit US format for hashing.

    Handles all common formats:
        "+12392706650"  → "2392706650"  (E.164)
        "12392706650"   → "2392706650"  (11-digit with country code)
        "(239) 270-6650" → "2392706650" (formatted)
        "2392706650"    → "2392706650"  (already 10-digit)
        "239-270-6650"  → "2392706650"  (dashed)

    Returns empty string for non-US or invalid numbers (< 10 digits).
    """
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    # Return empty for numbers that aren't 10 digits (non-US or invalid)
    if len(digits) != 10:
        return digits  # Let caller handle — still hash for partial match attempts
    return digits


def compute_crm_phone_hash(phone: Optional[str]) -> Optional[str]:
    """Strict 10-digit phone hash for CRM lead dedup.

    Returns None unless the input normalizes to exactly 10 digits (US format
    after stripping a leading "1" if 11 digits). This is the public hashing
    entry point for every CRM dedup site — leads, contacts, prospects, CTM
    sync, prospect intake, import service, duplicate sync.

    Why strict: a 7-digit partial like "555-1234" would otherwise produce a
    hash that could false-collide with another partial that happens to share
    the same digits, or fail to match the full-number record it should
    belong to. Messenger / dialer / Meta paths intentionally hash partials
    via compute_pii_hash() directly — they handle partial-match semantics
    themselves. CRM dedup must not.

    Returns None for: empty input, < 10 digits after normalization,
    > 10 digits that aren't an 11-digit "1"+US number.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return compute_pii_hash(digits, "phone")


def compute_pii_hash(value: str, field_type: str = "default") -> Optional[str]:
    """
    Compute deterministic HMAC-SHA256 hash for exact-match search.

    Normalization rules by field_type:
        "phone"   — strip non-digits, drop leading 1 if 11 digits
        "email"   — lowercase, strip whitespace
        "name"    — lowercase, strip whitespace
        "default" — strip whitespace

    Returns hex digest (64 chars) or None if value is empty/key not configured.
    """
    if not value:
        return None

    hash_key = getattr(settings, "PII_HASH_KEY", None)
    if not hash_key:
        if _is_production():
            raise RuntimeError("PII_HASH_KEY is required in production for PII hash computation")
        return None

    # Normalize based on field type
    if field_type == "phone":
        normalized = _normalize_phone(value)
    elif field_type == "email":
        normalized = value.strip().lower()
    elif field_type == "name":
        normalized = value.strip().lower()
    else:
        normalized = value.strip()

    if not normalized:
        return None

    return hmac.new(
        hash_key.encode(),
        normalized.encode(),
        hashlib.sha256,
    ).hexdigest()


def re_encrypt_pii(ciphertext: str) -> Tuple[str, bool]:
    """
    Re-encrypt a PII value with the current key (for key rotation migration).

    Returns (encrypted_value, was_changed).
    If decryption fails (corrupted ciphertext), returns (ciphertext, False)
    and logs a warning — never re-encrypts garbage data.
    """
    if not ciphertext:
        return ciphertext, False

    fernet = _get_pii_fernet()
    if fernet is None:
        return ciphertext, False

    # Check if already encrypted with current key
    if is_pii_encrypted(ciphertext):
        try:
            fernet.decrypt(ciphertext.encode())
            return ciphertext, False  # Already using current key
        except InvalidToken:
            pass  # Encrypted with old key — try to re-encrypt

    plaintext = decrypt_pii(ciphertext)

    # If decrypt_pii returned None, decryption failed —
    # do NOT re-encrypt; that would permanently destroy the original ciphertext.
    if plaintext is None:
        logger.warning(
            "re_encrypt_pii: decryption failed — skipping to avoid data loss. "
            "This record may need manual recovery."
        )
        return ciphertext, False

    new_encrypted = encrypt_pii(plaintext)
    return new_encrypted, new_encrypted != ciphertext


def is_pii_encryption_enabled() -> bool:
    """Check if PII encryption is properly configured."""
    return _get_pii_fernet() is not None


def require_pii_encryption_in_production():
    """
    Raise RuntimeError if PII encryption is not configured in production.

    Call during app startup.
    """
    if getattr(settings, "ENVIRONMENT", "development") != "production":
        return

    if not is_pii_encryption_enabled():
        raise RuntimeError(
            "PII_ENCRYPTION_KEY is required in production! "
            "HIPAA requires encryption of PII/PHI at rest. "
            'Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )

    if not getattr(settings, "PII_HASH_KEY", None):
        raise RuntimeError(
            "PII_HASH_KEY is required in production! "
            "Needed for searchable PII hash columns. "
            'Generate with: python -c "import secrets; print(secrets.token_hex(32))"'
        )


def reset_pii_encryption():
    """Reset initialization state (for testing only)."""
    global _pii_fernet_current, _pii_fernet_previous, _pii_initialized
    _pii_fernet_current = None
    _pii_fernet_previous = None
    _pii_initialized = False
