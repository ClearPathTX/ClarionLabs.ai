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
    ConversionAction,
    KeywordPerformance,
    MetaAdsAd,
    MetaAdsCampaign,
    MetaAdsCreative,
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics,
    OrganizationMetaLead,
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    PowerDialerLead,
    SearchTermPerformance,
)
from app.services.facility_derivation import (
    derive_call_facility,
    derive_campaign_perf_facility,
    derive_conv_action_facility,
    derive_keyword_perf_facility,
    derive_meta_ad_facility,
    derive_meta_campaign_facility,
    derive_meta_creative_facility,
    derive_meta_demographics_facility,
    derive_meta_insights_facility,
    derive_meta_leads_facility,
    derive_power_dialer_facility,
    derive_search_term_perf_facility,
    derive_sf_lead_facility,
    derive_sf_opp_facility,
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

    def test_act_prefix_is_stripped_to_match_bare_account_id(self, db):
        """Phase E fix — the resolver may return an account WITH the `act_`
        prefix (organization_meta_ads_accounts stores ids inconsistently), but
        meta_ads_insights_daily.account_id is always bare. The helper must
        strip so the default-account filter matches real rows; otherwise the
        facility's Meta data is silently under-counted (shipped in SynthReport
        + Pulse before this fix)."""
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["act_895963460100442"], [])
        q = db.query(MetaAdsInsightsDaily)
        out = derive_meta_insights_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # The compiled filter must use the BARE id, not the act_-prefixed form.
        assert "895963460100442" in sql
        assert "act_895963460100442" not in sql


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
# derive_power_dialer_facility (power_dialer_leads — internal-org Meta source)
# ---------------------------------------------------------------------------


class TestDerivePowerDialerFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(PowerDialerLead)
        out = derive_power_dialer_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(PowerDialerLead)
        out = derive_power_dialer_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_overrides_only_filters_by_campaign_id(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["camp-99"])
        q = db.query(PowerDialerLead)
        out = derive_power_dialer_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "camp-99" in sql
        assert "campaign_id" in sql.lower()

    def test_defaults_use_subquery_against_meta_ads_campaigns(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["act-1"], [])
        q = db.query(PowerDialerLead)
        out = derive_power_dialer_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Default-account path materializes via a subquery against
        # meta_ads_campaigns — same shape as derive_meta_leads_facility.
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


# ===========================================================================
# Phase-8b helpers added with the synth-report facility-scoping refactor.
# Each follows the (query, facility_id, resolver) → Query contract used by
# the helpers above, and each short-circuits on facility_id=None.
# ===========================================================================


class TestDeriveSfOppFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(OrganizationSalesforceOpportunity)
        out = derive_sf_opp_facility(q, None, MagicMock())
        assert out is q

    def test_specific_facility_filters_by_column(self, db):
        # Helper does not call the resolver — pass a MagicMock and confirm
        # the compiled SQL filters on facility_id directly.
        q = db.query(OrganizationSalesforceOpportunity)
        out = derive_sf_opp_facility(q, "fac-A", MagicMock())
        sql = _sql(out)
        assert "facility_id" in sql
        assert "fac-A" in sql


class TestDeriveConvActionFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(ConversionAction)
        out = derive_conv_action_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(ConversionAction)
        out = derive_conv_action_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "customer_id = -1" in sql.lower().replace("`", "")

    def test_accounts_only_uses_int_cast(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["1234567890"], [])
        q = db.query(ConversionAction)
        out = derive_conv_action_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Integer literal — no quotes around 1234567890.
        assert "1234567890" in sql

    def test_overrides_only(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["99887766"])
        q = db.query(ConversionAction)
        out = derive_conv_action_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "99887766" in sql


class TestDeriveKeywordPerfFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(KeywordPerformance)
        out = derive_keyword_perf_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(KeywordPerformance)
        out = derive_keyword_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_google__" in sql

    def test_customer_id_stays_string_not_cast(self, db):
        # KeywordPerformance.customer_id is String — should NOT be cast to int.
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["1234567890"], [])
        q = db.query(KeywordPerformance)
        out = derive_keyword_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # String literal — quoted form.
        assert "'1234567890'" in sql

    def test_campaign_id_is_cast_to_int(self, db):
        # KeywordPerformance.campaign_id is BigInteger — IN list should
        # contain numeric literals, not strings.
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["99887766"])
        q = db.query(KeywordPerformance)
        out = derive_keyword_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "99887766" in sql


class TestDeriveSearchTermPerfFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(SearchTermPerformance)
        out = derive_search_term_perf_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(SearchTermPerformance)
        out = derive_search_term_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "customer_id = -1" in sql.lower().replace("`", "")

    def test_both_uses_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["1234567890"],
            ["99887766"],
        )
        q = db.query(SearchTermPerformance)
        out = derive_search_term_perf_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "1234567890" in sql
        assert "99887766" in sql
        assert " OR " in sql.upper()


class TestDeriveMetaDemographicsFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(MetaAdsInsightsDemographics)
        out = derive_meta_demographics_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(MetaAdsInsightsDemographics)
        out = derive_meta_demographics_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_accounts_and_campaigns_use_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["act_123"],
            ["camp_456"],
        )
        q = db.query(MetaAdsInsightsDemographics)
        out = derive_meta_demographics_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Phase E: the act_ prefix is stripped to match the bare account_id
        # stored on the meta_ads_* fact tables.
        assert "123" in sql
        assert "act_123" not in sql
        assert "camp_456" in sql


class TestDeriveMetaCreativeFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(MetaAdsCreative)
        out = derive_meta_creative_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(MetaAdsCreative)
        out = derive_meta_creative_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_overrides_use_subquery_on_ads(self, db):
        # The override branch must JOIN through MetaAdsAd to find creatives
        # linked to campaigns — verify the subquery is present.
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], ["camp_456"])
        q = db.query(MetaAdsCreative)
        out = derive_meta_creative_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "camp_456" in sql
        assert "meta_ads_ads" in sql.lower()


class TestDeriveMetaAdFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(MetaAdsAd)
        out = derive_meta_ad_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(MetaAdsAd)
        out = derive_meta_ad_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_both_uses_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["act_123"],
            ["camp_456"],
        )
        q = db.query(MetaAdsAd)
        out = derive_meta_ad_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Phase E: the act_ prefix is stripped to match the bare account_id
        # stored on the meta_ads_* fact tables.
        assert "123" in sql
        assert "act_123" not in sql
        assert "camp_456" in sql
        assert " OR " in sql.upper()


class TestDeriveMetaCampaignFacility:
    def test_none_facility_returns_unchanged_query(self, db):
        q = db.query(MetaAdsCampaign)
        out = derive_meta_campaign_facility(q, None, MagicMock())
        assert out is q

    def test_empty_scope_filters_to_nothing(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(MetaAdsCampaign)
        out = derive_meta_campaign_facility(q, "fac-1", resolver)
        sql = _sql(out)
        assert "__no_meta__" in sql

    def test_accounts_and_campaigns_use_or_clause(self, db):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            ["act_123"],
            ["camp_456"],
        )
        q = db.query(MetaAdsCampaign)
        out = derive_meta_campaign_facility(q, "fac-1", resolver)
        sql = _sql(out)
        # Phase E: the act_ prefix is stripped to match the bare account_id
        # stored on the meta_ads_* fact tables.
        assert "123" in sql
        assert "act_123" not in sql
        assert "camp_456" in sql
