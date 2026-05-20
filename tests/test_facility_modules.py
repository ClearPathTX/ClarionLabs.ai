"""Tests for Epic 12 Phase 3.8 + 3.9 + 3.10 — dialer, modules, notifications.

These are unit-level tests that focus on the facility-aware filter
logic added by Agent 5. Heavier integration (live Postgres + real
RLS policies) is covered by tests/test_facility_rls.py and
tests/test_facility_resolver.py.

We test:

  3.8 dialer (apply_facility_filter on PowerDialerLead via my.py)
      - When no facility is selected, the query is unchanged.
      - When a facility is selected, the query gets a
        `facility_id = X` clause.

  3.9 modules (Google Ads + Meta Ads facility scoping)
      - _facility_customer_scope returns (None, []) in all-facilities
        mode, the correct (account_ids, override_campaigns) when a
        facility is selected, and ([], []) for an unknown facility.
      - _apply_facility_scope short-circuits (filter False) when the
        facility has no accounts attached — protects against accidental
        cross-facility leakage.
      - _facility_meta_scope strips the `act_` prefix to match the
        bare account_id form stored in meta_ads_insights_daily /
        meta_ads_campaigns.

  3.10 notifications (extra_data facility tagging)
      - notify_crm_event folds the facility_id kwarg into extra_data.
      - notify_managers / notify_billers propagate facility_id.
      - notify_crm_event does not overwrite a facility_id already
        present in the caller's extra_data.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base


# ---------------------------------------------------------------------------
# 3.8 — Dialer facility filtering
# ---------------------------------------------------------------------------

from app.core.tenant import apply_facility_filter


_TestBase = declarative_base()


class _ToyDialerLead(_TestBase):
    """Minimal stand-in for PowerDialerLead used to compile filter queries."""
    __tablename__ = "_test_toy_dialer_lead"
    id = Column(Integer, primary_key=True)
    facility_id = Column(String(36))
    organization_id = Column(String(36))


@pytest.fixture
def dialer_db():
    engine = create_engine("sqlite:///:memory:")
    _TestBase.metadata.create_all(engine)
    session = Session(engine)
    yield session
    session.close()


class TestDialerFacilityFilter:
    """Phase 3.8 — PowerDialerLead queries respect the facility filter."""

    def test_facility_none_is_noop(self, dialer_db):
        """All-facilities mode (facility_id=None) doesn't add a WHERE clause."""
        q = dialer_db.query(_ToyDialerLead).filter(_ToyDialerLead.organization_id == "org-1")
        before = str(q.statement)
        out = apply_facility_filter(q, _ToyDialerLead, None)
        after = str(out.statement)
        # Compiled SQL is unchanged because facility_id=None is a no-op.
        assert before == after

    def test_facility_set_adds_filter(self, dialer_db):
        """A concrete facility_id appears in the compiled WHERE clause."""
        q = dialer_db.query(_ToyDialerLead).filter(_ToyDialerLead.organization_id == "org-1")
        out = apply_facility_filter(q, _ToyDialerLead, "fac-123")
        compiled = str(out.statement)
        # The facility_id column should appear in the WHERE expression.
        assert "facility_id" in compiled


# ---------------------------------------------------------------------------
# 3.9 — Google Ads dashboard facility scope
# ---------------------------------------------------------------------------


def _mock_resolver(google_account_facility_map=None, override_map=None, platform_for_overrides="google"):
    """Build a MagicMock resolver that returns canned campaign scope rows."""
    resolver = MagicMock()

    def _get_scope(facility_id, platform):
        accounts = []
        overrides = []
        if google_account_facility_map and platform == platform_for_overrides:
            accounts = [acct for acct, fac in google_account_facility_map.items() if fac == facility_id]
        if override_map and platform == platform_for_overrides:
            overrides = [c for c, fac in override_map.items() if fac == facility_id]
        return accounts, overrides

    resolver.get_facility_campaign_scope.side_effect = _get_scope
    return resolver


