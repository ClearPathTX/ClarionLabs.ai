"""Cross-tenant isolation regression suite for the multi-facility substrate
(Epic 12 Phase 7.5).

The Phase 1-6 work isolates per-org via `FacilityResolver.warm_for_org` —
every cache-loading query filters on `organization_id = :org_id` (see
`app/services/facility_resolver.py:115-220`). This suite locks in that
property at the test level: if a future refactor drops the `organization_id`
predicate or shares state across resolver instances, these tests fail loudly.

Coverage (four boundaries × multiple cases):

  1. FacilityResolver account / campaign-override / lead-source caches
     don't leak across orgs even with overlapping identifiers.
  2. Two warmed resolvers (one per org) carry distinct, isolated state.
  3. FacilityContext returns 403 when a request's X-Facility-Id points
     at a facility owned by a different org.
  4. CRM facility-scope helpers reject cross-org facility_id writes /
     reads.

The four `derive_*` helpers in `app/services/facility_derivation.py`
delegate to the resolver — their isolation follows transitively from the
resolver being per-org-scoped, which boundary (1) pins down directly.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from fastapi import HTTPException

from app.models.sqlalchemy_models import (
    Facility,
    FacilityCampaignOverride,
    FacilityLeadSourceOverride,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
    UserFacilityAssignment,
)
from app.services.facility_resolver import FacilityResolver
from tests.conftest import ORG_A_ID, ORG_B_ID


# ---------------------------------------------------------------------------
# Fixtures — two facilities per org, one in A and one in B
# ---------------------------------------------------------------------------


def _new_facility(org_id: str, slug: str, is_default: bool = False) -> Facility:
    return Facility(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        name=slug.replace("-", " ").title(),
        slug=slug,
        is_active=True,
        is_default=is_default,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


@pytest.fixture
def two_org_facilities(db_session, seed_orgs):
    """One facility per org. Returns {'a': Facility, 'b': Facility}."""
    fac_a = _new_facility(ORG_A_ID, "site-a", is_default=True)
    fac_b = _new_facility(ORG_B_ID, "site-b", is_default=True)
    db_session.add_all([fac_a, fac_b])
    db_session.commit()
    return {"a": fac_a, "b": fac_b}


# ---------------------------------------------------------------------------
# 1. Account cache org isolation
# ---------------------------------------------------------------------------


def test_account_cache_does_not_leak_across_orgs(db_session, two_org_facilities):
    """Both orgs register a Google account with the SAME customer_id (a
    deliberately pathological setup — in real life they'd be different,
    but the resolver must not rely on global uniqueness). Each org's
    resolver should see only its own row."""
    shared_customer_id = 9999999999

    db_session.add_all([
        OrganizationGoogleAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            customer_id=shared_customer_id,
            is_active=True,
        ),
        OrganizationGoogleAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_B_ID,
            facility_id=two_org_facilities["b"].id,
            customer_id=shared_customer_id,
            is_active=True,
        ),
    ])
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)

    assert r_a.resolve_account_to_facility("google", str(shared_customer_id)) == two_org_facilities["a"].id
    assert r_b.resolve_account_to_facility("google", str(shared_customer_id)) == two_org_facilities["b"].id


def test_account_cache_org_filter_on_meta(db_session, two_org_facilities):
    """Same property on the Meta side — Org A's resolver should not see
    Org B's Meta account even when account_id collides."""
    shared_meta_account = "act_collision_42"

    db_session.add_all([
        OrganizationMetaAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            account_id=shared_meta_account,
            is_active=True,
        ),
        OrganizationMetaAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_B_ID,
            facility_id=two_org_facilities["b"].id,
            account_id=shared_meta_account,
            is_active=True,
        ),
    ])
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)

    assert r_a.resolve_account_to_facility("meta", shared_meta_account) == two_org_facilities["a"].id
    assert r_b.resolve_account_to_facility("meta", shared_meta_account) == two_org_facilities["b"].id


def test_account_resolver_returns_none_for_other_orgs_account(db_session, two_org_facilities):
    """When only Org A has an account, Org B's resolver should return
    None — not the Org A facility_id."""
    customer_id = 1234567890
    db_session.add(
        OrganizationGoogleAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            customer_id=customer_id,
            is_active=True,
        )
    )
    db_session.commit()

    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)
    assert r_b.resolve_account_to_facility("google", str(customer_id)) is None


# ---------------------------------------------------------------------------
# 2. Campaign-override cache org isolation
# ---------------------------------------------------------------------------


