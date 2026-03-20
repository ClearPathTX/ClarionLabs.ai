"""Add organization_meta_pages and organization_meta_leads tables.

New tables for multi-tenant Meta Lead retrieval via webhooks.
organization_meta_pages stores connected Facebook Pages per org.
organization_meta_leads stores leads from those pages (clean CRM table).

Revision ID: 093_add_org_meta_leads_and_pages
Revises: 092_merge_pii_and_campaign_id
Create Date: 2026-03-19
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '093_add_org_meta_leads_and_pages'
down_revision = '092_merge_pii_and_campaign_id'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing_tables = set(sa.inspect(conn).get_table_names())

    # ── Table 1: organization_meta_pages ──
    if 'organization_meta_pages' not in existing_tables:
        op.create_table(
            'organization_meta_pages',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('oauth_connection_id', sa.String(36),
                       sa.ForeignKey('organization_oauth_connections.id', ondelete='SET NULL'), nullable=True),
            sa.Column('page_id', sa.String(50), nullable=False),
            sa.Column('page_name', sa.String(255), nullable=True),
            sa.Column('page_access_token_encrypted', sa.Text, nullable=True),
            sa.Column('is_active', sa.Boolean, default=True),
            sa.Column('is_subscribed', sa.Boolean, default=False),
            sa.Column('subscription_error', sa.Text, nullable=True),
            sa.Column('connected_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('last_lead_received_at', sa.DateTime, nullable=True),
            sa.Column('leads_count', sa.Integer, default=0),
        )
        op.create_index('ix_org_meta_pages_org_id', 'organization_meta_pages', ['organization_id'])
        op.create_index('ix_org_meta_pages_oauth_conn', 'organization_meta_pages', ['oauth_connection_id'])
        op.create_index('ix_meta_page_page_id', 'organization_meta_pages', ['page_id'])
        op.create_unique_constraint('uq_org_meta_page', 'organization_meta_pages',
                                     ['organization_id', 'page_id'])

    # ── Table 2: organization_meta_leads ──
    if 'organization_meta_leads' not in existing_tables:
        op.create_table(
            'organization_meta_leads',
            sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            # Meta identifiers
            sa.Column('meta_lead_id', sa.String(50), nullable=False),
            sa.Column('form_id', sa.String(50), nullable=True),
            sa.Column('page_id', sa.String(50), nullable=True),
            sa.Column('page_id_ref', sa.String(36),
                       sa.ForeignKey('organization_meta_pages.id', ondelete='SET NULL'), nullable=True),
            # Ad attribution
            sa.Column('ad_id', sa.String(50), nullable=True),
            sa.Column('ad_name', sa.String(500), nullable=True),
            sa.Column('adset_id', sa.String(50), nullable=True),
            sa.Column('adset_name', sa.String(500), nullable=True),
            sa.Column('campaign_id', sa.String(50), nullable=True),
            sa.Column('campaign_name', sa.String(500), nullable=True),
            sa.Column('form_name', sa.String(500), nullable=True),
            # Contact info (stored as Text; encryption handled at ORM layer)
            sa.Column('full_name', sa.Text, nullable=True),
            sa.Column('first_name', sa.Text, nullable=True),
            sa.Column('last_name', sa.Text, nullable=True),
            sa.Column('email', sa.Text, nullable=True),
            sa.Column('phone_number', sa.Text, nullable=True),
            sa.Column('phone_raw', sa.Text, nullable=True),
            # PII hashes
            sa.Column('phone_number_hash', sa.String(64), nullable=True),
            sa.Column('email_hash', sa.String(64), nullable=True),
            # Location
            sa.Column('city', sa.String(100), nullable=True),
            sa.Column('state', sa.String(50), nullable=True),
            sa.Column('zip_code', sa.String(20), nullable=True),
            sa.Column('country', sa.String(50), nullable=True),
            # Form responses
            sa.Column('form_responses', JSONB, nullable=True),
            # Meta metadata
            sa.Column('platform', sa.String(20), nullable=True),
            sa.Column('is_organic', sa.Boolean, default=False),
            sa.Column('created_time', sa.DateTime(timezone=True), nullable=True),
            # Status
            sa.Column('status', sa.String(50), default='new', nullable=False),
            # Promotion tracking
            sa.Column('promoted_to_dialer_at', sa.DateTime, nullable=True),
            sa.Column('promoted_lead_id', sa.Integer, nullable=True),
            # Timestamps
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), nullable=True),
        )
        op.create_index('ix_org_meta_leads_org_id', 'organization_meta_leads', ['organization_id'])
        op.create_index('ix_org_meta_leads_meta_lead_id', 'organization_meta_leads', ['meta_lead_id'])
        op.create_index('ix_org_meta_leads_form_id', 'organization_meta_leads', ['form_id'])
        op.create_index('ix_org_meta_leads_page_id', 'organization_meta_leads', ['page_id'])
        op.create_index('ix_org_meta_leads_status', 'organization_meta_leads', ['status'])
        op.create_index('ix_org_meta_leads_state', 'organization_meta_leads', ['state'])
        op.create_index('ix_org_meta_leads_phone_hash', 'organization_meta_leads', ['phone_number_hash'])
        op.create_index('ix_org_meta_leads_email_hash', 'organization_meta_leads', ['email_hash'])
        op.create_index('ix_org_meta_leads_created_at', 'organization_meta_leads', ['created_at'])
        op.create_index('ix_org_meta_leads_org_status', 'organization_meta_leads',
                         ['organization_id', 'status'])
        op.create_index('ix_org_meta_leads_org_created', 'organization_meta_leads',
                         ['organization_id', 'created_at'])
        op.create_unique_constraint('uq_org_meta_lead_id', 'organization_meta_leads',
                                     ['organization_id', 'meta_lead_id'])

    # ── RLS + Grants ──
    new_tables = ['organization_meta_pages', 'organization_meta_leads']

    role_exists = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")
    ).fetchone()

    if role_exists:
        for table in new_tables:
            if table not in set(sa.inspect(conn).get_table_names()):
                continue  # Table wasn't created (shouldn't happen, but be safe)

            # Grant DML permissions
            conn.execute(sa.text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{table}" TO app_user'))

            # Grant sequence usage for organization_meta_leads (has BIGSERIAL PK)
            if table == 'organization_meta_leads':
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
    conn = op.get_bind()
    existing_tables = set(sa.inspect(conn).get_table_names())
    tables = ['organization_meta_leads', 'organization_meta_pages']

    for table in tables:
        if table in existing_tables:
            # Drop RLS policy
            policy_name = f'{table}_org_isolation'
            conn.execute(sa.text(f'DROP POLICY IF EXISTS "{policy_name}" ON "{table}"'))
            conn.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
            op.drop_table(table)