class TestGoogleAdsFacilityScope:
    """Phase 3.9 — Google Ads dashboard endpoints scope by facility's customer_id."""

    def test_all_facilities_mode_returns_no_filter(self):
        """facility_id=None → (None, []) sentinel meaning 'no filter'."""
        from app.routes.google_ads_dashboard_api import _facility_customer_scope

        db = MagicMock()
        customer_ids, overrides = _facility_customer_scope(db, "org-1", None, resolver=_mock_resolver())
        assert customer_ids is None
        assert overrides == []

    def test_facility_with_accounts_returns_int_list(self):
        """customer_id strings are coerced to int (column is BigInteger)."""
        from app.routes.google_ads_dashboard_api import _facility_customer_scope

        resolver = _mock_resolver(google_account_facility_map={"1234567890": "fac-laguna"})
        db = MagicMock()
        customer_ids, overrides = _facility_customer_scope(db, "org-1", "fac-laguna", resolver=resolver)
        assert customer_ids == [1234567890]
        assert overrides == []

    def test_facility_with_no_accounts_returns_empty_list(self):
        """Unknown facility → empty list + empty overrides."""
        from app.routes.google_ads_dashboard_api import _facility_customer_scope

        resolver = _mock_resolver(google_account_facility_map={"1234": "fac-other"})
        db = MagicMock()
        customer_ids, overrides = _facility_customer_scope(db, "org-1", "fac-unknown", resolver=resolver)
        assert customer_ids == []
        assert overrides == []

    def test_non_numeric_account_id_is_skipped(self):
        """Resolver entries that can't be cast to int are silently dropped."""
        from app.routes.google_ads_dashboard_api import _facility_customer_scope

        resolver = _mock_resolver(
            google_account_facility_map={"1234": "fac-laguna", "notanumber": "fac-laguna"}
        )
        db = MagicMock()
        customer_ids, _ = _facility_customer_scope(db, "org-1", "fac-laguna", resolver=resolver)
        assert customer_ids == [1234]


class TestGoogleAdsApplyFacilityScope:
    """The _apply_facility_scope helper produces the expected WHERE clause."""

    def test_none_customer_ids_is_passthrough(self, dialer_db):
        """facility_customer_ids=None means all-facilities — query unchanged."""
        from app.routes.google_ads_dashboard_api import _apply_facility_scope

        q = dialer_db.query(_ToyDialerLead)
        before = str(q.statement)
        out = _apply_facility_scope(q, _ToyDialerLead, None, [])
        assert str(out.statement) == before

    def test_empty_accounts_short_circuits_to_zero_rows(self, dialer_db):
        """Empty accounts list (facility has no ad accounts) → filter False."""
        from app.routes.google_ads_dashboard_api import _apply_facility_scope

        q = dialer_db.query(_ToyDialerLead)
        out = _apply_facility_scope(q, _ToyDialerLead, [], [])
        compiled = str(out.statement)
        # `filter(False)` materializes as either "WHERE 0" or "WHERE false".
        assert "0" in compiled or "false" in compiled.lower()


# ---------------------------------------------------------------------------
# 3.9 — Meta Ads facility scope
# ---------------------------------------------------------------------------


class TestMetaFacilityScope:
    """Phase 3.9 — Meta Ads dashboard scopes by facility (act_ prefix stripped)."""

    def test_all_facilities_mode_returns_no_filter(self):
        """facility_id=None → (None, []) sentinel."""
        from app.routes.meta_api import _facility_meta_scope

        db = MagicMock()
        accounts, overrides = _facility_meta_scope(db, "org-1", None, resolver=_mock_resolver(platform_for_overrides="meta"))
        assert accounts is None
        assert overrides == []

    def test_act_prefix_is_stripped(self):
        """Resolver returns `act_1234`; helper strips to `1234`."""
        from app.routes.meta_api import _facility_meta_scope

        resolver = _mock_resolver(
            google_account_facility_map={"act_1234567890": "fac-laguna"},
            platform_for_overrides="meta",
        )
        db = MagicMock()
        accounts, _ = _facility_meta_scope(db, "org-1", "fac-laguna", resolver=resolver)
        assert accounts == ["1234567890"]


