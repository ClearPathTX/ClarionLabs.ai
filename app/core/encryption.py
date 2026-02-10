"""
Encryption utilities for sensitive data (OAuth tokens, API keys).

Uses Fernet symmetric encryption (AES-128-CBC with HMAC-SHA256).
Tokens are encrypted before storage and decrypted when retrieved.

Features:
- Automatic key rotation support (ENCRYPTION_KEY + ENCRYPTION_KEY_PREVIOUS)
- Backward compatibility with unencrypted legacy tokens
- Production validation to ensure encryption is enabled

Usage:
    from app.core.encryption import encrypt_token, decrypt_token

    # Encrypt before storing
    encrypted = encrypt_token("my-secret-token")

    # Decrypt when reading
    decrypted = decrypt_token(encrypted)

Key Rotation:
    1. Generate new key: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    2. Set ENCRYPTION_KEY_PREVIOUS to current ENCRYPTION_KEY
    3. Set ENCRYPTION_KEY to new key
    4. Deploy - old tokens will decrypt with previous key, new tokens encrypt with new key
    5. Run migration to re-encrypt all tokens with new key
    6. Remove ENCRYPTION_KEY_PREVIOUS after migration complete
"""

import logging
from typing import Optional, List, Tuple
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

logger = logging.getLogger(__name__)

# Fernet cipher instances (current and previous for rotation)
_fernet_current: Optional[Fernet] = None
_fernet_previous: Optional[Fernet] = None
_initialized: bool = False


