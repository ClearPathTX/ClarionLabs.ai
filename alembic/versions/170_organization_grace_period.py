"""Trial grace period: Organization.grace_ends_at + dunning-email idempotency columns.

Revision ID: 170_organization_grace_period
Revises: 169_creative_thumbnail_s3_cache

Adds three columns to `organizations`:

  * ``grace_ends_at`` — when an org transitions ``trialing -> grace_period``,
    this is set to ``trial_ends_at + 7 days``. The state machine in
    ``app/workers/trial_tasks.py`` reads it to decide when to flip the org
    to ``trial_expired`` and the access tier resolver in ``app/core/access.py``
    uses it to gate writes.

  * ``trial_ending_tomorrow_email_at`` and ``grace_final_warning_email_at``
    — last-sent timestamps for the two dunning emails. The
    ``send_dunning_reminders`` Celery task uses them to skip orgs that
    already received that email today, so a manual run + scheduled tick
    in the same UTC day cannot double-send.

This migration was renumbered from 161 to slot after the main-branch
chain that landed migrations 161-169 in parallel. Renumber rather than a
merge migration so the chain stays linear and easier to read.

Existing rows are left at NULL — they're pre-grace-period and will
populate naturally as their trials expire.
"""

from alembic import op
import sqlalchemy as sa


revision = '170_organization_grace_period'
down_revision = '169_creative_thumbnail_s3_cache'
branch_labels = None
depends_on = None


_NEW_COLUMNS = (
    'grace_ends_at',
    'trial_ending_tomorrow_email_at',
    'grace_final_warning_email_at',
)


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('organizations')}

    for col in _NEW_COLUMNS:
        if col not in existing_cols:
            op.add_column(
                'organizations',
                sa.Column(col, sa.DateTime(), nullable=True),
            )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('organizations')}

    for col in _NEW_COLUMNS:
        if col in existing_cols:
            op.drop_column('organizations', col)
