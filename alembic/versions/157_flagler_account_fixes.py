"""Fix Flagler account state: correct org tier, deactivate ghost orgs, fix user org_id.

Revision ID: 157_flagler_account_fixes
Revises: 156_add_crm_import_jobs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '157_flagler_account_fixes'
down_revision = '156_add_crm_import_jobs'
branch_labels = None
depends_on = None

FLAGLER_ORG_ID = '5ceb1ed5-5dbb-4523-af57-df6c61a32806'
GHOST_ORG_IDS = [
    '70b43d8c-ca2d-4818-8d29-b2f42410f70c',  # Flagler Test
    'cf436d1f-fe96-4a84-a15e-7530d8eb6b90',  # Flagler Health and Wellness LLC
]
FLAGLER_USER_ID = 82


def upgrade():
    conn = op.get_bind()

    # 1. Upgrade active Flagler org from 'internal' to 'professional'
    conn.execute(text("""
        UPDATE organizations
        SET subscription_tier = 'professional',
            updated_at = NOW()
        WHERE id = :org_id
          AND subscription_tier != 'professional'
    """), {"org_id": FLAGLER_ORG_ID})

    # 2. Deactivate ghost orgs (no members, no data — safe to set inactive)
    for ghost_id in GHOST_ORG_IDS:
        conn.execute(text("""
            UPDATE organizations
            SET status = 'inactive',
                updated_at = NOW()
            WHERE id = :org_id
              AND status != 'inactive'
        """), {"org_id": ghost_id})

    # 3. Set users.organization_id for onboarding@flagler.com to the active org
    #    (cosmetic fix — auth uses organization_members, but some code paths read this column)
    conn.execute(text("""
        UPDATE users
        SET organization_id = :org_id
        WHERE id = :user_id
          AND (organization_id IS NULL OR organization_id::text != :org_id)
    """), {"org_id": FLAGLER_ORG_ID, "user_id": FLAGLER_USER_ID})


def downgrade():
    conn = op.get_bind()

    # Revert org tier
    conn.execute(text("""
        UPDATE organizations
        SET subscription_tier = 'internal', updated_at = NOW()
        WHERE id = :org_id
    """), {"org_id": FLAGLER_ORG_ID})

    # Re-activate ghost orgs
    for ghost_id in GHOST_ORG_IDS:
        conn.execute(text("""
            UPDATE organizations
            SET status = 'active', updated_at = NOW()
            WHERE id = :org_id
        """), {"org_id": ghost_id})

    # Clear user org_id
    conn.execute(text("""
        UPDATE users SET organization_id = NULL WHERE id = :user_id
    """), {"user_id": FLAGLER_USER_ID})
