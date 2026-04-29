"""Add team groups, team group members, and lead chat room tables.

- crm_team_groups: Named groups for @mention routing (@Closers, @Clinical, etc.)
- crm_team_group_members: Group membership (user ↔ group)
- crm_lead_chat_rooms: Links a ChatRoom to a CRM lead for collaboration threads

Revision ID: 144_team_groups_and_lead_chat
Revises: 143_crm_ctm_sync_indexes
"""

from alembic import op
import sqlalchemy as sa

revision = '144_team_groups_and_lead_chat'
down_revision = '143_crm_ctm_sync_indexes'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # ── crm_team_groups ─────────────────────────────────────────────────
    if 'crm_team_groups' not in existing_tables:
        op.create_table(
            'crm_team_groups',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('name', sa.String(100), nullable=False),
            sa.Column('description', sa.Text, nullable=True),
            sa.Column('created_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('is_active', sa.Boolean, default=True, nullable=False, server_default='true'),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, nullable=True),
        )
        op.create_index('ix_crm_team_groups_org', 'crm_team_groups', ['organization_id'])
        op.create_unique_constraint('uq_team_group_org_name', 'crm_team_groups', ['organization_id', 'name'])

    # ── crm_team_group_members ──────────────────────────────────────────
    if 'crm_team_group_members' not in existing_tables:
        op.create_table(
            'crm_team_group_members',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('group_id', sa.Integer, sa.ForeignKey('crm_team_groups.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('added_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
        )
        op.create_index('ix_crm_team_group_members_group', 'crm_team_group_members', ['group_id'])
        op.create_index('ix_crm_team_group_members_user', 'crm_team_group_members', ['user_id'])
        op.create_unique_constraint('uq_team_group_member', 'crm_team_group_members', ['group_id', 'user_id'])

    # ── crm_lead_chat_rooms ─────────────────────────────────────────────
    if 'crm_lead_chat_rooms' not in existing_tables:
        op.create_table(
            'crm_lead_chat_rooms',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('room_id', sa.Integer, sa.ForeignKey('chat_rooms.id', ondelete='CASCADE'), nullable=False, unique=True),
            sa.Column('lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
        )
        op.create_index('ix_crm_lead_chat_rooms_lead', 'crm_lead_chat_rooms', ['lead_id'])
        op.create_index('ix_crm_lead_chat_rooms_org', 'crm_lead_chat_rooms', ['organization_id'])


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_lead_chat_rooms' in existing_tables:
        op.drop_table('crm_lead_chat_rooms')
    if 'crm_team_group_members' in existing_tables:
        op.drop_table('crm_team_group_members')
    if 'crm_team_groups' in existing_tables:
        op.drop_table('crm_team_groups')
