"""Epic 12 Phase 3.3 — facility scoping in analyst tool handlers.

These tests verify the wiring between ``AnalystToolExecutor`` and the
``FacilityResolver`` service: that handlers ask the resolver for the right
scope, forward it correctly to the downstream data fetchers, and degrade
to all-facilities behavior when ``facility_id is None``.

The handlers are exercised against MagicMock resolvers + MagicMock data
fetchers so the tests never touch the live DB. Each test asserts the
arguments handed to the fetcher rather than the fetcher's internal SQL,
which keeps the contract tight without coupling to mixin internals.

The tests use sync ``asyncio.run(...)`` wrappers (rather than
``@pytest.mark.asyncio``) so they pass even when pytest-asyncio is not
installed in the runner image. This makes the contract-level tests
runnable in a wider set of environments than the full integration
fixtures.
"""
from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# Set required environment defaults BEFORE importing app.* so Settings()
# validation doesn't blow up on missing secrets in CI.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_facility_tools_only")
os.environ.setdefault("ANTHROPIC_API_KEY", "test_anthropic_key")

_THIS_DIR = os.path.dirname(__file__)
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.llm.analyst_tools import AnalystToolExecutor  # noqa: E402


ORG_ID = "00000000-0000-0000-0000-000000000001"
FACILITY_ID = "11111111-1111-1111-1111-111111111111"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_db():
    """A MagicMock DB; ``.query(...).filter(...).first()`` chain works
    cleanly. Individual tests override specific query results when needed.
    """
    return MagicMock()


@pytest.fixture
def mock_resolver():
    """A MagicMock FacilityResolver. Tests configure
    ``get_facility_campaign_scope`` / ``get_facility_lead_source_scope``
    return values per case.
    """
    r = MagicMock()
    r.get_facility_campaign_scope.return_value = ([], [])
    r.get_facility_lead_source_scope.return_value = []
    return r


def _build_executor(
    db,
    facility_id=None,
    resolver=None,
    is_rep_admin: bool = True,
) -> AnalystToolExecutor:
    return AnalystToolExecutor(
        db=db,
        organization_id=ORG_ID,
        user_id=1,
        accessible_meta_accounts=["act_default_1", "act_default_2"],
        user_type="saas",
        is_rep_admin=is_rep_admin,
        org_timezone="America/New_York",
        facility_id=facility_id,
        resolver=resolver,
    )


def _run(coro):
    """Helper to run an async coroutine inside a sync test."""
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Google Ads handler
# ---------------------------------------------------------------------------


