"""Create facilities tenant-tier table (Epic 12 Phase 0.2).

Creates the new `facilities` table that's the central piece of the multi-
facility tenancy. After migration 204 freed the name (renaming the old
dialer model to `dialer_facilities`), this migration creates the new
table with the tenancy schema. Every organization will eventually have
at least one row here (migration 206 does the backfill).

Schema:
  - UUID primary key (so we never collide with the dialer's string-UUID
    keys and so Postgres auto-generates IDs).
  - FK to organizations(id) with ON DELETE CASCADE.
  - name (display string) + slug (URL-safe identifier).
  - is_active (false = archived/hidden), is_default (the one auto-created
    per org; max one per org enforced by partial unique index).
  - archived_at (for soft delete history).
  - created_by_user_id, created_at, updated_at (audit columns).

Indexes:
  - UNIQUE (organization_id, slug) — no two facilities in one org share
    a slug.
  - Partial UNIQUE on (organization_id) WHERE is_default = true — exactly
    one default per org.
  - ix_facilities_organization_id — covering FK lookups.

Revision ID: 205_create_facilities_tenant_tier
Revises: 204_rename_facilities_to_dialer_facilities
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "205_create_facilities_tenant_tier"
down_revision: Union[str, None] = "204_rename_facilities_to_dialer_facilities"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "facilities" in existing_tables:
        # Either the dialer-facilities rename didn't run, or this migration
        # already did. Verify dialer_facilities exists so we know which case.
        if "dialer_facilities" not in existing_tables:
            raise RuntimeError(
                "facilities table exists but dialer_facilities does not. "
                "Migration 204 must run before 205 — fix alembic_version."
            )
        # Already created on a prior run. No-op.
        return

    # Ensure pgcrypto is available for gen_random_uuid().
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    # Column types: VARCHAR(36) (not native UUID) matches the codebase
    # convention used by organizations.id and DialerFacility.id. Server
    # default `gen_random_uuid()::text` produces a UUID-shaped string at
    # insert time so callers can omit the id field.
    op.create_table(
        "facilities",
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
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "is_default", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Integer,
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("organization_id", "slug", name="uq_facilities_org_slug"),
    )

    op.create_index(
        "ix_facilities_organization_id", "facilities", ["organization_id"]
    )

    # Partial unique index: exactly one default facility per org.
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_facilities_one_default_per_org
        ON facilities (organization_id)
        WHERE is_default = true;
        """
    )

    # Helper index for "active facilities for this org" queries (Phase 3.4+).
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_facilities_active
        ON facilities (organization_id, is_active)
        WHERE is_active = true;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "facilities" not in existing_tables:
        return

    op.execute("DROP INDEX IF EXISTS ix_facilities_active;")
    op.execute("DROP INDEX IF EXISTS uq_facilities_one_default_per_org;")
    op.drop_index("ix_facilities_organization_id", table_name="facilities")
    op.drop_table("facilities")