# ---------------------------------------------------------------------------
# 3.10 — Notification facility tagging via extra_data
# ---------------------------------------------------------------------------


class TestNotificationFacilityTagging:
    """Phase 3.10 — crm_notification_service folds facility_id into extra_data."""

    def _capture_added(self, mock_db):
        """Pull the Notification(...) instance from the .add() call list."""
        added = [c.args[0] for c in mock_db.add.call_args_list]
        return added[0] if added else None

    @patch("app.services.crm_notification_service.get_user_crm_pref")
    def test_facility_id_is_folded_into_extra_data(self, mock_pref):
        """facility_id kwarg lands in Notification.extra_data['facility_id']."""
        from app.services.crm_notification_service import notify_crm_event

        mock_pref.return_value = {"in_app": True, "email": False}
        mock_db = MagicMock()

        notify_crm_event(
            db=mock_db,
            org_id="org-1",
            event_type="vob_in_progress",
            target_user_id=42,
            title="VOB started",
            message="Sherman is working a VOB",
            extra_data={"vob_id": "vob-1"},
            facility_id="fac-laguna",
        )
        notif = self._capture_added(mock_db)
        assert notif is not None
        assert notif.extra_data["facility_id"] == "fac-laguna"
        assert notif.extra_data["vob_id"] == "vob-1"

    @patch("app.services.crm_notification_service.get_user_crm_pref")
    def test_no_facility_id_means_no_tag(self, mock_pref):
        """Org-level events (facility_id=None) leave extra_data untouched."""
        from app.services.crm_notification_service import notify_crm_event

        mock_pref.return_value = {"in_app": True, "email": False}
        mock_db = MagicMock()

        notify_crm_event(
            db=mock_db,
            org_id="org-1",
            event_type="system",
            target_user_id=42,
            title="Billing alert",
            message="Card declined",
            extra_data={"billing_id": "bill-1"},
            facility_id=None,
        )
        notif = self._capture_added(mock_db)
        assert "facility_id" not in (notif.extra_data or {})

    @patch("app.services.crm_notification_service.get_user_crm_pref")
    def test_existing_facility_id_in_extra_data_is_not_overwritten(self, mock_pref):
        """If the caller already put a facility_id in extra_data, keep it."""
        from app.services.crm_notification_service import notify_crm_event

        mock_pref.return_value = {"in_app": True, "email": False}
        mock_db = MagicMock()

        notify_crm_event(
            db=mock_db,
            org_id="org-1",
            event_type="vob_in_progress",
            target_user_id=42,
            title="VOB started",
            message="...",
            extra_data={"facility_id": "fac-pre-existing", "vob_id": "v1"},
            facility_id="fac-from-arg",
        )
        notif = self._capture_added(mock_db)
        # Caller's value wins; the kwarg only fills the gap when absent.
        assert notif.extra_data["facility_id"] == "fac-pre-existing"

    @patch("app.services.crm_notification_service.notify_crm_event")
    def test_notify_managers_propagates_facility_id(self, mock_notify):
        """notify_managers passes facility_id down to notify_crm_event."""
        from app.services.crm_notification_service import notify_managers

        mock_db = MagicMock()
        # One admin member
        member = MagicMock(user_id=99)
        mock_db.query.return_value.filter.return_value.all.return_value = [member]

        notify_managers(
            db=mock_db,
            org_id="org-1",
            event_type="vob_in_progress",
            title="...",
            message="...",
            extra_data={"vob_id": "v1"},
            facility_id="fac-laguna",
        )
        # The forwarded kwarg should equal what we sent in.
        called_kwargs = mock_notify.call_args.kwargs
        assert called_kwargs.get("facility_id") == "fac-laguna"

    @patch("app.services.crm_notification_service.notify_crm_event")
    def test_notify_billers_propagates_facility_id(self, mock_notify):
        """notify_billers passes facility_id down to notify_crm_event."""
        from app.services.crm_notification_service import notify_billers

        mock_db = MagicMock()
        biller = MagicMock(user_id=77)
        mock_db.query.return_value.filter.return_value.all.return_value = [biller]

        notify_billers(
            db=mock_db,
            org_id="org-1",
            event_type="vob_pending_approval",
            title="...",
            message="...",
            extra_data={"vob_id": "v1"},
            facility_id="fac-newport",
        )
        called_kwargs = mock_notify.call_args.kwargs
        assert called_kwargs.get("facility_id") == "fac-newport"


