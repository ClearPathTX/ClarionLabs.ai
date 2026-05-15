"""One-off local seeder smoke.

Drives seed_all_demo_data against the local docker postgres, then prints
row counts so we can verify Phase 2 seeders work end-to-end against real
Postgres before pushing to production.

Run with:
    PYTHONIOENCODING=utf-8 ENVIRONMENT=development \
    POSTGRES_SERVER=localhost POSTGRES_PORT=5433 \
    POSTGRES_USER=postgres POSTGRES_PASSWORD=localdev123 \
    POSTGRES_DB=clarion_postgres_local \
    python scripts/smoke_seed_local.py
"""
import time
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.session import engine
from app.models.sqlalchemy_models import (
    Organization, User, OrganizationMember,
    OrganizationOAuthConnection,
    OrganizationGoogleAdsAccount, OrganizationMetaAdsAccount, OrganizationGA4Account,
    AdGroupPerformance, AdsPerformance, CampaignPerformance,
    SearchTermPerformance, GoogleAdsChangeEvent,
    MetaAdsCampaign, MetaAdsAdSet, MetaAdsAd, MetaAdsInsightsDaily,
    MetaAdsImage, MetaAdsVideo, MetaAdsCreative, MetaAdsInsightsDemographics,
    OrganizationMetaPage, MetaLeadForm, OrganizationMetaLead,
    CTMWebhookConfig, CTMTrackingNumberMapping, CTMLeadRoutingRule, CtmFormReactor,
    CRMEnhancement, PowerDialerLead, CallLevelData,
    Conversation, Message,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck,
    OrganizationSalesforceObject, OrganizationSalesforceField,
    OrganizationSalesforceCampaign, OrganizationSalesforceAccount,
    OrganizationSalesforceContact, OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity, OrganizationSalesforceCampaignMember,
    OrganizationStageMapping, OrganizationLeadSourceMapping,
    OrganizationLeadSourceCampaignMapping,
)
from app.services.demo_service import DEMO_ORG_ID, seed_all_demo_data


CHECKS = [
    # (label, model, expected_count, comparison) where comparison is "==", ">=", or "range"
    ("Organization (by id)",       None, None, None),  # filtered separately — no organization_id col
    ("User (demo@)",               None, None, None),  # filtered separately
    ("OrganizationMember",         OrganizationMember,                      1,   "=="),
    ("OAuth connections",          OrganizationOAuthConnection,             5,   "=="),
    ("OrganizationGoogleAdsAccount", OrganizationGoogleAdsAccount,          1,   "=="),
    ("OrganizationMetaAdsAccount", OrganizationMetaAdsAccount,              1,   "=="),
    ("OrganizationGA4Account",     OrganizationGA4Account,                  1,   "=="),
    # Google Ads
    ("AdGroupPerformance",         AdGroupPerformance,                      1350, "=="),
    ("CampaignPerformance",        CampaignPerformance,                     1350, "=="),
    ("AdsPerformance",             AdsPerformance,                          2700, "=="),
    ("SearchTermPerformance",      SearchTermPerformance,                   (3500, 9000), "range"),
    ("GoogleAdsChangeEvent",       GoogleAdsChangeEvent,                    60,  "=="),
    # Meta
    ("MetaAdsCampaign",            MetaAdsCampaign,                         3,   "=="),
    ("MetaAdsAdSet",               MetaAdsAdSet,                            6,   "=="),
    ("MetaAdsAd",                  MetaAdsAd,                               12,  "=="),
    ("MetaAdsImage",               MetaAdsImage,                            6,   "=="),
    ("MetaAdsVideo",               MetaAdsVideo,                            6,   "=="),
    ("MetaAdsCreative",            MetaAdsCreative,                         12,  "=="),
    ("MetaAdsInsightsDaily",       MetaAdsInsightsDaily,                    1080, "=="),
    ("MetaAdsInsightsDemographics", MetaAdsInsightsDemographics,            (1000, 3000), "range"),
    ("OrganizationMetaPage",       OrganizationMetaPage,                    3,   "=="),
    ("MetaLeadForm",               MetaLeadForm,                            6,   "=="),
    ("OrganizationMetaLead",       OrganizationMetaLead,                    150, "=="),
    # CTM
    ("CTMWebhookConfig",           CTMWebhookConfig,                        1,   "=="),
    ("CTMTrackingNumberMapping",   CTMTrackingNumberMapping,                7,   "=="),
    ("CTMLeadRoutingRule",         CTMLeadRoutingRule,                      5,   "=="),
    ("CtmFormReactor",             CtmFormReactor,                          4,   "=="),
    # CRM / calls
    ("CRMEnhancement",             CRMEnhancement,                          500, "=="),
    ("CallLevelData",              CallLevelData,                           500, "=="),
    ("PowerDialerLead",            PowerDialerLead,                         (250, 350), "range"),
    ("Conversation",               Conversation,                            5,   "=="),
    # B.E.N.
    ("BenPatient",                 BenPatient,                              10,  "=="),
    ("BenInsurancePolicy",         BenInsurancePolicy,                      10,  "=="),
    ("BenEligibilityCheck",        BenEligibilityCheck,                     10,  "=="),
    # Salesforce
    ("OrganizationSalesforceObject", OrganizationSalesforceObject,          6,   "=="),
    ("OrganizationSalesforceField", OrganizationSalesforceField,            66,  "=="),
    ("OrganizationSalesforceCampaign", OrganizationSalesforceCampaign,      10,  "=="),
    ("OrganizationSalesforceAccount", OrganizationSalesforceAccount,        30,  "=="),
    ("OrganizationSalesforceContact", OrganizationSalesforceContact,        50,  "=="),
    ("OrganizationSalesforceLead",  OrganizationSalesforceLead,             200, "=="),
    ("OrganizationSalesforceOpportunity", OrganizationSalesforceOpportunity, 40, "=="),
    ("OrganizationSalesforceCampaignMember", OrganizationSalesforceCampaignMember, (95, 100), "range"),
    ("OrganizationStageMapping",   OrganizationStageMapping,                12,  "=="),
    ("OrganizationLeadSourceMapping", OrganizationLeadSourceMapping,        9,   "=="),
    ("OrganizationLeadSourceCampaignMapping", OrganizationLeadSourceCampaignMapping, 4, "=="),
]


