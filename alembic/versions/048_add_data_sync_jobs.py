"""Add data_sync_jobs table and sync tracking columns

Revision ID: 048_add_data_sync_jobs
Revises: 047_merge_046_heads
Create Date: 2026-02-16

Creates the data_sync_jobs table used by all three codebases (ClarionLabs.ai,
CPTS Backend, Meta Ads Pipeline) to coordinate data sync operations.

Also adds sync tracking columns to organization_google_ads_accounts and
organization_meta_ads_accounts for backfill status and failure tracking.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB


revision = '048_add_data_sync_jobs'
down_revision = '047_merge_046_heads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # -------------------------------------------------------------------------
    # 1. Create data_sync_jobs table
    # -------------------------------------------------------------------------
    existing_tables = {row[0] for row in conn.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ))}

    if 'data_sync_jobs' not in existing_tables:
        op.create_table(
            'data_sync_jobs',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                       nullable=False),

            # Job identification
            sa.Column('platform', sa.String(20), nullable=False),
            sa.Column('job_type', sa.String(50), nullable=False),
            sa.Column('account_id', sa.String(100), nullable=True),

            # Job status
            sa.Column('status', sa.String(50), nullable=False, server_default='pending'),
            sa.Column('started_at', sa.DateTime, nullable=True),
            sa.Column('completed_at', sa.DateTime, nullable=True),

            # Progress tracking
            sa.Column('total_items', sa.Integer, nullable=True),
            sa.Column('processed_items', sa.Integer, server_default='0'),
            sa.Column('failed_items', sa.Integer, server_default='0'),
            sa.Column('progress_details', JSONB, nullable=True),

            # Date range
            sa.Column('date_start', sa.Date, nullable=True),
            sa.Column('date_end', sa.Date, nullable=True),

            # Error handling
            sa.Column('error_message', sa.Text, nullable=True),
            sa.Column('error_details', JSONB, nullable=True),
            sa.Column('retry_count', sa.Integer, server_default='0'),
            sa.Column('max_retries', sa.Integer, server_default='3'),

            # Worker reference
            sa.Column('celery_task_id', sa.String(255), nullable=True),
            sa.Column('worker_codebase', sa.String(50), nullable=True),

            # Timestamps
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime, server_default=sa.func.now()),
        )

        op.create_index('ix_sync_jobs_org_status', 'data_sync_jobs',
                         ['organization_id', 'status'])
        op.create_index('ix_sync_jobs_platform_status', 'data_sync_jobs',
                         ['platform', 'status'])
        op.create_index('ix_sync_jobs_org_platform', 'data_sync_jobs',
                         ['organization_id', 'platform'])

    # -------------------------------------------------------------------------
    # 2. Add sync tracking columns to organization_google_ads_accounts
    # -------------------------------------------------------------------------
    existing_gads_cols = {row[0] for row in conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'organization_google_ads_accounts'"
    ))}

    gads_columns = [
        ('sync_enabled', 'BOOLEAN DEFAULT true'),
        ('last_sync_at', 'TIMESTAMP'),
        ('last_sync_status', 'VARCHAR(50)'),
        ('last_sync_error', 'TEXT'),
        ('historical_sync_status', "VARCHAR(50) DEFAULT 'pending'"),
        ('historical_sync_completed_at', 'TIMESTAMP'),
        ('consecutive_failures', 'INTEGER DEFAULT 0'),
    ]

    for col_name, col_type in gads_columns:
        if col_name not in existing_gads_cols:
            conn.execute(text(
                f'ALTER TABLE organization_google_ads_accounts '
                f'ADD COLUMN {col_name} {col_type}'
            ))

    # -------------------------------------------------------------------------
    # 3. Add sync tracking columns to organization_meta_ads_accounts
    # -------------------------------------------------------------------------
    existing_meta_cols = {row[0] for row in conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'organization_meta_ads_accounts'"
    ))}

    meta_columns = [
        ('sync_enabled', 'BOOLEAN DEFAULT true'),
        ('last_sync_at', 'TIMESTAMP'),
        ('last_sync_status', 'VARCHAR(50)'),
        ('last_sync_error', 'TEXT'),
        ('historical_sync_status', "VARCHAR(50) DEFAULT 'pending'"),
        ('historical_sync_completed_at', 'TIMESTAMP'),
        ('consecutive_failures', 'INTEGER DEFAULT 0'),
    ]

    for col_name, col_type in meta_columns:
        if col_name not in existing_meta_cols:
            conn.execute(text(
                f'ALTER TABLE organization_meta_ads_accounts '
                f'ADD COLUMN {col_name} {col_type}'
            ))


def downgrade() -> None:
    # Remove sync tracking columns from org account tables
    columns_to_drop = [
        'sync_enabled', 'last_sync_at', 'last_sync_status', 'last_sync_error',
        'historical_sync_status', 'historical_sync_completed_at', 'consecutive_failures',
    ]

    for col in columns_to_drop:
        op.drop_column('organization_google_ads_accounts', col)
        op.drop_column('organization_meta_ads_accounts', col)

    op.drop_index('ix_sync_jobs_org_platform', table_name='data_sync_jobs')
    op.drop_index('ix_sync_jobs_platform_status', table_name='data_sync_jobs')
    op.drop_index('ix_sync_jobs_org_status', table_name='data_sync_jobs')
    op.drop_table('data_sync_jobs')
