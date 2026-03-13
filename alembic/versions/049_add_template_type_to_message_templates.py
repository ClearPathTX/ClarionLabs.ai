"""Add template_type column to message_templates

Supports time-aware welcome message selection:
- business_hours: Mon-Fri 10a-6p ET
- after_hours_weekday: Sun-Thu nights
- friday_weekend: Fri 6p through Sunday
- salesforce_button: Manual rep trigger from Salesforce

Revision ID: 049_add_template_type
Revises: 047_merge_046_heads
Create Date: 2026-02-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '049_add_template_type'
down_revision = '047_merge_046_heads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'message_templates' in inspector.get_table_names():
        existing = {c['name'] for c in inspector.get_columns('message_templates')}
        if 'template_type' not in existing:
            op.add_column('message_templates', sa.Column('template_type', sa.String(50), nullable=True))

        existing_indexes = {idx['name'] for idx in inspector.get_indexes('message_templates')}
        if 'ix_message_template_type' not in existing_indexes:
            op.create_index('ix_message_template_type', 'message_templates', ['template_type'])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'message_templates' in inspector.get_table_names():
        existing = {c['name'] for c in inspector.get_columns('message_templates')}
        existing_indexes = {idx['name'] for idx in inspector.get_indexes('message_templates')}
        if 'ix_message_template_type' in existing_indexes:
            op.drop_index('ix_message_template_type', table_name='message_templates')
        if 'template_type' in existing:
            op.drop_column('message_templates', 'template_type')
