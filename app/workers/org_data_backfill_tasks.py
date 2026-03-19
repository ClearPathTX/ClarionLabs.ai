"""
SaaS Org Data Backfill Tasks

Copies historical data from the internal org sentinel
(00000000-0000-4000-a000-000000000001) to a real SaaS organization UUID.

Used when a facility is onboarded as a SaaS client and already has historical
data in the database under the internal org — skips the need for a full
historical re-sync from the source APIs.

After backfill, FacilityRegistry automatically resolves the org via
organizations.name + its linked organization_google_ads_accounts /
organization_meta_ads_accounts rows — no migration or code change required.

Tasks:
  backfill_google_ads_for_org   — 7 Google Ads performance tables (by customer_id)
  backfill_crm_for_org          — power_dialer_leads + crm_enhancement (by facility_name)
  backfill_salesforce_for_org   — 6 Salesforce CRM tables (org-scoped, no secondary key)
  retag_sentinel_data           — DAILY: copies all Google Ads (7 tables) + GA4 (19 tables)
                                  from sentinel → SaaS orgs. Scheduled via Celery Beat.

Meta: Meta Pipeline writes directly to the SaaS org once account is linked — no backfill needed.

Usage (Celery CLI):
    celery -A app.workers.celery_app call \\
        app.workers.org_data_backfill_tasks.backfill_google_ads_for_org \\
        --args='["f5229620-1c68-41fc-9b33-2a0ab328bdeb", "3362544966", "Wellness Haven"]'

    celery -A app.workers.celery_app call \\
        app.workers.org_data_backfill_tasks.backfill_crm_for_org \\
        --args='["f5229620-1c68-41fc-9b33-2a0ab328bdeb", "Wellness Haven"]'

    celery -A app.workers.celery_app call \\
        app.workers.org_data_backfill_tasks.backfill_salesforce_for_org \\
        --args='["f5229620-1c68-41fc-9b33-2a0ab328bdeb"]'
"""

from loguru import logger
from sqlalchemy import text

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session

INTERNAL_ORG_ID = "00000000-0000-4000-a000-000000000001"

# All Google Ads performance tables with serial integer PKs.
# Order matters: copy broader tables first for logical consistency.
GOOGLE_ADS_TABLES = [
    "campaign_performance",
    "keyword_performance",
    "search_term_performance",
    "ad_group_performance",
    "ads_performance",
    "conversion_actions",
    "google_ads_change_events",
]


