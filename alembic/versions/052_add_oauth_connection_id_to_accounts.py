"""Add oauth_connection_id to account tables + label to connections

Revision ID: 052_add_oauth_connection_id_to_accounts
Revises: 051_change_keep_in_dialer_default
Create Date: 2026-02-19

Enables multiple OAuth connections per service per organization.
- Adds oauth_connection_id FK on google_ads/meta_ads/ga4 account tables
- Adds label column on organization_oauth_connections for human-readable names
- Backfills oauth_connection_id for orgs with exactly 1 connection per service
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '052_add_oauth_connection_id_to_accounts'
down_revision = '051_change_keep_in_dialer_default'
branch_labels = None
depends_on = None

ACCOUNT_TABLES = [
    'organization_google_ads_accounts',
    'organization_meta_ads_accounts',
    'organization_ga4_accounts',
]

# Mapping: account_table -> (service_name, account_id_column)
SERVICE_MAP = {
    'organization_google_ads_accounts': ('google_ads', 'customer_id'),
    'organization_meta_ads_accounts': ('meta_ads', 'account_id'),
    'organization_ga4_accounts': ('ga4', 'property_id'),
}


def upgrade() -> None:
    conn = op.get_bind()

    # Get existing columns per table
    def get_columns(table):
        result = conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_name = '{table}'"
        ))
        return {row[0] for row in result}

    # --- Add label to organization_oauth_connections ---
    oauth_cols = get_columns('organization_oauth_connections')
    if 'label' not in oauth_cols:
        op.add_column('organization_oauth_connections',
                       sa.Column('label', sa.String(255), nullable=True))

    # --- Add oauth_connection_id to each account table ---
    for table in ACCOUNT_TABLES:
        existing = get_columns(table)
        if 'oauth_connection_id' not in existing:
            op.add_column(table, sa.Column(
                'oauth_connection_id',
                sa.String(36),
                sa.ForeignKey('organization_oauth_connections.id', ondelete='SET NULL'),
                nullable=True,
            ))
            op.create_index(
                f'ix_{table}_oauth_conn',
                table,
                ['oauth_connection_id'],
            )

    # --- Backfill: link accounts to their connection when org has exactly 1 ---
    for table, (service, _acct_col) in SERVICE_MAP.items():
        conn.execute(text(f"""
            UPDATE {table} a
            SET oauth_connection_id = c.id
            FROM (
                SELECT organization_id, id
                FROM organization_oauth_connections
                WHERE service = :service
                  AND is_connected = true
            ) c
            WHERE a.organization_id = c.organization_id
              AND a.oauth_connection_id IS NULL
              AND (
                SELECT count(*) FROM organization_oauth_connections oc
                WHERE oc.organization_id = a.organization_id
                  AND oc.service = :service
                  AND oc.is_connected = true
              ) = 1
        """), {"service": service})


def downgrade() -> None:
    for table in reversed(ACCOUNT_TABLES):
        op.drop_index(f'ix_{table}_oauth_conn', table_name=table)
        op.drop_column(table, 'oauth_connection_id')
    op.drop_column('organization_oauth_connections', 'label')
