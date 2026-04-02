"""Add organization_stage_mappings table and sf_mapping_completed_at column

Maps Salesforce picklist values to standardized pipeline stages per org.
Adds sf_mapping_completed_at to organizations to track mapping completion.

Revision ID: 101_add_stage_mappings_and_sf_completed
Revises: 100_add_good_call_chunks
Create Date: 2026-03-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '101_add_stage_mappings_and_sf_completed'
down_revision = '100_add_good_call_chunks'
branch_labels = None
depends_on = None


def _table_exists(conn, table_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = :t AND table_schema = 'public'"
    ), {"t": table_name})
    return result.fetchone() is not None


def _column_exists(conn, table_name, column_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :t AND column_name = :c AND table_schema = 'public'"
    ), {"t": table_name, "c": column_name})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    # -----------------------------------------------------------------
    # 1. organization_stage_mappings
    # -----------------------------------------------------------------
    if not _table_exists(conn, 'organization_stage_mappings'):
        op.create_table(
            'organization_stage_mappings',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False),
            sa.Column('source_field_id', sa.Integer(), nullable=False),

            # The raw Salesforce picklist value
            sa.Column('source_value', sa.String(255), nullable=False),

            # Our standardized stage
            sa.Column('standard_stage', sa.String(100), nullable=False),

            # Display
            sa.Column('display_order', sa.Integer(), server_default='0'),
            sa.Column('is_active', sa.Boolean(), server_default='true'),

            # Timestamps
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),

            # Constraints
            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['source_field_id'], ['organization_salesforce_fields.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('organization_id', 'source_field_id', 'source_value', name='uq_org_stage_mapping'),
        )

        op.create_index('ix_organization_stage_mappings_id', 'organization_stage_mappings', ['id'])
        op.create_index('ix_org_stage_mappings_stage', 'organization_stage_mappings',
                        ['organization_id', 'standard_stage'])
        op.create_index('ix_org_stage_mappings_field', 'organization_stage_mappings', ['source_field_id'])

        # RLS
        conn.execute(sa.text('ALTER TABLE organization_stage_mappings ENABLE ROW LEVEL SECURITY'))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN "
            "CREATE ROLE app_user; END IF; END $$"
        ))
        conn.execute(sa.text(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON organization_stage_mappings TO app_user'
        ))
        conn.execute(sa.text(
            "CREATE POLICY organization_stage_mappings_org_isolation ON organization_stage_mappings "
            "FOR ALL TO app_user "
            "USING (organization_id = current_setting('app.organization_id', true))"
        ))

    # -----------------------------------------------------------------
    # 2. sf_mapping_completed_at on organizations
    # -----------------------------------------------------------------
    if not _column_exists(conn, 'organizations', 'sf_mapping_completed_at'):
        op.add_column('organizations', sa.Column(
            'sf_mapping_completed_at', sa.DateTime(timezone=True), nullable=True
        ))


def downgrade() -> None:
    conn = op.get_bind()

    if _column_exists(conn, 'organizations', 'sf_mapping_completed_at'):
        op.drop_column('organizations', 'sf_mapping_completed_at')

    if _table_exists(conn, 'organization_stage_mappings'):
        conn.execute(sa.text(
            'DROP POLICY IF EXISTS organization_stage_mappings_org_isolation '
            'ON organization_stage_mappings'
        ))
        conn.execute(sa.text('ALTER TABLE organization_stage_mappings DISABLE ROW LEVEL SECURITY'))
        op.drop_table('organization_stage_mappings')
