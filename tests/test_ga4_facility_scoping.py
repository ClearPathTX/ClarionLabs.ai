"""Phase F — GA4 facility-scoping invariants.

GA4 daily fact tables key off `property_mapping_id` (FK to
ga4_property_mapping.id). Facility ownership lives on
organization_ga4_accounts.facility_id (joined to the property mapping by GA4
property id). Phase F scopes the /ga4/* dashboard endpoints by the facility's
property_mapping_id set — no migration/model change (the mapping substrate +
settings UI already existed).

Covers the two pure pieces:
  - FacilityResolver.get_facility_ga4_property_mapping_ids (filters the cache).
  - google_ads_dashboard_api._ga4_facility_sql (the WHERE fragment builder:
    all-facilities → no clause; scoped → = ANY(:param); empty scope → [-1]
    zero-rows sentinel).
"""
from __future__ import annotations

from unittest.mock import MagicMock

from app.routes.google_ads_dashboard_api import _ga4_facility_sql


# ---------------------------------------------------------------------------
# FacilityResolver.get_facility_ga4_property_mapping_ids
# ---------------------------------------------------------------------------


class TestGa4ResolverLookup:
    def _resolver(self, cache):
        from app.services.facility_resolver import FacilityResolver

        r = FacilityResolver.__new__(FacilityResolver)
        r._ga4_property_mapping_to_facility = cache
        return r

    def test_returns_ids_for_facility(self):
        r = self._resolver({9: "fac-A", 6: "fac-A", 3: "fac-B"})
        assert sorted(r.get_facility_ga4_property_mapping_ids("fac-A")) == [6, 9]

    def test_other_facility_excluded(self):
        r = self._resolver({9: "fac-A", 3: "fac-B"})
        assert r.get_facility_ga4_property_mapping_ids("fac-B") == [3]

    def test_unmapped_facility_returns_empty(self):
        r = self._resolver({9: "fac-A"})
        assert r.get_facility_ga4_property_mapping_ids("fac-none") == []

    def test_empty_cache_returns_empty(self):
        r = self._resolver({})
        assert r.get_facility_ga4_property_mapping_ids("fac-A") == []


# ---------------------------------------------------------------------------
# _ga4_facility_sql (WHERE fragment builder)
# ---------------------------------------------------------------------------


def _fctx(facility_id):
    ctx = MagicMock()
    ctx.facility_id = facility_id
    return ctx


class TestGa4FacilitySql:
    def test_all_facilities_no_clause(self):
        """facility_id None → no fragment, no params (org-wide)."""
        sql, params = _ga4_facility_sql(_fctx(None), MagicMock())
        assert sql == "" and params == {}

    def test_none_fctx_no_clause(self):
        sql, params = _ga4_facility_sql(None, MagicMock())
        assert sql == "" and params == {}

    def test_scoped_facility_builds_any_clause(self):
        resolver = MagicMock()
        resolver.get_facility_ga4_property_mapping_ids.return_value = [9, 6]
        sql, params = _ga4_facility_sql(_fctx("fac-A"), resolver)
        assert "property_mapping_id = ANY(:ga4_mapping_ids)" in sql
        assert params == {"ga4_mapping_ids": [9, 6]}
        resolver.get_facility_ga4_property_mapping_ids.assert_called_once_with("fac-A")

    def test_empty_scope_uses_negative_sentinel(self):
        """Facility with no GA4 property → [-1], zero rows, never org-wide."""
        resolver = MagicMock()
        resolver.get_facility_ga4_property_mapping_ids.return_value = []
        sql, params = _ga4_facility_sql(_fctx("fac-A"), resolver)
        assert "= ANY(:ga4_mapping_ids)" in sql
        assert params == {"ga4_mapping_ids": [-1]}

    def test_custom_column_and_param(self):
        resolver = MagicMock()
        resolver.get_facility_ga4_property_mapping_ids.return_value = [1]
        sql, params = _ga4_facility_sql(
            _fctx("fac-A"), resolver, column="lp.property_mapping_id", param="ga4_ids2"
        )
        assert "lp.property_mapping_id = ANY(:ga4_ids2)" in sql
        assert params == {"ga4_ids2": [1]}
