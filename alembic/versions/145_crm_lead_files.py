"""Add crm_lead_files table for file attachments on CRM leads.

Revision ID: 145_crm_lead_files
Revises: 144_crm_salesforce_parity_fields
"""

from alembic import op
import sqlalchemy as sa

revision = '145_crm_lead_files'
down_revision = '144_crm_salesforce_parity_fields'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_lead_files' not in existing_tables:
        op.create_table(
            'crm_lead_files',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False),
            sa.Column('uploaded_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('file_name', sa.String(500), nullable=False),
            sa.Column('file_key', sa.String(1000), nullable=False),
            sa.Column('file_size', sa.Integer, nullable=True),
            sa.Column('content_type', sa.String(200), nullable=True),
            sa.Column('description', sa.Text, nullable=True),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
        )
        op.create_index('ix_crm_lead_files_org_lead', 'crm_lead_files', ['organization_id', 'lead_id'])


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if 'crm_lead_files' in inspector.get_table_names():
        op.drop_table('crm_lead_files')
