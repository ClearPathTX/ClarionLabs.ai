"""
Regression test: a SaaS org with zero linked ad accounts must produce an
empty FacilityRegistry — not fall back to the hardcoded multi-tenant
FACILITY_REGISTRY_DATA (which would leak other tenants' account IDs to the
AI Analyst's `get_ad_accounts` tool).

Bug: _load_saas_org_from_database() returned False on empty results, which
_load_facilities() treated as "DB load failed" and patched with
_merge_hardcoded_data().
"""
from unittest.mock import MagicMock

from app.llm.facility_registry import FacilityRegistry


SAAS_ORG_ID = "b03d17be-11a1-4035-8205-89cd94819645"


def _mock_empty_saas_session(org_id: str, org_name: str = "Test Org"):
    """Build a MagicMock Session where the given org exists but has no
    linked Google / Meta / GA4 accounts."""
    mock_org = MagicMock(id=org_id, name=org_name, slug="test-org")

    def query_side_effect(model):
        q = MagicMock()
        model_name = getattr(model, "__name__", str(model))
        if model_name == "Organization":
            q.filter.return_value.first.return_value = mock_org
            q.filter.return_value.all.return_value = [mock_org]
        else:
            q.filter.return_value.all.return_value = []
        return q

    db = MagicMock()
    db.query.side_effect = query_side_effect
    return db


def test_saas_org_with_no_connections_yields_empty_registry():
    FacilityRegistry.reset_instance()

    db = _mock_empty_saas_session(SAAS_ORG_ID, "Nav")
    registry = FacilityRegistry(db=db, organization_id=SAAS_ORG_ID)

    assert registry._facilities == {}, (
        "SaaS org with no connected accounts must produce an empty registry. "
        "A non-empty registry means the hardcoded FACILITY_REGISTRY_DATA "
        "fallback ran and is about to leak other tenants' account IDs."
    )
    assert registry._variation_index == {}
    assert registry._account_display_names == {}


def test_internal_org_still_merges_hardcoded_data():
    """The global/internal org path must continue to populate from the
    hardcoded registry — this is the intended admin behavior and the fix
    must not regress it."""
    FacilityRegistry.reset_instance()

    registry = FacilityRegistry(db=None, organization_id=None)

    assert len(registry._facilities) > 0, (
        "Global/internal registry must include hardcoded facilities."
    )
