"""Tests for read-time facility derivation helpers (Epic 12 Phase 4 rearchitect).

Pure unit tests for `app/services/facility_derivation.py`. Each helper
takes a SQLAlchemy Query and adds a JOIN/filter clause that scopes the
results to the request's facility, using the resolver's pre-warmed
caches instead of a stamped `facility_id` column.

We verify:
  - facility_id=None → no filter applied (all-facilities mode).
  - facility_id set, resolver returns empty scope → filter to no rows.
  - facility_id set, resolver returns non-empty scope → filter clause
    contains the expected IN(...) / equality / OR shape.

The actual SQL is asserted via str(query.statement.compile(
compile_kwargs={"literal_binds": True})). Mirrors the assertion shape
used by tests/test_facility_rls.py.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CallLevelData,
    CampaignPerformance,
    MetaAdsInsightsDaily,
    OrganizationMetaLead,
    OrganizationSalesforceLead,
)
from app.services.facility_derivation import (
    derive_call_facility,
    derive_campaign_perf_facility,
    derive_meta_insights_facility,
    derive_meta_leads_facility,
    derive_sf_lead_facility,
)


@pytest.fixture
def db():
    """In-memory SQLite session for compiling queries.

    We don't actually run the queries — we only inspect the compiled SQL
    to assert the filter shape. SQLAlchemy's IN clause, JOIN, etc.
    compile correctly under SQLite even when the underlying columns
    only exist in Postgres.
    """
    engine = create_engine("sqlite:///:memory:")
    session = Session(engine)
    yield session
    session.close()


def _sql(q):
    """Compiled SQL with literal binds — easier to assert on."""
    return str(q.statement.compile(compile_kwargs={"literal_binds": True}))


# ---------------------------------------------------------------------------
# derive_call_facility (call_level_data)
# ---------------------------------------------------------------------------


class TestDeriveCallFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(CallLevelData)
        out = derive_call_facility(q, None, MagicMock())
        assert out is q

    def test_facility_with_no_tracking_numbers_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_tracking_numbers.return_value = []
        q = db.query(CallLevelData)
        out = derive_call_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Sentinel "__no_ctm__" should appear so the query returns 0 rows.
        assert "__no_ctm__" in sql

    def test_facility_with_tracking_numbers_uses_in_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_tracking_numbers.return_value = ["+18445551234", "+18445559876"]
        q = db.query(CallLevelData)
        out = derive_call_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "tracking_number IN" in sql or "tracking_number in" in sql.lower()
        assert "+18445551234" in sql
        assert "+18445559876" in sql
        resolver.get_facility_tracking_numbers.assert_called_once_with("fac-1")


# ---------------------------------------------------------------------------
# derive_campaign_perf_facility (campaign_performance — Google Ads)
# ---------------------------------------------------------------------------


class TestDeriveCampaignPerfFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(CampaignPerformance)
        out = derive_campaign_perf_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(CampaignPerformance)
        out = derive_campaign_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Sentinel customer_id = -1 should appear.
        assert "customer_id = -1" in sql.lower().replace("`", "")

    def test_accounts_only_adds_in_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["1234567890"], [])
        q = db.query(CampaignPerformance)
        out = derive_campaign_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "1234567890" in sql
        assert "campaign_id" not in sql.split("WHERE")[1] or "customer_id" in sql

    def test_overrides_only_adds_campaign_in_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["99887766"])
        q = db.query(CampaignPerformance)
        out = derive_campaign_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "99887766" in sql

    def test_both_accounts_and_overrides_produces_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["1234567890"],
            ["99887766"],
        )
        q = db.query(CampaignPerformance)
        out = derive_campaign_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "1234567890" in sql
        assert "99887766" in sql
        # OR clause links the two
        assert " OR " in sql.upper()


# ---------------------------------------------------------------------------
# derive_meta_insights_facility (meta_ads_insights_daily)
# ---------------------------------------------------------------------------


class TestDeriveMetaInsightsFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(MetaAdsInsightsDaily)
        out = derive_meta_insights_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(MetaAdsInsightsDaily)
        out = derive_meta_insights_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_both_accounts_and_overrides_produces_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["act-meta-1"], ["camp-meta-99"],
        )
        q = db.query(MetaAdsInsightsDaily)
        out = derive_meta_insights_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "act-meta-1" in sql
        assert "camp-meta-99" in sql
        assert " OR " in sql.upper()


# ---------------------------------------------------------------------------
# derive_meta_leads_facility (organization_meta_leads)
# ---------------------------------------------------------------------------


class TestDeriveMetaLeadsFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(OrganizationMetaLead)
        out = derive_meta_leads_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(OrganizationMetaLead)
        out = derive_meta_leads_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_overrides_only_filters_by_campaign_id(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["camp-99"])
        q = db.query(OrganizationMetaLead)
        out = derive_meta_leads_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "camp-99" in sql
        assert "campaign_id" in sql.lower()

    def test_defaults_use_subquery_against_meta_ads_campaigns(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["act-1"], [])
        q = db.query(OrganizationMetaLead)
        out = derive_meta_leads_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Default-account path materializes via a subquery against
        # meta_ads_campaigns rather than carrying the account_id on the
        # lead row.
        assert "meta_ads_campaigns" in sql.lower()
        assert "act-1" in sql


# ---------------------------------------------------------------------------
# derive_sf_lead_facility (organization_salesforce_leads)
# ---------------------------------------------------------------------------


class TestDeriveSfLeadFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(OrganizationSalesforceLead)
        out = derive_sf_lead_facility(q, None, MagicMock())
        assert out is q

    def test_no_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_lead_source_scope.return_value = []
        q = db.query(OrganizationSalesforceLead)
        out = derive_sf_lead_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_sf__" in sql

    def test_unconditional_source_uses_equality(self, db):
        resolver = MagicMock()
        # (source_value, filter_field=None, filter_value=None)
        resolver.get_facility_lead_source_scope.return_value = [
            ("Google Ads", None, None),
        ]
        q = db.query(OrganizationSalesforceLead)
        out = derive_sf_lead_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "Google Ads" in sql
        assert "lead_source" in sql.lower()

    def test_multiple_sources_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_lead_source_scope.return_value = [
            ("Google Ads", None, None),
            ("Meta Ads", None, None),
        ]
        q = db.query(OrganizationSalesforceLead)
        out = derive_sf_lead_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "Google Ads" in sql
        assert "Meta Ads" in sql
        assert " OR " in sql.upper()


# ---------------------------------------------------------------------------
# Resolver method coverage (the new CTM cache + lookups)
# ---------------------------------------------------------------------------


class TestResolverCtmMethods:
    """The two new methods on FacilityResolver:
       - resolve_tracking_number_to_facility(phone) -> Optional[str]
       - get_facility_tracking_numbers(facility_id) -> list[str]
    Both should work off a pre-populated cache without re-hitting the DB.
    """

    def _resolver_with_cache(self, mapping: dict[str, str]):
        from app.services.facility_resolver import FacilityResolver

        # Build an instance without running the loader by skipping prewarmed.
        r = FacilityResolver(db=MagicMock(), organization_id="org-A", prewarmed=False)
        r._tracking_to_facility = dict(mapping)
        return r

    def test_resolve_returns_facility_for_known_number(self):
        r = self._resolver_with_cache({"+18445551234": "fac-X"})
        assert r.resolve_tracking_number_to_facility("+18445551234") == "fac-X"

    def test_resolve_returns_none_for_unknown_number(self):
        r = self._resolver_with_cache({"+18445551234": "fac-X"})
        assert r.resolve_tracking_number_to_facility("+19999999999") is None

    def test_resolve_returns_none_for_empty_input(self):
        r = self._resolver_with_cache({"+18445551234": "fac-X"})
        assert r.resolve_tracking_number_to_facility("") is None
        assert r.resolve_tracking_number_to_facility(None) is None

    def test_get_facility_tracking_numbers_filters_by_facility(self):
        r = self._resolver_with_cache({
            "+18445551234": "fac-A",
            "+18445555678": "fac-B",
            "+18445559876": "fac-A",
        })
        nums = sorted(r.get_facility_tracking_numbers("fac-A"))
        assert nums == ["+18445551234", "+18445559876"]
        assert r.get_facility_tracking_numbers("fac-B") == ["+18445555678"]
        assert r.get_facility_tracking_numbers("fac-missing") == []
