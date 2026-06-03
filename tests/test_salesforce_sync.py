"""Tests for the Salesforce ↔ Clarion bidirectional sync (migration 226).

Covers:
- salesforce_stage_mapper: per-org mappings, global fallback, unknown
  stages return None, reverse mapping for write-back.
- salesforce_to_crm_sync_tasks: fill-blanks conflict logic, sync context flag,
  status mapping during upsert.
- salesforce_writeback: changed-field detection, CRM→SF field translation.

Pattern follows tests/test_crm_flagler_feedback.py + tests/conftest.py:
SQLite in-memory, mocked SF + Celery dispatch.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.services.salesforce_stage_mapper import (
    map_sf_stage_to_crm_status,
    map_crm_status_to_sf_stage,
    invalidate_cache,
)
from app.workers.salesforce_to_crm_sync_tasks import (
    _apply_fill_blanks,
    is_in_sync_context,
    _sync_context_active,
)


# ---------------------------------------------------------------------------
# Stage mapper
# ---------------------------------------------------------------------------


class TestStageMapper:
    def test_global_default_opportunity(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        assert map_sf_stage_to_crm_status(db, "org-1", "Opportunity", "Pending VOB") == "pending_vob"
        assert map_sf_stage_to_crm_status(db, "org-1", "Opportunity", "Approved for Admission") == "approved_for_admission"
        assert map_sf_stage_to_crm_status(db, "org-1", "Opportunity", "Long Term Follow Up") == "long_term_follow_up"
        invalidate_cache()

    def test_global_default_lead(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        invalidate_cache()
        assert map_sf_stage_to_crm_status(db, "org-2", "Lead", "Open") == "new"
        assert map_sf_stage_to_crm_status(db, "org-2", "Lead", "Working - Contacted") == "needs_assessment"
        invalidate_cache()

    def test_per_org_override_wins_over_global(self):
        """A custom per-org mapping should take precedence over the global
        default. Tests the priority chain inside the mapper."""
        invalidate_cache()
        db = MagicMock()
        mock_row = MagicMock(sf_stage_name="Pending VOB", crm_status="custom_vob_status")
        db.query.return_value.filter.return_value.all.return_value = [mock_row]
        assert map_sf_stage_to_crm_status(db, "org-custom", "Opportunity", "Pending VOB") == "custom_vob_status"
        invalidate_cache()

    def test_unknown_stage_returns_none(self):
        invalidate_cache()
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        # Caller (sync) is expected to handle None by logging + skipping
        # the status update for that row.
        assert map_sf_stage_to_crm_status(db, "org-3", "Opportunity", "NonexistentStage") is None
        assert map_sf_stage_to_crm_status(db, "org-3", "Opportunity", None) is None

    def test_reverse_mapping_for_writeback(self):
        assert map_crm_status_to_sf_stage("pending_vob", "Opportunity") == "Pending VOB"
        assert map_crm_status_to_sf_stage("approved_for_admission", "Opportunity") == "Approved for Admission"
        assert map_crm_status_to_sf_stage("admitted", "Opportunity") == "Admitted"
        # Lead-side mapping is different.
        assert map_crm_status_to_sf_stage("new", "Lead") == "Open - Not Contacted"
        # Unknown reverse → None (writeback skips this field).
        assert map_crm_status_to_sf_stage("totally_made_up_status", "Opportunity") is None
        assert map_crm_status_to_sf_stage(None, "Opportunity") is None


# ---------------------------------------------------------------------------
# Fill-blanks conflict logic
# ---------------------------------------------------------------------------


class _StubRow:
    """Stand-in for a CRMEnhancement instance for unit-level testing of
    _apply_fill_blanks without needing a real DB session."""

    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


class TestFillBlanksConflict:
    def test_sync_owns_row_overwrites_everything(self):
        """When last_modified_by_sync=True, the next sync may overwrite
        all fields — there are no user edits to preserve."""
        row = _StubRow(
            status="pending_vob",
            patient_name="Stale Name",
            facility_name=None,
            last_modified_by_sync=True,
        )
        sync_now = datetime.now(timezone.utc)
        changed = _apply_fill_blanks(
            target_row=row,
            updates={"patient_name": "Fresh Name", "facility_name": "Flagler"},
            new_status="approved_for_admission",
            sf_stage_name="Approved for Admission",
            sf_object_type="Opportunity",
            salesforce_id="006abc",
            sync_now=sync_now,
        )
        assert row.patient_name == "Fresh Name"
        assert row.facility_name == "Flagler"
        assert row.status == "approved_for_admission"
        assert set(changed) >= {"patient_name", "facility_name", "status"}
        assert row.last_modified_by_sync is True
        assert row.salesforce_last_sync_at == sync_now
        assert row.salesforce_last_synced_stage == "Approved for Admission"

    def test_user_edits_stick_only_blanks_filled(self):
        """When last_modified_by_sync=False (user has edited), the sync
        may only fill fields that are currently NULL/empty. Touched
        fields are left alone."""
        row = _StubRow(
            status="approved_for_admission",     # rep moved them forward
            patient_name="Rep Edited Name",       # rep corrected
            facility_name=None,                    # never set — SF can fill
            program=None,
            last_modified_by_sync=False,
        )
        sync_now = datetime.now(timezone.utc)
        _apply_fill_blanks(
            target_row=row,
            updates={
                "patient_name": "SF Said This",   # blocked — user edited
                "facility_name": "Flagler",         # filled — blank
                "program": "Flagler",
            },
            new_status="pending_vob",  # blocked — user has status set
            sf_stage_name="Pending VOB",
            sf_object_type="Opportunity",
            salesforce_id="006xyz",
            sync_now=sync_now,
        )
        # User edits preserved:
        assert row.patient_name == "Rep Edited Name"
        assert row.status == "approved_for_admission"
        # Blanks filled by SF:
        assert row.facility_name == "Flagler"
        assert row.program == "Flagler"
        # Drift trackers always updated:
        assert row.salesforce_last_sync_at == sync_now
        assert row.salesforce_last_synced_stage == "Pending VOB"
        # The sync touched the row, so the flag flips back to True until
        # the next user edit.
        assert row.last_modified_by_sync is True

    def test_empty_string_treated_as_blank(self):
        """Empty string should be considered blank — SF can fill it."""
        row = _StubRow(
            patient_name="",
            status=None,
            last_modified_by_sync=False,
        )
        sync_now = datetime.now(timezone.utc)
        _apply_fill_blanks(
            target_row=row,
            updates={"patient_name": "Major Jackson III"},
            new_status="pending_vob",
            sf_stage_name="Pending VOB",
            sf_object_type="Opportunity",
            salesforce_id="006Vm000008hbEEIAY",
            sync_now=sync_now,
        )
        assert row.patient_name == "Major Jackson III"
        assert row.status == "pending_vob"


# ---------------------------------------------------------------------------
# Sync context flag
# ---------------------------------------------------------------------------


class TestSyncContextFlag:
    def test_default_is_not_in_sync(self):
        assert is_in_sync_context() is False

    def test_context_manager_toggles_flag(self):
        assert is_in_sync_context() is False
        with _sync_context_active():
            assert is_in_sync_context() is True
        assert is_in_sync_context() is False

    def test_nested_contexts_restore_prior_state(self):
        with _sync_context_active():
            assert is_in_sync_context() is True
            with _sync_context_active():
                assert is_in_sync_context() is True
            assert is_in_sync_context() is True
        assert is_in_sync_context() is False


# ---------------------------------------------------------------------------
# Writeback field translation
# ---------------------------------------------------------------------------


class TestWritebackFieldTranslation:
    def test_status_maps_to_stage_name_on_opportunity(self):
        from app.services.salesforce_writeback import _build_sf_field_updates

        out = _build_sf_field_updates(
            sf_object_type="Opportunity",
            changed_fields={"status": "approved_for_admission"},
        )
        assert out == {"StageName": "Approved for Admission"}

    def test_status_maps_to_status_on_lead(self):
        from app.services.salesforce_writeback import _build_sf_field_updates

        out = _build_sf_field_updates(
            sf_object_type="Lead",
            changed_fields={"status": "new"},
        )
        assert out == {"Status": "Open - Not Contacted"}

    def test_unknown_reverse_status_is_dropped(self):
        from app.services.salesforce_writeback import _build_sf_field_updates

        out = _build_sf_field_updates(
            sf_object_type="Opportunity",
            changed_fields={"status": "something_we_dont_know"},
        )
        assert "StageName" not in out
