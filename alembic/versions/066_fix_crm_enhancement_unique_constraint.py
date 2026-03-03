"""Fix crm_enhancement unique constraint for multi-org

The current unique constraint is on lead_id alone, but the upsert logic
in create_crm_enhancement queries by (lead_id, organization_id). When two
orgs share the same Salesforce instance (same lead IDs), the second org's
inserts fail with UniqueViolation. This migration replaces the single-column
unique index with a composite unique constraint on (lead_id, organization_id).

Revision ID: 066_fix_crm_enhancement_unique_constraint
Revises: 065_add_sf_objects_sync_columns
Create Date: 2026-03-03
"""

from alembic import op


revision = '066_fix_crm_enhancement_unique_constraint'
down_revision = '065_add_sf_objects_sync_columns'
branch_labels = None
depends_on = None


def upgrade():
    # Drop the existing unique index on lead_id alone
    op.drop_index('ix_crm_enhancement_lead_id_unique', table_name='crm_enhancement', if_exists=True)
    op.execute('ALTER TABLE crm_enhancement DROP CONSTRAINT IF EXISTS ix_crm_enhancement_lead_id_unique')

    # Create composite unique constraint on (lead_id, organization_id)
    op.create_unique_constraint(
        'uq_crm_enhancement_lead_org',
        'crm_enhancement',
        ['lead_id', 'organization_id']
    )


def downgrade():
    op.drop_constraint('uq_crm_enhancement_lead_org', 'crm_enhancement', type_='unique')
    op.create_index('ix_crm_enhancement_lead_id_unique', 'crm_enhancement', ['lead_id'], unique=True)
