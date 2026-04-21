"""Add composite indexes for scaling hot query paths.

Part of the Phase 1 pre-scaling plan. Adds org-scoped composite indexes
on the dialer queue and CRM status dashboard queries. All indexes created
CONCURRENTLY so they do not lock the tables during build.

Skipped (already present per model audit):
  - audit_log(organization_id, created_at): ix_audit_log_org_created
  - call_level_data(organization_id, call_datetime): covered by several
    (organization_id, X, call_datetime) composites as prefix

Revision ID: 117_scaling_composite_indexes
Revises: 116_decrypt_user_email_and_name_fields
Create Date: 2026-04-20
"""

from alembic import op
import sqlalchemy as sa

revision = '117_scaling_composite_indexes'
down_revision = '116_decrypt_user_email_and_name_fields'
branch_labels = None
depends_on = None


def _index_exists(conn, index_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :idx"
    ), {"idx": index_name})
    return result.fetchone() is not None


# Indexes to create. Each tuple: (index_name, table, ddl)
# DDL uses CREATE INDEX CONCURRENTLY to avoid exclusive locks during build.
INDEXES = [
    (
        'ix_power_dialer_lead_org_status_created',
        'power_dialer_leads',
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_power_dialer_lead_org_status_created "
        "ON power_dialer_leads (organization_id, dialer_status, created_at DESC)",
    ),
    (
        'ix_power_dialer_lead_org_keep_status',
        'power_dialer_leads',
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_power_dialer_lead_org_keep_status "
        "ON power_dialer_leads (organization_id, keep_in_dialer, dialer_status)",
    ),
    (
        'ix_crm_org_status_lead_created',
        'crm_enhancement',
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_org_status_lead_created "
        "ON crm_enhancement (organization_id, status, lead_created_at DESC)",
    ),
]


def upgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    # CONCURRENTLY cannot run inside a transaction. Alembic wraps upgrade() in
    # one by default; we step outside via the dedicated autocommit block.
    with op.get_context().autocommit_block():
        for name, _table, ddl in INDEXES:
            if _index_exists(conn, name):
                continue
            op.execute(sa.text(ddl))


def downgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    with op.get_context().autocommit_block():
        for name, _table, _ddl in INDEXES:
            if _index_exists(conn, name):
                op.execute(sa.text(f"DROP INDEX CONCURRENTLY IF EXISTS {name}"))
