"""Add missing PII hash indexes on CPTS-shared tables.

Migration 088 added hash columns but was missing several indexes needed
for performant hash-based lookups. This migration adds the remaining
indexes and replaces old plaintext email indexes with hash-based ones.

Revision ID: 090_add_cpts_pii_hash_indexes
Revises: 089_encrypt_change_event_user_email
Create Date: 2026-03-18
"""

from alembic import op
import sqlalchemy as sa

revision = '090_add_cpts_pii_hash_indexes'
down_revision = '089_encrypt_change_event_user_email'
branch_labels = None
depends_on = None


def _index_exists(connection, index_name):
    result = connection.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :name"
    ), {"name": index_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # =========================================================================
    # crm_enhancement — add name hash index (phone + email already in 088)
    # =========================================================================
    if not _index_exists(conn, 'ix_crm_enhancement_contact_name_hash'):
        op.create_index('ix_crm_enhancement_contact_name_hash', 'crm_enhancement',
                        ['contact_name_hash'])

    # =========================================================================
    # call_level_data — add caller phone hash index
    # =========================================================================
    if not _index_exists(conn, 'ix_call_level_data_caller_phone_hash'):
        op.create_index('ix_call_level_data_caller_phone_hash', 'call_level_data',
                        ['caller_phone_hash'])

    # =========================================================================
    # organization_salesforce_leads — replace plaintext email index with hash
    # =========================================================================
    if _index_exists(conn, 'ix_user_sf_leads_email'):
        op.drop_index('ix_user_sf_leads_email', table_name='organization_salesforce_leads')

    if not _index_exists(conn, 'ix_user_sf_leads_email_hash'):
        op.create_index('ix_user_sf_leads_email_hash', 'organization_salesforce_leads',
                        ['organization_id', 'email_hash'])

    if not _index_exists(conn, 'ix_user_sf_leads_phone_hash'):
        op.create_index('ix_user_sf_leads_phone_hash', 'organization_salesforce_leads',
                        ['phone_hash'])

    if not _index_exists(conn, 'ix_user_sf_leads_name_hash'):
        op.create_index('ix_user_sf_leads_name_hash', 'organization_salesforce_leads',
                        ['name_hash'])

    # =========================================================================
    # organization_salesforce_contacts — replace plaintext email index with hash
    # =========================================================================
    if _index_exists(conn, 'ix_user_sf_contacts_email'):
        op.drop_index('ix_user_sf_contacts_email', table_name='organization_salesforce_contacts')

    if not _index_exists(conn, 'ix_user_sf_contacts_email_hash'):
        op.create_index('ix_user_sf_contacts_email_hash', 'organization_salesforce_contacts',
                        ['organization_id', 'email_hash'])

    if not _index_exists(conn, 'ix_user_sf_contacts_phone_hash'):
        op.create_index('ix_user_sf_contacts_phone_hash', 'organization_salesforce_contacts',
                        ['phone_hash'])

    if not _index_exists(conn, 'ix_user_sf_contacts_name_hash'):
        op.create_index('ix_user_sf_contacts_name_hash', 'organization_salesforce_contacts',
                        ['name_hash'])


def downgrade():
    conn = op.get_bind()

    # organization_salesforce_contacts — drop hash indexes, restore plaintext
    for idx in ['ix_user_sf_contacts_name_hash', 'ix_user_sf_contacts_phone_hash',
                'ix_user_sf_contacts_email_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='organization_salesforce_contacts')

    if not _index_exists(conn, 'ix_user_sf_contacts_email'):
        op.create_index('ix_user_sf_contacts_email', 'organization_salesforce_contacts',
                        ['organization_id', 'email'])

    # organization_salesforce_leads — drop hash indexes, restore plaintext
    for idx in ['ix_user_sf_leads_name_hash', 'ix_user_sf_leads_phone_hash',
                'ix_user_sf_leads_email_hash']:
        if _index_exists(conn, idx):
            op.drop_index(idx, table_name='organization_salesforce_leads')

    if not _index_exists(conn, 'ix_user_sf_leads_email'):
        op.create_index('ix_user_sf_leads_email', 'organization_salesforce_leads',
                        ['organization_id', 'email'])

    # call_level_data
    if _index_exists(conn, 'ix_call_level_data_caller_phone_hash'):
        op.drop_index('ix_call_level_data_caller_phone_hash', table_name='call_level_data')

    # crm_enhancement
    if _index_exists(conn, 'ix_crm_enhancement_contact_name_hash'):
        op.drop_index('ix_crm_enhancement_contact_name_hash', table_name='crm_enhancement')