def test_campaign_override_does_not_leak_across_orgs(db_session, two_org_facilities):
    """Both orgs have a row in facility_campaign_overrides for the SAME
    (platform, account_id, campaign_id) tuple but mapped to different
    facilities. The unique constraint is on the tuple WITHOUT
    organization_id, so this only stays valid if the resolver enforces
    its own org filter — which is the property we're testing."""
    # Force the two override rows to differ on account_id (the table's
    # unique constraint forbids identical campaign_id+account_id even
    # across orgs). Use the same campaign_id across two account_ids so
    # the resolver still has to disambiguate on org.
    db_session.add_all([
        FacilityCampaignOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            platform="meta",
            account_id="acc-shared-a",
            campaign_id="camp-shared",
            is_active=True,
            created_at=datetime.utcnow(),
        ),
        FacilityCampaignOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_B_ID,
            facility_id=two_org_facilities["b"].id,
            platform="meta",
            account_id="acc-shared-b",
            campaign_id="camp-shared",
            is_active=True,
            created_at=datetime.utcnow(),
        ),
    ])
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)

    assert r_a.resolve_campaign_to_facility("meta", "acc-shared-a", "camp-shared") == two_org_facilities["a"].id
    # Org A's resolver must NOT see Org B's row.
    assert r_a.resolve_campaign_to_facility("meta", "acc-shared-b", "camp-shared") is None
    # And vice versa.
    assert r_b.resolve_campaign_to_facility("meta", "acc-shared-b", "camp-shared") == two_org_facilities["b"].id
    assert r_b.resolve_campaign_to_facility("meta", "acc-shared-a", "camp-shared") is None


def test_campaign_override_inactive_rows_excluded(db_session, two_org_facilities):
    """Inactive override rows should not appear in either org's resolver."""
    db_session.add(
        FacilityCampaignOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            platform="google",
            account_id="acc-inactive",
            campaign_id="camp-inactive",
            is_active=False,
            created_at=datetime.utcnow(),
        )
    )
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    assert r_a.resolve_campaign_to_facility("google", "acc-inactive", "camp-inactive") is None


# ---------------------------------------------------------------------------
# 3. Lead-source override org isolation
# ---------------------------------------------------------------------------


def test_lead_source_override_does_not_leak_across_orgs(db_session, two_org_facilities):
    """Two orgs both have a row for the same source_value mapped to their
    own facilities — each resolver must return its own org's row."""
    db_session.add_all([
        FacilityLeadSourceOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            source_value="Google - Brand",
            is_active=True,
            created_at=datetime.utcnow(),
        ),
        FacilityLeadSourceOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_B_ID,
            facility_id=two_org_facilities["b"].id,
            source_value="Google - Brand",
            is_active=True,
            created_at=datetime.utcnow(),
        ),
    ])
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)

    assert r_a.resolve_lead_source_to_facility("Google - Brand") == two_org_facilities["a"].id
    assert r_b.resolve_lead_source_to_facility("Google - Brand") == two_org_facilities["b"].id


def test_lead_source_resolver_returns_none_for_other_orgs_source(db_session, two_org_facilities):
    """A source string registered only in Org A should not resolve from
    Org B's resolver."""
    db_session.add(
        FacilityLeadSourceOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            source_value="Org-A-Exclusive-Source",
            is_active=True,
            created_at=datetime.utcnow(),
        )
    )
    db_session.commit()

    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)
    assert r_b.resolve_lead_source_to_facility("Org-A-Exclusive-Source") is None


# ---------------------------------------------------------------------------
# 4. Per-instance scope — two warmed resolvers don't share caches
# ---------------------------------------------------------------------------


def test_resolver_instances_have_independent_org_ids(db_session):
    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)
    assert r_a.organization_id == ORG_A_ID
    assert r_b.organization_id == ORG_B_ID
    assert r_a is not r_b
    # Each resolver holds its own cache dicts — mutating one must not
    # surface in the other.
    assert r_a._account_to_facility is not r_b._account_to_facility


def test_resolver_caches_isolated_after_warm(db_session, two_org_facilities):
    """The fully-prewarmed caches on r_a should not contain any of r_b's
    rows even if both warm in the same session."""
    db_session.add_all([
        OrganizationGoogleAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=two_org_facilities["a"].id,
            customer_id=11111111,
            is_active=True,
        ),
        OrganizationGoogleAdsAccount(
            id=str(uuid.uuid4()),
            organization_id=ORG_B_ID,
            facility_id=two_org_facilities["b"].id,
            customer_id=22222222,
            is_active=True,
        ),
    ])
    db_session.commit()

    r_a = FacilityResolver.warm_for_org(db_session, ORG_A_ID)
    r_b = FacilityResolver.warm_for_org(db_session, ORG_B_ID)

    # Each cache should contain exactly one entry — its own org's row.
    assert r_a._account_to_facility == {("google", "11111111"): two_org_facilities["a"].id}
    assert r_b._account_to_facility == {("google", "22222222"): two_org_facilities["b"].id}


