"""Decrypt user email and name fields — store as plaintext.

SaaS platform users are not patients; their emails/names are not PHI.
Removes PII encryption from User.email, full_name, first_name, last_name
and switches lookups from email_hash to direct email comparison.

Revision ID: 100_decrypt_user_email_and_name_fields
Revises: 099_merge_sso_and_deletion_heads
Create Date: 2026-03-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session

revision = '100_decrypt_user_email_and_name_fields'
down_revision = '099_merge_sso_and_deletion_heads'
branch_labels = None
depends_on = None


def _decrypt_pii(value):
    """Decrypt a Fernet-encrypted value, or return as-is if plaintext."""
    if not value or not isinstance(value, str):
        return value
    if not value.startswith("gAAAAA"):
        return value  # Already plaintext
    try:
        from app.core.pii_encryption import decrypt_pii
        return decrypt_pii(value)
    except Exception:
        return value  # Return as-is if decryption fails


def _compute_hash(value):
    """Compute email hash for existing users that have None."""
    if not value:
        return None
    try:
        from app.core.pii_encryption import compute_pii_hash
        return compute_pii_hash(value, "email")
    except Exception:
        return None


def upgrade() -> None:
    conn = op.get_bind()
    session = Session(bind=conn)

    # Decrypt existing encrypted emails and names, normalize emails to lowercase
    rows = conn.execute(
        sa.text("SELECT id, email, full_name, first_name, last_name, email_hash FROM users")
    ).fetchall()

    for row in rows:
        user_id = row[0]
        email = _decrypt_pii(row[1])
        full_name = _decrypt_pii(row[2])
        first_name = _decrypt_pii(row[3])
        last_name = _decrypt_pii(row[4])
        email_hash = row[5]

        # Normalize email to lowercase
        if email:
            email = email.strip().lower()

        conn.execute(
            sa.text(
                "UPDATE users SET email = :email, full_name = :full_name, "
                "first_name = :first_name, last_name = :last_name "
                "WHERE id = :id"
            ),
            {
                "email": email,
                "full_name": full_name,
                "first_name": first_name,
                "last_name": last_name,
                "id": user_id,
            },
        )

    # Alter column types from TEXT (EncryptedString impl) to VARCHAR(255)
    op.alter_column('users', 'email', type_=sa.String(255), existing_nullable=False)
    op.alter_column('users', 'full_name', type_=sa.String(255), existing_nullable=True)
    op.alter_column('users', 'first_name', type_=sa.String(255), existing_nullable=True)
    op.alter_column('users', 'last_name', type_=sa.String(255), existing_nullable=True)

    # Add unique index on email (replaces email_hash for uniqueness)
    op.create_index('ix_user_email_unique', 'users', ['email'], unique=True,
                     if_not_exists=True)

    # Drop the old email_hash compound index, add new email compound index
    op.drop_index('ix_user_email_hash_active', table_name='users', if_exists=True)
    op.create_index('ix_user_email_active', 'users', ['email', 'is_active'],
                     if_not_exists=True)

    # Remove unique constraint from email_hash (no longer the uniqueness enforcer)
    op.drop_index('ix_users_email_hash', table_name='users', if_exists=True)
    op.create_index('ix_users_email_hash', 'users', ['email_hash'], unique=False,
                     if_not_exists=True)


def downgrade() -> None:
    # Reverse column type changes (back to TEXT for EncryptedString)
    op.alter_column('users', 'email', type_=sa.Text(), existing_nullable=False)
    op.alter_column('users', 'full_name', type_=sa.Text(), existing_nullable=True)
    op.alter_column('users', 'first_name', type_=sa.Text(), existing_nullable=True)
    op.alter_column('users', 'last_name', type_=sa.Text(), existing_nullable=True)

    # Restore indexes
    op.drop_index('ix_user_email_unique', table_name='users', if_exists=True)
    op.drop_index('ix_user_email_active', table_name='users', if_exists=True)
    op.create_index('ix_user_email_hash_active', 'users', ['email_hash', 'is_active'],
                     if_not_exists=True)
