"""Add team messaging tables

Revision ID: 007_add_messaging_tables
Revises: 006_add_search_term_recommendations
Create Date: 2025-12-10 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '007_add_messaging_tables'
down_revision = '006_add_search_term_recommendations'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create messaging tables for direct messages, shared conversations, and chat rooms"""

    # =========================================================================
    # Table 1: direct_messages - 1:1 messaging between users
    # =========================================================================
    op.create_table(
        'direct_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('sender_id', sa.Integer(), nullable=False),
        sa.Column('recipient_id', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('read_at', sa.DateTime(), nullable=True),
        sa.Column('deleted_by_sender', sa.Boolean(), server_default='false'),
        sa.Column('deleted_by_recipient', sa.Boolean(), server_default='false'),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['sender_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['recipient_id'], ['users.id'], ondelete='CASCADE'),
    )

    # Indexes for direct_messages
    op.create_index('ix_direct_messages_id', 'direct_messages', ['id'])
    op.create_index('ix_direct_messages_sender_id', 'direct_messages', ['sender_id'])
    op.create_index('ix_direct_messages_recipient_id', 'direct_messages', ['recipient_id'])
    op.create_index('ix_dm_sender_recipient_created', 'direct_messages',
                    ['sender_id', 'recipient_id', 'created_at'])
    op.create_index('ix_dm_recipient_unread', 'direct_messages',
                    ['recipient_id', 'read_at'],
                    postgresql_where=sa.text('read_at IS NULL'))
    op.create_index('ix_dm_created_at', 'direct_messages', ['created_at'])

    # =========================================================================
    # Table 2: conversation_shares - Share AI conversations with other users
    # =========================================================================
    op.create_table(
        'conversation_shares',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('conversation_id', sa.Integer(), nullable=False),
        sa.Column('shared_by_user_id', sa.Integer(), nullable=False),
        sa.Column('shared_with_user_id', sa.Integer(), nullable=False),
        sa.Column('permission_level', sa.String(20), server_default='read'),  # 'read' or 'read_write'
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('read_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['shared_by_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['shared_with_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('conversation_id', 'shared_with_user_id', name='uq_share_conv_user'),
    )

    # Indexes for conversation_shares
    op.create_index('ix_conversation_shares_id', 'conversation_shares', ['id'])
    op.create_index('ix_conversation_shares_conversation_id', 'conversation_shares', ['conversation_id'])
    op.create_index('ix_conversation_shares_shared_by', 'conversation_shares', ['shared_by_user_id'])
    op.create_index('ix_conversation_shares_shared_with', 'conversation_shares', ['shared_with_user_id'])
    op.create_index('ix_share_recipient_created', 'conversation_shares',
                    ['shared_with_user_id', 'created_at'])
    op.create_index('ix_share_unread', 'conversation_shares',
                    ['shared_with_user_id', 'read_at'],
                    postgresql_where=sa.text('read_at IS NULL'))

    # =========================================================================
    # Table 3: chat_rooms - Group chat rooms
    # =========================================================================
    op.create_table(
        'chat_rooms',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('is_private', sa.Boolean(), server_default='true'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='SET NULL'),
    )

    # Indexes for chat_rooms
    op.create_index('ix_chat_rooms_id', 'chat_rooms', ['id'])
    op.create_index('ix_chat_rooms_created_by', 'chat_rooms', ['created_by_user_id'])
    op.create_index('ix_chat_rooms_updated_at', 'chat_rooms', ['updated_at'])

    # =========================================================================
    # Table 4: chat_room_members - Room membership
    # =========================================================================
    op.create_table(
        'chat_room_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('room_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(20), server_default='member'),  # 'admin' or 'member'
        sa.Column('joined_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('last_read_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['room_id'], ['chat_rooms.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('room_id', 'user_id', name='uq_room_member'),
    )

    # Indexes for chat_room_members
    op.create_index('ix_chat_room_members_id', 'chat_room_members', ['id'])
    op.create_index('ix_chat_room_members_room_id', 'chat_room_members', ['room_id'])
    op.create_index('ix_chat_room_members_user_id', 'chat_room_members', ['user_id'])

    # =========================================================================
    # Table 5: chat_room_messages - Messages in chat rooms
    # =========================================================================
    op.create_table(
        'chat_room_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('room_id', sa.Integer(), nullable=False),
        sa.Column('sender_id', sa.Integer(), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('edited_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), server_default='false'),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['room_id'], ['chat_rooms.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['sender_id'], ['users.id'], ondelete='SET NULL'),
    )

    # Indexes for chat_room_messages
    op.create_index('ix_chat_room_messages_id', 'chat_room_messages', ['id'])
    op.create_index('ix_chat_room_messages_room_id', 'chat_room_messages', ['room_id'])
    op.create_index('ix_chat_room_messages_sender_id', 'chat_room_messages', ['sender_id'])
    op.create_index('ix_room_msg_room_created', 'chat_room_messages', ['room_id', 'created_at'])
    op.create_index('ix_chat_room_messages_created_at', 'chat_room_messages', ['created_at'])


def downgrade() -> None:
    """Drop messaging tables"""

    # Drop chat_room_messages indexes and table
    op.drop_index('ix_chat_room_messages_created_at', 'chat_room_messages')
    op.drop_index('ix_room_msg_room_created', 'chat_room_messages')
    op.drop_index('ix_chat_room_messages_sender_id', 'chat_room_messages')
    op.drop_index('ix_chat_room_messages_room_id', 'chat_room_messages')
    op.drop_index('ix_chat_room_messages_id', 'chat_room_messages')
    op.drop_table('chat_room_messages')

    # Drop chat_room_members indexes and table
    op.drop_index('ix_chat_room_members_user_id', 'chat_room_members')
    op.drop_index('ix_chat_room_members_room_id', 'chat_room_members')
    op.drop_index('ix_chat_room_members_id', 'chat_room_members')
    op.drop_table('chat_room_members')

    # Drop chat_rooms indexes and table
    op.drop_index('ix_chat_rooms_updated_at', 'chat_rooms')
    op.drop_index('ix_chat_rooms_created_by', 'chat_rooms')
    op.drop_index('ix_chat_rooms_id', 'chat_rooms')
    op.drop_table('chat_rooms')

    # Drop conversation_shares indexes and table
    op.drop_index('ix_share_unread', 'conversation_shares')
    op.drop_index('ix_share_recipient_created', 'conversation_shares')
    op.drop_index('ix_conversation_shares_shared_with', 'conversation_shares')
    op.drop_index('ix_conversation_shares_shared_by', 'conversation_shares')
    op.drop_index('ix_conversation_shares_conversation_id', 'conversation_shares')
    op.drop_index('ix_conversation_shares_id', 'conversation_shares')
    op.drop_table('conversation_shares')

    # Drop direct_messages indexes and table
    op.drop_index('ix_dm_created_at', 'direct_messages')
    op.drop_index('ix_dm_recipient_unread', 'direct_messages')
    op.drop_index('ix_dm_sender_recipient_created', 'direct_messages')
    op.drop_index('ix_direct_messages_recipient_id', 'direct_messages')
    op.drop_index('ix_direct_messages_sender_id', 'direct_messages')
    op.drop_index('ix_direct_messages_id', 'direct_messages')
    op.drop_table('direct_messages')
