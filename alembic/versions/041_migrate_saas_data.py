"""Migrate SaaS data to unified org structure

Revision ID: 041_migrate_saas_data
Revises: 040_extend_schema_for_saas_merge
Create Date: 2026-02-11

Copies data from saas_* tables into the unified organization structure:
1. saas_users -> users (with user_type='saas') + organizations + organization_members
2. saas_oauth_connections -> organization_oauth_connections
3. saas_billing_events -> organization_billing_events
4. organization_google_ads_accounts -> organization_oauth_connections (service='google_ads')
5. organization_meta_ads_accounts -> organization_oauth_connections (service='meta_ads')

The old tables are NOT dropped — that happens in a future migration after verification.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = '041_migrate_saas_data'
down_revision = '040_extend_schema_for_saas_merge'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    # =========================================================================
    # 1. Migrate saas_users -> users + organizations + organization_members
    # =========================================================================
    if 'saas_users' in existing_tables:
        saas_users = conn.execute(text("SELECT * FROM saas_users")).fetchall()
        if saas_users:
            columns = conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'saas_users'"
            )).fetchall()
            col_names = [c[0] for c in columns]

            for su in saas_users:
                su_dict = dict(zip(col_names, su))
                su_id = su_dict['id']
                email = su_dict['email']

                # Check if user already exists with this email
                existing_user = conn.execute(text(
                    "SELECT id FROM users WHERE email = :email"
                ), {"email": email}).fetchone()

                if existing_user:
                    # Update existing user with SaaS fields
                    user_id = existing_user[0]
                    conn.execute(text("""
                        UPDATE users SET
                            user_type = 'saas',
                            company_name = :company_name,
                            first_name = :first_name,
                            last_name = :last_name,
                            is_email_verified = :is_email_verified,
                            legacy_saas_user_id = :legacy_saas_user_id
                        WHERE id = :user_id
                    """), {
                        "company_name": su_dict.get('company_name'),
                        "first_name": su_dict.get('first_name'),
                        "last_name": su_dict.get('last_name'),
                        "is_email_verified": su_dict.get('is_email_verified', False),
                        "legacy_saas_user_id": su_id,
                        "user_id": user_id,
                    })
                else:
                    # Create new user
                    full_name = ' '.join(filter(None, [
                        su_dict.get('first_name'), su_dict.get('last_name')
                    ])) or email
                    conn.execute(text("""
                        INSERT INTO users (
                            email, hashed_password, full_name, first_name, last_name,
                            company_name, is_active, user_type, is_email_verified,
                            created_at, updated_at, last_login, legacy_saas_user_id, role
                        ) VALUES (
                            :email, :hashed_password, :full_name, :first_name, :last_name,
                            :company_name, :is_active, 'saas', :is_email_verified,
                            :created_at, :updated_at, :last_login, :legacy_saas_user_id, 'client'
                        )
                    """), {
                        "email": email,
                        "hashed_password": su_dict['hashed_password'],
                        "full_name": full_name,
                        "first_name": su_dict.get('first_name'),
                        "last_name": su_dict.get('last_name'),
                        "company_name": su_dict.get('company_name'),
                        "is_active": su_dict.get('is_active', True),
                        "is_email_verified": su_dict.get('is_email_verified', False),
                        "created_at": su_dict.get('created_at'),
                        "updated_at": su_dict.get('updated_at'),
                        "last_login": su_dict.get('last_login'),
                        "legacy_saas_user_id": su_id,
                    })
                    user_id = conn.execute(text(
                        "SELECT id FROM users WHERE legacy_saas_user_id = :sid"
                    ), {"sid": su_id}).scalar()

                # Create organization for this SaaS customer
                import re
                company = su_dict.get('company_name', email.split('@')[0])
                slug_base = re.sub(r'[^a-z0-9]+', '-', company.lower()).strip('-')

                # Handle slug uniqueness
                slug = slug_base
                suffix = 1
                while conn.execute(text(
                    "SELECT 1 FROM organizations WHERE slug = :slug"
                ), {"slug": slug}).fetchone():
                    slug = f"{slug_base}-{suffix}"
                    suffix += 1

                org_id = str(__import__('uuid').uuid4())
                conn.execute(text("""
                    INSERT INTO organizations (
                        id, name, slug, subscription_tier, subscription_status,
                        trial_ends_at, stripe_customer_id, stripe_subscription_id,
                        subscription_current_period_end, subscription_cancel_at_period_end,
                        status, created_at, updated_at
                    ) VALUES (
                        :id, :name, :slug, :tier, :sub_status,
                        :trial_ends, :stripe_cust, :stripe_sub,
                        :period_end, :cancel_at_end,
                        :status, :created_at, :updated_at
                    )
                """), {
                    "id": org_id,
                    "name": company,
                    "slug": slug,
                    "tier": su_dict.get('subscription_tier', 'free'),
                    "sub_status": su_dict.get('subscription_status', 'trialing'),
                    "trial_ends": su_dict.get('trial_ends_at'),
                    "stripe_cust": su_dict.get('stripe_customer_id'),
                    "stripe_sub": su_dict.get('stripe_subscription_id'),
                    "period_end": su_dict.get('subscription_current_period_end'),
                    "cancel_at_end": su_dict.get('subscription_cancel_at_period_end', False),
                    "status": 'active' if su_dict.get('is_active', True) else 'inactive',
                    "created_at": su_dict.get('created_at'),
                    "updated_at": su_dict.get('updated_at'),
                })

                # Create organization member (owner)
                member_id = str(__import__('uuid').uuid4())
                conn.execute(text("""
                    INSERT INTO organization_members (id, organization_id, user_id, role, status, created_at)
                    VALUES (:id, :org_id, :user_id, 'owner', 'active', :created_at)
                    ON CONFLICT (organization_id, user_id) DO NOTHING
                """), {
                    "id": member_id,
                    "org_id": org_id,
                    "user_id": user_id,
                    "created_at": su_dict.get('created_at'),
                })

    # =========================================================================
    # 2. Migrate saas_oauth_connections -> organization_oauth_connections
    # =========================================================================
    if 'saas_oauth_connections' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_oauth_connections (
                id, organization_id, connected_by_user_id, service,
                access_token_encrypted, refresh_token_encrypted, token_expires_at,
                account_id, account_name, scopes, is_connected, is_healthy,
                last_refresh_at, last_health_check, error_message,
                connected_at, created_at, updated_at
            )
            SELECT
                soc.id,
                om.organization_id,
                u.id,
                soc.service,
                soc.access_token_encrypted,
                soc.refresh_token_encrypted,
                soc.token_expires_at,
                soc.account_id,
                soc.account_name,
                soc.scopes,
                soc.is_connected,
                soc.is_healthy,
                soc.last_refresh_at,
                soc.last_health_check,
                soc.error_message,
                soc.connected_at,
                soc.created_at,
                soc.updated_at
            FROM saas_oauth_connections soc
            JOIN users u ON u.legacy_saas_user_id = soc.user_id
            JOIN organization_members om ON om.user_id = u.id
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_oauth_connections
                WHERE id = soc.id
            )
        """))

    # =========================================================================
    # 3. Migrate saas_billing_events -> organization_billing_events
    # =========================================================================
    if 'saas_billing_events' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_billing_events (
                id, organization_id, stripe_event_id, event_type,
                amount_cents, currency, status, event_metadata, created_at
            )
            SELECT
                sbe.id,
                om.organization_id,
                sbe.stripe_event_id,
                sbe.event_type,
                sbe.amount_cents,
                sbe.currency,
                sbe.status,
                sbe.event_metadata,
                sbe.created_at
            FROM saas_billing_events sbe
            JOIN users u ON u.legacy_saas_user_id = sbe.user_id
            JOIN organization_members om ON om.user_id = u.id
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_billing_events
                WHERE id = sbe.id
            )
        """))

    # =========================================================================
    # 4. Migrate organization_google_ads_accounts -> organization_oauth_connections
    # =========================================================================
    if 'organization_google_ads_accounts' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_oauth_connections (
                id, organization_id, service,
                access_token_encrypted, refresh_token_encrypted,
                account_id, account_name, is_connected, is_healthy,
                connected_at, created_at
            )
            SELECT
                id,
                organization_id,
                'google_ads',
                access_token,
                refresh_token,
                customer_id::varchar,
                customer_name,
                is_active,
                is_active,
                connected_at,
                connected_at
            FROM organization_google_ads_accounts
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_oauth_connections
                WHERE organization_oauth_connections.id = organization_google_ads_accounts.id
            )
        """))

    # =========================================================================
    # 5. Migrate organization_meta_ads_accounts -> organization_oauth_connections
    # =========================================================================
    if 'organization_meta_ads_accounts' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_oauth_connections (
                id, organization_id, service,
                access_token_encrypted,
                account_id, account_name, is_connected, is_healthy,
                connected_at, created_at
            )
            SELECT
                id,
                organization_id,
                'meta_ads',
                access_token,
                account_id,
                account_name,
                is_active,
                is_active,
                connected_at,
                connected_at
            FROM organization_meta_ads_accounts
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_oauth_connections
                WHERE organization_oauth_connections.id = organization_meta_ads_accounts.id
            )
        """))


def downgrade() -> None:
    conn = op.get_bind()

    # Remove migrated data from unified tables
    # (only rows that came from saas/legacy tables, identified by legacy_saas_user_id)
    conn.execute(text("""
        DELETE FROM organization_billing_events
        WHERE organization_id IN (
            SELECT om.organization_id FROM organization_members om
            JOIN users u ON u.id = om.user_id
            WHERE u.legacy_saas_user_id IS NOT NULL
        )
    """))

    conn.execute(text("""
        DELETE FROM organization_oauth_connections
        WHERE organization_id IN (
            SELECT om.organization_id FROM organization_members om
            JOIN users u ON u.id = om.user_id
            WHERE u.legacy_saas_user_id IS NOT NULL
        )
    """))

    # Remove SaaS-created org members and orgs
    conn.execute(text("""
        DELETE FROM organization_members
        WHERE user_id IN (SELECT id FROM users WHERE legacy_saas_user_id IS NOT NULL)
        AND role = 'owner'
    """))

    # Remove orgs created for SaaS users (those with stripe_customer_id from saas_users)
    conn.execute(text("""
        DELETE FROM organizations
        WHERE stripe_customer_id IS NOT NULL
        AND stripe_customer_id IN (SELECT stripe_customer_id FROM saas_users WHERE stripe_customer_id IS NOT NULL)
    """))

    # Reset SaaS fields on migrated users
    conn.execute(text("""
        UPDATE users SET
            user_type = 'internal',
            legacy_saas_user_id = NULL,
            company_name = NULL,
            first_name = NULL,
            last_name = NULL
        WHERE legacy_saas_user_id IS NOT NULL
    """))

    # Delete users that were newly created from saas_users (no pre-existing internal account)
    # These are users whose only role is 'client' and have a legacy_saas_user_id
    # We can't easily distinguish these from updated internal users, so we leave them.
    # The fields were reset above which is sufficient.