@celery_app.task(
    name="app.workers.org_data_backfill_tasks.backfill_google_ads_for_org",
    bind=True,
    max_retries=1,
    soft_time_limit=1500,  # 25 min
    time_limit=1800,        # 30 min hard limit
)
def backfill_google_ads_for_org(self, saas_org_id: str, customer_id: str, customer_name: str = ""):
    """
    Copy all Google Ads rows for customer_id from the internal org to saas_org_id.

    Idempotent — skips any table that already has rows for the target org.
    Also ensures an OrganizationGoogleAdsAccount linkage row exists.

    Args:
        saas_org_id:    Target SaaS organization UUID.
        customer_id:    Google Ads customer ID as a string (e.g. "3362544966").
        customer_name:  Human-readable name for the linkage row (e.g. "Wellness Haven").
    """
    logger.info(
        f"Starting Google Ads backfill: org={saas_org_id}, customer={customer_id}"
    )
    db = get_unscoped_session()
    try:
        total_copied = 0

        for table in GOOGLE_ADS_TABLES:
            # Idempotency: if any rows already exist for this org+customer, skip the table.
            existing = db.execute(
                text(
                    "SELECT COUNT(*) FROM " + table +
                    " WHERE organization_id = :org_id AND customer_id::text = :cid"
                ),
                {"org_id": saas_org_id, "cid": customer_id},
            ).scalar()

            if existing:
                logger.info(f"  {table}: {existing} rows already present — skipping")
                continue

            # Fetch ordered column names, excluding 'id' (serial — auto-generated on insert).
            cols = [
                row[0]
                for row in db.execute(
                    text(
                        "SELECT column_name "
                        "FROM information_schema.columns "
                        "WHERE table_name = :tname AND column_name != 'id' "
                        "ORDER BY ordinal_position"
                    ),
                    {"tname": table},
                ).fetchall()
            ]

            if not cols:
                logger.warning(f"  {table}: no columns found — skipping")
                continue

            # Build INSERT … SELECT, replacing organization_id with the SaaS org.
            insert_cols = ", ".join(cols)
            select_cols = ", ".join(
                f"'{saas_org_id}'" if c == "organization_id" else c
                for c in cols
            )

            result = db.execute(
                text(
                    "INSERT INTO " + table + " (" + insert_cols + ")"
                    " SELECT " + select_cols +
                    " FROM " + table +
                    " WHERE organization_id = :internal_org_id"
                    " AND customer_id::text = :cid"
                    " ON CONFLICT DO NOTHING"
                ),
                {"internal_org_id": INTERNAL_ORG_ID, "cid": customer_id},
            )
            rows = result.rowcount
            total_copied += rows
            logger.info(f"  {table}: copied {rows} rows")

        # Ensure OrganizationGoogleAdsAccount linkage row exists.
        # Unique constraint: uq_org_gads_org_customer (organization_id, customer_id)
        db.execute(
            text(
                "INSERT INTO organization_google_ads_accounts "
                "    (id, organization_id, customer_id, customer_name, "
                "     is_active, discovered_from_data, sync_enabled) "
                "VALUES "
                "    (gen_random_uuid(), :org_id, :cid, :name, true, true, true) "
                "ON CONFLICT (organization_id, customer_id) DO NOTHING"
            ),
            {
                "org_id": saas_org_id,
                "cid": int(customer_id),
                "name": customer_name or f"Customer {customer_id}",
            },
        )

        db.commit()
        logger.info(
            f"Backfill complete — {total_copied} total rows copied "
            f"to org={saas_org_id}, customer={customer_id}"
        )
        return {
            "status": "success",
            "rows_copied": total_copied,
            "org_id": saas_org_id,
            "customer_id": customer_id,
        }

    except Exception as e:
        db.rollback()
        logger.error(
            f"Backfill failed for org={saas_org_id}, customer={customer_id}: {e}"
        )
        raise

    finally:
        db.close()


