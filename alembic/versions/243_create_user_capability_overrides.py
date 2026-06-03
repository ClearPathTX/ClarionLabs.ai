"""Create user_capability_overrides table (per-user RBAC grants).

Highest-precedence capability layer below owner. Lets an admin grant or deny a
single capability to one individual user — e.g. give a rep `synth_report.view`
without changing their role or creating a one-person user group. Mirrors
`user_group_capability_overrides` but scoped to a user_id.

Resolution order at read time (app/core/capability_gate.effective_capability):
    owner → user override → group override → per-org role override → in-code default

Revision ID: 243_create_user_capability_overrides
Revises: 242_rls_my_facilities_list
Create Date: 2026-06-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision: str = "243_create_user_capability_overrides"
down_revision: Union[str, None] = "242_rls_my_facilities_list"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "user_capability_overrides" in set(inspector.get_table_names()):
        return

    op.create_table(
        "user_capability_overrides",
        sa.Column(
            "id",
            sa.String(36),
            primary_key=True,
            server_default=text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "capability_key",
            sa.String(80),
            sa.ForeignKey("capabilities.key", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "user_id",
            "capability_key",
            name="uq_user_capability_override",
        ),
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "user_capability_overrides" in set(inspector.get_table_names()):
        op.drop_table("user_capability_overrides")
