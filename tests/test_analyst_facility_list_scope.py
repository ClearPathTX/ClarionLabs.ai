"""Epic 12 "All my facilities" (mine) — Analyst tool list-scoping guard tests.

A multi-facility NON-admin user can view an aggregate across ONLY the
facilities they're assigned to (FacilityContext.facility_ids). The Analyst's
ad-data tools scope through two chokepoints — _get_google_facility_scope /
_get_meta_facility_scope — which hand (account_ids, override_campaign_ids) to
the data fetchers. The fetchers treat an EMPTY/None account list as "no
filter" (= org-wide), so the security contract is:

  * facility_ids set → the chokepoint returns the UNION of those facilities'
    accounts + override campaigns, and NEVER the org-wide account set.
  * facilities that own NOTHING → the handler short-circuits to a "no data"
    message instead of letting an empty list reach the fetcher (which would
    leak org-wide).

These tests PIN that contract so a future refactor that re-introduces an
org-wide fallback under mine-scope fails loudly instead of silently leaking.

Sync asyncio.run wrappers (no pytest-asyncio dependency), mirroring
tests/test_facility_analyst_tools.py.
"""
from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_facility_list_scope")
os.environ.setdefault("ANTHROPIC_API_KEY", "test_anthropic_key")

_THIS_DIR = os.path.dirname(__file__)
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.llm.analyst_tools import AnalystToolExecutor  # noqa: E402


ORG_ID = "00000000-0000-0000-0000-000000000001"
FAC_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
FAC_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
FAC_C = "cccccccc-cccc-cccc-cccc-cccccccccccc"  # NOT assigned to the user

# The full org account set — the chokepoint must NEVER return this under mine.
ORG_WIDE_GOOGLE = ["1001", "1002", "1003"]


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def mock_db():
    return MagicMock()


def _mine_resolver(scope_by_facility: dict):
    """Resolver whose get_facility_campaign_scope returns per-facility
    (accounts, overrides) from a {facility_id: {"google": (...), "meta": (...)}}
    map. Facilities/platforms not in the map return ([], [])."""
    r = MagicMock()

    def _scope(fid, platform):
        return scope_by_facility.get(fid, {}).get(platform, ([], []))

    r.get_facility_campaign_scope.side_effect = _scope
    return r


def _build_mine_executor(db, resolver, facility_ids):
    return AnalystToolExecutor(
        db=db,
        organization_id=ORG_ID,
        user_id=1,
        accessible_meta_accounts=["act_org_1", "act_org_2"],
        user_type="saas",
        is_rep_admin=False,
        org_timezone="America/New_York",
        facility_id=None,            # mine mode: single id is None
        facility_ids=facility_ids,   # the user's assigned set
        resolver=resolver,
    )


# ---------------------------------------------------------------------------
# Chokepoint union — Google + Meta
# ---------------------------------------------------------------------------


def test_google_chokepoint_unions_my_facilities(mock_db):
    resolver = _mine_resolver({
        FAC_A: {"google": (["100", "200"], ["c1"])},
        FAC_B: {"google": (["200", "300"], ["c2"])},  # 200 overlaps → dedup
    })
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])

    accounts, overrides = ex._get_google_facility_scope()

    assert accounts == ["100", "200", "300"]   # union, de-duped, order-stable
    assert overrides == ["c1", "c2"]
    # NEVER the org-wide set
    assert accounts != ORG_WIDE_GOOGLE
    # org-wide fallback helper must not have been consulted
    assert FAC_C not in accounts


def test_meta_chokepoint_unions_my_facilities(mock_db):
    resolver = _mine_resolver({
        FAC_A: {"meta": (["act_a"], [])},
        FAC_B: {"meta": (["act_b"], ["mc1"])},
    })
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])

    accounts, overrides = ex._get_meta_facility_scope()

    assert accounts == ["act_a", "act_b"]
    assert overrides == ["mc1"]
    # NEVER the legacy org-wide accessible_meta_accounts
    assert "act_org_1" not in accounts and "act_org_2" not in accounts


def test_chokepoint_returns_concrete_empty_not_none_when_no_accounts(mock_db):
    """The critical anti-leak invariant: facilities owning NOTHING must yield
    an empty list (not None / not org-wide). None would let the fetcher treat
    it as 'no filter' = all accounts."""
    resolver = _mine_resolver({})  # neither facility owns anything
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])

    g_accounts, g_overrides = ex._get_google_facility_scope()
    m_accounts, m_overrides = ex._get_meta_facility_scope()

    assert g_accounts == [] and g_accounts is not None
    assert m_accounts == [] and m_accounts is not None
    assert g_overrides is None and m_overrides is None


# ---------------------------------------------------------------------------
# Handler short-circuit — empty scope must NOT fetch org-wide
# ---------------------------------------------------------------------------


def test_google_handler_short_circuits_on_empty_mine_scope(mock_db):
    resolver = _mine_resolver({})  # user's facilities own no Google accounts
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])
    fetcher = MagicMock()
    fetcher.fetch_comprehensive_data = AsyncMock(return_value={"summary": {}})
    ex._google_fetcher = fetcher

    out = _run(ex._handle_google_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    # Fetcher must NOT have been called (no org-wide leak), and the user sees a
    # clear "no data for your facilities" message.
    fetcher.fetch_comprehensive_data.assert_not_called()
    assert "facilities" in out.lower()


def test_meta_handler_short_circuits_on_empty_mine_scope(mock_db):
    resolver = _mine_resolver({})
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])
    fetcher = MagicMock()
    fetcher.fetch_comprehensive_data = MagicMock(return_value={"summary": {}})
    ex._meta_fetcher = fetcher

    out = _run(ex._handle_meta_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    fetcher.fetch_comprehensive_data.assert_not_called()
    assert "facilities" in out.lower()


def test_google_handler_fetches_union_when_facilities_have_accounts(mock_db):
    """Positive path: with accounts, the fetcher IS called and receives exactly
    the union (the aggregate the manager asked for)."""
    resolver = _mine_resolver({
        FAC_A: {"google": (["100"], [])},
        FAC_B: {"google": (["200"], [])},
    })
    ex = _build_mine_executor(mock_db, resolver, [FAC_A, FAC_B])
    fetcher = MagicMock()
    fetcher.fetch_comprehensive_data = AsyncMock(
        return_value={"summary": {"total_spend": 5000}}
    )
    ex._google_fetcher = fetcher

    _run(ex._handle_google_ads(
        {"start_date": "2026-05-01", "end_date": "2026-05-10"}
    ))

    fetcher.fetch_comprehensive_data.assert_called_once()
    kwargs = fetcher.fetch_comprehensive_data.call_args.kwargs
    assert sorted(kwargs["customer_ids"]) == ["100", "200"]
