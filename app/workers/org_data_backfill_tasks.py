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
  backfill_google_ads_for_org   — 9 Google Ads tables (by customer_id)
  backfill_crm_for_org          — power_dialer_leads + crm_enhancement (by facility_name)
  backfill_salesforce_for_org   — 6 Salesforce CRM tables (org-scoped, no secondary key)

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

# All Google Ads tables with serial integer PKs.
# Order matters: copy broader tables first for logical consistency.
# Includes performance tables (time-series) + catalog tables (campaigns, accounts).
GOOGLE_ADS_TABLES = [
    "campaign_performance",
    "keyword_performance",
    "search_term_performance",
    "ad_group_performance",
    "ads_performance",
    "conversion_actions",
    "google_ads_change_events",
    "google_ads_campaigns",
    "google_ads_customer_accounts",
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