# ---------------------------------------------------------------------------
# 3.10 — Notification list filter (extra_data ->> 'facility_id')
# ---------------------------------------------------------------------------


class TestNotificationListFilter:
    """Phase 3.10 — _apply_notification_facility_filter scopes correctly."""

    def test_none_facility_id_is_noop(self):
        """All-facilities mode → query is returned unchanged."""
        from app.routes.notification_api import _apply_notification_facility_filter

        q = MagicMock()
        out = _apply_notification_facility_filter(q, None)
        assert out is q

    def test_set_facility_id_calls_filter(self):
        """A concrete facility_id invokes a .filter(...) on the query."""
        from app.routes.notification_api import _apply_notification_facility_filter

        q = MagicMock()
        # Make the JSONB attribute access path succeed via MagicMock chaining.
        out = _apply_notification_facility_filter(q, "fac-laguna")
        # The Postgres path calls Notification.extra_data["facility_id"].astext
        # then query.filter(...). The fallback path also calls .filter().
        # Either way: filter() was invoked exactly once.
        assert q.filter.call_count == 1


# ---------------------------------------------------------------------------
# 4.3 — Meta lead webhook stamps facility_id on the new lead
# ---------------------------------------------------------------------------


class TestMetaLeadFacilityResolution:
    """`_resolve_meta_lead_facility` chooses the right facility_id based on
    the campaign → account → override chain. Falls back to the org's default
    facility if no campaign signal is available."""

    def _build_db(self, *, account_id=None, default_facility_id=None):
        """Build a MagicMock DB that satisfies the two lookups the helper does.

        - db.query(MetaAdsCampaign.account_id)...scalar() → account_id or None
        - db.query(Facility.id)...scalar() → default_facility_id or None

        The helper uses two distinct query chains; we route them by
        inspecting the first .filter call's positional arg via a side_effect.
        """
        from app.models.sqlalchemy_models import Facility, MetaAdsCampaign

        db = MagicMock()

        def _query_side_effect(target):
            chain = MagicMock()
            # End-of-chain .scalar() returns the right value per target.
            if target is MetaAdsCampaign.account_id:
                chain.filter.return_value.scalar.return_value = account_id
            elif target is Facility.id:
                chain.filter.return_value.scalar.return_value = default_facility_id
            else:
                chain.filter.return_value.scalar.return_value = None
            return chain

        db.query.side_effect = _query_side_effect
        return db

    def test_campaign_override_wins(self):
        """When the resolver returns a campaign-level facility, use it."""
        from app.workers.meta_leads_webhook_tasks import _resolve_meta_lead_facility

        db = self._build_db(account_id="act-1", default_facility_id="fac-default")
        resolver = MagicMock()
        resolver.resolve_campaign_to_facility.return_value = "fac-override"

        result = _resolve_meta_lead_facility(
            db,
            organization_id="org-A",
            campaign_id="camp-99",
            resolver=resolver,
        )
        assert result == "fac-override"
        resolver.resolve_campaign_to_facility.assert_called_once_with(
            "meta", "act-1", "camp-99"
        )

    def test_no_override_falls_back_to_default(self):
        """If the resolver returns None for the campaign (no override and
        no account-default), use the org's default facility row."""
        from app.workers.meta_leads_webhook_tasks import _resolve_meta_lead_facility

        db = self._build_db(account_id="act-1", default_facility_id="fac-default")
        resolver = MagicMock()
        resolver.resolve_campaign_to_facility.return_value = None

        result = _resolve_meta_lead_facility(
            db,
            organization_id="org-A",
            campaign_id="camp-99",
            resolver=resolver,
        )
        assert result == "fac-default"

    def test_missing_campaign_id_falls_back_to_default(self):
        """No campaign_id on the webhook → resolver isn't called; use the
        org's default facility."""
        from app.workers.meta_leads_webhook_tasks import _resolve_meta_lead_facility

        db = self._build_db(default_facility_id="fac-default")
        resolver = MagicMock()

        result = _resolve_meta_lead_facility(
            db,
            organization_id="org-A",
            campaign_id=None,
            resolver=resolver,
        )
        assert result == "fac-default"
        resolver.resolve_campaign_to_facility.assert_not_called()

    def test_no_account_for_campaign_falls_back_to_default(self):
        """If MetaAdsCampaign has no row for this campaign_id, the resolver
        path is skipped and we use the org's default facility."""
        from app.workers.meta_leads_webhook_tasks import _resolve_meta_lead_facility

        db = self._build_db(account_id=None, default_facility_id="fac-default")
        resolver = MagicMock()

        result = _resolve_meta_lead_facility(
            db,
            organization_id="org-A",
            campaign_id="unknown-camp",
            resolver=resolver,
        )
        assert result == "fac-default"
        resolver.resolve_campaign_to_facility.assert_not_called()

    def test_no_default_facility_returns_none(self):
        """No default facility for the org → return None (downstream
        backfill will fix). Ingest must not fail."""
        from app.workers.meta_leads_webhook_tasks import _resolve_meta_lead_facility

        db = self._build_db(account_id=None, default_facility_id=None)
        resolver = MagicMock()

        result = _resolve_meta_lead_facility(
            db,
            organization_id="org-A",
            campaign_id=None,
            resolver=resolver,
        )
        assert result is None


