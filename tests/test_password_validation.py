"""Tests for password complexity validation (app.core.password_validation)."""

import pytest

from app.core.password_validation import validate_password_complexity


# ---------------------------------------------------------------------------
# Valid passwords
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pwd", [
    "Abcdef1!",          # exactly 8 chars, meets all rules
    "StrongP@ss1",       # typical strong password
    "My$ecure99",        # mixed complexity
    "A1!aaaaaaa",        # min complexity spread
    "X9#kkkkkkkkkkkkkk", # longer password
])
def test_valid_passwords_accepted(pwd: str):
    assert validate_password_complexity(pwd) == pwd


# ---------------------------------------------------------------------------
# Missing character classes
# ---------------------------------------------------------------------------

def test_rejects_no_uppercase():
    with pytest.raises(ValueError, match="uppercase"):
        validate_password_complexity("abcdef1!")


def test_rejects_no_lowercase():
    with pytest.raises(ValueError, match="lowercase"):
        validate_password_complexity("ABCDEF1!")


def test_rejects_no_digit():
    with pytest.raises(ValueError, match="number"):
        validate_password_complexity("Abcdefg!")


def test_rejects_no_special():
    with pytest.raises(ValueError, match="special"):
        validate_password_complexity("Abcdefg1")


# ---------------------------------------------------------------------------
# Null bytes
# ---------------------------------------------------------------------------

def test_rejects_null_bytes():
    with pytest.raises(ValueError, match="null"):
        validate_password_complexity("Abcde\x001!")


# ---------------------------------------------------------------------------
# Common passwords
# ---------------------------------------------------------------------------

def test_rejects_common_password_before_complexity_checks():
    """A short common password is rejected as 'too common', not for missing
    character classes — proving the common-password check runs first."""
    with pytest.raises(ValueError, match="too common"):
        validate_password_complexity("password")


def test_rejects_common_password_case_insensitive():
    """Common-password lookup is case-insensitive (lowered before comparison)."""
    with pytest.raises(ValueError, match="too common"):
        validate_password_complexity("PASSWORD")


def test_rejects_common_password_that_meets_complexity(monkeypatch):
    """A password meeting ALL complexity rules should still be rejected if
    it appears in the common list. We inject a known-complex entry to
    isolate the common-password check from the character-class checks."""
    from app.core import password_validation
    original = password_validation.COMMON_PASSWORDS
    # Temporarily add a complex password to the blocklist
    monkeypatch.setattr(
        password_validation,
        "COMMON_PASSWORDS",
        original | frozenset({"t3st!ng_c0mplex"}),
    )
    with pytest.raises(ValueError, match="too common"):
        validate_password_complexity("T3st!ng_C0mplex")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_exactly_eight_chars():
    """Boundary: exactly 8 characters meeting all rules should pass."""
    assert validate_password_complexity("Aa1!xxxx") == "Aa1!xxxx"


def test_returns_password_unchanged():
    pwd = "  Spaced Out1! "
    assert validate_password_complexity(pwd) == pwd
