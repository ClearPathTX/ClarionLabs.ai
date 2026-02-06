"""
Token Encryption Utilities

Provides Fernet symmetric encryption for OAuth tokens at rest.
Uses ENCRYPTION_KEY from environment variable.

SECURITY NOTES:
- Fernet guarantees that data encrypted using it cannot be manipulated or read without the key
- Uses AES-128-CBC with HMAC-SHA256 for authentication
- Keys should be 32 url-safe base64-encoded bytes
- Generate a new key with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

import os
from typing import Optional
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from loguru import logger


# =============================================================================
# Encryption Key Management
# =============================================================================

def _get_encryption_key() -> Optional[bytes]:
    """
    Get the encryption key from environment variable.
    Returns None if not configured (graceful degradation for development).
    """
    key = os.getenv("ENCRYPTION_KEY")
    if not key:
        return None

    # Fernet keys must be 32 url-safe base64-encoded bytes
    try:
        key_bytes = key.encode('utf-8')
        # Validate the key by creating a Fernet instance
        Fernet(key_bytes)
        return key_bytes
    except Exception as e:
        logger.error(f"Invalid ENCRYPTION_KEY format: {e}")
        return None


@lru_cache(maxsize=1)
def get_fernet() -> Optional[Fernet]:
    """
    Get a cached Fernet instance for encryption/decryption.
    Returns None if ENCRYPTION_KEY is not configured.
    """
    key = _get_encryption_key()
    if key is None:
        return None
    return Fernet(key)


def is_encryption_configured() -> bool:
    """Check if encryption is properly configured."""
    return get_fernet() is not None


# =============================================================================
# Token Encryption/Decryption Functions
# =============================================================================

def encrypt_token(token: str) -> str:
    """
    Encrypt a token (access token, refresh token, API key) for storage.

    Args:
        token: The plaintext token to encrypt

    Returns:
        The encrypted token as a string, or the original token if encryption
        is not configured (development mode)

    Note:
        In production, ENCRYPTION_KEY should always be set.
        In development, tokens may be stored unencrypted for convenience.
    """
    if not token:
        return token

    fernet = get_fernet()
    if fernet is None:
        logger.warning(
            "ENCRYPTION_KEY not configured - storing token in PLAIN TEXT. "
            "This is a security risk in production!"
        )
        return token

    try:
        encrypted = fernet.encrypt(token.encode('utf-8'))
        return encrypted.decode('utf-8')
    except Exception as e:
        logger.error(f"Token encryption failed: {e}")
        raise ValueError(f"Failed to encrypt token: {e}")


def decrypt_token(encrypted_token: str) -> str:
    """
    Decrypt a token from storage.

    Args:
        encrypted_token: The encrypted token string

    Returns:
        The decrypted plaintext token, or the original value if it wasn't
        encrypted (legacy data or development mode)

    Note:
        This function handles both encrypted and unencrypted tokens gracefully
        to support migration from plaintext storage.
    """
    if not encrypted_token:
        return encrypted_token

    fernet = get_fernet()
    if fernet is None:
        # No encryption configured - assume token is plaintext
        return encrypted_token

    try:
        decrypted = fernet.decrypt(encrypted_token.encode('utf-8'))
        return decrypted.decode('utf-8')
    except InvalidToken:
        # Token was not encrypted (legacy data) - return as-is
        # This allows graceful migration from plaintext to encrypted storage
        logger.debug("Token appears to be unencrypted (legacy data)")
        return encrypted_token
    except Exception as e:
        logger.error(f"Token decryption failed: {e}")
        # Return the original to avoid breaking existing functionality
        return encrypted_token


def is_token_encrypted(token: str) -> bool:
    """
    Check if a token appears to be Fernet-encrypted.

    Fernet tokens are base64-encoded and start with 'gAAAAA' (version + timestamp).

    Args:
        token: The token string to check

    Returns:
        True if the token appears to be Fernet-encrypted
    """
    if not token:
        return False

    # Fernet tokens always start with 'gAAAAA' due to version byte and timestamp
    return token.startswith('gAAAAA') and len(token) > 100


# Aliases for compatibility with main branch code
is_encrypted = is_token_encrypted
encrypt_if_needed = lambda value: value if not value or is_encrypted(value) else encrypt_token(value)


# =============================================================================
# Migration Utilities
# =============================================================================

def migrate_token_to_encrypted(plaintext_token: str) -> tuple[str, bool]:
    """
    Migrate a potentially plaintext token to encrypted format.

    Args:
        plaintext_token: The token that may or may not be encrypted

    Returns:
        Tuple of (encrypted_token, was_migrated)
        - encrypted_token: The token in encrypted format
        - was_migrated: True if the token was actually encrypted (was plaintext)
    """
    if not plaintext_token:
        return plaintext_token, False

    # Check if already encrypted
    if is_token_encrypted(plaintext_token):
        return plaintext_token, False

    # Encrypt the plaintext token
    encrypted = encrypt_token(plaintext_token)
    was_migrated = encrypted != plaintext_token

    return encrypted, was_migrated


def validate_encryption_setup() -> dict:
    """
    Validate the encryption setup and return diagnostic information.

    Returns:
        Dictionary with validation results
    """
    key = os.getenv("ENCRYPTION_KEY")

    result = {
        "encryption_key_set": bool(key),
        "encryption_key_valid": False,
        "fernet_available": False,
        "test_encrypt_decrypt": False,
        "warnings": [],
        "errors": []
    }

    if not key:
        result["errors"].append("ENCRYPTION_KEY environment variable is not set")
        return result

    # Validate key format
    try:
        fernet = Fernet(key.encode('utf-8'))
        result["encryption_key_valid"] = True
        result["fernet_available"] = True
    except Exception as e:
        result["errors"].append(f"Invalid ENCRYPTION_KEY format: {e}")
        return result

    # Test encrypt/decrypt round-trip
    try:
        test_data = "test_token_12345"
        encrypted = fernet.encrypt(test_data.encode('utf-8'))
        decrypted = fernet.decrypt(encrypted).decode('utf-8')
        result["test_encrypt_decrypt"] = (decrypted == test_data)
    except Exception as e:
        result["errors"].append(f"Encrypt/decrypt test failed: {e}")

    return result
