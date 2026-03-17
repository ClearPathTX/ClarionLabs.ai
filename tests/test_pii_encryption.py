"""
Tests for PII/PHI encryption infrastructure (Phase A).

Covers:
- Encrypt/decrypt roundtrip (string, date, JSON)
- Hash determinism and normalization
- Key rotation
- Backward compat (plaintext passthrough)
- TypeDecorator SQLite passthrough
- Masking functions
"""

import os
import datetime
import json

# Set env before any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pii-encryption-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch, MagicMock
from cryptography.fernet import Fernet


# ---------------------------------------------------------------------------
# pii_encryption module tests
# ---------------------------------------------------------------------------

class TestEncryptDecrypt:
    """Core encrypt/decrypt roundtrip tests."""

    def setup_method(self):
        """Reset encryption state before each test."""
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()

    def _patch_keys(self, current=None, previous=None, hash_key=None):
        """Patch settings with given keys."""
        return patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=current,
            PII_ENCRYPTION_KEY_PREVIOUS=previous,
            PII_HASH_KEY=hash_key,
            ENVIRONMENT="development",
        )

    def test_roundtrip_string(self):
        key = Fernet.generate_key().decode()
        with self._patch_keys(current=key):
            from app.core.pii_encryption import encrypt_pii, decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            encrypted = encrypt_pii("John Doe")
            assert encrypted != "John Doe"
            assert encrypted.startswith("gAAAAA")
            assert decrypt_pii(encrypted) == "John Doe"

    def test_roundtrip_empty_and_none(self):
        key = Fernet.generate_key().decode()
        with self._patch_keys(current=key):
            from app.core.pii_encryption import encrypt_pii, decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            assert encrypt_pii("") == ""
            assert encrypt_pii(None) is None
            assert decrypt_pii("") == ""
            assert decrypt_pii(None) is None

    def test_no_key_passthrough(self):
        with self._patch_keys(current=None):
            from app.core.pii_encryption import encrypt_pii, decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            assert encrypt_pii("plain text") == "plain text"
            assert decrypt_pii("plain text") == "plain text"

    def test_plaintext_passthrough_on_decrypt(self):
        """Plaintext values (not Fernet-prefixed) pass through decrypt unchanged."""
        key = Fernet.generate_key().decode()
        with self._patch_keys(current=key):
            from app.core.pii_encryption import decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            assert decrypt_pii("just plain text") == "just plain text"
            assert decrypt_pii("555-123-4567") == "555-123-4567"

    def test_key_rotation(self):
        """Value encrypted with old key decrypts when previous key is configured."""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()

        # Encrypt with old key
        with self._patch_keys(current=old_key):
            from app.core.pii_encryption import encrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            encrypted = encrypt_pii("secret data")

        # Decrypt with new key (old key as previous)
        with self._patch_keys(current=new_key, previous=old_key):
            from app.core.pii_encryption import decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            assert decrypt_pii(encrypted) == "secret data"

    def test_re_encrypt(self):
        """re_encrypt_pii migrates from old key to new key."""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()

        with self._patch_keys(current=old_key):
            from app.core.pii_encryption import encrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            encrypted_old = encrypt_pii("migrate me")

        with self._patch_keys(current=new_key, previous=old_key):
            from app.core.pii_encryption import re_encrypt_pii, decrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            new_encrypted, changed = re_encrypt_pii(encrypted_old)
            assert changed is True
            assert new_encrypted != encrypted_old
            assert decrypt_pii(new_encrypted) == "migrate me"

    def test_is_pii_encrypted(self):
        from app.core.pii_encryption import is_pii_encrypted
        assert is_pii_encrypted("") is False
        assert is_pii_encrypted(None) is False
        assert is_pii_encrypted("plain text") is False
        assert is_pii_encrypted("gAAAAA" + "x" * 100) is True
        assert is_pii_encrypted("gAAAAA" + "x" * 10) is False  # Too short


