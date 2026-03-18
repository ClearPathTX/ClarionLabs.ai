"""
SQLAlchemy TypeDecorators for transparent PII/PHI encryption at rest.

Applied to model columns — auto-encrypts on write, auto-decrypts on read.
Detects SQLite dialect and skips encryption (preserves test infrastructure).

Usage in models:
    from app.core.pii_types import EncryptedString, EncryptedDate, EncryptedJSON

    class BenPatient(Base):
        first_name = Column(EncryptedString, nullable=True)
        date_of_birth = Column(EncryptedDate, nullable=True)
        request_payload = Column(EncryptedJSON, nullable=True)
"""

import datetime
from typing import Optional

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.pii_encryption import (
    encrypt_pii,
    decrypt_pii,
    encrypt_pii_json,
    decrypt_pii_json,
    is_pii_encrypted,
)


class EncryptedString(TypeDecorator):
    """Encrypts/decrypts string values transparently. Stores as Text."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Optional[str], dialect) -> Optional[str]:
        if value is None:
            return None
        if dialect.name == "sqlite":
            return value
        # Guard against double-encryption (e.g., manual encrypt_pii() before assignment)
        str_value = str(value)
        if is_pii_encrypted(str_value):
            return str_value
        return encrypt_pii(str_value)

    def process_result_value(self, value: Optional[str], dialect) -> Optional[str]:
        if value is None:
            return None
        if dialect.name == "sqlite":
            return value
        return decrypt_pii(value)


class EncryptedDate(TypeDecorator):
    """
    Encrypts date values as ISO-format strings. Stores as Text.

    On write: date -> "YYYY-MM-DD" -> encrypt
    On read:  decrypt -> "YYYY-MM-DD" -> date
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect) -> Optional[str]:
        if value is None:
            return None
        if dialect.name == "sqlite":
            # Store as ISO string for SQLite too (column is Text now)
            if isinstance(value, (datetime.date, datetime.datetime)):
                return value.isoformat()
            return str(value)
        # Convert to ISO string then encrypt
        if isinstance(value, (datetime.date, datetime.datetime)):
            iso_str = value.isoformat()
        else:
            iso_str = str(value)
        return encrypt_pii(iso_str)

    def process_result_value(self, value: Optional[str], dialect):
        if value is None:
            return None
        if dialect.name == "sqlite":
            return self._parse_date(value)
        decrypted = decrypt_pii(value)
        return self._parse_date(decrypted)

    @staticmethod
    def _parse_date(value: str):
        """Parse ISO date string back to datetime.date."""
        if not value:
            return None
        try:
            return datetime.date.fromisoformat(value)
        except (ValueError, TypeError):
            # If it's a datetime string, extract date part
            try:
                return datetime.datetime.fromisoformat(value).date()
            except (ValueError, TypeError):
                return value  # Return raw if unparseable


class EncryptedJSON(TypeDecorator):
    """
    Encrypts dict/list values as a single encrypted blob. Stores as Text.

    On write: dict -> JSON string -> encrypt
    On read:  decrypt -> JSON string -> dict
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect) -> Optional[str]:
        if value is None:
            return None
        if dialect.name == "sqlite":
            import json
            return json.dumps(value, default=str)
        return encrypt_pii_json(value)

    def process_result_value(self, value: Optional[str], dialect):
        if value is None:
            return None
        if dialect.name == "sqlite":
            import json
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return decrypt_pii_json(value)
