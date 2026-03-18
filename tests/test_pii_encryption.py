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
        """Validates Fernet token structure detection."""
        from app.core.pii_encryption import is_pii_encrypted, encrypt_pii, reset_pii_encryption
        assert is_pii_encrypted("") is False
        assert is_pii_encrypted(None) is False
        assert is_pii_encrypted("plain text") is False
        assert is_pii_encrypted("gAAAAA" + "x" * 100) is False  # Fake prefix, invalid structure
        assert is_pii_encrypted("gAAAAA" + "x" * 10) is False  # Too short

        # Real Fernet token should pass
        key = Fernet.generate_key().decode()
        with self._patch_keys(current=key):
            reset_pii_encryption()
            real_encrypted = encrypt_pii("test value")
            assert is_pii_encrypted(real_encrypted) is True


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
        ), patch("app.core.pii_encryption._is_production", return_value=False):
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


# ---------------------------------------------------------------------------
# TypeDecorator integration tests (mock PostgreSQL dialect)
# ---------------------------------------------------------------------------

class TestTypeDecoratorIntegration:
    """Test EncryptedString/EncryptedDate/EncryptedJSON TypeDecorators
    with a mocked PostgreSQL dialect to verify the full encrypt→store→read→decrypt path.
    """

    def setup_method(self):
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()

    def _pg_dialect(self):
        """Create a mock PostgreSQL dialect."""
        dialect = MagicMock()
        dialect.name = "postgresql"
        return dialect

    def _sqlite_dialect(self):
        dialect = MagicMock()
        dialect.name = "sqlite"
        return dialect

    def _patch_keys(self, key):
        return patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            PII_HASH_KEY="test-hash-key-32-bytes-long-here",
            ENVIRONMENT="development",
        )

    def test_encrypted_string_roundtrip(self):
        """EncryptedString: plaintext → encrypt on bind → decrypt on result."""
        key = Fernet.generate_key().decode()
        with self._patch_keys(key):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedString
            td = EncryptedString()
            pg = self._pg_dialect()

            bound = td.process_bind_param("John Doe", pg)
            assert bound != "John Doe"
            assert bound.startswith("gAAAAA")

            result = td.process_result_value(bound, pg)
            assert result == "John Doe"

    def test_encrypted_string_none(self):
        from app.core.pii_types import EncryptedString
        td = EncryptedString()
        pg = self._pg_dialect()
        assert td.process_bind_param(None, pg) is None
        assert td.process_result_value(None, pg) is None

    def test_encrypted_string_sqlite_passthrough(self):
        """SQLite dialect skips encryption entirely."""
        from app.core.pii_types import EncryptedString
        td = EncryptedString()
        sqlite = self._sqlite_dialect()
        assert td.process_bind_param("plaintext", sqlite) == "plaintext"
        assert td.process_result_value("plaintext", sqlite) == "plaintext"

    def test_encrypted_string_double_encryption_guard(self):
        """Already-encrypted values are not double-encrypted."""
        key = Fernet.generate_key().decode()
        with self._patch_keys(key):
            from app.core.pii_encryption import encrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedString
            td = EncryptedString()
            pg = self._pg_dialect()

            # Pre-encrypt
            pre_encrypted = encrypt_pii("secret")
            # Pass through TypeDecorator — should NOT double-encrypt
            bound = td.process_bind_param(pre_encrypted, pg)
            assert bound == pre_encrypted  # Same ciphertext, not wrapped again

            # Should still decrypt to original value
            result = td.process_result_value(bound, pg)
            assert result == "secret"

    def test_encrypted_date_roundtrip(self):
        """EncryptedDate: date → ISO string → encrypt → decrypt → date."""
        key = Fernet.generate_key().decode()
        with self._patch_keys(key):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedDate
            td = EncryptedDate()
            pg = self._pg_dialect()

            test_date = datetime.date(1990, 5, 15)
            bound = td.process_bind_param(test_date, pg)
            assert bound != "1990-05-15"
            assert bound.startswith("gAAAAA")

            result = td.process_result_value(bound, pg)
            assert result == test_date

    def test_encrypted_date_none(self):
        from app.core.pii_types import EncryptedDate
        td = EncryptedDate()
        pg = self._pg_dialect()
        assert td.process_bind_param(None, pg) is None
        assert td.process_result_value(None, pg) is None

    def test_encrypted_json_roundtrip(self):
        """EncryptedJSON: dict → JSON → encrypt → decrypt → dict."""
        key = Fernet.generate_key().decode()
        with self._patch_keys(key):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedJSON
            td = EncryptedJSON()
            pg = self._pg_dialect()

            test_data = {"name": "John", "codes": [1, 2, 3]}
            bound = td.process_bind_param(test_data, pg)
            assert bound.startswith("gAAAAA")

            result = td.process_result_value(bound, pg)
            assert result == test_data

    def test_encrypted_json_none(self):
        from app.core.pii_types import EncryptedJSON
        td = EncryptedJSON()
        pg = self._pg_dialect()
        assert td.process_bind_param(None, pg) is None
        assert td.process_result_value(None, pg) is None

    def test_key_rotation_via_type_decorator(self):
        """Value encrypted with old key decrypts after key rotation."""
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()

        # Encrypt with old key
        with self._patch_keys(old_key):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            from app.core.pii_types import EncryptedString
            td = EncryptedString()
            pg = self._pg_dialect()
            bound = td.process_bind_param("secret data", pg)

        # Decrypt with new key (old as previous)
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=new_key,
            PII_ENCRYPTION_KEY_PREVIOUS=old_key,
            PII_HASH_KEY="test-hash-key-32-bytes-long-here",
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import reset_pii_encryption
            reset_pii_encryption()
            result = td.process_result_value(bound, pg)
            assert result == "secret data"


