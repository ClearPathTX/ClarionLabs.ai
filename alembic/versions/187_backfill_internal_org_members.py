"""Backfill OrganizationMember rows for internal users created since migration 036

Revision ID: 165_backfill_internal_org_members
Revises: 164_phase8_10_annotations_share
Create Date: 2026-05-11

Migration 036 seeded the ClearPath sentinel organization
(id='00000000-0000-4000-a000-000000000001') and created OrganizationMember
rows for every user that existed at that time. However, the /auth/register
endpoint does not create memberships for new users, so any internal user
created since 036 has no OrganizationMember row.

This blocks the Settings page consolidation: get_tenant_context (and the
SaaS settings endpoints that depend on it) raises 403 for any user without
a membership. Backfilling memberships into the existing sentinel org lets
internal users authenticate against /saas/* endpoints the same way SaaS
users do.

Idempotent — uses WHERE NOT EXISTS so replay is safe (CPTS Backend shares
the alembic_version table). Data tables (organization_id columns) are
already backfilled by 036+038 and have server defaults, so this migration
only touches organization_members.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text
from datetime import datetime


# revision identifiers, used by Alembic.
revision = '165_backfill_internal_org_members'
down_revision = '164_phase8_10_annotations_share'
branch_labels = None
depends_on = None

# Fixed UUID for the ClearPath sentinel organization (seeded in migration 036).
CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'


def upgrade() -> None:
    """Backfill OrganizationMember rows for any internal user that lacks one."""
    conn = op.get_bind()
    now = datetime.utcnow().isoformat()

    # Safety check: the sentinel org row must exist. Migration 036 creates it,
    # so this should always be true in a fully-migrated database. If it's
    # somehow missing, recreate it idempotently rather than crashing.
    existing_org = conn.execute(
        text("SELECT id FROM organizations WHERE id = :org_id"),
        {"org_id": CLEARPATH_ORG_ID},
    ).fetchone()
    if not existing_org:
        conn.execute(text("""
            INSERT INTO organizations (id, name, slug, legal_name, industry, status, created_at, updated_at)
            VALUES (:id, :name, :slug, :legal_name, :industry, :status, :now, :now)
            ON CONFLICT (id) DO NOTHING
        """), {
            "id": CLEARPATH_ORG_ID,
            "name": "ClearPath Solutions",
            "slug": "clearpath-solutions",
            "legal_name": "ClearPath Solutions LLC",
            "industry": "platform_provider",
            "status": "active",
            "now": now,
        })

    # Backfill membership for every user that doesn't have one in the sentinel
    # org. SaaS users on customer orgs already have memberships elsewhere; this
    # adds a sentinel-org membership only when the user has NO membership at
    # all (which is how internal users present after /auth/register).
    #
    # Role mapping mirrors migration 036: admin/clearpath_employee → 'admin',
    # everyone else → 'member'. Internal admins keep admin powers; everyone
    # else gets read-style member access.
    conn.execute(text("""
        INSERT INTO organization_members (id, organization_id, user_id, role, status, created_at)
        SELECT
            gen_random_uuid()::text,
            :org_id,
            u.id,
            CASE
                WHEN u.role IN ('clearpath_employee', 'admin', 'owner') THEN 'admin'
                ELSE 'member'
            END,
            'active',
            :now
        FROM users u
        WHERE NOT EXISTS (
            SELECT 1 FROM organization_members om
            WHERE om.user_id = u.id
        )
    """), {"org_id": CLEARPATH_ORG_ID, "now": now})


def downgrade() -> None:
    """Reversal would require tracking which memberships this migration created
    vs. which existed before. Since 036 + this migration together produce a
    consistent state (everyone has at least the sentinel-org membership), the
    reverse operation would be 'remove sentinel-org memberships', but that
    would also undo 036's work. No-op is the safe choice; users wanting to
    fully roll back should downgrade past 036.
    """
    pass
