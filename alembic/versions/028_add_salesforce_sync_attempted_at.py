"""Add salesforce_sync_attempted_at for retry logic

Revision ID: 028_add_salesforce_sync_attempted_at
Revises: 027_add_salesforce_lead_fields
Create Date: 2026-02-05

Adds salesforce_sync_attempted_at field to track when we first tried to sync
a lead to Salesforce. Used for retry logic - leads that weren't found in SF
on first attempt will be retried until this timestamp is older than 24 hours.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '028_add_salesforce_sync_attempted_at'
down_revision = '027_add_salesforce_lead_fields'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]

    if 'salesforce_sync_attempted_at' not in columns:
        op.add_column('power_dialer_leads', sa.Column(
            'salesforce_sync_attempted_at',
            sa.DateTime(timezone=True),
            nullable=True
        ))
        op.create_index(
            'ix_power_dialer_leads_sf_sync_attempted',
            'power_dialer_leads',
            ['salesforce_sync_attempted_at']
        )


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]

    if 'salesforce_sync_attempted_at' in columns:
        op.drop_index('ix_power_dialer_leads_sf_sync_attempted', table_name='power_dialer_leads')
        op.drop_column('power_dialer_leads', 'salesforce_sync_attempted_at')