def _initialize_fernets() -> Tuple[Optional[Fernet], Optional[Fernet]]:
    """Initialize Fernet cipher instances for current and previous keys."""
    global _fernet_current, _fernet_previous, _initialized

    if _initialized:
        return _fernet_current, _fernet_previous

    _initialized = True

    # Initialize current key
    if settings.ENCRYPTION_KEY:
        try:
            _fernet_current = Fernet(settings.ENCRYPTION_KEY.encode())
            logger.info("Encryption initialized with primary key")
        except Exception as e:
            logger.error(f"Failed to initialize primary encryption key: {e}")
            _fernet_current = None
    else:
        logger.warning(
            "ENCRYPTION_KEY not configured. Token encryption is DISABLED. "
            "Generate a key with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )

    # Initialize previous key for rotation support
    previous_key = getattr(settings, 'ENCRYPTION_KEY_PREVIOUS', None)
    if previous_key:
        try:
            _fernet_previous = Fernet(previous_key.encode())
            logger.info("Encryption initialized with rotation key (previous)")
        except Exception as e:
            logger.error(f"Failed to initialize previous encryption key: {e}")
            _fernet_previous = None

    return _fernet_current, _fernet_previous


def _get_fernet() -> Optional[Fernet]:
    """Get the current Fernet cipher instance."""
    current, _ = _initialize_fernets()
    return current


def _get_all_fernets() -> List[Fernet]:
    """Get all Fernet instances (current + previous) for decryption attempts."""
    current, previous = _initialize_fernets()
    fernets = []
    if current:
        fernets.append(current)
    if previous:
        fernets.append(previous)
    return fernets


def is_encrypted(value: str) -> bool:
    """
    Check if a value appears to be Fernet-encrypted.

    Fernet tokens are base64-encoded and start with 'gAAAAA' (version byte + timestamp).
    """
    if not value:
        return False
    return value.startswith('gAAAAA') and len(value) >= 100


# Alias for compatibility with code using the longer name
is_token_encrypted = is_encrypted


def encrypt_token(plaintext: str) -> str:
    """
    Encrypt a token for secure storage.

    Args:
        plaintext: The token to encrypt

    Returns:
        Encrypted token string (base64-encoded), or original if encryption unavailable
    """
    if not plaintext:
        return plaintext

    fernet = _get_fernet()
    if fernet is None:
        # Encryption not configured - return as-is (backward compatible)
        return plaintext

    try:
        encrypted = fernet.encrypt(plaintext.encode())
        return encrypted.decode()
    except Exception as e:
        logger.error(f"Failed to encrypt token: {e}")
        return plaintext


def decrypt_token(ciphertext: str) -> str:
    """
    Decrypt a stored token.

    Supports key rotation by trying current key first, then previous key.
    Also handles legacy unencrypted tokens gracefully.

    Args:
        ciphertext: The encrypted token string

    Returns:
        Decrypted token string, or original if decryption fails

    Note:
        If the token was stored before encryption was enabled, it will
        be returned as-is (backward compatible).
    """
    if not ciphertext:
        return ciphertext

    # Quick check: if it doesn't look encrypted, return as-is
    if not is_encrypted(ciphertext):
        logger.debug("Token is not encrypted (legacy or plaintext), returning as-is")
        return ciphertext

    fernets = _get_all_fernets()
    if not fernets:
        # No encryption configured - return as-is
        return ciphertext

    # Try decrypting with each key (current first, then previous)
    for i, fernet in enumerate(fernets):
        try:
            decrypted = fernet.decrypt(ciphertext.encode())
            if i > 0:
                logger.info("Token decrypted with previous key (rotation in progress)")
            return decrypted.decode()
        except InvalidToken:
            continue
        except Exception as e:
            logger.error(f"Unexpected error decrypting token: {e}")
            continue

    # All keys failed - token might be corrupted or from different key
    logger.warning("Failed to decrypt token with any available key")
    return ciphertext


def re_encrypt_token(ciphertext: str) -> Tuple[str, bool]:
    """
    Re-encrypt a token with the current key.

    Used during key rotation to migrate tokens from old key to new key.

    Args:
        ciphertext: The encrypted (or plaintext) token

    Returns:
        Tuple of (encrypted_token, was_changed)
        - encrypted_token: The token encrypted with current key
        - was_changed: True if the token was re-encrypted, False if unchanged
    """
    if not ciphertext:
        return ciphertext, False

    fernet = _get_fernet()
    if fernet is None:
        return ciphertext, False

    # First decrypt (handles legacy plaintext and old keys)
    plaintext = decrypt_token(ciphertext)

    # Check if it was already encrypted with current key
    if is_encrypted(ciphertext):
        try:
            # Try decrypting with current key only
            fernet.decrypt(ciphertext.encode())
            # Success - already encrypted with current key
            return ciphertext, False
        except InvalidToken:
            # Encrypted with old key - needs re-encryption
            pass

    # Encrypt with current key
    new_encrypted = encrypt_token(plaintext)
    return new_encrypted, new_encrypted != ciphertext


def is_encryption_enabled() -> bool:
    """Check if encryption is properly configured."""
    return _get_fernet() is not None


# Alias for compatibility
is_encryption_configured = is_encryption_enabled


def is_key_rotation_active() -> bool:
    """Check if key rotation is in progress (previous key is configured)."""
    _, previous = _initialize_fernets()
    return previous is not None


def validate_encryption_config() -> dict:
    """
    Validate encryption configuration and return status.

    Returns:
        dict with keys:
        - enabled: bool - Is encryption enabled?
        - rotation_active: bool - Is key rotation in progress?
        - warnings: List[str] - Any configuration warnings
        - errors: List[str] - Any configuration errors
    """
    current, previous = _initialize_fernets()

    result = {
        "enabled": current is not None,
        "rotation_active": previous is not None,
        "warnings": [],
        "errors": []
    }

    if not current:
        if settings.ENVIRONMENT == "production":
            result["errors"].append(
                "ENCRYPTION_KEY not configured in production! "
                "OAuth tokens will be stored in plaintext."
            )
        else:
            result["warnings"].append(
                "ENCRYPTION_KEY not configured. Token encryption is disabled."
            )

    if previous and not current:
        result["errors"].append(
            "ENCRYPTION_KEY_PREVIOUS is set but ENCRYPTION_KEY is not. "
            "This is an invalid configuration."
        )

    return result


# Alias for compatibility with migration script
validate_encryption_setup = validate_encryption_config


def require_encryption_in_production():
    """
    Raise an error if encryption is not configured in production.

    Call this during app startup to enforce encryption in production.
    """
    if settings.ENVIRONMENT != "production":
        return

    if not is_encryption_enabled():
        raise RuntimeError(
            "ENCRYPTION_KEY is required in production environment! "
            "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
