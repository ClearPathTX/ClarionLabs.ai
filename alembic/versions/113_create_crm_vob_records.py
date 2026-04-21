"""Create crm_vob_records child table — per-lead VOB workflow records (Salesforce-parity VOBs related list).

Revision ID: 113_crm_vob_records
Revises: 112_merge_prospector_folders
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '113_crm_vob_records'
down_revision = '112_merge_prospector_folders'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_vob_records' in existing_tables:
        return

    op.create_table(
        'crm_vob_records',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('organization_id', sa.String(length=36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('pulled_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('pulled_at', sa.DateTime, nullable=True),
        sa.Column('insurance_provider', sa.String(length=255), nullable=True),
        sa.Column('member_id', sa.String(length=100), nullable=True),
        sa.Column('plan_type', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=50), default='working', nullable=False),
        # status values: working, complete, denied, pending_approval, expired
        sa.Column('priority', sa.String(length=20), nullable=True),
        sa.Column('deductible', sa.Numeric(12, 2), nullable=True),
        sa.Column('deductible_met', sa.Numeric(12, 2), nullable=True),
        sa.Column('out_of_pocket_max', sa.Numeric(12, 2), nullable=True),
        sa.Column('oop_met', sa.Numeric(12, 2), nullable=True),
        sa.Column('coinsurance_percent', sa.Integer, nullable=True),
        sa.Column('copay', sa.Numeric(12, 2), nullable=True),
        sa.Column('approved_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', sa.DateTime, nullable=True),
        sa.Column('denial_reason', sa.Text, nullable=True),
        sa.Column('approval_notes', sa.Text, nullable=True),
        sa.Column('notes', sa.Text, nullable=True),
        sa.Column('submit_to_google', sa.Boolean, default=False, nullable=False),
        sa.Column('facility_name', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime, default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
    )

    op.create_index('ix_crm_vob_records_org_lead', 'crm_vob_records', ['organization_id', 'lead_id'])
    op.create_index('ix_crm_vob_records_status', 'crm_vob_records', ['status'])
    op.create_index('ix_crm_vob_records_lead_created', 'crm_vob_records', ['lead_id', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_crm_vob_records_lead_created', table_name='crm_vob_records')
    op.drop_index('ix_crm_vob_records_status', table_name='crm_vob_records')
    op.drop_index('ix_crm_vob_records_org_lead', table_name='crm_vob_records')
    op.drop_table('crm_vob_records')
