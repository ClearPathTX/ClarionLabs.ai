"""Phase D — Pulse per-facility generation/scoping invariants.

Covers the pure-logic pieces of the Pulse facility work:
  - FacilityResolver.resolve_campaign_id_to_facility (new reverse lookup used
    by the anomaly detector to attribute a campaign to a facility).
  - state_of_business_tasks scope-clause builders (_meta_scope_clause /
    _google_scope_clause) — the WHERE fragments that narrow the SoB rollups
    to a facility, including the empty-scope → "AND FALSE" zero-out.
  - anomaly_detection_tasks._resolve_candidate_facility — campaign vs account
    entity resolution, act_-prefix handling, None-on-failure.

DB-touching worker behavior (per-facility row writes, read scoping) is
verified against the live local DB in the session, not here.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from app.workers.state_of_business_tasks import (
    _google_scope_clause,
    _meta_scope_clause,
)


# ---------------------------------------------------------------------------
# state_of_business scope-clause builders
# ---------------------------------------------------------------------------


class TestMetaScopeClause:
    def test_none_scope_is_empty(self):
        sql, params = _meta_scope_clause(None)
        assert sql == "" and params == {}

    def test_empty_scope_zeroes_out(self):
        """A facility owning no Meta accounts/campaigns must yield AND FALSE so
        its rollup is zero, not the org total."""
        sql, params = _meta_scope_clause({"meta_accounts": [], "meta_campaigns": []})
        assert sql.strip() == "AND FALSE"
        assert params == {}

    def test_accounts_only(self):
        sql, params = _meta_scope_clause({"meta_accounts": ["123", "456"], "meta_campaigns": []})
        assert "account_id = ANY(:m_accts)" in sql
        assert params["m_accts"] == ["123", "456"]
        assert "m_camps" not in params

    def test_accounts_and_campaigns_or(self):
        sql, params = _meta_scope_clause({"meta_accounts": ["123"], "meta_campaigns": ["c1"]})
        assert " OR " in sql
        assert params["m_accts"] == ["123"] and params["m_camps"] == ["c1"]

    def test_alias_prefixes_columns(self):
        sql, _ = _meta_scope_clause({"meta_accounts": ["123"], "meta_campaigns": []}, alias="c")
        assert "c.account_id = ANY(:m_accts)" in sql


class TestGoogleScopeClause:
    def test_none_scope_is_empty(self):
        sql, params = _google_scope_clause(None)
        assert sql == "" and params == {}

    def test_empty_scope_zeroes_out(self):
        sql, params = _google_scope_clause({"google_accounts": [], "google_campaigns": []})
        assert sql.strip() == "AND FALSE"

    def test_accounts_and_campaigns(self):
        sql, params = _google_scope_clause({"google_accounts": [111], "google_campaigns": [222]})
        assert "customer_id = ANY(:g_accts)" in sql
        assert " OR " in sql
        assert params["g_accts"] == [111] and params["g_camps"] == [222]


# ---------------------------------------------------------------------------
# FacilityResolver.resolve_campaign_id_to_facility (reverse lookup)
# ---------------------------------------------------------------------------


class TestResolveCampaignIdToFacility:
    def _resolver(self, campaign_cache):
        from app.services.facility_resolver import FacilityResolver

        r = FacilityResolver.__new__(FacilityResolver)
        r._campaign_to_facility = campaign_cache
        return r

    def test_match_by_campaign_id_ignoring_account(self):
        r = self._resolver({("meta", "acct-1", "camp-9"): "fac-A"})
        assert r.resolve_campaign_id_to_facility("meta", "camp-9") == "fac-A"

    def test_platform_must_match(self):
        r = self._resolver({("google", "acct-1", "camp-9"): "fac-A"})
        assert r.resolve_campaign_id_to_facility("meta", "camp-9") is None

    def test_unknown_campaign_returns_none(self):
        r = self._resolver({("meta", "acct-1", "camp-9"): "fac-A"})
        assert r.resolve_campaign_id_to_facility("meta", "camp-other") is None

    def test_empty_cache_returns_none(self):
        r = self._resolver({})
        assert r.resolve_campaign_id_to_facility("meta", "camp-9") is None


# ---------------------------------------------------------------------------
# anomaly _resolve_candidate_facility
# ---------------------------------------------------------------------------


class TestResolveCandidateFacility:
    def _cand(self, platform, entity_type, entity_id):
        from app.workers.anomaly_detection_tasks import _Candidate, _MetricSpec

        spec = _MetricSpec(platform, "cpm", "CPM", entity_type, f"{platform}_ads")
        c = _Candidate.__new__(_Candidate)
        c.spec = spec
        c.entity_id = entity_id
        return c

    def test_none_resolver_returns_none(self):
        from app.workers.anomaly_detection_tasks import _resolve_candidate_facility

        c = self._cand("meta", "campaign", "camp-1")
        assert _resolve_candidate_facility(c, None) is None

    def test_campaign_entity_uses_campaign_lookup(self):
        from app.workers.anomaly_detection_tasks import _resolve_candidate_facility

        resolver = MagicMock()
        resolver.resolve_campaign_id_to_facility.return_value = "fac-X"
        c = self._cand("meta", "campaign", "camp-1")
        assert _resolve_candidate_facility(c, resolver) == "fac-X"
        resolver.resolve_campaign_id_to_facility.assert_called_once_with("meta", "camp-1")

    def test_account_entity_uses_account_lookup(self):
        from app.workers.anomaly_detection_tasks import _resolve_candidate_facility

        resolver = MagicMock()
        # First (bare) call misses, act_-prefixed call hits.
        resolver.resolve_account_to_facility.side_effect = [None, "fac-Y"]
        c = self._cand("meta", "account", "789")
        assert _resolve_candidate_facility(c, resolver) == "fac-Y"
        assert resolver.resolve_account_to_facility.call_count == 2

    def test_resolver_exception_returns_none(self):
        from app.workers.anomaly_detection_tasks import _resolve_candidate_facility

        resolver = MagicMock()
        resolver.resolve_campaign_id_to_facility.side_effect = RuntimeError("boom")
        c = self._cand("meta", "campaign", "camp-1")
        assert _resolve_candidate_facility(c, resolver) is None
