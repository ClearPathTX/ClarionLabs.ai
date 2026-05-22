"""Merge revision — resolve EC opt-in + schedule branched heads.

Revision ID: 211_merge_ec_optin_and_schedule
Revises: ('210_schedule_slot_clock_times', '198_ec_email_opt_in')

Background:
  `main` heads at `206_organization_email_settings`. Schedule chains off
  it at 207 → 210. A parallel sibling of 197, `198_ec_email_opt_in`, adds
  two booleans to `crm_enhancement` for emergency-contact email opt-in
  (used by the admit-trigger orchestrator in
  `app/services/crm_email_template_service.py`).

This empty migration is the merge node that reunites the two heads so
alembic can `upgrade head` cleanly in production. No DDL — alembic just
records the new revision row.
"""

from alembic import op  # noqa: F401 — required for alembic discovery


revision = "211_merge_ec_optin_and_schedule"
down_revision = ("210_schedule_slot_clock_times", "198_ec_email_opt_in")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