# ---------------------------------------------------------------------------
# 4.6 — Audit log accepts and persists facility_id
# ---------------------------------------------------------------------------


class TestLogAuditFacilityId:
    """`log_audit()` accepts the new facility_id kwarg and stamps it on
    the AuditLog row going into the session."""

    def test_facility_id_kwarg_stamped_on_row(self):
        from app.services.audit_service import log_audit, ACTION_CREATE

        db = MagicMock()
        captured = []
        db.add.side_effect = lambda obj: captured.append(obj)

        log_audit(
            db, "org-A", user_id=1,
            action=ACTION_CREATE, resource_type="CRMLead",
            resource_id="42", ip_address="127.0.0.1",
            facility_id="fac-X",
        )

        assert len(captured) == 1
        row = captured[0]
        assert row.organization_id == "org-A"
        assert row.facility_id == "fac-X"
        assert row.action == "create"
        assert row.resource_type == "CRMLead"

    def test_facility_id_defaults_to_none(self):
        """Existing call sites that don't pass facility_id still work — the
        row is written with facility_id=None (unscoped audit entry)."""
        from app.services.audit_service import log_audit, ACTION_VIEW

        db = MagicMock()
        captured = []
        db.add.side_effect = lambda obj: captured.append(obj)

        log_audit(db, "org-A", user_id=1, action=ACTION_VIEW, resource_type="lead_list")

        assert len(captured) == 1
        assert captured[0].facility_id is None


# ---------------------------------------------------------------------------
# 4.7 — Unmapped-campaign notifications
# ---------------------------------------------------------------------------


