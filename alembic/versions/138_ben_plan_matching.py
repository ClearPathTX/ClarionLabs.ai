"""Add plan-status matcher columns to ben_eligibility_checks (ClickUp 86e12jq67).

When Stedi's 271 returns multiple planStatus[] entries for a member (current
employer plan + terminated prior plans, or separate medical/dental/vision), our
parser historically flipped is_active=True as soon as any entry was Active —
regardless of which plan the facility had entered at check-in. The matcher
resolves the honest status of the entered plan and surfaces any other Active
plans for agent follow-up.

Three new nullable columns back the matcher output:

  - matched_plan_status: "Active" | "Inactive" | "Mixed" | "Unknown" | NULL (legacy rows)
  - matched_plan_details: planDetails string of the matched planStatus entry
  - other_active_plans: JSONB list of other Active plans the member has on file

Forward-only: existing rows keep their pre-matcher is_active / coverage_status
and have NULL for the new columns. No data migration. Facilities re-running
verifications will populate the new columns going forward.

Revision ID: 138_ben_plan_matching
Revises: 137_create_user_preferences
Create Date: 2026-04-24
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '138_ben_plan_matching'
down_revision = '137_create_user_preferences'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}

    if "matched_plan_status" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("matched_plan_status", sa.String(20), nullable=True),
        )
    if "matched_plan_details" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("matched_plan_details", sa.String(255), nullable=True),
        )
    if "other_active_plans" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("other_active_plans", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}

    if "other_active_plans" in existing:
        op.drop_column("ben_eligibility_checks", "other_active_plans")
    if "matched_plan_details" in existing:
        op.drop_column("ben_eligibility_checks", "matched_plan_details")
    if "matched_plan_status" in existing:
        op.drop_column("ben_eligibility_checks", "matched_plan_status")
