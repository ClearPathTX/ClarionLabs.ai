"""Add administered_by fields to ben_eligibility_checks.

Captures the delegated plan administrator (e.g. BlueCard home plan) from
the 271 response's benefitsRelatedEntity where entityIdentifier is
'Party Performing Verification'. Previously this data was silently dropped.

Revision ID: 094_add_ben_administered_by
Revises: 093_add_org_meta_leads_and_pages
Create Date: 2026-03-20
"""

from alembic import op
import sqlalchemy as sa

revision = "094_add_ben_administered_by"
down_revision = "093_add_org_meta_leads_and_pages"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    columns = [c["name"] for c in inspector.get_columns("ben_eligibility_checks")]

    if "administered_by_name" not in columns:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("administered_by_name", sa.String(255), nullable=True),
        )
    if "administered_by_id" not in columns:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("administered_by_id", sa.String(50), nullable=True),
        )


def downgrade():
    op.drop_column("ben_eligibility_checks", "administered_by_id")
    op.drop_column("ben_eligibility_checks", "administered_by_name")
