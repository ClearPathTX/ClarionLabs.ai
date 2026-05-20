"""Seed internal-org facilities + reassign internal's ad accounts
(Epic 12 Phase 2.5c-a + 2.5c-b).

The internal organization (INTERNAL_ORG_ID) historically managed multiple
treatment-center brands (Flagler, Forward Recovery, Wellness Haven, etc.)
through a single org_id. Their ad-account groupings lived in a hardcoded
Python list (app/llm/facility_registry.py:FACILITY_REGISTRY_DATA).

This migration ports that hardcoded list into proper facility rows so
Phase 3 read paths can filter by facility_id natively. Two phases:

  Phase 2.5c-a: INSERT one facility row per FACILITY_REGISTRY_DATA entry
                under INTERNAL_ORG_ID. Skip entries with neither Google
                nor Meta IDs (handful of vestigial registry rows).

  Phase 2.5c-b: For each entry, UPDATE the internal-org rows in
                organization_google_ads_accounts and
                organization_meta_ads_accounts whose customer_id /
                account_id matches the registry's IDs, setting facility_id
                to the newly-inserted facility row.

After this migration:
  - Internal-org has its default "ClearPath Solutions" facility (from
    206) PLUS ~14 named facility rows (Forward Recovery, Flagler, etc.).
  - Internal-org ad accounts that match the registry point at the right
    named facility; the remainder stay on the default (registry isn't
    exhaustive — 16 Google + 23 Meta accounts vs ~14 registry entries
    with at-least-one ID).

Idempotent via `ON CONFLICT (organization_id, slug) DO NOTHING` on the
INSERT and `WHERE …` guards on the UPDATE.

Revision ID: 212_seed_internal_facilities
Revises: 211_create_facility_campaign_overrides
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "212_seed_internal_facilities"
down_revision: Union[str, None] = "211_create_facility_campaign_overrides"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _slugify(name: str) -> str:
    """Lower-snake using the same algorithm as migration 206's backfill."""
    import re
    s = name.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def upgrade() -> None:
    # Import inside the function so alembic env load doesn't pay the cost
    # for every migration run. The registry is a pure Python literal — no
    # DB calls during import.
    from app.core.constants import INTERNAL_ORG_ID
    from app.llm.facility_registry import FACILITY_REGISTRY_DATA

    conn = op.get_bind()

    # ── Phase 2.5c-a: insert facility rows ───────────────────────────────
    for fm in FACILITY_REGISTRY_DATA:
        if not fm.google_customer_ids and not fm.meta_account_ids:
            # Vestigial registry entries with no real account IDs; skip.
            continue
        slug = _slugify(fm.canonical_name)
        conn.execute(
            sa.text(
                """
                INSERT INTO facilities (organization_id, name, slug, is_default, is_active)
                VALUES (:org_id, :name, :slug, false, true)
                ON CONFLICT (organization_id, slug) DO NOTHING
                """
            ),
            {"org_id": INTERNAL_ORG_ID, "name": fm.canonical_name, "slug": slug},
        )

    # ── Phase 2.5c-b: reassign internal-org ad accounts ──────────────────
    for fm in FACILITY_REGISTRY_DATA:
        if not fm.google_customer_ids and not fm.meta_account_ids:
            continue
        slug = _slugify(fm.canonical_name)

        # Fetch the just-inserted (or pre-existing) facility row.
        facility_row = conn.execute(
            sa.text(
                """
                SELECT id FROM facilities
                WHERE organization_id = :org_id AND slug = :slug
                """
            ),
            {"org_id": INTERNAL_ORG_ID, "slug": slug},
        ).fetchone()

        if not facility_row:
            # Should not happen given the INSERT above, but log + skip
            # rather than crash if the row vanished between statements.
            continue

        facility_id = facility_row[0]

        # Reassign Google ads accounts matching the registry's customer_ids.
        # NOTE: organization_google_ads_accounts.customer_id is BigInteger,
        # but the registry stores them as strings. Cast for the IN clause.
        if fm.google_customer_ids:
            customer_id_ints = [int(cid) for cid in fm.google_customer_ids]
            conn.execute(
                sa.text(
                    """
                    UPDATE organization_google_ads_accounts
                    SET facility_id = :facility_id
                    WHERE organization_id = :org_id
                      AND customer_id = ANY(:customer_ids)
                    """
                ),
                {
                    "facility_id": facility_id,
                    "org_id": INTERNAL_ORG_ID,
                    "customer_ids": customer_id_ints,
                },
            )

        # Reassign Meta ads accounts matching the registry's account_ids.
        # organization_meta_ads_accounts.account_id is VARCHAR(50); the
        # registry strings match directly.
        if fm.meta_account_ids:
            conn.execute(
                sa.text(
                    """
                    UPDATE organization_meta_ads_accounts
                    SET facility_id = :facility_id
                    WHERE organization_id = :org_id
                      AND account_id = ANY(:account_ids)
                    """
                ),
                {
                    "facility_id": facility_id,
                    "org_id": INTERNAL_ORG_ID,
                    "account_ids": list(fm.meta_account_ids),
                },
            )


def downgrade() -> None:
    """Best-effort reverse.

    Revert internal's ad-account assignments back to the default
    facility, then delete the seeded facility rows. We identify seeded
    rows by `is_default = false` + matching slugs from the registry,
    so we don't accidentally delete a facility a human admin created
    via the Phase 2b UI.
    """
    from app.core.constants import INTERNAL_ORG_ID
    from app.llm.facility_registry import FACILITY_REGISTRY_DATA

    conn = op.get_bind()

    # Resolve internal's default facility for the revert target.
    default_row = conn.execute(
        sa.text(
            """
            SELECT id FROM facilities
            WHERE organization_id = :org_id AND is_default = true
            """
        ),
        {"org_id": INTERNAL_ORG_ID},
    ).fetchone()
    default_facility_id = default_row[0] if default_row else None

    seeded_slugs: list[str] = []
    for fm in FACILITY_REGISTRY_DATA:
        if not fm.google_customer_ids and not fm.meta_account_ids:
            continue
        seeded_slugs.append(_slugify(fm.canonical_name))

    if default_facility_id and seeded_slugs:
        # Revert ad-account assignments — point any account currently on
        # one of the seeded facilities back to the org default.
        conn.execute(
            sa.text(
                """
                UPDATE organization_google_ads_accounts
                SET facility_id = :default_id
                WHERE facility_id IN (
                    SELECT id FROM facilities
                    WHERE organization_id = :org_id AND slug = ANY(:slugs)
                )
                """
            ),
            {"default_id": default_facility_id, "org_id": INTERNAL_ORG_ID, "slugs": seeded_slugs},
        )
        conn.execute(
            sa.text(
                """
                UPDATE organization_meta_ads_accounts
                SET facility_id = :default_id
                WHERE facility_id IN (
                    SELECT id FROM facilities
                    WHERE organization_id = :org_id AND slug = ANY(:slugs)
                )
                """
            ),
            {"default_id": default_facility_id, "org_id": INTERNAL_ORG_ID, "slugs": seeded_slugs},
        )

    # Delete the seeded facility rows. is_default=false guard prevents
    # accidentally dropping the default facility from 206.
    if seeded_slugs:
        conn.execute(
            sa.text(
                """
                DELETE FROM facilities
                WHERE organization_id = :org_id
                  AND is_default = false
                  AND slug = ANY(:slugs)
                """
            ),
            {"org_id": INTERNAL_ORG_ID, "slugs": seeded_slugs},
        )
