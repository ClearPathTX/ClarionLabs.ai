"""Drop legacy saas_users, saas_oauth_connections, saas_billing_events tables
   and re-point saas_refresh_tokens.user_id to users.id (Integer).

Revision ID: 060_drop_legacy_saas_tables
Revises: 059_add_org_id_to_ga4_tables
Create Date: 2026-02-25

Steps:
1. Backfill missing organizations + organization_members for gap-period users
   (users in saas_users who registered after migration 041 ran but before
   the register endpoint was updated to create org records automatically).
2. Add new Integer user_id column to saas_refresh_tokens.
3. Backfill new column via users.legacy_saas_user_id join.
4. Drop orphaned tokens (no matching users row — already unusable).
5. Drop old FK constraint + String user_id column, rename new column to user_id.
6. Rebuild compound index on saas_refresh_tokens.
7. Drop legacy_saas_user_id column from users table.
8. Drop saas_billing_events (FK child of saas_users).
9. Drop saas_oauth_connections (FK child of saas_users).
10. Drop saas_users.

This migration is NOT reversible — there is no safe down() implementation.
"""
import re
import uuid as _uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = '060_drop_legacy_saas_tables'
down_revision = '059_add_org_id_to_ga4_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # =========================================================================
    # 1. Backfill organizations + organization_members for gap-period users
    #    (saas_users who have a users row but no organization_members row)
    # =========================================================================
    if 'saas_users' in existing_tables and 'organizations' in existing_tables:
        gap_users = conn.execute(text("""
            SELECT u.id AS user_id, su.company_name, su.email,
                   su.subscription_tier, su.subscription_status,
                   su.trial_ends_at, su.stripe_customer_id,
                   su.stripe_subscription_id,
                   su.subscription_current_period_end,
                   su.subscription_cancel_at_period_end,
                   su.is_active, su.created_at
            FROM saas_users su
            JOIN users u ON u.legacy_saas_user_id = su.id
            LEFT JOIN organization_members om ON om.user_id = u.id
            WHERE om.id IS NULL
        """)).fetchall()

        col_names = [
            'user_id', 'company_name', 'email', 'subscription_tier',
            'subscription_status', 'trial_ends_at', 'stripe_customer_id',
            'stripe_subscription_id', 'subscription_current_period_end',
            'subscription_cancel_at_period_end', 'is_active', 'created_at'
        ]

        for row in gap_users:
            r = dict(zip(col_names, row))
            company = r['company_name'] or r['email'].split('@')[0]
            slug_base = re.sub(r'[^a-z0-9]+', '-', company.lower()).strip('-') or 'org'

            slug = slug_base
            suffix = 1
            while conn.execute(
                text("SELECT 1 FROM organizations WHERE slug = :slug"),
                {"slug": slug}
            ).fetchone():
                slug = f"{slug_base}-{suffix}"
                suffix += 1

            org_id = str(_uuid.uuid4())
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
                    :status, :created_at, now()
                )
            """), {
                "id": org_id,
                "name": company,
                "slug": slug,
                "tier": r['subscription_tier'] or 'free',
                "sub_status": r['subscription_status'] or 'trialing',
                "trial_ends": r['trial_ends_at'],
                "stripe_cust": r['stripe_customer_id'],
                "stripe_sub": r['stripe_subscription_id'],
                "period_end": r['subscription_current_period_end'],
                "cancel_at_end": r['subscription_cancel_at_period_end'] or False,
                "status": 'active' if r['is_active'] else 'inactive',
                "created_at": r['created_at'],
            })

            conn.execute(text("""
                INSERT INTO organization_members (id, organization_id, user_id, role, status, created_at)
                VALUES (:id, :org_id, :user_id, 'owner', 'active', :created_at)
                ON CONFLICT (organization_id, user_id) DO NOTHING
            """), {
                "id": str(_uuid.uuid4()),
                "org_id": org_id,
                "user_id": r['user_id'],
                "created_at": r['created_at'],
            })

    # =========================================================================
    # 2. Re-point saas_refresh_tokens.user_id → users.id (Integer)
    # =========================================================================
    if 'saas_refresh_tokens' in existing_tables:
        rt_cols = {c['name'] for c in inspector.get_columns('saas_refresh_tokens')}

        if 'new_user_id' not in rt_cols:
            op.add_column(
                'saas_refresh_tokens',
                sa.Column('new_user_id', sa.Integer, nullable=True)
            )

        # Backfill: join through users.legacy_saas_user_id
        conn.execute(text("""
            UPDATE saas_refresh_tokens rt
            SET new_user_id = u.id
            FROM users u
            WHERE u.legacy_saas_user_id = rt.user_id
              AND rt.new_user_id IS NULL
        """))

        # Delete orphaned tokens (no matching users row — already expired/unusable)
        deleted = conn.execute(text("""
            DELETE FROM saas_refresh_tokens
            WHERE new_user_id IS NULL
        """)).rowcount
        if deleted:
            print(f"[060] Deleted {deleted} orphaned refresh tokens with no matching user")

        # Drop old compound index before changing the column
        existing_indexes = {idx['name'] for idx in inspector.get_indexes('saas_refresh_tokens')}
        if 'ix_saas_refresh_token_user_valid' in existing_indexes:
            op.drop_index('ix_saas_refresh_token_user_valid', table_name='saas_refresh_tokens')

        # Drop old FK constraint on user_id (String → saas_users.id)
        fk_constraints = inspector.get_foreign_keys('saas_refresh_tokens')
        for fk in fk_constraints:
            if 'saas_users' in fk.get('referred_table', ''):
                op.drop_constraint(fk['name'], 'saas_refresh_tokens', type_='foreignkey')

        # Drop old simple index on user_id if present
        if 'ix_saas_refresh_tokens_user_id' in existing_indexes:
            op.drop_index('ix_saas_refresh_tokens_user_id', table_name='saas_refresh_tokens')

        # Drop the old String user_id column
        op.drop_column('saas_refresh_tokens', 'user_id')

        # Rename new_user_id → user_id and add FK + NOT NULL
        op.alter_column('saas_refresh_tokens', 'new_user_id', nullable=False,
                        new_column_name='user_id')
        op.create_foreign_key(
            'saas_refresh_tokens_user_id_fkey',
            'saas_refresh_tokens', 'users',
            ['user_id'], ['id'],
            ondelete='CASCADE'
        )

        # Recreate compound index
        op.create_index(
            'ix_saas_refresh_token_user_valid',
            'saas_refresh_tokens',
            ['user_id', 'revoked', 'expires_at']
        )

    # =========================================================================
    # 3. Drop legacy_saas_user_id from users
    # =========================================================================
    if 'users' in existing_tables:
        user_cols = {c['name'] for c in inspector.get_columns('users')}
        if 'legacy_saas_user_id' in user_cols:
            # Drop unique index first
            user_indexes = {idx['name'] for idx in inspector.get_indexes('users')}
            for idx_name in ['ix_users_legacy_saas_user_id', 'uq_users_legacy_saas_user_id']:
                if idx_name in user_indexes:
                    op.drop_index(idx_name, table_name='users')
            # Drop unique constraint if it exists
            user_fks = inspector.get_unique_constraints('users')
            for uc in user_fks:
                if 'legacy_saas_user_id' in uc.get('column_names', []):
                    op.drop_constraint(uc['name'], 'users', type_='unique')
            op.drop_column('users', 'legacy_saas_user_id')

    # =========================================================================
    # 4. Drop legacy tables (children first, then saas_users)
    # =========================================================================
    if 'saas_billing_events' in existing_tables:
        op.drop_table('saas_billing_events')

    if 'saas_oauth_connections' in existing_tables:
        op.drop_table('saas_oauth_connections')

    if 'saas_users' in existing_tables:
        op.drop_table('saas_users')


def downgrade() -> None:
    raise NotImplementedError(
        "Migration 060 is irreversible. "
        "Recreating saas_users and re-pointing saas_refresh_tokens is not supported."
    )
