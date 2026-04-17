"""Decrypt user email and name fields — store as plaintext.

SaaS platform users are not patients; their emails/names are not PHI.
Removes PII encryption from User.email, full_name, first_name, last_name
and switches lookups from email_hash to direct email comparison.

NOTE: This migration is effectively one-way. The downgrade reverses column
type changes and index changes but does NOT re-encrypt data. Once emails
are stored as plaintext, re-encryption requires the PII_ENCRYPTION_KEY
and a separate data migration.

Revision ID: 105_decrypt_user_email_and_name_fields
Revises: 104_add_sso_fields
Create Date: 2026-03-27
"""

from alembic import op
import sqlalchemy as sa
from loguru import logger

revision = '105_decrypt_user_email_and_name_fields'
down_revision = '104_add_sso_fields'
branch_labels = None
depends_on = None

_decryption_failures = []


def _decrypt_pii(value, user_id=None, field_name=None):
    """Decrypt a Fernet-encrypted value, or return as-is if plaintext."""
    if not value or not isinstance(value, str):
        return value
    if not value.startswith("gAAAAA"):
        return value  # Already plaintext
    try:
        from app.core.pii_encryption import decrypt_pii
        return decrypt_pii(value)
    except Exception as e:
        _decryption_failures.append({"user_id": user_id, "field": field_name, "error": str(e)})
        logger.error(f"Decryption failed for user {user_id} field {field_name}: {e}")
        return value  # Return as-is — will be caught by post-loop validation


def upgrade() -> None:
    conn = op.get_bind()

    # Decrypt existing encrypted emails and names, normalize emails to lowercase
    rows = conn.execute(
        sa.text("SELECT id, email, full_name, first_name, last_name, email_hash FROM users")
    ).fetchall()

    for row in rows:
        user_id = row[0]
        email = _decrypt_pii(row[1], user_id=user_id, field_name="email")
        full_name = _decrypt_pii(row[2], user_id=user_id, field_name="full_name")
        first_name = _decrypt_pii(row[3], user_id=user_id, field_name="first_name")
        last_name = _decrypt_pii(row[4], user_id=user_id, field_name="last_name")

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

    # Log and validate decryption results
    if _decryption_failures:
        logger.error(f"Decryption failures during migration: {len(_decryption_failures)} fields failed")
        for failure in _decryption_failures[:10]:
            logger.error(f"  user_id={failure['user_id']} field={failure['field']} error={failure['error']}")
        raise RuntimeError(
            f"Migration aborted: {len(_decryption_failures)} field(s) failed to decrypt. "
            f"Check PII_ENCRYPTION_KEY is set correctly and matches the key used to encrypt."
        )

    # Belt-and-suspenders: abort if any of the four columns still hold ciphertext.
    for col in ("email", "full_name", "first_name", "last_name"):
        remaining_encrypted = conn.execute(
            sa.text(f"SELECT COUNT(*) FROM users WHERE {col} LIKE 'gAAAAA%'")
        ).scalar()
        if remaining_encrypted and remaining_encrypted > 0:
            raise RuntimeError(
                f"Migration cannot proceed: {remaining_encrypted} users still have encrypted '{col}'. "
                f"Check PII_ENCRYPTION_KEY is set correctly."
            )

    # Alter column types from TEXT (EncryptedString impl) to VARCHAR(255)
    op.alter_column('users', 'email', type_=sa.String(255), existing_nullable=False)
    op.alter_column('users', 'full_name', type_=sa.String(255), existing_nullable=True)
    op.alter_column('users', 'first_name', type_=sa.String(255), existing_nullable=True)
    op.alter_column('users', 'last_name', type_=sa.String(255), existing_nullable=True)

    # Resolve duplicate emails before creating unique index
    dupes = conn.execute(sa.text(
        "SELECT LOWER(email) as norm_email, COUNT(*) as cnt "
        "FROM users WHERE email IS NOT NULL "
        "GROUP BY LOWER(email) HAVING COUNT(*) > 1"
    )).fetchall()

    if dupes:
        logger.warning(f"Found {len(dupes)} duplicate email groups — deactivating older duplicates")
        for dupe_row in dupes:
            norm_email = dupe_row[0]
            # Keep the most recently active user, deactivate and rename the rest
            conn.execute(sa.text(
                "UPDATE users SET is_active = FALSE, "
                "email = email || '_dup_' || CAST(id AS TEXT) "
                "WHERE LOWER(email) = :email AND id NOT IN ("
                "  SELECT id FROM users WHERE LOWER(email) = :email "
                "  ORDER BY last_login DESC NULLS LAST, id DESC LIMIT 1"
                ")"
            ), {"email": norm_email})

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
    """WARNING: This does NOT re-encrypt data. Emails/names remain plaintext."""
    import warnings
    warnings.warn(
        "Migration 105 downgrade does NOT re-encrypt user data. "
        "Email/name fields will remain as plaintext in TEXT columns.",
        stacklevel=2,
    )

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
