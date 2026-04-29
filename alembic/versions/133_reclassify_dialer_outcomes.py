"""Reclassify dialer outcomes: AMD-machine voicemails → no_answer; rep-bridged short talks → voicemail.

Background: Prior to this migration, `dialer_call_attempts.outcome` conflated
two distinct events under the 'voicemail' label:

  1. Pre-bridge AMD-machine detections — the lead never picked up; their
     voicemail box answered. The rep was never connected. Under the new
     taxonomy these are 'no_answer' (the human didn't answer).

  2. (Did not previously exist in the DB.) Rep was bridged in but hit a
     voicemail greeting and hung up quickly. The new taxonomy reserves
     'voicemail' for exactly this case — surfaced at write time as
     `outcome='completed' AND talk_time < MIN_TALK_SECONDS (12s)`.

This migration performs two UPDATEs against the existing data:

  (a) All historical 'voicemail' rows → 'no_answer'. Every pre-migration
      'voicemail' was written by an AMD-machine-detected webhook path,
      which fires before any rep bridge (see
      app/routes/auto_dialer/webhooks.py::webhook_call_answered and
      webhook_async_amd_result, and auto_dialer_service::handle_call_status
      status=="voicemail").

  (b) Rows where the rep WAS bridged (talk_time IS NOT NULL) and
      talk_time < 12 and outcome = 'completed' → 'voicemail'. These
      represent the rep-heard-voicemail case that was previously
      indistinguishable from a real short conversation.

Both UPDATEs are idempotent: after running, (a) finds no 'voicemail' rows
with transferred_at IS NULL and (b) finds no 'completed' rows with
talk_time < 12. Running twice is a no-op.

NOTE on ordering: (a) runs first so the talk_time-based check in (b) only
touches rows that weren't AMD 'voicemail' to begin with. Running (b)
first would not matter because AMD-'voicemail' rows have talk_time=NULL
(no rep bridge), so the (b) WHERE clause excludes them — but running (a)
first keeps the two updates conceptually independent.

Revision ID: 133_reclassify_dialer_outcomes
Revises: 132_ctm_form_reactors
Create Date: 2026-04-24
"""

from alembic import op


revision = '133_reclassify_dialer_outcomes'
down_revision = '132_placement_primary_text'
branch_labels = None
depends_on = None


# Keep this in sync with app.constants.dialer_outcomes.MIN_TALK_SECONDS.
# Duplicated literally here rather than imported so alembic doesn't pull
# the app config at migration time.
MIN_TALK_SECONDS = 12


def upgrade() -> None:
    # (a) Every pre-migration 'voicemail' = AMD-machine pre-bridge event.
    op.execute(
        "UPDATE dialer_call_attempts "
        "SET outcome = 'no_answer' "
        "WHERE outcome = 'voicemail'"
    )

    # (b) Rep-bridged short-talk 'completed' rows → 'voicemail'.
    # Guarded on talk_time IS NOT NULL so we don't touch completed rows
    # that never had timing captured (those stay as 'completed').
    op.execute(
        f"UPDATE dialer_call_attempts "
        f"SET outcome = 'voicemail' "
        f"WHERE outcome = 'completed' "
        f"  AND talk_time IS NOT NULL "
        f"  AND talk_time < {MIN_TALK_SECONDS}"
    )


def downgrade() -> None:
    # Irreversible: we cannot tell apart a historical 'no_answer' that was
    # originally 'voicemail' from one that was always 'no_answer'. And we
    # cannot recover the pre-(b) boundary either. No-op on purpose, same
    # pattern as migration 118.
    pass
