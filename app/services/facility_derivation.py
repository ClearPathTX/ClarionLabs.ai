"""Read-time facility derivation helpers (Epic 12 Phase 4 rearchitect).

Background: 5 sync-written fact tables previously stamped `facility_id`
at write time. That required CPTS Backend / Meta Pipeline to know our
mapping rules and made re-assignment a multi-table backfill. We now
derive facility at READ time, by JOINing or filtering against the
mapping tables consulted by FacilityResolver:

  - organization_google_ads_accounts.facility_id (default per account)
  - organization_meta_ads_accounts.facility_id   (default per account)
  - facility_campaign_overrides                  (per-campaign override)
  - organization_ctm_tracking_numbers.facility_id (tracking → facility)
  - facility_lead_source_overrides               (SF lead-source → facility)

When an override row changes, the next read sees the new mapping with
zero migration / worker / backfill — the entire point of moving off
stored columns.

Each helper takes an existing SQLAlchemy Query and adds the JOIN /
filter clause needed to scope it to the request's facility. Mirrors
the shape of `app/core/tenant.py::apply_facility_filter` so the call
sites read consistently.

Helpers (one per fact table):
  - derive_call_facility           (call_level_data)
  - derive_campaign_perf_facility  (campaign_performance)
  - derive_meta_insights_facility  (meta_ads_insights_daily)
  - derive_meta_leads_facility     (organization_meta_leads)
  - derive_sf_lead_facility        (organization_salesforce_leads)

Each helper:
  - Returns the input query unchanged when `facility_id` is None
    (all-facilities mode for org admins) — same convention as
    `apply_facility_filter`.
  - Uses the resolver's pre-warmed caches so per-call overhead is O(1).
  - Never raises on missing mappings — silently degrades to empty filter
    so the page still renders.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Query

from app.models.sqlalchemy_models import (
    CallLevelData,
    CampaignPerformance,
    MetaAdsInsightsDaily,
    OrganizationMetaLead,
    OrganizationSalesforceLead,
)
from app.services.facility_resolver import FacilityResolver


# ---------------------------------------------------------------------------
# CTM calls — join through organization_ctm_tracking_numbers
# ---------------------------------------------------------------------------

def derive_call_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a CallLevelData query to the request's facility via tracking-number JOIN.

    The join key is `call_level_data.tracking_number = organization_ctm_
    tracking_numbers.phone_number` plus the organization_id tenancy
    filter. We use the resolver's cache to materialize the facility's
    tracking-number list and apply it as `IN (...)` instead of a
    runtime JOIN — cheaper at typical facility scale (≤ 100 numbers).
    """
    if facility_id is None:
        return query
    numbers = resolver.get_facility_tracking_numbers(facility_id)
    if not numbers:
        # Facility has no CTM numbers — filter to an impossible value
        # so the query returns 0 rows rather than the whole org's
        # CTM data. Matches the Phase 3 short-circuit pattern.
        return query.filter(CallLevelData.tracking_number == "__no_ctm__")
    return query.filter(CallLevelData.tracking_number.in_(numbers))


# ---------------------------------------------------------------------------
# Google Ads campaign performance — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_campaign_perf_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a CampaignPerformance query to the facility.

    Resolution: row's account_id is in facility's default Google
    accounts, OR row's campaign_id is in facility's Google campaign
    overrides. Mirrors the OR clause Phase 3.4 dashboards already use
    (see `app/workers/clarion_brief_tasks.py::_googleads_snapshot`).
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google"
    )
    if not default_accounts and not override_campaigns:
        # Facility has no Google presence.
        return query.filter(CampaignPerformance.customer_id == -1)

    conditions = []
    if default_accounts:
        # CampaignPerformance.customer_id is BigInteger; the resolver
        # stores customer_ids as text. Coerce to int for the IN clause.
        casted = [int(a) for a in default_accounts if str(a).isdigit()]
        if casted:
            conditions.append(CampaignPerformance.customer_id.in_(casted))
    if override_campaigns:
        casted = [int(c) for c in override_campaigns if str(c).isdigit()]
        if casted:
            conditions.append(CampaignPerformance.campaign_id.in_(casted))
    if not conditions:
        return query.filter(CampaignPerformance.customer_id == -1)
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta Ads insights daily — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_meta_insights_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a MetaAdsInsightsDaily query to the facility.

    Same OR-clause shape as Google Ads, but against the Meta-side
    account / campaign IDs (both stored as VARCHAR on the meta tables).
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    if not default_accounts and not override_campaigns:
        return query.filter(MetaAdsInsightsDaily.account_id == "__no_meta__")

    conditions = []
    if default_accounts:
        conditions.append(MetaAdsInsightsDaily.account_id.in_(default_accounts))
    if override_campaigns:
        conditions.append(MetaAdsInsightsDaily.campaign_id.in_(override_campaigns))
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta lead-form leads — same OR clause as insights
# ---------------------------------------------------------------------------

