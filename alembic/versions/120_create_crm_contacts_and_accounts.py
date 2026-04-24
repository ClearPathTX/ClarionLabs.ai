"""Create crm_accounts + crm_contacts tables — Nurture Prospects (Salesforce-parity Contacts).

Contacts are long-lived people the team maintains a relationship with — referral sources,
alumni, families, past inquiries not yet ready to admit. Distinct from active leads
(crm_enhancement) which are pipeline-tracked.

Accounts roll multiple contacts up to a parent organization (referring facility, family unit).

Revision ID: 120_crm_contacts
Revises: 119_add_rep_daily_stats_nonneg_checks
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '120_crm_contacts'
down_revision = '119_add_rep_daily_stats_nonneg_checks'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_accounts' not in existing_tables:
        op.create_table(
            'crm_accounts',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column('organization_id', sa.String(length=36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('account_type', sa.String(length=50), nullable=True),
            # account_type: referral_source, family, facility, alumni, partner, other
            sa.Column('industry', sa.String(length=100), nullable=True),
            sa.Column('website', sa.String(length=255), nullable=True),
            sa.Column('phone', sa.String(length=50), nullable=True),
            sa.Column('billing_address', sa.Text, nullable=True),
            sa.Column('billing_city', sa.String(length=100), nullable=True),
            sa.Column('billing_state', sa.String(length=50), nullable=True),
            sa.Column('billing_zip', sa.String(length=20), nullable=True),
            sa.Column('description', sa.Text, nullable=True),
            sa.Column('owner_user_id', sa.Integer, nullable=True, index=True),
            sa.Column('created_by_user_id', sa.Integer, nullable=True),
            sa.Column('created_at', sa.DateTime, default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
        )
        op.create_index('ix_crm_accounts_org_name', 'crm_accounts', ['organization_id', 'name'])

    if 'crm_contacts' not in existing_tables:
        op.create_table(
            'crm_contacts',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column('organization_id', sa.String(length=36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
            sa.Column('account_id', sa.String(length=36), sa.ForeignKey('crm_accounts.id', ondelete='SET NULL'), nullable=True, index=True),

            # Salesforce contact fields (matches "New Contact" modal in screenshot 2)
            sa.Column('salutation', sa.String(length=20), nullable=True),
            sa.Column('first_name', sa.String(length=100), nullable=True),
            sa.Column('middle_name', sa.String(length=100), nullable=True),
            sa.Column('last_name', sa.String(length=100), nullable=False),
            sa.Column('suffix', sa.String(length=20), nullable=True),
            sa.Column('title', sa.String(length=150), nullable=True),
            sa.Column('department', sa.String(length=150), nullable=True),
            sa.Column('email', sa.String(length=255), nullable=True),
            sa.Column('phone', sa.String(length=50), nullable=True),
            sa.Column('mobile', sa.String(length=50), nullable=True),
            sa.Column('fax', sa.String(length=50), nullable=True),
            sa.Column('gclid', sa.String(length=255), nullable=True, index=True),
            sa.Column('reports_to_contact_id', sa.String(length=36), sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'), nullable=True),

            # Address
            sa.Column('mailing_street', sa.Text, nullable=True),
            sa.Column('mailing_city', sa.String(length=100), nullable=True),
            sa.Column('mailing_state', sa.String(length=50), nullable=True),
            sa.Column('mailing_zip', sa.String(length=20), nullable=True),
            sa.Column('mailing_country', sa.String(length=50), nullable=True),

            # Hash columns for searchable PII (matches lead pattern)
            sa.Column('email_hash', sa.String(length=64), nullable=True, index=True),
            sa.Column('phone_hash', sa.String(length=64), nullable=True, index=True),

            # Nurture-specific
            sa.Column('nurture_stage', sa.String(length=30), default='cold', nullable=False),
            # nurture_stage: cold, warm, engaged, re_engagement, do_not_contact
            sa.Column('source', sa.String(length=50), nullable=True),
            # source: referral, alumni, past_inquiry, event, import, manual, web
            sa.Column('tags', sa.JSON, nullable=True),  # JSONB array of label strings
            sa.Column('description', sa.Text, nullable=True),

            # Activity tracking (denormalized — drives the screenshot 3 widgets)
            sa.Column('last_activity_at', sa.DateTime, nullable=True, index=True),
            sa.Column('next_activity_at', sa.DateTime, nullable=True, index=True),
            sa.Column('activity_count', sa.Integer, default=0, nullable=False),

            # Conversion link
            sa.Column('converted_to_lead_id', sa.Integer, sa.ForeignKey('crm_enhancement.id', ondelete='SET NULL'), nullable=True),
            sa.Column('converted_at', sa.DateTime, nullable=True),

            # Ownership
            sa.Column('owner_user_id', sa.Integer, nullable=True, index=True),
            sa.Column('created_by_user_id', sa.Integer, nullable=True),

            # Soft delete
            sa.Column('is_deleted', sa.Boolean, default=False, nullable=False, index=True),
            sa.Column('deleted_at', sa.DateTime, nullable=True),
            sa.Column('deleted_by_user_id', sa.Integer, nullable=True),

            sa.Column('created_at', sa.DateTime, default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
        )

        op.create_index('ix_crm_contacts_org_stage', 'crm_contacts', ['organization_id', 'nurture_stage'])
        op.create_index('ix_crm_contacts_org_owner', 'crm_contacts', ['organization_id', 'owner_user_id'])
        op.create_index('ix_crm_contacts_org_last_activity', 'crm_contacts', ['organization_id', 'last_activity_at'])
        op.create_index('ix_crm_contacts_org_next_activity', 'crm_contacts', ['organization_id', 'next_activity_at'])
        op.create_index('ix_crm_contacts_last_name', 'crm_contacts', ['last_name'])


def downgrade() -> None:
    op.drop_index('ix_crm_contacts_last_name', table_name='crm_contacts')
    op.drop_index('ix_crm_contacts_org_next_activity', table_name='crm_contacts')
    op.drop_index('ix_crm_contacts_org_last_activity', table_name='crm_contacts')
    op.drop_index('ix_crm_contacts_org_owner', table_name='crm_contacts')
    op.drop_index('ix_crm_contacts_org_stage', table_name='crm_contacts')
    op.drop_table('crm_contacts')
    op.drop_index('ix_crm_accounts_org_name', table_name='crm_accounts')
    op.drop_table('crm_accounts')
