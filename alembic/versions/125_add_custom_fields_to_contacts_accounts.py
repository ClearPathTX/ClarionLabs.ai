"""Add custom_fields JSONB column to crm_contacts and crm_accounts.

Revision ID: 125_custom_fields_jsonb
Revises: 124_contact_id_tasks_notes
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '125_custom_fields_jsonb'
down_revision = '124_contact_id_tasks_notes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('crm_contacts', sa.Column('custom_fields', JSONB, server_default='{}', nullable=True))
    op.add_column('crm_accounts', sa.Column('custom_fields', JSONB, server_default='{}', nullable=True))


def downgrade() -> None:
    op.drop_column('crm_accounts', 'custom_fields')
    op.drop_column('crm_contacts', 'custom_fields')
