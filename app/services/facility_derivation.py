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
from app.services.facility_resolver import FacilityResolver


def _bare_meta_accounts(accounts) -> list[str]:
    """Strip the `act_` prefix from Meta ad-account ids.

    Epic 12 Phase E fix: `organization_meta_ads_accounts.account_id` (what the
    resolver caches) stores ids INCONSISTENTLY — some with the `act_` prefix
    Meta's Graph API returns, some bare. But `meta_ads_*` fact tables
    (insights_daily, campaigns, ads, creatives, demographics) always store the
    BARE id. Filtering `account_id IN (resolver accounts)` without stripping
    silently misses every prefixed account → facility-scoped Meta data is
    under-counted (this shipped in SynthReport + Pulse takeaways). Mirrors
    `meta_api._strip_act`, which the dashboards already used correctly.
    """
    out = []
    for a in accounts:
        if not a:
            continue
        out.append(a[4:] if a.startswith("act_") else a)
    return out


# ---------------------------------------------------------------------------
# CTM calls — join through organization_ctm_tracking_numbers
# ---------------------------------------------------------------------------

def derive_call_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a CallLevelData query to the request's facility by tracking SOURCE.

    Facility ownership of CTM calls is assigned in Settings by
    `call_level_data.tracking_source` label (→ `ctm_source_facility_mappings`),
    NOT by tracking number. We materialize the facility's source list from the
    resolver cache and apply `tracking_source IN (...)`. A facility with no
    mapped sources yields zero rows (never the org's data).

    (Previously this filtered by tracking_number / organization_ctm_tracking_
    numbers — the wrong dimension; the Settings mapper never writes there, so it
    matched nothing. Kept aligned with the CTM dashboard's `_base_filters`.)
    """
    if facility_id is None:
        return query
    sources = resolver.get_facility_tracking_sources(facility_id)
    if not sources:
        return query.filter(CallLevelData.tracking_source == "__no_ctm__")
    return query.filter(CallLevelData.tracking_source.in_(sources))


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
    default_accounts = _bare_meta_accounts(default_accounts)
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
    """Scope an OrganizationMetaLead query to the facility — by PAGE or campaign.

    A lead belongs to the facility if EITHER:
      - its `page_id` is mapped to the facility (organization_meta_pages —
        the "Clarion as CRM on the page" model: leads come in tagged to a Page,
        and every lead carries a page_id), OR
      - its `campaign_id` is a facility override OR maps to a default Meta
        account owned by the facility.

    Page is the more complete key (not every lead has a campaign — leadform
    leads without an ad campaign still carry a page), so it catches leads the
    campaign-only path missed. We OR the two so neither model is lost.

    `campaign_id`/account derivation uses the resolver's Meta scope; the
    default-account → campaign path is a subquery against meta_ads_campaigns
    (small per org).
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_
    from app.models.sqlalchemy_models import MetaAdsCampaign

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    page_ids = resolver.get_facility_meta_pages(facility_id)

    if not default_accounts and not override_campaigns and not page_ids:
        # No page or account/campaign mapping for this facility → zero rows.
        return query.filter(OrganizationMetaLead.page_id == "__no_meta__")

    conditions = []
    if page_ids:
        conditions.append(OrganizationMetaLead.page_id.in_(page_ids))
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
# Power dialer leads — internal-org Meta lead source via Zapier sheet
# ---------------------------------------------------------------------------

def derive_power_dialer_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a PowerDialerLead query to the facility via campaign_id.

    The internal org ingests Meta leads through a Zapier-driven Google
    Sheets pipeline that lands in `power_dialer_leads` instead of
    `organization_meta_leads`. PowerDialerLead carries `campaign_id`
    (already populated by the sync), so we apply the same
    campaign-based scoping pattern used for OAuth orgs in
    `derive_meta_leads_facility`: a lead belongs to the facility iff
    its campaign_id is an override OR its campaign maps to one of the
    facility's default Meta accounts (resolved via
    `meta_ads_campaigns`).

    Returns the input query unchanged when `facility_id` is None
    (all-facilities mode). When the facility has no Meta scope at all,
    emits a sentinel filter so the result is empty rather than
    accidentally org-wide.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    if not default_accounts and not override_campaigns:
        return query.filter(PowerDialerLead.campaign_id == "__no_meta__")

    conditions = []
    if override_campaigns:
        conditions.append(PowerDialerLead.campaign_id.in_(override_campaigns))
    if default_accounts:
        # Subquery: campaigns whose account_id is in our facility's
        # default Meta accounts. Bound at query time; cheap because
        # meta_ads_campaigns is small (≤ a few hundred per org).
        from sqlalchemy import select

        default_campaign_subq = select(MetaAdsCampaign.campaign_id).where(
            MetaAdsCampaign.account_id.in_(default_accounts)
        )
        conditions.append(PowerDialerLead.campaign_id.in_(default_campaign_subq))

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


# ---------------------------------------------------------------------------
# Salesforce Opportunities — stored facility_id column (no derivation needed)
# ---------------------------------------------------------------------------

def derive_sf_opp_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope an OrganizationSalesforceOpportunity query to the facility.

    Unlike the other helpers, this one consults no resolver — the
    `OrganizationSalesforceOpportunity.facility_id` column is stamped
    by the sync layer (backfilled from the linked lead's facility), so
    a direct equality filter is correct and complete.

    Accepts the `resolver` parameter for signature consistency with
    sibling helpers (callers compose them generically).
    """
    if facility_id is None:
        return query
    del resolver  # unused; sibling-signature compatibility
    return query.filter(OrganizationSalesforceOpportunity.facility_id == facility_id)


# ---------------------------------------------------------------------------
# Google Ads conversion actions — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_conv_action_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a ConversionAction query to the facility.

    `ConversionAction.customer_id` and `campaign_id` are both BigInteger;
    the resolver stores ids as text, so cast to int before the IN clause
    (same as derive_campaign_perf_facility).
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google"
    )
    if not default_accounts and not override_campaigns:
        return query.filter(ConversionAction.customer_id == -1)

    conditions = []
    if default_accounts:
        casted = [int(a) for a in default_accounts if str(a).isdigit()]
        if casted:
            conditions.append(ConversionAction.customer_id.in_(casted))
    if override_campaigns:
        casted = [int(c) for c in override_campaigns if str(c).isdigit()]
        if casted:
            conditions.append(ConversionAction.campaign_id.in_(casted))
    if not conditions:
        return query.filter(ConversionAction.customer_id == -1)
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Google Ads keyword performance — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_keyword_perf_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a KeywordPerformance query to the facility.

    `KeywordPerformance.customer_id` is `String` (the table predates the
    Google-customer-id-as-bigint convention), so we pass account ids as
    strings without casting. `KeywordPerformance.campaign_id` is
    BigInteger, so cast that one.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google"
    )
    if not default_accounts and not override_campaigns:
        return query.filter(KeywordPerformance.customer_id == "__no_google__")

    conditions = []
    if default_accounts:
        # customer_id stays as string here.
        conditions.append(KeywordPerformance.customer_id.in_([str(a) for a in default_accounts]))
    if override_campaigns:
        casted = [int(c) for c in override_campaigns if str(c).isdigit()]
        if casted:
            conditions.append(KeywordPerformance.campaign_id.in_(casted))
    if not conditions:
        return query.filter(KeywordPerformance.customer_id == "__no_google__")
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Google Ads search term performance — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_search_term_perf_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a SearchTermPerformance query to the facility.

    Both `customer_id` and `campaign_id` are BigInteger; cast each before
    the IN clause.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google"
    )
    if not default_accounts and not override_campaigns:
        return query.filter(SearchTermPerformance.customer_id == -1)

    conditions = []
    if default_accounts:
        casted = [int(a) for a in default_accounts if str(a).isdigit()]
        if casted:
            conditions.append(SearchTermPerformance.customer_id.in_(casted))
    if override_campaigns:
        casted = [int(c) for c in override_campaigns if str(c).isdigit()]
        if casted:
            conditions.append(SearchTermPerformance.campaign_id.in_(casted))
    if not conditions:
        return query.filter(SearchTermPerformance.customer_id == -1)
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta Ads insights demographics — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_meta_demographics_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a MetaAdsInsightsDemographics query to the facility.

    Same shape as `derive_meta_insights_facility`. Both `account_id` and
    `campaign_id` are `String(50)`, so no casting.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    if not default_accounts and not override_campaigns:
        return query.filter(MetaAdsInsightsDemographics.account_id == "__no_meta__")

    conditions = []
    if default_accounts:
        conditions.append(MetaAdsInsightsDemographics.account_id.in_(list(default_accounts)))
    if override_campaigns:
        conditions.append(MetaAdsInsightsDemographics.campaign_id.in_(list(override_campaigns)))
    if not conditions:
        return query.filter(MetaAdsInsightsDemographics.account_id == "__no_meta__")
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta Ads creatives — account default + (creative_id in ads of override campaigns)
# ---------------------------------------------------------------------------

def derive_meta_creative_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a MetaAdsCreative query to the facility.

    `MetaAdsCreative` has no `campaign_id` column — creatives are linked
    to campaigns indirectly via ads. To pick up creatives used by
    override campaigns we use a subquery against MetaAdsAd:
      creative_id IN (
        SELECT creative_id FROM meta_ads_ads
         WHERE campaign_id IN override_campaigns
      )
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_, select

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    if not default_accounts and not override_campaigns:
        return query.filter(MetaAdsCreative.account_id == "__no_meta__")

    conditions = []
    if default_accounts:
        conditions.append(MetaAdsCreative.account_id.in_(list(default_accounts)))
    if override_campaigns:
        creative_subq = (
            select(MetaAdsAd.creative_id)
            .where(
                MetaAdsAd.campaign_id.in_(list(override_campaigns)),
                MetaAdsAd.creative_id.isnot(None),
            )
            .scalar_subquery()
        )
        conditions.append(MetaAdsCreative.creative_id.in_(creative_subq))
    if not conditions:
        return query.filter(MetaAdsCreative.account_id == "__no_meta__")
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta Ads ads — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_meta_ad_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a MetaAdsAd query to the facility.

    Same shape as `derive_meta_insights_facility`; both `account_id` and
    `campaign_id` are `String(50)`.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    if not default_accounts and not override_campaigns:
        return query.filter(MetaAdsAd.account_id == "__no_meta__")

    conditions = []
    if default_accounts:
        conditions.append(MetaAdsAd.account_id.in_(list(default_accounts)))
    if override_campaigns:
        conditions.append(MetaAdsAd.campaign_id.in_(list(override_campaigns)))
    if not conditions:
        return query.filter(MetaAdsAd.account_id == "__no_meta__")
    return query.filter(or_(*conditions))


# ---------------------------------------------------------------------------
# Meta Ads campaigns — (account default) OR (campaign override)
# ---------------------------------------------------------------------------

def derive_meta_campaign_facility(
    query: Query,
    facility_id: Optional[str],
    resolver: FacilityResolver,
) -> Query:
    """Scope a MetaAdsCampaign query to the facility.

    `MetaAdsCampaign.campaign_id` is the PK (String(50)), and
    `account_id` is String(50). Filter shape: campaign_id IN override OR
    account_id IN default.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_

    default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    default_accounts = _bare_meta_accounts(default_accounts)
    if not default_accounts and not override_campaigns:
        return query.filter(MetaAdsCampaign.account_id == "__no_meta__")

    conditions = []
    if default_accounts:
        conditions.append(MetaAdsCampaign.account_id.in_(list(default_accounts)))
    if override_campaigns:
        conditions.append(MetaAdsCampaign.campaign_id.in_(list(override_campaigns)))
    if not conditions:
        return query.filter(MetaAdsCampaign.account_id == "__no_meta__")
    return query.filter(or_(*conditions))
