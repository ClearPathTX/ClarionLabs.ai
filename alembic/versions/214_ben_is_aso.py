"""Add is_aso column to ben_eligibility_checks.

Revision ID: 214_ben_is_aso
Revises: 213_ben_provider_affiliation_status

ASO (Administrative Services Only) detection flag. Set true when a check
matches the thin-Active pattern characteristic of self-insured trust plans:
the carrier confirms eligibility + network but won't surface benefit terms
because the trust's SPD owns them. See app/services/stedi_service.py
`_detect_aso_thin_pattern` for the detection rules.

Filterable index so the verification list can segment ASO checks (where
agents need to dial the trust's customer-service line) from regular
fully-insured checks (where benefit detail is in the 271).
"""

from alembic import op
import sqlalchemy as sa


revision = "214_ben_is_aso"
down_revision = "213_ben_provider_affiliation_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}
    if "is_aso" not in existing_columns:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("is_aso", sa.Boolean(), nullable=True),
        )

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("ben_eligibility_checks")}
    if "ix_ben_check_is_aso" not in existing_indexes:
        op.create_index(
            "ix_ben_check_is_aso",
            "ben_eligibility_checks",
            ["is_aso"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("ben_eligibility_checks")}
    if "ix_ben_check_is_aso" in existing_indexes:
        op.drop_index("ix_ben_check_is_aso", table_name="ben_eligibility_checks")

    existing_columns = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}
    if "is_aso" in existing_columns:
        op.drop_column("ben_eligibility_checks", "is_aso")
