"""Add prospector folders, custom columns tables and missing prospect columns

Revision ID: 101_add_prospector_folders_and_custom_columns
Revises: 100_add_good_call_chunks
Create Date: 2026-03-30

Creates tables that were defined in the ORM but never had a CREATE TABLE migration:
- prospector_folders
- prospector_folder_assignments
- prospector_custom_columns
- prospector_custom_column_values

Also adds columns to prospects that are in the ORM but may be missing from prod:
- organization_id
- user_id
- is_saved
- saved_at
- phone_hash
- name_hash

All operations are idempotent (checks existence before acting).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects.postgresql import JSONB

revision = "101_add_prospector_folders_and_custom_columns"
down_revision = "102_add_lead_source_mappings_and_saved_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # =========================================================================
    # 1. Add missing columns to prospects table
    # =========================================================================
    if "prospects" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("prospects")}

        if "organization_id" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column(
                    "organization_id",
                    sa.String(36),
                    nullable=False,
                    server_default="00000000-0000-4000-a000-000000000001",
                ),
            )
            op.create_index("ix_prospects_organization_id", "prospects", ["organization_id"])

        if "user_id" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column("user_id", sa.Integer(), nullable=True),
            )
            op.create_index("ix_prospects_user_id", "prospects", ["user_id"])

        if "is_saved" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column("is_saved", sa.Boolean(), nullable=True, server_default="false"),
            )
            op.create_index("ix_prospects_is_saved", "prospects", ["is_saved"])

        if "saved_at" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column("saved_at", sa.DateTime(), nullable=True),
            )

        if "phone_hash" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column("phone_hash", sa.String(64), nullable=True),
            )

        if "name_hash" not in existing_cols:
            op.add_column(
                "prospects",
                sa.Column("name_hash", sa.String(64), nullable=True),
            )

        # Make search_id nullable if it isn't already (website-imported leads have no search)
        if "search_id" in existing_cols:
            op.alter_column("prospects", "search_id", nullable=True)

    # =========================================================================
    # 1b. Add missing organization_id to contacts and assessments tables
    # =========================================================================
    for table in ("contacts", "assessments"):
        if table in existing_tables:
            existing_cols = {c["name"] for c in inspector.get_columns(table)}
            if "organization_id" not in existing_cols:
                op.add_column(
                    table,
                    sa.Column(
                        "organization_id",
                        sa.String(36),
                        nullable=False,
                        server_default="00000000-0000-4000-a000-000000000001",
                    ),
                )
                op.create_index(
                    f"ix_{table}_organization_id", table, ["organization_id"]
                )

    # =========================================================================
    # 2. Create prospector_custom_columns
    # =========================================================================
    if "prospector_custom_columns" not in existing_tables:
        op.create_table(
            "prospector_custom_columns",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "organization_id",
                sa.String(36),
                nullable=False,
                server_default="00000000-0000-4000-a000-000000000001",
            ),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("column_order", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", "name", name="uq_user_column_name"),
        )
        op.create_index("ix_prospector_custom_columns_id", "prospector_custom_columns", ["id"])
        op.create_index(
            "ix_prospector_custom_columns_organization_id",
            "prospector_custom_columns",
            ["organization_id"],
        )
        op.create_index(
            "ix_prospector_custom_columns_user_id",
            "prospector_custom_columns",
            ["user_id"],
        )

    # =========================================================================
    # 3. Create prospector_custom_column_values
    # =========================================================================
    if "prospector_custom_column_values" not in existing_tables:
        op.create_table(
            "prospector_custom_column_values",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "organization_id",
                sa.String(36),
                nullable=False,
                server_default="00000000-0000-4000-a000-000000000001",
            ),
            sa.Column("column_id", sa.Integer(), nullable=False),
            sa.Column("prospect_id", sa.Integer(), nullable=False),
            sa.Column("value", sa.Text(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(
                ["column_id"], ["prospector_custom_columns.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("column_id", "prospect_id", name="uq_column_prospect"),
        )
        op.create_index(
            "ix_prospector_custom_column_values_id", "prospector_custom_column_values", ["id"]
        )
        op.create_index(
            "ix_prospector_custom_column_values_organization_id",
            "prospector_custom_column_values",
            ["organization_id"],
        )
        op.create_index(
            "ix_prospector_custom_column_values_column_id",
            "prospector_custom_column_values",
            ["column_id"],
        )
        op.create_index(
            "ix_prospector_custom_column_values_prospect_id",
            "prospector_custom_column_values",
            ["prospect_id"],
        )

    # =========================================================================
    # 4. Create prospector_folders
    # =========================================================================
    if "prospector_folders" not in existing_tables:
        op.create_table(
            "prospector_folders",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "organization_id",
                sa.String(36),
                nullable=False,
                server_default="00000000-0000-4000-a000-000000000001",
            ),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("color", sa.String(20), nullable=True, server_default="gray"),
            sa.Column("folder_order", sa.Integer(), nullable=True, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", "name", name="uq_user_folder_name"),
        )
        op.create_index("ix_prospector_folders_id", "prospector_folders", ["id"])
        op.create_index(
            "ix_prospector_folders_organization_id",
            "prospector_folders",
            ["organization_id"],
        )
        op.create_index("ix_prospector_folders_user_id", "prospector_folders", ["user_id"])

    # =========================================================================
    # 5. Create prospector_folder_assignments
    # =========================================================================
    if "prospector_folder_assignments" not in existing_tables:
        op.create_table(
            "prospector_folder_assignments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(
                "organization_id",
                sa.String(36),
                nullable=False,
                server_default="00000000-0000-4000-a000-000000000001",
            ),
            sa.Column("folder_id", sa.Integer(), nullable=False),
            sa.Column("prospect_id", sa.Integer(), nullable=False),
            sa.Column("added_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(
                ["folder_id"], ["prospector_folders.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("folder_id", "prospect_id", name="uq_folder_prospect"),
        )
        op.create_index(
            "ix_prospector_folder_assignments_id", "prospector_folder_assignments", ["id"]
        )
        op.create_index(
            "ix_prospector_folder_assignments_organization_id",
            "prospector_folder_assignments",
            ["organization_id"],
        )
        op.create_index(
            "ix_prospector_folder_assignments_folder_id",
            "prospector_folder_assignments",
            ["folder_id"],
        )
        op.create_index(
            "ix_prospector_folder_assignments_prospect_id",
            "prospector_folder_assignments",
            ["prospect_id"],
        )

    # =========================================================================
    # 6. Enable RLS on new tables (match pattern from migration 042)
    # =========================================================================
    new_tables = [
        "prospector_custom_columns",
        "prospector_custom_column_values",
        "prospector_folders",
        "prospector_folder_assignments",
    ]
    for table in new_tables:
        if table in existing_tables:
            continue  # only new tables need RLS set up
        bind.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        bind.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        bind.execute(
            text(
                f"""
                CREATE POLICY org_isolation_{table}
                ON {table}
                USING (organization_id = current_setting('app.current_org_id', TRUE))
            """
            )
        )
        bind.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_user"))
        bind.execute(text(f"GRANT USAGE, SELECT ON SEQUENCE {table}_id_seq TO app_user"))


def downgrade() -> None:
    op.drop_table("prospector_folder_assignments")
    op.drop_table("prospector_folders")
    op.drop_table("prospector_custom_column_values")
    op.drop_table("prospector_custom_columns")
