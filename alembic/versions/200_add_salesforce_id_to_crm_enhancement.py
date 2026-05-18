"""Add salesforce_id to crm_enhancement for SF historical-data import idempotency.

Revision ID: 200_add_salesforce_id_to_crm_enhancement
Revises: 199_baa_clickthrough_and_posture
Create Date: 2026-05-15

Adds a nullable salesforce_id column to crm_enhancement so the Flagler
historical-data transfer script (and any future SF import) can UPSERT
by (organization_id, salesforce_id) instead of fuzzy phone/email matching.

  - crm_enhancement.salesforce_id VARCHAR(18)   nullable
  - uq_crm_enhancement_org_sf_id                partial unique index
                                                 (organization_id, salesforce_id)
                                                 WHERE salesforce_id IS NOT NULL
  - ix_crm_enhancement_sf_id                    plain lookup index
                                                 WHERE salesforce_id IS NOT NULL

Idempotent: CPTS shares this DB. Partial unique is Postgres-only;
under SQLite (tests) we create a non-partial unique constraint via
SQLAlchemy's UniqueConstraint mirror in the model.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "200_add_salesforce_id_to_crm_enhancement"
down_revision = "199_baa_clickthrough_and_posture"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "crm_enhancement" not in insp.get_table_names():
        # crm_enhancement absent (e.g. fresh test DB before earlier migrations
        # have run that table into existence). Nothing to do.
        return

    existing_cols = {c["name"] for c in insp.get_columns("crm_enhancement")}
    if "salesforce_id" not in existing_cols:
        if dialect == "postgresql":
            op.execute(
                "ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
                "salesforce_id VARCHAR(18)"
            )
        else:
            op.add_column(
                "crm_enhancement",
                sa.Column("salesforce_id", sa.String(length=18), nullable=True),
            )

    existing_indexes = {ix["name"] for ix in insp.get_indexes("crm_enhancement")}

    if dialect == "postgresql":
        # Partial unique: ignores rows without salesforce_id (manually created
        # prospects), enforces uniqueness only on imported rows.
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_crm_enhancement_org_sf_id "
            "ON crm_enhancement(organization_id, salesforce_id) "
            "WHERE salesforce_id IS NOT NULL"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_crm_enhancement_sf_id "
            "ON crm_enhancement(salesforce_id) WHERE salesforce_id IS NOT NULL"
        )
    else:
        # SQLite path (tests only): regular indexes; uniqueness is enforced
        # at the app layer for non-Postgres dialects.
        if "ix_crm_enhancement_sf_id" not in existing_indexes:
            op.create_index(
                "ix_crm_enhancement_sf_id",
                "crm_enhancement",
                ["salesforce_id"],
            )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "crm_enhancement" not in insp.get_table_names():
        return

    if dialect == "postgresql":
        op.execute("DROP INDEX IF EXISTS uq_crm_enhancement_org_sf_id")
        op.execute("DROP INDEX IF EXISTS ix_crm_enhancement_sf_id")
        op.execute("ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS salesforce_id")
    else:
        existing_indexes = {ix["name"] for ix in insp.get_indexes("crm_enhancement")}
        if "ix_crm_enhancement_sf_id" in existing_indexes:
            op.drop_index("ix_crm_enhancement_sf_id", "crm_enhancement")
        existing_cols = {c["name"] for c in insp.get_columns("crm_enhancement")}
        if "salesforce_id" in existing_cols:
            op.drop_column("crm_enhancement", "salesforce_id")
