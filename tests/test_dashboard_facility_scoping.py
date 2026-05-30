"""Phase A — facility-scoping invariants for the Google Ads + Meta dashboards.

Epic 12 Phase A closed 9 cross-facility data leaks in
`google_ads_dashboard_api.py` and `meta_api.py` — endpoints that queried
fact tables without applying any facility scope. These tests lock in the
scoping behavior of the file-local helpers those endpoints rely on:

  Google: `_facility_customer_scope` + `_apply_facility_scope`
  Meta:   `_facility_meta_scope` + `_apply_meta_facility_scope`
          + `_account_in_facility_scope` (the `{account_id}`-path guard)

Invariants per helper:
  1. facility_id=None (all-facilities) → query unchanged / no extra filter.
  2. facility scope present → query gains the expected IN(...) / OR clause.
  3. empty scope → query short-circuits to zero rows (false() sentinel),
     never falls through to org-wide data.

Compiled SQL is inspected (literal binds) without executing — the IN/OR
shapes compile fine under SQLite even though the columns are Postgres-only.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    GoogleAdsCampaign,
    MetaAdsAd,
    MetaAdsImage,
    MetaAdsInsightsDaily,
)
from app.routes.google_ads_dashboard_api import (
    _apply_facility_scope,
    _facility_customer_scope,
)
from app.routes.meta_api import (
    _account_in_facility_scope,
    _apply_meta_facility_scope,
    _facility_meta_scope,
)


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    session = Session(engine)
    yield session
    session.close()


def _sql(q):
    return str(q.statement.compile(compile_kwargs={"literal_binds": True}))


# ---------------------------------------------------------------------------
# Google: _facility_customer_scope
# ---------------------------------------------------------------------------


class TestFacilityCustomerScope:
    def test_none_facility_returns_all_sentinel(self):
        """facility_id=None → (None, []) meaning all-facilities, no filter."""
        ids, overrides = _facility_customer_scope(MagicMock(), "org-1", None)
        assert ids is None
        assert overrides == []

    def test_scoped_facility_returns_int_customer_ids(self):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["123", "456"], ["c-9"])
        ids, overrides = _facility_customer_scope(
            MagicMock(), "org-1", "fac-1", resolver=resolver
        )
        assert ids == [123, 456]
        assert overrides == ["c-9"]
        resolver.get_facility_campaign_scope.assert_called_once_with("fac-1", "google")

    def test_non_numeric_accounts_are_dropped(self):
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["123", "abc"], [])
        ids, _ = _facility_customer_scope(MagicMock(), "org-1", "fac-1", resolver=resolver)
        assert ids == [123]


# ---------------------------------------------------------------------------
# Google: _apply_facility_scope
# ---------------------------------------------------------------------------


class TestApplyFacilityScope:
    def test_none_sentinel_leaves_query_unchanged(self, db):
        q = db.query(CampaignPerformance)
        out = _apply_facility_scope(q, CampaignPerformance, None, [])
        assert out is q

    def test_empty_scope_returns_zero_rows(self, db):
        """Facility with no accounts and no overrides → false() (zero rows)."""
        q = db.query(CampaignPerformance)
        out = _apply_facility_scope(q, CampaignPerformance, [], [])
        sql = _sql(out).lower()
        # SQLAlchemy compiles false() to "0 = 1" / "false" depending on dialect.
        assert "0 = 1" in sql or "false" in sql

    def test_customer_ids_produce_in_clause(self, db):
        q = db.query(CampaignPerformance)
        out = _apply_facility_scope(q, CampaignPerformance, [123, 456], [])
        sql = _sql(out)
        assert "customer_id IN" in sql
        assert "123" in sql and "456" in sql

    def test_override_campaigns_join_with_or(self, db):
        q = db.query(CampaignPerformance)
        out = _apply_facility_scope(q, CampaignPerformance, [123], ["789"])
        sql = _sql(out)
        assert " OR " in sql
        assert "campaign_id IN" in sql

    def test_works_for_google_ads_campaign_model(self, db):
        """The /optimization-score fix scopes GoogleAdsCampaign too."""
        q = db.query(GoogleAdsCampaign)
        out = _apply_facility_scope(q, GoogleAdsCampaign, [123], [])
        sql = _sql(out)
        assert "customer_id IN" in sql


# ---------------------------------------------------------------------------
# Meta: _facility_meta_scope (act_ prefix stripping)
# ---------------------------------------------------------------------------


class TestFacilityMetaScope:
    def test_none_facility_returns_all_sentinel(self):
        accounts, overrides = _facility_meta_scope(MagicMock(), "org-1", None)
        assert accounts is None
        assert overrides == []

    def test_act_prefix_is_stripped(self):
        """Resolver stores accounts WITH act_; insights tables store WITHOUT."""
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["act_123", "act_456"], ["c-1"])
        accounts, overrides = _facility_meta_scope(
            MagicMock(), "org-1", "fac-1", resolver=resolver
        )
        assert accounts == ["123", "456"]
        assert overrides == ["c-1"]


class TestApplyMetaFacilityScope:
    def test_none_accounts_leaves_filters_unchanged(self):
        filters = []
        out = _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, None, [])
        assert out == []

    def test_empty_scope_appends_false(self):
        filters = []
        out = _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, [], [])
        # A false() clause is appended so the query returns zero rows.
        assert len(out) == 1

    def test_accounts_produce_account_id_clause(self, db):
        filters = []
        _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, ["123"], [])
        q = db.query(MetaAdsInsightsDaily).filter(*filters)
        sql = _sql(q)
        assert "account_id IN" in sql
        assert "123" in sql


# ---------------------------------------------------------------------------
# Meta: _account_in_facility_scope (the {account_id}-path guard)
# ---------------------------------------------------------------------------


class TestAccountInFacilityScope:
    def test_all_facilities_always_visible(self):
        assert _account_in_facility_scope("act_123", None, []) is True

    def test_account_in_facility_is_visible(self):
        # Guard strips act_ before comparing to the bare-account list.
        assert _account_in_facility_scope("act_123", ["123"], []) is True

    def test_account_not_in_facility_is_hidden(self):
        assert _account_in_facility_scope("act_999", ["123"], []) is False

    def test_shared_account_with_overrides_is_visible_when_override_allowed(self):
        """An out-of-list account is visible if the facility owns override
        campaigns AND the caller can narrow rows by campaign (allow_override)."""
        assert _account_in_facility_scope("act_999", ["123"], ["c-1"]) is True

    def test_shared_account_overrides_hidden_when_override_disallowed(self):
        """Phase A review fix: endpoints with no campaign-level narrowing
        (MetaAdsImage / S3 folder) pass allow_override=False, so an
        override-only facility must NOT see another facility's shared account."""
        assert (
            _account_in_facility_scope(
                "act_999", ["123"], ["c-1"], allow_override=False
            )
            is False
        )

    def test_owned_account_visible_even_when_override_disallowed(self):
        """allow_override=False still admits the facility's OWN accounts."""
        assert (
            _account_in_facility_scope(
                "act_123", ["123"], [], allow_override=False
            )
            is True
        )

    def test_bare_account_id_matches(self):
        assert _account_in_facility_scope("123", ["123"], []) is True