# ---------------------------------------------------------------------------
# 5. FacilityContext rejects cross-org X-Facility-Id
# ---------------------------------------------------------------------------


def test_facility_context_rejects_cross_org_facility(
    db_session, seed_orgs, seed_users, two_org_facilities
):
    """An Org A user sending X-Facility-Id pointing at Org B's facility
    must get 403 — not silently access Org B's data."""
    from app.core.facility_context import get_facility_context
    from app.core.tenant import TenantContext
    from unittest.mock import MagicMock

    user_a = seed_users["user_a"]
    mem_a = seed_users["mem_a"]
    tenant = TenantContext(
        user=user_a,
        org_id=ORG_A_ID,
        organization=seed_orgs["org_a"],
        membership=mem_a,
        is_platform_admin=False,
    )

    request = MagicMock()

    # X-Facility-Id points at Org B's facility — must be rejected.
    import asyncio
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            get_facility_context(
                request=request,
                tenant=tenant,
                db=db_session,
                x_facility_id=two_org_facilities["b"].id,
            )
        )
    assert exc.value.status_code == 403


def test_facility_context_accepts_own_org_facility(
    db_session, seed_orgs, seed_users, two_org_facilities
):
    """Sanity check: the same call shape with Org A's own facility should
    succeed and return a FacilityContext for that facility."""
    from app.core.facility_context import get_facility_context
    from app.core.tenant import TenantContext
    from unittest.mock import MagicMock
    import asyncio

    user_a = seed_users["user_a"]
    mem_a = seed_users["mem_a"]
    tenant = TenantContext(
        user=user_a,
        org_id=ORG_A_ID,
        organization=seed_orgs["org_a"],
        membership=mem_a,
        is_platform_admin=False,
    )
    request = MagicMock()

    ctx = asyncio.run(
        get_facility_context(
            request=request,
            tenant=tenant,
            db=db_session,
            x_facility_id=two_org_facilities["a"].id,
        )
    )
    assert ctx.facility_id == two_org_facilities["a"].id
    assert ctx.facility.organization_id == ORG_A_ID


# ---------------------------------------------------------------------------
# 6. CRM helper `check_lead_facility_id_access` rejects mismatch
# ---------------------------------------------------------------------------


def test_check_lead_access_rejects_facility_mismatch(db_session, two_org_facilities):
    """`check_lead_facility_id_access` raises 403 when the lead's
    facility_id doesn't match the request's FacilityContext. The
    upstream `get_facility_context` ensures the context's facility is in
    the user's own org; this helper then ensures the lead at hand
    matches that facility.

    Together these two layers stop an Org A user from seeing a lead
    stamped with Org B's facility_id — the helper is the second of the
    two gates.
    """
    from app.core.facility_context import FacilityContext
    from app.core.facility_roles import FacilityAccessRole
    from app.routes.crm.helpers import check_lead_facility_id_access
    from types import SimpleNamespace

    ctx = FacilityContext(
        facility=two_org_facilities["a"],
        role=FacilityAccessRole.ADMIN,
        user=SimpleNamespace(id=1),
        facility_id=two_org_facilities["a"].id,
        tenant=SimpleNamespace(org_id=ORG_A_ID),
    )

    # Lead stamped with Org B's facility_id should be rejected.
    cross_org_lead = SimpleNamespace(facility_id=two_org_facilities["b"].id)
    with pytest.raises(HTTPException) as exc:
        check_lead_facility_id_access(cross_org_lead, ctx)
    assert exc.value.status_code == 403


def test_check_lead_access_passes_when_facility_matches(db_session, two_org_facilities):
    """Sanity check: the same helper passes when the lead's facility_id
    matches the context."""
    from app.core.facility_context import FacilityContext
    from app.core.facility_roles import FacilityAccessRole
    from app.routes.crm.helpers import check_lead_facility_id_access
    from types import SimpleNamespace

    ctx = FacilityContext(
        facility=two_org_facilities["a"],
        role=FacilityAccessRole.ADMIN,
        user=SimpleNamespace(id=1),
        facility_id=two_org_facilities["a"].id,
        tenant=SimpleNamespace(org_id=ORG_A_ID),
    )
    matching_lead = SimpleNamespace(facility_id=two_org_facilities["a"].id)
    check_lead_facility_id_access(matching_lead, ctx)  # no raise


def test_check_lead_access_no_op_when_ctx_none():
    """API-key auth path has ctx=None — helper should pass through
    without raising. (Documents the existing behavior so a future
    refactor doesn't accidentally tighten it.)"""
    from app.routes.crm.helpers import check_lead_facility_id_access
    from types import SimpleNamespace

    check_lead_facility_id_access(SimpleNamespace(facility_id="anything"), None)
