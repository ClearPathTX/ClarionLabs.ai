"""
Demo / Sandbox Mode Service

Generates and manages realistic demo data for sales demonstrations.
All demo data is isolated to a fixed demo organization (DEMO_ORG_ID).

Usage:
    from app.services.demo_service import seed_all_demo_data, reset_demo_data
    seed_all_demo_data(db)   # Create demo org + all sample data
    reset_demo_data(db)      # Delete + re-seed
"""
import random
import traceback
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal
from typing import List

from loguru import logger
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.encryption import encrypt_token
from app.core.saas_security import get_password_hash
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    OrganizationGA4Account,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
    OrganizationOAuthConnection,
    AdGroupPerformance,
    AdsPerformance,
    CampaignPerformance,
    GoogleAdsChangeEvent,
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
    SearchTermPerformance,
    MetaAdsCampaign,
    MetaAdsAdSet,
    MetaAdsAd,
    MetaAdsCreative,
    MetaAdsImage,
    MetaAdsVideo,
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics,
    MetaLeadForm,
    OrganizationMetaLead,
    OrganizationMetaPage,
    CRMEnhancement,
    PowerDialerLead,
    CallLevelData,
    Conversation,
    Message,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    CTMWebhookConfig,
    CTMTrackingNumberMapping,
    CTMLeadRoutingRule,
    CtmFormReactor,
    User,
)
from app.services.organization_service import initialize_organization_settings

# =============================================================================
# Demo Constants
# =============================================================================

DEMO_ORG_ID = "00000000-0000-4000-a000-000000000099"
DEMO_ORG_NAME = "Serenity Springs Recovery"
DEMO_ORG_SLUG = "demo-serenity-springs"
DEMO_USER_EMAIL = "demo@clarionlabs.ai"
DEMO_USER_PASSWORD = "DemoAccess2026!"
DEMO_MEMBER_ID = "00000000-0000-4000-a000-000000000098"
DEMO_GOOGLE_CUSTOMER_ID = 9990000001
DEMO_META_ACCOUNT_ID = "act_demo_99001"
DEMO_GOOGLE_ACCOUNT_ID = "00000000-0000-4000-a000-000000000097"
DEMO_META_ACCOUNT_UUID = "00000000-0000-4000-a000-000000000096"
DEMO_GOOGLE_OAUTH_ID = "00000000-0000-4000-a000-000000000095"
DEMO_META_OAUTH_ID = "00000000-0000-4000-a000-000000000094"
DEMO_GA4_OAUTH_ID = "00000000-0000-4000-a000-000000000093"
DEMO_GA4_ACCOUNT_ID = "00000000-0000-4000-a000-000000000092"
DEMO_GA4_PROPERTY_ID = "399900099"
DEMO_GA4_PROPERTY_NAME = "Serenity Springs - Web"
DEMO_GA4_GA_ACCOUNT_ID = "9990099"
DEMO_CTM_OAUTH_ID = "00000000-0000-4000-a000-000000000091"
DEMO_CTM_ACCOUNT_ID = "demo_ctm_99001"
DEMO_SF_OAUTH_ID = "00000000-0000-4000-a000-000000000090"
DEMO_SF_ACCOUNT_ID = "00DDEMO00000000099"  # Synthetic SF Org ID (18 chars, 00D prefix)
DEMO_SF_INSTANCE_URL = "https://demo-na999.my.salesforce.com"

# Batch size for bulk inserts to avoid overwhelming the DB
_BULK_BATCH_SIZE = 200

# Seed for reproducibility
_RNG = random.Random(42)


def _demo_uuid(suffix: str) -> str:
    """Generate a deterministic valid UUID string for demo data.

    Ensures the result is a valid UUID format (8-4-4-4-12 hex chars).
    """
    import hashlib
    hex_hash = hashlib.md5(f"demo-{suffix}".encode()).hexdigest()
    return f"{hex_hash[:8]}-{hex_hash[8:12]}-4{hex_hash[13:16]}-a{hex_hash[17:20]}-{hex_hash[20:32]}"


def is_demo_org(org_id: str) -> bool:
    """Check if an organization ID is the demo org."""
    return org_id == DEMO_ORG_ID


def is_demo_customer_id(customer_id) -> bool:
    """Check if a Google Ads customer ID belongs to the demo org.

    Accepts str or int; comparison is stringified so callers don't need to
    normalize. None returns False.
    """
    if customer_id is None:
        return False
    return str(customer_id) == str(DEMO_GOOGLE_CUSTOMER_ID)


def is_demo_meta_account_id(account_id) -> bool:
    """Check if a Meta Ads account ID belongs to the demo org."""
    if account_id is None:
        return False
    return str(account_id) == str(DEMO_META_ACCOUNT_ID)


def _bulk_insert_batched(db: Session, objects: list, batch_size: int = _BULK_BATCH_SIZE) -> int:
    """Insert objects in batches to avoid parameter count / memory issues."""
    total = 0
    for i in range(0, len(objects), batch_size):
        batch = objects[i : i + batch_size]
        db.bulk_save_objects(batch)
        db.flush()
        total += len(batch)
    return total


# =============================================================================
# Facility & Campaign Configuration
# =============================================================================

FACILITIES = [
    {
        "name": "Serenity Springs Recovery",
        "city": "Palm Beach",
        "state": "FL",
        "phone": "(555) 100-0001",
        "type": "Residential/Detox",
    },
    {
        "name": "New Horizons PHP Center",
        "city": "Scottsdale",
        "state": "AZ",
        "phone": "(555) 200-0002",
        "type": "PHP/IOP",
    },
    {
        "name": "Pathway Outpatient Services",
        "city": "Nashville",
        "state": "TN",
        "phone": "(555) 300-0003",
        "type": "Outpatient/MAT",
    },
]

# 5 campaigns per facility = 15 total
CAMPAIGN_TEMPLATES = [
    {"suffix": "Detox", "type": "Search", "daily_budget_range": (150, 300)},
    {"suffix": "Residential", "type": "Search", "daily_budget_range": (100, 250)},
    {"suffix": "Insurance VOB", "type": "Search", "daily_budget_range": (80, 200)},
    {"suffix": "Brand", "type": "Search", "daily_budget_range": (50, 100)},
    {"suffix": "Remarketing", "type": "Display", "daily_budget_range": (30, 80)},
]

# Lead name pools
FIRST_NAMES = [
    "James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda",
    "David", "Elizabeth", "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica",
    "Thomas", "Sarah", "Christopher", "Karen", "Daniel", "Lisa", "Matthew", "Nancy",
    "Anthony", "Betty", "Mark", "Margaret", "Donald", "Sandra", "Steven", "Ashley",
    "Andrew", "Dorothy", "Paul", "Kimberly", "Joshua", "Emily", "Kenneth", "Donna",
    "Kevin", "Michelle", "Brian", "Carol", "Timothy", "Amanda", "Ronald", "Melissa",
    "George", "Deborah",
]

LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson",
    "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker",
    "Young", "Allen", "King", "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores",
    "Green", "Adams", "Nelson", "Baker", "Hall", "Rivera", "Campbell", "Mitchell",
    "Carter", "Roberts",
]

LEAD_STATUSES = ["New", "Contacted", "Qualified", "VOB Verified", "Admitted", "Lost"]
LEAD_STATUS_WEIGHTS = [0.40, 0.20, 0.15, 0.10, 0.08, 0.07]

PAYERS = [
    {"name": "Aetna", "plan_type": "PPO", "member_prefix": "AET"},
    {"name": "Blue Cross Blue Shield", "plan_type": "PPO", "member_prefix": "BCBS"},
    {"name": "Cigna", "plan_type": "HMO", "member_prefix": "CIG"},
    {"name": "UnitedHealthcare", "plan_type": "EPO", "member_prefix": "UHC"},
]


# =============================================================================
# Seed Functions
# =============================================================================

def seed_demo_organization(db: Session) -> tuple:
    """Create or update the demo Organization, User, and OrganizationMember."""
    # Check if already exists
    existing_org = db.query(Organization).filter(Organization.id == DEMO_ORG_ID).first()
    if existing_org:
        logger.info("Demo organization already exists, skipping org seed")
        user = db.query(User).filter(func.lower(User.email) == DEMO_USER_EMAIL.strip().lower()).first()
        return existing_org, user

    # Create organization
    org = Organization(
        id=DEMO_ORG_ID,
        name=DEMO_ORG_NAME,
        slug=DEMO_ORG_SLUG,
        legal_name="Serenity Springs Recovery LLC",
        industry="addiction_treatment",
        npi="1234567890",
        address={
            "street": "123 Recovery Lane",
            "city": "Palm Beach",
            "state": "FL",
            "zip": "33480",
        },
        phone="(555) 100-0001",
        subscription_tier="professional",
        subscription_status="active",
        trial_ends_at=datetime.utcnow() + timedelta(days=365),
        status="active",
        add_ons={"ben": True, "media_generator": True},
    )
    initialize_organization_settings(org)

    # Mark onboarding as complete for demo
    settings = dict(org.settings)
    settings["onboarding"] = {
        "completed_steps": [
            "connect_google_ads", "connect_meta_ads", "configure_facilities",
            "import_leads", "setup_dialer", "verify_eligibility",
        ],
        "skipped_steps": [],
        "wizard_dismissed": True,
        "dashboard_dismissed": True,
        "emails_sent": {},
    }
    settings["facilities"] = [
        {"name": f["name"], "city": f["city"], "state": f["state"], "phone": f["phone"]}
        for f in FACILITIES
    ]
    org.settings = settings
    db.add(org)

    # Create demo user
    user = User(
        email=DEMO_USER_EMAIL,
        hashed_password=get_password_hash(DEMO_USER_PASSWORD),
        full_name="Demo User",
        first_name="Demo",
        last_name="User",
        user_type="saas",
        role="client",
        is_active=True,
        is_email_verified=True,
        company_name=DEMO_ORG_NAME,
        facility_name=DEMO_ORG_NAME,
        facility_npi="1234567890",
    )
    db.add(user)
    db.flush()  # Get user.id

    # Create membership
    member = OrganizationMember(
        id=DEMO_MEMBER_ID,
        organization_id=DEMO_ORG_ID,
        user_id=user.id,
        role="owner",
        status="active",
    )
    db.add(member)
    db.commit()
    logger.info(f"Created demo organization {DEMO_ORG_ID} with user {user.id}")
    return org, user


def seed_demo_connections(db: Session, user_id: int) -> None:
    """Create OrganizationOAuthConnection rows so the integrations page shows
    each service as connected. Idempotent per service — re-running adds any
    rows that are missing without touching existing ones.

    Demo connections intentionally have null token fields. The is_demo_org
    guards in oauth_token_service / Google Ads / CTM clients short-circuit
    every code path that would otherwise try to use these tokens.
    """
    existing = {
        row.service: row
        for row in db.query(OrganizationOAuthConnection)
        .filter(OrganizationOAuthConnection.organization_id == DEMO_ORG_ID)
        .all()
    }

    now = datetime.utcnow()
    created = []

    if "google_ads" not in existing:
        db.add(OrganizationOAuthConnection(
            id=DEMO_GOOGLE_OAUTH_ID,
            organization_id=DEMO_ORG_ID,
            connected_by_user_id=user_id,
            service="google_ads",
            account_id=str(DEMO_GOOGLE_CUSTOMER_ID),
            account_name="Serenity Springs - Google Ads",
            is_connected=True,
            is_healthy=True,
            connected_at=now - timedelta(days=30),
            last_refresh_at=now - timedelta(hours=1),
            last_health_check=now - timedelta(hours=1),
            label="Primary Google Ads",
        ))
        created.append("google_ads")

    if "meta_ads" not in existing:
        db.add(OrganizationOAuthConnection(
            id=DEMO_META_OAUTH_ID,
            organization_id=DEMO_ORG_ID,
            connected_by_user_id=user_id,
            service="meta_ads",
            account_id=DEMO_META_ACCOUNT_ID,
            account_name="Serenity Springs - Meta Ads",
            is_connected=True,
            is_healthy=True,
            connected_at=now - timedelta(days=25),
            last_refresh_at=now - timedelta(hours=2),
            last_health_check=now - timedelta(hours=2),
            label="Primary Meta Ads",
        ))
        created.append("meta_ads")

    if "ga4" not in existing:
        db.add(OrganizationOAuthConnection(
            id=DEMO_GA4_OAUTH_ID,
            organization_id=DEMO_ORG_ID,
            connected_by_user_id=user_id,
            service="ga4",
            account_id=DEMO_GA4_PROPERTY_ID,
            account_name=DEMO_GA4_PROPERTY_NAME,
            is_connected=True,
            is_healthy=True,
            connected_at=now - timedelta(days=28),
            last_refresh_at=now - timedelta(hours=1),
            last_health_check=now - timedelta(hours=1),
            label="Serenity Springs GA4",
        ))
        created.append("ga4")

    if "ctm" not in existing:
        db.add(OrganizationOAuthConnection(
            id=DEMO_CTM_OAUTH_ID,
            organization_id=DEMO_ORG_ID,
            connected_by_user_id=user_id,
            service="ctm",
            account_id=DEMO_CTM_ACCOUNT_ID,
            account_name="Serenity Springs - CallTrackingMetrics",
            is_connected=True,
            is_healthy=True,
            connected_at=now - timedelta(days=20),
            last_refresh_at=now - timedelta(hours=3),
            last_health_check=now - timedelta(hours=3),
            label="Primary CTM Account",
        ))
        created.append("ctm")

    if "salesforce" not in existing:
        db.add(OrganizationOAuthConnection(
            id=DEMO_SF_OAUTH_ID,
            organization_id=DEMO_ORG_ID,
            connected_by_user_id=user_id,
            service="salesforce",
            account_id=DEMO_SF_ACCOUNT_ID,
            account_name="Serenity Springs - Salesforce",
            is_connected=True,
            is_healthy=True,
            connected_at=now - timedelta(days=22),
            last_refresh_at=now - timedelta(hours=2),
            last_health_check=now - timedelta(hours=2),
            label="Primary Salesforce Org",
        ))
        created.append("salesforce")

    if created:
        db.commit()
        logger.info(f"Created demo OAuth connections: {', '.join(created)}")
    else:
        logger.info("Demo OAuth connections already exist for all services, skipping")


