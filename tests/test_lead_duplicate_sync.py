"""
Tests for cross-facility lead duplicate sync.

When a lead is marked do_not_call, contacted, claimed, or invalid,
all other leads with the same phone number should be synced to that status.
"""

import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime
from unittest.mock import MagicMock, patch, PropertyMock

from app.services.lead_duplicate_sync import (
    sync_lead_status_to_duplicates,
    TERMINAL_STATUSES,
)


def _make_mock_lead(id, phone, facility, status="new"):
    lead = MagicMock()
    lead.id = id
    lead.phone_number = phone
    lead.facility_name = facility
    lead.dialer_status = status
    lead.blocked_at = None
    lead.blocked_reason = None
    lead.is_duplicate = False
    lead.duplicate_of_id = None
    lead.updated_at = None
    return lead


class TestSyncLeadStatusToDuplicates:

    def _setup_db_mock(self, duplicate_leads):
        """Create a mock DB session that returns the given duplicates."""
        db = MagicMock()
        query = MagicMock()
        db.query.return_value = query
        query.filter.return_value = query
        query.all.return_value = duplicate_leads
        return db

    def test_dnc_propagates_to_all_duplicates(self):
        dup1 = _make_mock_lead(2, "5551234567", "Facility B")
        dup2 = _make_mock_lead(3, "5551234567", "Facility C")
        db = self._setup_db_mock([dup1, dup2])

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="do_not_call", reason="blocked",
        )

        assert count == 2
        assert dup1.dialer_status == "do_not_call"
        assert dup2.dialer_status == "do_not_call"
        assert dup1.is_duplicate is True
        assert dup1.duplicate_of_id == 1
        assert dup2.duplicate_of_id == 1
        assert "cross_facility_sync:blocked" in dup1.blocked_reason

    def test_does_not_affect_different_phone(self):
        db = self._setup_db_mock([])  # no duplicates found

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="do_not_call",
        )

        assert count == 0

    def test_non_terminal_status_does_not_propagate(self):
        db = MagicMock()

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="scheduled",
        )

        assert count == 0
        # Should not even query the DB
        db.query.assert_not_called()

    def test_claimed_propagates(self):
        dup = _make_mock_lead(2, "5551234567", "Facility B")
        db = self._setup_db_mock([dup])

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="claimed", reason="claimed",
            source_facility="Facility A",
        )

        assert count == 1
        assert dup.dialer_status == "claimed"
        assert "cross_facility_sync:claimed" in dup.blocked_reason

    def test_invalid_propagates(self):
        dup1 = _make_mock_lead(2, "5551234567", "Facility B")
        dup2 = _make_mock_lead(3, "5551234567", "Facility C")
        db = self._setup_db_mock([dup1, dup2])

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="invalid", reason="invalid_number",
        )

        assert count == 2
        assert dup1.dialer_status == "invalid"
        assert dup2.dialer_status == "invalid"

    def test_empty_phone_returns_zero(self):
        db = MagicMock()

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="",
            new_status="do_not_call",
        )

        assert count == 0
        db.query.assert_not_called()

    def test_contacted_propagates(self):
        dup = _make_mock_lead(2, "5551234567", "Facility B")
        db = self._setup_db_mock([dup])

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="contacted", reason="contacted",
        )

        assert count == 1
        assert dup.dialer_status == "contacted"
        assert dup.blocked_at is not None

    def test_sets_blocked_at_timestamp(self):
        dup = _make_mock_lead(2, "5551234567", "Facility B")
        db = self._setup_db_mock([dup])

        sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="do_not_call", reason="manual_block",
        )

        assert dup.blocked_at is not None
        assert isinstance(dup.blocked_at, datetime)
        assert dup.updated_at is not None

    def test_all_terminal_statuses_propagate(self):
        for status in TERMINAL_STATUSES:
            dup = _make_mock_lead(2, "5551234567", "Facility B")
            db = self._setup_db_mock([dup])

            count = sync_lead_status_to_duplicates(
                db, lead_id=1, phone_number="5551234567",
                new_status=status,
            )

            assert count == 1, f"Status '{status}' should propagate"
            assert dup.dialer_status == status

    def test_non_terminal_statuses_do_not_propagate(self):
        for status in ['new', 'queued', 'calling', 'connected', 'scheduled', 'retry']:
            db = MagicMock()

            count = sync_lead_status_to_duplicates(
                db, lead_id=1, phone_number="5551234567",
                new_status=status,
            )

            assert count == 0, f"Status '{status}' should NOT propagate"

    def test_db_exception_returns_zero(self):
        db = MagicMock()
        db.query.side_effect = Exception("DB connection lost")

        count = sync_lead_status_to_duplicates(
            db, lead_id=1, phone_number="5551234567",
            new_status="do_not_call",
        )

        assert count == 0
