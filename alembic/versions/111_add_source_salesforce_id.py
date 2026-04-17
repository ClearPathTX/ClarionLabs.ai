"""Add source_salesforce_id to organization_salesforce_leads for cross-org transfer tracking

Revision ID: 111_add_source_sf_id
Revises: 110_add_lead_id_to_tasks
Create Date: 2026-04-13
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '111_add_source_sf_id'
down_revision = '110_add_lead_id_to_tasks'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_cols = [c['name'] for c in inspector.get_columns('organization_salesforce_leads')]

    if 'source_salesforce_id' not in existing_cols:
        op.add_column(
            'organization_salesforce_leads',
            sa.Column('source_salesforce_id', sa.String(18), nullable=True),
        )


def downgrade() -> None:
    op.drop_column('organization_salesforce_leads', 'source_salesforce_id')