def seed_demo_accounts(db: Session) -> None:
    """Create per-service account rows (Google Ads, Meta Ads, GA4).

    Idempotent per service so re-running the seeder backfills any missing
    rows without disturbing existing ones. Also repairs missing
    oauth_connection_id links on rows created before the linking column
    was added.
    """
    now = datetime.utcnow()
    created = []

    # ── Google Ads ──────────────────────────────────────────────────────────
    google = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == DEMO_ORG_ID
    ).first()
    if google is None:
        db.add(OrganizationGoogleAdsAccount(
            id=DEMO_GOOGLE_ACCOUNT_ID,
            organization_id=DEMO_ORG_ID,
            customer_id=DEMO_GOOGLE_CUSTOMER_ID,
            customer_name="Serenity Springs - Google Ads",
            is_active=True,
            currency_code="USD",
            time_zone="America/New_York",
            sync_enabled=True,
            last_sync_status="success",
            last_sync_at=now - timedelta(hours=2),
            historical_sync_status="completed",
            historical_sync_completed_at=now - timedelta(days=1),
            campaigns_count=15,
            last_30_days_spend=Decimal("45230.50"),
            oauth_connection_id=DEMO_GOOGLE_OAUTH_ID,
        ))
        created.append("google_ads")
    elif not google.oauth_connection_id:
        google.oauth_connection_id = DEMO_GOOGLE_OAUTH_ID

    # ── Meta Ads ────────────────────────────────────────────────────────────
    meta = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == DEMO_ORG_ID
    ).first()
    if meta is None:
        db.add(OrganizationMetaAdsAccount(
            id=DEMO_META_ACCOUNT_UUID,
            organization_id=DEMO_ORG_ID,
            account_id=DEMO_META_ACCOUNT_ID,
            account_name="Serenity Springs - Meta Ads",
            is_active=True,
            sync_enabled=True,
            last_sync_status="success",
            last_sync_at=now - timedelta(hours=3),
            historical_sync_status="completed",
            historical_sync_completed_at=now - timedelta(days=1),
            oauth_connection_id=DEMO_META_OAUTH_ID,
        ))
        created.append("meta_ads")
    elif not meta.oauth_connection_id:
        meta.oauth_connection_id = DEMO_META_OAUTH_ID

    # ── GA4 ─────────────────────────────────────────────────────────────────
    ga4 = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id == DEMO_ORG_ID
    ).first()
    if ga4 is None:
        db.add(OrganizationGA4Account(
            id=DEMO_GA4_ACCOUNT_ID,
            organization_id=DEMO_ORG_ID,
            oauth_connection_id=DEMO_GA4_OAUTH_ID,
            property_id=DEMO_GA4_PROPERTY_ID,
            property_name=DEMO_GA4_PROPERTY_NAME,
            account_id=DEMO_GA4_GA_ACCOUNT_ID,
            account_name="Serenity Springs Recovery",
            connected_at=now - timedelta(days=28),
            is_active=True,
            sync_enabled=True,
            last_sync_at=now - timedelta(hours=2),
            last_sync_status="success",
            historical_sync_status="completed",
            historical_sync_completed_at=now - timedelta(days=1),
            initial_sync_status="completed",
            initial_sync_completed_at=now - timedelta(days=1),
        ))
        created.append("ga4")
    elif not ga4.oauth_connection_id:
        ga4.oauth_connection_id = DEMO_GA4_OAUTH_ID

    db.commit()
    if created:
        logger.info(f"Created demo service accounts: {', '.join(created)}")
    else:
        logger.info("Demo service accounts already exist, link-fixup only")


def seed_demo_ctm_config(db: Session) -> None:
    """Seed CTMWebhookConfig so the CTM integration page shows configured.

    Demo signing secret is intentionally a placeholder — the is_demo_org guard
    in the webhook receiver will reject any inbound webhook for the demo org
    before signature verification anyway. Tracking-number mappings + call
    records are seeded separately in Phase 2.4.
    """
    existing = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo CTM webhook config already exists, skipping")
        return

    now = datetime.utcnow()
    db.add(CTMWebhookConfig(
        organization_id=DEMO_ORG_ID,
        ctm_account_id=DEMO_CTM_ACCOUNT_ID,
        signing_secret_encrypted=encrypt_token("demo-ctm-placeholder-secret-do-not-use"),
        enabled=True,
        last_webhook_at=now - timedelta(hours=4),
        last_webhook_status="ok",
        webhooks_received_today=12,
        created_at=now - timedelta(days=20),
        updated_at=now - timedelta(hours=4),
    ))
    db.commit()
    logger.info("Created demo CTM webhook config")


# ─────────────────────────────────────────────────────────────────────────────
# CTM tracking numbers, routing rules, form reactors
# ─────────────────────────────────────────────────────────────────────────────

# (ctm_tracking_number_id, phone_e164, source_label, campaign_label, facility_idx, state)
_CTM_TRACKING_NUMBERS = [
    # Florida — Serenity Springs
    ("TN-DEMO-9001", "+18555000901", "Google Ads", "Serenity Springs - Detox",        0, "FL"),
    ("TN-DEMO-9002", "+18555000902", "Google Ads", "Serenity Springs - Insurance VOB",0, "FL"),
    ("TN-DEMO-9003", "+18555000903", "Meta Ads",   "Serenity Springs - Brand",        0, "FL"),
    # Arizona — New Horizons
    ("TN-DEMO-9004", "+18555000904", "Google Ads", "New Horizons - Residential",      1, "AZ"),
    ("TN-DEMO-9005", "+18555000905", "Meta Ads",   "New Horizons - Awareness",        1, "AZ"),
    # Tennessee — Pathway Recovery
    ("TN-DEMO-9006", "+18555000906", "Google Ads", "Pathway - Outpatient/MAT",        2, "TN"),
    ("TN-DEMO-9007", "+18555000907", "Direct",     "Pathway - Brand/Direct",          2, "TN"),
]


