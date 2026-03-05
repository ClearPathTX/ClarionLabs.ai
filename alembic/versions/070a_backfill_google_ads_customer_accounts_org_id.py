"""Backfill organization_id on google_ads_customer_accounts

**Database table:** google_ads_customer_accounts (CPTS-owned)
**Issue:** All 17 rows have organization_id = NULL. The column was added by
migration 059 (nullable=True) but the backfill was deferred.

**Fix:** Cross-reference organization_google_ads_accounts (our org-scoped table)
on customer_id to populate organization_id for rows we can match.

Two deliberate design decisions:
1. DISTINCT ON (customer_id) with ORDER BY connected_at ASC — if the same
   Google Ads customer_id appears under multiple orgs in our table, we
   deterministically pick the earliest-connected org rather than letting
   PostgreSQL choose arbitrarily (which silently corrupts data).
2. No NOT NULL constraint — this table is written by CPTS Backend sync workers
   which do not set organization_id on insert. Applying NOT NULL without
   coordinating with CPTS would break their account discovery inserts.
   The column stays nullable; enforcement is a CPTS-side change.

The join requires a cast: organization_google_ads_accounts.customer_id is BigInt,
google_ads_customer_accounts.customer_id is VARCHAR.

Revision ID: 070_backfill_google_ads_customer_accounts_org_id
Revises: 069_drop_meta_ads_accounts
Create Date: 2026-03-05
"""
from alembic import op
from sqlalchemy import inspect, text

revision = '070_backfill_google_ads_customer_accounts_org_id'
down_revision = '069_drop_meta_ads_accounts'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    existing_tables = set(insp.get_table_names())

    if 'google_ads_customer_accounts' not in existing_tables:
        return

    cols = {c['name'] for c in insp.get_columns('google_ads_customer_accounts')}
    if 'organization_id' not in cols:
        return

    # ── Step 1: Backfill from organization_google_ads_accounts ───────────────
    # organization_google_ads_accounts.customer_id is BigInt
    # google_ads_customer_accounts.customer_id is VARCHAR
    #
    # DISTINCT ON (customer_id::text) with ORDER BY connected_at ASC ensures
    # deterministic org assignment when the same customer_id appears under
    # multiple orgs. Without this, PostgreSQL UPDATE...FROM with multiple
    # matching rows silently picks one arbitrarily.
    if 'organization_google_ads_accounts' in existing_tables:
        conn.execute(text("""
            UPDATE google_ads_customer_accounts gaca
            SET organization_id = sub.organization_id
            FROM (
                SELECT DISTINCT ON (customer_id::text)
                    customer_id::text AS customer_id_text,
                    organization_id
                FROM organization_google_ads_accounts
                ORDER BY customer_id::text, connected_at ASC
            ) sub
            WHERE sub.customer_id_text = gaca.customer_id
              AND gaca.organization_id IS NULL
        """))

    # ── Step 2: Log results ───────────────────────────────────────────────────
    total_count = conn.execute(text(
        "SELECT COUNT(*) FROM google_ads_customer_accounts"
    )).scalar()

    null_count = conn.execute(text(
        "SELECT COUNT(*) FROM google_ads_customer_accounts WHERE organization_id IS NULL"
    )).scalar()

    matched = total_count - null_count
    print(f"[070] google_ads_customer_accounts: {matched}/{total_count} rows backfilled.")

    if null_count > 0:
        unmatched = conn.execute(text(
            "SELECT customer_id, customer_name FROM google_ads_customer_accounts "
            "WHERE organization_id IS NULL"
        )).fetchall()
        print(f"[070] WARNING: {null_count} row(s) have no matching org — "
              "these are CPTS-discovered accounts not yet linked to any organization:")
        for row in unmatched:
            print(f"  customer_id={row[0]}, customer_name={row[1]}")
        print("[070] Leaving nullable. To resolve: link these accounts in "
              "organization_google_ads_accounts, then re-run this migration.")


def downgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    existing_tables = set(insp.get_table_names())

    if 'google_ads_customer_accounts' not in existing_tables:
        return

    cols = {c['name'] for c in insp.get_columns('google_ads_customer_accounts')}
    if 'organization_id' not in cols:
        return

    # Null out all backfilled values — restores pre-070 state
    conn.execute(text(
        "UPDATE google_ads_customer_accounts SET organization_id = NULL"
    ))
