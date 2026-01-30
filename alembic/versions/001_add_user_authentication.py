"""Add user authentication tables

Revision ID: 001_add_user_auth
Revises:
Create Date: 2025-01-29

This migration adds:
1. users table for authentication
2. Updates conversations.user_id to be a foreign key to users.id
3. Makes user_id NOT NULL (after migration, ensure data exists)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '001_add_user_auth'
down_revision = '000_create_base_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Apply migration: Add User table and update Conversation foreign key
    """
    # Step 1: Create users table
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('hashed_password', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('is_superuser', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('created_at', sa.DateTime(), nullable=True, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), nullable=True, server_default=sa.text('now()')),
        sa.Column('last_login', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for users table
    op.create_index('ix_users_id', 'users', ['id'], unique=False)
    op.create_index('ix_users_email', 'users', ['email'], unique=True)
    op.create_index('ix_users_is_active', 'users', ['is_active'], unique=False)
    op.create_index('ix_users_created_at', 'users', ['created_at'], unique=False)
    op.create_index('ix_user_email_active', 'users', ['email', 'is_active'], unique=False)

    # Step 2: Check if conversations table exists
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if 'conversations' in tables:
        # Step 3: Create a default user for existing conversations (if any exist)
        # This ensures existing data won't break
        op.execute("""
            INSERT INTO users (email, hashed_password, full_name, is_active, is_superuser)
            VALUES ('admin@clearpath.com', '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5GyYPYOgx.W6a', 'System Admin', true, true)
            ON CONFLICT DO NOTHING;
        """)
        # Note: Password is 'admin123' - CHANGE THIS IN PRODUCTION!

        # Step 4: Update existing conversations to use the default user
        # Only update if user_id is NULL or not an integer
        op.execute("""
            UPDATE conversations
            SET user_id = (SELECT id FROM users WHERE email = 'admin@clearpath.com' LIMIT 1)::text
            WHERE user_id IS NULL OR user_id NOT SIMILAR TO '[0-9]+';
        """)

        # Step 5: Alter the user_id column type from String to Integer
        # First, convert string IDs to integers
        op.execute("""
            ALTER TABLE conversations
            ALTER COLUMN user_id TYPE INTEGER USING user_id::integer;
        """)

        # Step 6: Make user_id NOT NULL
        op.alter_column('conversations', 'user_id',
                       existing_type=sa.Integer(),
                       nullable=False)

        # Step 7: Add foreign key constraint
        op.create_foreign_key(
            'fk_conversations_user_id',
            'conversations', 'users',
            ['user_id'], ['id'],
            ondelete='CASCADE'
        )

        print("✅ Migration completed: User authentication tables added")
    else:
        print("⚠️  Conversations table doesn't exist yet - will be created by SQLAlchemy")


def downgrade() -> None:
    """
    Rollback migration: Remove User table and foreign key
    """
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if 'conversations' in tables:
        # Remove foreign key constraint
        op.drop_constraint('fk_conversations_user_id', 'conversations', type_='foreignkey')

        # Revert user_id to String type (nullable)
        op.alter_column('conversations', 'user_id',
                       existing_type=sa.Integer(),
                       type_=sa.String(100),
                       nullable=True)

    # Drop indexes
    op.drop_index('ix_user_email_active', table_name='users')
    op.drop_index('ix_users_created_at', table_name='users')
    op.drop_index('ix_users_is_active', table_name='users')
    op.drop_index('ix_users_email', table_name='users')
    op.drop_index('ix_users_id', table_name='users')

    # Drop users table
    op.drop_table('users')

    print("✅ Migration rolled back: User authentication tables removed")
