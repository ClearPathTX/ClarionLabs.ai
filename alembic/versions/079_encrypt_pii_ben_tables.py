"""Encrypt PII/PHI columns on BEN tables (HIPAA compliance).

Adds HMAC-SHA256 hash columns for searchable fields, widens encrypted columns
to TEXT, converts Date columns to TEXT for encrypted date storage, and converts
JSONB payloads to TEXT for encrypted blob storage.

Revision ID: 079_encrypt_pii_ben_tables
Revises: 078_add_ml_model_versioning_ab_testing
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = '079_encrypt_pii_ben_tables'
down_revision = '078_add_ml_model_versioning_ab_testing'
branch_labels = None
depends_on = None


def _column_exists(connection, table, column):
    """Check if a column exists on a table (idempotent)."""
    result = connection.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = :column"
    ), {"table": table, "column": column})
    return result.fetchone() is not None


def _index_exists(connection, index_name):
    """Check if an index exists (idempotent)."""
    result = connection.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :name"
    ), {"name": index_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # =========================================================================
    # ben_patients — hash columns + widen PII + convert DOB to TEXT
    # =========================================================================

    # Add hash columns
    for col in ['first_name_hash', 'last_name_hash', 'dob_hash',
                'phone_hash', 'email_hash', 'ssn_last_four_hash']:
        if not _column_exists(conn, 'ben_patients', col):
            op.add_column('ben_patients', sa.Column(col, sa.String(64), nullable=True))

    # Widen PII columns to TEXT (idempotent — ALTER TYPE TEXT is safe on varchar)
    for col in ['first_name', 'last_name', 'phone', 'email', 'ssn_last_four',
                'address_line1', 'address_line2', 'city', 'state', 'zip_code']:
        op.alter_column('ben_patients', col, type_=sa.Text(),
                        existing_type=sa.String(), existing_nullable=True)

    # Convert date_of_birth from Date to TEXT (store encrypted ISO date)
    op.alter_column('ben_patients', 'date_of_birth', type_=sa.Text(),
                    existing_type=sa.Date(), existing_nullable=False,
                    postgresql_using='date_of_birth::TEXT')

    # Drop old plaintext indexes (safe — IF EXISTS via try/except)
    for idx in ['ix_ben_patient_name', 'ix_ben_patient_dob']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='ben_patients')

    # Create hash indexes
    for idx, col in [
        ('ix_ben_patient_first_name_hash', 'first_name_hash'),
        ('ix_ben_patient_last_name_hash', 'last_name_hash'),
        ('ix_ben_patient_phone_hash', 'phone_hash'),
        ('ix_ben_patient_email_hash', 'email_hash'),
    ]:
        if not _index_exists(conn, idx):
            op.create_index(idx, 'ben_patients', [col])

    # =========================================================================
    # ben_insurance_policies — hash columns + widen PII + convert DOB to TEXT
    # =========================================================================

    if not _column_exists(conn, 'ben_insurance_policies', 'member_id_hash'):
        op.add_column('ben_insurance_policies',
                      sa.Column('member_id_hash', sa.String(64), nullable=True))

    for col in ['member_id', 'group_number', 'subscriber_first_name', 'subscriber_last_name']:
        op.alter_column('ben_insurance_policies', col, type_=sa.Text(),
                        existing_type=sa.String(), existing_nullable=True)

    # Convert subscriber_dob from Date to TEXT
    op.alter_column('ben_insurance_policies', 'subscriber_dob', type_=sa.Text(),
                    existing_type=sa.Date(), existing_nullable=True,
                    postgresql_using='subscriber_dob::TEXT')

    if _index_exists(conn, 'ix_ben_policy_member'):
        op.drop_index('ix_ben_policy_member', table_name='ben_insurance_policies')

    if not _index_exists(conn, 'ix_ben_policy_member_hash'):
        op.create_index('ix_ben_policy_member_hash', 'ben_insurance_policies', ['member_id_hash'])

    # =========================================================================
    # ben_eligibility_checks — encrypt JSONB payloads + PII columns
    # =========================================================================

    # Convert JSONB payloads to TEXT (encrypted blob)
    op.alter_column('ben_eligibility_checks', 'request_payload', type_=sa.Text(),
                    existing_type=sa.dialects.postgresql.JSONB(), existing_nullable=True,
                    postgresql_using='request_payload::TEXT')
    op.alter_column('ben_eligibility_checks', 'response_payload', type_=sa.Text(),
                    existing_type=sa.dialects.postgresql.JSONB(), existing_nullable=True,
                    postgresql_using='response_payload::TEXT')

    # Widen PII string columns
    for col in ['subscriber_name', 'subscriber_member_id', 'subscriber_phone',
                'subscriber_email', 'dependent_name']:
        op.alter_column('ben_eligibility_checks', col, type_=sa.Text(),
                        existing_type=sa.String(), existing_nullable=True)

    # Convert Date columns to TEXT (encrypted ISO date)
    for col in ['subscriber_dob_from_response', 'dependent_dob_from_response']:
        op.alter_column('ben_eligibility_checks', col, type_=sa.Text(),
                        existing_type=sa.Date(), existing_nullable=True,
                        postgresql_using=f'{col}::TEXT')


def downgrade():
    conn = op.get_bind()

    # =========================================================================
    # ben_eligibility_checks — revert to original types
    # =========================================================================
    for col in ['subscriber_dob_from_response', 'dependent_dob_from_response']:
        op.alter_column('ben_eligibility_checks', col, type_=sa.Date(),
                        existing_type=sa.Text(), existing_nullable=True,
                        postgresql_using=f'{col}::DATE')

    for col in ['subscriber_name', 'subscriber_member_id', 'subscriber_phone',
                'subscriber_email', 'dependent_name']:
        op.alter_column('ben_eligibility_checks', col, type_=sa.String(255),
                        existing_type=sa.Text(), existing_nullable=True)

    op.alter_column('ben_eligibility_checks', 'response_payload',
                    type_=sa.dialects.postgresql.JSONB(), existing_type=sa.Text(),
                    existing_nullable=True, postgresql_using='response_payload::JSONB')
    op.alter_column('ben_eligibility_checks', 'request_payload',
                    type_=sa.dialects.postgresql.JSONB(), existing_type=sa.Text(),
                    existing_nullable=True, postgresql_using='request_payload::JSONB')

    # =========================================================================
    # ben_insurance_policies — revert
    # =========================================================================
    if _index_exists(conn, 'ix_ben_policy_member_hash'):
        op.drop_index('ix_ben_policy_member_hash', table_name='ben_insurance_policies')

    if not _index_exists(conn, 'ix_ben_policy_member'):
        op.create_index('ix_ben_policy_member', 'ben_insurance_policies', ['member_id'])

    op.alter_column('ben_insurance_policies', 'subscriber_dob', type_=sa.Date(),
                    existing_type=sa.Text(), existing_nullable=True,
                    postgresql_using='subscriber_dob::DATE')

    for col in ['member_id', 'group_number', 'subscriber_first_name', 'subscriber_last_name']:
        op.alter_column('ben_insurance_policies', col, type_=sa.String(100),
                        existing_type=sa.Text(), existing_nullable=True)

    if _column_exists(conn, 'ben_insurance_policies', 'member_id_hash'):
        op.drop_column('ben_insurance_policies', 'member_id_hash')

    # =========================================================================
    # ben_patients — revert
    # =========================================================================
    for idx in ['ix_ben_patient_first_name_hash', 'ix_ben_patient_last_name_hash',
                'ix_ben_patient_phone_hash', 'ix_ben_patient_email_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='ben_patients')

    if not _index_exists(conn, 'ix_ben_patient_name'):
        op.create_index('ix_ben_patient_name', 'ben_patients', ['last_name', 'first_name'])
    if not _index_exists(conn, 'ix_ben_patient_dob'):
        op.create_index('ix_ben_patient_dob', 'ben_patients', ['date_of_birth'])

    op.alter_column('ben_patients', 'date_of_birth', type_=sa.Date(),
                    existing_type=sa.Text(), existing_nullable=False,
                    postgresql_using='date_of_birth::DATE')

    for col in ['first_name', 'last_name', 'phone', 'email', 'ssn_last_four',
                'address_line1', 'address_line2', 'city', 'state', 'zip_code']:
        op.alter_column('ben_patients', col, type_=sa.String(255),
                        existing_type=sa.Text(), existing_nullable=True)

    for col in ['first_name_hash', 'last_name_hash', 'dob_hash',
                'phone_hash', 'email_hash', 'ssn_last_four_hash']:
        if _column_exists(conn, 'ben_patients', col):
            op.drop_column('ben_patients', col)
