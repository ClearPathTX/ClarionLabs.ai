"""Add crm_pre_screen_records table for structured clinical pre-screen forms.

Revision ID: 150_crm_pre_screen_records
Revises: 149_team_groups_and_lead_chat
"""

from alembic import op
import sqlalchemy as sa

revision = '150_crm_pre_screen_records'
down_revision = '149_team_groups_and_lead_chat'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_pre_screen_records' not in existing_tables:
        op.create_table(
            'crm_pre_screen_records',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False),
            sa.Column('submitted_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('assigned_clinical_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('status', sa.String(30), nullable=False, server_default='draft'),
            sa.Column('substance_history', sa.Text, nullable=True),
            sa.Column('mental_health_history', sa.Text, nullable=True),
            sa.Column('current_medications', sa.Text, nullable=True),
            sa.Column('medical_conditions', sa.Text, nullable=True),
            sa.Column('prior_treatment', sa.Text, nullable=True),
            sa.Column('suicide_risk_level', sa.String(30), nullable=True),
            sa.Column('clinical_notes', sa.Text, nullable=True),
            sa.Column('cleared_at', sa.DateTime, nullable=True),
            sa.Column('cleared_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime, nullable=True),
        )
        op.create_index('ix_crm_pre_screen_org_lead', 'crm_pre_screen_records', ['organization_id', 'lead_id'])
        op.create_index('ix_crm_pre_screen_status', 'crm_pre_screen_records', ['organization_id', 'status'])


def downgrade():
    op.drop_index('ix_crm_pre_screen_status', table_name='crm_pre_screen_records')
    op.drop_index('ix_crm_pre_screen_org_lead', table_name='crm_pre_screen_records')
    op.drop_table('crm_pre_screen_records')
