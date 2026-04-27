"""Create organization_user_groups + organization_user_group_members tables.

Adds org-scoped named user groups with a join table of memberships.
Admins/owners manage groups; any member can see the groups they belong to.

Revision ID: 135_add_organization_user_groups
Revises: 134_placement_primary_text
Create Date: 2026-04-21
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '135_add_organization_user_groups'
down_revision = '134_placement_primary_text'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'organization_user_groups' not in existing_tables:
        op.create_table(
            'organization_user_groups',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column('organization_id', sa.String(length=36),
                      sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                      nullable=False, index=True),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('description', sa.Text, nullable=True),
            sa.Column('created_by_user_id', sa.Integer,
                      sa.ForeignKey('users.id', ondelete='SET NULL'),
                      nullable=True, index=True),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint('organization_id', 'name', name='uq_org_user_group_name'),
        )
        op.create_index('ix_org_user_group_org', 'organization_user_groups', ['organization_id'])

        # RLS — defense-in-depth alongside app-level org filtering.
        # USING gates reads/updates of existing rows; WITH CHECK blocks
        # writes that would land a row in a different org's namespace.
        op.execute("ALTER TABLE organization_user_groups ENABLE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY org_isolation_organization_user_groups
            ON organization_user_groups
            FOR ALL
            USING (organization_id = current_setting('app.current_org_id', true))
            WITH CHECK (organization_id = current_setting('app.current_org_id', true))
        """)

    if 'organization_user_group_members' not in existing_tables:
        op.create_table(
            'organization_user_group_members',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column('organization_id', sa.String(length=36),
                      sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                      nullable=False, index=True),
            sa.Column('group_id', sa.String(length=36),
                      sa.ForeignKey('organization_user_groups.id', ondelete='CASCADE'),
                      nullable=False, index=True),
            sa.Column('user_id', sa.Integer,
                      sa.ForeignKey('users.id', ondelete='CASCADE'),
                      nullable=False, index=True),
            sa.Column('added_by_user_id', sa.Integer,
                      sa.ForeignKey('users.id', ondelete='SET NULL'),
                      nullable=True),
            sa.Column('added_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint('group_id', 'user_id', name='uq_user_group_member'),
        )
        op.create_index('ix_user_group_member_user', 'organization_user_group_members', ['user_id'])
        op.create_index('ix_user_group_member_org', 'organization_user_group_members', ['organization_id'])

        # RLS — defense-in-depth alongside app-level org filtering.
        op.execute("ALTER TABLE organization_user_group_members ENABLE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY org_isolation_organization_user_group_members
            ON organization_user_group_members
            FOR ALL
            USING (organization_id = current_setting('app.current_org_id', true))
            WITH CHECK (organization_id = current_setting('app.current_org_id', true))
        """)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'organization_user_group_members' in existing_tables:
        op.execute("DROP POLICY IF EXISTS org_isolation_organization_user_group_members ON organization_user_group_members")
        op.drop_index('ix_user_group_member_org', table_name='organization_user_group_members')
        op.drop_index('ix_user_group_member_user', table_name='organization_user_group_members')
        op.drop_table('organization_user_group_members')

    if 'organization_user_groups' in existing_tables:
        op.execute("DROP POLICY IF EXISTS org_isolation_organization_user_groups ON organization_user_groups")
        op.drop_index('ix_org_user_group_org', table_name='organization_user_groups')
        op.drop_table('organization_user_groups')
