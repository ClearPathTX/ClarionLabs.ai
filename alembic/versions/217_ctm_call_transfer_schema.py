"""CTM call transfer schema — composite PK + source_call_id.

Revision ID: 217_ctm_call_transfer_schema
Revises: 216_widen_meta_free_text_columns

Supports cross-tenant CTM call transfers (Organization.settings.ctm_call_transfer).
Source rows are copied from CLEARPATH_ORG_ID into the target tenant's
organization_id, keeping the original call_id. Composite PK
(organization_id, call_id) makes the same source call legal under multiple
tenants without an artificial sequence.

Also adds `source_call_id` for explicit lineage so the dedup-cleanup
endpoint can distinguish transferred copies from native rows.
"""
from alembic import op
import sqlalchemy as sa


revision = '217_ctm_call_transfer_schema'
down_revision = '216_widen_meta_free_text_columns'
branch_labels = None
depends_on = None


def upgrade():
    # --- 1. Add source_call_id column (idempotent) ---
    op.execute("""
        ALTER TABLE call_level_data
        ADD COLUMN IF NOT EXISTS source_call_id BIGINT
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_call_level_data_source_call_id
        ON call_level_data (source_call_id)
        WHERE source_call_id IS NOT NULL
    """)

    # --- 2. Block migration if non-composite FKs reference call_level_data.call_id ---
    # We don't expect any (audit found none in app/), but guard against
    # CPTS Backend having added one we don't know about.
    conn = op.get_bind()
    fk_rows = conn.execute(sa.text("""
        SELECT
            con.conname,
            cl.relname AS referring_table
        FROM pg_constraint con
        JOIN pg_class cl ON cl.oid = con.conrelid
        WHERE con.contype = 'f'
          AND con.confrelid = (
              SELECT oid FROM pg_class
              WHERE relname = 'call_level_data' AND relnamespace = (
                  SELECT oid FROM pg_namespace WHERE nspname = 'public'
              )
          )
    """)).fetchall()
    if fk_rows:
        raise RuntimeError(
            f"Cannot change call_level_data PK: {len(fk_rows)} FK constraint(s) "
            f"reference it. Resolve manually first: {fk_rows}"
        )

    # --- 3. Drop existing single-column PK, add composite PK ---
    # Idempotent: check current PK before changing.
    current_pk = conn.execute(sa.text("""
        SELECT a.attname
        FROM pg_index i
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        WHERE i.indrelid = 'call_level_data'::regclass AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum)
    """)).fetchall()
    current_pk_cols = [r[0] for r in current_pk]

    if current_pk_cols == ['call_id']:
        op.execute("ALTER TABLE call_level_data DROP CONSTRAINT call_level_data_pkey")
        op.execute(
            "ALTER TABLE call_level_data "
            "ADD CONSTRAINT call_level_data_pkey "
            "PRIMARY KEY (organization_id, call_id)"
        )
    elif set(current_pk_cols) == {'organization_id', 'call_id'}:
        # Already composite. Column ordering doesn't affect uniqueness, so
        # accept either order — the ORM declares both as primary_key=True
        # and metadata.create_all may have built it in either sequence.
        pass
    else:
        raise RuntimeError(
            f"Unexpected PK on call_level_data: {current_pk_cols}. "
            f"Resolve manually."
        )


def downgrade():
    # Best-effort revert. Only works if no two rows share the same call_id
    # across orgs — i.e. no transfers have run yet. Will fail loudly otherwise,
    # which is the intended safety behavior.
    op.execute("ALTER TABLE call_level_data DROP CONSTRAINT IF EXISTS call_level_data_pkey")
    op.execute(
        "ALTER TABLE call_level_data "
        "ADD CONSTRAINT call_level_data_pkey PRIMARY KEY (call_id)"
    )
    op.execute("DROP INDEX IF EXISTS ix_call_level_data_source_call_id")
    op.execute("ALTER TABLE call_level_data DROP COLUMN IF EXISTS source_call_id")
