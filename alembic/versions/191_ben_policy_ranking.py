"""Add policy_ranking column to ben_eligibility_checks.

Revision ID: 191_ben_policy_ranking
Revises: 190_widen_search_term_rec_campaign_id

Internal placement-friendliness ranking attached to verifications by
rep_admin users. Allowed values: tier_1..tier_5 (NULL = unranked).
"""

from alembic import op
import sqlalchemy as sa


revision = "191_ben_policy_ranking"
down_revision = "190_widen_search_term_rec_campaign_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}
    if "policy_ranking" not in existing_columns:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("policy_ranking", sa.String(10), nullable=True),
        )

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("ben_eligibility_checks")}
    if "ix_ben_check_policy_ranking" not in existing_indexes:
        op.create_index(
            "ix_ben_check_policy_ranking",
            "ben_eligibility_checks",
            ["policy_ranking"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("ben_eligibility_checks")}
    if "ix_ben_check_policy_ranking" in existing_indexes:
        op.drop_index("ix_ben_check_policy_ranking", table_name="ben_eligibility_checks")

    existing_columns = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}
    if "policy_ranking" in existing_columns:
        op.drop_column("ben_eligibility_checks", "policy_ranking")
