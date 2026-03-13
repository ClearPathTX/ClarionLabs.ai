"""Add organization_salesforce_objects and organization_salesforce_fields tables

Discovery/metadata tables for Salesforce multi-tenant schema introspection.
Objects table tracks which SF objects are available per org; fields table
tracks per-object field metadata and mapping configuration.

Revision ID: 065_add_sf_objects_sync_columns
Revises: 064_add_parser_accuracy_logs
Create Date: 2026-03-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '065_add_sf_objects_sync_columns'
down_revision = '064_add_parser_accuracy_logs'
branch_labels = None
depends_on = None


def _table_exists(conn, table_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = :t AND table_schema = 'public'"
    ), {"t": table_name})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    # -----------------------------------------------------------------
    # 1. organization_salesforce_objects (parent)
    # -----------------------------------------------------------------
    if not _table_exists(conn, 'organization_salesforce_objects'):
        op.create_table(
            'organization_salesforce_objects',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False),

            # Object identification
            sa.Column('object_api_name', sa.String(100), nullable=False),
            sa.Column('object_label', sa.String(255), nullable=True),
            sa.Column('object_label_plural', sa.String(255), nullable=True),

            # Object characteristics
            sa.Column('is_custom', sa.Boolean(), server_default='false'),
            sa.Column('is_queryable', sa.Boolean(), server_default='true'),
            sa.Column('is_searchable', sa.Boolean(), server_default='true'),
            sa.Column('is_createable', sa.Boolean(), server_default='false'),
            sa.Column('is_updateable', sa.Boolean(), server_default='false'),
            sa.Column('is_deletable', sa.Boolean(), server_default='false'),

            # Record stats
            sa.Column('record_count', sa.Integer(), nullable=True),
            sa.Column('record_count_updated_at', sa.DateTime(timezone=True), nullable=True),

            # Sync configuration
            sa.Column('sync_enabled', sa.Boolean(), server_default='false'),
            sa.Column('sync_priority', sa.Integer(), server_default='0'),
            sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('last_sync_record_count', sa.Integer(), nullable=True),
            sa.Column('last_sync_status', sa.String(50), nullable=True),

            # Historical backfill tracking
            sa.Column('historical_sync_status', sa.String(50), nullable=True),
            sa.Column('historical_sync_completed_at', sa.DateTime(timezone=True), nullable=True),

            # Metadata
            sa.Column('discovered_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),

            # Constraints
            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('organization_id', 'object_api_name', name='uq_user_sf_object'),
        )

        op.create_index('ix_organization_salesforce_objects_id', 'organization_salesforce_objects', ['id'])
        op.create_index('ix_user_sf_objects_user', 'organization_salesforce_objects', ['organization_id'])
        op.create_index('ix_user_sf_objects_sync', 'organization_salesforce_objects',
                        ['organization_id', 'sync_enabled'])

        # RLS
        conn.execute(sa.text('ALTER TABLE organization_salesforce_objects ENABLE ROW LEVEL SECURITY'))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN "
            "CREATE ROLE app_user; END IF; END $$"
        ))
        conn.execute(sa.text(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON organization_salesforce_objects TO app_user'
        ))
        conn.execute(sa.text(
            "CREATE POLICY organization_salesforce_objects_org_isolation ON organization_salesforce_objects "
            "FOR ALL TO app_user "
            "USING (organization_id = current_setting('app.organization_id', true))"
        ))

    # -----------------------------------------------------------------
    # 2. organization_salesforce_fields (child, FK to objects)
    # -----------------------------------------------------------------
    if not _table_exists(conn, 'organization_salesforce_fields'):
        op.create_table(
            'organization_salesforce_fields',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False),
            sa.Column('object_id', sa.Integer(), nullable=False),

            # Field identification
            sa.Column('field_api_name', sa.String(255), nullable=False),
            sa.Column('field_label', sa.String(255), nullable=True),

            # Field characteristics
            sa.Column('field_type', sa.String(50), nullable=True),
            sa.Column('field_length', sa.Integer(), nullable=True),
            sa.Column('is_custom', sa.Boolean(), server_default='false'),
            sa.Column('is_required', sa.Boolean(), server_default='false'),
            sa.Column('is_unique', sa.Boolean(), server_default='false'),
            sa.Column('is_filterable', sa.Boolean(), server_default='true'),
            sa.Column('is_sortable', sa.Boolean(), server_default='true'),

            # Reference field info
            sa.Column('reference_to', sa.String(255), nullable=True),

            # Picklist values
            sa.Column('picklist_values', JSONB(), nullable=True),

            # Field mapping
            sa.Column('mapped_to_standard', sa.String(100), nullable=True),
            sa.Column('is_auto_mapped', sa.Boolean(), server_default='false'),
            sa.Column('mapping_confidence', sa.Float(), nullable=True),

            # Sync configuration
            sa.Column('sync_enabled', sa.Boolean(), server_default='true'),
            sa.Column('include_in_query', sa.Boolean(), server_default='true'),

            # Metadata
            sa.Column('discovered_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),

            # Constraints
            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['object_id'], ['organization_salesforce_objects.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('organization_id', 'object_id', 'field_api_name', name='uq_user_sf_field'),
        )

        op.create_index('ix_organization_salesforce_fields_id', 'organization_salesforce_fields', ['id'])
        op.create_index('ix_user_sf_fields_object', 'organization_salesforce_fields', ['object_id'])
        op.create_index('ix_user_sf_fields_mapping', 'organization_salesforce_fields',
                        ['organization_id', 'mapped_to_standard'])

        # RLS
        conn.execute(sa.text('ALTER TABLE organization_salesforce_fields ENABLE ROW LEVEL SECURITY'))
        conn.execute(sa.text(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON organization_salesforce_fields TO app_user'
        ))
        conn.execute(sa.text(
            "CREATE POLICY organization_salesforce_fields_org_isolation ON organization_salesforce_fields "
            "FOR ALL TO app_user "
            "USING (organization_id = current_setting('app.organization_id', true))"
        ))


def downgrade() -> None:
    conn = op.get_bind()

    if _table_exists(conn, 'organization_salesforce_fields'):
        conn.execute(sa.text(
            'DROP POLICY IF EXISTS organization_salesforce_fields_org_isolation '
            'ON organization_salesforce_fields'
        ))
        conn.execute(sa.text('ALTER TABLE organization_salesforce_fields DISABLE ROW LEVEL SECURITY'))
        op.drop_table('organization_salesforce_fields')

    if _table_exists(conn, 'organization_salesforce_objects'):
        conn.execute(sa.text(
            'DROP POLICY IF EXISTS organization_salesforce_objects_org_isolation '
            'ON organization_salesforce_objects'
        ))
        conn.execute(sa.text('ALTER TABLE organization_salesforce_objects DISABLE ROW LEVEL SECURITY'))
        op.drop_table('organization_salesforce_objects')
