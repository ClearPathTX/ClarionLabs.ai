"""Create crm_list_views table for Salesforce-parity saved list views.

Each user can save named filter+column combinations ("Recently Viewed",
"My Leads", "LTFU Potential") that persist across sessions. Shared views
(is_shared=True) are visible to all org members.

Revision ID: 116_crm_list_views
Revises: 115_lead_qualifying
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB


revision = '116_crm_list_views'
down_revision = '115_lead_qualifying'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    json_type = JSONB if conn.dialect.name == 'postgresql' else sa.JSON

    if 'crm_list_views' not in existing_tables:
        op.create_table(
            'crm_list_views',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('filter_json', json_type, nullable=False, server_default='{}'),
            sa.Column('column_config', json_type, nullable=True),
            sa.Column('sort_by', sa.String(50), nullable=True),
            sa.Column('sort_order', sa.String(10), nullable=True),
            sa.Column('is_default', sa.Boolean, default=False, server_default='false'),
            sa.Column('is_shared', sa.Boolean, default=False, server_default='false'),
            sa.Column('created_at', sa.DateTime, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('updated_at', sa.DateTime, server_default=sa.text('CURRENT_TIMESTAMP')),
        )
        op.create_index(
            'ix_crm_list_views_user',
            'crm_list_views',
            ['organization_id', 'user_id'],
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if 'crm_list_views' in inspector.get_table_names():
        op.drop_table('crm_list_views')