@celery_app.task(
    name="app.workers.org_data_backfill_tasks.backfill_crm_for_org",
    bind=True,
    max_retries=1,
    soft_time_limit=900,   # 15 min
    time_limit=1200,        # 20 min hard limit
)
def backfill_crm_for_org(self, saas_org_id: str, facility_name: str):
    """
    Copy CRM data for a facility from the internal org to saas_org_id.

    Tables handled:
      - power_dialer_leads: rows identified by facility_name
      - crm_enhancement: rows identified by facility_name (where set) or
        by campaign_id matching leads already copied to the SaaS org

    Idempotent — skips tables that already have rows for the target org.

    Args:
        saas_org_id:    Target SaaS organization UUID.
        facility_name:  Exact facility_name value stored in the leads table
                        (e.g. "Wellness Haven").
    """
    logger.info(
        f"Starting CRM backfill: org={saas_org_id}, facility='{facility_name}'"
    )
    db = get_unscoped_session()
    try:
        total_copied = 0

        # ------------------------------------------------------------------ #
        # 1. power_dialer_leads — identified by facility_name
        #    COPY (INSERT...SELECT) instead of UPDATE so the internal org keeps its data.
        #    power_dialer_leads has UNIQUE(meta_lead_id, form_id) so we use ON CONFLICT
        #    DO NOTHING to skip rows that already exist for the target org.
        # ------------------------------------------------------------------ #
        existing = db.execute(
            text(
                "SELECT COUNT(*) FROM power_dialer_leads "
                "WHERE organization_id = :org_id AND facility_name = :fname"
            ),
            {"org_id": saas_org_id, "fname": facility_name},
        ).scalar()

        if existing:
            logger.info(
                f"  power_dialer_leads: {existing} rows already present — skipping"
            )
        else:
            cols = [
                row[0]
                for row in db.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'power_dialer_leads' AND column_name != 'id' "
                        "ORDER BY ordinal_position"
                    )
                ).fetchall()
            ]

            insert_cols = ", ".join(cols)
            select_cols = ", ".join(
                f"'{saas_org_id}'" if c == "organization_id" else c
                for c in cols
            )

            result = db.execute(
                text(
                    "INSERT INTO power_dialer_leads (" + insert_cols + ")"
                    " SELECT " + select_cols + " FROM power_dialer_leads"
                    " WHERE organization_id = :internal_org_id"
                    " AND facility_name = :fname"
                    " ON CONFLICT DO NOTHING"
                ),
                {"internal_org_id": INTERNAL_ORG_ID, "fname": facility_name},
            )
            rows = result.rowcount
            total_copied += rows
            logger.info(f"  power_dialer_leads: copied {rows} rows to SaaS org")

        # ------------------------------------------------------------------ #
        # 2. crm_enhancement — identified by facility_name where set,
        #    plus rows whose campaign_id belongs to this org's Google campaigns
        # ------------------------------------------------------------------ #
        existing = db.execute(
            text(
                "SELECT COUNT(*) FROM crm_enhancement "
                "WHERE organization_id = :org_id"
            ),
            {"org_id": saas_org_id},
        ).scalar()

        if existing:
            logger.info(
                f"  crm_enhancement: {existing} rows already present — skipping"
            )
        else:
            cols = [
                row[0]
                for row in db.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'crm_enhancement' AND column_name != 'id' "
                        "ORDER BY ordinal_position"
                    )
                ).fetchall()
            ]

            insert_cols = ", ".join(cols)
            select_cols = ", ".join(
                f"'{saas_org_id}'" if c == "organization_id" else c
                for c in cols
            )

            # Fetch campaign IDs that belong to this SaaS org via Google account linkage.
            # campaign_id is bigint — use ANY(array) to avoid type cast issues.
            campaign_rows = db.execute(
                text(
                    "SELECT DISTINCT cp.campaign_id "
                    "FROM campaign_performance cp "
                    "WHERE cp.organization_id = :org_id "
                    "  AND cp.campaign_id IS NOT NULL"
                ),
                {"org_id": saas_org_id},
            ).fetchall()
            org_campaign_ids = [r[0] for r in campaign_rows]  # keep as int/bigint

            if org_campaign_ids:
                result = db.execute(
                    text(
                        "INSERT INTO crm_enhancement (" + insert_cols + ")"
                        " SELECT " + select_cols + " FROM crm_enhancement"
                        " WHERE organization_id = :internal_org_id"
                        " AND (facility_name = :fname OR campaign_id = ANY(:cids))"
                        " ON CONFLICT DO NOTHING"
                    ),
                    {"internal_org_id": INTERNAL_ORG_ID, "fname": facility_name, "cids": org_campaign_ids},
                )
            else:
                result = db.execute(
                    text(
                        "INSERT INTO crm_enhancement (" + insert_cols + ")"
                        " SELECT " + select_cols + " FROM crm_enhancement"
                        " WHERE organization_id = :internal_org_id"
                        " AND facility_name = :fname"
                        " ON CONFLICT DO NOTHING"
                    ),
                    {"internal_org_id": INTERNAL_ORG_ID, "fname": facility_name},
                )
            rows = result.rowcount
            total_copied += rows
            logger.info(f"  crm_enhancement: copied {rows} rows")

        db.commit()
        logger.info(
            f"CRM backfill complete — {total_copied} total rows copied "
            f"to org={saas_org_id}, facility='{facility_name}'"
        )
        return {
            "status": "success",
            "rows_copied": total_copied,
            "org_id": saas_org_id,
            "facility_name": facility_name,
        }

    except Exception as e:
        db.rollback()
        logger.error(
            f"CRM backfill failed for org={saas_org_id}, facility='{facility_name}': {e}"
        )
        raise

    finally:
        db.close()


# All Salesforce CRM tables with (organization_id, salesforce_id) unique constraints.
# CPTS Backend syncs these under the internal sentinel org; this task copies them
# to a SaaS org so they're visible through RLS.
SALESFORCE_TABLES = [
    # table_name                             unique_constraint_name
    ("organization_salesforce_leads",        "uq_user_sf_lead"),
    ("organization_salesforce_contacts",     "uq_user_sf_contact"),
    ("organization_salesforce_accounts",     "uq_user_sf_account"),
    ("organization_salesforce_opportunities","uq_user_sf_opportunity"),
    ("organization_salesforce_campaigns",    "uq_user_sf_campaign"),
    ("organization_salesforce_campaign_members", "uq_user_sf_campaign_member"),
]


