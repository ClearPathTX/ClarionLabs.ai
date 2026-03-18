"""Add organization_id to manual_actions table for multi-tenant isolation.

Existing rows default to the sentinel org. Adds FK, index, and RLS policy.

Revision ID: 080_add_manual_actions_organization_id
Revises: 079_add_ml_video_features
Create Date: 2026-03-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '080_add_manual_actions_organization_id'
down_revision = '079_add_ml_video_features'
branch_labels = None
depends_on = None

SENTINEL_ORG = '00000000-0000-4000-a000-000000000001'


def upgrade():
    conn = op.get_bind()

    # Check if column already exists (idempotent)
    result = conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'manual_actions' AND column_name = 'organization_id'"
    ))
    if result.fetchone():
        return

    # Add column with default
    op.add_column(
        'manual_actions',
        sa.Column('organization_id', sa.String(36), nullable=False, server_default=SENTINEL_ORG),
    )

    # Backfill existing rows
    conn.execute(text(
        f"UPDATE manual_actions SET organization_id = '{SENTINEL_ORG}' WHERE organization_id IS NULL"
    ))

    # Add FK constraint
    op.create_foreign_key(
        'fk_manual_actions_organization_id',
        'manual_actions',
        'organizations',
        ['organization_id'],
        ['id'],
    )

    # Add index
    op.create_index(
        'ix_manual_actions_organization_id',
        'manual_actions',
        ['organization_id'],
    )

    # Enable RLS
    op.execute(text("ALTER TABLE manual_actions ENABLE ROW LEVEL SECURITY"))
    op.execute(text(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'manual_actions' AND policyname = 'manual_actions_org_isolation') THEN "
        "EXECUTE 'CREATE POLICY manual_actions_org_isolation ON manual_actions "
        "USING (organization_id = current_setting(''app.current_organization_id'', true))'; "
        "END IF; "
        "END $$"
    ))


def downgrade():
    op.execute(text("DROP POLICY IF EXISTS manual_actions_org_isolation ON manual_actions"))
    op.execute(text("ALTER TABLE manual_actions DISABLE ROW LEVEL SECURITY"))
    op.drop_index('ix_manual_actions_organization_id', table_name='manual_actions')
    op.drop_constraint('fk_manual_actions_organization_id', 'manual_actions', type_='foreignkey')
    op.drop_column('manual_actions', 'organization_id')