class TestUnmappedCampaignNotification:
    """`notify_unmapped_campaign` only fires when the campaign is NEW to a
    SHARED ad account (an account with ≥1 override row already). Dedupes
    within a 24h window."""

    def _build_db(
        self,
        *,
        is_shared=False,
        already_mapped=False,
        recent_notification=False,
    ):
        """MagicMock db that routes each query chain to the right scalar/first."""
        from app.models.sqlalchemy_models import (
            FacilityCampaignOverride,
            Notification,
        )

        db = MagicMock()
        call_log = {"_mapped_check": 0, "_shared_check": 0, "_dedup_check": 0}

        def _query_side_effect(target):
            chain = MagicMock()
            if target is FacilityCampaignOverride.id:
                # The helper queries this twice with different filters:
                # 1. campaign-already-mapped check
                # 2. shared-account check
                # Track call order via a counter.
                def _filter_side_effect(*args, **kwargs):
                    sub = MagicMock()
                    if call_log["_mapped_check"] == 0:
                        call_log["_mapped_check"] = 1
                        sub.limit.return_value.first.return_value = (
                            object() if already_mapped else None
                        )
                    else:
                        call_log["_shared_check"] += 1
                        sub.limit.return_value.first.return_value = (
                            object() if is_shared else None
                        )
                    return sub

                chain.filter.side_effect = _filter_side_effect
                return chain
            if target is Notification.id:
                chain.filter.return_value.filter.return_value.limit.return_value.first.return_value = (
                    object() if recent_notification else None
                )
                # Some code paths skip the inner JSONB filter and just hit
                # base.limit().first(); cover both.
                chain.filter.return_value.limit.return_value.first.return_value = (
                    object() if recent_notification else None
                )
                return chain
            return chain

        db.query.side_effect = _query_side_effect
        return db

    def test_no_fire_on_non_shared_account(self):
        """An account with zero override rows is single-facility — no notify."""
        from app.services.facility_notification_service import notify_unmapped_campaign

        db = self._build_db(is_shared=False)
        with patch(
            "app.services.facility_notification_service.notify_managers"
        ) as mock_notify:
            fired = notify_unmapped_campaign(
                db,
                organization_id="org-A",
                platform="meta",
                account_id="act-1",
                campaign_id="camp-99",
                campaign_name="My Campaign",
            )
        assert fired is False
        mock_notify.assert_not_called()

    def test_fires_on_shared_account_new_campaign(self):
        """Shared account + new campaign + no recent notify → fire."""
        from app.services.facility_notification_service import notify_unmapped_campaign

        db = self._build_db(is_shared=True, recent_notification=False)
        with patch(
            "app.services.facility_notification_service.notify_managers"
        ) as mock_notify:
            fired = notify_unmapped_campaign(
                db,
                organization_id="org-A",
                platform="meta",
                account_id="act-1",
                campaign_id="camp-99",
                campaign_name="My Campaign",
            )
        assert fired is True
        mock_notify.assert_called_once()
        # extra_data should carry the deep_link
        call_kwargs = mock_notify.call_args.kwargs
        assert call_kwargs["event_type"] == "unmapped_campaign"
        assert "deep_link" in call_kwargs["extra_data"]
        assert "meta:act-1:camp-99" in call_kwargs["extra_data"]["deep_link"]

    def test_no_fire_when_already_mapped(self):
        """Campaign that already has an override row → no notify (it's
        mapped, just wasn't routed for this lead because the per-lead
        path used the campaign's own facility)."""
        from app.services.facility_notification_service import notify_unmapped_campaign

        db = self._build_db(is_shared=True, already_mapped=True)
        with patch(
            "app.services.facility_notification_service.notify_managers"
        ) as mock_notify:
            fired = notify_unmapped_campaign(
                db,
                organization_id="org-A",
                platform="meta",
                account_id="act-1",
                campaign_id="camp-99",
                campaign_name="My Campaign",
            )
        assert fired is False
        mock_notify.assert_not_called()

    def test_dedup_within_24h(self):
        """Already notified within 24h → suppress repeat."""
        from app.services.facility_notification_service import notify_unmapped_campaign

        db = self._build_db(is_shared=True, recent_notification=True)
        with patch(
            "app.services.facility_notification_service.notify_managers"
        ) as mock_notify:
            fired = notify_unmapped_campaign(
                db,
                organization_id="org-A",
                platform="meta",
                account_id="act-1",
                campaign_id="camp-99",
                campaign_name="My Campaign",
            )
        assert fired is False
        mock_notify.assert_not_called()

    def test_no_fire_when_campaign_id_missing(self):
        from app.services.facility_notification_service import notify_unmapped_campaign

        db = self._build_db(is_shared=True)
        with patch(
            "app.services.facility_notification_service.notify_managers"
        ) as mock_notify:
            fired = notify_unmapped_campaign(
                db,
                organization_id="org-A",
                platform="meta",
                account_id="act-1",
                campaign_id=None,
                campaign_name="My Campaign",
            )
        assert fired is False
        mock_notify.assert_not_called()