def derive_meta_leads_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope an OrganizationMetaLead query to the facility.

    OrganizationMetaLead doesn't carry account_id directly — only
    campaign_id. We treat campaign_id as the sole identifier: the lead
    belongs to the facility iff its campaign is in the facility's
    override list OR its campaign maps to a default account owned by
    the facility. Since OrganizationMetaLead doesn't store account_id,
    the default-account check requires a JOIN; we approximate it by
    materializing the resolver's full Meta scope (default accounts'
    campaigns + override campaigns) and filtering on campaign_id.

    NOTE: this requires the resolver to know each account's campaign
    list to apply the default-account rule. The resolver doesn't load
    that today. Pragmatic approximation: filter on the override
    campaign list alone, plus a JOIN against meta_ads_campaigns to
    pick up the default-account path.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_
    from app.models.sqlalchemy_models import MetaAdsCampaign

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    if not default_accounts and not override_campaigns:
        return query.filter(OrganizationMetaLead.campaign_id == "__no_meta__")

    conditions = []
    if override_campaigns:
        conditions.append(OrganizationMetaLead.campaign_id.in_(override_campaigns))
    if default_accounts:
        # Subquery: campaigns whose account_id is in our facility's
        # default Meta accounts. Bound at query time; cheap because
        # meta_ads_campaigns is small (≤ a few hundred per org).
        from sqlalchemy import select

        default_campaign_subq = select(MetaAdsCampaign.campaign_id).where(
            MetaAdsCampaign.account_id.in_(default_accounts)
        )
        conditions.append(OrganizationMetaLead.campaign_id.in_(default_campaign_subq))

    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Salesforce leads — lead-source mapping with optional filter-field
# ---------------------------------------------------------------------------

def derive_sf_lead_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope an OrganizationSalesforceLead query to the facility.

    Uses `FacilityResolver.get_facility_lead_source_scope(facility_id)`
    which returns the list of `(source_value, filter_field, filter_value)`
    tuples routing to this facility. For each tuple we add an OR clause:

        (lead_source = :source_value AND
         (filter_field is NULL OR <row>[filter_field] = :filter_value))

    Today's prod data has only the unconditional (filter_field IS NULL)
    rows — no row uses filter_field for SF lead sources. We keep the
    code path so future filter-field rules work without a refactor.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_, and_

    scope = resolver.get_facility_lead_source_scope(facility_id)
    if not scope:
        # No lead-source mappings for this facility — filter to nothing.
        return query.filter(OrganizationSalesforceLead.lead_source == "__no_sf__")

    or_terms = []
    for source_value, filter_field, filter_value in scope:
        if filter_field is None:
            or_terms.append(OrganizationSalesforceLead.lead_source == source_value)
        else:
            # filter_field rows aren't used in prod today; if they ever
            # are, the column-name matching needs a model-attr lookup.
            # For now, gate the AND clause on the named column existing
            # on the model and fall back to source_value alone if not.
            col = getattr(OrganizationSalesforceLead, filter_field, None)
            if col is None:
                or_terms.append(OrganizationSalesforceLead.lead_source == source_value)
            else:
                or_terms.append(
                    and_(
                        OrganizationSalesforceLead.lead_source == source_value,
                        col == filter_value,
                    )
                )

    return query.filter(or_(*or_terms))
