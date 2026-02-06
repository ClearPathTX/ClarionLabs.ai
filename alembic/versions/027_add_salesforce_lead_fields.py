"""Add Salesforce fields to power_dialer_leads

Revision ID: 027_add_salesforce_lead_fields
Revises: 026_add_rep_ctm_queue_number
Create Date: 2026-02-04

Adds Salesforce integration fields to power_dialer_leads table:
- salesforce_lead_id: The 18-character Salesforce Lead ID
- salesforce_instance_url: The Salesforce instance URL (e.g., https://na1.salesforce.com)
- salesforce_last_synced_at: Timestamp of last successful sync to Salesforce
- salesforce_link_source: How the SF Lead ID was obtained (webhook, api, manual)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '027_add_salesforce_lead_fields'
down_revision = '022_add_stripe_billing_fields'  # Updated: skip 023-026 (not needed)
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]

    # Note: salesforce_lead_id and salesforce_last_sync_at already exist in production
    # Only add the missing columns

    if 'salesforce_instance_url' not in columns:
        op.add_column('power_dialer_leads', sa.Column('salesforce_instance_url', sa.String(255), nullable=True))

    if 'salesforce_link_source' not in columns:
        op.add_column('power_dialer_leads', sa.Column('salesforce_link_source', sa.String(20), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]

    # Only drop columns we added
    if 'salesforce_link_source' in columns:
        op.drop_column('power_dialer_leads', 'salesforce_link_source')

    if 'salesforce_instance_url' in columns:
        op.drop_column('power_dialer_leads', 'salesforce_instance_url')