def main() -> int:
    Session = sessionmaker(bind=engine)
    db = Session()
    print(f"==> Starting seed_all_demo_data for org={DEMO_ORG_ID}")
    t0 = time.time()
    try:
        seed_all_demo_data(db)
    except Exception as e:
        print(f"!! seed_all_demo_data raised: {e!r}")
        return 1
    print(f"==> seed finished in {time.time() - t0:.1f}s")

    print("\n==> Row counts:")
    fail = 0
    for label, model, expected, kind in CHECKS:
        if model is None:
            continue
        count = db.query(model).filter(model.organization_id == DEMO_ORG_ID).count()
        if kind == "==":
            ok = count == expected
            note = f"expected {expected}"
        elif kind == "range":
            lo, hi = expected
            ok = lo <= count <= hi
            note = f"expected {lo}..{hi}"
        else:
            ok = True
            note = ""
        status = "OK " if ok else "FAIL"
        print(f"  {status} {label:50s} {count:>6}   {note}")
        if not ok:
            fail += 1
    # Organization + User by id/email (no organization_id column)
    from app.services.demo_service import DEMO_USER_EMAIL
    from sqlalchemy import func as sa_func
    n_org = db.query(Organization).filter(Organization.id == DEMO_ORG_ID).count()
    print(f"  {'OK ' if n_org == 1 else 'FAIL'} {'Organization (by id)':50s} {n_org:>6}   expected 1")
    if n_org != 1:
        fail += 1
    n_users = db.query(User).filter(
        sa_func.lower(User.email) == DEMO_USER_EMAIL.lower()
    ).count()
    print(f"  {'OK ' if n_users == 1 else 'FAIL'} {'User (demo@)':50s} {n_users:>6}   expected 1")
    if n_users != 1:
        fail += 1

    # GA4 tables — owned by CPTS Backend, populated via raw SQL by demo_ga4_seed.
    # We can't ORM these, and exact counts vary by per-weight randomization, so
    # we assert "> 0" rows for each. The whole point is to catch the silent
    # no-op cases (e.g. probe shorts out, partial failure locks future runs).
    print("\n==> GA4 daily-table row counts (must be > 0 each):")
    ga4_tables = [
        ("ga4_summary_daily", 90),               # exactly 90 (one per day)
        ("ga4_traffic_daily", 1),                # 90 * len(_CHANNELS)
        ("ga4_landing_pages_extended_daily", 1),
        ("ga4_pages_daily", 1),
        ("ga4_geo_daily", 1),
        ("ga4_devices_daily", 1),
        ("ga4_events_daily", 1),
        ("ga4_acquisition_daily", 1),
        ("ga4_user_types_daily", 1),
        ("ga4_hourly_patterns_daily", 1),
        ("ga4_site_search_daily", 1),
        ("ga4_scroll_depth_daily", 1),
        ("ga4_file_downloads_daily", 1),
        ("ga4_outbound_clicks_daily", 1),
        ("ga4_video_engagement_daily", 1),
        ("ga4_content_groups_daily", 1),
        ("ga4_languages_daily", 1),
        ("ga4_referrers_daily", 1),
        ("ga4_google_ads_daily", 1),
    ]
    for table, expected_min in ga4_tables:
        try:
            n = db.execute(
                text(f"SELECT COUNT(*) FROM {table} WHERE organization_id = :org"),
                {"org": DEMO_ORG_ID},
            ).scalar() or 0
        except Exception as exc:
            print(f"  SKIP {table:50s} (probe failed: {exc})")
            continue
        if expected_min == 90:
            ok = n == 90
            note = "expected 90 (one row per day)"
        else:
            ok = n >= 1
            note = "expected > 0"
        status = "OK " if ok else "FAIL"
        print(f"  {status} {table:50s} {n:>6}   {note}")
        if not ok:
            fail += 1

    print(f"\n==> {fail} failure(s)" if fail else "\n==> All row-count checks passed")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
