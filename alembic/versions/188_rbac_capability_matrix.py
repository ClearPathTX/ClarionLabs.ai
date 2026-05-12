"""RBAC capability matrix — catalog + role defaults + per-group overrides

Revision ID: 188_rbac_capability_matrix
Revises: 187_backfill_internal_org_members
Create Date: 2026-05-11

Creates three tables driving the editable RBAC matrix on the User Groups
settings page:

  - capabilities                          : the catalog (global; one row
                                            per capability key)
  - role_capabilities                     : per-org override of role
                                            defaults (admin / editor / viewer)
  - user_group_capability_overrides       : per-group override on top of
                                            role defaults

Idempotent — every CREATE is guarded with `if 'tbl' not in existing_tables`
so this migration can replay safely in the shared alembic_version context
(CPTS Backend shares this DB).

The seed phase inserts every capability from `app.core.capability_catalog`.
Re-running the migration after new capabilities are added to the catalog
will INSERT the new ones (ON CONFLICT DO NOTHING) without disturbing
existing rows or admin overrides.

role_capabilities does NOT get pre-seeded for every org × role × cap row.
That would lock the matrix at first run and break idempotency. Instead the
matrix endpoint lazy-falls-back to the in-code ROLE_DEFAULTS when no row
exists, and PUTs upsert. This keeps the table small (only customized cells
are stored) and replay-safe.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '188_rbac_capability_matrix'
down_revision = '187_backfill_internal_org_members'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    existing = set(insp.get_table_names())

    # --- capabilities (global catalog) ---
    if 'capabilities' not in existing:
        op.create_table(
            'capabilities',
            sa.Column('key', sa.String(length=80), primary_key=True),
            sa.Column('category', sa.String(length=40), nullable=False, index=True),
            sa.Column('label', sa.String(length=160), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    # --- role_capabilities (per-org role overrides) ---
    if 'role_capabilities' not in existing:
        op.create_table(
            'role_capabilities',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column(
                'organization_id', sa.String(length=36),
                sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column('role', sa.String(length=20), nullable=False),
            sa.Column(
                'capability_key', sa.String(length=80),
                sa.ForeignKey('capabilities.key', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column('allowed', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint(
                'organization_id', 'role', 'capability_key',
                name='uq_role_capability',
            ),
        )

    # --- user_group_capability_overrides ---
    if 'user_group_capability_overrides' not in existing:
        op.create_table(
            'user_group_capability_overrides',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column(
                'organization_id', sa.String(length=36),
                sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column(
                'user_group_id', sa.String(length=36),
                sa.ForeignKey('organization_user_groups.id', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column(
                'capability_key', sa.String(length=80),
                sa.ForeignKey('capabilities.key', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column('allowed', sa.Boolean(), nullable=False),
            sa.Column(
                'created_by_user_id', sa.Integer(),
                sa.ForeignKey('users.id', ondelete='SET NULL'),
                nullable=True,
            ),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint(
                'organization_id', 'user_group_id', 'capability_key',
                name='uq_user_group_capability_override',
            ),
        )

    # --- seed capabilities from the in-code catalog ---
    # ON CONFLICT DO NOTHING so re-runs are no-ops AND so a future migration
    # that adds a new capability picks it up by re-invoking this upgrade
    # (we keep the seed in this migration's body for simplicity; if the
    # catalog grows substantially, split it into a follow-up data migration).
    from app.core.capability_catalog import CAPABILITIES

    if CAPABILITIES:
        capability_rows = [
            {
                'key': c.key,
                'category': c.category,
                'label': c.label,
                'description': c.description,
            }
            for c in CAPABILITIES
        ]
        # Use raw SQL so we can ON CONFLICT DO NOTHING portably.
        bind.execute(
            sa.text(
                "INSERT INTO capabilities (key, category, label, description) "
                "VALUES (:key, :category, :label, :description) "
                "ON CONFLICT (key) DO NOTHING"
            ),
            capability_rows,
        )


def downgrade():
    op.drop_table('user_group_capability_overrides')
    op.drop_table('role_capabilities')
    op.drop_table('capabilities')
