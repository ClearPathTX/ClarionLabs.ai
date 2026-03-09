"""Add match_method and attribution_channel to crm_enhancement,
composite index on call_level_data (organization_id, caller_phone).

Revision ID: 073_add_match_method_attribution_channel
Revises: 072_add_stage_status_to_sf_leads
Create Date: 2026-03-06
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = '073_add_match_method_attribution_channel'
down_revision = '072_add_stage_status_to_sf_leads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # -- crm_enhancement columns --
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('crm_enhancement')}

    if 'match_method' not in existing_cols:
        op.add_column('crm_enhancement', sa.Column('match_method', sa.String(50), nullable=True))
        op.create_index('ix_crm_enhancement_match_method', 'crm_enhancement', ['match_method'])

    if 'attribution_channel' not in existing_cols:
        op.add_column('crm_enhancement', sa.Column('attribution_channel', sa.String(50), nullable=True))
        op.create_index('ix_crm_enhancement_attribution_channel', 'crm_enhancement', ['attribution_channel'])

    # -- call_level_data composite index for phone matching --
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('call_level_data')}
    if 'ix_call_level_data_phone_org' not in existing_indexes:
        op.create_index('ix_call_level_data_phone_org', 'call_level_data', ['organization_id', 'caller_phone'])


def downgrade() -> None:
    op.drop_index('ix_call_level_data_phone_org', table_name='call_level_data')
    op.drop_index('ix_crm_enhancement_attribution_channel', table_name='crm_enhancement')
    op.drop_column('crm_enhancement', 'attribution_channel')
    op.drop_index('ix_crm_enhancement_match_method', table_name='crm_enhancement')
    op.drop_column('crm_enhancement', 'match_method')
