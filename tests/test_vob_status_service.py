"""Tests for app/services/vob_status_service.py and CRM phone hash strictness.

Covers the two data-integrity fixes:

  #2 — VOB auto-sync: derive_vob_status_from_eligibility maps a completed
       BenEligibilityCheck to the canonical VOB record status, instead of
       hardcoding 'sent' forever. sync_lead_from_vob_status writes the same
       canonical vocabulary to lead.vob_status from every code path.

  #4 — CRM dedup phone hash strictness: compute_crm_phone_hash returns the
       same hash regardless of input formatting for any valid 10-digit US
       number, and None for partial / invalid input. This is the cross-
       source invariant — CTM, manual, import, intake, contacts, prospects
       must agree on what 'same phone' means for dedup.
"""

import os
import datetime
import unittest
from unittest.mock import MagicMock

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pii-encryption-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault(
    "PII_HASH_KEY",
    "cc1e38bfed6b0686190da6307a77c4c90cb12b2782e4949c7b306bb8e4c3211f",
)

from app.services.vob_status_service import (
    derive_vob_status_from_eligibility,
    sync_lead_from_vob_status,
    VOB_STATUS_IN_PROGRESS,
    VOB_STATUS_PENDING_APPROVAL,
    VOB_STATUS_DENIED,
    VOB_STATUS_APPROVED,
    VOB_STATUS_APPROVED_WITH_FUNDS,
    VOB_STATUS_SENT,
)
from app.core.pii_encryption import compute_crm_phone_hash, compute_pii_hash


def _check(status="success", is_active=None, coverage_status=None):
    """Build a stand-in BenEligibilityCheck for the derivation function."""
    m = MagicMock()
    m.status = status
    m.is_active = is_active
    m.coverage_status = coverage_status
    return m


# ---------------------------------------------------------------------------
# #2 — VOB derivation
# ---------------------------------------------------------------------------


class TestDeriveVobStatusFromEligibility(unittest.TestCase):
    """Policy (2026-05-19, see vob_status_service.derive_vob_status_from_eligibility):
    successful Stedi checks land at 'sent' so the biller works the queue
    end-to-end — the biller, not Stedi, decides when a VOB moves to
    pending_approval or denied. Only two paths short-circuit:

      * is_active=False (or coverage_status='inactive') → denied
      * Stedi error/timeout/None → in_progress (biller does manual lookup)
    """

    def test_active_coverage_lands_at_sent(self):
        # Stedi says Active, but biller still owns the queue movement.
        status, verified = derive_vob_status_from_eligibility(
            _check(status="success", is_active=True, coverage_status="Active")
        )
        self.assertEqual(status, VOB_STATUS_SENT)
        self.assertIsNone(verified)  # only manual approval flips vob_verified True

    def test_inactive_coverage_denied(self):
        status, verified = derive_vob_status_from_eligibility(
            _check(status="success", is_active=False, coverage_status="Inactive")
        )
        self.assertEqual(status, VOB_STATUS_DENIED)
        self.assertEqual(verified, False)

    def test_inactive_via_coverage_status_only(self):
        # Defensive — Stedi sometimes returns coverage_status='Inactive' with
        # is_active null. We should still deny rather than parking at sent.
        status, verified = derive_vob_status_from_eligibility(
            _check(status="success", is_active=None, coverage_status="Inactive")
        )
        self.assertEqual(status, VOB_STATUS_DENIED)
        self.assertEqual(verified, False)

    def test_mixed_coverage_lands_at_sent(self):
        status, verified = derive_vob_status_from_eligibility(
            _check(status="success", is_active=None, coverage_status="Mixed")
        )
        self.assertEqual(status, VOB_STATUS_SENT)
        self.assertIsNone(verified)

    def test_unknown_coverage_lands_at_sent(self):
        status, _ = derive_vob_status_from_eligibility(
            _check(status="success", is_active=None, coverage_status="Unknown")
        )
        self.assertEqual(status, VOB_STATUS_SENT)

    def test_stedi_error_goes_to_biller(self):
        # Stedi failed — biller must do manual lookup. Don't sit at 'sent'.
        status, verified = derive_vob_status_from_eligibility(
            _check(status="error", is_active=None, coverage_status=None)
        )
        self.assertEqual(status, VOB_STATUS_IN_PROGRESS)
        self.assertEqual(verified, False)

    def test_stedi_timeout_goes_to_biller(self):
        status, _ = derive_vob_status_from_eligibility(
            _check(status="timeout", is_active=None, coverage_status=None)
        )
        self.assertEqual(status, VOB_STATUS_IN_PROGRESS)

    def test_null_check_safe(self):
        # No eligibility record at all — default is 'sent' (nothing to lookup,
        # biller proceeds manually but the VOB isn't flagged as a failed check).
        status, _ = derive_vob_status_from_eligibility(None)
        self.assertEqual(status, VOB_STATUS_SENT)

    def test_case_insensitive_coverage_status(self):
        # The migration's SQL uses LOWER(TRIM(...)) — Python should match.
        status, _ = derive_vob_status_from_eligibility(
            _check(status="success", is_active=None, coverage_status="  INACTIVE  ")
        )
        self.assertEqual(status, VOB_STATUS_DENIED)


