"""
Tests for dialer admin report endpoints.

Uses mocking since report queries use PostgreSQL-specific functions
(extract, JSONB aggregation) that don't work in SQLite.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date
from unittest.mock import MagicMock, patch, PropertyMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.tenant import TenantContext
from app.routes.auto_dialer.reports import router, require_rep_admin
from app.db.session import get_db
from app.core.tenant import get_tenant_context

# ---------------------------------------------------------------------------
# Test app setup
# ---------------------------------------------------------------------------

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
USER_ID = 1


def mock_admin_user():
    user = MagicMock()
    user.id = USER_ID
    user.role = "rep_admin"
    user.full_name = "Test Admin"
    return user


def mock_tenant():
    tenant = MagicMock(spec=TenantContext)
    tenant.org_id = ORG_ID
    tenant.user = mock_admin_user()
    return tenant


def mock_db_factory():
    return MagicMock()


app = FastAPI()
app.include_router(router, prefix="/auto-dialer")

app.dependency_overrides[require_rep_admin] = mock_admin_user
app.dependency_overrides[get_tenant_context] = mock_tenant
app.dependency_overrides[get_db] = mock_db_factory

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helper to build mock aggregation row
# ---------------------------------------------------------------------------

def make_summary_row(**overrides):
    """Build a mock row returned by the summary aggregation query."""
    defaults = {
        'total_calls': 100,
        'calls_answered': 40,
        'calls_transferred': 30,
        'calls_completed': 25,
        'no_answers': 35,
        'busy_signals': 10,
        'voicemails': 12,
        'screening_detected': 3,
        'failed_calls': 0,
        'total_talk_time': 2400,
        'total_ring_time': 800,
        'total_wait_time': 300,
        'total_session_time': 14400,
        'total_available_time': 10800,
        'total_paused_time': 3600,
        'unique_leads_called': 60,
        'leads_claimed': 15,
        'total_logins': 5,
        'active_reps': 3,
    }
    defaults.update(overrides)
    row = MagicMock()
    for k, v in defaults.items():
        setattr(row, k, v)
    return row


# ---------------------------------------------------------------------------
# Tests: /admin/reports/summary
# ---------------------------------------------------------------------------

class TestReportSummary:

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value=5)
    def test_summary_returns_correct_kpis(self, mock_da):
        mock_row = make_summary_row()

        with patch("app.routes.auto_dialer.reports.Session") as _:
            mock_db = MagicMock()
            mock_db.query.return_value.filter.return_value.first.return_value = mock_row
            app.dependency_overrides[get_db] = lambda: mock_db

            resp = client.get("/auto-dialer/admin/reports/summary?start_date=2026-03-01&end_date=2026-03-31")

            assert resp.status_code == 200
            data = resp.json()
            assert data["total_calls"] == 100
            assert data["truly_connected_calls"] == 35  # 40 answered - 5 dead air
            assert data["dead_air_calls"] == 5
            assert data["active_reps"] == 3
            assert data["days_in_range"] == 31
            assert data["start_date"] == "2026-03-01"
            assert data["end_date"] == "2026-03-31"

        # Restore default mock
        app.dependency_overrides[get_db] = mock_db_factory

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value=0)
    def test_summary_zero_calls(self, mock_da):
        mock_row = make_summary_row(
            total_calls=0, calls_answered=0, calls_transferred=0,
            calls_completed=0, no_answers=0, busy_signals=0,
            voicemails=0, screening_detected=0, failed_calls=0,
            total_talk_time=0, total_ring_time=0, total_wait_time=0,
            total_session_time=0, total_available_time=0, total_paused_time=0,
            unique_leads_called=0, leads_claimed=0, total_logins=0, active_reps=0,
        )

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_row
        app.dependency_overrides[get_db] = lambda: mock_db

        resp = client.get("/auto-dialer/admin/reports/summary?start_date=2026-03-01&end_date=2026-03-01")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_calls"] == 0
        assert data["answer_rate"] == 0.0
        assert data["calls_per_rep_per_day"] == 0.0

        app.dependency_overrides[get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Tests: /admin/reports/daily-trends
# ---------------------------------------------------------------------------

class TestDailyTrends:

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value={date(2026, 3, 1): 2})
    def test_trends_returns_list(self, mock_da):
        mock_row = MagicMock()
        mock_row.stat_date = date(2026, 3, 1)
        mock_row.total_calls = 50
        mock_row.calls_answered = 20
        mock_row.transfers = 15
        mock_row.no_answers = 18
        mock_row.voicemails = 7
        mock_row.screening = 3
        mock_row.busy = 5
        mock_row.total_talk = 1200
        mock_row.active_reps = 2

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [mock_row]
        app.dependency_overrides[get_db] = lambda: mock_db

        resp = client.get("/auto-dialer/admin/reports/daily-trends?start_date=2026-03-01&end_date=2026-03-01")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["date"] == "2026-03-01"
        assert data[0]["connected"] == 18  # 20 answered - 2 dead air
        assert data[0]["dead_air"] == 2

        app.dependency_overrides[get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Tests: /admin/reports/rep-leaderboard
# ---------------------------------------------------------------------------

class TestRepLeaderboard:

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value={1: 3, 2: 1})
    def test_leaderboard_returns_sorted_reps(self, mock_da):
        rep1 = MagicMock()
        rep1.rep_id = 1
        rep1.total_calls = 60
        rep1.calls_answered = 25
        rep1.transfers = 20
        rep1.no_answers = 20
        rep1.voicemails = 8
        rep1.screening = 2
        rep1.busy = 5
        rep1.failed = 0
        rep1.total_talk = 1500
        rep1.total_ring = 500
        rep1.session_time = 7200
        rep1.avail_time = 5400
        rep1.unique_leads = 35
        rep1.leads_claimed = 10
        rep1.days_active = 5

        rep2 = MagicMock()
        rep2.rep_id = 2
        rep2.total_calls = 40
        rep2.calls_answered = 15
        rep2.transfers = 10
        rep2.no_answers = 15
        rep2.voicemails = 4
        rep2.screening = 1
        rep2.busy = 5
        rep2.failed = 0
        rep2.total_talk = 900
        rep2.total_ring = 300
        rep2.session_time = 7200
        rep2.avail_time = 5400
        rep2.unique_leads = 25
        rep2.leads_claimed = 5
        rep2.days_active = 5

        mock_user1 = MagicMock()
        mock_user1.id = 1
        mock_user1.full_name = "Rep Alpha"
        mock_user2 = MagicMock()
        mock_user2.id = 2
        mock_user2.full_name = "Rep Beta"

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = [rep1, rep2]
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_user1, mock_user2]
        app.dependency_overrides[get_db] = lambda: mock_db

        resp = client.get("/auto-dialer/admin/reports/rep-leaderboard?start_date=2026-03-01&end_date=2026-03-31")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        # Sorted by total_calls desc
        assert data[0]["rep_id"] == 1
        assert data[0]["total_calls"] == 60
        assert data[0]["dead_air_calls"] == 3
        assert data[0]["connected_calls"] == 22  # 25 - 3

        app.dependency_overrides[get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Tests: /admin/reports/outcome-distribution
# ---------------------------------------------------------------------------

class TestOutcomeDistribution:

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value=5)
    def test_outcome_distribution(self, mock_da):
        mock_row = MagicMock()
        mock_row.total = 100
        mock_row.answered = 40
        mock_row.transferred = 30
        mock_row.no_answer = 35
        mock_row.busy = 10
        mock_row.voicemail = 12
        mock_row.screening = 3
        mock_row.failed = 0

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_row
        app.dependency_overrides[get_db] = lambda: mock_db

        resp = client.get("/auto-dialer/admin/reports/outcome-distribution?start_date=2026-03-01&end_date=2026-03-31")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_calls"] == 100
        assert data["truly_connected"] == 35  # 40 - 5
        assert data["dead_air"] == 5
        assert len(data["outcomes"]) > 0
        # Verify outcomes with 0 count are excluded
        outcome_names = [o["outcome"] for o in data["outcomes"]]
        assert "Failed" not in outcome_names  # 0 count

        app.dependency_overrides[get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Tests: Dead Air Helper Logic
# ---------------------------------------------------------------------------

class TestDeadAirLogic:

    def test_safe_rate_zero_denominator(self):
        from app.routes.auto_dialer.reports import _safe_rate
        assert _safe_rate(10, 0) == 0.0
        assert _safe_rate(0, 0) == 0.0

    def test_safe_rate_normal(self):
        from app.routes.auto_dialer.reports import _safe_rate
        assert _safe_rate(25, 100) == 25.0
        assert _safe_rate(1, 3) == 33.3

    def test_safe_avg_zero(self):
        from app.routes.auto_dialer.reports import _safe_avg
        assert _safe_avg(0, 0) == 0.0
        assert _safe_avg(100, 0) == 0.0

    def test_safe_avg_normal(self):
        from app.routes.auto_dialer.reports import _safe_avg
        assert _safe_avg(300, 10) == 30.0

    def test_parse_dates_defaults(self):
        from app.routes.auto_dialer.reports import _parse_dates
        d_start, d_end = _parse_dates(None, None)
        assert d_end == date.today()
        assert (d_end - d_start).days == 29

    def test_parse_dates_explicit(self):
        from app.routes.auto_dialer.reports import _parse_dates
        d_start, d_end = _parse_dates("2026-03-01", "2026-03-31")
        assert d_start == date(2026, 3, 1)
        assert d_end == date(2026, 3, 31)


# ---------------------------------------------------------------------------
# Tests: Endpoint defaults (no params)
# ---------------------------------------------------------------------------

class TestDefaultDateRange:

    @patch("app.routes.auto_dialer.reports._count_dead_air", return_value=0)
    def test_summary_defaults_to_30_days(self, mock_da):
        mock_row = make_summary_row()
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_row
        app.dependency_overrides[get_db] = lambda: mock_db

        resp = client.get("/auto-dialer/admin/reports/summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["days_in_range"] == 30

        app.dependency_overrides[get_db] = mock_db_factory
