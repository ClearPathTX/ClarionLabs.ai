"""Add Organization.grace_ends_at for trial grace-period tracking.

Revision ID: 161_organization_grace_period
Revises: 160_meta_form_created_time

Trial dunning ladder: trialing -> grace_period -> trial_expired.
`grace_ends_at` is set when an org transitions trialing -> grace_period
(seven days after `trial_ends_at`). The state machine in
`app/workers/trial_tasks.py` reads this to decide when to flip the org to
`trial_expired`. Existing rows are left at NULL — they're pre-grace-period
and will populate naturally as their trials expire.

`subscription_status` stays a free-form String(50). Adding `'grace_period'`
to the allowed values is documentation-only (no DB-level constraint exists
to update); the column comment in `app/models/sqlalchemy_models.py` is
refreshed in the same change set.
"""

from alembic import op
import sqlalchemy as sa


revision = '161_organization_grace_period'
down_revision = '160_meta_form_created_time'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('organizations')}

    if 'grace_ends_at' not in existing_cols:
        op.add_column(
            'organizations',
            sa.Column('grace_ends_at', sa.DateTime(), nullable=True),
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('organizations')}

    if 'grace_ends_at' in existing_cols:
        op.drop_column('organizations', 'grace_ends_at')