def seed_demo_ctm_tracking_numbers(db: Session) -> None:
    """Map CTM tracking numbers to facilities + sources so calls have realistic
    attribution and the CTM dashboard's "Tracking Numbers" page is populated."""
    existing = db.query(CTMTrackingNumberMapping).filter(
        CTMTrackingNumberMapping.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo CTM tracking numbers already exist, skipping")
        return

    now = datetime.utcnow()
    rows = []
    for tn_id, phone, source, campaign, fac_idx, _state in _CTM_TRACKING_NUMBERS:
        rows.append(CTMTrackingNumberMapping(
            organization_id=DEMO_ORG_ID,
            ctm_tracking_number_id=tn_id,
            phone_number=phone,
            source_label=source,
            campaign_label=campaign,
            facility_id=None,  # We don't seed crm_facilities; label-only attribution is fine for demo
            is_active=True,
            created_at=now - timedelta(days=18),
            updated_at=now - timedelta(days=1),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo CTM tracking number mappings")


def seed_demo_ctm_routing_rules(db: Session) -> None:
    """Per-org rules that route inbound CTM-sourced leads to facility queues."""
    existing = db.query(CTMLeadRoutingRule).filter(
        CTMLeadRoutingRule.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo CTM routing rules already exist, skipping")
        return

    now = datetime.utcnow()
    rules = [
        # (priority, name, match_type, match_value, assignment_type, assignment_target)
        (10,  "Florida tracking numbers → Serenity Springs queue",
         "tracking_number", "TN-DEMO-9001,TN-DEMO-9002,TN-DEMO-9003",
         "queue",        "serenity-springs-fl-queue"),
        (20,  "Arizona tracking numbers → New Horizons queue",
         "tracking_number", "TN-DEMO-9004,TN-DEMO-9005",
         "queue",        "new-horizons-az-queue"),
        (30,  "Tennessee tracking numbers → Pathway queue",
         "tracking_number", "TN-DEMO-9006,TN-DEMO-9007",
         "queue",        "pathway-tn-queue"),
        (100, "Meta-sourced leads → round-robin across all reps",
         "source",       "Meta Ads",
         "round_robin", None),
        (999, "Catch-all default",
         "any",          None,
         "round_robin", None),
    ]
    rows = []
    for priority, name, match_type, match_value, assignment_type, target in rules:
        rows.append(CTMLeadRoutingRule(
            organization_id=DEMO_ORG_ID,
            priority=priority,
            name=name,
            match_type=match_type,
            match_value=match_value,
            assignment_type=assignment_type,
            assignment_target=target,
            is_active=True,
            created_at=now - timedelta(days=18),
            updated_at=now - timedelta(days=2),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo CTM routing rules")


def seed_demo_ctm_form_reactors(db: Session) -> None:
    """CTM form reactors are the webhook endpoints CTM POSTs form submissions to.
    One per common form type — Meta lead forms get auto-mapped to these."""
    existing = db.query(CtmFormReactor).filter(
        CtmFormReactor.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo CTM form reactors already exist, skipping")
        return

    now = datetime.utcnow()
    reactors = [
        ("FRT-DEMO-001", "Insurance VOB Form Reactor", "Web - Insurance VOB"),
        ("FRT-DEMO-002", "Admissions Contact Form Reactor", "Web - Contact"),
        ("FRT-DEMO-003", "Meta Lead Form Reactor (FL)", "Meta - Florida"),
        ("FRT-DEMO-004", "Meta Lead Form Reactor (AZ/TN)", "Meta - AZ/TN"),
    ]
    rows = []
    for reactor_id, name, tracking_source in reactors:
        rows.append(CtmFormReactor(
            organization_id=DEMO_ORG_ID,
            ctm_reactor_id=reactor_id,
            name=name,
            tracking_source=tracking_source,
            receiver_url=f"https://api.calltrackingmetrics.com/api/v1/form_reactors/{reactor_id}?key=demo-placeholder-key",
            is_active=True,
            first_seen_at=now - timedelta(days=20),
            last_synced_at=now - timedelta(hours=6),
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(hours=6),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo CTM form reactors")


def seed_demo_google_ads(db: Session) -> None:
    """Generate 90 days of ad group performance data: 15 campaigns x 90 days = ~1350 rows."""
    existing = db.query(AdGroupPerformance).filter(
        AdGroupPerformance.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo ad group performance data already exists, skipping")
        return

    rng = random.Random(42)
    today = date.today()
    rows = []
    campaign_idx = 0

    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl in CAMPAIGN_TEMPLATES:
            campaign_idx += 1
            campaign_id = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            campaign_name = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            ad_group_id = campaign_id * 10 + 1
            ad_group_name = f"{tmpl['suffix']} - Primary"

            base_budget = rng.uniform(*tmpl["daily_budget_range"])

            for day_offset in range(90):
                d = today - timedelta(days=90 - day_offset)
                # Weekend reduction
                day_factor = 0.65 if d.weekday() >= 5 else 1.0
                # Slight monthly variation
                month_factor = 1.0 + 0.1 * rng.gauss(0, 1)
                month_factor = max(0.7, min(1.3, month_factor))

                daily_spend = base_budget * day_factor * month_factor
                cpc = rng.uniform(35, 85)
                clicks = max(1, int(daily_spend / cpc))
                impressions = int(clicks / rng.uniform(0.03, 0.07))
                ctr = clicks / impressions if impressions > 0 else 0
                conv_rate = rng.uniform(0.05, 0.15)
                conversions = clicks * conv_rate
                cost_per_conv = daily_spend / conversions if conversions > 0 else 0
                roas_val = rng.uniform(2.0, 6.0)
                cost_micros = int(daily_spend * 1_000_000)

                rows.append(AdGroupPerformance(
                    organization_id=DEMO_ORG_ID,
                    customer_id=DEMO_GOOGLE_CUSTOMER_ID,
                    campaign_id=campaign_id,
                    campaign_name=campaign_name,
                    ad_group_id=ad_group_id,
                    ad_group_name=ad_group_name,
                    ad_group_status="ENABLED",
                    clicks=clicks,
                    impressions=impressions,
                    click_through_rate=round(ctr, 4),
                    average_cpc=round(cpc, 2),
                    cost_micros=cost_micros,
                    conversions=round(conversions, 2),
                    cost_per_conversion=round(cost_per_conv, 2),
                    conversion_value=round(conversions * rng.uniform(500, 2000), 2),
                    roas=round(roas_val, 2),
                    device="DESKTOP",
                    date=datetime(d.year, d.month, d.day),
                ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo ad group performance rows")


def seed_demo_campaign_performance(db: Session) -> None:
    """Generate 90 days of CampaignPerformance data (used by /analytics/campaigns and KPI cost metrics)."""
    existing = db.query(CampaignPerformance).filter(
        CampaignPerformance.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo campaign performance data already exists, skipping")
        return

    rng = random.Random(47)
    today = date.today()
    rows = []
    campaign_idx = 0

    campaign_statuses = ["ENABLED"]
    campaign_types = ["SEARCH", "SEARCH", "SEARCH", "SEARCH", "DISPLAY"]

    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl_idx, tmpl in enumerate(CAMPAIGN_TEMPLATES):
            campaign_idx += 1
            campaign_id = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            campaign_name = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            base_budget = rng.uniform(*tmpl["daily_budget_range"])

            for day_offset in range(90):
                d = today - timedelta(days=90 - day_offset)
                day_factor = 0.65 if d.weekday() >= 5 else 1.0
                month_factor = max(0.7, min(1.3, 1.0 + 0.1 * rng.gauss(0, 1)))

                daily_spend = base_budget * day_factor * month_factor
                cost_micros = int(daily_spend * 1_000_000)
                cpc = rng.uniform(35, 85)
                clicks = max(1, int(daily_spend / cpc))
                impressions = int(clicks / rng.uniform(0.03, 0.07))
                ctr = clicks / impressions if impressions > 0 else 0
                conv_rate = rng.uniform(0.05, 0.15)
                conversions = clicks * conv_rate
                cost_per_conv = daily_spend / conversions if conversions > 0 else 0
                roas_val = rng.uniform(2.0, 6.0)

                rows.append(CampaignPerformance(
                    organization_id=DEMO_ORG_ID,
                    customer_id=DEMO_GOOGLE_CUSTOMER_ID,
                    campaign_id=campaign_id,
                    campaign_name=campaign_name,
                    campaign_status="ENABLED",
                    campaign_type=campaign_types[tmpl_idx],
                    cost_micros=cost_micros,
                    clicks=clicks,
                    impressions=impressions,
                    click_through_rate=round(ctr, 4),
                    average_cpc=round(cpc, 2),
                    conversions=round(conversions, 2),
                    cost_per_conversion=round(cost_per_conv, 2),
                    conversion_value=round(conversions * rng.uniform(500, 2000), 2),
                    roas=round(roas_val, 2),
                    date=datetime(d.year, d.month, d.day),
                ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo campaign performance rows")


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2.1 — Google Ads depth: ads, search terms, change events, recommendations
# ─────────────────────────────────────────────────────────────────────────────

# Responsive search ad copy per campaign template. Two ad variants per ad group
# so the demo can show A/B comparison and ad strength badges.
# (headline, description_1, description_2, ad_strength)
_DEMO_AD_CREATIVE = {
    "Detox": [
        ("Medically Supervised Detox | 24/7 Care",
         "Safe alcohol & drug detox with on-site medical staff. Most insurance accepted.",
         "Get help today — confidential phone screening in under 5 minutes.", "EXCELLENT"),
        ("Start Detox in 24 Hours",
         "Private rooms, board-certified addictionologists, accredited facility.",
         "Insurance verified while you wait. Call now for same-day admission.", "GOOD"),
    ],
    "Residential": [
        ("30 / 60 / 90-Day Residential Rehab",
         "Evidence-based inpatient treatment with individualized care plans.",
         "Dual-diagnosis specialists on staff. Insurance accepted.", "EXCELLENT"),
        ("Inpatient Addiction Treatment",
         "Heal in a structured, distraction-free environment.",
         "Free, confidential assessment. Insurance verified in minutes.", "AVERAGE"),
    ],
    "Insurance VOB": [
        ("Free Insurance Verification",
         "We bill Aetna, BCBS, Cigna, UnitedHealthcare. Find out your coverage.",
         "Instant phone or online verification. No obligation, fully confidential.", "EXCELLENT"),
        ("Does Your Insurance Cover Rehab?",
         "Most PPO plans cover residential treatment at 80–100%.",
         "Submit your member ID for an instant benefits check.", "GOOD"),
    ],
    "Brand": [
        ("__FACILITY__ — Official Site",
         "Get help directly from __FACILITY__. Licensed staff, accredited facility.",
         "Speak with admissions today. Insurance verified in minutes.", "EXCELLENT"),
        ("__FACILITY__ Admissions",
         "Talk to a real admissions counselor — not a call center.",
         "Same-day intake available. Most insurance accepted.", "GOOD"),
    ],
    # Display campaign — responsive display ad creative
    "Remarketing": [
        ("Still Considering Treatment?",
         "When you're ready, we're here. Confidential. Insurance accepted.",
         "Talk to admissions when the time is right.", "AVERAGE"),
        ("Recovery Is Possible",
         "Thousands have started their journey with __FACILITY__.",
         "Reach out when you're ready — we'll be here.", "GOOD"),
    ],
}


def seed_demo_ads_performance(db: Session) -> None:
    """Generate 90 days of AdsPerformance rows: 15 campaigns × 1 ad group × 2 ads × 90 days = 2,700.

    Builds on the campaign_id / ad_group_id scheme from seed_demo_google_ads so
    every ad ladders up to a real campaign + ad group already in the DB.
    """
    existing = db.query(AdsPerformance).filter(
        AdsPerformance.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo ads performance data already exists, skipping")
        return

    rng = random.Random(51)
    today = date.today()
    rows = []
    campaign_idx = 0

    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl_idx, tmpl in enumerate(CAMPAIGN_TEMPLATES):
            campaign_idx += 1
            campaign_id = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            campaign_name = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            ad_group_id = campaign_id * 10 + 1
            ad_group_name = f"{tmpl['suffix']} - Primary"
            is_display = tmpl_idx == 4  # Remarketing slot
            ad_type = "RESPONSIVE_DISPLAY_AD" if is_display else "RESPONSIVE_SEARCH_AD"

            creatives = _DEMO_AD_CREATIVE.get(tmpl["suffix"], _DEMO_AD_CREATIVE["Brand"])

            for ad_variant_idx, (headline, desc1, desc2, strength) in enumerate(creatives):
                ad_id = ad_group_id * 100 + ad_variant_idx + 1
                # Substitute facility name in brand/remarketing creatives
                hl = headline.replace("__FACILITY__", facility["name"])
                d1 = desc1.replace("__FACILITY__", facility["name"])
                d2 = desc2.replace("__FACILITY__", facility["name"])

                # Ad B usually performs 10-25% worse on CTR to mimic a real test
                variant_factor = 1.0 if ad_variant_idx == 0 else rng.uniform(0.75, 0.90)
                base_ctr = rng.uniform(0.045, 0.085) if not is_display else rng.uniform(0.004, 0.012)

                for day_offset in range(90):
                    d = today - timedelta(days=90 - day_offset)
                    day_factor = 0.65 if d.weekday() >= 5 else 1.0
                    month_factor = max(0.7, min(1.3, 1.0 + 0.08 * rng.gauss(0, 1)))

                    impressions = int(rng.uniform(800, 2400) * day_factor * month_factor *
                                      (0.6 if ad_variant_idx == 1 else 1.0))
                    ctr = base_ctr * variant_factor
                    clicks = max(0, int(impressions * ctr * rng.uniform(0.85, 1.15)))
                    cpc = rng.uniform(35, 85) if not is_display else rng.uniform(3, 8)
                    cost_micros = int(clicks * cpc * 1_000_000)
                    conv_rate = rng.uniform(0.05, 0.15) if not is_display else rng.uniform(0.005, 0.02)
                    conversions = round(clicks * conv_rate, 2)
                    conv_value = round(conversions * rng.uniform(500, 2000), 2)
                    cost_per_conv = round((cost_micros / 1_000_000) / conversions, 2) if conversions > 0 else 0.0
                    roas_int = int(round(conv_value / (cost_micros / 1_000_000))) if cost_micros > 0 else 0
                    engagements = int(clicks * rng.uniform(1.1, 1.4))
                    interactions = clicks + int(impressions * rng.uniform(0.001, 0.003))

                    rows.append(AdsPerformance(
                        organization_id=DEMO_ORG_ID,
                        customer_id=DEMO_GOOGLE_CUSTOMER_ID,
                        campaign_id=campaign_id,
                        campaign_name=campaign_name,
                        ad_group_id=ad_group_id,
                        ad_group_name=ad_group_name,
                        ad_id=ad_id,
                        ad_type=ad_type,
                        ad_status="ENABLED",
                        ad_strength=strength,
                        text_ad_headline=hl,
                        text_ad_description_1=d1,
                        text_ad_description_2=d2,
                        clicks=clicks,
                        impressions=impressions,
                        cost_micros=cost_micros,
                        click_through_rate=round(ctr, 4),
                        average_cpc=round(cpc, 2),
                        average_cpm=round((cost_micros / 1_000_000) / impressions * 1000, 2) if impressions > 0 else 0.0,
                        conversions=conversions,
                        conversion_value=conv_value,
                        conversion_rate=round(conv_rate, 4),
                        conversions_from_interactions_rate=round(conv_rate * 0.95, 4),
                        cost_per_conversion=cost_per_conv,
                        value_per_conversion=round(conv_value / conversions, 2) if conversions > 0 else 0.0,
                        all_conversions=round(conversions * rng.uniform(1.0, 1.2), 2),
                        all_conversions_value=round(conv_value * rng.uniform(1.0, 1.2), 2),
                        roas=roas_int,
                        engagements=engagements,
                        engagement_rate=round(engagements / impressions, 4) if impressions > 0 else 0.0,
                        interactions=interactions,
                        interaction_rate=round(interactions / impressions, 4) if impressions > 0 else 0.0,
                        device="MOBILE" if rng.random() < 0.62 else "DESKTOP",
                        date=datetime(d.year, d.month, d.day),
                    ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo ads performance rows")


# Per campaign-suffix: list of (keyword_text, keyword_match_type, [(search_term, search_term_match_type), ...])
# Search terms differ from keywords — they're the actual queries users typed.
# Remarketing is omitted (DISPLAY network, no search terms).
_DEMO_SEARCH_TERMS = {
    "Detox": [
        ("alcohol detox", "PHRASE", [
            ("alcohol detox near me", "NEAR_EXACT"),
            ("medical alcohol detox center", "BROAD"),
            ("7 day alcohol detox program", "BROAD"),
            ("inpatient alcohol detox", "PHRASE"),
        ]),
        ("drug detox center", "BROAD", [
            ("drug detox center near me", "BROAD"),
            ("opioid detox program", "BROAD"),
            ("benzo detox treatment", "BROAD"),
            ("heroin detox facility", "BROAD"),
        ]),
        ("medical detox", "EXACT", [
            ("medical detox", "EXACT"),
            ("medically supervised detox", "NEAR_EXACT"),
            ("hospital based detox program", "BROAD"),
        ]),
    ],
    "Residential": [
        ("inpatient rehab", "PHRASE", [
            ("inpatient rehab near me", "NEAR_EXACT"),
            ("30 day inpatient rehab", "BROAD"),
            ("inpatient drug rehab", "BROAD"),
            ("60 day inpatient program", "BROAD"),
        ]),
        ("residential treatment", "PHRASE", [
            ("residential addiction treatment", "PHRASE"),
            ("residential rehab program", "BROAD"),
            ("residential mental health and addiction", "BROAD"),
        ]),
    ],
    "Insurance VOB": [
        ("rehab covered by insurance", "BROAD", [
            ("does aetna cover rehab", "BROAD"),
            ("blue cross rehab coverage", "BROAD"),
            ("rehab covered by cigna", "BROAD"),
            ("united healthcare rehab benefits", "BROAD"),
            ("rehab insurance verification", "BROAD"),
        ]),
        ("verify insurance benefits rehab", "PHRASE", [
            ("verify rehab insurance benefits", "PHRASE"),
            ("free rehab insurance check", "BROAD"),
            ("instant insurance verification for treatment", "BROAD"),
        ]),
    ],
    "Brand": [
        # Brand terms are templated per-facility at loop time
        ("__BRAND__", "EXACT", [
            ("__BRAND__", "EXACT"),
            ("__BRAND__ reviews", "PHRASE"),
            ("__BRAND__ admissions", "PHRASE"),
        ]),
    ],
}

# Brand keyword/search-term root per facility index
_FACILITY_BRAND_ROOTS = [
    "serenity springs recovery",
    "new horizons php",
    "pathway outpatient",
]


def seed_demo_search_term_performance(db: Session) -> None:
    """Generate 90 days of SearchTermPerformance rows for the 12 SEARCH campaigns
    (Remarketing/DISPLAY is omitted). ~12 campaigns × ~3 keywords × ~3-4 search terms × 90 days.
    """
    existing = db.query(SearchTermPerformance).filter(
        SearchTermPerformance.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo search term performance data already exists, skipping")
        return

    rng = random.Random(53)
    today = date.today()
    rows = []
    campaign_idx = 0

    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl_idx, tmpl in enumerate(CAMPAIGN_TEMPLATES):
            campaign_idx += 1
            if tmpl["type"] == "Display":
                continue
            campaign_id = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            campaign_name = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            ad_group_id = campaign_id * 10 + 1
            ad_group_name = f"{tmpl['suffix']} - Primary"

            templates = _DEMO_SEARCH_TERMS.get(tmpl["suffix"], [])
            brand_root = _FACILITY_BRAND_ROOTS[fac_idx]

            for kw_idx, (keyword_raw, keyword_match, search_term_list) in enumerate(templates):
                keyword_text = keyword_raw.replace("__BRAND__", brand_root)
                keyword_criterion_id = ad_group_id * 1000 + kw_idx + 1

                for st_raw, st_match in search_term_list:
                    search_term = st_raw.replace("__BRAND__", brand_root)
                    # Per-search-term baseline performance — brand terms convert much better
                    is_brand = tmpl["suffix"] == "Brand"
                    base_daily_clicks = rng.uniform(3, 12) if is_brand else rng.uniform(1, 8)
                    base_cpc = rng.uniform(8, 22) if is_brand else rng.uniform(35, 95)
                    base_conv_rate = rng.uniform(0.18, 0.32) if is_brand else rng.uniform(0.04, 0.14)

                    for day_offset in range(90):
                        d = today - timedelta(days=90 - day_offset)
                        day_factor = 0.65 if d.weekday() >= 5 else 1.0
                        month_factor = max(0.6, min(1.4, 1.0 + 0.15 * rng.gauss(0, 1)))

                        clicks = max(0, int(base_daily_clicks * day_factor * month_factor))
                        if clicks == 0 and rng.random() < 0.3:
                            # Some days have no clicks at all for long-tail terms
                            continue
                        ctr_real = rng.uniform(0.04, 0.09)
                        impressions = int(clicks / ctr_real) if clicks > 0 else int(rng.uniform(10, 80))
                        cpc = base_cpc * rng.uniform(0.85, 1.15)
                        cost_micros = int(clicks * cpc * 1_000_000)
                        conv_rate = base_conv_rate * rng.uniform(0.7, 1.3)
                        conversions = round(clicks * conv_rate, 2)
                        conv_value = round(conversions * rng.uniform(500, 2000), 2)
                        cost_per_conv = round((cost_micros / 1_000_000) / conversions, 2) if conversions > 0 else 0.0

                        rows.append(SearchTermPerformance(
                            organization_id=DEMO_ORG_ID,
                            customer_id=DEMO_GOOGLE_CUSTOMER_ID,
                            campaign_id=campaign_id,
                            campaign_name=campaign_name,
                            ad_group_id=ad_group_id,
                            ad_group_name=ad_group_name,
                            keyword_criterion_id=keyword_criterion_id,
                            keyword_text=keyword_text,
                            keyword_match_type=keyword_match,
                            search_term=search_term,
                            search_term_match_type=st_match,
                            impressions=impressions,
                            clicks=clicks,
                            click_through_rate=round(clicks / impressions, 4) if impressions > 0 else 0.0,
                            cost_micros=cost_micros,
                            conversions=conversions,
                            conversions_value=conv_value,
                            conversions_from_interactions_rate=round(conv_rate * 0.95, 4),
                            conversion_rate=round(conv_rate, 4),
                            cost_per_conversion=cost_per_conv,
                            all_conversions=round(conversions * rng.uniform(1.0, 1.2), 2),
                            all_conversions_value=round(conv_value * rng.uniform(1.0, 1.2), 2),
                            average_cost=round((cost_micros / 1_000_000) / clicks, 2) if clicks > 0 else 0.0,
                            average_cpc=round(cpc, 2),
                            average_cpm=round((cost_micros / 1_000_000) / impressions * 1000, 2) if impressions > 0 else 0.0,
                            engagements=clicks,
                            engagement_rate=round(clicks / impressions, 4) if impressions > 0 else 0.0,
                            interactions=clicks,
                            interaction_rate=round(clicks / impressions, 4) if impressions > 0 else 0.0,
                            device="MOBILE" if rng.random() < 0.62 else "DESKTOP",
                            ad_network_type="SEARCH",
                            date=datetime(d.year, d.month, d.day),
                        ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo search term performance rows")


# Realistic Google Ads change events that would naturally appear in 90 days of optimization.
# (change_resource_type, resource_change_operation, days_ago_range, changed_fields, weight)
_CHANGE_EVENT_TEMPLATES = [
    ("CAMPAIGN_BUDGET", "UPDATE",  ["amount_micros"],                     3),
    ("CAMPAIGN",        "UPDATE",  ["status"],                            1),
    ("CAMPAIGN",        "UPDATE",  ["bidding_strategy_type"],             1),
    ("AD_GROUP",        "UPDATE",  ["cpc_bid_micros"],                    3),
    ("AD_GROUP",        "UPDATE",  ["status"],                            1),
    ("AD_GROUP_CRITERION", "CREATE", ["criterion.keyword.text"],          2),
    ("AD_GROUP_CRITERION", "UPDATE", ["cpc_bid_micros"],                  2),
    ("AD_GROUP_CRITERION", "REMOVE", ["status"],                          1),
    ("AD_GROUP_AD",     "CREATE",  ["ad.responsive_search_ad.headlines"], 1),
    ("AD_GROUP_AD",     "UPDATE",  ["ad.responsive_search_ad.descriptions"], 1),
    ("AD_GROUP_AD",     "REMOVE",  ["status"],                            1),
    ("CAMPAIGN_CRITERION", "CREATE", ["negative", "criterion.keyword.text"], 2),
    ("CAMPAIGN_ASSET",  "CREATE",  ["asset"],                             1),
]
_CHANGE_CLIENT_TYPES = ["GOOGLE_ADS_WEB_CLIENT", "GOOGLE_ADS_API", "GOOGLE_ADS_EDITOR"]
_CHANGE_USER_EMAILS = ["ops@clarionlabs.ai", "media@clarionlabs.ai", "automation@google.com"]


def seed_demo_google_ads_change_events(db: Session) -> None:
    """Generate ~60 change events across 90 days, distributed across the 15 demo campaigns.

    Used by the Change History page (`/change-history/...`) to demonstrate the
    "what was changed, when, and what happened after" timeline view.
    """
    existing = db.query(GoogleAdsChangeEvent).filter(
        GoogleAdsChangeEvent.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo Google Ads change events already exist, skipping")
        return

    rng = random.Random(57)
    now = datetime.now(timezone.utc)
    rows = []

    # Build campaign list
    campaigns = []
    campaign_idx = 0
    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl in CAMPAIGN_TEMPLATES:
            campaign_idx += 1
            cid = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            cname = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            campaigns.append((cid, cname))

    # Weighted template pool
    template_pool = []
    for tmpl in _CHANGE_EVENT_TEMPLATES:
        template_pool.extend([tmpl] * tmpl[3])

    # ~60 events over 90 days
    for _ in range(60):
        change_type, operation, fields, _w = rng.choice(template_pool)
        cid, cname = rng.choice(campaigns)
        ag_id = cid * 10 + 1
        ag_name = "Primary"
        days_ago = rng.uniform(0.5, 90)
        change_dt = now - timedelta(days=days_ago)
        synced_dt = change_dt + timedelta(minutes=rng.randint(2, 30))
        user_email = rng.choice(_CHANGE_USER_EMAILS)

        # Synthesize old / new resource snapshots
        old_json, new_json = _make_change_snapshot(change_type, operation, fields, rng)

        rows.append(GoogleAdsChangeEvent(
            organization_id=DEMO_ORG_ID,
            customer_id=DEMO_GOOGLE_CUSTOMER_ID,
            resource_name=f"customers/{DEMO_GOOGLE_CUSTOMER_ID}/changeEvents/{rng.randint(10**10, 10**11)}~1",
            change_resource_name=f"customers/{DEMO_GOOGLE_CUSTOMER_ID}/{change_type.lower()}s/{rng.randint(10**6, 10**9)}",
            change_date_time=change_dt,
            campaign_resource_name=f"customers/{DEMO_GOOGLE_CUSTOMER_ID}/campaigns/{cid}",
            ad_group_resource_name=f"customers/{DEMO_GOOGLE_CUSTOMER_ID}/adGroups/{ag_id}",
            asset_resource_name="",
            change_resource_type=change_type,
            resource_change_operation=operation,
            user_email=user_email,
            user_email_hash=None,
            client_type=rng.choice(_CHANGE_CLIENT_TYPES),
            changed_fields={"paths": fields},
            old_resource_json=old_json,
            new_resource_json=new_json,
            synced_at=synced_dt,
            campaign_id=cid,
            campaign_name=cname,
            ad_group_id=ag_id,
            ad_group_name=ag_name,
            asset_id=None,
            asset_name=None,
        ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo Google Ads change events")


def _make_change_snapshot(change_type: str, operation: str, fields: list, rng: random.Random) -> tuple:
    """Build (old_resource_json, new_resource_json) for a change event.

    For CREATE the old is None; for REMOVE the new is None. Otherwise both are populated.
    """
    if change_type == "CAMPAIGN_BUDGET":
        old_amt = rng.choice([50, 75, 100, 150, 200, 250]) * 1_000_000
        new_amt = old_amt + rng.choice([-50, -25, 25, 50, 75]) * 1_000_000
        return (
            {"amount_micros": old_amt},
            {"amount_micros": max(10_000_000, new_amt)},
        )
    if change_type == "AD_GROUP" and "cpc_bid_micros" in fields:
        old_bid = rng.choice([2, 3, 4, 5, 6]) * 1_000_000
        new_bid = old_bid + rng.choice([-1, -500_000, 500_000, 1]) * 1
        return (
            {"cpc_bid_micros": old_bid},
            {"cpc_bid_micros": max(500_000, new_bid)},
        )
    if change_type == "AD_GROUP_CRITERION":
        kw = rng.choice(["luxury detox", "private rehab", "alcohol treatment center",
                         "drug rehab program", "rehab insurance covered"])
        if operation == "CREATE":
            return None, {"criterion": {"keyword": {"text": kw, "match_type": "PHRASE"}}}
        if operation == "REMOVE":
            return {"status": "ENABLED"}, {"status": "REMOVED"}
        # UPDATE
        return (
            {"cpc_bid_micros": rng.choice([2, 3, 4]) * 1_000_000},
            {"cpc_bid_micros": rng.choice([3, 4, 5]) * 1_000_000},
        )
    if change_type == "AD_GROUP_AD":
        if operation == "CREATE":
            return None, {"ad": {"responsive_search_ad": {"headlines": [
                {"text": "Get Help Today"}, {"text": "Insurance Accepted"},
                {"text": "Same-Day Admission"},
            ]}}}
        if operation == "REMOVE":
            return {"status": "ENABLED"}, {"status": "REMOVED"}
        return (
            {"ad": {"responsive_search_ad": {"descriptions": [{"text": "Old copy"}]}}},
            {"ad": {"responsive_search_ad": {"descriptions": [{"text": "New conversion-tested copy"}]}}},
        )
    if change_type == "CAMPAIGN_CRITERION":
        neg_kw = rng.choice(["free rehab", "rehab jobs", "rehab reviews", "rehab cost",
                             "drug test", "drug rehab cell phone"])
        return None, {"negative": True, "criterion": {"keyword": {"text": neg_kw, "match_type": "PHRASE"}}}
    if change_type == "CAMPAIGN_ASSET":
        return None, {"asset": f"customers/{rng.randint(10**9, 10**10)}/assets/{rng.randint(10**6, 10**9)}"}
    if change_type == "CAMPAIGN" and "status" in fields:
        return {"status": "PAUSED"}, {"status": "ENABLED"}
    if change_type == "CAMPAIGN" and "bidding_strategy_type" in fields:
        return {"bidding_strategy_type": "MANUAL_CPC"}, {"bidding_strategy_type": "MAXIMIZE_CONVERSIONS"}
    # Default
    return {"status": "OLD"}, {"status": "NEW"}


# Positive keyword recommendations (promote a search term into a managed keyword)
# (campaign_suffix, search_term_template, recommended_match_type, opportunity_score,
#  confidence, conversions, cost, ctr, cpa, volume, estimated_monthly_impact)
_DEMO_KEYWORD_PROMOTIONS = [
    ("Detox", "luxury alcohol detox florida",     "PHRASE", 87, 92, 18, 4250.00, 0.072, 236.11, 142, 14_500),
    ("Detox", "private medical detox program",    "EXACT",  82, 88, 12, 2980.00, 0.058, 248.33,  98,  9_800),
    ("Residential", "ppo covered rehab",          "PHRASE", 84, 90, 22, 5840.00, 0.064, 265.45, 220, 18_200),
    ("Residential", "30 day inpatient drug rehab","PHRASE", 79, 86, 16, 4120.00, 0.061, 257.50, 165, 12_500),
    ("Insurance VOB", "aetna ppo rehab coverage", "PHRASE", 91, 95, 28, 5200.00, 0.078, 185.71, 310, 22_000),
    ("Insurance VOB", "bcbs rehab benefits check","EXACT",  86, 92, 21, 3950.00, 0.071, 188.10, 245, 17_800),
    ("Brand", "__BRAND__ reviews",                "EXACT",  88, 94, 14, 1280.00, 0.124, 91.43,  180, 11_200),
    ("Detox", "medically supervised drug detox",  "PHRASE", 76, 84,  9, 2640.00, 0.054, 293.33,  85,  8_400),
    ("Residential", "60 day residential program", "PHRASE", 72, 80,  7, 2010.00, 0.049, 287.14,  72,  6_900),
    ("Insurance VOB", "cigna addiction treatment","BROAD",  74, 82, 11, 2780.00, 0.057, 252.73, 132,  9_500),
]

# Negative keyword recommendations (block wasteful search terms)
# (campaign_suffix, search_term_template, reason, risk_score, confidence, clicks, cost, conversions,
#  estimated_monthly_savings)
_DEMO_NEGATIVE_PROMOTIONS = [
    ("Detox",          "free rehab no insurance",      "no_conversions",       89, 94, 48, 2160.00, 0,  6_800),
    ("Detox",          "rehab cell phone",             "wrong_intent",         95, 98, 32, 1280.00, 0,  4_200),
    ("Residential",    "rehab jobs near me",           "wrong_intent",         97, 99, 64, 2880.00, 0,  9_100),
    ("Residential",    "rehab reviews complaints",     "wrong_intent",         84, 88, 28, 1340.00, 0,  4_500),
    ("Insurance VOB",  "rehab cost without insurance", "no_conversions",       82, 87, 41, 1980.00, 0,  6_200),
    ("Insurance VOB",  "medicaid rehab",               "low_conversion_rate",  76, 82, 56, 2240.00, 1,  3_900),
    ("Brand",          "__BRAND__ lawsuit",            "wrong_intent",         92, 96, 18,  720.00, 0,  2_400),
    ("Detox",          "12 step meetings near me",     "wrong_intent",         78, 85, 38, 1520.00, 0,  4_800),
    ("Residential",    "rehab gym workouts",           "wrong_intent",         96, 98, 22,  880.00, 0,  2_900),
    ("Insurance VOB",  "obamacare rehab coverage",     "low_conversion_rate",  71, 78, 44, 1760.00, 1,  3_200),
]


def seed_demo_keyword_recommendations(db: Session) -> None:
    """Seed positive (add-as-keyword) and negative (add-as-negative) recommendations.

    Tied to the seeded SEARCH campaigns so when a user clicks through to the
    Recommendations page they see actionable items grouped by campaign that
    actually exist in the demo data.
    """
    has_positive = db.query(SearchTermKeywordRecommendation).filter(
        SearchTermKeywordRecommendation.organization_id == DEMO_ORG_ID
    ).first()
    has_negative = db.query(SearchTermNegativeKeywordRecommendation).filter(
        SearchTermNegativeKeywordRecommendation.organization_id == DEMO_ORG_ID
    ).first()
    if has_positive and has_negative:
        logger.info("Demo keyword recommendations already exist, skipping")
        return

    rng = random.Random(59)
    now = datetime.utcnow()

    # Index campaigns by (facility_idx, suffix) → (campaign_id, campaign_name)
    campaign_lookup = {}
    campaign_idx = 0
    for fac_idx, facility in enumerate(FACILITIES):
        for tmpl in CAMPAIGN_TEMPLATES:
            campaign_idx += 1
            cid = DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx
            cname = f"{facility['name']} - {tmpl['suffix']} | {facility['city']}"
            campaign_lookup.setdefault(tmpl["suffix"], []).append((fac_idx, cid, cname))

    positive_rows = []
    negative_rows = []

    if not has_positive:
        for (suffix, term_tpl, match, opp, conf, convs, cost, ctr, cpa, vol, impact) in _DEMO_KEYWORD_PROMOTIONS:
            # Pick a random facility variant for this campaign suffix
            fac_idx, cid, cname = rng.choice(campaign_lookup[suffix])
            search_term = term_tpl.replace("__BRAND__", _FACILITY_BRAND_ROOTS[fac_idx])
            created_dt = now - timedelta(days=rng.randint(2, 14))
            positive_rows.append(SearchTermKeywordRecommendation(
                organization_id=DEMO_ORG_ID,
                campaign_id=cid,
                campaign_name=cname,
                search_term=search_term,
                opportunity_score=float(opp),
                confidence=float(conf),
                conversions=convs,
                cost=cost,
                ctr=ctr,
                cpa=cpa,
                volume=vol,
                recommended_match_type=match.lower(),
                estimated_monthly_impact=float(impact),
                status="pending",
                created_at=created_dt,
            ))

    if not has_negative:
        for (suffix, term_tpl, reason, risk, conf, clicks, cost, convs, savings) in _DEMO_NEGATIVE_PROMOTIONS:
            fac_idx, cid, cname = rng.choice(campaign_lookup[suffix])
            search_term = term_tpl.replace("__BRAND__", _FACILITY_BRAND_ROOTS[fac_idx])
            created_dt = now - timedelta(days=rng.randint(2, 14))
            negative_rows.append(SearchTermNegativeKeywordRecommendation(
                organization_id=DEMO_ORG_ID,
                campaign_id=cid,
                campaign_name=cname,
                search_term=search_term,
                risk_score=float(risk),
                confidence=float(conf),
                clicks=clicks,
                cost=cost,
                conversions=convs,
                reason=reason,
                recommended_match_type="phrase",
                estimated_monthly_savings=float(savings),
                status="pending",
                created_at=created_dt,
            ))

    if positive_rows:
        _bulk_insert_batched(db, positive_rows)
    if negative_rows:
        _bulk_insert_batched(db, negative_rows)
    db.commit()
    logger.info(
        f"Created {len(positive_rows)} positive + {len(negative_rows)} negative keyword recommendations"
    )


def seed_demo_meta_ads(db: Session) -> None:
    """Generate 90 days of Meta Ads data: campaigns, ad sets, images, videos,
    creatives, ads, and daily insights. The creative→ad→adset→campaign chain
    is fully linked so the Meta Ads tab in the UI can render thumbnails and ad
    copy alongside spend metrics.
    """
    existing = db.query(MetaAdsCampaign).filter(
        MetaAdsCampaign.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo Meta Ads data already exists, skipping")
        return

    import hashlib

    rng = random.Random(43)
    today = date.today()
    campaigns = []
    ad_sets = []
    ads = []
    images = []
    videos = []
    creatives = []
    insights = []

    meta_objectives = ["OUTCOME_LEADS", "OUTCOME_AWARENESS", "OUTCOME_TRAFFIC"]
    ad_set_goals = ["LEAD_GENERATION", "REACH", "LINK_CLICKS"]

    # Ad copy library — per facility, per media type
    # (headline, body, cta_type, link_url_path)
    _META_AD_COPY = {
        0: [  # Florida — Serenity Springs
            ("Insurance-Covered Detox in Florida",
             "Most PPO plans cover treatment 80–100%. Get verified in minutes — free, confidential.",
             "LEARN_MORE", "/florida-detox"),
            ("Treatment Starts Today",
             "Private rooms, 24/7 medical staff, accredited facility. Speak with admissions now.",
             "GET_OFFER", "/admissions"),
        ],
        1: [  # Arizona — New Horizons
            ("Scottsdale PHP / IOP Program",
             "Day-treatment program with evening options. Most insurance accepted.",
             "LEARN_MORE", "/arizona-php"),
            ("Recovery Without Pause",
             "Continue work and family while getting evidence-based care.",
             "GET_OFFER", "/arizona-iop"),
        ],
        2: [  # Tennessee — Pathway
            ("Outpatient MAT in Nashville",
             "Medication-assisted treatment with full clinical support. Insurance verified fast.",
             "LEARN_MORE", "/nashville-mat"),
            ("Recovery, Reimagined",
             "Outpatient that fits your life — clinical excellence, real flexibility.",
             "GET_OFFER", "/outpatient"),
        ],
    }

    for fac_idx, facility in enumerate(FACILITIES):
        campaign_id = f"DEMO_C_{fac_idx + 1:03d}"
        campaign_name = f"{facility['name']} - Lead Gen | {facility['state']}"

        campaigns.append(MetaAdsCampaign(
            campaign_id=campaign_id,
            organization_id=DEMO_ORG_ID,
            account_id=DEMO_META_ACCOUNT_ID,
            name=campaign_name,
            objective=meta_objectives[fac_idx],
            status="ACTIVE",
            effective_status="ACTIVE",
            daily_budget=rng.randint(5000, 15000),  # cents
            meta_created_time=datetime.utcnow() - timedelta(days=60),
        ))

        # 2 ad sets per campaign
        for as_idx in range(2):
            adset_id = f"DEMO_AS_{fac_idx + 1:03d}_{as_idx + 1:02d}"
            age_min = 25 if as_idx == 0 else 35
            age_max = 34 if as_idx == 0 else 54
            adset_name = f"{facility['city']} | Ages {age_min}-{age_max}"

            ad_sets.append(MetaAdsAdSet(
                adset_id=adset_id,
                organization_id=DEMO_ORG_ID,
                account_id=DEMO_META_ACCOUNT_ID,
                campaign_id=campaign_id,
                name=adset_name,
                status="ACTIVE",
                effective_status="ACTIVE",
                optimization_goal=ad_set_goals[fac_idx],
                billing_event="IMPRESSIONS",
                targeting={
                    "age_min": age_min,
                    "age_max": age_max,
                    "geo_locations": {"cities": [{"key": facility["city"]}]},
                    "interests": [
                        {"id": "6003", "name": "Addiction recovery"},
                        {"id": "6004", "name": "Mental health"},
                    ],
                },
                meta_created_time=datetime.utcnow() - timedelta(days=55),
            ))

            # 2 ads per ad set
            for ad_idx in range(2):
                ad_id = f"DEMO_AD_{fac_idx + 1:03d}_{as_idx + 1:02d}_{ad_idx + 1:02d}"
                media = "image" if ad_idx == 0 else "video"
                ad_name = f"{facility['name']} - {'Static' if media == 'image' else 'Video'} | {adset_name}"
                copy_idx = as_idx % len(_META_AD_COPY[fac_idx])
                headline, body, cta, link_path = _META_AD_COPY[fac_idx][copy_idx]
                creative_id = f"DEMO_CR_{fac_idx + 1:03d}_{as_idx + 1:02d}_{ad_idx + 1:02d}"

                image_hash = None
                video_id = None
                if media == "image":
                    image_hash = hashlib.md5(f"img_{ad_id}".encode()).hexdigest()
                    images.append(MetaAdsImage(
                        organization_id=DEMO_ORG_ID,
                        image_hash=image_hash,
                        account_id=DEMO_META_ACCOUNT_ID,
                        s3_path=f"meta-images/{DEMO_META_ACCOUNT_ID}/{image_hash}.jpg",
                        original_url=f"https://scontent.fdemo.fbcdn.net/{image_hash}.jpg",
                        name=f"{facility['name']} static creative {ad_idx + 1}",
                        width=1080,
                        height=1080,
                        meta_created_time=datetime.utcnow() - timedelta(days=52),
                        downloaded_at=datetime.utcnow() - timedelta(days=51),
                        download_status="success",
                    ))
                else:
                    video_id = f"DEMO_V_{fac_idx + 1:03d}_{as_idx + 1:02d}_{ad_idx + 1:02d}"
                    videos.append(MetaAdsVideo(
                        organization_id=DEMO_ORG_ID,
                        video_id=video_id,
                        account_id=DEMO_META_ACCOUNT_ID,
                        title=f"{facility['name']} - {headline}",
                        description=body,
                        length_seconds=round(rng.uniform(15.0, 45.0), 1),
                        format="MP4",
                        width=1080,
                        height=1080,
                        s3_thumbnail_path=f"thumbnails/{DEMO_META_ACCOUNT_ID}/{video_id}_thumb.jpg",
                        s3_video_path=f"videos/{DEMO_META_ACCOUNT_ID}/{video_id}.mp4",
                        thumbnail_url=f"https://scontent.fdemo.fbcdn.net/{video_id}_thumb.jpg",
                        download_status="success",
                        meta_created_time=datetime.utcnow() - timedelta(days=52),
                        downloaded_at=datetime.utcnow() - timedelta(days=51),
                    ))

                creatives.append(MetaAdsCreative(
                    creative_id=creative_id,
                    organization_id=DEMO_ORG_ID,
                    account_id=DEMO_META_ACCOUNT_ID,
                    name=f"{facility['name']} {media} creative {as_idx + 1}.{ad_idx + 1}",
                    headline=headline,
                    body=body,
                    cta_type=cta,
                    link_url=f"https://serenityspringsrecovery.com{link_path}",
                    link_destination_display_url="serenityspringsrecovery.com",
                    image_hash=image_hash,
                    video_id=video_id,
                    thumbnail_url=(
                        f"https://scontent.fdemo.fbcdn.net/{image_hash}.jpg"
                        if image_hash else f"https://scontent.fdemo.fbcdn.net/{video_id}_thumb.jpg"
                    ),
                    thumbnail_s3_path=(
                        f"meta-images/{DEMO_META_ACCOUNT_ID}/{image_hash}.jpg"
                        if image_hash else f"thumbnails/{DEMO_META_ACCOUNT_ID}/{video_id}_thumb.jpg"
                    ),
                    thumbnail_download_status="success",
                    creative_type="LINK" if image_hash else "VIDEO",
                ))

                ads.append(MetaAdsAd(
                    ad_id=ad_id,
                    organization_id=DEMO_ORG_ID,
                    account_id=DEMO_META_ACCOUNT_ID,
                    campaign_id=campaign_id,
                    adset_id=adset_id,
                    creative_id=creative_id,
                    name=ad_name,
                    status="ACTIVE",
                    effective_status="ACTIVE",
                    image_hash=image_hash,
                    video_id=video_id,
                    media_type=media,
                    meta_created_time=datetime.utcnow() - timedelta(days=50),
                ))

                # 90 days of daily insights per ad
                for day_offset in range(90):
                    d = today - timedelta(days=90 - day_offset)
                    day_factor = 0.7 if d.weekday() >= 5 else 1.0
                    month_factor = max(0.7, min(1.3, 1.0 + 0.1 * rng.gauss(0, 1)))

                    spend = rng.uniform(20, 80) * day_factor * month_factor
                    impressions = int(spend / rng.uniform(0.015, 0.025) * 1000)
                    reach = int(impressions * rng.uniform(0.75, 0.95))
                    frequency = round(impressions / reach, 2) if reach > 0 else 0.0
                    clicks = int(impressions * rng.uniform(0.015, 0.03))
                    unique_clicks = int(clicks * rng.uniform(0.82, 0.95))
                    inline_link_clicks = int(clicks * rng.uniform(0.65, 0.85))
                    ctr = (clicks / impressions * 100) if impressions > 0 else 0
                    cpc = spend / clicks if clicks > 0 else 0
                    cpm = (spend / impressions * 1000) if impressions > 0 else 0

                    lead_count = max(0, int(clicks * rng.uniform(0.08, 0.20)))
                    actions_data = [
                        {"action_type": "lead", "value": str(lead_count)},
                        {"action_type": "link_click", "value": str(clicks)},
                        {"action_type": "page_engagement", "value": str(int(clicks * 1.3))},
                    ] if lead_count > 0 else None

                    # Video-specific metrics for video ads
                    video_metrics = {}
                    if media == "video":
                        plays = int(impressions * rng.uniform(0.55, 0.75))
                        video_metrics = {
                            "video_play_actions": [{"action_type": "video_view", "value": str(plays)}],
                            "video_p25_watched": [{"action_type": "video_view", "value": str(int(plays * 0.72))}],
                            "video_p50_watched": [{"action_type": "video_view", "value": str(int(plays * 0.48))}],
                            "video_p75_watched": [{"action_type": "video_view", "value": str(int(plays * 0.30))}],
                            "video_p100_watched": [{"action_type": "video_view", "value": str(int(plays * 0.18))}],
                            "video_thruplay": [{"action_type": "video_view", "value": str(int(plays * 0.22))}],
                        }

                    insights.append(MetaAdsInsightsDaily(
                        organization_id=DEMO_ORG_ID,
                        ad_id=ad_id,
                        account_id=DEMO_META_ACCOUNT_ID,
                        campaign_id=campaign_id,
                        adset_id=adset_id,
                        date=datetime(d.year, d.month, d.day),
                        impressions=impressions,
                        reach=reach,
                        frequency=frequency,
                        spend=round(spend, 2),
                        clicks=clicks,
                        unique_clicks=unique_clicks,
                        inline_link_clicks=inline_link_clicks,
                        ctr=round(ctr, 4),
                        cpc=round(cpc, 2),
                        cpm=round(cpm, 2),
                        actions=actions_data,
                        quality_ranking=rng.choice(["ABOVE_AVERAGE_35", "AVERAGE", "BELOW_AVERAGE_10"]),
                        engagement_rate_ranking=rng.choice(["ABOVE_AVERAGE_35", "AVERAGE"]),
                        **video_metrics,
                    ))

    _bulk_insert_batched(db, campaigns)
    _bulk_insert_batched(db, ad_sets)
    _bulk_insert_batched(db, images)
    _bulk_insert_batched(db, videos)
    _bulk_insert_batched(db, creatives)
    _bulk_insert_batched(db, ads)
    _bulk_insert_batched(db, insights)
    db.commit()
    logger.info(
        f"Created demo Meta Ads: {len(campaigns)} campaigns, {len(ad_sets)} ad sets, "
        f"{len(images)} images, {len(videos)} videos, {len(creatives)} creatives, "
        f"{len(ads)} ads, {len(insights)} daily insight rows"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2.2 — Meta Ads depth: demographics, pages, lead forms, organization_meta_leads
# ─────────────────────────────────────────────────────────────────────────────

# Age × gender distribution weights for behavioral health Meta audiences.
# (age_bucket, gender, weight) — weights sum doesn't need to be 1; they're
# used proportionally to split each ad-day's impressions/spend.
_META_DEMO_BUCKETS = [
    ("18-24", "male",    0.04),
    ("18-24", "female",  0.06),
    ("25-34", "male",    0.14),
    ("25-34", "female",  0.18),
    ("35-44", "male",    0.13),
    ("35-44", "female",  0.16),
    ("45-54", "male",    0.08),
    ("45-54", "female",  0.10),
    ("55-64", "male",    0.03),
    ("55-64", "female",  0.04),
    ("65+",   "male",    0.01),
    ("65+",   "female",  0.02),
    # Unknown gender bucket — small but real
    ("25-34", "unknown", 0.005),
    ("35-44", "unknown", 0.005),
]


def seed_demo_meta_demographics(db: Session) -> None:
    """Generate weekly demographic snapshots for each ad over 12 weeks.

    12 ads × 12 weeks × 14 (age × gender) buckets = ~2,016 rows. Distribution is
    skewed toward 25-54 — the realistic audience for behavioral health treatment.
    """
    existing = db.query(MetaAdsInsightsDemographics).filter(
        MetaAdsInsightsDemographics.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo Meta demographics already exist, skipping")
        return

    rng = random.Random(61)
    today = date.today()
    rows = []

    # Discover ads we already seeded
    ad_recs = db.query(MetaAdsAd).filter(MetaAdsAd.organization_id == DEMO_ORG_ID).all()
    if not ad_recs:
        logger.warning("No demo Meta ads found — run seed_demo_meta_ads first; skipping demographics")
        return

    for week_idx in range(12):
        snap_date = today - timedelta(days=(11 - week_idx) * 7)
        for ad in ad_recs:
            # Base weekly impressions per ad ≈ 35k–80k
            week_impressions = rng.uniform(35_000, 80_000)
            week_spend = week_impressions / 1000 * rng.uniform(15, 22)  # CPM-driven
            week_clicks = int(week_impressions * rng.uniform(0.015, 0.03))

            for age, gender, weight in _META_DEMO_BUCKETS:
                # Per-bucket jitter so the distribution isn't perfectly clean
                jitter = rng.uniform(0.85, 1.15)
                bucket_impressions = int(week_impressions * weight * jitter)
                if bucket_impressions < 50:
                    continue  # Skip near-empty buckets
                bucket_reach = int(bucket_impressions * rng.uniform(0.78, 0.92))
                bucket_spend = round(week_spend * weight * jitter, 2)
                bucket_clicks = int(week_clicks * weight * jitter)
                bucket_inline = int(bucket_clicks * rng.uniform(0.65, 0.85))
                bucket_leads = max(0, int(bucket_clicks * rng.uniform(0.06, 0.18)))

                rows.append(MetaAdsInsightsDemographics(
                    organization_id=DEMO_ORG_ID,
                    ad_id=ad.ad_id,
                    account_id=DEMO_META_ACCOUNT_ID,
                    campaign_id=ad.campaign_id,
                    adset_id=ad.adset_id,
                    date=datetime(snap_date.year, snap_date.month, snap_date.day),
                    age=age,
                    gender=gender,
                    impressions=bucket_impressions,
                    reach=bucket_reach,
                    spend=bucket_spend,
                    clicks=bucket_clicks,
                    inline_link_clicks=bucket_inline,
                    actions=[{"action_type": "lead", "value": str(bucket_leads)}] if bucket_leads else None,
                ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo Meta demographic rows")


# (page_id, page_name, facility_idx)
_DEMO_META_PAGES = [
    ("PAGE_DEMO_FL_001", "Serenity Springs Recovery", 0),
    ("PAGE_DEMO_AZ_002", "New Horizons PHP Center",   1),
    ("PAGE_DEMO_TN_003", "Pathway Outpatient Services", 2),
]

# (form_id_suffix, form_name, page_idx, ctm_reactor_idx_or_None)
# ctm_reactor_idx maps to _CTM_FORM_REACTORS list index from Phase 2.4
_DEMO_META_LEAD_FORMS = [
    ("F_DEMO_VOB_FL", "Florida — Insurance VOB Form",        0, 2),  # Meta FL reactor
    ("F_DEMO_INTAKE_FL", "Florida — Admissions Intake Form", 0, 1),  # Web contact reactor
    ("F_DEMO_VOB_AZ", "Arizona — Insurance VOB Form",        1, 3),  # Meta AZ/TN reactor
    ("F_DEMO_LEAD_AZ", "Arizona — Lead Gen Form",            1, 3),
    ("F_DEMO_OUTPATIENT_TN", "Tennessee — Outpatient Inquiry", 2, 3),
    ("F_DEMO_GENERAL_TN", "Tennessee — General Inquiry",     2, None),  # No CTM forwarding yet
]


def seed_demo_meta_pages_and_forms(db: Session) -> None:
    """Seed OrganizationMetaPage (3) and MetaLeadForm (6) for the demo org.

    Pages are wired to the demo Meta OAuth connection. Lead forms link back to
    existing CtmFormReactor rows from Phase 2.4 where applicable so the CTM
    forwarding UI displays a populated state.
    """
    existing_pages = db.query(OrganizationMetaPage).filter(
        OrganizationMetaPage.organization_id == DEMO_ORG_ID
    ).first()
    existing_forms = db.query(MetaLeadForm).filter(
        MetaLeadForm.organization_id == DEMO_ORG_ID
    ).first()
    if existing_pages and existing_forms:
        logger.info("Demo Meta pages + lead forms already exist, skipping")
        return

    now = datetime.utcnow()

    # Look up CTM form reactors (seeded in Phase 2.4) so we can wire forwarding
    reactors_by_id = {
        r.ctm_reactor_id: r
        for r in db.query(CtmFormReactor)
        .filter(CtmFormReactor.organization_id == DEMO_ORG_ID)
        .all()
    }
    # ctm_reactor_idx → reactor_id mapping
    reactor_id_by_idx = {
        0: "FRT-DEMO-001",  # Insurance VOB
        1: "FRT-DEMO-002",  # Admissions Contact
        2: "FRT-DEMO-003",  # Meta FL
        3: "FRT-DEMO-004",  # Meta AZ/TN
    }

    page_rows = []
    page_uuid_by_id = {}

    if not existing_pages:
        for fac_idx, (page_id, page_name, _) in enumerate(_DEMO_META_PAGES):
            page_uuid = _demo_uuid(f"metapage{fac_idx + 1}")
            page_uuid_by_id[page_id] = page_uuid
            page_rows.append(OrganizationMetaPage(
                id=page_uuid,
                organization_id=DEMO_ORG_ID,
                oauth_connection_id=DEMO_META_OAUTH_ID,
                page_id=page_id,
                page_name=page_name,
                page_access_token_encrypted=None,  # demo stub — is_demo guards prevent use
                is_active=True,
                is_subscribed=True,
                subscription_error=None,
                connected_at=now - timedelta(days=28),
                last_lead_received_at=now - timedelta(hours=rng_choice_hours()),
                leads_count=0,  # backfilled by the seed_demo_organization_meta_leads step
            ))
        db.add_all(page_rows)
        db.flush()
    else:
        # Re-use existing page UUIDs in case only forms are missing
        for p in db.query(OrganizationMetaPage).filter(
            OrganizationMetaPage.organization_id == DEMO_ORG_ID
        ).all():
            page_uuid_by_id[p.page_id] = p.id

    form_rows = []
    if not existing_forms:
        for form_suffix, form_name, page_idx, reactor_idx in _DEMO_META_LEAD_FORMS:
            page_id, _, _ = _DEMO_META_PAGES[page_idx]
            page_uuid = page_uuid_by_id.get(page_id)
            reactor = reactors_by_id.get(reactor_id_by_idx.get(reactor_idx)) if reactor_idx is not None else None
            form_rows.append(MetaLeadForm(
                id=_demo_uuid(f"metaform{form_suffix}"),
                organization_id=DEMO_ORG_ID,
                page_id_ref=page_uuid,
                page_id=page_id,
                form_id=form_suffix,
                form_name=form_name,
                first_seen_at=now - timedelta(days=25),
                last_seen_at=now - timedelta(hours=2),
                meta_created_time=now - timedelta(days=27),
                ctm_receiver_url=reactor.receiver_url if reactor else None,
                ctm_form_reactor_id=reactor.id if reactor else None,
                forwarding_enabled=reactor is not None,
                last_forwarded_at=(now - timedelta(hours=3)) if reactor else None,
                last_forward_status_code=200 if reactor else None,
                forward_error_count=0,
                linked_ads=None,
            ))
        _bulk_insert_batched(db, form_rows)

    db.commit()
    logger.info(
        f"Created demo Meta scaffolding: {len(page_rows)} pages, {len(form_rows)} lead forms"
    )


def rng_choice_hours() -> int:
    """Small helper for `last_lead_received_at` jitter (1-12h)."""
    return random.Random().randint(1, 12)


def seed_demo_organization_meta_leads(db: Session) -> None:
    """Seed ~150 OrganizationMetaLead rows over the last 90 days.

    Attribution wires each lead to one of the 12 demo Meta ads. Status
    distribution mirrors the CRM lead distribution: most new/contacted, fewer
    qualified/promoted. PII columns use EncryptedString (auto-encrypted) +
    SHA256 hashes for dedup (computed best-effort when PII_HASH_KEY is set).
    """
    existing = db.query(OrganizationMetaLead).filter(
        OrganizationMetaLead.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo organization Meta leads already exist, skipping")
        return

    from app.core.pii_encryption import compute_pii_hash

    pages = db.query(OrganizationMetaPage).filter(
        OrganizationMetaPage.organization_id == DEMO_ORG_ID
    ).all()
    forms = db.query(MetaLeadForm).filter(
        MetaLeadForm.organization_id == DEMO_ORG_ID
    ).all()
    ads = db.query(MetaAdsAd).filter(MetaAdsAd.organization_id == DEMO_ORG_ID).all()
    if not pages or not forms or not ads:
        logger.warning(
            "Missing Meta scaffolding (pages/forms/ads) — skipping organization_meta_leads seed"
        )
        return

    page_by_id = {p.page_id: p for p in pages}
    # Group forms by page so a Florida ad routes to a Florida form
    forms_by_page = {}
    for f in forms:
        forms_by_page.setdefault(f.page_id, []).append(f)

    rng = random.Random(63)
    now = datetime.utcnow()
    rows = []
    statuses = ["new", "contacted", "qualified", "promoted", "archived"]
    status_weights = [0.45, 0.25, 0.15, 0.10, 0.05]

    # Florida facility = page 1, Arizona = page 2, Tennessee = page 3
    # Map ad → page by parsing the facility index out of the ad_id (DEMO_AD_001_...)
    def page_for_ad(ad: MetaAdsAd) -> OrganizationMetaPage:
        fac_idx = int(ad.ad_id.split("_")[2]) - 1
        return pages[fac_idx]

    LEAD_FIRST = FIRST_NAMES
    LEAD_LAST = LAST_NAMES

    for i in range(150):
        ad = rng.choice(ads)
        page = page_for_ad(ad)
        # Some leads have no form_id (organic from page), most do
        if forms_by_page.get(page.page_id) and rng.random() < 0.92:
            form = rng.choice(forms_by_page[page.page_id])
            form_id = form.form_id
            form_name = form.form_name
        else:
            form_id, form_name = None, None

        first = rng.choice(LEAD_FIRST)
        last = rng.choice(LEAD_LAST)
        phone_digits = f"555{rng.randint(1000000, 9999999)}"
        phone_e164 = f"+1{phone_digits}"
        email = f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example.com"

        # Lead age — recency-skewed
        days_ago = int(rng.triangular(0, 90, 7))
        created_dt = now - timedelta(days=days_ago, hours=rng.randint(0, 23))
        status = rng.choices(statuses, weights=status_weights, k=1)[0]

        # Best-effort hashes — return None in dev if PII_HASH_KEY missing
        try:
            phone_hash = compute_pii_hash(phone_e164, "phone")
            email_hash = compute_pii_hash(email, "email")
        except Exception:
            phone_hash = None
            email_hash = None

        # Map page → state
        fac_idx = list(page_by_id.values()).index(page) if page in page_by_id.values() else 0
        state = FACILITIES[fac_idx]["state"]
        city = FACILITIES[fac_idx]["city"]

        rows.append(OrganizationMetaLead(
            organization_id=DEMO_ORG_ID,
            meta_lead_id=f"DEMO_ML_{i + 1:05d}",
            form_id=form_id,
            page_id=page.page_id,
            page_id_ref=page.id,
            ad_id=ad.ad_id,
            ad_name=ad.name,
            adset_id=ad.adset_id,
            adset_name=None,
            campaign_id=ad.campaign_id,
            campaign_name=None,
            form_name=form_name,
            full_name=f"{first} {last}",
            first_name=first,
            last_name=last,
            email=email,
            phone_number=phone_e164,
            phone_raw=f"({phone_digits[:3]}) {phone_digits[3:6]}-{phone_digits[6:]}",
            phone_number_hash=phone_hash,
            email_hash=email_hash,
            city=city,
            state=state,
            zip_code=rng.choice(["33480", "33401", "85251", "85260", "37201", "37203"]),
            country="US",
            form_responses={"what_substance": rng.choice(["alcohol", "opioids", "stimulants", "other"]),
                            "insurance": rng.choice(["Aetna", "BCBS", "Cigna", "UnitedHealthcare", "Other"])},
            platform="fb" if rng.random() < 0.6 else "ig",
            is_organic=False,
            created_time=created_dt,
            status=status,
            promoted_to_dialer_at=created_dt + timedelta(hours=rng.randint(1, 24)) if status == "promoted" else None,
            crm_lead_id=None,
            created_at=created_dt,
            updated_at=created_dt + timedelta(hours=rng.randint(0, 48)),
        ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo organization_meta_leads")


def seed_demo_leads(db: Session) -> None:
    """Generate 500 CRM leads and corresponding PowerDialerLead records."""
    existing = db.query(CRMEnhancement).filter(
        CRMEnhancement.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo leads already exist, skipping")
        return

    rng = random.Random(44)
    today = date.today()
    crm_rows = []
    dialer_rows = []

    # Build campaign list for lead attribution
    campaign_list = []
    campaign_idx = 0
    for facility in FACILITIES:
        for tmpl in CAMPAIGN_TEMPLATES:
            campaign_idx += 1
            campaign_list.append({
                "campaign_id": DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx,
                "campaign_name": f"{facility['name']} - {tmpl['suffix']} | {facility['city']}",
                "facility": facility,
            })

    # State distribution weighted toward facility states
    state_weights = {"FL": 0.40, "AZ": 0.25, "TN": 0.20}
    other_states = ["CA", "TX", "NY", "OH", "PA", "IL", "GA", "NC"]

    for i in range(500):
        first_name = rng.choice(FIRST_NAMES)
        last_name = rng.choice(LAST_NAMES)
        campaign = rng.choice(campaign_list)

        # Status with weighted distribution
        status = rng.choices(LEAD_STATUSES, weights=LEAD_STATUS_WEIGHTS, k=1)[0]

        # Lead score correlated with status
        score_ranges = {
            "New": (0, 30), "Contacted": (20, 50), "Qualified": (40, 70),
            "VOB Verified": (60, 85), "Admitted": (75, 100), "Lost": (0, 25),
        }
        score_min, score_max = score_ranges[status]
        lead_score = rng.randint(score_min, score_max)

        # Date distribution — more recent leads weighted heavier
        days_ago = int(rng.triangular(0, 90, 10))
        lead_date = datetime.utcnow() - timedelta(days=days_ago)

        # State selection
        r = rng.random()
        if r < 0.40:
            state = "FL"
        elif r < 0.65:
            state = "AZ"
        elif r < 0.85:
            state = "TN"
        else:
            state = rng.choice(other_states)

        phone = f"(555) {rng.randint(100, 999):03d}-{rng.randint(1000, 9999):04d}"
        lead_id = f"DEMO-L-{i + 1:05d}"

        # BEN fields for some leads
        ben_fields = {}
        if status in ("VOB Verified", "Admitted") or (status == "Qualified" and rng.random() < 0.3):
            payer = rng.choice(PAYERS)
            ben_fields = {
                "ben_payer_name": payer["name"],
                "ben_plan_name": f"{payer['name']} {payer['plan_type']} Select",
                "ben_coverage_status": "active",
                "ben_is_active": True,
                "ben_deductible_remaining": Decimal(str(rng.randint(500, 4000))),
                "ben_oop_remaining": Decimal(str(rng.randint(2000, 8000))),
                "ben_copay_amount": Decimal(str(rng.choice([25, 30, 40, 50, 75]))),
                "ben_coinsurance_percent": Decimal(str(rng.choice([20, 25, 30]))),
                "vob_verified": True,
                "vob_checked_at": lead_date + timedelta(hours=rng.randint(1, 48)),
            }

        crm_rows.append(CRMEnhancement(
            organization_id=DEMO_ORG_ID,
            lead_id=lead_id,
            campaign_id=campaign["campaign_id"],
            campaign_name=campaign["campaign_name"],
            status=status,
            lead_created_at=lead_date,
            contact_name=f"{first_name} {last_name}",
            contact_phone=phone,
            contact_email=f"{first_name.lower()}.{last_name.lower()}{rng.randint(1, 99)}@example.com",
            contact_state=state,
            contact_city=campaign["facility"]["city"],
            lead_score=lead_score,
            lead_source="Google Ads" if rng.random() < 0.65 else "Meta Ads",
            admitted=status == "Admitted",
            is_deleted=False,
            **ben_fields,
        ))

        # Create matching PowerDialerLead for ~60% of leads
        if rng.random() < 0.60:
            dialer_status_map = {
                "New": "new", "Contacted": "contacted", "Qualified": "qualified",
                "VOB Verified": "qualified", "Admitted": "contacted", "Lost": "no-answer",
            }
            dialer_rows.append(PowerDialerLead(
                organization_id=DEMO_ORG_ID,
                full_name=f"{first_name} {last_name}",
                phone_number=f"+1555{rng.randint(1000000, 9999999)}",
                phone_raw=phone,
                state=state,
                campaign_name=campaign["campaign_name"],
                sheet_name="Demo Import",
                facility_name=campaign["facility"]["name"],
                dialer_status=dialer_status_map.get(status, "new"),
                attempts=rng.randint(0, 5),
                platform="fb" if rng.random() < 0.5 else "ig",
                created_at=lead_date,
            ))

    _bulk_insert_batched(db, crm_rows)
    _bulk_insert_batched(db, dialer_rows)
    db.commit()
    logger.info(f"Created {len(crm_rows)} demo CRM leads and {len(dialer_rows)} dialer leads")


def seed_demo_calls(db: Session) -> None:
    """Generate 500 call records tied to demo campaigns + CTM tracking numbers.

    Each call references one of the seeded tracking numbers (see
    seed_demo_ctm_tracking_numbers) so the CTM dashboard's "Calls by tracking
    number" and source attribution views show non-empty data. ~12% of records
    use direction='form' to populate web-form submission flows."""
    existing = db.query(CallLevelData).filter(
        CallLevelData.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo call data already exists, skipping")
        return

    rng = random.Random(45)
    rows = []

    outcomes = ["qualified", "voicemail", "no_answer", "not_interested", "callback"]
    outcome_weights = [0.30, 0.25, 0.20, 0.15, 0.10]

    # Tracking number weights — Google Ads numbers get more calls than direct
    tn_weights = [0.22, 0.18, 0.15, 0.18, 0.12, 0.10, 0.05]  # 7 numbers, sums to 1.0

    # Build campaign_id list ordered the same way as _CTM_TRACKING_NUMBERS so we
    # can correlate calls to campaigns deterministically.
    campaign_idx = 0
    campaign_ids = []
    for _ in FACILITIES:
        for _ in CAMPAIGN_TEMPLATES:
            campaign_idx += 1
            campaign_ids.append(DEMO_GOOGLE_CUSTOMER_ID * 100 + campaign_idx)

    # Map tracking-number index -> a plausible campaign_id (round-robin within facility)
    def _campaign_for_tn(fac_idx: int, source: str) -> int:
        # 5 campaign templates per facility; pick a source-appropriate one
        base = fac_idx * len(CAMPAIGN_TEMPLATES)
        if source == "Google Ads":
            return campaign_ids[base + rng.randint(0, 2)]  # detox/residential/insurance
        if source == "Meta Ads":
            return campaign_ids[base + rng.randint(3, 4)]  # brand/remarketing
        return campaign_ids[base]

    for i in range(500):
        days_ago = rng.randint(0, 89)
        call_dt = datetime.utcnow() - timedelta(
            days=days_ago,
            hours=rng.randint(8, 18),
            minutes=rng.randint(0, 59),
        )

        outcome = rng.choices(outcomes, weights=outcome_weights, k=1)[0]
        if outcome in ("no_answer", "voicemail"):
            duration = rng.randint(10, 35)
        elif outcome == "not_interested":
            duration = rng.randint(30, 90)
        else:
            duration = rng.randint(120, 600)

        # Pick a tracking number based on weights
        tn_idx = rng.choices(range(len(_CTM_TRACKING_NUMBERS)), weights=tn_weights, k=1)[0]
        tn_id, tn_phone, source, campaign_label, fac_idx, state = _CTM_TRACKING_NUMBERS[tn_idx]

        # ~12% of records are web-form submissions (CTM FormReactor activity).
        # Form submissions get direction='form', null call_duration, distinct outcome.
        is_form = rng.random() < 0.12
        direction = "form" if is_form else ("inbound" if rng.random() < 0.85 else "outbound")
        if is_form:
            duration = 0
            outcome = "form_submitted"

        # UTM correlated to source
        if source == "Google Ads":
            utm_source, utm_medium = "google", "cpc"
        elif source == "Meta Ads":
            utm_source, utm_medium = "facebook" if rng.random() < 0.6 else "instagram", "paid"
        else:
            utm_source, utm_medium = "(direct)", "(none)"

        rows.append(CallLevelData(
            call_id=9990000000 + i + 1,
            organization_id=DEMO_ORG_ID,
            caller_phone=f"+1555{rng.randint(1000000, 9999999)}",
            call_datetime=call_dt,
            call_duration_seconds=duration,
            call_outcome=outcome,
            state=state,
            campaign_id=_campaign_for_tn(fac_idx, source),
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=campaign_label,
            # CTM metadata — these are what the CTM dashboard actually filters on
            ctm_account_id=DEMO_CTM_ACCOUNT_ID,
            ctm_call_id=f"CTM-DEMO-{i + 1:06d}",
            tracking_number=tn_phone,
            tracking_source=source,
            source=source,
            direction=direction,
            call_status="answered" if duration > 30 else ("missed" if direction != "form" else "form"),
            ring_time=rng.randint(3, 12) if not is_form else 0,
            talk_time=max(0, duration - rng.randint(3, 12)) if not is_form else 0,
            is_first_call=rng.random() < 0.62,
        ))

    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Created {len(rows)} demo call records with CTM attribution")


def seed_demo_conversations(db: Session, user_id: int) -> None:
    """Generate 5 sample AI Analyst conversations."""
    existing = db.query(Conversation).filter(
        Conversation.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo conversations already exist, skipping")
        return

    conversations_data = [
        {
            "title": "Campaign Performance Overview",
            "messages": [
                ("user", "How are our Google Ads campaigns performing this month?"),
                ("assistant", "Your Google Ads campaigns are performing well this month. Here's a quick summary:\n\n**Total Spend**: $48,230\n**Clicks**: 1,247\n**Conversions**: 156\n**Avg CPC**: $38.67\n**Cost Per Conversion**: $309.17\n\nYour top performer is **Serenity Springs - Detox | Palm Beach** with a 12.3% conversion rate and $245 cost per conversion. The Brand campaigns continue to deliver the lowest CPCs at $18-22.\n\nI'd recommend increasing budget on the Detox campaigns and reviewing the Remarketing audiences — they're showing diminishing returns compared to last month."),
            ],
        },
        {
            "title": "Cost Per Admission Analysis",
            "messages": [
                ("user", "Which campaigns have the best cost per admission?"),
                ("assistant", "Based on CRM data matched to campaign attribution, here are your top campaigns by cost per admission:\n\n| Campaign | Admissions | Cost/Admission |\n|---|---|---|\n| Serenity Springs - Detox | 8 | $1,850 |\n| New Horizons - PHP/IOP | 5 | $2,340 |\n| Serenity Springs - Insurance VOB | 4 | $2,670 |\n| Pathway - Outpatient/MAT | 3 | $3,100 |\n\n**Key insight**: Detox-focused search campaigns convert to admissions 3x more efficiently than general residential campaigns. The Insurance VOB campaigns are also performing well — leads who search for insurance verification are 2.4x more likely to admit.\n\nConsider shifting 15-20% of Remarketing budget toward your Detox and VOB campaigns."),
                ("user", "What's the average time from lead to admission?"),
                ("assistant", "Based on the last 90 days of data:\n\n- **Average lead-to-admission**: 4.7 days\n- **Median lead-to-admission**: 3 days\n- **Google Ads leads**: 3.8 days (faster)\n- **Meta Ads leads**: 6.2 days (slower but higher volume)\n\nThe fastest path is: Google Search → VOB Verified → Admitted (avg 2.1 days). Leads that go through B.E.N. eligibility verification admit 67% faster than those without verification."),
            ],
        },
        {
            "title": "Google vs Meta Lead Quality",
            "messages": [
                ("user", "Compare our Meta vs Google lead quality"),
                ("assistant", "Here's a cross-channel comparison for the last 30 days:\n\n| Metric | Google Ads | Meta Ads |\n|---|---|---|\n| Total Leads | 312 | 188 |\n| Cost Per Lead | $68 | $32 |\n| Qualified Rate | 34% | 21% |\n| VOB Verified | 18% | 9% |\n| Admission Rate | 8.2% | 4.8% |\n| Cost Per Admission | $2,150 | $2,890 |\n\n**Google Ads** delivers higher-intent leads — people actively searching for treatment convert to admissions at nearly 2x the rate. However, **Meta Ads** provides 3x cheaper leads and strong top-of-funnel volume.\n\n**Recommendation**: Use Meta for awareness and remarketing, Google for bottom-funnel conversion. Your blended cost per admission across both channels is $2,410 — well within industry benchmarks."),
            ],
        },
        {
            "title": "Geographic Expansion Analysis",
            "messages": [
                ("user", "What geographic areas should we expand to?"),
                ("assistant", "Based on your current performance data and market analysis:\n\n**High-opportunity markets to consider:**\n\n1. **Tampa, FL** — 45 miles from Palm Beach, search volume for \"detox near me\" is 2.3x the national average. You could extend Serenity Springs campaigns here.\n\n2. **Phoenix, AZ** — Adjacent to Scottsdale. 28% of your Arizona leads already come from Phoenix ZIP codes. Dedicated campaigns could reduce CPA by 15-20%.\n\n3. **Atlanta, GA** — Limited competition in behavioral health PPC. Your Nashville facility could serve this market (5-hour drive). Google Ads search volume is high.\n\n**Current geographic performance:**\n- FL campaigns: 62% of total admissions, $1,920 avg CPA\n- AZ campaigns: 24% of admissions, $2,450 avg CPA\n- TN campaigns: 14% of admissions, $3,100 avg CPA\n\nTennessee has the highest CPA — consider testing broader geo-targeting or refining keyword strategy before expanding."),
            ],
        },
        {
            "title": "Insurance Verification Insights",
            "messages": [
                ("user", "Show me our insurance verification success rates"),
                ("assistant", "Here's your B.E.N. eligibility verification data for the last 30 days:\n\n**Overall Stats:**\n- Total checks run: 87\n- Active coverage confirmed: 74 (85%)\n- Inactive/terminated: 10 (11.5%)\n- Errors/timeouts: 3 (3.5%)\n\n**By Payer:**\n| Payer | Checks | Active Rate | Avg Deductible Remaining |\n|---|---|---|---|\n| Blue Cross | 28 | 89% | $2,340 |\n| Aetna | 24 | 83% | $1,870 |\n| UnitedHealthcare | 19 | 84% | $3,120 |\n| Cigna | 16 | 81% | $2,560 |\n\n**Impact on Admissions:**\n- Leads with verified active coverage admit at **23%** vs **6%** without verification\n- Average time from VOB to admission: **2.1 days**\n- Running VOB within 1 hour of lead capture increases admission rate by 34%\n\n**Recommendation**: Prioritize running B.E.N. checks on all qualified leads immediately. The data shows a strong correlation between fast VOB turnaround and admission rates."),
            ],
        },
    ]

    for conv_data in conversations_data:
        conv = Conversation(
            organization_id=DEMO_ORG_ID,
            title=conv_data["title"],
            user_id=user_id,
            is_pinned=False,
            tags=[],
        )
        db.add(conv)
        db.flush()

        for idx, (role, content) in enumerate(conv_data["messages"]):
            msg = Message(
                organization_id=DEMO_ORG_ID,
                conversation_id=conv.id,
                role=role,
                content=content,
                created_at=datetime.utcnow() - timedelta(days=10, hours=-idx),
            )
            db.add(msg)

    db.commit()
    logger.info(f"Created {len(conversations_data)} demo AI Analyst conversations")


def seed_demo_ben(db: Session) -> None:
    """Generate 10 BEN patients with insurance policies and eligibility checks."""
    existing = db.query(BenPatient).filter(
        BenPatient.organization_id == DEMO_ORG_ID
    ).first()
    if existing:
        logger.info("Demo BEN data already exists, skipping")
        return

    rng = random.Random(46)
    patients_data = [
        ("Michael", "Thompson", "M", "FL", date(1988, 3, 15)),
        ("Sarah", "Anderson", "F", "FL", date(1992, 7, 22)),
        ("David", "Martinez", "M", "AZ", date(1985, 11, 8)),
        ("Jennifer", "Williams", "F", "AZ", date(1990, 1, 30)),
        ("Robert", "Garcia", "M", "FL", date(1979, 6, 14)),
        ("Emily", "Johnson", "F", "TN", date(1995, 9, 3)),
        ("Christopher", "Brown", "M", "TN", date(1987, 4, 19)),
        ("Amanda", "Davis", "F", "FL", date(1993, 12, 7)),
        ("James", "Wilson", "M", "AZ", date(1982, 8, 25)),
        ("Lisa", "Taylor", "F", "FL", date(1991, 2, 11)),
    ]

    for idx, (first, last, gender, state, dob) in enumerate(patients_data):
        patient_id = _demo_uuid(f"pat{idx + 1:04d}")
        patient = BenPatient(
            id=patient_id,
            organization_id=DEMO_ORG_ID,
            first_name=first,
            last_name=last,
            date_of_birth=dob,
            gender=gender,
            phone=f"(555) {rng.randint(100, 999):03d}-{rng.randint(1000, 9999):04d}",
            state=state,
            city=FACILITIES[idx % 3]["city"],
            zip_code=rng.choice(["33480", "85251", "37201", "33401", "85260"]),
        )
        db.add(patient)

        payer = PAYERS[idx % len(PAYERS)]
        policy_id = _demo_uuid(f"pol{idx + 1:04d}")
        policy = BenInsurancePolicy(
            id=policy_id,
            organization_id=DEMO_ORG_ID,
            patient_id=patient_id,
            payer_name=payer["name"],
            member_id=f"{payer['member_prefix']}{rng.randint(100000000, 999999999)}",
            group_number=f"GRP{rng.randint(10000, 99999)}",
            plan_name=f"{payer['name']} {payer['plan_type']} Select",
            plan_type=payer["plan_type"],
            subscriber_relationship="self",
            subscriber_first_name=first,
            subscriber_last_name=last,
            subscriber_dob=dob,
            is_primary=True,
        )
        db.add(policy)

        # Eligibility check: 7 active, 2 inactive, 1 error
        check_id = _demo_uuid(f"chk{idx + 1:04d}")
        if idx < 7:
            check_status = "success"
            is_active = True
            coverage_status = "active"
        elif idx < 9:
            check_status = "success"
            is_active = False
            coverage_status = "inactive"
        else:
            check_status = "error"
            is_active = None
            coverage_status = None

        deductible_total = rng.choice([1500, 2000, 2500, 3000, 5000])
        deductible_met = rng.randint(0, deductible_total)
        oop_max = rng.choice([5000, 6350, 7500, 8000, 10000])
        oop_met = rng.randint(0, oop_max // 2)

        check = BenEligibilityCheck(
            id=check_id,
            organization_id=DEMO_ORG_ID,
            patient_id=patient_id,
            policy_id=policy_id,
            # Skip ARRAY fields (service_type_codes, tags) — they cause
            # SQLite test failures and are nullable in PostgreSQL.
            date_of_service=date.today() - timedelta(days=rng.randint(1, 14)),
            provider_npi_used="1234567890",
            provider_name_used=DEMO_ORG_NAME,
            status=check_status,
            is_active=is_active,
            coverage_status=coverage_status,
            plan_name=f"{payer['name']} {payer['plan_type']} Select",
            plan_type=payer["plan_type"],
            ind_deductible_total=float(deductible_total),
            ind_deductible_met=float(deductible_met),
            ind_deductible_remaining=float(deductible_total - deductible_met),
            ind_oop_max=float(oop_max),
            ind_oop_met=float(oop_met),
            ind_oop_remaining=float(oop_max - oop_met),
            copay_amount=float(rng.choice([25, 30, 40, 50])),
            coinsurance_percent=rng.choice([20, 25, 30]),
            prior_auth_required=rng.random() < 0.4,
            workflow_status="completed" if idx < 7 else "new",
            priority="normal",
            error_message="Payer system timeout — retry recommended" if check_status == "error" else None,
            summary_json={
                "coverage": coverage_status or "unknown",
                "payer": payer["name"],
                "plan": f"{payer['plan_type']} Select",
                "deductible_remaining": deductible_total - deductible_met,
                "oop_remaining": oop_max - oop_met,
            } if check_status == "success" else None,
            created_at=datetime.utcnow() - timedelta(days=rng.randint(1, 20)),
        )
        # Override ARRAY-typed defaults to None to avoid SQLite compat issues in tests.
        # In production (PostgreSQL), these will be properly set.
        check.service_type_codes = None
        check.tags = None
        db.add(check)

    db.commit()
    logger.info("Created 10 demo BEN patients with policies and eligibility checks")


# =============================================================================
# Master Seed & Reset
# =============================================================================

def seed_all_demo_data(db: Session) -> None:
    """Seed all demo data. Idempotent — skips tables that already have demo data."""
    logger.info("Starting demo data seed...")
    org, user = seed_demo_organization(db)

    # Each seed function is isolated so a failure in one doesn't prevent the rest
    # Seed CRM picklist defaults for the demo org
    from app.routes.crm.picklists import seed_org_picklists
    seed_org_picklists(db, org.id)

    from app.services.demo_ga4_seed import seed_demo_ga4
    from app.services.demo_salesforce_seed import seed_demo_salesforce

    seed_steps = [
        ("connections", lambda: seed_demo_connections(db, user_id=user.id)),
        ("accounts", lambda: seed_demo_accounts(db)),
        ("ctm_config", lambda: seed_demo_ctm_config(db)),
        ("ctm_tracking_numbers", lambda: seed_demo_ctm_tracking_numbers(db)),
        ("ctm_routing_rules", lambda: seed_demo_ctm_routing_rules(db)),
        ("ctm_form_reactors", lambda: seed_demo_ctm_form_reactors(db)),
        ("google_ads", lambda: seed_demo_google_ads(db)),
        ("campaign_performance", lambda: seed_demo_campaign_performance(db)),
        ("ads_performance", lambda: seed_demo_ads_performance(db)),
        ("search_term_performance", lambda: seed_demo_search_term_performance(db)),
        ("google_ads_change_events", lambda: seed_demo_google_ads_change_events(db)),
        ("keyword_recommendations", lambda: seed_demo_keyword_recommendations(db)),
        ("meta_ads", lambda: seed_demo_meta_ads(db)),
        ("meta_demographics", lambda: seed_demo_meta_demographics(db)),
        ("meta_pages_and_forms", lambda: seed_demo_meta_pages_and_forms(db)),
        ("organization_meta_leads", lambda: seed_demo_organization_meta_leads(db)),
        ("ga4", lambda: seed_demo_ga4(
            db,
            demo_org_id=DEMO_ORG_ID,
            ga4_property_id=DEMO_GA4_PROPERTY_ID,
            google_customer_id=DEMO_GOOGLE_CUSTOMER_ID,
        )),
        ("salesforce", lambda: seed_demo_salesforce(
            db,
            demo_org_id=DEMO_ORG_ID,
            google_customer_id=DEMO_GOOGLE_CUSTOMER_ID,
            facility_states=[f["state"] for f in FACILITIES],
        )),
        ("leads", lambda: seed_demo_leads(db)),
        ("calls", lambda: seed_demo_calls(db)),
        ("conversations", lambda: seed_demo_conversations(db, user_id=user.id)),
        ("ben", lambda: seed_demo_ben(db)),
    ]

    failures = []
    for name, fn in seed_steps:
        try:
            fn()
        except Exception as e:
            logger.error(f"Demo seed '{name}' failed: {e}\n{traceback.format_exc()}")
            db.rollback()
            failures.append(name)

    if failures:
        logger.warning(f"Demo seed completed with failures: {failures}")
    else:
        logger.info("Demo data seed complete")


def _delete_demo_data(db: Session) -> None:
    """Delete all data belonging to the demo organization."""
    logger.info("Deleting demo data...")

    # GA4 tables have no SQLAlchemy models — delete via raw SQL helper first
    # so FK references from ga4_* to ga4_property_mapping are cleaned up before
    # we delete the org-scoped rows below.
    from app.services.demo_ga4_seed import delete_demo_ga4
    delete_demo_ga4(db, DEMO_ORG_ID)

    # Salesforce: dedicated helper handles cross-table FK ordering (members →
    # opps/contacts/leads → accounts → campaigns → mappings → fields → objects).
    from app.services.demo_salesforce_seed import delete_demo_salesforce
    delete_demo_salesforce(db, DEMO_ORG_ID)

    # Delete in reverse dependency order to avoid FK violations
    tables_to_clear = [
        Message,
        Conversation,
        BenEligibilityCheck,
        BenInsurancePolicy,
        BenPatient,
        CallLevelData,
        PowerDialerLead,
        CRMEnhancement,
        OrganizationMetaLead,
        MetaLeadForm,
        OrganizationMetaPage,
        MetaAdsInsightsDemographics,
        MetaAdsInsightsDaily,
        MetaAdsAd,
        MetaAdsCreative,
        MetaAdsImage,
        MetaAdsVideo,
        MetaAdsAdSet,
        MetaAdsCampaign,
        SearchTermNegativeKeywordRecommendation,
        SearchTermKeywordRecommendation,
        GoogleAdsChangeEvent,
        SearchTermPerformance,
        AdsPerformance,
        CampaignPerformance,
        AdGroupPerformance,
        CtmFormReactor,
        CTMLeadRoutingRule,
        CTMTrackingNumberMapping,
        CTMWebhookConfig,
        OrganizationGA4Account,
        OrganizationMetaAdsAccount,
        OrganizationGoogleAdsAccount,
        OrganizationOAuthConnection,
        OrganizationMember,
    ]

    for model in tables_to_clear:
        count = db.query(model).filter(
            model.organization_id == DEMO_ORG_ID
        ).delete(synchronize_session=False)
        if count:
            logger.debug(f"Deleted {count} rows from {model.__tablename__}")

    # Delete demo user
    db.query(User).filter(func.lower(User.email) == DEMO_USER_EMAIL.strip().lower()).delete(synchronize_session=False)

    # Delete demo org last
    db.query(Organization).filter(Organization.id == DEMO_ORG_ID).delete(synchronize_session=False)

    db.commit()
    logger.info("Demo data deletion complete")


def reset_demo_data(db: Session) -> None:
    """Delete all demo data and re-seed from scratch."""
    _delete_demo_data(db)
    seed_all_demo_data(db)
    logger.info("Demo data reset complete")
