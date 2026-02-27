"""Add Salesforce multi-tenant tables + custom_fields to crm_enhancement

Revision ID: 062_add_sf_multi_tenant
Revises: 061_merge_060_heads
Create Date: 2026-02-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '062_add_sf_multi_tenant'
down_revision = '061_merge_060_heads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing_tables = set(sa.inspect(conn).get_table_names())

    # ── Table 1: organization_salesforce_leads ──
    if 'organization_salesforce_leads' not in existing_tables:
        op.create_table(
            'organization_salesforce_leads',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Name fields
            sa.Column('salutation', sa.String(50)),
            sa.Column('first_name', sa.String(100)),
            sa.Column('last_name', sa.String(100)),
            sa.Column('name', sa.String(255)),
            sa.Column('title', sa.String(255)),
            # Company info
            sa.Column('company', sa.String(255)),
            sa.Column('industry', sa.String(255)),
            sa.Column('annual_revenue', sa.Float),
            sa.Column('number_of_employees', sa.Integer),
            # Contact info
            sa.Column('email', sa.String(255)),
            sa.Column('phone', sa.String(50)),
            sa.Column('mobile_phone', sa.String(50)),
            sa.Column('fax', sa.String(50)),
            sa.Column('website', sa.String(255)),
            # Address
            sa.Column('street', sa.Text),
            sa.Column('city', sa.String(100)),
            sa.Column('state', sa.String(100)),
            sa.Column('postal_code', sa.String(50)),
            sa.Column('country', sa.String(100)),
            # Lead status and source
            sa.Column('status', sa.String(100)),
            sa.Column('lead_source', sa.String(255)),
            sa.Column('rating', sa.String(50)),
            # Ownership
            sa.Column('owner_id', sa.String(18)),
            sa.Column('owner_name', sa.String(255)),
            # Conversion
            sa.Column('is_converted', sa.Boolean, default=False),
            sa.Column('converted_date', sa.DateTime(timezone=True)),
            sa.Column('converted_account_id', sa.String(18)),
            sa.Column('converted_contact_id', sa.String(18)),
            sa.Column('converted_opportunity_id', sa.String(18)),
            # Description
            sa.Column('description', sa.Text),
            # Salesforce timestamps
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('created_by_id', sa.String(18)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_by_id', sa.String(18)),
            sa.Column('last_activity_date', sa.DateTime(timezone=True)),
            sa.Column('last_viewed_date', sa.DateTime(timezone=True)),
            # Marketing attribution
            sa.Column('gclid', sa.String(255)),
            sa.Column('fbclid', sa.String(255)),
            sa.Column('utm_source', sa.String(255)),
            sa.Column('utm_medium', sa.String(255)),
            sa.Column('utm_campaign', sa.String(255)),
            sa.Column('utm_term', sa.String(255)),
            sa.Column('utm_content', sa.String(255)),
            # Custom fields
            sa.Column('custom_fields', JSONB, server_default='{}'),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('sync_hash', sa.String(64)),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_lead'),
        )
        op.create_index('ix_user_sf_leads_user', 'organization_salesforce_leads', ['organization_id'])
        op.create_index('ix_user_sf_leads_email', 'organization_salesforce_leads', ['organization_id', 'email'])
        op.create_index('ix_user_sf_leads_gclid', 'organization_salesforce_leads', ['organization_id', 'gclid'])
        op.create_index('ix_user_sf_leads_fbclid', 'organization_salesforce_leads', ['organization_id', 'fbclid'])
        op.create_index('ix_user_sf_leads_created', 'organization_salesforce_leads', ['organization_id', 'created_date'])
        op.create_index('ix_user_sf_leads_status', 'organization_salesforce_leads', ['organization_id', 'status'])
        op.create_index('ix_user_sf_leads_source', 'organization_salesforce_leads', ['organization_id', 'lead_source'])
        op.create_index('ix_user_sf_leads_converted', 'organization_salesforce_leads', ['is_converted'])

    # ── Table 2: organization_salesforce_contacts ──
    if 'organization_salesforce_contacts' not in existing_tables:
        op.create_table(
            'organization_salesforce_contacts',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Name fields
            sa.Column('salutation', sa.String(50)),
            sa.Column('first_name', sa.String(100)),
            sa.Column('last_name', sa.String(100)),
            sa.Column('name', sa.String(255)),
            sa.Column('title', sa.String(255)),
            sa.Column('department', sa.String(255)),
            # Account relationship
            sa.Column('account_id', sa.String(18)),
            sa.Column('account_name', sa.String(255)),
            # Contact info
            sa.Column('email', sa.String(255)),
            sa.Column('phone', sa.String(50)),
            sa.Column('mobile_phone', sa.String(50)),
            sa.Column('home_phone', sa.String(50)),
            sa.Column('other_phone', sa.String(50)),
            sa.Column('fax', sa.String(50)),
            sa.Column('assistant_name', sa.String(100)),
            sa.Column('assistant_phone', sa.String(50)),
            # Mailing address
            sa.Column('mailing_street', sa.Text),
            sa.Column('mailing_city', sa.String(100)),
            sa.Column('mailing_state', sa.String(100)),
            sa.Column('mailing_postal_code', sa.String(50)),
            sa.Column('mailing_country', sa.String(100)),
            # Other address
            sa.Column('other_street', sa.Text),
            sa.Column('other_city', sa.String(100)),
            sa.Column('other_state', sa.String(100)),
            sa.Column('other_postal_code', sa.String(50)),
            sa.Column('other_country', sa.String(100)),
            # Additional
            sa.Column('birthdate', sa.DateTime(timezone=True)),
            sa.Column('description', sa.Text),
            sa.Column('lead_source', sa.String(255)),
            sa.Column('reports_to_id', sa.String(18)),
            # Ownership
            sa.Column('owner_id', sa.String(18)),
            sa.Column('owner_name', sa.String(255)),
            # Salesforce timestamps
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('created_by_id', sa.String(18)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_by_id', sa.String(18)),
            sa.Column('last_activity_date', sa.DateTime(timezone=True)),
            sa.Column('last_viewed_date', sa.DateTime(timezone=True)),
            # Marketing attribution
            sa.Column('gclid', sa.String(255)),
            sa.Column('fbclid', sa.String(255)),
            sa.Column('utm_source', sa.String(255)),
            sa.Column('utm_medium', sa.String(255)),
            sa.Column('utm_campaign', sa.String(255)),
            sa.Column('utm_term', sa.String(255)),
            sa.Column('utm_content', sa.String(255)),
            # Custom fields
            sa.Column('custom_fields', JSONB, server_default='{}'),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('sync_hash', sa.String(64)),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_contact'),
        )
        op.create_index('ix_user_sf_contacts_user', 'organization_salesforce_contacts', ['organization_id'])
        op.create_index('ix_user_sf_contacts_email', 'organization_salesforce_contacts', ['organization_id', 'email'])
        op.create_index('ix_user_sf_contacts_account', 'organization_salesforce_contacts', ['organization_id', 'account_id'])
        op.create_index('ix_user_sf_contacts_gclid', 'organization_salesforce_contacts', ['organization_id', 'gclid'])
        op.create_index('ix_user_sf_contacts_fbclid', 'organization_salesforce_contacts', ['organization_id', 'fbclid'])
        op.create_index('ix_user_sf_contacts_created', 'organization_salesforce_contacts', ['organization_id', 'created_date'])
        op.create_index('ix_user_sf_contacts_source', 'organization_salesforce_contacts', ['organization_id', 'lead_source'])

    # ── Table 3: organization_salesforce_accounts ──
    if 'organization_salesforce_accounts' not in existing_tables:
        op.create_table(
            'organization_salesforce_accounts',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Account fields
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('account_number', sa.String(50)),
            sa.Column('account_type', sa.String(100)),
            sa.Column('industry', sa.String(255)),
            sa.Column('annual_revenue', sa.Float),
            sa.Column('number_of_employees', sa.Integer),
            # Contact info
            sa.Column('phone', sa.String(50)),
            sa.Column('fax', sa.String(50)),
            sa.Column('website', sa.String(255)),
            # Billing address
            sa.Column('billing_street', sa.Text),
            sa.Column('billing_city', sa.String(100)),
            sa.Column('billing_state', sa.String(100)),
            sa.Column('billing_postal_code', sa.String(50)),
            sa.Column('billing_country', sa.String(100)),
            # Shipping address
            sa.Column('shipping_street', sa.Text),
            sa.Column('shipping_city', sa.String(100)),
            sa.Column('shipping_state', sa.String(100)),
            sa.Column('shipping_postal_code', sa.String(50)),
            sa.Column('shipping_country', sa.String(100)),
            # Hierarchy
            sa.Column('parent_id', sa.String(18)),
            sa.Column('parent_name', sa.String(255)),
            # Additional
            sa.Column('description', sa.Text),
            sa.Column('rating', sa.String(50)),
            sa.Column('site', sa.String(100)),
            sa.Column('account_source', sa.String(255)),
            sa.Column('sic_code', sa.String(20)),
            sa.Column('ticker_symbol', sa.String(20)),
            sa.Column('ownership', sa.String(100)),
            # Ownership
            sa.Column('owner_id', sa.String(18)),
            sa.Column('owner_name', sa.String(255)),
            # Salesforce timestamps
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('created_by_id', sa.String(18)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_by_id', sa.String(18)),
            sa.Column('last_activity_date', sa.DateTime(timezone=True)),
            sa.Column('last_viewed_date', sa.DateTime(timezone=True)),
            # Marketing attribution
            sa.Column('gclid', sa.String(255)),
            sa.Column('fbclid', sa.String(255)),
            sa.Column('utm_source', sa.String(255)),
            sa.Column('utm_medium', sa.String(255)),
            sa.Column('utm_campaign', sa.String(255)),
            # Custom fields
            sa.Column('custom_fields', JSONB, server_default='{}'),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('sync_hash', sa.String(64)),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_account'),
        )
        op.create_index('ix_user_sf_accounts_user', 'organization_salesforce_accounts', ['organization_id'])
        op.create_index('ix_user_sf_accounts_name', 'organization_salesforce_accounts', ['organization_id', 'name'])
        op.create_index('ix_user_sf_accounts_type', 'organization_salesforce_accounts', ['organization_id', 'account_type'])
        op.create_index('ix_user_sf_accounts_created', 'organization_salesforce_accounts', ['organization_id', 'created_date'])
        op.create_index('ix_user_sf_accounts_gclid', 'organization_salesforce_accounts', ['organization_id', 'gclid'])
        op.create_index('ix_user_sf_accounts_fbclid', 'organization_salesforce_accounts', ['organization_id', 'fbclid'])

    # ── Table 4: organization_salesforce_opportunities ──
    if 'organization_salesforce_opportunities' not in existing_tables:
        op.create_table(
            'organization_salesforce_opportunities',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Opportunity fields
            sa.Column('name', sa.String(255), nullable=False),
            # Account relationship
            sa.Column('account_id', sa.String(18)),
            sa.Column('account_name', sa.String(255)),
            # Stage and status
            sa.Column('stage_name', sa.String(100)),
            sa.Column('probability', sa.Float),
            sa.Column('forecast_category', sa.String(100)),
            sa.Column('forecast_category_name', sa.String(100)),
            sa.Column('is_closed', sa.Boolean, default=False),
            sa.Column('is_won', sa.Boolean, default=False),
            # Financials
            sa.Column('amount', sa.Float),
            sa.Column('expected_revenue', sa.Float),
            # Dates
            sa.Column('close_date', sa.DateTime(timezone=True)),
            # Type and source
            sa.Column('opportunity_type', sa.String(100)),
            sa.Column('lead_source', sa.String(255)),
            sa.Column('next_step', sa.String(255)),
            # Campaign
            sa.Column('campaign_id', sa.String(18)),
            sa.Column('campaign_name', sa.String(255)),
            # Primary contact
            sa.Column('primary_contact_id', sa.String(18)),
            sa.Column('primary_contact_name', sa.String(255)),
            # Description
            sa.Column('description', sa.Text),
            # Ownership
            sa.Column('owner_id', sa.String(18)),
            sa.Column('owner_name', sa.String(255)),
            # Salesforce timestamps
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('created_by_id', sa.String(18)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_by_id', sa.String(18)),
            sa.Column('last_activity_date', sa.DateTime(timezone=True)),
            sa.Column('last_viewed_date', sa.DateTime(timezone=True)),
            sa.Column('last_stage_change_date', sa.DateTime(timezone=True)),
            # Marketing attribution
            sa.Column('gclid', sa.String(255)),
            sa.Column('fbclid', sa.String(255)),
            sa.Column('utm_source', sa.String(255)),
            sa.Column('utm_medium', sa.String(255)),
            sa.Column('utm_campaign', sa.String(255)),
            # Custom fields
            sa.Column('custom_fields', JSONB, server_default='{}'),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('sync_hash', sa.String(64)),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_opportunity'),
        )
        op.create_index('ix_user_sf_opps_user', 'organization_salesforce_opportunities', ['organization_id'])
        op.create_index('ix_user_sf_opps_account', 'organization_salesforce_opportunities', ['organization_id', 'account_id'])
        op.create_index('ix_user_sf_opps_stage', 'organization_salesforce_opportunities', ['organization_id', 'stage_name'])
        op.create_index('ix_user_sf_opps_close', 'organization_salesforce_opportunities', ['organization_id', 'close_date'])
        op.create_index('ix_user_sf_opps_amount', 'organization_salesforce_opportunities', ['organization_id', 'amount'])
        op.create_index('ix_user_sf_opps_won', 'organization_salesforce_opportunities', ['organization_id', 'is_won'])
        op.create_index('ix_user_sf_opps_closed', 'organization_salesforce_opportunities', ['is_closed'])
        op.create_index('ix_user_sf_opps_gclid', 'organization_salesforce_opportunities', ['organization_id', 'gclid'])
        op.create_index('ix_user_sf_opps_fbclid', 'organization_salesforce_opportunities', ['organization_id', 'fbclid'])

    # ── Table 5: organization_salesforce_campaigns ──
    if 'organization_salesforce_campaigns' not in existing_tables:
        op.create_table(
            'organization_salesforce_campaigns',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Campaign fields
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('is_active', sa.Boolean, default=True),
            sa.Column('campaign_type', sa.String(100)),
            sa.Column('status', sa.String(100)),
            # Dates
            sa.Column('start_date', sa.DateTime(timezone=True)),
            sa.Column('end_date', sa.DateTime(timezone=True)),
            # Financials
            sa.Column('budgeted_cost', sa.Float),
            sa.Column('actual_cost', sa.Float),
            sa.Column('expected_revenue', sa.Float),
            # Response metrics
            sa.Column('expected_response', sa.Float),
            sa.Column('number_sent', sa.Integer),
            # Hierarchy
            sa.Column('parent_id', sa.String(18)),
            sa.Column('parent_name', sa.String(255)),
            # Description
            sa.Column('description', sa.Text),
            # Ownership
            sa.Column('owner_id', sa.String(18)),
            sa.Column('owner_name', sa.String(255)),
            # Campaign statistics
            sa.Column('number_of_leads', sa.Integer),
            sa.Column('number_of_converted_leads', sa.Integer),
            sa.Column('number_of_contacts', sa.Integer),
            sa.Column('number_of_responses', sa.Integer),
            sa.Column('number_of_opportunities', sa.Integer),
            sa.Column('number_of_won_opportunities', sa.Integer),
            sa.Column('amount_all_opportunities', sa.Float),
            sa.Column('amount_won_opportunities', sa.Float),
            # Salesforce timestamps
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('created_by_id', sa.String(18)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_by_id', sa.String(18)),
            sa.Column('last_activity_date', sa.DateTime(timezone=True)),
            sa.Column('last_viewed_date', sa.DateTime(timezone=True)),
            # Marketing attribution
            sa.Column('google_ads_campaign_id', sa.String(50)),
            sa.Column('utm_source', sa.String(255)),
            sa.Column('utm_medium', sa.String(255)),
            sa.Column('utm_campaign', sa.String(255)),
            # Custom fields
            sa.Column('custom_fields', JSONB, server_default='{}'),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('sync_hash', sa.String(64)),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_campaign'),
        )
        op.create_index('ix_user_sf_campaigns_user', 'organization_salesforce_campaigns', ['organization_id'])
        op.create_index('ix_user_sf_campaigns_name', 'organization_salesforce_campaigns', ['organization_id', 'name'])
        op.create_index('ix_user_sf_campaigns_active', 'organization_salesforce_campaigns', ['organization_id', 'is_active'])
        op.create_index('ix_user_sf_campaigns_status', 'organization_salesforce_campaigns', ['organization_id', 'status'])
        op.create_index('ix_user_sf_campaigns_type', 'organization_salesforce_campaigns', ['organization_id', 'campaign_type'])
        op.create_index('ix_user_sf_campaigns_dates', 'organization_salesforce_campaigns', ['organization_id', 'start_date', 'end_date'])

    # ── Table 6: organization_salesforce_campaign_members ──
    if 'organization_salesforce_campaign_members' not in existing_tables:
        op.create_table(
            'organization_salesforce_campaign_members',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('salesforce_id', sa.String(18), nullable=False),
            sa.Column('is_deleted', sa.Boolean, default=False),
            # Relationships
            sa.Column('campaign_id', sa.String(18), nullable=False),
            sa.Column('campaign_name', sa.String(255)),
            sa.Column('lead_id', sa.String(18)),
            sa.Column('contact_id', sa.String(18)),
            sa.Column('lead_or_contact_id', sa.String(18)),
            sa.Column('lead_or_contact_owner_id', sa.String(18)),
            # Status
            sa.Column('status', sa.String(100)),
            sa.Column('has_responded', sa.Boolean, default=False),
            # Dates
            sa.Column('first_responded_date', sa.DateTime(timezone=True)),
            sa.Column('created_date', sa.DateTime(timezone=True)),
            sa.Column('last_modified_date', sa.DateTime(timezone=True)),
            # Sync metadata
            sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column('raw_data', JSONB),
            # Constraints
            sa.UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_campaign_member'),
        )
        op.create_index('ix_user_sf_cm_campaign', 'organization_salesforce_campaign_members', ['organization_id', 'campaign_id'])
        op.create_index('ix_user_sf_cm_lead', 'organization_salesforce_campaign_members', ['organization_id', 'lead_id'])
        op.create_index('ix_user_sf_cm_contact', 'organization_salesforce_campaign_members', ['organization_id', 'contact_id'])

    # ── ALTER: Add custom_fields to crm_enhancement ──
    if 'crm_enhancement' in existing_tables:
        columns = {c['name'] for c in sa.inspect(conn).get_columns('crm_enhancement')}
        if 'custom_fields' not in columns:
            op.add_column('crm_enhancement', sa.Column('custom_fields', JSONB, server_default='{}'))

    # ── RLS: Enable Row-Level Security on new tables ──
    new_tables = [
        'organization_salesforce_leads',
        'organization_salesforce_contacts',
        'organization_salesforce_accounts',
        'organization_salesforce_opportunities',
        'organization_salesforce_campaigns',
        'organization_salesforce_campaign_members',
    ]

    # Check if app_user role exists (RLS infrastructure from migration 042)
    role_exists = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")
    ).fetchone()

    if role_exists:
        for table in new_tables:
            if table in existing_tables:
                # Table existed before this migration — skip (already handled or not ours)
                continue

            # Grant DML permissions to app_user
            conn.execute(sa.text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{table}" TO app_user'))
            conn.execute(sa.text(f'GRANT USAGE, SELECT ON SEQUENCE "{table}_id_seq" TO app_user'))

            # Enable RLS
            conn.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))

            # Create org-scoped policy
            policy_name = f'{table}_org_isolation'
            conn.execute(sa.text(
                f'CREATE POLICY "{policy_name}" ON "{table}" '
                f"USING (organization_id = current_setting('app.current_org_id', true)) "
                f"WITH CHECK (organization_id = current_setting('app.current_org_id', true))"
            ))


def downgrade() -> None:
    # Remove RLS policies
    conn = op.get_bind()
    tables = [
        'organization_salesforce_campaign_members',
        'organization_salesforce_campaigns',
        'organization_salesforce_opportunities',
        'organization_salesforce_accounts',
        'organization_salesforce_contacts',
        'organization_salesforce_leads',
    ]
    existing_tables = set(sa.inspect(conn).get_table_names())

    for table in tables:
        if table in existing_tables:
            policy_name = f'{table}_org_isolation'
            conn.execute(sa.text(f'DROP POLICY IF EXISTS "{policy_name}" ON "{table}"'))
            conn.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))

    # Remove custom_fields from crm_enhancement
    if 'crm_enhancement' in existing_tables:
        columns = {c['name'] for c in sa.inspect(conn).get_columns('crm_enhancement')}
        if 'custom_fields' in columns:
            op.drop_column('crm_enhancement', 'custom_fields')

    # Drop tables in reverse order
    for table in tables:
        if table in existing_tables:
            op.drop_table(table)
