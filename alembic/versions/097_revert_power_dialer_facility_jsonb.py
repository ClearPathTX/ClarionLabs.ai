"""Revert facility JSONB columns from power_dialer_leads only.

The JSONB columns on power_dialer_leads broke the dialer. CRM enhancement
columns are kept — only power_dialer_leads is reverted.

Revision ID: 097_revert_power_dialer_facility_jsonb
Revises: 096_facility_flags_jsonb
Create Date: 2026-03-23
"""

from alembic import op
import sqlalchemy as sa

revision = '097_revert_power_dialer_facility_jsonb'
down_revision = '096_facility_flags_jsonb'
branch_labels = None
depends_on = None


def _col_exists(conn, table, column):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"
    ), {"t": table, "c": column})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    if _col_exists(conn, 'power_dialer_leads', 'facility_vob_flags'):
        op.drop_column('power_dialer_leads', 'facility_vob_flags')
    if _col_exists(conn, 'power_dialer_leads', 'facility_admit_alerts'):
        op.drop_column('power_dialer_leads', 'facility_admit_alerts')


def downgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    from sqlalchemy.dialects.postgresql import JSONB

    if not _col_exists(conn, 'power_dialer_leads', 'facility_vob_flags'):
        op.add_column('power_dialer_leads', sa.Column('facility_vob_flags', JSONB, server_default='{}'))
    if not _col_exists(conn, 'power_dialer_leads', 'facility_admit_alerts'):
        op.add_column('power_dialer_leads', sa.Column('facility_admit_alerts', JSONB, server_default='{}'))
