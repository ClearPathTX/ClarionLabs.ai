"""Demo Salesforce seeder.

Generates realistic Salesforce data for the demo organization:
- Object + field metadata (so the field-mapping UI shows configured)
- Campaigns (10), Accounts (30), Contacts (50), Leads (200),
  Opportunities (40), CampaignMembers (100)
- Lead-source + stage mappings (so the SF Leads / Opportunities tabs in the
  synth report can render bucketed pipeline rollups)

PII columns use SQLAlchemy's EncryptedString — plain values get encrypted on
insert. The CPTS Backend repo owns real SF sync; the demo org's is_demo
guards on `oauth_token_service.refresh_salesforce_token` keep any outbound
SF API call from firing.
"""
import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    OrganizationLeadSourceCampaignMapping,
    OrganizationLeadSourceMapping,
    OrganizationSalesforceAccount,
    OrganizationSalesforceCampaign,
    OrganizationSalesforceCampaignMember,
    OrganizationSalesforceContact,
    OrganizationSalesforceField,
    OrganizationSalesforceLead,
    OrganizationSalesforceObject,
    OrganizationSalesforceOpportunity,
    OrganizationStageMapping,
)


_BULK_BATCH_SIZE = 200


def _bulk_insert_batched(db: Session, objects: list) -> int:
    total = 0
    for i in range(0, len(objects), _BULK_BATCH_SIZE):
        batch = objects[i : i + _BULK_BATCH_SIZE]
        db.bulk_save_objects(batch)
        db.flush()
        total += len(batch)
    return total


# ─────────────────────────────────────────────────────────────────────────────
# SF identifiers
# ─────────────────────────────────────────────────────────────────────────────

# Salesforce 18-char ID format. For demo we use deterministic synthetic IDs:
#   {3-char prefix}{"DEMO"}{11-char zero-padded sequence} = 18 chars.
_SF_PREFIX = {
    "lead":            "00Q",
    "contact":         "003",
    "account":         "001",
    "opportunity":     "006",
    "campaign":        "701",
    "campaign_member": "00v",
    "user":            "005",
}


def _sf_id(kind: str, n: int) -> str:
    """Build an 18-char synthetic SF ID. `n` is the per-kind sequence."""
    prefix = _SF_PREFIX[kind]
    return f"{prefix}DEMO{n:011d}"


# Owner identities — 3 demo SF users
_OWNERS = [
    (_sf_id("user", 1), "Jordan Reyes"),
    (_sf_id("user", 2), "Sam Patel"),
    (_sf_id("user", 3), "Alex Morgan"),
]


# ─────────────────────────────────────────────────────────────────────────────
# Constants — picklists, distributions
# ─────────────────────────────────────────────────────────────────────────────

_LEAD_STATUS = [
    ("Open - Not Contacted",   0.18),
    ("Working - Contacted",    0.28),
    ("Qualified",              0.22),
    ("Unqualified",            0.18),
    ("Converted",              0.14),
]

_OPP_STAGES = [
    ("Prospecting",      0.18, 0.10, False, False),
    ("Qualification",    0.20, 0.25, False, False),
    ("Needs Analysis",   0.15, 0.40, False, False),
    ("Proposal",         0.12, 0.60, False, False),
    ("Negotiation",      0.10, 0.80, False, False),
    ("Closed Won",       0.15, 1.00, True,  True),
    ("Closed Lost",      0.10, 0.00, True,  False),
]

# (lead_source_value, bucket, weight, utm_source, utm_medium)
_LEAD_SOURCES = [
    ("Google Ads",        "google_ads", 0.30, "google",   "cpc"),
    ("Google - Branded",  "google_ads", 0.06, "google",   "cpc"),
    ("Meta Ads",          "meta_ads",   0.22, "facebook", "paid"),
    ("Instagram Ads",     "meta_ads",   0.08, "instagram","paid"),
    ("Phone Call",        "other",      0.10, "direct",   "phone"),
    ("Referral",          "other",      0.08, "referral", "referral"),
    ("Website Form",      "other",      0.10, "(direct)", "(none)"),
    ("Email Campaign",    "other",      0.04, "email",    "email"),
    ("Other",             "other",      0.02, "(other)",  "(none)"),
]

_ACCOUNT_TYPES = [
    ("Referral Source",      0.30),
    ("Healthcare Provider",  0.20),
    ("Insurance Payer",      0.15),
    ("Hospital System",      0.15),
    ("Treatment Center",     0.10),
    ("EAP / Employer",       0.10),
]

_INDUSTRIES = [
    "Healthcare", "Hospital & Health Care", "Mental Health Care",
    "Insurance", "Government Administration", "Non-Profit",
]

# Account name pools per type
_REFERRAL_SOURCE_NAMES = [
    "Coastal Recovery Network", "Sunshine Sober Living", "Bridge to Wellness",
    "Phoenix Family Therapy", "Nashville Counseling Group", "Tampa Bay Interventionists",
    "Scottsdale Mental Health Associates", "Music City Wellness Partners",
    "Bay Area Recovery Coalition",
]
_HEALTHCARE_PROVIDER_NAMES = [
    "Brevard Family Medicine", "Pinellas Behavioral Clinic", "Maricopa Health Group",
    "Davidson County Health Services", "Sun Devil Primary Care",
]
_INSURANCE_PAYER_NAMES = [
    "Aetna", "Blue Cross Blue Shield", "Cigna", "UnitedHealthcare",
]
_HOSPITAL_NAMES = [
    "Tampa General Hospital", "Banner Health Phoenix", "Vanderbilt University Medical Center",
    "Memorial Healthcare System", "HCA Florida",
]
_TREATMENT_NAMES = [
    "Gulf Coast Recovery", "Desert Bloom Treatment",
]
_EAP_NAMES = [
    "Magellan Health", "ComPsych", "Optum Behavioral Health",
]


