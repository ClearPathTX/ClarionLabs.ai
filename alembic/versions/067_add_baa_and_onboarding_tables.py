"""Add BAA acceptances table and add_ons column to organizations

Creates the baa_acceptances table for HIPAA BAA tracking and adds
the add_ons JSONB column to the organizations table for module-level
feature gating (B.E.N., Media Generator).

Revision ID: 067_add_baa_and_onboarding_tables
Revises: 066_fix_crm_enhancement_unique_constraint
Create Date: 2026-03-03
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '067_add_baa_and_onboarding_tables'
down_revision = '066_fix_crm_enhancement_unique_constraint'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    # Get existing tables
    existing_tables = set(
        row[0] for row in conn.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).fetchall()
    )

    # Get existing columns on organizations
    org_columns = set(
        row[0] for row in conn.execute(
            sa.text("SELECT column_name FROM information_schema.columns WHERE table_name = 'organizations'")
        ).fetchall()
    )

    # --- 1. Add add_ons JSONB column to organizations ---
    if 'add_ons' not in org_columns:
        op.add_column('organizations', sa.Column('add_ons', JSONB, server_default='{}', nullable=True))

    # --- 2. Create baa_acceptances table ---
    if 'baa_acceptances' not in existing_tables:
        op.create_table(
            'baa_acceptances',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                       nullable=False, index=True),
            sa.Column('accepted_by_user_id', sa.Integer(),
                       sa.ForeignKey('users.id'),
                       nullable=False),
            sa.Column('baa_version', sa.String(20), nullable=False),
            sa.Column('accepted_at', sa.DateTime(), nullable=False,
                       server_default=sa.func.now()),
            sa.Column('ip_address', sa.String(45), nullable=True),
            sa.Column('user_agent', sa.String(500), nullable=True),
        )

        # Index for looking up BAA by org + version
        op.create_index('ix_baa_org_version', 'baa_acceptances',
                        ['organization_id', 'baa_version'])

        # Enable RLS
        conn.execute(sa.text("ALTER TABLE baa_acceptances ENABLE ROW LEVEL SECURITY"))
        conn.execute(sa.text("""
            DO $$ BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies
                    WHERE tablename = 'baa_acceptances'
                    AND policyname = 'baa_acceptances_org_isolation'
                ) THEN
                    CREATE POLICY baa_acceptances_org_isolation ON baa_acceptances
                        USING (organization_id = current_setting('app.current_org_id'));
                END IF;
            END $$;
        """))


def downgrade():
    op.drop_table('baa_acceptances')
    op.drop_column('organizations', 'add_ons')