# ---------------------------------------------------------------------------
# re_encrypt_pii corruption detection tests
# ---------------------------------------------------------------------------

class TestReEncryptCorruptionDetection:
    """Verify re_encrypt_pii detects and skips corrupted ciphertext."""

    def setup_method(self):
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()

    def test_corrupted_ciphertext_not_re_encrypted(self):
        """Corrupted ciphertext should NOT be re-encrypted (data loss prevention)."""
        key_a = Fernet.generate_key().decode()
        key_b = Fernet.generate_key().decode()
        key_c = Fernet.generate_key().decode()  # Neither current nor previous

        # Encrypt with key_c (unknown to future rotation)
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key_c,
            PII_ENCRYPTION_KEY_PREVIOUS=None,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import encrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            encrypted_with_unknown_key = encrypt_pii("lost data")

        # Try to re-encrypt with key_a (previous=key_b) — neither can decrypt key_c
        with patch.multiple(
            "app.core.pii_encryption.settings",
            PII_ENCRYPTION_KEY=key_a,
            PII_ENCRYPTION_KEY_PREVIOUS=key_b,
            ENVIRONMENT="development",
        ):
            from app.core.pii_encryption import re_encrypt_pii, reset_pii_encryption
            reset_pii_encryption()
            result, changed = re_encrypt_pii(encrypted_with_unknown_key)

            # Should return original unchanged — not re-encrypt garbage
            assert changed is False
            assert result == encrypted_with_unknown_key


# ---------------------------------------------------------------------------
# Phone normalization edge case tests
# ---------------------------------------------------------------------------

class TestPhoneNormalization:
    """Verify _normalize_phone handles all phone formats consistently."""

    def test_formats_all_normalize_to_same(self):
        """All common US phone formats should produce the same hash."""
        from app.core.pii_encryption import _normalize_phone
        formats = [
            "2392706650",         # 10-digit
            "12392706650",        # 11-digit with country code
            "+12392706650",       # E.164
            "(239) 270-6650",     # Formatted
            "239-270-6650",       # Dashed
            "239.270.6650",       # Dotted
            "+1 (239) 270-6650",  # Full formatted E.164
        ]
        results = [_normalize_phone(f) for f in formats]
        assert all(r == "2392706650" for r in results), f"Inconsistent: {results}"

    def test_short_numbers_pass_through(self):
        from app.core.pii_encryption import _normalize_phone
        assert _normalize_phone("239") == "239"
        assert _normalize_phone("") == ""

    def test_hash_consistency_across_formats(self):
        """compute_pii_hash produces same hash for all phone formats."""
        with patch.object(
            __import__("app.core.pii_encryption", fromlist=["settings"]).settings,
            "PII_HASH_KEY",
            "test-hash-key-32-bytes-long-here",
        ):
            from app.core.pii_encryption import compute_pii_hash
            formats = [
                "2392706650",
                "12392706650",
                "+12392706650",
                "(239) 270-6650",
            ]
            hashes = [compute_pii_hash(f, "phone") for f in formats]
            assert len(set(hashes)) == 1, f"Hashes not consistent: {hashes}"
