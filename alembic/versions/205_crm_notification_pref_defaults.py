"""CRM notification pref defaults: move soft-coded defaults from Python to DB (R7).

Revision ID: 205_crm_notification_pref_defaults
Revises: 204_outbound_email_log

Previously DEFAULT_PREFS in app/services/crm_notification_service.py was the
only source of "what happens when a user has no explicit preference row".
Adding/changing a default required a code deploy. This table makes defaults
queryable + editable, and keeps the Python dict as last-resort fallback so
a stale migration can never break runtime.

Idempotent: ``CREATE TABLE IF NOT EXISTS`` + per-row ``INSERT ... ON CONFLICT
DO NOTHING`` on the unique event_type. Re-running the migration is a no-op.
"""

from alembic import op


revision = "205_crm_notification_pref_defaults"
down_revision = "204_outbound_email_log"
branch_labels = None
depends_on = None


# Mirrors DEFAULT_PREFS in crm_notification_service.py at the time this
# migration was authored. Kept inline (not imported) so this file is
# self-contained and survives future refactors of the service module.
_SEED_ROWS = [
    ("lead_assigned",          True,  False, "A lead is assigned to this user"),
    ("status_changed",         True,  False, "A lead this user owns changes status"),
    ("task_due",               True,  False, "An assigned task hits its due date"),
    ("task_overdue",           True,  True,  "An assigned task passes its due date"),
    ("no_activity",            True,  False, "A lead has had no activity for the staleness window"),
    ("lead_created",           False, False, "A new lead is created in this org"),
    ("note_added",             False, False, "A note is added to a lead this user owns or follows"),
    ("vob_complete",           True,  True,  "A VOB check completes (any outcome)"),
    ("vob_denied",             True,  True,  "A VOB check returns denied"),
    ("vob_assigned",           True,  True,  "A VOB record is claimed/assigned to this user"),
    ("mention",                True,  True,  "Another user @mentions this user in a CRM note"),
    ("admit_pending",          True,  True,  "A lead reaches the admit-pending stage"),
    ("clinical_review",        True,  True,  "A pre-screen is submitted for clinical review"),
    ("clinical_cleared",       True,  True,  "A pre-screen passes clinical review"),
    ("workflow_action",        True,  False, "A workflow rule fires an action on a lead"),
    ("lead_followed_update",   True,  False, "A lead this user follows is updated"),
    ("messenger_message",      True,  True,  "A new message arrives in a lead messenger room"),
    ("vob_sent",               True,  True,  "VOB request sent to insurance"),
    ("vob_in_progress",        True,  True,  "VOB picked up by biller"),
    ("vob_pending_approval",   True,  True,  "VOB awaiting org approval"),
    ("vob_approved",           True,  True,  "VOB approved"),
    ("pitch_note_complete",    True,  True,  "Pitch note completed on a lead"),
    ("refer_out",              True,  True,  "Lead referred out to a partner"),
    ("admit_alert",            True,  False, "Admit alert (welcome letter / admin alert sent via templates)"),
]


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS crm_notification_pref_defaults (
            event_type      VARCHAR(64)  PRIMARY KEY,
            in_app_enabled  BOOLEAN      NOT NULL DEFAULT TRUE,
            email_enabled   BOOLEAN      NOT NULL DEFAULT FALSE,
            description     TEXT,
            created_at      TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc'),
            updated_at      TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )

    # Seed — idempotent. ON CONFLICT DO NOTHING so re-running won't clobber
    # any hand-edits operators may have made in production.
    for event_type, in_app, email, desc in _SEED_ROWS:
        op.execute(
            f"""
            INSERT INTO crm_notification_pref_defaults (event_type, in_app_enabled, email_enabled, description)
            VALUES ('{event_type}', {str(in_app).upper()}, {str(email).upper()}, '{desc.replace("'", "''")}')
            ON CONFLICT (event_type) DO NOTHING
            """
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS crm_notification_pref_defaults")
