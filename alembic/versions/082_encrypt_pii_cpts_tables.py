"""Encrypt PII/PHI on CPTS-shared tables (HIPAA compliance).

Tables: crm_enhancement, call_level_data, organization_salesforce_leads,
organization_salesforce_contacts. These tables are shared with CPTS Backend.

IMPORTANT: CPTS Backend must be updated with PII encryption key + write-path
hashes BEFORE running the data migration script on these tables.

Revision ID: 082_encrypt_pii_cpts_tables
Revises: 081_encrypt_pii_users_prospects
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = '082_encrypt_pii_cpts_tables'
down_revision = '081_encrypt_pii_users_prospects'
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
    # crm_enhancement — hash columns + widen PII
    # =========================================================================
    for col in ['contact_phone_hash', 'contact_email_hash', 'contact_name_hash']:
        if not _column_exists(conn, 'crm_enhancement', col):
            op.add_column('crm_enhancement', sa.Column(col, sa.String(64), nullable=True))

    pii_cols_crm = ['name', 'phone', 'contact_name', 'contact_phone',
                    'contact_email', 'contact_address', 'contact_city', 'contact_zip']
    for col in pii_cols_crm:
        if _column_exists(conn, 'crm_enhancement', col):
            op.alter_column('crm_enhancement', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    for idx, col in [
        ('ix_crm_contact_phone_hash', 'contact_phone_hash'),
        ('ix_crm_contact_email_hash', 'contact_email_hash'),
    ]:
        if not _index_exists(conn, idx):
            op.create_index(idx, 'crm_enhancement', [col])

    # =========================================================================
    # call_level_data — widen PII columns
    # =========================================================================
    for col in ['caller_phone', 'city', 'zip_code', 'transcript']:
        if _column_exists(conn, 'call_level_data', col):
            op.alter_column('call_level_data', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    if not _column_exists(conn, 'call_level_data', 'caller_phone_hash'):
        op.add_column('call_level_data', sa.Column('caller_phone_hash', sa.String(64), nullable=True))

    # =========================================================================
    # organization_salesforce_leads — hash columns + widen PII
    # =========================================================================
    for col in ['email_hash', 'phone_hash', 'name_hash']:
        if not _column_exists(conn, 'organization_salesforce_leads', col):
            op.add_column('organization_salesforce_leads', sa.Column(col, sa.String(64), nullable=True))

    sf_lead_pii = ['first_name', 'last_name', 'name', 'email', 'phone',
                   'mobile_phone', 'fax', 'street', 'city', 'postal_code']
    for col in sf_lead_pii:
        if _column_exists(conn, 'organization_salesforce_leads', col):
            op.alter_column('organization_salesforce_leads', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    # =========================================================================
    # organization_salesforce_contacts — hash columns + widen PII
    # =========================================================================
    for col in ['email_hash', 'phone_hash', 'name_hash']:
        if not _column_exists(conn, 'organization_salesforce_contacts', col):
            op.add_column('organization_salesforce_contacts', sa.Column(col, sa.String(64), nullable=True))

    sf_contact_pii = ['first_name', 'last_name', 'name', 'email', 'phone',
                      'mobile_phone', 'home_phone', 'other_phone', 'fax',
                      'assistant_name', 'assistant_phone',
                      'mailing_street', 'mailing_city', 'mailing_postal_code',
                      'other_street', 'other_city', 'other_postal_code']
    for col in sf_contact_pii:
        if _column_exists(conn, 'organization_salesforce_contacts', col):
            op.alter_column('organization_salesforce_contacts', col, type_=sa.Text(),
                            existing_type=sa.String(), existing_nullable=True)

    # Convert birthdate from Date to TEXT
    if _column_exists(conn, 'organization_salesforce_contacts', 'birthdate'):
        op.alter_column('organization_salesforce_contacts', 'birthdate', type_=sa.Text(),
                        existing_type=sa.Date(), existing_nullable=True,
                        postgresql_using='birthdate::TEXT')


def downgrade():
    conn = op.get_bind()

    # organization_salesforce_contacts
    if _column_exists(conn, 'organization_salesforce_contacts', 'birthdate'):
        op.alter_column('organization_salesforce_contacts', 'birthdate', type_=sa.Date(),
                        existing_type=sa.Text(), existing_nullable=True,
                        postgresql_using='birthdate::DATE')

    sf_contact_pii = ['first_name', 'last_name', 'name', 'email', 'phone',
                      'mobile_phone', 'home_phone', 'other_phone', 'fax',
                      'assistant_name', 'assistant_phone',
                      'mailing_street', 'mailing_city', 'mailing_postal_code',
                      'other_street', 'other_city', 'other_postal_code']
    for col in sf_contact_pii:
        if _column_exists(conn, 'organization_salesforce_contacts', col):
            op.alter_column('organization_salesforce_contacts', col, type_=sa.String(255),
                            existing_type=sa.Text(), existing_nullable=True)

    for col in ['email_hash', 'phone_hash', 'name_hash']:
        if _column_exists(conn, 'organization_salesforce_contacts', col):
            op.drop_column('organization_salesforce_contacts', col)

    # organization_salesforce_leads
    sf_lead_pii = ['first_name', 'last_name', 'name', 'email', 'phone',
                   'mobile_phone', 'fax', 'street', 'city', 'postal_code']
    for col in sf_lead_pii:
        if _column_exists(conn, 'organization_salesforce_leads', col):
            op.alter_column('organization_salesforce_leads', col, type_=sa.String(255),
                            existing_type=sa.Text(), existing_nullable=True)

    for col in ['email_hash', 'phone_hash', 'name_hash']:
        if _column_exists(conn, 'organization_salesforce_leads', col):
            op.drop_column('organization_salesforce_leads', col)

    # call_level_data
    if _column_exists(conn, 'call_level_data', 'caller_phone_hash'):
        op.drop_column('call_level_data', 'caller_phone_hash')

    for col in ['caller_phone', 'city', 'zip_code', 'transcript']:
        if _column_exists(conn, 'call_level_data', col):
            op.alter_column('call_level_data', col, type_=sa.String(),
                            existing_type=sa.Text(), existing_nullable=True)

    # crm_enhancement
    for idx in ['ix_crm_contact_phone_hash', 'ix_crm_contact_email_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='crm_enhancement')

    pii_cols_crm = ['name', 'phone', 'contact_name', 'contact_phone',
                    'contact_email', 'contact_address', 'contact_city', 'contact_zip']
    for col in pii_cols_crm:
        if _column_exists(conn, 'crm_enhancement', col):
            op.alter_column('crm_enhancement', col, type_=sa.String(255),
                            existing_type=sa.Text(), existing_nullable=True)

    for col in ['contact_phone_hash', 'contact_email_hash', 'contact_name_hash']:
        if _column_exists(conn, 'crm_enhancement', col):
            op.drop_column('crm_enhancement', col)