# Object metadata — what's enabled in the demo org's SF sync
_SF_OBJECTS = [
    # (api_name, label, label_plural, sync_priority, record_estimate)
    ("Lead",            "Lead",            "Leads",            1, 200),
    ("Contact",         "Contact",         "Contacts",         2, 50),
    ("Account",         "Account",         "Accounts",         3, 30),
    ("Opportunity",     "Opportunity",     "Opportunities",    4, 40),
    ("Campaign",        "Campaign",        "Campaigns",        5, 10),
    ("CampaignMember",  "Campaign Member", "Campaign Members", 6, 100),
]

# Field metadata — abbreviated to the standard fields we care about
# (api_name, label, field_type, mapped_to_standard | None, length | None)
_SF_FIELDS_PER_OBJECT = {
    "Lead": [
        ("Id", "Lead ID", "id", "id", 18),
        ("FirstName", "First Name", "string", "first_name", 80),
        ("LastName", "Last Name", "string", "last_name", 80),
        ("Email", "Email", "email", "email", 80),
        ("Phone", "Phone", "phone", "phone", 40),
        ("Company", "Company", "string", "company", 255),
        ("Status", "Lead Status", "picklist", "status", None),
        ("LeadSource", "Lead Source", "picklist", "lead_source", None),
        ("Rating", "Rating", "picklist", "rating", None),
        ("OwnerId", "Owner ID", "reference", "owner", 18),
        ("CreatedDate", "Created Date", "datetime", "created_date", None),
        ("ConvertedDate", "Converted Date", "date", "converted_date", None),
        ("IsConverted", "Converted", "boolean", "is_converted", None),
        ("GCLID__c", "Google Click ID", "string", "gclid", 255),
        ("FBCLID__c", "Facebook Click ID", "string", "fbclid", 255),
        ("UTM_Source__c", "UTM Source", "string", "utm_source", 255),
        ("UTM_Campaign__c", "UTM Campaign", "string", "utm_campaign", 255),
    ],
    "Contact": [
        ("Id", "Contact ID", "id", "id", 18),
        ("FirstName", "First Name", "string", "first_name", 80),
        ("LastName", "Last Name", "string", "last_name", 80),
        ("Email", "Email", "email", "email", 80),
        ("Phone", "Phone", "phone", "phone", 40),
        ("AccountId", "Account ID", "reference", "account_id", 18),
        ("Title", "Title", "string", "title", 255),
        ("OwnerId", "Owner ID", "reference", "owner", 18),
        ("CreatedDate", "Created Date", "datetime", "created_date", None),
        ("LeadSource", "Lead Source", "picklist", "lead_source", None),
    ],
    "Account": [
        ("Id", "Account ID", "id", "id", 18),
        ("Name", "Account Name", "string", "name", 255),
        ("Type", "Account Type", "picklist", "account_type", None),
        ("Industry", "Industry", "picklist", "industry", None),
        ("Phone", "Phone", "phone", "phone", 40),
        ("Website", "Website", "url", "website", 255),
        ("BillingState", "Billing State", "string", "billing_state", 100),
        ("BillingCity", "Billing City", "string", "billing_city", 100),
        ("OwnerId", "Owner ID", "reference", "owner", 18),
        ("CreatedDate", "Created Date", "datetime", "created_date", None),
    ],
    "Opportunity": [
        ("Id", "Opportunity ID", "id", "id", 18),
        ("Name", "Opportunity Name", "string", "name", 255),
        ("AccountId", "Account ID", "reference", "account_id", 18),
        ("StageName", "Stage", "picklist", "stage_name", None),
        ("Probability", "Probability", "percent", "probability", None),
        ("Amount", "Amount", "currency", "amount", None),
        ("CloseDate", "Close Date", "date", "close_date", None),
        ("IsClosed", "Closed", "boolean", "is_closed", None),
        ("IsWon", "Won", "boolean", "is_won", None),
        ("CampaignId", "Primary Campaign", "reference", "campaign_id", 18),
        ("LeadSource", "Lead Source", "picklist", "lead_source", None),
        ("OwnerId", "Owner ID", "reference", "owner", 18),
        ("CreatedDate", "Created Date", "datetime", "created_date", None),
    ],
    "Campaign": [
        ("Id", "Campaign ID", "id", "id", 18),
        ("Name", "Campaign Name", "string", "name", 255),
        ("Type", "Campaign Type", "picklist", "campaign_type", None),
        ("Status", "Campaign Status", "picklist", "status", None),
        ("StartDate", "Start Date", "date", "start_date", None),
        ("EndDate", "End Date", "date", "end_date", None),
        ("ActualCost", "Actual Cost", "currency", "actual_cost", None),
        ("IsActive", "Active", "boolean", "is_active", None),
        ("OwnerId", "Owner ID", "reference", "owner", 18),
    ],
    "CampaignMember": [
        ("Id", "Campaign Member ID", "id", "id", 18),
        ("CampaignId", "Campaign ID", "reference", "campaign_id", 18),
        ("LeadId", "Lead ID", "reference", "lead_id", 18),
        ("ContactId", "Contact ID", "reference", "contact_id", 18),
        ("Status", "Member Status", "picklist", "status", None),
        ("HasResponded", "Responded", "boolean", "has_responded", None),
        ("CreatedDate", "Created Date", "datetime", "created_date", None),
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Public seeders
# ─────────────────────────────────────────────────────────────────────────────


def seed_demo_salesforce(
    db: Session,
    demo_org_id: str,
    *,
    google_customer_id: int,
    facility_states: list,
) -> None:
    """Seed Salesforce demo data end-to-end.

    Each sub-step is idempotent — re-running fills only what's missing without
    disturbing existing rows.

    Args:
        db: Session
        demo_org_id: The demo org UUID
        google_customer_id: Demo Google Ads customer id (for utm linkage)
        facility_states: list of state codes for facility distribution
    """
    rng = random.Random(67)

    objects_by_name = _seed_objects(db, demo_org_id)
    fields_by_object = _seed_fields(db, demo_org_id, objects_by_name)
    campaigns = _seed_campaigns(db, demo_org_id, rng, google_customer_id)
    accounts = _seed_accounts(db, demo_org_id, rng, facility_states)
    contacts = _seed_contacts(db, demo_org_id, rng, accounts)
    leads = _seed_leads(db, demo_org_id, rng, facility_states, google_customer_id)
    opps = _seed_opportunities(db, demo_org_id, rng, accounts, contacts, campaigns)
    _seed_campaign_members(db, demo_org_id, rng, campaigns, leads, contacts)
    _seed_mappings(db, demo_org_id, fields_by_object, campaigns)

    logger.info(
        "Demo Salesforce seed complete: "
        f"{len(campaigns)} campaigns, {len(accounts)} accounts, {len(contacts)} contacts, "
        f"{len(leads)} leads, {len(opps)} opportunities"
    )


def delete_demo_salesforce(db: Session, demo_org_id: str) -> None:
    """Delete all demo SF rows.

    Child-first order: members → opps/contacts/leads → accounts → campaigns,
    then mappings → fields → objects.
    """
    models = [
        OrganizationSalesforceCampaignMember,
        OrganizationSalesforceOpportunity,
        OrganizationSalesforceContact,
        OrganizationSalesforceLead,
        OrganizationSalesforceAccount,
        OrganizationSalesforceCampaign,
        OrganizationLeadSourceCampaignMapping,
        OrganizationLeadSourceMapping,
        OrganizationStageMapping,
        OrganizationSalesforceField,
        OrganizationSalesforceObject,
    ]
    deleted_any = False
    for model in models:
        try:
            count = db.query(model).filter(
                model.organization_id == demo_org_id
            ).delete(synchronize_session=False)
            if count:
                logger.debug(f"Deleted {count} rows from {model.__tablename__}")
                deleted_any = True
        except Exception as exc:
            db.rollback()
            logger.warning(f"SF delete from {model.__tablename__} skipped: {exc}")
    if deleted_any:
        db.commit()
        logger.info("Demo Salesforce data deleted")


# ─────────────────────────────────────────────────────────────────────────────
# Per-object seeders
# ─────────────────────────────────────────────────────────────────────────────


def _seed_objects(db: Session, demo_org_id: str) -> dict:
    """Seed organization_salesforce_objects rows. Returns {api_name: object_row}."""
    existing = {
        o.object_api_name: o
        for o in db.query(OrganizationSalesforceObject)
        .filter(OrganizationSalesforceObject.organization_id == demo_org_id)
        .all()
    }
    now = datetime.now(timezone.utc)
    created = 0
    for api_name, label, plural, priority, est in _SF_OBJECTS:
        if api_name in existing:
            continue
        obj = OrganizationSalesforceObject(
            organization_id=demo_org_id,
            object_api_name=api_name,
            object_label=label,
            object_label_plural=plural,
            is_custom=False,
            is_queryable=True,
            is_searchable=True,
            is_createable=True,
            is_updateable=True,
            is_deletable=True,
            record_count=est,
            record_count_updated_at=now - timedelta(hours=2),
            sync_enabled=True,
            sync_priority=priority,
            last_sync_at=now - timedelta(hours=2),
            last_sync_record_count=est,
            last_sync_status="success",
            historical_sync_status="completed",
            historical_sync_completed_at=now - timedelta(days=1),
            initial_sync_status="completed",
            initial_sync_completed_at=now - timedelta(days=1),
            discovered_at=now - timedelta(days=14),
        )
        db.add(obj)
        existing[api_name] = obj
        created += 1
    if created:
        db.flush()
        logger.info(f"Seeded {created} demo SF objects")
    return existing


def _seed_fields(
    db: Session,
    demo_org_id: str,
    objects_by_name: dict,
) -> dict:
    """Seed organization_salesforce_fields. Returns {object_api_name: {field_api_name: field_row}}."""
    result: dict = {}
    now = datetime.now(timezone.utc)
    total_created = 0

    for api_name, field_specs in _SF_FIELDS_PER_OBJECT.items():
        sf_object = objects_by_name.get(api_name)
        if not sf_object:
            continue
        existing = {
            f.field_api_name: f
            for f in db.query(OrganizationSalesforceField)
            .filter(
                OrganizationSalesforceField.organization_id == demo_org_id,
                OrganizationSalesforceField.object_id == sf_object.id,
            )
            .all()
        }
        for f_api, f_label, f_type, mapped, length in field_specs:
            if f_api in existing:
                continue
            field = OrganizationSalesforceField(
                organization_id=demo_org_id,
                object_id=sf_object.id,
                field_api_name=f_api,
                field_label=f_label,
                field_type=f_type,
                field_length=length,
                is_custom=f_api.endswith("__c"),
                is_required=f_api in ("LastName", "Company", "Name", "Email"),
                is_unique=f_api == "Id",
                is_filterable=True,
                is_sortable=f_type not in ("textarea", "longtext"),
                mapped_to_standard=mapped,
                is_auto_mapped=mapped is not None,
                mapping_confidence=0.95 if mapped else None,
                sync_enabled=True,
                include_in_query=True,
                discovered_at=now - timedelta(days=14),
            )
            db.add(field)
            existing[f_api] = field
            total_created += 1
        result[api_name] = existing
    if total_created:
        db.flush()
        logger.info(f"Seeded {total_created} demo SF field rows")
    return result


# Campaign templates — mirror Google Ads + Meta seeds so cross-attribution works
_SF_CAMPAIGN_TEMPLATES = [
    # (name_suffix, campaign_type, status, days_active, budget, expected_revenue, google_campaign_idx | None)
    ("Google Ads — Detox FL",         "Search",        "In Progress", 90, 18_000, 145_000, 1),
    ("Google Ads — Detox AZ",         "Search",        "In Progress", 90, 14_500, 110_000, 6),
    ("Google Ads — Detox TN",         "Search",        "In Progress", 90, 12_500,  92_000, 11),
    ("Google Ads — Insurance VOB FL", "Search",        "In Progress", 90, 11_000,  78_000, 3),
    ("Google Ads — Brand FL",         "Search",        "In Progress", 90,  6_500,  62_000, 4),
    ("Meta Ads — FL Lead Gen",        "Social Media",  "In Progress", 60,  9_500,  54_000, None),
    ("Meta Ads — AZ Lead Gen",        "Social Media",  "In Progress", 60,  7_500,  41_000, None),
    ("Meta Ads — TN Lead Gen",        "Social Media",  "In Progress", 60,  6_000,  33_000, None),
    ("Spring Open House — FL",        "Event",         "Completed",   14,  3_000,  18_000, None),
    ("Quarterly Newsletter Q1",       "Email",         "Completed",   30,  1_200,   8_500, None),
]


def _seed_campaigns(
    db: Session, demo_org_id: str, rng: random.Random, google_customer_id: int
) -> list:
    """Seed organization_salesforce_campaigns. Returns the list of inserted rows."""
    existing_count = db.query(OrganizationSalesforceCampaign).filter(
        OrganizationSalesforceCampaign.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF campaigns already exist, skipping")
        return db.query(OrganizationSalesforceCampaign).filter(
            OrganizationSalesforceCampaign.organization_id == demo_org_id
        ).all()

    now = datetime.now(timezone.utc)
    rows = []
    for idx, (suffix, ctype, status, days, budget, expected_rev, google_idx) in enumerate(
        _SF_CAMPAIGN_TEMPLATES, start=1
    ):
        start_date = now - timedelta(days=days)
        end_date = now + timedelta(days=30) if status == "In Progress" else now - timedelta(days=1)
        google_ads_campaign_id = (
            str(google_customer_id * 100 + google_idx) if google_idx else None
        )
        utm_campaign_slug = suffix.lower().replace(" ", "-").replace("—", "").replace("--", "-").strip("-")
        rows.append(OrganizationSalesforceCampaign(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("campaign", idx),
            is_deleted=False,
            name=f"Serenity Springs · {suffix}",
            is_active=(status == "In Progress"),
            campaign_type=ctype,
            status=status,
            start_date=start_date,
            end_date=end_date,
            budgeted_cost=float(budget),
            actual_cost=float(int(budget * rng.uniform(0.75, 1.05))),
            expected_revenue=float(expected_rev),
            expected_response=rng.uniform(0.03, 0.12),
            number_sent=rng.randint(0, 5000) if ctype == "Email" else None,
            description=f"{ctype} campaign — {suffix}",
            owner_id=_OWNERS[idx % len(_OWNERS)][0],
            owner_name=_OWNERS[idx % len(_OWNERS)][1],
            number_of_leads=rng.randint(10, 80),
            number_of_converted_leads=rng.randint(2, 15),
            number_of_contacts=rng.randint(5, 25),
            number_of_responses=rng.randint(15, 90),
            number_of_opportunities=rng.randint(3, 12),
            number_of_won_opportunities=rng.randint(1, 6),
            amount_all_opportunities=float(int(expected_rev * rng.uniform(0.4, 0.9))),
            amount_won_opportunities=float(int(expected_rev * rng.uniform(0.2, 0.5))),
            created_date=start_date,
            created_by_id=_OWNERS[0][0],
            last_modified_date=now - timedelta(hours=rng.randint(1, 48)),
            last_modified_by_id=_OWNERS[idx % len(_OWNERS)][0],
            google_ads_campaign_id=google_ads_campaign_id,
            utm_source="google" if google_idx else ("facebook" if "Meta" in suffix else "(direct)"),
            utm_medium="cpc" if google_idx else ("paid" if "Meta" in suffix else "(none)"),
            utm_campaign=utm_campaign_slug,
            synced_at=now,
            sync_hash=hashlib.md5(f"demo-sf-campaign-{idx}".encode()).hexdigest(),
        ))
    db.add_all(rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF campaigns")
    return rows


def _seed_accounts(
    db: Session, demo_org_id: str, rng: random.Random, facility_states: list
) -> list:
    """Seed organization_salesforce_accounts (30 rows)."""
    existing_count = db.query(OrganizationSalesforceAccount).filter(
        OrganizationSalesforceAccount.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF accounts already exist, skipping")
        return db.query(OrganizationSalesforceAccount).filter(
            OrganizationSalesforceAccount.organization_id == demo_org_id
        ).all()

    now = datetime.now(timezone.utc)
    type_pool: List[str] = []
    for t, w in _ACCOUNT_TYPES:
        type_pool.extend([t] * int(w * 100))

    name_pools = {
        "Referral Source":     list(_REFERRAL_SOURCE_NAMES),
        "Healthcare Provider": list(_HEALTHCARE_PROVIDER_NAMES),
        "Insurance Payer":     list(_INSURANCE_PAYER_NAMES),
        "Hospital System":     list(_HOSPITAL_NAMES),
        "Treatment Center":    list(_TREATMENT_NAMES),
        "EAP / Employer":      list(_EAP_NAMES),
    }
    rng.shuffle(type_pool)

    cities_by_state = {
        "FL": ["Palm Beach", "Miami", "Orlando", "Tampa", "Fort Lauderdale"],
        "AZ": ["Scottsdale", "Phoenix", "Tucson", "Mesa"],
        "TN": ["Nashville", "Memphis", "Knoxville", "Chattanooga"],
    }

    rows = []
    used_names: set = set()
    for idx in range(1, 31):
        atype = type_pool[(idx - 1) % len(type_pool)]
        pool = name_pools[atype]
        # Pick a name (round-robin within type pool), append suffix when exhausted
        candidate = pool[(idx - 1) % len(pool)]
        if candidate in used_names:
            candidate = f"{candidate} #{idx // len(pool) + 1}"
        used_names.add(candidate)

        state = rng.choice(facility_states) if rng.random() < 0.75 else rng.choice(["CA", "TX", "NY", "GA"])
        city = rng.choice(cities_by_state.get(state, ["Atlanta", "Dallas", "Los Angeles"]))
        created = now - timedelta(days=rng.randint(30, 540))
        rows.append(OrganizationSalesforceAccount(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("account", idx),
            is_deleted=False,
            name=candidate,
            account_number=f"ACC-{idx:05d}",
            account_type=atype,
            industry=rng.choice(_INDUSTRIES),
            annual_revenue=float(rng.randint(500_000, 80_000_000)),
            number_of_employees=rng.randint(10, 2500),
            phone=f"(555) {rng.randint(200, 999):03d}-{rng.randint(1000, 9999):04d}",
            website=f"https://{candidate.lower().replace(' ', '').replace('#', '').replace('/', '').replace('-', '')}.example.com",
            billing_street=f"{rng.randint(100, 9999)} Main St",
            billing_city=city,
            billing_state=state,
            billing_postal_code=f"{rng.randint(10000, 99999)}",
            billing_country="United States",
            shipping_street=f"{rng.randint(100, 9999)} Main St",
            shipping_city=city,
            shipping_state=state,
            shipping_postal_code=f"{rng.randint(10000, 99999)}",
            shipping_country="United States",
            description=f"{atype} in {city}, {state}",
            rating=rng.choice(["Hot", "Warm", "Cold"]),
            account_source=rng.choice(["Web", "Phone Inquiry", "Partner Referral", "Conference"]),
            owner_id=_OWNERS[idx % len(_OWNERS)][0],
            owner_name=_OWNERS[idx % len(_OWNERS)][1],
            created_date=created,
            created_by_id=_OWNERS[0][0],
            last_modified_date=now - timedelta(days=rng.randint(0, 14)),
            last_modified_by_id=_OWNERS[idx % len(_OWNERS)][0],
            last_activity_date=now - timedelta(days=rng.randint(0, 60)),
            synced_at=now,
            sync_hash=hashlib.md5(f"demo-sf-account-{idx}".encode()).hexdigest(),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF accounts")
    return rows


def _seed_contacts(
    db: Session, demo_org_id: str, rng: random.Random, accounts: list
) -> list:
    """Seed organization_salesforce_contacts (50 rows tied to accounts)."""
    existing_count = db.query(OrganizationSalesforceContact).filter(
        OrganizationSalesforceContact.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF contacts already exist, skipping")
        return db.query(OrganizationSalesforceContact).filter(
            OrganizationSalesforceContact.organization_id == demo_org_id
        ).all()

    now = datetime.now(timezone.utc)
    titles = [
        "Clinical Director", "Intake Coordinator", "Case Manager",
        "Director of Admissions", "Insurance Verification Specialist",
        "Outreach Manager", "Therapist", "Medical Director",
        "Business Development Director", "Family Therapist",
    ]
    rows = []
    for idx in range(1, 51):
        account = rng.choice(accounts)
        first = rng.choice([
            "Olivia", "Liam", "Emma", "Noah", "Ava", "Ethan", "Sophia", "Mason",
            "Isabella", "Logan", "Mia", "Lucas", "Amelia", "Carter", "Harper",
            "Wyatt", "Evelyn", "Jack", "Abigail", "Owen",
        ])
        last = rng.choice([
            "Anderson", "Bennett", "Chen", "Davis", "Edwards", "Flores", "Garcia",
            "Hassan", "Iverson", "Jacobs", "Kim", "Lee", "Mitchell", "Nguyen",
            "O'Brien", "Patel", "Quinn", "Rodriguez", "Singh", "Thompson",
        ])
        email = f"{first.lower()}.{last.lower().replace(chr(39),'')}@{account.salesforce_id[-8:].lower()}.example.com"
        created = now - timedelta(days=rng.randint(15, 400))
        rows.append(OrganizationSalesforceContact(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("contact", idx),
            is_deleted=False,
            first_name=first,
            last_name=last,
            name=f"{first} {last}",
            title=rng.choice(titles),
            department=rng.choice(["Clinical", "Operations", "Admissions", "Business Development"]),
            account_id=account.salesforce_id,
            account_name=account.name,
            email=email,
            phone=f"(555) {rng.randint(200, 999):03d}-{rng.randint(1000, 9999):04d}",
            mobile_phone=f"(555) {rng.randint(200, 999):03d}-{rng.randint(1000, 9999):04d}",
            mailing_city=account.billing_city,
            mailing_state=account.billing_state,
            mailing_postal_code=account.billing_postal_code,
            mailing_country="United States",
            description=f"Primary contact at {account.name}",
            lead_source=rng.choice(["Referral", "Conference", "Web", "Other"]),
            owner_id=_OWNERS[idx % len(_OWNERS)][0],
            owner_name=_OWNERS[idx % len(_OWNERS)][1],
            created_date=created,
            created_by_id=_OWNERS[0][0],
            last_modified_date=now - timedelta(days=rng.randint(0, 14)),
            last_modified_by_id=_OWNERS[idx % len(_OWNERS)][0],
            last_activity_date=now - timedelta(days=rng.randint(0, 30)),
            synced_at=now,
            sync_hash=hashlib.md5(f"demo-sf-contact-{idx}".encode()).hexdigest(),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF contacts")
    return rows


_LEAD_FIRST = [
    "Aiden", "Bella", "Caleb", "Daniel", "Eva", "Felix", "Grace", "Hunter",
    "Iris", "Jasper", "Kai", "Lila", "Maya", "Nolan", "Oscar", "Penny",
    "Quinn", "Ryan", "Sophie", "Theo", "Uma", "Violet", "Wesley", "Xander",
    "Yara", "Zane", "Adriana", "Brandon", "Cora", "Derek",
]

_LEAD_LAST = [
    "Adams", "Brooks", "Carter", "Diaz", "Ellis", "Foster", "Grant",
    "Hughes", "Irving", "Jenkins", "Kerr", "Lambert", "Murphy", "Nash",
    "Ortega", "Parker", "Quintero", "Rivera", "Stone", "Turner",
    "Underwood", "Vargas", "Wright", "Xie", "Young", "Zimmerman",
]


def _seed_leads(
    db: Session, demo_org_id: str, rng: random.Random,
    facility_states: list, google_customer_id: int,
) -> list:
    """Seed organization_salesforce_leads (200 rows, 90-day window, attribution-realistic)."""
    existing_count = db.query(OrganizationSalesforceLead).filter(
        OrganizationSalesforceLead.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF leads already exist, skipping")
        return db.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == demo_org_id
        ).all()

    now = datetime.now(timezone.utc)
    rows = []

    # Build weighted lead status + source pools
    status_pool: List[str] = []
    for status, weight in _LEAD_STATUS:
        status_pool.extend([status] * int(weight * 100))
    source_pool = []
    for source, bucket, weight, utm_s, utm_m in _LEAD_SOURCES:
        source_pool.extend([(source, bucket, utm_s, utm_m)] * int(weight * 100))

    # Google Ads campaigns (15) for utm_campaign attribution
    g_campaign_slugs = [
        f"{facility}_{tmpl}".lower().replace(" ", "_")
        for facility in ["serenity_fl", "new_horizons_az", "pathway_tn"]
        for tmpl in ["detox", "residential", "insurance_vob", "brand", "remarketing"]
    ]

    for idx in range(1, 201):
        first = rng.choice(_LEAD_FIRST)
        last = rng.choice(_LEAD_LAST)
        email = f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example.com"
        phone = f"(555) {rng.randint(200, 999):03d}-{rng.randint(1000, 9999):04d}"
        status = rng.choice(status_pool)
        source, source_bucket, utm_source, utm_medium = rng.choice(source_pool)

        is_converted = status == "Converted"
        days_ago = int(rng.triangular(0, 90, 12))
        created = now - timedelta(days=days_ago, hours=rng.randint(0, 23))

        # Facility state assignment
        r = rng.random()
        if r < 0.45:
            state = "FL"
        elif r < 0.75:
            state = "AZ"
        elif r < 0.95:
            state = "TN"
        else:
            state = rng.choice(["CA", "TX", "GA", "NY"])

        # Attribution: gclid for Google sources, fbclid for Meta sources
        gclid = None
        fbclid = None
        utm_campaign = None
        if source_bucket == "google_ads":
            gclid = "CjwK" + hashlib.md5(f"gclid_{idx}".encode()).hexdigest()[:32]
            utm_campaign = rng.choice(g_campaign_slugs)
        elif source_bucket == "meta_ads":
            fbclid = "IwAR" + hashlib.md5(f"fbclid_{idx}".encode()).hexdigest()[:28]
            utm_campaign = rng.choice([
                "serenity_fl_lead_gen", "new_horizons_az_lead_gen", "pathway_tn_lead_gen",
            ])

        rows.append(OrganizationSalesforceLead(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("lead", idx),
            is_deleted=False,
            salutation=rng.choice(["Mr.", "Ms.", "Mrs.", "Dr."]),
            first_name=first,
            last_name=last,
            name=f"{first} {last}",
            title=None,
            company=f"{last} Holdings" if rng.random() < 0.25 else "Individual",
            industry=rng.choice(_INDUSTRIES) if rng.random() < 0.25 else None,
            email=email,
            phone=phone,
            mobile_phone=phone,
            state=state,
            city=rng.choice(["Palm Beach", "Scottsdale", "Nashville", "Tampa", "Phoenix"]),
            postal_code=rng.choice(["33480", "85251", "37201", "33401", "85260"]),
            country="United States",
            status=status,
            stage_status=status,
            lead_source=source,
            rating=rng.choice(["Hot", "Warm", "Cold"]),
            owner_id=_OWNERS[idx % len(_OWNERS)][0],
            owner_name=_OWNERS[idx % len(_OWNERS)][1],
            is_converted=is_converted,
            converted_date=(created + timedelta(days=rng.randint(1, 14))) if is_converted else None,
            description=None,
            created_date=created,
            created_by_id=_OWNERS[0][0],
            last_modified_date=created + timedelta(hours=rng.randint(1, 72)),
            last_modified_by_id=_OWNERS[idx % len(_OWNERS)][0],
            last_activity_date=created + timedelta(hours=rng.randint(1, 96)),
            gclid=gclid,
            fbclid=fbclid,
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=utm_campaign,
            synced_at=now,
            sync_hash=hashlib.md5(f"demo-sf-lead-{idx}".encode()).hexdigest(),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF leads")
    return rows


def _seed_opportunities(
    db: Session, demo_org_id: str, rng: random.Random,
    accounts: list, contacts: list, campaigns: list,
) -> list:
    """Seed organization_salesforce_opportunities (40 rows)."""
    existing_count = db.query(OrganizationSalesforceOpportunity).filter(
        OrganizationSalesforceOpportunity.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF opportunities already exist, skipping")
        return db.query(OrganizationSalesforceOpportunity).filter(
            OrganizationSalesforceOpportunity.organization_id == demo_org_id
        ).all()

    now = datetime.now(timezone.utc)
    rows = []
    stage_pool = []
    for stage, weight, _prob, _closed, _won in _OPP_STAGES:
        stage_pool.extend([stage] * int(weight * 100))
    stage_meta = {s: (p, c, w) for s, _, p, c, w in _OPP_STAGES}

    source_pool = []
    for source, bucket, weight, utm_s, utm_m in _LEAD_SOURCES:
        source_pool.extend([(source, bucket, utm_s, utm_m)] * int(weight * 100))

    for idx in range(1, 41):
        account = rng.choice(accounts)
        contact = rng.choice([c for c in contacts if c.account_id == account.salesforce_id]) \
            if any(c.account_id == account.salesforce_id for c in contacts) else None
        campaign = rng.choice(campaigns)
        stage = rng.choice(stage_pool)
        prob, is_closed, is_won = stage_meta[stage]
        amount = float(rng.randint(8_000, 75_000))
        source, source_bucket, utm_source, utm_medium = rng.choice(source_pool)

        days_old = rng.randint(5, 120)
        created = now - timedelta(days=days_old)
        close_date = now + timedelta(days=rng.randint(7, 90)) if not is_closed else now - timedelta(days=rng.randint(1, 30))

        rows.append(OrganizationSalesforceOpportunity(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("opportunity", idx),
            is_deleted=False,
            name=f"{account.name} — {stage}",
            account_id=account.salesforce_id,
            account_name=account.name,
            stage_name=stage,
            probability=prob,
            forecast_category="Closed" if is_closed else ("Pipeline" if prob < 0.7 else "Best Case"),
            forecast_category_name="Closed" if is_closed else ("Pipeline" if prob < 0.7 else "Best Case"),
            is_closed=is_closed,
            is_won=is_won,
            amount=amount,
            expected_revenue=amount * prob,
            close_date=close_date,
            opportunity_type=rng.choice(["New Business", "Existing - Expansion", "Renewal"]),
            lead_source=source,
            next_step=rng.choice(["Send proposal", "Schedule call", "Insurance verification", "Family decision pending"]),
            campaign_id=campaign.salesforce_id,
            campaign_name=campaign.name,
            primary_contact_id=contact.salesforce_id if contact else None,
            primary_contact_name=contact.name if contact else None,
            description=f"{stage} opportunity for {account.name}",
            owner_id=_OWNERS[idx % len(_OWNERS)][0],
            owner_name=_OWNERS[idx % len(_OWNERS)][1],
            created_date=created,
            created_by_id=_OWNERS[0][0],
            last_modified_date=now - timedelta(days=rng.randint(0, 14)),
            last_modified_by_id=_OWNERS[idx % len(_OWNERS)][0],
            last_activity_date=now - timedelta(days=rng.randint(0, 30)),
            last_stage_change_date=now - timedelta(days=rng.randint(0, 30)),
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=campaign.utm_campaign,
            synced_at=now,
            sync_hash=hashlib.md5(f"demo-sf-opp-{idx}".encode()).hexdigest(),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF opportunities")
    return rows


def _seed_campaign_members(
    db: Session, demo_org_id: str, rng: random.Random,
    campaigns: list, leads: list, contacts: list,
) -> None:
    """Seed organization_salesforce_campaign_members (~100 rows linking
    leads/contacts to campaigns)."""
    existing_count = db.query(OrganizationSalesforceCampaignMember).filter(
        OrganizationSalesforceCampaignMember.organization_id == demo_org_id
    ).count()
    if existing_count:
        logger.info("Demo SF campaign members already exist, skipping")
        return

    now = datetime.now(timezone.utc)
    rows = []
    used_pairs: set = set()
    idx = 0

    # Roughly 70 lead-members + 30 contact-members
    while idx < 100:
        idx += 1
        campaign = rng.choice(campaigns)
        if idx <= 70:
            person = rng.choice(leads)
            lead_id, contact_id = person.salesforce_id, None
            person_owner = person.owner_id
        else:
            person = rng.choice(contacts)
            lead_id, contact_id = None, person.salesforce_id
            person_owner = person.owner_id
        pair = (campaign.salesforce_id, lead_id, contact_id)
        if pair in used_pairs:
            continue
        used_pairs.add(pair)

        has_responded = rng.random() < 0.4
        created = now - timedelta(days=rng.randint(2, 60))
        rows.append(OrganizationSalesforceCampaignMember(
            organization_id=demo_org_id,
            salesforce_id=_sf_id("campaign_member", idx),
            is_deleted=False,
            campaign_id=campaign.salesforce_id,
            campaign_name=campaign.name,
            lead_id=lead_id,
            contact_id=contact_id,
            lead_or_contact_id=lead_id or contact_id,
            lead_or_contact_owner_id=person_owner,
            status=rng.choice(["Sent", "Received", "Responded"]) if has_responded else "Sent",
            has_responded=has_responded,
            first_responded_date=(created + timedelta(hours=rng.randint(1, 96))) if has_responded else None,
            created_date=created,
            last_modified_date=created + timedelta(hours=rng.randint(1, 240)),
        ))
    _bulk_insert_batched(db, rows)
    db.commit()
    logger.info(f"Seeded {len(rows)} demo SF campaign members")


def _seed_mappings(
    db: Session, demo_org_id: str, fields_by_object: dict, campaigns: list
) -> None:
    """Seed Lead.Status stage mappings, Opportunity.StageName mappings, and
    LeadSource → bucket mappings (incl. campaign linkage for ad-platform sources).
    """
    # Find the source fields
    lead_status_field = fields_by_object.get("Lead", {}).get("Status")
    opp_stage_field = fields_by_object.get("Opportunity", {}).get("StageName")
    lead_source_field = fields_by_object.get("Lead", {}).get("LeadSource")

    now = datetime.now(timezone.utc)

    # Lead.Status mappings
    if lead_status_field:
        existing = {
            m.source_value: m
            for m in db.query(OrganizationStageMapping)
            .filter(
                OrganizationStageMapping.organization_id == demo_org_id,
                OrganizationStageMapping.source_field_id == lead_status_field.id,
            )
            .all()
        }
        stage_map = [
            ("Open - Not Contacted", "new", 10),
            ("Working - Contacted",  "pending_vob", 20),
            ("Qualified",            "viable_vob", 30),
            ("Unqualified",          "disqualified", 40),
            ("Converted",            "admitted", 50),
        ]
        rows = [
            OrganizationStageMapping(
                organization_id=demo_org_id,
                source_field_id=lead_status_field.id,
                source_value=src,
                standard_stage=std,
                display_order=order,
                is_active=True,
                created_at=now,
            )
            for src, std, order in stage_map
            if src not in existing
        ]
        if rows:
            db.add_all(rows)

    # Opportunity.StageName mappings
    if opp_stage_field:
        existing = {
            m.source_value: m
            for m in db.query(OrganizationStageMapping)
            .filter(
                OrganizationStageMapping.organization_id == demo_org_id,
                OrganizationStageMapping.source_field_id == opp_stage_field.id,
            )
            .all()
        }
        opp_map = [
            ("Prospecting",     "new",           10),
            ("Qualification",   "pending_vob",   20),
            ("Needs Analysis",  "viable_vob",    30),
            ("Proposal",        "pitched",       40),
            ("Negotiation",     "pitched",       45),
            ("Closed Won",      "admitted",      50),
            ("Closed Lost",     "disqualified",  60),
        ]
        rows = [
            OrganizationStageMapping(
                organization_id=demo_org_id,
                source_field_id=opp_stage_field.id,
                source_value=src,
                standard_stage=std,
                display_order=order,
                is_active=True,
                created_at=now,
            )
            for src, std, order in opp_map
            if src not in existing
        ]
        if rows:
            db.add_all(rows)

    # LeadSource → bucket mappings (Lead object)
    if lead_source_field:
        existing = {
            m.source_value: m
            for m in db.query(OrganizationLeadSourceMapping)
            .filter(
                OrganizationLeadSourceMapping.organization_id == demo_org_id,
                OrganizationLeadSourceMapping.source_field_id == lead_source_field.id,
            )
            .all()
        }
        bucket_labels = {
            "google_ads": "Google Ads",
            "meta_ads":   "Meta Ads",
            "other":      "Other",
        }
        ls_rows = []
        order = 10
        for source, bucket, _w, _us, _um in _LEAD_SOURCES:
            if source in existing:
                continue
            ls_rows.append(OrganizationLeadSourceMapping(
                organization_id=demo_org_id,
                source_field_id=lead_source_field.id,
                source_value=source,
                group_name=bucket,
                group_label=bucket_labels[bucket],
                is_default_group=True,
                display_order=order,
                is_active=True,
                created_at=now,
            ))
            order += 10
        if ls_rows:
            db.add_all(ls_rows)
        db.flush()

        # Campaign linkage: tie Google Ads / Meta lead source values to specific SF campaigns
        ls_by_value = {
            m.source_value: m
            for m in db.query(OrganizationLeadSourceMapping)
            .filter(
                OrganizationLeadSourceMapping.organization_id == demo_org_id,
                OrganizationLeadSourceMapping.source_field_id == lead_source_field.id,
            )
            .all()
        }
        existing_link = {
            (l.source_value, l.campaign_id)
            for l in db.query(OrganizationLeadSourceCampaignMapping)
            .filter(OrganizationLeadSourceCampaignMapping.organization_id == demo_org_id)
            .all()
        }
        # Pick representative Google + Meta SF campaigns for cross-platform linkage
        google_camp = next(
            (c for c in campaigns if "Google Ads" in c.name and c.google_ads_campaign_id),
            None,
        )
        meta_camp = next((c for c in campaigns if "Meta Ads" in c.name), None)
        link_rows = []
        link_specs = [
            ("Google Ads",       "google_ads", google_camp),
            ("Google - Branded", "google_ads", google_camp),
            ("Meta Ads",         "meta_ads",   meta_camp),
            ("Instagram Ads",    "meta_ads",   meta_camp),
        ]
        for source_value, platform, campaign in link_specs:
            if not campaign:
                continue
            # Use the platform's native campaign ID (Google Ads numeric) for google_ads,
            # SF campaign salesforce_id otherwise.
            platform_campaign_id = (
                campaign.google_ads_campaign_id
                if platform == "google_ads" and campaign.google_ads_campaign_id
                else campaign.salesforce_id
            )
            if (source_value, platform_campaign_id) in existing_link:
                continue
            link_rows.append(OrganizationLeadSourceCampaignMapping(
                organization_id=demo_org_id,
                source_value=source_value,
                platform=platform,
                campaign_id=platform_campaign_id,
                campaign_name=campaign.name,
                created_at=now,
            ))
        if link_rows:
            db.add_all(link_rows)

    db.commit()
    logger.info("Seeded demo SF stage + lead-source mappings")
