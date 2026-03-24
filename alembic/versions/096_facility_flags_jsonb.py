"""Replace hardcoded facility boolean columns with JSONB on crm_enhancement
and power_dialer_leads.

Adds facility_vob_flags and facility_admit_alerts JSONB columns, then migrates
existing live_vob_* and admit_alert_* boolean data into the new columns.
Old boolean columns are kept for backward compatibility during rollout.

Revision ID: 096_facility_flags_jsonb
Revises: 095_audit_log_immutable
Create Date: 2026-03-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '096_facility_flags_jsonb'
down_revision = '095_audit_log_immutable'
branch_labels = None
depends_on = None

# ── facility keys ──────────────────────────────────────────────────
VOB_FACILITIES = [
    'maple_moon', 'momentous', 'quest2recovery', 'spark_to_recovery',
    'simonds', 'quest_bh', 'forward_recovery', 'new_beginnings',
    'bright_mission', 'golden_road', 'nectar', 'pathways',
    'wellness_haven', 'flagler', 'prism',
]

ADMIT_ALERT_FACILITIES = VOB_FACILITIES + [
    'west_hollywood', 'mindfree',
]


def _col_exists(conn, table, column):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"
    ), {"t": table, "c": column})
    return result.fetchone() is not None


def _add_jsonb_col(conn, table, column):
    if not _col_exists(conn, table, column):
        op.add_column(table, sa.Column(column, JSONB, server_default='{}'))


def _build_jsonb_object_sql(prefix, facilities):
    """Build a jsonb_build_object(...) expression from boolean column names."""
    pairs = []
    for f in facilities:
        col = f"{prefix}{f}"
        pairs.append(f"'{f}', COALESCE({col}, false)")
    return "jsonb_build_object(\n        " + ",\n        ".join(pairs) + "\n    )"


def _migrate_data(conn, table, jsonb_col, prefix, facilities):
    """Copy boolean columns into the new JSONB column for rows that still have '{}'."""
    # Only migrate if the old boolean columns actually exist
    if not _col_exists(conn, table, f"{prefix}{facilities[0]}"):
        return
    obj = _build_jsonb_object_sql(prefix, facilities)
    conn.execute(sa.text(f"""
        UPDATE {table}
        SET {jsonb_col} = {obj}
        WHERE {jsonb_col} = '{{}}'::jsonb OR {jsonb_col} IS NULL
    """))


def upgrade() -> None:
    conn = op.get_bind()

    # Skip on SQLite (used in tests)
    if conn.dialect.name != "postgresql":
        return

    # ── 1. Add JSONB columns ──────────────────────────────────────
    for table in ('crm_enhancement', 'power_dialer_leads'):
        _add_jsonb_col(conn, table, 'facility_vob_flags')
        _add_jsonb_col(conn, table, 'facility_admit_alerts')

    # ── 2. Migrate existing boolean data into JSONB ───────────────
    for table in ('crm_enhancement', 'power_dialer_leads'):
        _migrate_data(conn, table, 'facility_vob_flags', 'live_vob_', VOB_FACILITIES)
        _migrate_data(conn, table, 'facility_admit_alerts', 'admit_alert_', ADMIT_ALERT_FACILITIES)

    # ── 3. Grant RLS permissions ──────────────────────────────────
    # No new tables created, existing RLS policies on crm_enhancement
    # and power_dialer_leads already cover new columns.


def downgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    for table in ('crm_enhancement', 'power_dialer_leads'):
        if _col_exists(conn, table, 'facility_vob_flags'):
            op.drop_column(table, 'facility_vob_flags')
        if _col_exists(conn, table, 'facility_admit_alerts'):
            op.drop_column(table, 'facility_admit_alerts')