@celery_app.task(
    name="app.workers.org_data_backfill_tasks.backfill_salesforce_for_org",
    bind=True,
    max_retries=1,
    soft_time_limit=900,   # 15 min
    time_limit=1200,        # 20 min hard limit
)
def backfill_salesforce_for_org(self, saas_org_id: str):
    """
    Copy all Salesforce CRM rows from the internal org to saas_org_id.

    Handles 6 tables:
      organization_salesforce_leads, organization_salesforce_contacts,
      organization_salesforce_accounts, organization_salesforce_opportunities,
      organization_salesforce_campaigns, organization_salesforce_campaign_members.

    All tables have a UNIQUE(organization_id, salesforce_id) constraint —
    ON CONFLICT DO NOTHING ensures idempotency.
    Skips any table that already has rows for the target org.

    Args:
        saas_org_id: Target SaaS organization UUID (e.g. Wellness Haven's UUID).

    Usage:
        celery -A app.workers.celery_app call \\
            app.workers.org_data_backfill_tasks.backfill_salesforce_for_org \\
            --args='["f5229620-1c68-41fc-9b33-2a0ab328bdeb"]'
    """
    logger.info(f"Starting Salesforce backfill: org={saas_org_id}")
    db = get_unscoped_session()
    try:
        total_copied = 0

        for table, _constraint in SALESFORCE_TABLES:
            # Idempotency: if any rows already exist for this org, skip the table.
            existing = db.execute(
                text(
                    "SELECT COUNT(*) FROM " + table +
                    " WHERE organization_id = :org_id"
                ),
                {"org_id": saas_org_id},
            ).scalar()

            if existing:
                logger.info(f"  {table}: {existing} rows already present — skipping")
                continue

            # Fetch ordered column names, excluding 'id' (serial — auto-generated).
            cols = [
                row[0]
                for row in db.execute(
                    text(
                        "SELECT column_name "
                        "FROM information_schema.columns "
                        "WHERE table_name = :tname AND column_name != 'id' "
                        "ORDER BY ordinal_position"
                    ),
                    {"tname": table},
                ).fetchall()
            ]

            if not cols:
                logger.warning(f"  {table}: no columns found — skipping")
                continue

            # Build INSERT … SELECT, substituting organization_id with the SaaS org.
            insert_cols = ", ".join(cols)
            select_cols = ", ".join(
                f"'{saas_org_id}'" if c == "organization_id" else c
                for c in cols
            )

            result = db.execute(
                text(
                    "INSERT INTO " + table + " (" + insert_cols + ")"
                    " SELECT " + select_cols +
                    " FROM " + table +
                    " WHERE organization_id = :internal_org_id"
                    " ON CONFLICT DO NOTHING"
                ),
                {"internal_org_id": INTERNAL_ORG_ID},
            )
            rows = result.rowcount
            total_copied += rows
            logger.info(f"  {table}: copied {rows} rows")

        db.commit()
        logger.info(
            f"Salesforce backfill complete — {total_copied} total rows copied "
            f"to org={saas_org_id}"
        )
        return {
            "status": "success",
            "rows_copied": total_copied,
            "org_id": saas_org_id,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Salesforce backfill failed for org={saas_org_id}: {e}")
        raise

    finally:
        db.close()


@celery_app.task(
    name="app.workers.org_data_backfill_tasks.retag_sentinel_campaign_performance",
    bind=True,
    max_retries=1,
    soft_time_limit=300,  # 5 min
    time_limit=600,        # 10 min hard limit
)
def retag_sentinel_campaign_performance(self):
    """Legacy alias — calls retag_sentinel_data."""
    return retag_sentinel_data(self)


# ---------------------------------------------------------------------------
# Google Ads tables + dedup keys (no unique constraints, so we use NOT EXISTS)
# ---------------------------------------------------------------------------
GOOGLE_ADS_RETAG_CONFIG = [
    {
        "table": "campaign_performance",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "campaign_id", "date"],
    },
    {
        "table": "keyword_performance",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "campaign_id", "ad_group_id", "keyword_text", "match_type", "date"],
    },
    {
        "table": "search_term_performance",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "campaign_id", "ad_group_id", "search_term", "date"],
    },
    {
        "table": "ad_group_performance",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "campaign_id", "ad_group_id", "date"],
    },
    {
        "table": "ads_performance",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "campaign_id", "ad_id", "date"],
    },
    {
        "table": "conversion_actions",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "conversion_action_id", "date"],
    },
    {
        "table": "google_ads_change_events",
        "match_key": "customer_id",
        "dedup_cols": ["customer_id", "resource_name", "change_date_time"],
        "date_col": "change_date_time",
    },
]

