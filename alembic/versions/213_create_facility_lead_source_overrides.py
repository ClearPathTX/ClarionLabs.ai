"""Create facility_lead_source_overrides table (Epic 12 Phase 2.4).

Per-org mapping table that routes Salesforce leads to facilities based
on the SF `lead_source` field, with an optional secondary discriminator
(`filter_field` + `filter_value`) for sources that need to split.

Example use cases:
  - Lead source "Flagler Health & Wellness - Meta Ads" → facility Flagler
    (single, unconditional mapping).
  - Lead source "Google Ads" with utm_content="laguna_promo" → Laguna,
    same lead_source with utm_content="seaside_promo" → Seaside (two
    rows, same source_value, different filter_field/filter_value).
  - Unmapped lead sources implicitly route to the org's default facility
    at lookup time (FacilityResolver.resolve_lead_source_to_facility).

CHECK constraint enforces that filter_field and filter_value are both
set together — you can't have one without the other.

Table starts empty. Multi-facility orgs populate via Phase 2b admin UI
(folded into the Facilities settings page per the Phase 2 plan).

Revision ID: 213_create_facility_lead_source_overrides
Revises: 212_seed_internal_facilities
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "213_create_facility_lead_source_overrides"
down_revision: Union[str, None] = "212_seed_internal_facilities"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "facility_lead_source_overrides" in set(inspector.get_table_names()):
        return  # idempotent no-op

    op.create_table(
        "facility_lead_source_overrides",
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
        sa.Column("source_value", sa.String(255), nullable=False),
        sa.Column("filter_field", sa.String(64), nullable=True),
        sa.Column("filter_value", sa.String(255), nullable=True),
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
            "(filter_field IS NULL) = (filter_value IS NULL)",
            name="ck_flso_filter_field_value_paired",
        ),
    )

    # Lookup index — the resolver queries by (org, source, filter_field, filter_value).
    # Partial WHERE is_active=true keeps the index lean since the common
    # read path skips inactive rows.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_flso_lookup
        ON facility_lead_source_overrides (organization_id, source_value, filter_field, filter_value)
        WHERE is_active = true;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "facility_lead_source_overrides" not in set(inspector.get_table_names()):
        return

    op.execute("DROP INDEX IF EXISTS idx_flso_lookup;")
    op.drop_table("facility_lead_source_overrides")
