"""Add qualifying_factors, how_did_you_hear, labels to crm_enhancement + lead activity bucket function.

Salesforce "Patient Inquiry" new-lead modal exposes:
  - Qualifying Factors (multi-select)
  - How did you hear about us? (free text)
"My Leads" dashboard needs per-lead activity buckets
  (no_activity / idle / no_upcoming / overdue / due_today / upcoming).

Revision ID: 115_lead_qualifying
Revises: 114_crm_contacts
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB


revision = '115_lead_qualifying'
down_revision = '114_crm_contacts'
branch_labels = None
depends_on = None


def _dialect():
    return op.get_bind().dialect.name


def _col_exists(inspector, table, col):
    return any(c['name'] == col for c in inspector.get_columns(table))


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'crm_enhancement' not in inspector.get_table_names():
        return

    json_type = JSONB if _dialect() == 'postgresql' else sa.JSON

    # qualifying_factors — array of enum strings
    if not _col_exists(inspector, 'crm_enhancement', 'qualifying_factors'):
        op.add_column(
            'crm_enhancement',
            sa.Column('qualifying_factors', json_type, nullable=True, server_default='[]'),
        )

    # how_did_you_hear — free-text answer ("HOW did you hear about us?")
    # distinct from referral_source (categorical) / referred_by (person)
    if not _col_exists(inspector, 'crm_enhancement', 'how_did_you_hear'):
        op.add_column(
            'crm_enhancement',
            sa.Column('how_did_you_hear', sa.Text(), nullable=True),
        )

    # labels — JSONB list of tag strings for Assign Label bulk op
    if not _col_exists(inspector, 'crm_enhancement', 'labels'):
        op.add_column(
            'crm_enhancement',
            sa.Column('labels', json_type, nullable=True, server_default='[]'),
        )

    # Postgres-only: SQL function for activity bucket derivation.
    # Returns one of: no_activity, idle, no_upcoming, overdue, due_today, upcoming.
    # SQLite tests fall back to in-Python derivation (see leads.py::_compute_activity_bucket).
    if _dialect() == 'postgresql':
        op.execute("""
            CREATE OR REPLACE FUNCTION crm_lead_activity_bucket(
                last_activity_at TIMESTAMP,
                next_follow_up_at TIMESTAMP,
                now_ts TIMESTAMP DEFAULT NOW()
            ) RETURNS TEXT AS $$
            BEGIN
                IF last_activity_at IS NULL AND next_follow_up_at IS NULL THEN
                    RETURN 'no_activity';
                END IF;

                IF next_follow_up_at IS NOT NULL THEN
                    IF next_follow_up_at < now_ts THEN
                        RETURN 'overdue';
                    ELSIF next_follow_up_at::date = now_ts::date THEN
                        RETURN 'due_today';
                    ELSE
                        RETURN 'upcoming';
                    END IF;
                END IF;

                -- No upcoming follow-up scheduled
                IF last_activity_at IS NOT NULL AND last_activity_at < now_ts - INTERVAL '14 days' THEN
                    RETURN 'idle';
                END IF;

                RETURN 'no_upcoming';
            END;
            $$ LANGUAGE plpgsql IMMUTABLE;
        """)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if _dialect() == 'postgresql':
        op.execute("DROP FUNCTION IF EXISTS crm_lead_activity_bucket(TIMESTAMP, TIMESTAMP, TIMESTAMP);")

    if 'crm_enhancement' in inspector.get_table_names():
        for col in ('labels', 'how_did_you_hear', 'qualifying_factors'):
            if _col_exists(inspector, 'crm_enhancement', col):
                op.drop_column('crm_enhancement', col)
