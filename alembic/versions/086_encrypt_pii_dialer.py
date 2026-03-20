"""Encrypt PII/PHI columns on power_dialer_leads table (HIPAA compliance).

Adds HMAC-SHA256 hash columns for searchable phone/email fields, widens
encrypted PII columns to TEXT, converts Date columns to TEXT.

Revision ID: 086_encrypt_pii_dialer
Revises: 085_encrypt_pii_ben_tables
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = '086_encrypt_pii_dialer'
down_revision = '085_encrypt_pii_ben_tables'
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

    # =========================================================================
    # power_dialer_leads — hash columns
    # =========================================================================
    for col in ['phone_number_hash', 'phone_raw_hash', 'contact_email_hash']:
        if not _column_exists(conn, 'power_dialer_leads', col):
            op.add_column('power_dialer_leads', sa.Column(col, sa.String(64), nullable=True))

    # =========================================================================
    # Widen PII string columns to TEXT
    # =========================================================================
    pii_string_cols = [
        'full_name', 'phone_number', 'phone_raw',
        'contact_name', 'contact_phone', 'contact_email', 'contact_address',
        'contact_city', 'contact_zip',
        'patient_name',
        'ec1_name', 'ec1_phone', 'ec1_email',
        'ec2_name', 'ec2_phone', 'ec2_email',
        'policy_number', 'group_id', 'primary_subscriber',
    ]
    for col in pii_string_cols:
        if _column_exists(conn, 'power_dialer_leads', col):
            op.alter_column('power_dialer_leads', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    # =========================================================================
    # Convert Date columns to TEXT (encrypted ISO date)
    # =========================================================================
    for col in ['patient_dob', 'subscriber_dob']:
        if _column_exists(conn, 'power_dialer_leads', col):
            op.alter_column('power_dialer_leads', col, type_=sa.Text(),
                            existing_type=sa.Date(), existing_nullable=True,
                            postgresql_using=f'{col}::TEXT')

    # =========================================================================
    # Drop old plaintext composite index on phone_number, create hash indexes
    # =========================================================================
    if _index_exists(conn, 'ix_power_dialer_lead_phone_facility'):
        op.drop_index('ix_power_dialer_lead_phone_facility', table_name='power_dialer_leads')

    for idx, col in [
        ('ix_pdl_phone_number_hash', 'phone_number_hash'),
        ('ix_pdl_phone_raw_hash', 'phone_raw_hash'),
        ('ix_pdl_contact_email_hash', 'contact_email_hash'),
    ]:
        if not _index_exists(conn, idx):
            op.create_index(idx, 'power_dialer_leads', [col])

    # Re-create phone+facility composite index using hash column
    if not _index_exists(conn, 'ix_pdl_phone_hash_facility'):
        op.create_index('ix_pdl_phone_hash_facility', 'power_dialer_leads',
                        ['phone_number_hash', 'facility_name'])


def downgrade():
    conn = op.get_bind()

    # Drop hash indexes
    for idx in ['ix_pdl_phone_hash_facility', 'ix_pdl_phone_number_hash',
                'ix_pdl_phone_raw_hash', 'ix_pdl_contact_email_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='power_dialer_leads')

    # Restore original composite index
    if not _index_exists(conn, 'ix_power_dialer_lead_phone_facility'):
        op.create_index('ix_power_dialer_lead_phone_facility', 'power_dialer_leads',
                        ['phone_number', 'facility_name'])

    # Revert Date columns
    for col in ['patient_dob', 'subscriber_dob']:
        if _column_exists(conn, 'power_dialer_leads', col):
            op.alter_column('power_dialer_leads', col, type_=sa.Date(),
                            existing_type=sa.Text(), existing_nullable=True,
                            postgresql_using=f'{col}::DATE')

    # Revert PII columns to String
    pii_string_cols = [
        'full_name', 'phone_number', 'phone_raw',
        'contact_name', 'contact_phone', 'contact_email', 'contact_address',
        'contact_city', 'contact_zip',
        'patient_name',
        'ec1_name', 'ec1_phone', 'ec1_email',
        'ec2_name', 'ec2_phone', 'ec2_email',
        'policy_number', 'group_id', 'primary_subscriber',
    ]
    for col in pii_string_cols:
        if _column_exists(conn, 'power_dialer_leads', col):
            op.alter_column('power_dialer_leads', col, type_=sa.String(500),
                            existing_type=sa.Text(), existing_nullable=True)

    # Drop hash columns
    for col in ['phone_number_hash', 'phone_raw_hash', 'contact_email_hash']:
        if _column_exists(conn, 'power_dialer_leads', col):
            op.drop_column('power_dialer_leads', col)
