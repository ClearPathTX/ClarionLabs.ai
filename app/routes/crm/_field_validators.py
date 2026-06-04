"""Shared Pydantic-compatible field validators for CRM request schemas.

Server-side mirror of `Front_End_UI/clearpath-ui/src/lib/validators.ts`
(Bundle 3 of the CRM testing-bugs remediation plan). The client gates
input via Zod; this module enforces the same contract at the API
boundary so a malicious or buggy client can't bypass it.

Why a separate module
---------------------
The same validators are referenced by ``LeadCreateRequest`` /
``LeadUpdateRequest`` in ``schemas.py`` AND ``ContactCreate`` /
``ContactUpdate`` in ``contacts.py``. Keeping them in one place
means the format contract has a single source of truth — change the
zip regex once and both lead + contact creation pick it up.

Behavior
--------
All validators are tolerant of ``None`` and the empty string (they
pass through unchanged). This matches the Zod schemas' "empty means
not provided, don't validate" stance. Required-ness is enforced by
the field annotation (e.g. ``: str``) or a separate refine on the
model; format validation only fires when a value is actually present.
"""
from __future__ import annotations

import re
from typing import Optional


_PHONE_VALID_LENGTHS = (10, 11)
_PHONE_DIGITS_RE = re.compile(r"\D")
# Zod uses .email() + a "must contain dot in domain" refine. The full
# RFC-5322 grammar is overkill — match the same shape the client allows.
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$")
_ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")
_STATE_RE = re.compile(r"^[A-Z]{2}$")


def _is_blank(value: Optional[str]) -> bool:
    return value is None or value == "" or (isinstance(value, str) and value.strip() == "")


def validate_phone(value: Optional[str]) -> Optional[str]:
    """US phone — must reduce to 10 digits (or 11 starting with country code 1).

    Returns the input unchanged on success (no normalization to digits-only;
    the client may have submitted formatted input that downstream views
    prefer to display verbatim). Raises ValueError on format failure.
    """
    if _is_blank(value):
        return value
    assert value is not None  # for type checker
    digits = _PHONE_DIGITS_RE.sub("", value)
    if len(digits) == 10:
        return value
    if len(digits) == 11 and digits.startswith("1"):
        return value
    raise ValueError("Phone must be a 10-digit US number")


def validate_email_with_tld(value: Optional[str]) -> Optional[str]:
    """Email — must contain @, a domain, and a TLD of at least 2 letters.

    Closes the "test@test" gap that bare RFC validation accepts.
    """
    if _is_blank(value):
        return value
    assert value is not None
    if not _EMAIL_RE.match(value.strip()):
        raise ValueError("Email must include a domain (e.g. .com)")
    return value.strip()


def validate_zip(value: Optional[str]) -> Optional[str]:
    """US zip — 5 digits or 5-4 ZIP+4 format."""
    if _is_blank(value):
        return value
    assert value is not None
    if not _ZIP_RE.match(value.strip()):
        raise ValueError("Zip must be 5 digits (or 5+4)")
    return value.strip()


def validate_state(value: Optional[str]) -> Optional[str]:
    """US state abbreviation — 2 uppercase letters. Auto-uppercases.

    Matches the Zod stateSchema's loose-tuple approach (regex check vs.
    enum membership) so Salesforce-imported leads carrying territory
    codes (PR, GU, VI) round-trip without surfacing as bad data.
    """
    if _is_blank(value):
        return value
    assert value is not None
    upper = value.strip().upper()
    if not _STATE_RE.match(upper):
        raise ValueError("State must be a 2-letter code (e.g. CA)")
    return upper
