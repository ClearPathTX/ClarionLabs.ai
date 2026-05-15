"""Add admitted_at timestamp to crm_enhancement.

Revision ID: 177_add_admitted_at_column
Revises: 176_vob_parsed_pdf_data

Tracks WHEN a lead was marked admitted, separate from updated_at which
changes on any field edit. Backfills from date_of_commitment or updated_at
for existing admitted leads.
"""

from alembic import op
import sqlalchemy as sa

revision = "177_add_admitted_at_column"
down_revision = "176_vob_parsed_pdf_data"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    # Idempotent: check if column already exists
    result = conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'crm_enhancement' AND column_name = 'admitted_at'"
    ))
    if result.fetchone() is None:
        op.add_column('crm_enhancement', sa.Column('admitted_at', sa.DateTime, nullable=True))

        # Backfill: use date_of_commitment if set, otherwise updated_at
        conn.execute(sa.text(
            "UPDATE crm_enhancement "
            "SET admitted_at = COALESCE(date_of_commitment, updated_at) "
            "WHERE admitted = true AND admitted_at IS NULL"
        ))

        # Index for quota/analytics queries
        op.create_index(
            'ix_crm_org_admitted_at',
            'crm_enhancement',
            ['organization_id', 'admitted_at'],
            postgresql_where=sa.text("admitted = true AND (is_deleted = false OR is_deleted IS NULL)"),
        )


def downgrade():
    op.drop_index('ix_crm_org_admitted_at', table_name='crm_enhancement')
    op.drop_column('crm_enhancement', 'admitted_at')
