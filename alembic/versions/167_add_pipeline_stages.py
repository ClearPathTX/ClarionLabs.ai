"""Add organization_pipeline_stages table for per-org custom funnel buckets

Each row defines one bucket (predefined or custom) used in a given org's
funnel reporting for either the Lead or Opportunity object. The 5
predefined stages are seeded lazily on first read/write per org+scope
(see app/services/sf_mapping_seed.py); no data migration is needed for
existing orgs.

Funnel topology is a tree expressed via parent_stage_key. Cumulative
counts in the synth report walk the subtree rooted at each stage.

Revision ID: 167_add_pipeline_stages
Revises: 166_adset_budget_columns
Create Date: 2026-05-05
"""

from alembic import op
import sqlalchemy as sa

revision = '167_add_pipeline_stages'
down_revision = '166_adset_budget_columns'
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

    if not _table_exists(conn, 'organization_pipeline_stages'):
        op.create_table(
            'organization_pipeline_stages',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False),

            # 'Lead' or 'Opportunity'
            sa.Column('object_scope', sa.String(50), nullable=False),

            # Stable machine slug
            sa.Column('stage_key', sa.String(100), nullable=False),

            # Display
            sa.Column('label', sa.String(255), nullable=False),
            sa.Column('color', sa.String(20), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),

            # Bucket type
            sa.Column('is_predefined', sa.Boolean(), nullable=False, server_default='false'),
            sa.Column('is_enabled', sa.Boolean(), nullable=False, server_default='true'),
            sa.Column('display_order', sa.Integer(), nullable=False, server_default='0'),

            # Funnel topology
            sa.Column('is_funnel_stage', sa.Boolean(), nullable=False, server_default='true'),
            sa.Column('parent_stage_key', sa.String(100), nullable=True),

            # Timestamps
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),

            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('organization_id', 'object_scope', 'stage_key', name='uq_org_pipeline_stage'),
        )

        op.create_index('ix_organization_pipeline_stages_id', 'organization_pipeline_stages', ['id'])
        op.create_index('ix_org_pipeline_stages_scope', 'organization_pipeline_stages',
                        ['organization_id', 'object_scope', 'is_enabled'])
        op.create_index('ix_org_pipeline_stages_parent', 'organization_pipeline_stages',
                        ['organization_id', 'object_scope', 'parent_stage_key'])

        # RLS — match the pattern used by organization_stage_mappings (migration 101)
        conn.execute(sa.text('ALTER TABLE organization_pipeline_stages ENABLE ROW LEVEL SECURITY'))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN "
            "CREATE ROLE app_user; END IF; END $$"
        ))
        conn.execute(sa.text(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON organization_pipeline_stages TO app_user'
        ))
        conn.execute(sa.text(
            "CREATE POLICY organization_pipeline_stages_org_isolation ON organization_pipeline_stages "
            "FOR ALL TO app_user "
            "USING (organization_id = current_setting('app.organization_id', true))"
        ))


def downgrade() -> None:
    conn = op.get_bind()

    if _table_exists(conn, 'organization_pipeline_stages'):
        conn.execute(sa.text(
            'DROP POLICY IF EXISTS organization_pipeline_stages_org_isolation '
            'ON organization_pipeline_stages'
        ))
        conn.execute(sa.text('ALTER TABLE organization_pipeline_stages DISABLE ROW LEVEL SECURITY'))
        op.drop_table('organization_pipeline_stages')
