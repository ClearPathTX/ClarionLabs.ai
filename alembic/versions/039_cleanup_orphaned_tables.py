"""Drop orphaned empty tables

Revision ID: 039_cleanup_orphaned_tables
Revises: 038_add_org_server_defaults
Create Date: 2026-02-11

Drops 10 tables that are empty (0 rows) and have zero code references:
- change_events: deprecated in favor of google_ads_change_events
- dialer_accounts, dialer_account_reps: replaced by facility_rep_assignments (migration 018)
- meta_ad_insights: replaced by meta_ads_insights_daily
- meta_ads: replaced by meta_ads_ads
- meta_campaigns: replaced by meta_ads_campaigns
- meta_demographics: replaced by meta_ads_insights_demographics
- meta_leads: no code references, no ORM model
- audience_performance: no code references, no ORM model
- copy_performance_analysis: no code references, no ORM model
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '039_cleanup_orphaned_tables'
down_revision = '038_add_org_server_defaults'
branch_labels = None
depends_on = None

TABLES_TO_DROP = [
    'change_events',
    'dialer_accounts',
    'dialer_account_reps',
    'meta_ad_insights',
    'meta_ads',
    'meta_campaigns',
    'meta_demographics',
    'meta_leads',
    'audience_performance',
    'copy_performance_analysis',
]


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in TABLES_TO_DROP:
        if table_name in existing_tables:
            # Safety check: only drop if table is empty
            result = conn.execute(sa.text(f'SELECT COUNT(*) FROM "{table_name}"'))
            count = result.scalar()
            if count == 0:
                op.drop_table(table_name)
            else:
                print(f"WARNING: Skipping {table_name} — has {count} rows (expected 0)")


def downgrade() -> None:
    # Recreate the dropped tables with minimal schema.
    # These are empty tables so no data to restore.

    op.create_table(
        'copy_performance_analysis',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'audience_performance',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'meta_leads',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'meta_demographics',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'meta_campaigns',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'meta_ads',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'meta_ad_insights',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'dialer_account_reps',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dialer_account_id', sa.Integer()),
        sa.Column('user_id', sa.Integer()),
    )

    op.create_table(
        'dialer_accounts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(255)),
    )

    op.create_table(
        'change_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.String(36), nullable=False, server_default='00000000-0000-4000-a000-000000000001'),
        sa.Column('resource_name', sa.String(500), nullable=False),
        sa.Column('customer_id', sa.String(50)),
        sa.Column('change_date_time', sa.DateTime(), nullable=False),
        sa.Column('user_email', sa.String(255)),
        sa.Column('client_type', sa.String(100)),
        sa.Column('change_resource_type', sa.String(100)),
        sa.Column('change_resource_name', sa.String(500)),
        sa.Column('operation', sa.String(50)),
        sa.Column('changes', sa.dialects.postgresql.JSONB()),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('campaign_id', sa.BigInteger()),
        sa.Column('campaign_name', sa.String(255)),
        sa.Column('ad_group_id', sa.BigInteger()),
        sa.Column('ad_group_name', sa.String(255)),
        sa.Column('recommendation_feedback_id', sa.Integer()),
        sa.Column('performance_before', sa.dialects.postgresql.JSONB()),
        sa.Column('performance_after', sa.dialects.postgresql.JSONB()),
        sa.Column('impact_measured', sa.Boolean(), server_default='false'),
        sa.Column('impact_score', sa.Float()),
        sa.Column('updated_at', sa.DateTime()),
    )
