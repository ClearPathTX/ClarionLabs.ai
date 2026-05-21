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

def test_synth_substrate_facility_split():
    """Phase 4 rearchitect: only identity-style tables keep facility_id;
    the sync-written tables now derive facility via the helpers in
    app/services/facility_derivation.py.

    Keep:
      - SynthReportTakeaway: generated per-facility, no upstream
      - OrganizationSalesforceOpportunity: kept by Phase 3.6 (different
        sibling table than the SF leads one)

    Drop (do NOT carry a facility_id column):
      - CampaignPerformance
      - MetaAdsInsightsDaily
      - OrganizationSalesforceLead
      - OrganizationMetaLead
      - CallLevelData
    """
    from app.models.sqlalchemy_models import (
        CallLevelData,
        CampaignPerformance,
        MetaAdsInsightsDaily,
        OrganizationMetaLead,
        OrganizationSalesforceLead,
        OrganizationSalesforceOpportunity,
        SynthReportTakeaway,
    )
    # Identity-style tables: facility_id stays.
    for model in (SynthReportTakeaway, OrganizationSalesforceOpportunity):
        assert hasattr(model, "facility_id"), (
            f"{model.__name__} missing facility_id (Phase 4 keeps this column)"
        )
    # Sync-written tables: facility is derived at read time.
    for model in (
        CallLevelData,
        CampaignPerformance,
        MetaAdsInsightsDaily,
        OrganizationMetaLead,
        OrganizationSalesforceLead,
    ):
        assert not hasattr(model, "facility_id"), (
            f"{model.__name__} still carries facility_id — Phase 4 rearchitect "
            "moves it to read-time derivation via FacilityResolver"
        )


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
# 5. Takeaway persistence — facility_id is stamped directly on the row.
# ---------------------------------------------------------------------------

@patch("app.workers.synth_takeaway_tasks._call_clarion")
@patch("app.workers.synth_takeaway_tasks.format_recent_anomalies", return_value="")
@patch("app.workers.synth_takeaway_tasks._fetch_google_ads_data")
@patch("app.workers.synth_takeaway_tasks.get_org_scoped_session")
def test_generate_for_org_and_type_writes_facility_id_on_row(
    mock_session, mock_fetch, mock_anomalies, mock_clarion
):
    """The worker persists facility_id directly on the SynthReportTakeaway
    row via the constructor kwarg (no setattr, no sentinel-in-JSON)."""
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
    assert row.facility_id == "fac-1"
    # Insights are stored as Clarion produced them — no sentinel injection.
    assert "_facility_id" not in row.insights[0]
    assert "_facility_name" not in row.insights[0]


# ---------------------------------------------------------------------------
# 7. Facility model is wired up (sanity for the worker's import path).
# ---------------------------------------------------------------------------

def test_facility_model_importable():
    """The worker imports Facility — guard against accidental rename."""
    assert Facility.__tablename__ == "facilities"
    assert hasattr(Facility, "organization_id")
    assert hasattr(Facility, "is_active")