# ---------------------------------------------------------------------------
# #2 — sync_lead_from_vob_status
# ---------------------------------------------------------------------------


class TestSyncLeadFromVobStatus(unittest.TestCase):
    def _lead(self):
        lead = MagicMock()
        lead.id = 42
        lead.vob_status = None
        lead.vob_verified = None
        lead.vob_checked_at = None
        return lead

    def test_writes_canonical_vocabulary(self):
        # Bug being prevented: vob.py used to write coverage_status ('Active',
        # 'Inactive') here, while vob_records.py wrote canonical ('approved',
        # 'denied'). Same column, two vocabularies. Now both use canonical.
        lead = self._lead()
        sync_lead_from_vob_status(lead, VOB_STATUS_PENDING_APPROVAL)
        self.assertEqual(lead.vob_status, "pending_approval")

    def test_approved_flips_vob_verified_true(self):
        lead = self._lead()
        sync_lead_from_vob_status(lead, VOB_STATUS_APPROVED)
        self.assertTrue(lead.vob_verified)

    def test_approved_with_funds_flips_vob_verified_true(self):
        lead = self._lead()
        sync_lead_from_vob_status(lead, VOB_STATUS_APPROVED_WITH_FUNDS)
        self.assertTrue(lead.vob_verified)

    def test_denied_flips_vob_verified_false(self):
        lead = self._lead()
        lead.vob_verified = True  # was previously approved, now denied on re-check
        sync_lead_from_vob_status(lead, VOB_STATUS_DENIED)
        self.assertFalse(lead.vob_verified)

    def test_in_progress_leaves_vob_verified_alone(self):
        lead = self._lead()
        lead.vob_verified = True  # don't lose a prior approval just because biller is investigating
        sync_lead_from_vob_status(lead, VOB_STATUS_IN_PROGRESS)
        self.assertTrue(lead.vob_verified)

    def test_set_checked_at_only_when_requested(self):
        lead = self._lead()
        sync_lead_from_vob_status(lead, VOB_STATUS_IN_PROGRESS)
        self.assertIsNone(lead.vob_checked_at)  # manual PATCH doesn't bump it

        sync_lead_from_vob_status(lead, VOB_STATUS_IN_PROGRESS, set_checked_at=True)
        self.assertIsInstance(lead.vob_checked_at, datetime.datetime)  # auto-create path bumps it

    def test_refuses_to_write_non_canonical_status(self):
        # Guard rail: if a caller somehow passes 'Active' (coverage_status
        # vocabulary), we no-op rather than re-introducing the dual-vocab bug.
        lead = self._lead()
        lead.vob_status = "approved"
        sync_lead_from_vob_status(lead, "Active")
        self.assertEqual(lead.vob_status, "approved")  # unchanged

    def test_null_lead_safe(self):
        sync_lead_from_vob_status(None, VOB_STATUS_APPROVED)  # no exception


# ---------------------------------------------------------------------------
# #4 — CRM phone hash invariant
# ---------------------------------------------------------------------------


class TestCrmPhoneHashStrictness(unittest.TestCase):
    """Every CRM dedup site must produce the same hash for the same logical phone."""

    # Same number, every format CTM / Meta / CSV / manual could plausibly emit.
    VALID_FORMATS = [
        "+1 (444) 555-1234",
        "+14445551234",
        "4445551234",
        "14445551234",
        "(444) 555-1234",
        "444-555-1234",
        "444.555.1234",
        "  444 555 1234  ",
    ]

    def test_all_valid_formats_produce_same_hash(self):
        hashes = {compute_crm_phone_hash(p) for p in self.VALID_FORMATS}
        self.assertEqual(len(hashes), 1, f"Divergent hashes across formats: {hashes}")
        only = hashes.pop()
        self.assertIsNotNone(only)
        self.assertEqual(len(only), 64)  # SHA-256 hex

    def test_partial_phone_returns_none(self):
        # The strict guard — partial phones must not produce a hash that
        # could false-positive against a full number's hash.
        for partial in ("555-1234", "4445551", "12345", "", None, "   ", "+1"):
            self.assertIsNone(compute_crm_phone_hash(partial), f"Expected None for {partial!r}")

    def test_too_many_digits_returns_none(self):
        # 12 digits is neither a valid US number nor an "11 digits, drops leading 1" case.
        self.assertIsNone(compute_crm_phone_hash("123456789012"))

    def test_country_code_2_returns_none(self):
        # "+24445551234" (11 digits not starting with 1) — not US; reject.
        self.assertIsNone(compute_crm_phone_hash("+24445551234"))

    def test_matches_compute_pii_hash_for_canonical_10_digit(self):
        # Lead writes via compute_crm_phone_hash; some legacy/dialer/messenger
        # paths still call compute_pii_hash directly. For a clean 10-digit
        # input, both must produce the same hash so a CRM lead can match a
        # dialer-side hash where the original input was already normalized.
        self.assertEqual(
            compute_crm_phone_hash("(444) 555-1234"),
            compute_pii_hash("4445551234", "phone"),
        )


if __name__ == "__main__":
    unittest.main()