class TestEncryptJSON:
    """JSON encrypt/decrypt tests."""

    def setup_method(self):
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()

    def test_roundtrip_dict(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import encrypt_pii_json, decrypt_pii_json, reset_pii_encryption
            reset_pii_encryption()
            data = {"name": "John", "dob": "1990-01-15", "codes": [1, 2, 3]}
            encrypted = encrypt_pii_json(data)
            assert isinstance(encrypted, str)
            assert encrypted.startswith("gAAAAA")
            result = decrypt_pii_json(encrypted)
            assert result == data

    def test_none_passthrough(self):
        from app.core.pii_encryption import encrypt_pii_json, decrypt_pii_json
        assert encrypt_pii_json(None) is None
        assert decrypt_pii_json(None) is None

    def test_plain_json_backward_compat(self):
        """decrypt_pii_json handles plain JSON strings (pre-encryption data)."""
        from app.core.pii_encryption import decrypt_pii_json
        plain = json.dumps({"key": "value"})
        result = decrypt_pii_json(plain)
        assert result == {"key": "value"}


class TestPIIHash:
    """Hash computation and normalization tests."""

    def _patch_hash_key(self, key="test-hash-key-32-bytes-long-here"):
        return patch.object(
            __import__("app.core.pii_encryption", fromlist=["settings"]).settings,
            "PII_HASH_KEY",
            key,
        )

    def test_deterministic(self):
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            h1 = compute_pii_hash("5551234567", "phone")
            h2 = compute_pii_hash("5551234567", "phone")
            assert h1 == h2
            assert len(h1) == 64  # SHA-256 hex

    def test_phone_normalization(self):
        """Different phone formats → same hash."""
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            h1 = compute_pii_hash("(555) 123-4567", "phone")
            h2 = compute_pii_hash("555-123-4567", "phone")
            h3 = compute_pii_hash("5551234567", "phone")
            h4 = compute_pii_hash("+1 555 123 4567", "phone")  # 11 digits, drop leading 1
            h5 = compute_pii_hash("15551234567", "phone")
            assert h1 == h2 == h3 == h4 == h5

    def test_email_normalization(self):
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            h1 = compute_pii_hash("John@Example.COM", "email")
            h2 = compute_pii_hash("john@example.com", "email")
            h3 = compute_pii_hash("  john@example.com  ", "email")
            assert h1 == h2 == h3

    def test_name_normalization(self):
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            h1 = compute_pii_hash("John Doe", "name")
            h2 = compute_pii_hash("john doe", "name")
            h3 = compute_pii_hash("  John Doe  ", "name")
            assert h1 == h2 == h3

    def test_empty_returns_none(self):
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            assert compute_pii_hash("", "phone") is None
            assert compute_pii_hash(None, "phone") is None

    def test_no_hash_key_returns_none(self):
        with patch.object(
            __import__("app.core.pii_encryption", fromlist=["settings"]).settings,
            "PII_HASH_KEY",
            None,
        ):
            from app.core.pii_encryption import compute_pii_hash
            assert compute_pii_hash("5551234567", "phone") is None

    def test_different_values_different_hashes(self):
        with self._patch_hash_key():
            from app.core.pii_encryption import compute_pii_hash
            h1 = compute_pii_hash("5551234567", "phone")
            h2 = compute_pii_hash("5559876543", "phone")
            assert h1 != h2


class TestProductionValidation:
    """require_pii_encryption_in_production tests."""

    def setup_method(self):
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()

    def test_no_error_in_development(self):
        with patch.multiple(
            "app.core.pii_encryption.settings",
            ENVIRONMENT="development",
            PII_ENCRYPTION_KEY=None,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            PII_HASH_KEY=None,
        ):
            from app.core.pii_encryption import require_pii_encryption_in_production, reset_pii_encryption
            reset_pii_encryption()
            require_pii_encryption_in_production()  # Should not raise

    def test_error_in_production_without_key(self):
        with patch.multiple(
            "app.core.pii_encryption.settings",
            ENVIRONMENT="production",
            PII_ENCRYPTION_KEY=None,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            PII_HASH_KEY=None,
        ):
            from app.core.pii_encryption import require_pii_encryption_in_production, reset_pii_encryption
            reset_pii_encryption()
            with pytest.raises(RuntimeError, match="PII_ENCRYPTION_KEY"):
                require_pii_encryption_in_production()

    def test_error_in_production_without_hash_key(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            ENVIRONMENT="production",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            PII_HASH_KEY=None,
        ):
            from app.core.pii_encryption import require_pii_encryption_in_production, reset_pii_encryption
            reset_pii_encryption()
            with pytest.raises(RuntimeError, match="PII_HASH_KEY"):
                require_pii_encryption_in_production()

    def test_no_error_in_production_with_keys(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            ENVIRONMENT="production",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            PII_HASH_KEY="some-hash-key-32-chars-or-more!!",
        ):
            from app.core.pii_encryption import require_pii_encryption_in_production, reset_pii_encryption
            reset_pii_encryption()
            require_pii_encryption_in_production()  # Should not raise


# ---------------------------------------------------------------------------
# TypeDecorator tests
# ---------------------------------------------------------------------------

class TestTypeDecorators:
    """EncryptedString, EncryptedDate, EncryptedJSON TypeDecorator tests."""

    def _make_dialect(self, name):
        d = MagicMock()
        d.name = name
        return d

    def test_encrypted_string_sqlite_passthrough(self):
        from app.core.pii_types import EncryptedString
        t = EncryptedString()
        dialect = self._make_dialect("sqlite")
        assert t.process_bind_param("hello", dialect) == "hello"
        assert t.process_result_value("hello", dialect) == "hello"
        assert t.process_bind_param(None, dialect) is None
        assert t.process_result_value(None, dialect) is None

    def test_encrypted_string_postgres(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedString
            t = EncryptedString()
            dialect = self._make_dialect("postgresql")
            encrypted = t.process_bind_param("secret", dialect)
            assert encrypted.startswith("gAAAAA")
            assert t.process_result_value(encrypted, dialect) == "secret"

    def test_encrypted_date_sqlite_passthrough(self):
        from app.core.pii_types import EncryptedDate
        t = EncryptedDate()
        dialect = self._make_dialect("sqlite")
        d = datetime.date(1990, 5, 15)
        stored = t.process_bind_param(d, dialect)
        assert stored == "1990-05-15"
        result = t.process_result_value(stored, dialect)
        assert result == d

    def test_encrypted_date_postgres(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedDate
            t = EncryptedDate()
            dialect = self._make_dialect("postgresql")
            d = datetime.date(1990, 5, 15)
            encrypted = t.process_bind_param(d, dialect)
            assert encrypted.startswith("gAAAAA")
            result = t.process_result_value(encrypted, dialect)
            assert result == d

    def test_encrypted_date_none(self):
        from app.core.pii_types import EncryptedDate
        t = EncryptedDate()
        dialect = self._make_dialect("postgresql")
        assert t.process_bind_param(None, dialect) is None
        assert t.process_result_value(None, dialect) is None

    def test_encrypted_json_sqlite_passthrough(self):
        from app.core.pii_types import EncryptedJSON
        t = EncryptedJSON()
        dialect = self._make_dialect("sqlite")
        data = {"name": "test", "values": [1, 2]}
        stored = t.process_bind_param(data, dialect)
        assert isinstance(stored, str)
        result = t.process_result_value(stored, dialect)
        assert result == data

    def test_encrypted_json_postgres(self):
        key = Fernet.generate_key().decode()
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedJSON
            t = EncryptedJSON()
            dialect = self._make_dialect("postgresql")
            data = {"patient": "John", "codes": ["A01", "B02"]}
            encrypted = t.process_bind_param(data, dialect)
            assert encrypted.startswith("gAAAAA")
            result = t.process_result_value(encrypted, dialect)
            assert result == data


# ---------------------------------------------------------------------------
# Masking tests
# ---------------------------------------------------------------------------

class TestMasking:
    """pii_masking function tests."""

    def test_mask_phone(self):
        from app.core.pii_masking import mask_phone
        assert mask_phone("5551234567") == "***-***-4567"
        assert mask_phone("(555) 123-4567") == "***-***-4567"
        assert mask_phone("+15551234567") == "***-***-4567"
        assert mask_phone("1234") == "***"
        assert mask_phone("") == "***"
        assert mask_phone(None) == "***"

    def test_mask_email(self):
        from app.core.pii_masking import mask_email
        assert mask_email("john@example.com") == "j***@example.com"
        assert mask_email("a@b.com") == "a***@b.com"
        assert mask_email("") == "***@***"
        assert mask_email(None) == "***@***"
        assert mask_email("nope") == "***@***"

    def test_mask_name(self):
        from app.core.pii_masking import mask_name
        assert mask_name("John Smith") == "J*** S***"
        assert mask_name("Jane") == "J***"
        assert mask_name("") == "***"
        assert mask_name(None) == "***"

    def test_mask_ssn(self):
        from app.core.pii_masking import mask_ssn
        assert mask_ssn("123-45-6789") == "***"
        assert mask_ssn("") == "***"

    def test_mask_dob(self):
        from app.core.pii_masking import mask_dob
        assert mask_dob("1990-05-15") == "****-**-15"
        assert mask_dob(datetime.date(1990, 5, 15)) == "****-**-15"
        assert mask_dob("") == "***"
        assert mask_dob(None) == "***"


# ---------------------------------------------------------------------------
# Audit service SENSITIVE_FIELDS expansion test
# ---------------------------------------------------------------------------

class TestAuditSensitiveFields:
    """Verify SENSITIVE_FIELDS includes PII field names."""

    def test_pii_fields_in_sensitive_set(self):
        from app.services.audit_service import SENSITIVE_FIELDS
        pii_fields = {
            "phone", "phone_number", "email", "contact_email",
            "first_name", "last_name", "date_of_birth",
            "ssn_last_four", "subscriber_ssn_encrypted",
            "member_id", "address_line1", "substance_usage",
            "mailing_street",
        }
        for field in pii_fields:
            assert field in SENSITIVE_FIELDS, f"{field} missing from SENSITIVE_FIELDS"
