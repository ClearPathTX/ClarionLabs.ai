"""
Regression tests for three dialer bugs found in the 2026-06 prod log audit.

1. FacilityLeadSummary schema/endpoint mismatch — the admin "unassigned leads"
   endpoint built FacilityLeadSummary(facility_name=..., unassigned_count=...)
   but the schema declared total_leads/unassigned_leads/assigned_leads, so every
   response raised "3 validation errors for FacilityLeadSummary".

2. rep_analytics_service imported the generic sqlalchemy.insert (no
   .on_conflict_do_update), so daily-stats UPSERT raised
   "'Insert' object has no attribute 'on_conflict_do_update'" on every
   completed call and stats were silently rolled back.

3. _place_call classified Twilio's "Account not allowed to call <num>" 400 as a
   transient error, so a permanently-uncallable number was redialed indefinitely
   (one number was retried 709x over 2 days).

These are lightweight unit tests — no real DB / Twilio.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")


# ---------------------------------------------------------------------------
# Bug 1 — FacilityLeadSummary matches what the endpoints actually build
# ---------------------------------------------------------------------------

class TestFacilityLeadSummarySchema:
    def test_builds_from_facility_name_and_unassigned_count(self):
        from app.models.auto_dialer_schemas import FacilityLeadSummary

        # This is exactly what admin.py constructs. Pre-fix it raised
        # 3 validation errors (missing total_leads/unassigned_leads/assigned_leads).
        summary = FacilityLeadSummary(facility_name="Sunrise Detox", unassigned_count=12)

        assert summary.facility_name == "Sunrise Detox"
        assert summary.unassigned_count == 12

    def test_does_not_require_legacy_count_fields(self):
        from app.models.auto_dialer_schemas import FacilityLeadSummary

        fields = set(FacilityLeadSummary.model_fields)
        assert fields == {"facility_name", "unassigned_count"}


# ---------------------------------------------------------------------------
# Bug 2 — rep_analytics_service uses the PG insert (has on_conflict_do_update)
# ---------------------------------------------------------------------------

class TestRepAnalyticsInsertDialect:
    def test_insert_is_postgresql_dialect(self):
        from app.services import rep_analytics_service as svc

        # The module-level `insert` must be the postgresql dialect one,
        # whose Insert construct exposes on_conflict_do_update.
        stmt = svc.insert.__module__
        assert "postgresql" in stmt, f"expected PG insert, got module {stmt}"

    def test_pg_insert_construct_has_on_conflict_do_update(self):
        from app.services.rep_analytics_service import insert
        from app.models.sqlalchemy_models import RepDailyStatsDB

        construct = insert(RepDailyStatsDB).values(rep_id=1, stat_date=None)
        # Pre-fix this attribute did not exist on the generic Insert.
        assert hasattr(construct, "on_conflict_do_update")


# ---------------------------------------------------------------------------
# Bug 3 — "not allowed to call" is classified as a permanent (invalid) failure
# ---------------------------------------------------------------------------

class TestPlaceCallPermanentFailureClassification:
    INVALID_PHRASES = [
        'not valid', 'invalid', 'is not a valid phone',
        'unallocated number', 'not a mobile number',
        'not authorized to call', 'geo-permissions',
        'not allowed to call', 'account not allowed',
    ]

    def _is_invalid(self, message: str) -> bool:
        s = message.lower()
        return any(p in s for p in self.INVALID_PHRASES)

    def test_twilio_account_not_allowed_is_permanent(self):
        msg = "HTTP 400 error: Unable to create record: Account not allowed to call +13135551212"
        assert self._is_invalid(msg) is True

    def test_transient_error_is_not_classified_invalid(self):
        msg = "HTTP 500 error: Internal Server Error"
        assert self._is_invalid(msg) is False

    def test_source_keeps_permanent_phrases_in_sync(self):
        """Guard against the phrase list drifting away from the source guard."""
        import inspect
        from app.services.auto_dialer_service import AutoDialerService

        src = inspect.getsource(AutoDialerService._place_call)
        assert "not allowed to call" in src
        assert "account not allowed" in src
