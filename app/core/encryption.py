"""
Encryption utilities for sensitive data at rest.

Uses Fernet symmetric encryption (AES-128-CBC with HMAC) for:
- OAuth access tokens
- OAuth refresh tokens
- API keys stored in database

The ENCRYPTION_KEY must be set in environment variables.
Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
from loguru import logger

# Module-level cipher instance (initialized on first use)
_fernet: Optional[Fernet] = None


def _get_fernet() -> Fernet:
    """
    Get or initialize the Fernet cipher.

    Lazy initialization to avoid import-time errors if ENCRYPTION_KEY is not set.
    """
    global _fernet

    if _fernet is None:
        from app.core.config import settings

        if not settings.ENCRYPTION_KEY:
            raise ValueError(
                "ENCRYPTION_KEY is not configured. "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )

        try:
            _fernet = Fernet(settings.ENCRYPTION_KEY.encode())
        except Exception as e:
            raise ValueError(f"Invalid ENCRYPTION_KEY format: {e}")

    return _fernet


def encrypt_token(plaintext: str) -> str:
    """
    Encrypt a token or sensitive string.

    Args:
        plaintext: The string to encrypt (e.g., OAuth access token)

    Returns:
        Base64-encoded encrypted string

    Raises:
        ValueError: If encryption fails or ENCRYPTION_KEY is invalid
    """
    if not plaintext:
        return ""

    try:
        fernet = _get_fernet()
        encrypted = fernet.encrypt(plaintext.encode())
        return encrypted.decode()
    except Exception as e:
        logger.error(f"Encryption failed: {e}")
        raise ValueError(f"Failed to encrypt token: {e}")


def decrypt_token(ciphertext: str) -> str:
    """
    Decrypt an encrypted token.

    Args:
        ciphertext: Base64-encoded encrypted string

    Returns:
        Decrypted plaintext string

    Raises:
        ValueError: If decryption fails (wrong key, corrupted data, or tampered)
    """
    if not ciphertext:
        return ""

    try:
        fernet = _get_fernet()
        decrypted = fernet.decrypt(ciphertext.encode())
        return decrypted.decode()
    except InvalidToken:
        logger.error("Decryption failed: Invalid token (wrong key or corrupted data)")
        raise ValueError("Failed to decrypt token: Invalid or corrupted data")
    except Exception as e:
        logger.error(f"Decryption failed: {e}")
        raise ValueError(f"Failed to decrypt token: {e}")


def is_encrypted(value: str) -> bool:
    """
    Check if a value appears to be Fernet-encrypted.

    Fernet tokens are base64-encoded and start with 'gAAAAA' (version byte + timestamp).

    Args:
        value: String to check

    Returns:
        True if the value appears to be Fernet-encrypted
    """
    if not value or len(value) < 50:
        return False

    # Fernet tokens start with 'gAAAAA' (base64 of version 0x80 + 8-byte timestamp)
    return value.startswith('gAAAAA')


def encrypt_if_needed(value: str) -> str:
    """
    Encrypt a value only if it's not already encrypted.

    Useful for migration scripts that need to be idempotent.

    Args:
        value: String that may or may not be encrypted

    Returns:
        Encrypted string (unchanged if already encrypted)
    """
    if not value:
        return ""

    if is_encrypted(value):
        return value

    return encrypt_token(value)


def decrypt_if_needed(value: str) -> str:
    """
    Decrypt a value only if it appears to be encrypted.

    Handles both encrypted and plaintext values gracefully.

    Args:
        value: String that may or may not be encrypted

    Returns:
        Decrypted string (unchanged if not encrypted)
    """
    if not value:
        return ""

    if not is_encrypted(value):
        return value

    return decrypt_token(value)
