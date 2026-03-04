"""Add organization_invitations and organization_usage_metrics tables

Revision ID: 068_add_invitations_and_usage_tables
Revises: 067_add_baa_and_onboarding_tables
Create Date: 2026-03-03
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers
revision = '068_add_invitations_and_usage_tables'
down_revision = '067_add_baa_and_onboarding_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    # =========================================================================
    # organization_invitations
    # =========================================================================
    if 'organization_invitations' not in existing_tables:
        op.create_table(
            'organization_invitations',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                       nullable=False, index=True),
            sa.Column('invited_by_user_id', sa.Integer,
                       sa.ForeignKey('users.id'), nullable=False),
            sa.Column('email', sa.String(255), nullable=False),
            sa.Column('role', sa.String(50), nullable=False, server_default='member'),
            sa.Column('token', sa.String(64), nullable=False, unique=True, index=True),
            sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
            sa.Column('expires_at', sa.DateTime, nullable=False),
            sa.Column('accepted_at', sa.DateTime, nullable=True),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        )

        # Composite index for listing by org + status
        op.create_index(
            'ix_invitation_org_status',
            'organization_invitations',
            ['organization_id', 'status'],
        )

        # RLS
        op.execute("ALTER TABLE organization_invitations ENABLE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY org_isolation_organization_invitations
            ON organization_invitations
            FOR ALL
            USING (organization_id = current_setting('app.current_org_id', true))
        """)

    # =========================================================================
    # organization_usage_metrics
    # =========================================================================
    if 'organization_usage_metrics' not in existing_tables:
        op.create_table(
            'organization_usage_metrics',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                       nullable=False),
            sa.Column('metric_type', sa.String(50), nullable=False),
            sa.Column('period', sa.String(10), nullable=False),
            sa.Column('period_start', sa.Date, nullable=False),
            sa.Column('count', sa.Integer, nullable=False, server_default='0'),
            sa.Column('updated_at', sa.DateTime, server_default=sa.func.now()),
        )

        # Unique constraint for upsert
        op.create_unique_constraint(
            'uq_usage_metric_org_type_period',
            'organization_usage_metrics',
            ['organization_id', 'metric_type', 'period', 'period_start'],
        )

        # Composite index for queries
        op.create_index(
            'ix_usage_org_type_period',
            'organization_usage_metrics',
            ['organization_id', 'metric_type', 'period_start'],
        )

        # RLS
        op.execute("ALTER TABLE organization_usage_metrics ENABLE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY org_isolation_organization_usage_metrics
            ON organization_usage_metrics
            FOR ALL
            USING (organization_id = current_setting('app.current_org_id', true))
        """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS org_isolation_organization_usage_metrics ON organization_usage_metrics")
    op.drop_table('organization_usage_metrics')
    op.execute("DROP POLICY IF EXISTS org_isolation_organization_invitations ON organization_invitations")
    op.drop_table('organization_invitations')
