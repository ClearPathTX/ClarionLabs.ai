"""Add server-persisted theme preference column to users.

Revision ID: 153_add_user_theme_preference
Revises: 152_add_initial_sync_columns_remaining
Create Date: 2026-04-29

Tier 3 of the theme-system refactor: persist the user's chosen UI theme
(light/dark) on their server profile so the preference follows them across
devices. Tier 1 (CSS variables) and Tier 2 (per-device localStorage) already
shipped — this migration only adds the storage column. Application code
PATCHes /auth/me (internal) or /saas/profile (SaaS) to update it.

There is only one user table in this codebase: ``users`` — the legacy
``saas_users`` table was dropped in migration 060 and SaaS accounts now live
in the unified ``users`` table, distinguished by ``user_type``.

Design choices:
- Column is NULLABLE with no default so existing rows stay NULL ("user has
  not picked yet, fall back to client default"). Backfilling everyone to
  'light' would override a user's existing local-only choice on first login.
- Uses a CHECK constraint (not a Postgres ENUM) to mirror how other small
  enum-y values are handled in nearby migrations (139, 042, etc.) and to keep
  the column trivially altered if more theme options are added later.
- ``ADD COLUMN IF NOT EXISTS`` and ``IF NOT EXISTS``-equivalent guards on the
  CHECK constraint keep the migration idempotent per CLAUDE.md convention.
"""
from alembic import op


revision = '153_add_user_theme_preference'
down_revision = '152_add_initial_sync_columns_remaining'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add the column itself (idempotent).
    op.execute("""
        ALTER TABLE users
          ADD COLUMN IF NOT EXISTS theme VARCHAR(8) NULL
    """)

    # Add the CHECK constraint guarded by a name lookup so re-runs on already
    # migrated DBs don't blow up. Postgres has no native
    # ``ADD CONSTRAINT IF NOT EXISTS``, so we look up pg_constraint by name.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'users_theme_check'
                  AND conrelid = 'users'::regclass
            ) THEN
                ALTER TABLE users
                    ADD CONSTRAINT users_theme_check
                    CHECK (theme IS NULL OR theme IN ('light', 'dark'));
            END IF;
        END$$;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE users
          DROP CONSTRAINT IF EXISTS users_theme_check
    """)
    op.execute("""
        ALTER TABLE users
          DROP COLUMN IF EXISTS theme
    """)
