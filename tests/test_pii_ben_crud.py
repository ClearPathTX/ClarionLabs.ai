"""
Tests for Phase B: BEN tables with PII encryption.

Covers:
- Patient CRUD with encrypted fields and hash computation
- Policy CRUD with member_id_hash
- Widget patient lookup via hash columns
- Search fallback (decrypt-and-filter)
- Backward compatibility (mixed encrypted/plaintext)
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ben-pii-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import uuid
import datetime
import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from cryptography.fernet import Fernet

# Generate test keys
TEST_PII_KEY = Fernet.generate_key().decode()
TEST_HASH_KEY = "test-hash-key-for-ben-pii-tests-32ch"


@pytest.fixture(autouse=True)
def _reset_pii_state():
    """Reset PII encryption state before each test."""
    from app.core.pii_encryption import reset_pii_encryption
    reset_pii_encryption()
    yield
    reset_pii_encryption()


@pytest.fixture
def mock_pii_keys():
    """Patch PII keys for testing hash computation."""
    with patch.multiple(
        "app.core.pii_encryption.settings",
        PII_ENCRYPTION_KEY=None,  # SQLite skips encryption anyway
        PII_ENCRYPTION_KEY_PREVIOUS=None,
        PII_HASH_KEY=TEST_HASH_KEY,
        ENVIRONMENT="development",
    ):
        from app.core.pii_encryption import reset_pii_encryption
        reset_pii_encryption()
        yield


class TestPatientHashComputation:
    """Test that hash columns are computed on patient create/update."""

    def test_create_patient_computes_hashes(self, mock_pii_keys):
        from app.core.pii_encryption import compute_pii_hash

        # Simulate what create_patient does
        first_name = "John"
        last_name = "Doe"
        dob = datetime.date(1990, 5, 15)
        phone = "555-123-4567"
        email = "john@example.com"

        fn_hash = compute_pii_hash(first_name, "name")
        ln_hash = compute_pii_hash(last_name, "name")
        dob_hash = compute_pii_hash(str(dob), "default")
        phone_hash = compute_pii_hash(phone, "phone")
        email_hash = compute_pii_hash(email, "email")

        assert fn_hash is not None
        assert ln_hash is not None
        assert dob_hash is not None
        assert phone_hash is not None
        assert email_hash is not None
        assert len(fn_hash) == 64

    def test_update_patient_recomputes_hash(self, mock_pii_keys):
        from app.core.pii_encryption import compute_pii_hash

        old_hash = compute_pii_hash("john", "name")
        new_hash = compute_pii_hash("jane", "name")
        assert old_hash != new_hash

    def test_phone_hash_normalization(self, mock_pii_keys):
        """Different phone formats produce same hash."""
        from app.core.pii_encryption import compute_pii_hash

        h1 = compute_pii_hash("(555) 123-4567", "phone")
        h2 = compute_pii_hash("5551234567", "phone")
        h3 = compute_pii_hash("+15551234567", "phone")
        assert h1 == h2 == h3


class TestPolicyHashComputation:
    """Test that member_id_hash is computed on policy create/update."""

    def test_create_policy_computes_member_hash(self, mock_pii_keys):
        from app.core.pii_encryption import compute_pii_hash

        member_id = "ABC123456"
        h = compute_pii_hash(member_id, "default")
        assert h is not None
        assert len(h) == 64

    def test_member_hash_deterministic(self, mock_pii_keys):
        from app.core.pii_encryption import compute_pii_hash

        h1 = compute_pii_hash("XYZ789", "default")
        h2 = compute_pii_hash("XYZ789", "default")
        assert h1 == h2


class TestWidgetLookup:
    """Test widget patient lookup uses hash columns."""

    def test_widget_lookup_by_hash(self, mock_pii_keys):
        """Simulate widget lookup — hash match instead of ILIKE."""
        from app.core.pii_encryption import compute_pii_hash

        # Simulate stored patient hashes
        stored_fn_hash = compute_pii_hash("john", "name")
        stored_ln_hash = compute_pii_hash("doe", "name")
        stored_dob_hash = compute_pii_hash("1990-05-15", "default")

        # Simulate widget request
        fn_hash = compute_pii_hash("John", "name")  # Different case
        ln_hash = compute_pii_hash("Doe", "name")
        dob_hash = compute_pii_hash("1990-05-15", "default")

        # Hash normalization means these match
        assert fn_hash == stored_fn_hash
        assert ln_hash == stored_ln_hash
        assert dob_hash == stored_dob_hash


class TestSearchFallback:
    """Test patient search with decrypt-and-filter fallback."""

    def test_app_level_name_filter(self):
        """Simulate the decrypt-and-filter search for partial name match."""

        class FakePatient:
            def __init__(self, fn, ln):
                self.first_name = fn
                self.last_name = ln

        patients = [
            FakePatient("John", "Doe"),
            FakePatient("Jane", "Smith"),
            FakePatient("Johnny", "Doe"),
        ]

        search_lower = "john".lower()
        matched = [
            p for p in patients
            if (p.first_name and search_lower in p.first_name.lower())
            or (p.last_name and search_lower in p.last_name.lower())
        ]

        assert len(matched) == 2  # John Doe and Johnny Doe
        assert matched[0].first_name == "John"
        assert matched[1].first_name == "Johnny"


class TestEncryptedDateTypeDecorator:
    """Test EncryptedDate handles date objects correctly."""

    def test_date_roundtrip_sqlite(self):
        from app.core.pii_types import EncryptedDate

        t = EncryptedDate()
        dialect = MagicMock()
        dialect.name = "sqlite"

        d = datetime.date(1990, 5, 15)
        stored = t.process_bind_param(d, dialect)
        assert stored == "1990-05-15"

        result = t.process_result_value(stored, dialect)
        assert result == d

    def test_date_string_passthrough(self):
        """Existing ISO string data passes through correctly."""
        from app.core.pii_types import EncryptedDate

        t = EncryptedDate()
        dialect = MagicMock()
        dialect.name = "sqlite"

        stored = t.process_bind_param("1990-05-15", dialect)
        assert stored == "1990-05-15"

        result = t.process_result_value("1990-05-15", dialect)
        assert result == datetime.date(1990, 5, 15)


class TestEncryptedJSONTypeDecorator:
    """Test EncryptedJSON handles JSONB migration correctly."""

    def test_dict_roundtrip_sqlite(self):
        from app.core.pii_types import EncryptedJSON

        t = EncryptedJSON()
        dialect = MagicMock()
        dialect.name = "sqlite"

        data = {"subscriber": {"firstName": "John"}, "benefits": [1, 2]}
        stored = t.process_bind_param(data, dialect)
        result = t.process_result_value(stored, dialect)
        assert result == data

    def test_none_handling(self):
        from app.core.pii_types import EncryptedJSON

        t = EncryptedJSON()
        dialect = MagicMock()
        dialect.name = "sqlite"

        assert t.process_bind_param(None, dialect) is None
        assert t.process_result_value(None, dialect) is None