def test_google_ads_facility_id_set_passes_default_accounts_to_fetcher(
    mock_db, mock_resolver
):
    """facility_id set + default accounts → fetcher receives those as
    customer_ids, override list normalized to None when empty."""
    mock_resolver.get_facility_campaign_scope.return_value = (
        ["100", "200"], []
    )

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = AsyncMock(
        return_value={"summary": {"total_spend": 1234}}
    )
    executor._google_fetcher = mock_fetcher

    _run(executor._handle_google_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_called_once_with(
        FACILITY_ID, "google"
    )
    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["customer_ids"] == ["100", "200"]
    assert kwargs["override_campaign_ids"] is None


def test_google_ads_facility_id_none_falls_back_to_all_org_accounts(
    mock_db, mock_resolver
):
    """All-facilities mode: resolver NOT consulted; org's full account
    list flows through from ``_get_org_google_customer_ids``."""
    org_account_rows = [(1001,), (1002,), (1003,)]
    mock_db.query.return_value.filter.return_value.all.return_value = (
        org_account_rows
    )

    executor = _build_executor(mock_db, facility_id=None, resolver=mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = AsyncMock(return_value={"summary": {}})
    executor._google_fetcher = mock_fetcher

    _run(executor._handle_google_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_not_called()
    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["customer_ids"] == ["1001", "1002", "1003"]
    assert kwargs["override_campaign_ids"] is None


def test_google_ads_shared_account_override_campaigns_only(
    mock_db, mock_resolver
):
    """Shared-account scenario: facility owns 0 whole accounts but does
    own override campaigns. customer_ids None, override_campaign_ids set."""
    mock_resolver.get_facility_campaign_scope.return_value = (
        [], ["111", "222"]
    )

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = AsyncMock(return_value={"summary": {}})
    executor._google_fetcher = mock_fetcher

    _run(executor._handle_google_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["customer_ids"] is None
    assert kwargs["override_campaign_ids"] == ["111", "222"]


# ---------------------------------------------------------------------------
# Meta Ads handler
# ---------------------------------------------------------------------------


def test_meta_ads_facility_id_set_passes_default_accounts_to_fetcher(
    mock_db, mock_resolver
):
    mock_resolver.get_facility_campaign_scope.return_value = (
        ["act_aaa", "act_bbb"], []
    )

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = MagicMock(
        return_value={"summary": {"reach": 9000}}
    )
    executor._meta_fetcher = mock_fetcher

    _run(executor._handle_meta_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_called_once_with(
        FACILITY_ID, "meta"
    )
    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["account_ids"] == ["act_aaa", "act_bbb"]
    assert kwargs["override_campaign_ids"] is None


def test_meta_ads_facility_id_none_uses_accessible_meta_accounts(
    mock_db, mock_resolver
):
    """Legacy preservation: all-facilities mode forwards the route's
    accessible_meta_accounts list — no resolver call."""
    executor = _build_executor(mock_db, facility_id=None, resolver=mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = MagicMock(return_value={"summary": {}})
    executor._meta_fetcher = mock_fetcher

    _run(executor._handle_meta_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_not_called()
    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["account_ids"] == ["act_default_1", "act_default_2"]
    assert kwargs["override_campaign_ids"] is None


def test_meta_ads_shared_account_override_campaigns_only(
    mock_db, mock_resolver
):
    mock_resolver.get_facility_campaign_scope.return_value = (
        [], ["c_777", "c_888"]
    )

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_data = MagicMock(return_value={"summary": {}})
    executor._meta_fetcher = mock_fetcher

    _run(executor._handle_meta_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    kwargs = mock_fetcher.fetch_comprehensive_data.call_args.kwargs
    assert kwargs["account_ids"] is None
    assert kwargs["override_campaign_ids"] == ["c_777", "c_888"]


# ---------------------------------------------------------------------------
# GA4 handler
# ---------------------------------------------------------------------------


def test_ga4_facility_scoped_uses_resolver_default_accounts(
    mock_db, mock_resolver
):
    """GA4 only consumes the default-accounts side of facility scope —
    overrides are dropped because GA4 has no campaign_id granularity."""
    mock_resolver.get_facility_campaign_scope.return_value = (
        ["555", "666"], []
    )

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_ga4_data = MagicMock(return_value={})
    executor._ga4_fetcher = mock_fetcher

    _run(executor._handle_ga4(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_called_once_with(
        FACILITY_ID, "google"
    )
    kwargs = mock_fetcher.fetch_comprehensive_ga4_data.call_args.kwargs
    assert kwargs["customer_ids"] == [555, 666]


def test_ga4_all_facilities_falls_back_to_org_accounts(
    mock_db, mock_resolver
):
    mock_db.query.return_value.filter.return_value.all.return_value = [
        (900,), (901,)
    ]

    executor = _build_executor(mock_db, facility_id=None, resolver=mock_resolver)
    mock_fetcher = MagicMock()
    mock_fetcher.fetch_comprehensive_ga4_data = MagicMock(return_value={})
    executor._ga4_fetcher = mock_fetcher

    _run(executor._handle_ga4(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    mock_resolver.get_facility_campaign_scope.assert_not_called()
    kwargs = mock_fetcher.fetch_comprehensive_ga4_data.call_args.kwargs
    assert kwargs["customer_ids"] == [900, 901]


# ---------------------------------------------------------------------------
# Salesforce handler
# ---------------------------------------------------------------------------


def test_salesforce_includes_facility_lead_source_scope_when_set(
    mock_db, mock_resolver
):
    """SF row-level facility filtering is deferred (tracked under Epic 12
    Phase 4). The handler must still surface the resolver's lead-source
    scope so it flows into the data envelope and data_summary footer."""
    mock_resolver.get_facility_lead_source_scope.return_value = [
        ("Google Ads - Laguna", None, None),
        ("Web Form", "utm_source", "laguna_promo"),
    ]
    mock_db.query.return_value.scalar.return_value = True  # org has SF data

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    # Stub sf_context to bypass DB read.
    executor._sf_context = MagicMock(
        source_groups={},
        lead_value_to_funnel={},
        opp_value_to_funnel={},
        source_value_to_group={},
        source_group_labels={},
    )
    # Stub the google_fetcher methods used by data_sections.
    fake_google = MagicMock()
    fake_google.fetch_salesforce_funnel = AsyncMock(return_value={})
    fake_google.fetch_salesforce_source_breakdown = AsyncMock(return_value={})
    executor._google_fetcher = fake_google

    _run(executor._handle_salesforce(
        {
            "start_date": "2026-05-01",
            "end_date": "2026-05-10",
            "data_sections": ["funnel", "source_breakdown"],
        }
    ))

    mock_resolver.get_facility_lead_source_scope.assert_called_once_with(
        FACILITY_ID
    )
    assert executor.raw_tool_outputs, "expected raw_tool_outputs captured"
    captured = executor.raw_tool_outputs[-1]["data"]
    assert "facility_lead_source_scope" in captured
    assert len(captured["facility_lead_source_scope"]) == 2


def test_salesforce_no_lead_source_scope_when_all_facilities(
    mock_db, mock_resolver
):
    mock_db.query.return_value.scalar.return_value = True

    executor = _build_executor(mock_db, facility_id=None, resolver=mock_resolver)
    executor._sf_context = MagicMock(
        source_groups={},
        lead_value_to_funnel={},
        opp_value_to_funnel={},
        source_value_to_group={},
        source_group_labels={},
    )
    fake_google = MagicMock()
    fake_google.fetch_salesforce_funnel = AsyncMock(return_value={})
    fake_google.fetch_salesforce_source_breakdown = AsyncMock(return_value={})
    executor._google_fetcher = fake_google

    _run(executor._handle_salesforce(
        {
            "start_date": "2026-05-01",
            "end_date": "2026-05-10",
            "data_sections": ["funnel"],
        }
    ))

    mock_resolver.get_facility_lead_source_scope.assert_not_called()
    captured = executor.raw_tool_outputs[-1]["data"]
    assert "facility_lead_source_scope" not in captured


# ---------------------------------------------------------------------------
# get_available_ad_accounts handler
# ---------------------------------------------------------------------------


def test_get_ad_accounts_facility_scoped_filters_by_facility_id(
    mock_db, mock_resolver
):
    """Facility-scoped: account query filters by facility_id, and override
    campaigns from the resolver appear in the rendered output."""
    google_row = MagicMock(
        customer_id=12345, customer_name="Laguna Beach Ads"
    )
    meta_row = MagicMock(account_id="act_555", account_name="Laguna Beach FB")

    # Facility-scoped path adds an extra .filter() call before .all(), so
    # the chain is query().filter().filter().all(). Wire side_effect on the
    # innermost .all().
    chain = mock_db.query.return_value.filter.return_value.filter.return_value
    chain.all.side_effect = [[google_row], [meta_row]]

    mock_resolver.get_facility_campaign_scope.side_effect = [
        ([], ["ovrd_g_1"]),
        ([], []),
    ]

    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver)
    out = _run(executor._handle_get_ad_accounts({}))

    assert "Laguna Beach Ads" in out
    assert "Laguna Beach FB" in out
    assert "Cross-account Google campaigns" in out
    assert mock_resolver.get_facility_campaign_scope.call_count == 2


def test_get_ad_accounts_all_facilities_no_facility_filter(
    mock_db, mock_resolver
):
    google_row = MagicMock(customer_id=999, customer_name="All Org Account")
    mock_db.query.return_value.filter.return_value.all.side_effect = [
        [google_row], [],
    ]

    executor = _build_executor(mock_db, facility_id=None, resolver=mock_resolver)
    out = _run(executor._handle_get_ad_accounts({}))

    assert "All Org Account" in out
    mock_resolver.get_facility_campaign_scope.assert_not_called()


# ---------------------------------------------------------------------------
# Dialer analytics handler
# ---------------------------------------------------------------------------


def test_dialer_analytics_emits_active_facility_id_when_breakdown_section(
    mock_db, mock_resolver
):
    """Dialer service hasn't been extended to accept facility_id yet
    (Phase 4 follow-up), but the handler surfaces the active facility in
    the payload so the LLM + downstream renderers can highlight it."""
    executor = _build_executor(mock_db, FACILITY_ID, mock_resolver, is_rep_admin=True)

    with patch(
        "app.services.dialer_analytics_service.get_facility_breakdown"
    ) as breakdown_mock:
        breakdown_mock.return_value = [{"facility_name": "Laguna", "calls": 100}]
        _run(executor._handle_dialer_analytics(
            {
                "start_date": "2026-05-01",
                "end_date": "2026-05-10",
                "focus": ["facility_breakdown"],
            }
        ))

    captured = executor.raw_tool_outputs[-1]["data"]
    assert captured.get("active_facility_id") == FACILITY_ID


def test_dialer_analytics_no_facility_no_active_marker(
    mock_db, mock_resolver
):
    executor = _build_executor(
        mock_db, facility_id=None, resolver=mock_resolver, is_rep_admin=True
    )

    with patch(
        "app.services.dialer_analytics_service.get_facility_breakdown"
    ) as breakdown_mock:
        breakdown_mock.return_value = []
        _run(executor._handle_dialer_analytics(
            {
                "start_date": "2026-05-01",
                "end_date": "2026-05-10",
                "focus": ["facility_breakdown"],
            }
        ))

    captured = executor.raw_tool_outputs[-1]["data"]
    assert "active_facility_id" not in captured


# ---------------------------------------------------------------------------
# Executor construction defaults
# ---------------------------------------------------------------------------


def test_executor_defaults_facility_id_none(mock_db):
    """Legacy construction sites (workers, refresh-pinned-artifact path)
    that don't pass facility_id must continue to work — defaults to None
    which the handlers interpret as all-facilities mode."""
    executor = AnalystToolExecutor(
        db=mock_db,
        organization_id=ORG_ID,
        user_id=1,
    )
    assert executor.facility_id is None
    assert executor._resolver is None  # lazy


def test_executor_lazy_resolver_construction(mock_db):
    """Accessing the resolver property constructs one on first use and
    memoizes it for subsequent accesses."""
    executor = AnalystToolExecutor(
        db=mock_db,
        organization_id=ORG_ID,
        user_id=1,
    )
    r = executor.resolver
    assert r is not None
    assert executor.resolver is r
