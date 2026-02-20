"""Add template_type column to message_templates

Supports time-aware welcome message selection:
- business_hours: Mon-Fri 10a-6p ET
- after_hours_weekday: Sun-Thu nights
- friday_weekend: Fri 6p through Sunday
- salesforce_button: Manual rep trigger from Salesforce

Revision ID: 049_add_template_type
Revises: 048_add_search_term_tracking
Create Date: 2026-02-18
"""
from alembic import op
import sqlalchemy as sa

revision = '049_add_template_type'
down_revision = '048_add_search_term_tracking'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('message_templates', sa.Column('template_type', sa.String(50), nullable=True))
    op.create_index('ix_message_template_type', 'message_templates', ['template_type'])


def downgrade() -> None:
    op.drop_index('ix_message_template_type', table_name='message_templates')
    op.drop_column('message_templates', 'template_type')
