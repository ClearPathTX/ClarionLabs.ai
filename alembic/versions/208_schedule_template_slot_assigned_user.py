"""Schedule template slots — add assigned_user_id for pre-assigned templates.

Revision ID: 208_schedule_template_slot_assigned_user
Revises: 207_schedule_module

Templates can now carry a per-slot "always this rep" assignment. When the
template materializes into a `schedule_shift`, slots with a non-null
`assigned_user_id` are created with status='assigned' instead of 'open',
and the rep is set as the slot's owner.

Backwards-compatible: column is nullable, default null. Existing templates
keep the open-claim materialization behavior. CPTS Backend can replay
this migration safely — the operation is idempotent.
"""

from alembic import op


revision = "208_schedule_template_slot_assigned_user"
down_revision = "207_schedule_module"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE schedule_template_slots
        ADD COLUMN IF NOT EXISTS assigned_user_id INTEGER
        REFERENCES users(id) ON DELETE SET NULL
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_template_slots_assigned_user "
        "ON schedule_template_slots (assigned_user_id) "
        "WHERE assigned_user_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_schedule_template_slots_assigned_user")
    op.execute("ALTER TABLE schedule_template_slots DROP COLUMN IF EXISTS assigned_user_id")
