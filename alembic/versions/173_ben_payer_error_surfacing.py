"""Add payer AAA-error surfacing columns to ben_eligibility_checks.

Stedi/payers return AAA-class errors (X12 271 Loop 2100) when a 270 lookup is
rejected — common codes seen in prod over 21 days:

  72 (28×) Invalid/Missing Subscriber/Insured ID
  73 (16×) Invalid/Missing Subscriber/Insured Name
  71 ( 6×) Patient Birth Date Does Not Match
  75 ( 6×) Subscriber/Insured Not Found
  42, 43, 51, 65, 80 — provider, payer-down, name-format issues

Today the AAA payload is buried in the encrypted response_payload but never
parsed or shown to the agent. Verifications surface as a generic amber NEEDS
FOLLOW-UP, leaving the agent to guess what's wrong. These columns surface the
extracted error so the UI can render an explicit "PAYER REJECTED" pill + banner
with Stedi's resolution hint.

  - payer_error_code: AAA code (e.g. "75")
  - payer_error_description: raw AAA description
  - payer_error_resolution: Stedi's possibleResolutions text
  - payer_error_location: 'top' | 'subscriber' | 'payer'

Forward-only, all nullable. Existing rows stay as-is. coverage_status='Payer
Rejected' is the new sentinel value the parser sets when payer_error_code is
non-null.

Revision ID: 173_ben_payer_error_surfacing
Revises: 172_opportunity_contact_roles
Create Date: 2026-05-07
"""

from alembic import op
import sqlalchemy as sa


revision = '173_ben_payer_error_surfacing'
down_revision = '172_opportunity_contact_roles'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}

    if "payer_error_code" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("payer_error_code", sa.String(20), nullable=True),
        )
    if "payer_error_description" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("payer_error_description", sa.Text(), nullable=True),
        )
    if "payer_error_resolution" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("payer_error_resolution", sa.Text(), nullable=True),
        )
    if "payer_error_location" not in existing:
        op.add_column(
            "ben_eligibility_checks",
            sa.Column("payer_error_location", sa.String(20), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = {c["name"] for c in inspector.get_columns("ben_eligibility_checks")}

    if "payer_error_location" in existing:
        op.drop_column("ben_eligibility_checks", "payer_error_location")
    if "payer_error_resolution" in existing:
        op.drop_column("ben_eligibility_checks", "payer_error_resolution")
    if "payer_error_description" in existing:
        op.drop_column("ben_eligibility_checks", "payer_error_description")
    if "payer_error_code" in existing:
        op.drop_column("ben_eligibility_checks", "payer_error_code")
