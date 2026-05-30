"""Phase B — facility-scoping invariants for the CTM dashboard.

Epic 12 Phase B scopes ctm_dashboard_api.py (previously greenfield — 0
facility references) so a facility-level user only sees calls on their
facility's CTM tracking numbers. Join path:
    call_level_data.tracking_number
      -> organization_ctm_tracking_numbers.phone_number -> facility

These tests cover the two pieces the endpoints rely on:
  - `_resolve_facility_scope`: header sentinel normalization.
  - `_base_filters(..., db=, facility_id=)`: appends the tracking-number
    IN clause (or the __no_ctm__ zero-rows sentinel) only when a specific
    facility is in scope.

Compiled SQL is inspected without executing.
"""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CallLevelData
from app.routes.ctm_dashboard_api import _base_filters, _resolve_facility_scope


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    session = Session(engine)
    yield session
    session.close()


def _filters_sql(db, filters):
    """Compile a CallLevelData query carrying `filters` to inspectable SQL."""
    q = db.query(CallLevelData).filter(*filters)
    return str(q.statement.compile(compile_kwargs={"literal_binds": True}))


# ---------------------------------------------------------------------------
# _resolve_facility_scope — header sentinel normalization
# ---------------------------------------------------------------------------


class TestResolveFacilityScope:
    def test_none_returns_none(self):
        assert _resolve_facility_scope(None) is None

    def test_all_sentinel_returns_none(self):
        assert _resolve_facility_scope("all") is None
        assert _resolve_facility_scope("ALL") is None

    def test_aggregate_and_wildcard_return_none(self):
        assert _resolve_facility_scope("aggregate") is None
        assert _resolve_facility_scope("*") is None

    def test_empty_and_whitespace_return_none(self):
        assert _resolve_facility_scope("") is None
        assert _resolve_facility_scope("   ") is None

    def test_specific_uuid_passes_through(self):
        fid = "11111111-2222-3333-4444-555555555555"
        assert _resolve_facility_scope(fid) == fid

    def test_whitespace_is_stripped(self):
        assert _resolve_facility_scope("  all  ") is None
        fid = "11111111-2222-3333-4444-555555555555"
        assert _resolve_facility_scope(f"  {fid}  ") == fid


# ---------------------------------------------------------------------------
# _base_filters — facility clause application
# ---------------------------------------------------------------------------


class TestBaseFiltersFacilityScope:
    def test_no_facility_adds_no_tracking_clause(self, db):
        """All-facilities (facility_id=None) → org/date/direction filters only,
        no tracking_number WHERE clause (the column still appears in SELECT)."""
        filters = _base_filters(date(2026, 5, 1), date(2026, 5, 30), "org-1", None)
        # Assert on the filter list directly: the org filter is present, and
        # none of the clauses reference tracking_number.
        clause_sqls = [
            str(c.compile(compile_kwargs={"literal_binds": True})) for c in filters
        ]
        assert any("organization_id" in s for s in clause_sqls)
        assert not any("tracking_number" in s for s in clause_sqls)

    def test_facility_with_no_db_adds_no_clause(self, db):
        """Guard: facility_id set but db not passed → no clause (defensive)."""
        filters = _base_filters(
            date(2026, 5, 1), date(2026, 5, 30), "org-1", None, facility_id="fac-1"
        )
        clause_sqls = [
            str(c.compile(compile_kwargs={"literal_binds": True})) for c in filters
        ]
        assert not any("tracking_number" in s for s in clause_sqls)

    def test_facility_with_numbers_uses_in_clause(self, db, monkeypatch):
        resolver = MagicMock()
        resolver.get_facility_tracking_numbers.return_value = ["+18445551234", "+18445559876"]
        monkeypatch.setattr(
            "app.routes.ctm_dashboard_api.FacilityResolver",
            lambda *a, **k: resolver,
        )
        filters = _base_filters(
            date(2026, 5, 1), date(2026, 5, 30), "org-1", None,
            db=db, facility_id="fac-1",
        )
        sql = _filters_sql(db, filters)
        assert "tracking_number IN" in sql
        assert "+18445551234" in sql and "+18445559876" in sql
        resolver.get_facility_tracking_numbers.assert_called_once_with("fac-1")

    def test_facility_with_no_numbers_uses_sentinel(self, db, monkeypatch):
        """A facility with no mapped CTM numbers → __no_ctm__ (zero rows),
        never a fall-through to the org's calls."""
        resolver = MagicMock()
        resolver.get_facility_tracking_numbers.return_value = []
        monkeypatch.setattr(
            "app.routes.ctm_dashboard_api.FacilityResolver",
            lambda *a, **k: resolver,
        )
        filters = _base_filters(
            date(2026, 5, 1), date(2026, 5, 30), "org-1", None,
            db=db, facility_id="fac-1",
        )
        sql = _filters_sql(db, filters)
        assert "__no_ctm__" in sql

    def test_client_and_facility_compose(self, db, monkeypatch):
        """The internal-org client keyword filter and the facility filter
        both apply together."""
        resolver = MagicMock()
        resolver.get_facility_tracking_numbers.return_value = ["+18445551234"]
        monkeypatch.setattr(
            "app.routes.ctm_dashboard_api.FacilityResolver",
            lambda *a, **k: resolver,
        )
        filters = _base_filters(
            date(2026, 5, 1), date(2026, 5, 30), "org-1", "acme",
            db=db, facility_id="fac-1",
        )
        sql = _filters_sql(db, filters).lower()
        assert "tracking_number in" in sql
        assert "acme" in sql  # client keyword still applied
