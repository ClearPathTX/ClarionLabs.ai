"""Create facility_campaign_overrides table (Epic 12 Phase 2.5b).

Creates the override table that lets a single ad account serve more
than one facility, partitioned by campaign. Example: internal-org has
a Meta business manager with one ad account that runs both Laguna
campaigns and Seaside campaigns side-by-side. Without this table, every
campaign in that account would inherit the account's single facility_id
(Phase 2.1). With it, campaign-level overrides win.

The table starts empty. Phase 2.5c (migration 212) writes initial rows
for any internal-org campaigns whose owning customer/account is NOT in
the same facility's customer_ids/account_ids list. Phase 2b's admin UI
lets human admins add/remove overrides via drag-and-drop.

Resolver consumption (Phase 2.5):
  FacilityResolver.get_facility_campaign_scope(facility_id, platform)
returns (default_account_ids, override_campaign_ids). Phase 3 read paths
write SQL like:
  WHERE account_id IN (:default_accounts) OR campaign_id IN (:overrides)

Revision ID: 211_create_facility_campaign_overrides
Revises: 210_add_facility_id_to_ad_account_tables
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "211_create_facility_campaign_overrides"
down_revision: Union[str, None] = "210_add_facility_id_to_ad_account_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "facility_campaign_overrides" in set(inspector.get_table_names()):
        return  # idempotent no-op

    op.create_table(
        "facility_campaign_overrides",
        sa.Column(
            "id",
            sa.String(36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "facility_id",
            sa.String(36),
            sa.ForeignKey("facilities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("platform", sa.String(10), nullable=False),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("campaign_id", sa.String(64), nullable=False),
        sa.Column("campaign_name", sa.String(255), nullable=True),
        sa.Column(
            "is_active", sa.Boolean, nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Integer,
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "platform IN ('google','meta')",
            name="ck_fco_platform_valid",
        ),
        sa.UniqueConstraint(
            "platform", "account_id", "campaign_id", name="uq_fco_one_facility_per_campaign"
        ),
    )

    # Partial indexes for the two read patterns used by FacilityResolver:
    #   facility_id + platform   → "what campaigns belong to this facility on this platform?"
    #   platform + account_id    → "which campaigns in this account have an override?"
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_fco_facility_lookup
        ON facility_campaign_overrides (facility_id, platform)
        WHERE is_active = true;
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_fco_account_lookup
        ON facility_campaign_overrides (platform, account_id)
        WHERE is_active = true;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "facility_campaign_overrides" not in set(inspector.get_table_names()):
        return

    op.execute("DROP INDEX IF EXISTS idx_fco_account_lookup;")
    op.execute("DROP INDEX IF EXISTS idx_fco_facility_lookup;")
    op.drop_table("facility_campaign_overrides")
