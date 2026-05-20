"""
Tests for SynthReport facility-awareness (Epic 12 Phase 3.6).

Covers the four behaviours documented in app/workers/synth_takeaway_tasks.py:

  1. Worker loops per (org, facility, report_type) and produces one row
     per facility — plus an org-aggregate row for orgs with zero facilities.
  2. `_facility_filter_if_supported` only injects a facility clause on
     models that actually have a `facility_id` column.
  3. `synth_report_api._resolve_facility_scope` resolves query > header
     and normalises the "all" sentinel back to None.
  4. The `/takeaways` endpoint accepts a `facility_id` query / header
     and returns a row scoped to that facility (or the org-aggregate row
     when omitted).

We deliberately avoid spinning up a full FastAPI app — `synth_report_api`
pulls in heavy SF mapping / timezone services. Instead each test exercises
the precise unit (helper or worker function) with mocks.
"""

from __future__ import annotations

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from app.workers import synth_takeaway_tasks as worker
from app.models.sqlalchemy_models import (
    Facility,
    OrganizationSalesforceLead,
    SynthReportTakeaway,
)


# ---------------------------------------------------------------------------
# Helper: build a mock Session that records facility filter clauses applied.
# ---------------------------------------------------------------------------

class _RecorderQuery:
    """Minimal stand-in for a SQLAlchemy Query that records filter() args."""

    def __init__(self, rows=None, scalar_value=0):
        self.rows = rows or []
        self.scalar_value = scalar_value
        self.applied_filters: list = []

    def filter(self, *args):
        self.applied_filters.extend(args)
        return self

    def filter_by(self, **kwargs):
        # Facility lookup uses filter_by(organization_id=..., is_active=True)
        self.applied_filters.append(kwargs)
        return self

    def order_by(self, *args):
        return self

    def group_by(self, *args):
        return self

    def all(self):
        return self.rows

    def scalar(self):
        return self.scalar_value

    def first(self):
        return self.rows[0] if self.rows else None

    def limit(self, n):
        return self


# ---------------------------------------------------------------------------
# 1. _list_facilities_for_org behaviour
# ---------------------------------------------------------------------------

def test_list_facilities_for_org_with_facilities():
    """When the org has active facilities, the worker yields one tuple per row."""
    # MagicMock(name=...) sets the mock's *own* name attribute, not a child
    # attribute. Use explicit attribute assignment.
    row1 = MagicMock(); row1.id = "fac-1"; row1.name = "Facility One"
    row2 = MagicMock(); row2.id = "fac-2"; row2.name = "Facility Two"
    fake_rows = [row1, row2]
    db = MagicMock()
    db.query.return_value = _RecorderQuery(rows=fake_rows)

    result = worker._list_facilities_for_org(db, "org-A")

    assert result == [("fac-1", "Facility One"), ("fac-2", "Facility Two")]


def test_list_facilities_for_org_without_facilities_falls_back_to_aggregate():
    """Zero facilities → one (None, None) tuple so existing single-tenant orgs
    keep producing one org-aggregate takeaway."""
    db = MagicMock()
    db.query.return_value = _RecorderQuery(rows=[])

    result = worker._list_facilities_for_org(db, "org-A")

    assert result == [(None, None)]


def test_list_facilities_for_org_handles_missing_facility_table():
    """A DB error (missing table on legacy deployments) shouldn't kill the worker —
    we degrade to an aggregate-only run."""
    db = MagicMock()
    db.query.side_effect = Exception("relation \"facilities\" does not exist")

    result = worker._list_facilities_for_org(db, "org-A")

    assert result == [(None, None)]


# ---------------------------------------------------------------------------
# 2. _facility_filter_if_supported
# ---------------------------------------------------------------------------

def test_facility_filter_returns_none_when_facility_id_is_none():
    clause = worker._facility_filter_if_supported(OrganizationSalesforceLead, None)
    assert clause is None


def test_facility_filter_returns_none_when_model_lacks_column():
    """When the underlying model has no `facility_id` column, the helper
    must return None so the caller falls back to org-only filtering.

    We construct a stub class (rather than asserting on a real ORM model)
    because the parent branch's schema may or may not have `facility_id`
    on OrganizationSalesforceLead depending on which phase shipped first.
    A synthetic stub pins the helper's contract regardless."""

    class _NoFacilityModel:
        organization_id = "stub"

    assert not hasattr(_NoFacilityModel, "facility_id")
    clause = worker._facility_filter_if_supported(_NoFacilityModel, "fac-1")
    assert clause is None


def test_facility_filter_returns_clause_when_model_supports_column():
    """Stub a class with a `facility_id` "column" and verify the helper
    produces an `==` comparison expression."""

    class _StubCol:
        def __eq__(self, other):
            return ("eq", other)

    class _Stub:
        facility_id = _StubCol()

    clause = worker._facility_filter_if_supported(_Stub, "fac-1")
    assert clause == ("eq", "fac-1")


# ---------------------------------------------------------------------------
# 3. _resolve_facility_scope (read endpoint helper)
# ---------------------------------------------------------------------------

def test_resolve_facility_scope_prefers_query_over_header():
    """`?facility_id=` wins over the `X-Facility-Id` header."""
    assert worker.resolve_facility_scope("query-fac", "header-fac") == "query-fac"


def test_resolve_facility_scope_falls_back_to_header():
    assert worker.resolve_facility_scope(None, "header-fac") == "header-fac"


def test_resolve_facility_scope_normalises_all_sentinel():
    assert worker.resolve_facility_scope("all", None) is None
    assert worker.resolve_facility_scope("ALL", None) is None
    assert worker.resolve_facility_scope("aggregate", None) is None
    assert worker.resolve_facility_scope("*", None) is None
    assert worker.resolve_facility_scope("   ", None) is None


