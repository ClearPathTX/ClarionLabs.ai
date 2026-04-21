"""
Tests for app.services.dialer_analytics_service.

Uses mocked SQLAlchemy sessions because the service uses PostgreSQL-specific
functions (extract, JSONB) that don't run under SQLite.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date
from unittest.mock import MagicMock

from app.services import dialer_analytics_service as das


ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


def _row(**fields):
    r = MagicMock()
    for k, v in fields.items():
        setattr(r, k, v)
    return r


# ---------------------------------------------------------------------------
# _safe_rate — pure math helper
# ---------------------------------------------------------------------------

class TestSafeRate:
    def test_zero_denominator_returns_zero(self):
        assert das._safe_rate(5, 0) == 0.0

    def test_none_denominator_returns_zero(self):
        assert das._safe_rate(5, None) == 0.0

    def test_returns_percentage_rounded_to_one_decimal(self):
        assert das._safe_rate(1, 3) == 33.3
        assert das._safe_rate(2, 3) == 66.7

    def test_full_match(self):
        assert das._safe_rate(10, 10) == 100.0


# ---------------------------------------------------------------------------
# get_summary — output contract + rate math
# ---------------------------------------------------------------------------

class TestGetSummary:
    def _mock_db(self, summary_row, session_row, claim_count):
        """Build a mock db that returns these three queries in sequence."""
        db = MagicMock()
        # Each db.query(...).filter(...).first() or .scalar() call consumes one.
        # The service makes them in order: summary_row, session_row, then scalar claims.
        first_results = [summary_row, session_row]
        scalar_results = [claim_count]

        def make_chain():
            chain = MagicMock()
            chain.filter.return_value = chain

            def _first():
                return first_results.pop(0) if first_results else None

            def _scalar():
                return scalar_results.pop(0) if scalar_results else 0

            chain.first.side_effect = _first
            chain.scalar.side_effect = _scalar
            return chain

        db.query.side_effect = lambda *args, **kwargs: make_chain()
        return db

    def test_empty_dataset_yields_zero_rates_and_defaults(self):
        empty = _row(
            total_calls=0, calls_answered=0, calls_transferred=0,
            calls_completed=0, truly_connected=0, dead_air=0,
            no_answers=0, busy_signals=0, voicemails=0,
            screening_detected=0, failed_calls=0, outcome_null=0,
            total_talk_time=0, total_ring_time=0, total_wait_time=0,
            avg_talk=None, avg_ring=None, avg_wait=None,
            active_reps=0, unique_leads=0, active_days=0,
        )
        session = _row(session_time=0, avail_time=0, paused_time=0, logins=0)
        db = self._mock_db(empty, session, 0)

        result = das.get_summary(db, ORG_ID, date(2026, 3, 1), date(2026, 3, 31))

        assert result["total_calls"] == 0
        assert result["answer_rate"] == 0.0
        assert result["transfer_rate"] == 0.0
        assert result["utilization_rate"] == 0.0
        assert result["calls_per_rep_per_day"] == 0.0
        assert result["days_in_range"] == 31
        assert result["start_date"] == "2026-03-01"
        assert result["end_date"] == "2026-03-31"

    def test_rates_computed_correctly(self):
        row = _row(
            total_calls=100, calls_answered=40, calls_transferred=30,
            calls_completed=25, truly_connected=35, dead_air=5,
            no_answers=35, busy_signals=10, voicemails=12,
            screening_detected=3, failed_calls=0, outcome_null=0,
            total_talk_time=2400, total_ring_time=800, total_wait_time=300,
            avg_talk=60.0, avg_ring=8.0, avg_wait=3.0,
            active_reps=4, unique_leads=60, active_days=5,
        )
        session = _row(session_time=14400, avail_time=10800, paused_time=3600, logins=5)
        db = self._mock_db(row, session, 15)

        result = das.get_summary(db, ORG_ID, date(2026, 3, 1), date(2026, 3, 10))

        assert result["total_calls"] == 100
        assert result["answer_rate"] == 40.0                  # 40/100
        assert result["true_connection_rate"] == 35.0         # 35/100
        assert result["transfer_rate"] == 75.0                # 30/40
        assert result["completion_rate"] == round(25/30*100, 1)  # 25/30
        assert result["utilization_rate"] == 75.0             # 10800/14400
        assert result["leads_claimed_rate"] == 25.0           # 15/60
        assert result["leads_claimed"] == 15
        assert result["unique_leads_called"] == 60
        # 100 calls / (4 reps * 10 days) = 2.5
        assert result["calls_per_rep_per_day"] == 2.5


# ---------------------------------------------------------------------------
# get_rep_leaderboard — sorting + name fallback
# ---------------------------------------------------------------------------

class TestRepLeaderboard:
    def test_empty_rep_ids_filter_short_circuits(self):
        db = MagicMock()
        result = das.get_rep_leaderboard(
            db, ORG_ID, date(2026, 3, 1), date(2026, 3, 10), rep_ids=[]
        )
        assert result == []
        db.query.assert_not_called()

    def test_sorts_descending_by_total_calls_and_falls_back_on_missing_name(self):
        rep1 = _row(
            rep_id=1, total_calls=50, answered=20, connected=18, dead_air=2,
            transfers=15, no_answers=20, voicemails=5, screening=0, busy=3,
            failed=2, avg_talk=45.0, avg_ring=6.0, unique_leads=30, days_active=5,
        )
        rep2 = _row(
            rep_id=2, total_calls=120, answered=60, connected=55, dead_air=5,
            transfers=40, no_answers=40, voicemails=10, screening=1, busy=5,
            failed=4, avg_talk=50.0, avg_ring=7.0, unique_leads=70, days_active=6,
        )

        db = MagicMock()

        call_chains = [
            # 1) main leaderboard query
            ("all", [rep1, rep2]),
            # 2) user name lookup — only rep1 present; rep2 falls back
            ("all", [_row(id=1, full_name="Alice Example")]),
            # 3) claim rows
            ("all", []),
            # 4) session rows
            ("all", []),
        ]

        def _make_chain():
            method, payload = call_chains.pop(0)
            chain = MagicMock()
            chain.filter.return_value = chain
            chain.group_by.return_value = chain
            chain.join.return_value = chain
            setattr(chain, method, MagicMock(return_value=payload))
            return chain

        db.query.side_effect = lambda *a, **kw: _make_chain()

        result = das.get_rep_leaderboard(
            db, ORG_ID, date(2026, 3, 1), date(2026, 3, 10)
        )

        assert len(result) == 2
        # Sorted descending by total_calls
        assert result[0]["rep_id"] == 2
        assert result[0]["total_calls"] == 120
        assert result[1]["rep_id"] == 1
        # Name present for rep1, fallback for rep2
        assert result[1]["rep_name"] == "Alice Example"
        assert result[0]["rep_name"] == "Rep #2"
        # Rates computed per rep
        assert result[0]["answer_rate"] == 50.0       # 60/120
        assert result[0]["transfer_rate"] == round(40/60*100, 1)


# ---------------------------------------------------------------------------
# resolve_rep_ids_by_name — input sanitization
# ---------------------------------------------------------------------------

class TestResolveRepIdsByName:
    def test_empty_query_returns_empty_without_db_hit(self):
        db = MagicMock()
        assert das.resolve_rep_ids_by_name(db, ORG_ID, "") == []
        assert das.resolve_rep_ids_by_name(db, ORG_ID, "   ") == []
        db.query.assert_not_called()

    def test_matches_are_mapped_to_rep_ids(self):
        db = MagicMock()
        chain = MagicMock()
        chain.join.return_value = chain
        chain.filter.return_value = chain
        chain.all.return_value = [
            _row(id=7, full_name="Jane Doe"),
            _row(id=9, full_name="Jane Smith"),
        ]
        db.query.return_value = chain

        result = das.resolve_rep_ids_by_name(db, ORG_ID, "jane")

        assert result == [
            {"rep_id": 7, "rep_name": "Jane Doe"},
            {"rep_id": 9, "rep_name": "Jane Smith"},
        ]

    def test_fallback_name_when_full_name_missing(self):
        db = MagicMock()
        chain = MagicMock()
        chain.join.return_value = chain
        chain.filter.return_value = chain
        chain.all.return_value = [_row(id=42, full_name=None)]
        db.query.return_value = chain

        result = das.resolve_rep_ids_by_name(db, ORG_ID, "x")
        assert result == [{"rep_id": 42, "rep_name": "Rep #42"}]
