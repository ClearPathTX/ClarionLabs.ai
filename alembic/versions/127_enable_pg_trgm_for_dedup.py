"""Enable pg_trgm extension and add trigram GIN indexes for duplicate detection.

Revision ID: 127_pg_trgm_dedup
Revises: 126_custom_field_defs
"""
from alembic import op

revision = '127_pg_trgm_dedup'
down_revision = '126_custom_field_defs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # Trigram indexes for fuzzy name matching (dedup)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_enhancement_name_trgm "
        "ON crm_enhancement USING gin (contact_name gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_contacts_first_name_trgm "
        "ON crm_contacts USING gin (first_name gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_contacts_last_name_trgm "
        "ON crm_contacts USING gin (last_name gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_accounts_name_trgm "
        "ON crm_accounts USING gin (name gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_crm_accounts_name_trgm")
    op.execute("DROP INDEX IF EXISTS ix_crm_contacts_last_name_trgm")
    op.execute("DROP INDEX IF EXISTS ix_crm_contacts_first_name_trgm")
    op.execute("DROP INDEX IF EXISTS ix_crm_enhancement_name_trgm")