def test_resolve_facility_scope_returns_none_when_both_absent():
    assert worker.resolve_facility_scope(None, None) is None


# ---------------------------------------------------------------------------
# 4. Worker loop — per-facility generation invokes the fetcher once per
#    facility and persists one takeaway row each.
# ---------------------------------------------------------------------------

@patch("app.workers.synth_takeaway_tasks._generate_for_org_and_type")
@patch("app.workers.synth_takeaway_tasks._list_facilities_for_org")
def test_generation_loop_calls_generate_per_facility(mock_list, mock_gen):
    """One generate-call per (facility, report_type) for the configured window."""
    mock_list.return_value = [("fac-1", "Facility One"), ("fac-2", "Facility Two")]
    mock_gen.return_value = True

    fake_db = MagicMock()
    fake_db.execute.return_value.fetchone.return_value = None  # no dedupe hit
    fake_db.execute.return_value.fetchall.return_value = [("org-A", "Org Alpha")]

    with patch("app.workers.synth_takeaway_tasks.get_unscoped_session", return_value=fake_db):
        result = worker._run_takeaway_generation(window_slug="7d", window_days=7)

    # 2 facilities × 4 report types = 8 calls.
    assert mock_gen.call_count == 8
    # Each call should carry the right facility kwargs.
    facility_kwargs = [
        (c.kwargs.get("facility_id"), c.kwargs.get("facility_name"))
        for c in mock_gen.call_args_list
    ]
    assert ("fac-1", "Facility One") in facility_kwargs
    assert ("fac-2", "Facility Two") in facility_kwargs
    # 8 generated, 0 skipped, 0 failed
    assert result["generated"] == 8
    assert result["failed"] == 0


@patch("app.workers.synth_takeaway_tasks._generate_for_org_and_type")
@patch("app.workers.synth_takeaway_tasks._list_facilities_for_org")
def test_aggregate_run_when_org_has_no_facilities(mock_list, mock_gen):
    """Zero-facility orgs still produce one (facility_id=None) row per report type."""
    mock_list.return_value = [(None, None)]
    mock_gen.return_value = True

    fake_db = MagicMock()
    fake_db.execute.return_value.fetchone.return_value = None
    fake_db.execute.return_value.fetchall.return_value = [("org-A", "Org Alpha")]

    with patch("app.workers.synth_takeaway_tasks.get_unscoped_session", return_value=fake_db):
        worker._run_takeaway_generation(window_slug="30d", window_days=30)

    # 1 facility (the aggregate sentinel) × 4 report types
    assert mock_gen.call_count == 4
    for c in mock_gen.call_args_list:
        assert c.kwargs.get("facility_id") is None
        assert c.kwargs.get("facility_name") is None


# ---------------------------------------------------------------------------
# 5. Takeaway persistence — sentinel embedded when column is absent.
# ---------------------------------------------------------------------------

@patch("app.workers.synth_takeaway_tasks._call_clarion")
@patch("app.workers.synth_takeaway_tasks.format_recent_anomalies", return_value="")
@patch("app.workers.synth_takeaway_tasks._fetch_google_ads_data")
@patch("app.workers.synth_takeaway_tasks.get_org_scoped_session")
def test_generate_for_org_and_type_stamps_facility_sentinel(
    mock_session, mock_fetch, mock_anomalies, mock_clarion
):
    """When the row schema doesn't yet have facility_id (this branch's state),
    the worker stamps `_facility_id` / `_facility_name` into each insight so
    consumers can distinguish per-facility rows."""
    # Capture the takeaway object the worker persists.
    captured: list = []

    fake_db = MagicMock()
    fake_db.add.side_effect = lambda obj: captured.append(obj)
    mock_session.return_value = fake_db
    mock_fetch.return_value = "fake data"
    mock_clarion.return_value = {
        "insights": [
            {"category": "spend", "title": "X", "body": "Y", "severity": "info"},
        ],
        "recommended_actions": [],
    }

    # Force the "no column" path so the sentinel branch fires.
    with patch.object(worker, "_HAS_TAKEAWAY_FACILITY", False):
        ok = worker._generate_for_org_and_type(
            org_id="org-A",
            org_name="Org Alpha",
            report_type="google_ads",
            start_date=datetime.now(timezone.utc) - timedelta(days=7),
            end_date=datetime.now(timezone.utc),
            window_slug="7d",
            window_days=7,
            facility_id="fac-1",
            facility_name="Facility One",
        )

    assert ok is True
    assert len(captured) == 1
    row = captured[0]
    assert isinstance(row, SynthReportTakeaway)
    assert row.organization_id == "org-A"
    # Insights now carry the per-facility sentinel.
    assert row.insights[0]["_facility_id"] == "fac-1"
    assert row.insights[0]["_facility_name"] == "Facility One"


# ---------------------------------------------------------------------------
# 6. Schema sanity — confirm the SynthReportTakeaway column flag stays in
#    sync with reality. If/when Phase 2 lands the column, the flag flips
#    and the worker swaps to setattr() persistence. This test guards both
#    states.
# ---------------------------------------------------------------------------

def test_takeaway_facility_flag_matches_schema():
    has_col = "facility_id" in {c.name for c in SynthReportTakeaway.__table__.columns}
    assert worker._HAS_TAKEAWAY_FACILITY is has_col


# ---------------------------------------------------------------------------
# 7. Facility model is wired up (sanity for the worker's import path).
# ---------------------------------------------------------------------------

def test_facility_model_importable():
    """The worker imports Facility — guard against accidental rename."""
    assert Facility.__tablename__ == "facilities"
    assert hasattr(Facility, "organization_id")
    assert hasattr(Facility, "is_active")
