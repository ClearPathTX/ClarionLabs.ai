"""Encrypt user_email on google_ads_change_events table (HIPAA compliance).

Adds user_email_hash column for search, widens user_email to TEXT,
drops plaintext email index.

Revision ID: 089_encrypt_change_event_user_email
Revises: 088_encrypt_pii_cpts_tables
Create Date: 2026-03-18
"""

from alembic import op
import sqlalchemy as sa

revision = '089_encrypt_change_event_user_email'
down_revision = '088_encrypt_pii_cpts_tables'
branch_labels = None
depends_on = None


def _column_exists(connection, table, column):
    result = connection.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = :column"
    ), {"table": table, "column": column})
    return result.fetchone() is not None


def _index_exists(connection, index_name):
    result = connection.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :name"
    ), {"name": index_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # Add user_email_hash column
    if not _column_exists(conn, 'google_ads_change_events', 'user_email_hash'):
        op.add_column('google_ads_change_events',
                       sa.Column('user_email_hash', sa.String(64), nullable=True))

    # Create index on hash column
    if not _index_exists(conn, 'ix_gace_user_email_hash'):
        op.create_index('ix_gace_user_email_hash', 'google_ads_change_events', ['user_email_hash'])

    # Widen user_email to TEXT for encrypted values
    if _column_exists(conn, 'google_ads_change_events', 'user_email'):
        op.alter_column('google_ads_change_events', 'user_email',
                        type_=sa.Text(), existing_type=sa.String(255), existing_nullable=True)

    # Drop old plaintext email index
    if _index_exists(conn, 'ix_google_ads_change_events_user_email'):
        op.drop_index('ix_google_ads_change_events_user_email', table_name='google_ads_change_events')


def downgrade():
    conn = op.get_bind()

    # Restore original column type
    if _column_exists(conn, 'google_ads_change_events', 'user_email'):
        op.alter_column('google_ads_change_events', 'user_email',
                        type_=sa.String(255), existing_type=sa.Text(), existing_nullable=True)

    # Recreate plaintext index
    if not _index_exists(conn, 'ix_google_ads_change_events_user_email'):
        op.create_index('ix_google_ads_change_events_user_email',
                        'google_ads_change_events', ['user_email'])

    # Drop hash index and column
    if _index_exists(conn, 'ix_gace_user_email_hash'):
        op.drop_index('ix_gace_user_email_hash', table_name='google_ads_change_events')

    if _column_exists(conn, 'google_ads_change_events', 'user_email_hash'):
        op.drop_column('google_ads_change_events', 'user_email_hash')
