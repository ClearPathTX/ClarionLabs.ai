"""Add crm_workflow_rules table for workflow automation.

Revision ID: 146_crm_workflow_rules
Revises: 145_crm_lead_files
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '146_crm_workflow_rules'
down_revision = '145_crm_lead_files'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_workflow_rules' not in existing_tables:
        op.create_table(
            'crm_workflow_rules',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('created_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('description', sa.Text, nullable=True),
            sa.Column('is_active', sa.Boolean, default=True, nullable=False),
            sa.Column('trigger_field', sa.String(100), nullable=False),
            sa.Column('trigger_operator', sa.String(20), nullable=False, server_default='equals'),
            sa.Column('trigger_value', sa.String(500), nullable=True),
            sa.Column('action_type', sa.String(50), nullable=False),
            sa.Column('action_config', JSONB, nullable=False, server_default='{}'),
            sa.Column('execution_count', sa.Integer, default=0, nullable=False, server_default='0'),
            sa.Column('last_executed_at', sa.DateTime, nullable=True),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, nullable=True),
        )
        op.create_index('ix_crm_workflow_rules_org_active', 'crm_workflow_rules', ['organization_id', 'is_active'])


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if 'crm_workflow_rules' in inspector.get_table_names():
        op.drop_table('crm_workflow_rules')
