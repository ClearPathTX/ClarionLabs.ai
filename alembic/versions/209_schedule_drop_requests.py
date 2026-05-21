"""Schedule drop requests — rep-initiated, admin-approved slot releases.

Revision ID: 209_schedule_drop_requests
Revises: 208_schedule_template_slot_assigned_user

Policy shift introduced with the weekly cap: reps can no longer release
their own claimed slots. Instead they submit a drop request which an
admin (or rep_admin) reviews. Approval calls the existing unassign path;
denial leaves the slot owned by the rep.

Schema:
  id, organization_id, slot_id, shift_id
  rep_user_id            — the rep submitting the request (slot owner)
  reason                 — optional free-text justification
  status                 — pending | approved | denied | cancelled
  resolved_by_user_id    — admin who handled it (nullable until resolved)
  resolved_at            — set when status moves out of pending
  created_at

Idempotent: CREATE TABLE IF NOT EXISTS + IF NOT EXISTS on the indexes.
"""

from alembic import op


revision = "209_schedule_drop_requests"
down_revision = "208_schedule_template_slot_assigned_user"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_drop_requests (
            id                   VARCHAR(36)  PRIMARY KEY,
            organization_id      VARCHAR(36)  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            slot_id              VARCHAR(36)  NOT NULL REFERENCES schedule_slots(id) ON DELETE CASCADE,
            shift_id             VARCHAR(36)  NOT NULL REFERENCES schedule_shifts(id) ON DELETE CASCADE,
            rep_user_id          INTEGER      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason               TEXT,
            status               VARCHAR(20)  NOT NULL DEFAULT 'pending',
            resolved_by_user_id  INTEGER      REFERENCES users(id) ON DELETE SET NULL,
            resolved_at          TIMESTAMP,
            created_at           TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_drop_requests_org_status "
        "ON schedule_drop_requests (organization_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_drop_requests_slot "
        "ON schedule_drop_requests (slot_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_drop_requests_rep "
        "ON schedule_drop_requests (rep_user_id)"
    )
    # One active (pending) request per (slot, rep) pair — prevents duplicate
    # submissions when a rep mashes the button. Resolved rows are not unique.
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_schedule_drop_requests_active
        ON schedule_drop_requests (slot_id, rep_user_id)
        WHERE status = 'pending'
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS schedule_drop_requests")
