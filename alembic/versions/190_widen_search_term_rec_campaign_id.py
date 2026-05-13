"""Widen search_term_*_recommendations.campaign_id from int4 to int8.

Revision ID: 190_widen_search_term_rec_campaign_id
Revises: 189_baa_tables
Create Date: 2026-05-13

Google Ads campaign IDs are 11+ digit bigints (e.g. 23556797686) and
overflow PostgreSQL `integer` (int32 max ~2.1B). Both
`search_term_keyword_recommendations.campaign_id` and
`search_term_negative_recommendations.campaign_id` were defined as
`Integer`, so every INSERT from `optimize_search_terms_weekly` raised
`NumericValueOutOfRange` before the row landed. Combined with the
`MarketingFeatureEngineer(db=)` swallowed exception in
search_term_tasks.py, this contributed to the search-term recommendation
tables sitting empty for months despite the weekly task being scheduled.

Discovered during ticket 86e1bpjj9 Fix 1 work.

Idempotent — guarded by an information_schema lookup so re-runs are
no-ops.
"""
from alembic import op
import sqlalchemy as sa


revision = '190_widen_search_term_rec_campaign_id'
down_revision = '189_baa_tables'
branch_labels = None
depends_on = None


def _column_is_integer(table_name: str, column_name: str) -> bool:
    """True iff the column is currently `integer` (int4); False if already bigint or missing."""
    conn = op.get_bind()
    result = conn.execute(sa.text("""
        SELECT data_type
        FROM information_schema.columns
        WHERE table_name = :t AND column_name = :c
    """), {"t": table_name, "c": column_name}).first()
    return result is not None and result[0] == 'integer'


def upgrade() -> None:
    for table in (
        "search_term_keyword_recommendations",
        "search_term_negative_recommendations",
    ):
        if _column_is_integer(table, "campaign_id"):
            op.alter_column(
                table,
                "campaign_id",
                existing_type=sa.Integer(),
                type_=sa.BigInteger(),
                existing_nullable=False,
                postgresql_using="campaign_id::bigint",
            )

    # Reset id sequences to MAX(id) + 1. The test fixtures in these
    # tables were manually inserted with explicit id=1, which doesn't
    # advance the sequence. First real insert from
    # optimize_search_terms_weekly then collides on the PK. Idempotent
    # (re-running with no data just keeps the sequence at 1).
    op.execute(
        "SELECT setval("
        "pg_get_serial_sequence('search_term_keyword_recommendations', 'id'),"
        "COALESCE((SELECT MAX(id) FROM search_term_keyword_recommendations), 0) + 1,"
        "false)"
    )
    op.execute(
        "SELECT setval("
        "pg_get_serial_sequence('search_term_negative_recommendations', 'id'),"
        "COALESCE((SELECT MAX(id) FROM search_term_negative_recommendations), 0) + 1,"
        "false)"
    )


def downgrade() -> None:
    # Narrowing bigint -> integer would risk truncation on any row with a
    # real Google Ads campaign_id; refuse to downgrade silently. If this
    # is ever genuinely needed, do it manually after verifying the
    # campaign_id range fits in int32.
    raise NotImplementedError(
        "Refusing to narrow campaign_id to integer; would truncate "
        "real Google Ads campaign IDs (which are bigints)."
    )
