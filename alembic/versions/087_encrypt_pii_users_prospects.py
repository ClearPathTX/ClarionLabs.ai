"""Encrypt PII/PHI on users and prospects tables (HIPAA compliance).

Users: add email_hash (unique), widen PII columns to TEXT.
Prospects: add phone_hash/name_hash, widen PII columns to TEXT.

Revision ID: 087_encrypt_pii_users_prospects
Revises: 086_encrypt_pii_dialer
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = '087_encrypt_pii_users_prospects'
down_revision = '086_encrypt_pii_dialer'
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


def _constraint_exists(connection, constraint_name):
    result = connection.execute(sa.text(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE constraint_name = :name"
    ), {"name": constraint_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # =========================================================================
    # users — add email_hash, widen PII columns
    # =========================================================================

    if not _column_exists(conn, 'users', 'email_hash'):
        op.add_column('users', sa.Column('email_hash', sa.String(64), nullable=True))

    # Unique index on email_hash (replaces email unique for lookups after backfill)
    if not _index_exists(conn, 'ix_user_email_hash'):
        op.create_index('ix_user_email_hash', 'users', ['email_hash'], unique=True)

    # Widen PII columns to TEXT
    for col in ['email', 'full_name', 'first_name', 'last_name',
                'facility_name', 'facility_address', 'facility_phone', 'facility_tax_id']:
        if _column_exists(conn, 'users', col):
            op.alter_column('users', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    # Drop unique constraint on encrypted email column (Fernet is non-deterministic,
    # so unique on ciphertext is meaningless — uniqueness enforced via email_hash)
    try:
        op.drop_constraint('users_email_key', 'users', type_='unique')
    except Exception:
        pass  # Constraint may not exist or have different name
    if _index_exists(conn, 'ix_users_email'):
        op.drop_index('ix_users_email', table_name='users')

    # Drop old composite index that references email plaintext
    if _index_exists(conn, 'ix_user_email_active'):
        op.drop_index('ix_user_email_active', table_name='users')

    # Create replacement composite index with hash
    if not _index_exists(conn, 'ix_user_email_hash_active'):
        op.create_index('ix_user_email_hash_active', 'users', ['email_hash', 'is_active'])

    # =========================================================================
    # prospects — add hash columns, widen PII columns
    # =========================================================================

    for col in ['phone_hash', 'name_hash']:
        if not _column_exists(conn, 'prospects', col):
            op.add_column('prospects', sa.Column(col, sa.String(64), nullable=True))

    for col in ['name', 'formatted_address', 'phone']:
        if _column_exists(conn, 'prospects', col):
            op.alter_column('prospects', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    if not _index_exists(conn, 'ix_prospect_phone_hash'):
        op.create_index('ix_prospect_phone_hash', 'prospects', ['phone_hash'])
    if not _index_exists(conn, 'ix_prospect_name_hash'):
        op.create_index('ix_prospect_name_hash', 'prospects', ['name_hash'])


def downgrade():
    conn = op.get_bind()

    # =========================================================================
    # prospects — revert
    # =========================================================================
    for idx in ['ix_prospect_phone_hash', 'ix_prospect_name_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='prospects')

    for col in ['name', 'formatted_address', 'phone']:
        if _column_exists(conn, 'prospects', col):
            op.alter_column('prospects', col, type_=sa.String(1000),
                            existing_type=sa.Text(), existing_nullable=True)

    for col in ['phone_hash', 'name_hash']:
        if _column_exists(conn, 'prospects', col):
            op.drop_column('prospects', col)

    # =========================================================================
    # users — revert
    # =========================================================================
    if _index_exists(conn, 'ix_user_email_hash_active'):
        op.drop_index('ix_user_email_hash_active', table_name='users')

    if not _index_exists(conn, 'ix_user_email_active'):
        op.create_index('ix_user_email_active', 'users', ['email', 'is_active'])

    for col in ['email', 'full_name', 'first_name', 'last_name',
                'facility_name', 'facility_address', 'facility_phone', 'facility_tax_id']:
        if _column_exists(conn, 'users', col):
            op.alter_column('users', col, type_=sa.String(255),
                            existing_type=sa.Text(), existing_nullable=True)

    if _index_exists(conn, 'ix_user_email_hash'):
        op.drop_index('ix_user_email_hash', table_name='users')

    if _column_exists(conn, 'users', 'email_hash'):
        op.drop_column('users', 'email_hash')
