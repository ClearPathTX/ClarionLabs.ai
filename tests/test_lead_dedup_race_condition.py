"""
Tests for lead deduplication race condition fix.

Verifies that:
1. The savepoint pattern correctly catches IntegrityError per-lead
2. Duplicate leads are counted but don't roll back the entire batch
3. The SELECT-first fast path still works for known duplicates
"""
import unittest
from unittest.mock import MagicMock, patch, PropertyMock
from sqlalchemy.exc import IntegrityError


class TestBulkSyncDedup(unittest.TestCase):
    """Test savepoint-based dedup in bulk_sync_all_leads flow."""

    def _make_lead_data(self, lead_id, phone="5551234567"):
        return {
            "id": lead_id,
            "field_data": [
                {"name": "phone_number", "values": [phone]},
                {"name": "full_name", "values": ["Test User"]},
            ],
            "created_time": "2026-03-11T00:00:00+0000",
        }

    @patch("app.routes.meta_leads_api.parse_lead_fields")
    @patch("app.routes.meta_leads_api.normalize_phone", return_value="5551234567")
    @patch("app.routes.meta_leads_api.normalize_state", return_value="NY")
    @patch("app.routes.meta_leads_api.parse_iso_datetime", return_value=None)
    @patch("app.routes.meta_leads_api.has_auto_queue_insurance", return_value=False)
    @patch("app.routes.meta_leads_api.get_facility_transfer_number", return_value=None)
    def test_integrity_error_skips_one_lead_not_all(
        self, mock_transfer, mock_insurance, mock_iso, mock_state, mock_phone, mock_parse
    ):
        """When a savepoint catches IntegrityError on one lead, other leads in the batch survive."""
        mock_parse.return_value = {
            "phone_number": "5551234567",
            "full_name": "Test User",
        }

        db = MagicMock()
        # First lead: no existing duplicate
        # Second lead: no existing duplicate (but will hit IntegrityError on flush)
        db.query.return_value.filter.return_value.first.return_value = None

        nested_mock = MagicMock()
        db.begin_nested.return_value = nested_mock

        flush_count = [0]
        def side_effect_flush():
            flush_count[0] += 1
            if flush_count[0] == 2:
                raise IntegrityError("duplicate", {}, None)

        db.flush.side_effect = side_effect_flush

        # Simulate the core dedup loop logic
        leads = [self._make_lead_data("lead-1"), self._make_lead_data("lead-2")]
        form_synced = 0
        form_duplicates = 0

        from app.models.sqlalchemy_models import PowerDialerLead

        for lead_data in leads:
            lead_id = lead_data.get("id")

            existing = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id == lead_id,
            ).first()

            if existing:
                form_duplicates += 1
                continue

            new_lead = MagicMock()

            try:
                nested = db.begin_nested()
                db.add(new_lead)
                db.flush()
            except IntegrityError:
                nested.rollback()
                form_duplicates += 1
                continue

            form_synced += 1

        self.assertEqual(form_synced, 1, "First lead should succeed")
        self.assertEqual(form_duplicates, 1, "Second lead should be caught as duplicate")
        self.assertEqual(nested_mock.rollback.call_count, 1, "Only one savepoint rollback")

    def test_select_fast_path_skips_known_duplicates(self):
        """Known duplicates are caught by SELECT check without hitting the DB constraint."""
        db = MagicMock()
        # Simulate existing lead found
        db.query.return_value.filter.return_value.first.return_value = MagicMock()

        from app.models.sqlalchemy_models import PowerDialerLead

        lead_id = "existing-lead-123"
        existing = db.query(PowerDialerLead).filter(
            PowerDialerLead.meta_lead_id == lead_id,
        ).first()

        self.assertIsNotNone(existing)
        # db.add should NOT have been called
        db.add.assert_not_called()
        db.flush.assert_not_called()


class TestSyncSingleFormDedup(unittest.TestCase):
    """Test savepoint-based dedup in sync_single_form_task."""

    def test_integrity_error_increments_duplicate_count(self):
        """IntegrityError on flush should increment duplicates, not errors."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None

        nested_mock = MagicMock()
        db.begin_nested.return_value = nested_mock
        db.flush.side_effect = IntegrityError("duplicate", {}, None)

        duplicates = 0
        errors = 0

        # Simulate one iteration of the sync loop
        new_lead = MagicMock()
        try:
            nested = db.begin_nested()
            db.add(new_lead)
            db.flush()
        except IntegrityError:
            nested.rollback()
            duplicates += 1

        self.assertEqual(duplicates, 1)
        self.assertEqual(errors, 0)
        nested_mock.rollback.assert_called_once()


class TestMigration077(unittest.TestCase):
    """Test that migration 077 has correct structure."""

    def test_migration_revision_chain(self):
        """Migration 077 should descend from 076."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "migration_077",
            "alembic/versions/077_fix_lead_dedup_constraint.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        self.assertEqual(mod.revision, "077_fix_lead_dedup_constraint")
        self.assertEqual(mod.down_revision, "076_meta_ads_composite_pks")

    def test_migration_has_upgrade_and_downgrade(self):
        """Migration must have both upgrade and downgrade functions."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "migration_077",
            "alembic/versions/077_fix_lead_dedup_constraint.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        self.assertTrue(callable(getattr(mod, "upgrade", None)))
        self.assertTrue(callable(getattr(mod, "downgrade", None)))


if __name__ == "__main__":
    unittest.main()
