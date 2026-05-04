"""Add crm_opportunities table — first-class opportunity object separate from leads.

Revision ID: 158_add_crm_opportunities
Revises: 156_add_crm_import_jobs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '158_add_crm_opportunities'
down_revision = '156_add_crm_import_jobs'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_opportunities' not in existing_tables:
        op.create_table(
            'crm_opportunities',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),

            # Optional links
            sa.Column('lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='SET NULL'), nullable=True),
            sa.Column('contact_id', sa.String(36), sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'), nullable=True),
            sa.Column('account_id', sa.String(36), sa.ForeignKey('crm_accounts.id', ondelete='SET NULL'), nullable=True),

            # Core fields
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('stage_name', sa.String(100), nullable=True),
            sa.Column('amount', sa.Numeric(14, 2), nullable=True),
            sa.Column('probability', sa.Numeric(5, 2), nullable=True),
            sa.Column('expected_revenue', sa.Numeric(14, 2), nullable=True),
            sa.Column('close_date', sa.DateTime, nullable=True),
            sa.Column('is_closed', sa.Boolean, nullable=False, server_default='false'),
            sa.Column('is_won', sa.Boolean, nullable=False, server_default='false'),
            sa.Column('opportunity_type', sa.String(100), nullable=True),
            sa.Column('lead_source', sa.String(100), nullable=True),
            sa.Column('next_step', sa.String(255), nullable=True),
            sa.Column('description', sa.Text, nullable=True),

            # Denormalized contact info for quick list display
            sa.Column('contact_name', sa.String(255), nullable=True),
            sa.Column('contact_phone', sa.String(50), nullable=True),
            sa.Column('contact_email', sa.String(255), nullable=True),
            sa.Column('facility_name', sa.String(255), nullable=True),

            # Marketing attribution
            sa.Column('gclid', sa.String(255), nullable=True),
            sa.Column('utm_source', sa.String(255), nullable=True),
            sa.Column('utm_medium', sa.String(255), nullable=True),
            sa.Column('utm_campaign', sa.String(255), nullable=True),

            # Import / sync metadata
            sa.Column('salesforce_id', sa.String(18), nullable=True),
            sa.Column('source_crm', sa.String(50), nullable=True),

            # Extensible
            sa.Column('custom_fields', JSONB, nullable=True, server_default='{}'),

            # Ownership & audit
            sa.Column('owner_user_id', sa.Integer, nullable=True),
            sa.Column('created_by_user_id', sa.Integer, nullable=True),

            # Soft delete
            sa.Column('is_deleted', sa.Boolean, nullable=False, server_default='false'),
            sa.Column('deleted_at', sa.DateTime, nullable=True),
            sa.Column('deleted_by_user_id', sa.Integer, nullable=True),

            # Timestamps
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime, nullable=True),
        )

        # Unique constraint: one SF opportunity per org
        op.create_unique_constraint(
            'uq_crm_opp_org_sf_id', 'crm_opportunities', ['organization_id', 'salesforce_id']
        )

        # Indexes for common query patterns
        op.create_index('ix_crm_opportunities_org_id', 'crm_opportunities', ['organization_id'])
        op.create_index('ix_crm_opps_org_stage', 'crm_opportunities', ['organization_id', 'stage_name'])
        op.create_index('ix_crm_opps_org_won', 'crm_opportunities', ['organization_id', 'is_won'])
        op.create_index('ix_crm_opps_org_closed', 'crm_opportunities', ['organization_id', 'is_closed'])
        op.create_index('ix_crm_opps_org_created', 'crm_opportunities', ['organization_id', 'created_at'])
        op.create_index('ix_crm_opps_org_close_date', 'crm_opportunities', ['organization_id', 'close_date'])
        op.create_index('ix_crm_opps_salesforce_id', 'crm_opportunities', ['salesforce_id'])
        op.create_index('ix_crm_opps_is_deleted', 'crm_opportunities', ['is_deleted'])

        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON crm_opportunities TO app_user")


def downgrade():
    op.drop_index('ix_crm_opps_is_deleted', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_salesforce_id', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_org_close_date', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_org_created', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_org_closed', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_org_won', table_name='crm_opportunities')
    op.drop_index('ix_crm_opps_org_stage', table_name='crm_opportunities')
    op.drop_index('ix_crm_opportunities_org_id', table_name='crm_opportunities')
    op.drop_constraint('uq_crm_opp_org_sf_id', 'crm_opportunities', type_='unique')
    op.drop_table('crm_opportunities')
