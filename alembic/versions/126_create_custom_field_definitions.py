"""Create custom_field_definitions table for metadata-driven custom fields.

Revision ID: 126_custom_field_defs
Revises: 125_custom_fields_jsonb
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '126_custom_field_defs'
down_revision = '125_custom_fields_jsonb'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'custom_field_definitions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('object_type', sa.String(30), nullable=False),  # lead, contact, account
        sa.Column('field_name', sa.String(100), nullable=False),
        sa.Column('field_type', sa.String(30), nullable=False),  # text, number, date, dropdown, multi_select, checkbox, currency
        sa.Column('field_label', sa.String(255), nullable=False),
        sa.Column('options', JSONB, nullable=True),  # for dropdown/multi_select choices
        sa.Column('section_name', sa.String(100), nullable=True, server_default='Custom Fields'),
        sa.Column('display_order', sa.Integer, nullable=False, server_default='0'),
        sa.Column('is_required', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, nullable=True, onupdate=sa.func.now()),
        sa.UniqueConstraint('organization_id', 'object_type', 'field_name', name='uq_custom_field_org_type_name'),
    )
    op.create_index('ix_custom_field_defs_org_type', 'custom_field_definitions', ['organization_id', 'object_type'])


def downgrade() -> None:
    op.drop_index('ix_custom_field_defs_org_type', 'custom_field_definitions')
    op.drop_table('custom_field_definitions')