# GA4 daily data tables to retag.  All keyed by property_mapping_id.
GA4_RETAG_TABLES = [
    "ga4_summary_daily",
    "ga4_traffic_daily",
    "ga4_pages_daily",
    "ga4_geo_daily",
    "ga4_devices_daily",
    "ga4_events_daily",
    "ga4_acquisition_daily",
    "ga4_user_types_daily",
    "ga4_hourly_patterns_daily",
    "ga4_google_ads_daily",
    "ga4_site_search_daily",
    "ga4_scroll_depth_daily",
    "ga4_file_downloads_daily",
    "ga4_outbound_clicks_daily",
    "ga4_video_engagement_daily",
    "ga4_landing_pages_extended_daily",
    "ga4_content_groups_daily",
    "ga4_languages_daily",
    "ga4_referrers_daily",
]


def _get_table_cols(db, table_name: str, exclude=("id",)):
    """Return ordered column names for a table, excluding given columns."""
    rows = db.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = :tname AND column_name != ALL(:excl) "
            "ORDER BY ordinal_position"
        ),
        {"tname": table_name, "excl": list(exclude)},
    ).fetchall()
    return [r[0] for r in rows]


def _retag_google_ads(db):
    """Copy Google Ads rows from sentinel → SaaS orgs. Returns (copied, skipped)."""
    total_copied = 0
    total_skipped = 0

    # Find all (customer_id, org_id) pairs for non-sentinel orgs.
    # A customer_id may map to multiple orgs — copy sentinel data to all of them.
    mappings = db.execute(text("""
        SELECT DISTINCT customer_id, organization_id AS org_id
        FROM organization_google_ads_accounts
        WHERE organization_id != :sentinel
          AND is_active = true
    """), {"sentinel": INTERNAL_ORG_ID}).fetchall()

    if not mappings:
        logger.info("[retag] No Google Ads customer_id→org mappings found")
        return 0, 0

    for cfg in GOOGLE_ADS_RETAG_CONFIG:
        table = cfg["table"]
        dedup_cols = cfg["dedup_cols"]
        date_col = cfg.get("date_col", "date")

        cols = _get_table_cols(db, table)
        if not cols:
            logger.warning(f"[retag] {table}: no columns found — skipping")
            continue

        insert_cols = ", ".join(cols)

        for mapping in mappings:
            customer_id = mapping.customer_id
            org_id = mapping.org_id

            # Find the latest date already present for this org+customer to
            # narrow the scan.  Only sentinel rows newer than this need copying.
            latest = db.execute(text(
                f"SELECT MAX({date_col}) FROM {table}"
                f" WHERE organization_id = :org_id"
                f"   AND {cfg['match_key']}::text = :cid"
            ), {"org_id": org_id, "cid": str(customer_id)}).scalar()

            select_cols = ", ".join(
                f"'{org_id}'" if c == "organization_id" else f"src.{c}"
                for c in cols
            )

            # NOT EXISTS dedup: match on natural key columns
            dedup_where = " AND ".join(
                f"dst.{c} = src.{c}" for c in dedup_cols
            )

            # Build date filter — only scan rows after the latest existing date
            # (with 1-day overlap for safety).  On first run latest is None so
            # we copy everything.
            date_filter = ""
            params = {"cid": str(customer_id), "sentinel": INTERNAL_ORG_ID, "org_id": org_id}
            if latest is not None:
                date_filter = f" AND src.{date_col} >= :since"
                params["since"] = latest

            result = db.execute(text(
                f"INSERT INTO {table} ({insert_cols})"
                f" SELECT {select_cols}"
                f" FROM {table} src"
                f" WHERE src.{cfg['match_key']}::text = :cid"
                f" AND src.organization_id = :sentinel"
                f"{date_filter}"
                f" AND NOT EXISTS ("
                f"   SELECT 1 FROM {table} dst"
                f"   WHERE {dedup_where}"
                f"   AND dst.organization_id = :org_id"
                f" )"
            ), params)

            copied = result.rowcount
            total_copied += copied

            if copied:
                logger.info(f"[retag] {table}: copied {copied} rows for customer {customer_id} → org {org_id}")

    return total_copied, total_skipped


