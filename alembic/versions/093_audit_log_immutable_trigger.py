"""Add immutable trigger to audit_log table

Revision ID: 093_audit_log_immutable
Revises: 092_merge_pii_and_campaign_id
Create Date: 2026-03-19

HIPAA §164.312(b) — audit trail must be tamper-proof.
This trigger prevents UPDATE and DELETE on audit_log rows.
"""
from alembic import op

# revision identifiers
revision = "093_audit_log_immutable"
down_revision = "092_merge_pii_and_campaign_id"
branch_labels = None
depends_on = None


def upgrade():
    # Skip on SQLite (used in tests)
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_audit_log_modification()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only: % operations forbidden', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)

    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_log_immutable') THEN
                CREATE TRIGGER trg_audit_log_immutable
                BEFORE UPDATE OR DELETE ON audit_log
                FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_modification();
            END IF;
        END $$;
    """)


def downgrade():
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_immutable ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_modification();")
