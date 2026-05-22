"""BAA click-through + posture: nullable s3_key, partial-unique current doc,
posture items table.

Revision ID: 199_baa_clickthrough_and_posture
Revises: 198_billing_legacy_backfill
Create Date: 2026-05-15

Closes out the BAA settings page by enabling click-through acceptance:

  - baa_posture_items                 : promoted from hardcoded constant; lets
                                        legal/compliance update controls
                                        without a code deploy.
  - baa_documents.s3_key (loosen)     : nullable. Click-through has no S3 PDF;
                                        the DB row + baa_signatories IS the
                                        executed instrument.
  - uq_baa_one_current_per_org        : partial unique index — at most one
                                        is_current=true BAADocument per org.
                                        Postgres-only (skipped under SQLite).

Idempotent guards throughout — CPTS shares this DB.
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "199_baa_clickthrough_and_posture"
down_revision = "198_billing_legacy_backfill"
branch_labels = None
depends_on = None


# Seed mirrors the POSTURE_CHECKLIST constant that's lived in
# app/routes/saas_baa_api.py since migration 189. After 199, the constant
# remains as a fallback for empty DBs but the DB is the source of truth.
POSTURE_SEED = [
    ("Encryption at rest",         "AES-256 (AWS KMS)",                    "shield",     10),
    ("Encryption in transit",      "TLS 1.3 · mTLS for internal",          "shield",     20),
    ("PHI storage region",         "us-east-1 only · no replication",      "settings",   30),
    ("Audit log retention",        "7 years · immutable",                  "activity",   40),
    ("Access controls",            "RBAC + SCIM enforced",                 "user_group", 50),
    ("Breach notification SLA",    "24h · primary & secondary contacts",   "alert",      60),
    ("Sub-processor disclosures",  "6 listed · last reviewed Apr 2026",    "eye",        70),
    ("Penetration test",           "Q1 2026 · NCC Group · clean",          "check",      80),
]


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name
    existing = set(insp.get_table_names())

    # 1. baa_posture_items
    if "baa_posture_items" not in existing:
        op.create_table(
            "baa_posture_items",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("label", sa.String(length=160), nullable=False, unique=True),
            sa.Column("value", sa.String(length=400), nullable=False),
            sa.Column("icon", sa.String(length=40), nullable=False, server_default="shield"),
            sa.Column("display_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("version", sa.String(length=40), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("last_reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    # 2. Seed posture items (idempotent — ON CONFLICT on unique label, Postgres only)
    if dialect == "postgresql":
        rows = [
            {
                "id": str(uuid.uuid4()),
                "label": label,
                "value": value,
                "icon": icon,
                "display_order": order,
            }
            for (label, value, icon, order) in POSTURE_SEED
        ]
        if rows:
            bind.execute(
                sa.text(
                    "INSERT INTO baa_posture_items "
                    "(id, label, value, icon, display_order) "
                    "VALUES (:id, :label, :value, :icon, :display_order) "
                    "ON CONFLICT (label) DO NOTHING"
                ),
                rows,
            )

    # 3. Loosen baa_documents.s3_key to nullable.
    # batch_alter_table for SQLite safety (no-op on Postgres but harmless).
    # Wrapped in a check so re-runs against a DB where it's already nullable
    # don't fail.
    if "baa_documents" in existing:
        cols = {c["name"]: c for c in insp.get_columns("baa_documents")}
        if cols.get("s3_key") and not cols["s3_key"].get("nullable", True):
            with op.batch_alter_table("baa_documents") as batch_op:
                batch_op.alter_column("s3_key", existing_type=sa.String(length=500), nullable=True)

    # 4. Partial unique index — at most one is_current=true per org.
    # Postgres-only (SQLite supports partial indexes too but we don't rely on
    # this constraint in the SQLite-based test suite). IF NOT EXISTS keeps the
    # migration safe for CPTS replays.
    if dialect == "postgresql":
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_baa_one_current_per_org "
            "ON baa_documents (organization_id) "
            "WHERE is_current = true"
        )


def downgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("DROP INDEX IF EXISTS uq_baa_one_current_per_org")

    # Restoring s3_key to NOT NULL would fail if any click-through-created rows
    # exist with NULL. Leave as nullable on downgrade — the column was only
    # ever populated by the upload path, which is unchanged.

    op.drop_table("baa_posture_items")