def _retag_ga4(db):
    """Copy GA4 daily rows from sentinel → SaaS orgs. Returns (copied, skipped)."""
    total_copied = 0

    # Resolve: for each property_mapping_id under the sentinel, find the SaaS org
    # that owns the same GA4 property via organization_ga4_accounts.
    # Chain: ga4_property_mapping.ga4_property_id → organization_ga4_accounts.property_id
    property_map = db.execute(text("""
        SELECT pm.id AS mapping_id, oga.organization_id AS org_id
        FROM ga4_property_mapping pm
        JOIN organization_ga4_accounts oga
          ON pm.ga4_property_id = oga.property_id
        WHERE oga.organization_id != :sentinel
          AND oga.is_active = true
          AND pm.is_active = true
    """), {"sentinel": INTERNAL_ORG_ID}).fetchall()

    if not property_map:
        logger.info("[retag] No GA4 property→org mappings found")
        return 0, 0

    for table in GA4_RETAG_TABLES:
        cols = _get_table_cols(db, table)
        if not cols:
            logger.warning(f"[retag] {table}: no columns found — skipping")
            continue

        # Verify table has both property_mapping_id and organization_id
        if "property_mapping_id" not in cols or "organization_id" not in cols:
            logger.warning(f"[retag] {table}: missing expected columns — skipping")
            continue

        insert_cols = ", ".join(cols)

        for pm in property_map:
            mapping_id = pm.mapping_id
            org_id = pm.org_id

            select_cols = ", ".join(
                f"'{org_id}'" if c == "organization_id" else f"src.{c}"
                for c in cols
            )

            # GA4 tables have unique constraints (from migration 059) that include
            # organization_id, so ON CONFLICT DO NOTHING handles dedup correctly.
            result = db.execute(text(
                f"INSERT INTO {table} ({insert_cols})"
                f" SELECT {select_cols}"
                f" FROM {table} src"
                f" WHERE src.property_mapping_id = :pm_id"
                f"   AND src.organization_id = :sentinel"
                f" ON CONFLICT DO NOTHING"
            ), {"pm_id": mapping_id, "sentinel": INTERNAL_ORG_ID, "org_id": org_id})

            copied = result.rowcount
            total_copied += copied

            if copied:
                logger.info(f"[retag] {table}: copied {copied} rows for mapping {mapping_id} → org {org_id}")

    return total_copied, 0


@celery_app.task(
    name="app.workers.org_data_backfill_tasks.retag_sentinel_data",
    bind=True,
    max_retries=1,
    soft_time_limit=900,   # 15 min (more tables now)
    time_limit=1200,        # 20 min hard limit
)
def retag_sentinel_data(self):
    """
    Periodic task: copy Google Ads + GA4 rows written by CPTS Backend under
    the internal sentinel org (00000000-0000-4000-a000-000000000001) to real
    SaaS orgs so they're visible through RLS.

    Google Ads tables (7): campaign_performance, keyword_performance,
        search_term_performance, ad_group_performance, ads_performance,
        conversion_actions, google_ads_change_events.
    GA4 tables (19): all ga4_*_daily tables.

    The internal org keeps its data — this task only duplicates rows.
    Idempotent — safe to run repeatedly.
    """
    logger.info("Starting retag_sentinel_data task (Google Ads + GA4)")
    db = get_unscoped_session()
    try:
        # Allow up to 5 min per statement (default is often 30s)
        db.execute(text("SET LOCAL statement_timeout = '300000'"))
        gads_copied, gads_skipped = _retag_google_ads(db)
        ga4_copied, _ = _retag_ga4(db)

        db.commit()
        logger.info(
            f"retag_sentinel_data complete — "
            f"Google Ads: copied {gads_copied}, skipped ~{gads_skipped}; "
            f"GA4: copied {ga4_copied}"
        )
        return {
            "status": "success",
            "google_ads_copied": gads_copied,
            "google_ads_skipped": gads_skipped,
            "ga4_copied": ga4_copied,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"retag_sentinel_data failed: {e}")
        raise

    finally:
        db.close()
