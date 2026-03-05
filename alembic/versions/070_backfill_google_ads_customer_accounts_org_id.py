"""Backfill organization_id on google_ads_customer_accounts

**Database table:** google_ads_customer_accounts
**Issue:** All 17 rows have organization_id = NULL. The column was added by
migration 059 (nullable=True) but the backfill was deferred.

**Fix:** Cross-reference organization_google_ads_accounts (our org-scoped table)
on customer_id to populate organization_id. After backfill, if no NULLs remain,
add a NOT NULL constraint to enforce ownership going forward.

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
    if 'organization_google_ads_accounts' in existing_tables:
        conn.execute(text("""
            UPDATE google_ads_customer_accounts gaca
            SET organization_id = ogaa.organization_id
            FROM organization_google_ads_accounts ogaa
            WHERE ogaa.customer_id::text = gaca.customer_id
              AND gaca.organization_id IS NULL
        """))

    # ── Step 2: Log any rows that couldn't be matched ────────────────────────
    null_count = conn.execute(text(
        "SELECT COUNT(*) FROM google_ads_customer_accounts WHERE organization_id IS NULL"
    )).scalar()

    total_count = conn.execute(text(
        "SELECT COUNT(*) FROM google_ads_customer_accounts"
    )).scalar()

    matched = total_count - null_count

    print(f"[070] google_ads_customer_accounts: {matched}/{total_count} rows backfilled.")

    if null_count > 0:
        unmatched = conn.execute(text(
            "SELECT customer_id, customer_name FROM google_ads_customer_accounts "
            "WHERE organization_id IS NULL"
        )).fetchall()
        print(f"[070] WARNING: {null_count} row(s) could not be matched to an org:")
        for row in unmatched:
            print(f"  customer_id={row[0]}, customer_name={row[1]}")
        print("[070] These accounts exist in CPTS catalog but have no org linkage. "
              "Leaving nullable — NOT NULL constraint NOT applied.")
        return

    # ── Step 3: Add NOT NULL constraint if all rows are covered ─────────────
    conn.execute(text(
        "ALTER TABLE google_ads_customer_accounts "
        "ALTER COLUMN organization_id SET NOT NULL"
    ))
    print("[070] NOT NULL constraint applied to google_ads_customer_accounts.organization_id.")


def downgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    existing_tables = set(insp.get_table_names())

    if 'google_ads_customer_accounts' not in existing_tables:
        return

    cols = {c['name'] for c in insp.get_columns('google_ads_customer_accounts')}
    if 'organization_id' not in cols:
        return

    # Make nullable again
    conn.execute(text(
        "ALTER TABLE google_ads_customer_accounts "
        "ALTER COLUMN organization_id DROP NOT NULL"
    ))

    # Null out all backfilled values
    conn.execute(text(
        "UPDATE google_ads_customer_accounts SET organization_id = NULL"
    ))
