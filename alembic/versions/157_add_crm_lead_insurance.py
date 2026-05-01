"""Add crm_lead_insurance table for per-lead insurance records.

Previously stubbed in crm_models.py — the import wizard crashes at batch
commit when any lead has insurance fields because this table was missing.

Revision ID: 157_add_crm_lead_insurance
Revises: 156_add_crm_import_jobs
"""

from alembic import op
import sqlalchemy as sa

revision = '157_add_crm_lead_insurance'
down_revision = '156_add_crm_import_jobs'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_lead_insurance' not in existing_tables:
        op.create_table(
            'crm_lead_insurance',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False, index=True),
            sa.Column('lead_id', sa.Integer(), nullable=False, index=True),
            sa.Column('rank', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('insurance_provider', sa.String(255), nullable=True),
            sa.Column('policy_number', sa.String(100), nullable=True),
            sa.Column('group_number', sa.String(100), nullable=True),
            sa.Column('subscriber_name', sa.String(255), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_crm_lead_insurance_org_lead', 'crm_lead_insurance', ['organization_id', 'lead_id'])


def downgrade():
    op.drop_table('crm_lead_insurance')
