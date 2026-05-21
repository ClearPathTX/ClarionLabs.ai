"""Unit tests for facility-scoped Command Center + Pulse endpoints
and the Clarion brief worker (Epic 12 Phase 3.4 + 3.5).

Focuses on the wiring added in this phase, not the full request cycle:

  - `_facility_scope` shapes the response block from a FacilityContext.
  - `_select_module_briefs` correctly switches between the
    facility-aware and all-facilities SQL paths.
  - `_anomaly_in_facility` enforces the campaign / account whitelist.
  - `_meta_snapshot` / `_googleads_snapshot` use the resolver scope
    correctly and skip when the facility has no presence.
  - `_ctm_snapshot` filters strictly by facility_id.
  - `generate_module_briefs` iterates orgs × facilities × modules and
    falls back gracefully when the facility_id column is missing.

The MagicMock + SQL-text-matching pattern mirrors
`tests/test_facility_resolver.py` and `tests/test_facility_context.py`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest


# ===========================================================================
# command_center_api — facility_scope helpers
# ===========================================================================


class TestFacilityScopeHelper:
    """`_facility_scope(facility_ctx)` returns the response-shaped dict."""

    def test_returns_none_for_none_ctx(self):
        from app.routes.command_center_api import _facility_scope

        assert _facility_scope(None) is None

    def test_returns_none_for_all_facilities_mode(self):
        """When facility_ctx.facility is None (org-admin "all" mode),
        the helper must return None so the frontend renders the
        aggregate hero."""
        from app.routes.command_center_api import _facility_scope

        ctx = MagicMock()
        ctx.facility = None
        ctx.facility_id = None

        assert _facility_scope(ctx) is None

    def test_returns_id_and_name(self):
        from app.routes.command_center_api import _facility_scope

        ctx = MagicMock()
        ctx.facility = MagicMock()
        ctx.facility.id = "fac-1"
        ctx.facility.name = "Laguna"
        ctx.facility_id = "fac-1"

        result = _facility_scope(ctx)
        assert result == {"id": "fac-1", "name": "Laguna"}


# ===========================================================================
# command_center_api — module brief facility filter
# ===========================================================================


class TestSelectModuleBriefs:
    """The SELECT for clarion_briefs branches on facility_id presence."""

    def test_all_facilities_mode_uses_org_only_sql(self):
        from app.routes.command_center_api import _select_module_briefs

        db = MagicMock()
        db.execute.return_value.fetchall.return_value = []
        _select_module_briefs(db, "org-1", facility_id=None)

        # The org-only SQL omits the facility_id filter entirely.
        sql = str(db.execute.call_args[0][0])
        assert "facility_id" not in sql
        # The params dict should not include the facility key.
        params = db.execute.call_args[0][1]
        assert "fac" not in params

    def test_facility_mode_uses_or_null_filter(self):
        from app.routes.command_center_api import _select_module_briefs

        db = MagicMock()
        db.execute.return_value.fetchall.return_value = []
        _select_module_briefs(db, "org-1", facility_id="fac-1")

        sql = str(db.execute.call_args[0][0])
        # Phase 3.5 keeps legacy NULL-facility rows visible during the
        # transition window via an OR clause on the column.
        assert "facility_id = :fac OR facility_id IS NULL" in sql
        params = db.execute.call_args[0][1]
        assert params == {"org": "org-1", "fac": "fac-1"}

    # The pre-migration fallback path was removed in commit d0f487b7 once
    # migration 224 added clarion_briefs.facility_id. _select_module_briefs
    # now relies on the column existing and propagates errors instead.


# ===========================================================================
# command_center_api — anomaly facility filter
# ===========================================================================


class TestBuildFacilityAnomalyFilter:
    """`_build_facility_anomaly_filter` produces per-platform whitelists."""

    def test_returns_none_when_no_facility(self):
        from app.routes.command_center_api import _build_facility_anomaly_filter

        result = _build_facility_anomaly_filter(facility_ctx=None, resolver=MagicMock())
        assert result is None

    def test_returns_none_when_all_facilities_mode(self):
        from app.routes.command_center_api import _build_facility_anomaly_filter

        ctx = MagicMock()
        ctx.facility_id = None
        result = _build_facility_anomaly_filter(facility_ctx=ctx, resolver=MagicMock())
        assert result is None

    def test_builds_per_platform_whitelist(self):
        from app.routes.command_center_api import _build_facility_anomaly_filter

        ctx = MagicMock()
        ctx.facility_id = "fac-1"

        resolver = MagicMock()
        # Meta: 1 default account + 1 override campaign.
        # Google: 1 default account + 0 overrides.
        def _scope(facility_id, platform):
            if platform == "meta":
                return (["act-1"], ["camp-meta-99"])
            if platform == "google":
                return (["1234567890"], [])
            return ([], [])
        resolver.get_facility_campaign_scope.side_effect = _scope

        result = _build_facility_anomaly_filter(facility_ctx=ctx, resolver=resolver)
        assert result is not None
        assert result["meta_ads"] == {"camp-meta-99"}
        assert result["meta_ads:accounts"] == {"act-1"}
        assert result["google_ads"] == set()
        assert result["google_ads:accounts"] == {"1234567890"}


class TestAnomalyInFacility:
    """`_anomaly_in_facility` enforces the campaign / account whitelist."""

    def test_non_ads_platform_passes(self):
        """Salesforce / other non-ads anomalies are not facility-filterable
        in this phase. They should not be hidden."""
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {"platform": "salesforce_leads", "entity": {"type": "lead", "id": "L-1"}}
        assert _anomaly_in_facility(extra, {"meta_ads": set(), "google_ads": set()})

    def test_campaign_in_override_whitelist_passes(self):
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {
            "platform": "meta_ads",
            "entity": {"type": "campaign", "id": "camp-99"},
        }
        filt = {
            "meta_ads": {"camp-99"},
            "meta_ads:accounts": {"act-1"},
            "google_ads": set(),
            "google_ads:accounts": set(),
        }
        assert _anomaly_in_facility(extra, filt)

    def test_campaign_not_in_override_whitelist_blocked(self):
        """When the facility has explicit campaign-level overrides, a
        campaign not in the whitelist is hidden."""
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {
            "platform": "meta_ads",
            "entity": {"type": "campaign", "id": "camp-200"},
        }
        filt = {
            "meta_ads": {"camp-99"},
            "meta_ads:accounts": {"act-1"},
            "google_ads": set(),
            "google_ads:accounts": set(),
        }
        assert not _anomaly_in_facility(extra, filt)

    def test_no_overrides_keeps_campaign_visible(self):
        """When the facility owns the whole account (no campaign-level
        overrides), every campaign passes through — the detector can't
        tell us which account a campaign belongs to."""
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {
            "platform": "meta_ads",
            "entity": {"type": "campaign", "id": "camp-anything"},
        }
        filt = {
            "meta_ads": set(),
            "meta_ads:accounts": {"act-1"},
            "google_ads": set(),
            "google_ads:accounts": set(),
        }
        assert _anomaly_in_facility(extra, filt)

    def test_account_in_whitelist_passes(self):
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {
            "platform": "google_ads",
            "entity": {"type": "account", "id": "1234567890"},
        }
        filt = {
            "google_ads": set(),
            "google_ads:accounts": {"1234567890"},
            "meta_ads": set(),
            "meta_ads:accounts": set(),
        }
        assert _anomaly_in_facility(extra, filt)

    def test_account_not_in_whitelist_blocked(self):
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {
            "platform": "google_ads",
            "entity": {"type": "account", "id": "999"},
        }
        filt = {
            "google_ads": set(),
            "google_ads:accounts": {"1234567890"},
            "meta_ads": set(),
            "meta_ads:accounts": set(),
        }
        assert not _anomaly_in_facility(extra, filt)

    def test_missing_entity_id_keeps_visible(self):
        from app.routes.command_center_api import _anomaly_in_facility

        extra = {"platform": "meta_ads", "entity": {}}
        filt = {
            "meta_ads": {"camp-99"},
            "meta_ads:accounts": {"act-1"},
            "google_ads": set(),
            "google_ads:accounts": set(),
        }
        assert _anomaly_in_facility(extra, filt)


# ===========================================================================
# clarion_brief_tasks — per-(org, facility, module) iteration
# ===========================================================================


class TestBuildScopeWhereClauses:
    """Resolver-driven WHERE-clause builders for Meta + Google snapshots."""

    def test_meta_accounts_only(self):
        from app.workers.clarion_brief_tasks import _build_meta_scope_where

        where, params = _build_meta_scope_where(["act-1", "act-2"], [])
        assert where == "account_id = ANY(:accounts)"
        assert params == {"accounts": ["act-1", "act-2"]}

    def test_meta_overrides_only(self):
        from app.workers.clarion_brief_tasks import _build_meta_scope_where

        where, params = _build_meta_scope_where([], ["camp-99"])
        assert where == "campaign_id = ANY(:overrides)"
        assert params == {"overrides": ["camp-99"]}

    def test_meta_both_combined_with_or(self):
        from app.workers.clarion_brief_tasks import _build_meta_scope_where

        where, params = _build_meta_scope_where(["act-1"], ["camp-99"])
        assert "account_id = ANY(:accounts)" in where
        assert "campaign_id = ANY(:overrides)" in where
        assert " OR " in where
        assert params == {"accounts": ["act-1"], "overrides": ["camp-99"]}

    def test_meta_empty_scope_returns_false_predicate(self):
        from app.workers.clarion_brief_tasks import _build_meta_scope_where

        where, params = _build_meta_scope_where([], [])
        assert where == "FALSE"
        assert params == {}

    def test_google_casts_to_bigints(self):
        """campaign_performance.customer_id is BIGINT — ids that don't
        parse must be dropped silently."""
        from app.workers.clarion_brief_tasks import _build_google_scope_where

        where, params = _build_google_scope_where(["1234567890", "not-a-number"], [])
        assert where == "customer_id = ANY(:accounts)"
        assert params == {"accounts": [1234567890]}

    def test_google_drops_all_non_numeric_returns_false(self):
        """Edge case: all account ids are non-numeric → no usable
        predicate → FALSE."""
        from app.workers.clarion_brief_tasks import _build_google_scope_where

        where, params = _build_google_scope_where(["not-a-number"], [])
        assert where == "FALSE"


class TestMetaSnapshotFacilityScope:
    """`_meta_snapshot` skips when the facility has no Meta presence."""

    def test_returns_none_when_no_meta_scope(self):
        from app.workers.clarion_brief_tasks import _meta_snapshot

        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])

        db = MagicMock()
        result = _meta_snapshot(db, "org-1", "fac-1", resolver)
        assert result is None
        # No SQL ever ran — we bailed before the query.
        db.execute.assert_not_called()

    def test_runs_scoped_query_when_facility_has_meta(self):
        from app.workers.clarion_brief_tasks import _meta_snapshot

        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (["act-1"], [])

        db = MagicMock()
        # Two SELECTs: current window + prior window. Both return
        # `(spend, impressions, clicks)`.
        results = [
            (1500.0, 50000, 2000),   # current
            (1200.0, 40000, 1800),   # prior
        ]
        execute_calls = [MagicMock(), MagicMock()]
        execute_calls[0].fetchone.return_value = results[0]
        execute_calls[1].fetchone.return_value = results[1]
        db.execute.side_effect = execute_calls

        snapshot = _meta_snapshot(db, "org-1", "fac-1", resolver)
        assert snapshot is not None
        assert snapshot["module"] == "meta"
        assert snapshot["spend"] == 1500.0

        # The SQL that ran must include the account_id filter.
        sql = str(db.execute.call_args_list[0][0][0])
        assert "account_id = ANY(:accounts)" in sql


class TestGoogleSnapshotFacilityScope:
    """`_googleads_snapshot` skips when the facility has no Google presence."""

    def test_returns_none_when_no_google_scope(self):
        from app.workers.clarion_brief_tasks import _googleads_snapshot

        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])

        db = MagicMock()
        result = _googleads_snapshot(db, "org-1", "fac-1", resolver)
        assert result is None
        db.execute.assert_not_called()


class TestCtmSnapshotFacilityScope:
    """`_ctm_snapshot` filters by tracking_number list derived from the
    facility's CTM tracking numbers (Phase 4 rearchitect — facility_id
    no longer stamped on call_level_data, derived via resolver instead)."""

    def test_query_includes_tracking_number_filter(self):
        from app.workers.clarion_brief_tasks import _ctm_snapshot

        # First SELECT: current window. Second SELECT: prior window.
        current = MagicMock()
        current.fetchone.return_value = (10, 3, 1, 90.5)  # total, today, missed, avg
        prior = MagicMock()
        prior.fetchone.return_value = (8, 0)

        db = MagicMock()
        db.execute.side_effect = [current, prior]

        # _ctm_snapshot now resolves the facility's tracking numbers via
        # the resolver before issuing the raw-SQL window query. We patch
        # FacilityResolver.warm_for_org to return a mock that yields a
        # known list of phone numbers.
        from unittest.mock import patch
        with patch(
            "app.services.facility_resolver.FacilityResolver.warm_for_org"
        ) as mock_warm:
            mock_resolver = MagicMock()
            mock_resolver.get_facility_tracking_numbers.return_value = [
                "+18445551234",
                "+18445555678",
            ]
            mock_warm.return_value = mock_resolver

            snapshot = _ctm_snapshot(db, "org-1", "fac-1")

        assert snapshot is not None
        assert snapshot["calls_total"] == 10

        sql = str(db.execute.call_args_list[0][0][0])
        assert "tracking_number = ANY(:tracking_numbers)" in sql
        params = db.execute.call_args_list[0][0][1]
        assert params["tracking_numbers"] == ["+18445551234", "+18445555678"]
        # facility_id no longer in params
        assert "facility" not in params

    def test_returns_none_when_facility_has_no_tracking_numbers(self):
        """A facility with zero tracking numbers skips the CTM snapshot
        entirely (no DB hit, returns None)."""
        from app.workers.clarion_brief_tasks import _ctm_snapshot
        from unittest.mock import patch

        db = MagicMock()
        with patch(
            "app.services.facility_resolver.FacilityResolver.warm_for_org"
        ) as mock_warm:
            mock_resolver = MagicMock()
            mock_resolver.get_facility_tracking_numbers.return_value = []
            mock_warm.return_value = mock_resolver

            snapshot = _ctm_snapshot(db, "org-1", "fac-1")
        assert snapshot is None
        db.execute.assert_not_called()

    def test_returns_none_when_zero_calls(self):
        """Facility HAS tracking numbers but no calls landed in the window."""
        from app.workers.clarion_brief_tasks import _ctm_snapshot
        from unittest.mock import patch

        current = MagicMock()
        current.fetchone.return_value = (0, 0, 0, 0)
        db = MagicMock()
        db.execute.return_value = current

        with patch(
            "app.services.facility_resolver.FacilityResolver.warm_for_org"
        ) as mock_warm:
            mock_resolver = MagicMock()
            mock_resolver.get_facility_tracking_numbers.return_value = ["+18445551234"]
            mock_warm.return_value = mock_resolver

            snapshot = _ctm_snapshot(db, "org-1", "fac-1")
        assert snapshot is None


class TestGenerateModuleBriefsIteration:
    """Top-level task iterates org × facility × module."""

    @patch("app.workers.clarion_brief_tasks.get_unscoped_session")
    @patch("app.workers.clarion_brief_tasks._generate_for_org_facility_module")
    def test_returns_no_orgs_when_no_active_orgs(
        self, mock_gen, mock_get_session
    ):
        from app.workers.clarion_brief_tasks import generate_module_briefs

        db = MagicMock()
        db.execute.return_value.fetchall.return_value = []
        mock_get_session.return_value = db

        # generate_module_briefs is a Celery `@task(bind=True)` — the
        # underlying callable is `.run` (which Celery passes `self`
        # internally). Invoke it directly without an explicit `self`.
        result = generate_module_briefs.run()
        assert result == {"status": "no_orgs", "count": 0}
        mock_gen.assert_not_called()

    @patch("app.workers.clarion_brief_tasks.get_unscoped_session")
    @patch("app.workers.clarion_brief_tasks._generate_for_org_facility_module")
    def test_fans_out_to_each_org_facility_module(
        self, mock_gen, mock_get_session
    ):
        """Two orgs, two facilities each, three modules → 12 tasks."""
        from app.workers.clarion_brief_tasks import generate_module_briefs, _MODULES

        db = MagicMock()
        # First execute: list active orgs. Subsequent executes: facilities per org.
        def _execute_router(stmt, params=None):
            sql = str(stmt)
            result = MagicMock()
            if "FROM organizations" in sql:
                result.fetchall.return_value = [("org-a", "Org A"), ("org-b", "Org B")]
            elif "FROM facilities" in sql:
                # Same set of facilities for both orgs — sufficient to
                # confirm the per-org iteration shape.
                result.fetchall.return_value = [
                    ("fac-1", "Laguna"),
                    ("fac-2", "Phoenix"),
                ]
            else:
                result.fetchall.return_value = []
            return result
        db.execute.side_effect = _execute_router
        mock_get_session.return_value = db

        # Each fan-out task returns "generated" so we can count.
        mock_gen.return_value = "generated"

        # generate_module_briefs is a Celery `@task(bind=True)` — the
        # underlying callable is `.run` (which Celery passes `self`
        # internally). Invoke it directly without an explicit `self`.
        result = generate_module_briefs.run()

        # 2 orgs × 2 facilities × len(modules) generated tasks.
        expected = 2 * 2 * len(_MODULES)
        assert mock_gen.call_count == expected
        assert result["generated"] == expected

    @patch("app.workers.clarion_brief_tasks.get_unscoped_session")
    @patch("app.workers.clarion_brief_tasks._generate_for_org_facility_module")
    def test_skips_orgs_with_no_facilities(self, mock_gen, mock_get_session):
        """An org with no active facilities logs and is skipped — no
        tasks emitted, no exceptions raised."""
        from app.workers.clarion_brief_tasks import generate_module_briefs

        db = MagicMock()

        def _execute_router(stmt, params=None):
            sql = str(stmt)
            result = MagicMock()
            if "FROM organizations" in sql:
                result.fetchall.return_value = [("org-x", "Empty Org")]
            elif "FROM facilities" in sql:
                result.fetchall.return_value = []
            else:
                result.fetchall.return_value = []
            return result
        db.execute.side_effect = _execute_router
        mock_get_session.return_value = db

        # generate_module_briefs is a Celery `@task(bind=True)` — the
        # underlying callable is `.run` (which Celery passes `self`
        # internally). Invoke it directly without an explicit `self`.
        result = generate_module_briefs.run()
        assert result == {"status": "no_tasks", "count": 0}
        mock_gen.assert_not_called()


# ===========================================================================
# clarion_brief_tasks — insert path falls back without facility column
# ===========================================================================


class TestInsertBrief:
    """`_insert_brief` stamps facility_id directly on every insert."""

    def test_inserts_with_facility_column_on_happy_path(self):
        from app.workers.clarion_brief_tasks import _insert_brief

        db = MagicMock()
        now = datetime.now(timezone.utc)
        _insert_brief(
            db,
            org_id="org-1",
            facility_id="fac-1",
            module="meta",
            brief={"severity": "info", "headline": "h", "body": "b", "seed_question": "?"},
            now=now,
            expires_at=now,
            snapshot={"module": "meta"},
            headline_metric={"value": 1, "label": "x"},
        )
        # One INSERT call, includes the facility_id column in the SQL.
        sql = str(db.execute.call_args[0][0])
        assert "facility_id" in sql
        params = db.execute.call_args[0][1]
        assert params["facility"] == "fac-1"

    # The pre-migration fallback path was removed in commit d0f487b7 once
    # migration 224 added clarion_briefs.facility_id. _insert_brief now
    # has a single INSERT statement with facility_id stamped on every row.


# ===========================================================================
# command_center_api — empty payloads carry facility_scope
# ===========================================================================


class TestEmptyPayloads:
    """Empty-shell payloads must carry the same facility_scope shape so
    the frontend can render the active facility even before data lands."""

    def test_empty_state_of_business_includes_scope(self):
        from app.routes.command_center_api import _empty_state_of_business

        ctx = MagicMock()
        # Configure attributes explicitly — MagicMock(id=...) sets
        # constructor kwargs as attributes on the mock itself, not on
        # the child auto-mock that .id returns. Set attributes the long
        # way to defeat the auto-attribute behavior.
        facility = MagicMock()
        facility.id = "fac-1"
        facility.name = "Laguna"
        ctx.facility = facility
        ctx.facility_id = "fac-1"

        payload = _empty_state_of_business(facility_ctx=ctx)
        assert payload["facility_scope"] == {"id": "fac-1", "name": "Laguna"}

    def test_empty_state_of_business_handles_no_ctx(self):
        from app.routes.command_center_api import _empty_state_of_business

        payload = _empty_state_of_business(facility_ctx=None)
        assert payload["facility_scope"] is None


# ===========================================================================
# Backward-compat shim — _generate_for_org_module still works
# ===========================================================================


class TestBackwardCompatShim:
    """The deprecated `_generate_for_org_module` shim looks up the org's
    default facility and forwards to the per-facility helper."""

    @patch("app.workers.clarion_brief_tasks.get_unscoped_session")
    @patch("app.workers.clarion_brief_tasks._generate_for_org_facility_module")
    def test_resolves_default_facility_and_forwards(
        self, mock_per_fac, mock_get_session
    ):
        from app.workers.clarion_brief_tasks import _generate_for_org_module

        db = MagicMock()
        db.execute.return_value.fetchone.return_value = ("fac-default", "Default Facility")
        mock_get_session.return_value = db

        mock_per_fac.return_value = "generated"

        result = _generate_for_org_module("org-1", "Org Alpha", "meta")
        assert result == "generated"
        mock_per_fac.assert_called_once_with(
            "org-1", "Org Alpha", "fac-default", "Default Facility", "meta"
        )

    @patch("app.workers.clarion_brief_tasks.get_unscoped_session")
    @patch("app.workers.clarion_brief_tasks._generate_for_org_facility_module")
    def test_returns_skipped_when_no_default_facility(
        self, mock_per_fac, mock_get_session
    ):
        from app.workers.clarion_brief_tasks import _generate_for_org_module

        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        mock_get_session.return_value = db

        result = _generate_for_org_module("org-1", "Org Alpha", "meta")
        assert result == "skipped"
        mock_per_fac.assert_not_called()
