"""Create bcbs_prefix_mappings table for learned alpha-prefix → home plan routing.

Revision ID: 212_bcbs_prefix_learned
Revises: 211_merge_ec_optin_and_schedule

The static BCBS_ALPHA_PREFIX_MAP in app/services/smart_payer_service.py covers
the prefixes we've explicitly catalogued. When a 271 comes back via the BlueCard
hub (QDTRP) with `administered_by_name` pointing at a known home plan, we cache
the prefix → home plan mapping here so subsequent checks route direct instead
of hitting the thin BlueCard hub path. Global table (no organization scope):
prefix → home plan is a universal property of the BlueCard system, not org-
specific.

Idempotent: CREATE TABLE IF NOT EXISTS.
"""

from alembic import op


revision = "212_bcbs_prefix_learned"
down_revision = "211_merge_ec_optin_and_schedule"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS bcbs_prefix_mappings (
            prefix VARCHAR(5) PRIMARY KEY,
            home_plan_name VARCHAR(255) NOT NULL,
            home_plan_state VARCHAR(2),
            stedi_payer_id VARCHAR(50),
            source VARCHAR(20) NOT NULL DEFAULT 'learned',
            first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            seen_count INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_bcbs_prefix_mappings_home_plan_name "
        "ON bcbs_prefix_mappings (home_plan_name)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS bcbs_prefix_mappings")
