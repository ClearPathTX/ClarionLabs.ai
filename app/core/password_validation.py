"""
Shared password complexity validation.

Enforces NIST SP 800-63B-inspired rules:
- Minimum 8 characters (enforced by Pydantic Field)
- At least 1 uppercase letter
- At least 1 lowercase letter
- At least 1 digit
- At least 1 special character (any non-alphanumeric)
- Not in common passwords list
- No null bytes
"""

import re

from app.core.common_passwords import COMMON_PASSWORDS


def validate_password_complexity(password: str) -> str:
    """Validate password meets complexity requirements.

    Intended to be called from Pydantic ``@field_validator`` methods.
    Returns the password unchanged on success; raises ``ValueError``
    with a user-friendly message on failure.
    """
    if "\x00" in password:
        raise ValueError("Password must not contain null bytes")

    if password.lower() in COMMON_PASSWORDS:
        raise ValueError(
            "This password is too common. Please choose a stronger password."
        )

    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter")

    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter")

    if not re.search(r"[0-9]", password):
        raise ValueError("Password must contain at least one number")

    if not re.search(r"[^a-zA-Z0-9]", password):
        raise ValueError("Password must contain at least one special character")

    return password
