"""Add tiered learning columns to learning tables

Revision ID: 044_add_tiered_learning
Revises: 041_migrate_saas_data
Create Date: 2026-02-11

Adds learning_tier, organization_id, and industry columns to both
search_term_learnings and ml_change_learnings tables to support
account/industry/global tiered learning.

Replaces single-column UNIQUE(pattern) with composite
UNIQUE(pattern, learning_tier, organization_id, industry) and adds
partial indexes for tier-specific queries.

Uses sentinel values (__global__, __all__) instead of NULLs so that
PostgreSQL unique constraints and ON CONFLICT upserts work correctly.

See docs/FINALTEST/TIERED_LEARNING_SYSTEM_PLAN.md for full design.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text


revision = '044_add_tiered_learning'
down_revision = '041_migrate_saas_data'
branch_labels = None
depends_on = None

TABLES = ['search_term_learnings', 'ml_change_learnings']
INDEX_PREFIXES = {
    'search_term_learnings': 'ix_stl',
    'ml_change_learnings': 'ix_mcl',
}


def _column_exists(conn, table, column):
    result = conn.execute(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = :column"
    ), {"table": table, "column": column})
    return result.fetchone() is not None


def _constraint_exists(conn, table, name):
    result = conn.execute(text(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE table_name = :table AND constraint_name = :name"
    ), {"table": table, "name": name})
    return result.fetchone() is not None


def _index_exists(conn, name):
    result = conn.execute(text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :name"
    ), {"name": name})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    for table in TABLES:
        prefix = INDEX_PREFIXES[table]

        # ---------------------------------------------------------------------
        # 1. Add tier columns (idempotent)
        # ---------------------------------------------------------------------
        if not _column_exists(conn, table, 'learning_tier'):
            op.add_column(table, sa.Column(
                'learning_tier', sa.String(20),
                nullable=False, server_default='global',
            ))

        if not _column_exists(conn, table, 'organization_id'):
            op.add_column(table, sa.Column(
                'organization_id', sa.String(36),
                nullable=False, server_default='__global__',
            ))

        if not _column_exists(conn, table, 'industry'):
            op.add_column(table, sa.Column(
                'industry', sa.String(50),
                nullable=False, server_default='__all__',
            ))

        # ---------------------------------------------------------------------
        # 2. Backfill existing rows (server_default handles new inserts, but
        #    explicit UPDATE catches any edge cases)
        # ---------------------------------------------------------------------
        conn.execute(text(f"""
            UPDATE {table}
            SET learning_tier = 'global',
                organization_id = '__global__',
                industry = '__all__'
            WHERE learning_tier IS NULL
               OR organization_id IS NULL
               OR industry IS NULL
        """))

        # ---------------------------------------------------------------------
        # 3. Drop old single-column unique constraint + index on pattern
        # ---------------------------------------------------------------------
        # Column-level unique=True creates constraint named <table>_pattern_key
        old_constraint = f'{table}_pattern_key'
        if _constraint_exists(conn, table, old_constraint):
            op.drop_constraint(old_constraint, table, type_='unique')

        # Explicit unique index created in original migration
        old_index = f'ix_{table}_pattern'
        if _index_exists(conn, old_index):
            op.drop_index(old_index, table_name=table)

        # ---------------------------------------------------------------------
        # 4. Create composite unique constraint
        #    Same pattern can exist at global, industry, and account tiers
        # ---------------------------------------------------------------------
        new_constraint = f'uq_{table}_pattern_tier_org_industry'
        if not _constraint_exists(conn, table, new_constraint):
            op.create_unique_constraint(
                new_constraint, table,
                ['pattern', 'learning_tier', 'organization_id', 'industry'],
            )

        # ---------------------------------------------------------------------
        # 5. Partial indexes for tier-specific queries (DESC confidence)
        # ---------------------------------------------------------------------
        global_idx = f'{prefix}_global'
        if not _index_exists(conn, global_idx):
            conn.execute(text(f"""
                CREATE INDEX {global_idx}
                ON {table} (confidence DESC, pattern)
                WHERE learning_tier = 'global'
            """))

        industry_idx = f'{prefix}_industry'
        if not _index_exists(conn, industry_idx):
            conn.execute(text(f"""
                CREATE INDEX {industry_idx}
                ON {table} (industry, confidence DESC)
                WHERE learning_tier = 'industry'
            """))

        account_idx = f'{prefix}_account'
        if not _index_exists(conn, account_idx):
            conn.execute(text(f"""
                CREATE INDEX {account_idx}
                ON {table} (organization_id, confidence DESC)
                WHERE learning_tier = 'account'
            """))

    # Neither table needs RLS — they contain only statistical aggregates
    # and are accessed exclusively via get_unscoped_session().


def downgrade() -> None:
    conn = op.get_bind()

    for table in TABLES:
        prefix = INDEX_PREFIXES[table]

        # Drop partial indexes
        for suffix in ['account', 'industry', 'global']:
            idx = f'{prefix}_{suffix}'
            if _index_exists(conn, idx):
                op.drop_index(idx, table_name=table)

        # Drop composite unique constraint
        constraint = f'uq_{table}_pattern_tier_org_industry'
        if _constraint_exists(conn, table, constraint):
            op.drop_constraint(constraint, table, type_='unique')

        # Delete non-global rows (they didn't exist before this migration)
        conn.execute(text(f"""
            DELETE FROM {table} WHERE learning_tier != 'global'
        """))

        # Drop tier columns
        for col in ['industry', 'organization_id', 'learning_tier']:
            if _column_exists(conn, table, col):
                op.drop_column(table, col)

        # Restore original unique index on pattern
        old_index = f'ix_{table}_pattern'
        if not _index_exists(conn, old_index):
            op.create_index(old_index, table, ['pattern'], unique=True)
