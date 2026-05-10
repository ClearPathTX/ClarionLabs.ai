"""Capture custom_fields snapshots in stage-transition tables

Revision ID: 168_stage_transition_custom_fields
Revises: 167_add_pipeline_stages
Create Date: 2026-05-06

The synth-report admits endpoint reads `opp_stage_transitions.to_stage_name`
to compute admit events. For orgs whose `opp_stage` concept is mapped to a
custom SF field (e.g., Peak Path -> Opportunity_Status__c), the standard
`stage_name` column is rarely the user's source of truth — the actual
funnel signal lives in `custom_fields` JSONB. The trigger today only
captures the standard column, so admit attribution silently misses every
transition that's encoded in a custom field.

This migration:
  1. Adds `from_custom_fields` / `to_custom_fields` JSONB columns to both
     stage-transition tables (lead + opp).
  2. Drops the NOT NULL constraint on `to_stage_status` / `to_stage_name`
     so transitions driven purely by a custom_fields change can record
     a row without a standard-column "to" value.
  3. Rewrites the trigger functions to capture OLD/NEW custom_fields.
  4. Broadens the trigger WHEN clauses to fire on EITHER the standard
     column OR custom_fields changing — otherwise custom-field-only
     transitions wouldn't fire the trigger at all.

Historical rows have NULL custom_fields snapshots; the synth-report reader
falls back to the standard columns when JSONB is absent.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers
revision = "168_stage_transition_custom_fields"
down_revision = "167_add_pipeline_stages"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"

    # ── Add JSONB snapshot columns ──
    # Idempotent: skip if already present (re-running on staging where the
    # migration may have been partially applied).
    inspector = sa.inspect(conn)

    def _has_column(table: str, column: str) -> bool:
        try:
            cols = {c["name"] for c in inspector.get_columns(table)}
            return column in cols
        except Exception:
            return False

    if "lead_stage_transitions" in inspector.get_table_names():
        if not _has_column("lead_stage_transitions", "from_custom_fields"):
            op.add_column("lead_stage_transitions", sa.Column("from_custom_fields", JSONB if is_pg else sa.JSON))
        if not _has_column("lead_stage_transitions", "to_custom_fields"):
            op.add_column("lead_stage_transitions", sa.Column("to_custom_fields", JSONB if is_pg else sa.JSON))

    if "opp_stage_transitions" in inspector.get_table_names():
        if not _has_column("opp_stage_transitions", "from_custom_fields"):
            op.add_column("opp_stage_transitions", sa.Column("from_custom_fields", JSONB if is_pg else sa.JSON))
        if not _has_column("opp_stage_transitions", "to_custom_fields"):
            op.add_column("opp_stage_transitions", sa.Column("to_custom_fields", JSONB if is_pg else sa.JSON))

    # ── Drop NOT NULL on to_* standard columns (PG only — SQLite tests
    # don't enforce these constraints with the same semantics) ──
    if is_pg:
        op.alter_column("lead_stage_transitions", "to_stage_status", nullable=True)
        op.alter_column("opp_stage_transitions", "to_stage_name", nullable=True)

    if not is_pg:
        return

    # ── Rewrite trigger functions to capture custom_fields snapshots ──
    op.execute("""
        CREATE OR REPLACE FUNCTION track_lead_stage_transition()
        RETURNS TRIGGER AS $$
        BEGIN
            INSERT INTO lead_stage_transitions (
                organization_id, lead_id, salesforce_id,
                from_stage_status, to_stage_status,
                from_status, to_status,
                from_custom_fields, to_custom_fields
            ) VALUES (
                NEW.organization_id, NEW.id, NEW.salesforce_id,
                OLD.stage_status, NEW.stage_status,
                OLD.status, NEW.status,
                OLD.custom_fields, NEW.custom_fields
            );
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION track_opp_stage_transition()
        RETURNS TRIGGER AS $$
        BEGIN
            INSERT INTO opp_stage_transitions (
                organization_id, opportunity_id, salesforce_id,
                from_stage_name, to_stage_name,
                from_custom_fields, to_custom_fields
            ) VALUES (
                NEW.organization_id, NEW.id, NEW.salesforce_id,
                OLD.stage_name, NEW.stage_name,
                OLD.custom_fields, NEW.custom_fields
            );
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)

    # ── Recreate triggers with broadened WHEN clauses ──
    # Drop & recreate so the WHEN clause changes take effect (CREATE OR
    # REPLACE doesn't apply to triggers, only functions).
    op.execute("DROP TRIGGER IF EXISTS trg_lead_stage_transition ON organization_salesforce_leads;")
    op.execute("""
        CREATE TRIGGER trg_lead_stage_transition
        AFTER UPDATE ON organization_salesforce_leads
        FOR EACH ROW
        WHEN (
            OLD.stage_status IS DISTINCT FROM NEW.stage_status
            OR OLD.status IS DISTINCT FROM NEW.status
            OR OLD.custom_fields IS DISTINCT FROM NEW.custom_fields
        )
        EXECUTE FUNCTION track_lead_stage_transition();
    """)

    op.execute("DROP TRIGGER IF EXISTS trg_opp_stage_transition ON organization_salesforce_opportunities;")
    op.execute("""
        CREATE TRIGGER trg_opp_stage_transition
        AFTER UPDATE ON organization_salesforce_opportunities
        FOR EACH ROW
        WHEN (
            OLD.stage_name IS DISTINCT FROM NEW.stage_name
            OR OLD.custom_fields IS DISTINCT FROM NEW.custom_fields
        )
        EXECUTE FUNCTION track_opp_stage_transition();
    """)


def downgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"

    if is_pg:
        # Restore narrow WHEN clauses on triggers
        op.execute("DROP TRIGGER IF EXISTS trg_lead_stage_transition ON organization_salesforce_leads;")
        op.execute("""
            CREATE TRIGGER trg_lead_stage_transition
            AFTER UPDATE ON organization_salesforce_leads
            FOR EACH ROW
            WHEN (OLD.stage_status IS DISTINCT FROM NEW.stage_status)
            EXECUTE FUNCTION track_lead_stage_transition();
        """)

        op.execute("DROP TRIGGER IF EXISTS trg_opp_stage_transition ON organization_salesforce_opportunities;")
        op.execute("""
            CREATE TRIGGER trg_opp_stage_transition
            AFTER UPDATE ON organization_salesforce_opportunities
            FOR EACH ROW
            WHEN (OLD.stage_name IS DISTINCT FROM NEW.stage_name)
            EXECUTE FUNCTION track_opp_stage_transition();
        """)

        # Revert function bodies (omit custom_fields columns)
        op.execute("""
            CREATE OR REPLACE FUNCTION track_lead_stage_transition()
            RETURNS TRIGGER AS $$
            BEGIN
                INSERT INTO lead_stage_transitions (
                    organization_id, lead_id, salesforce_id,
                    from_stage_status, to_stage_status,
                    from_status, to_status
                ) VALUES (
                    NEW.organization_id, NEW.id, NEW.salesforce_id,
                    OLD.stage_status, NEW.stage_status,
                    OLD.status, NEW.status
                );
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)
        op.execute("""
            CREATE OR REPLACE FUNCTION track_opp_stage_transition()
            RETURNS TRIGGER AS $$
            BEGIN
                INSERT INTO opp_stage_transitions (
                    organization_id, opportunity_id, salesforce_id,
                    from_stage_name, to_stage_name
                ) VALUES (
                    NEW.organization_id, NEW.id, NEW.salesforce_id,
                    OLD.stage_name, NEW.stage_name
                );
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.alter_column("opp_stage_transitions", "to_stage_name", nullable=False)
        op.alter_column("lead_stage_transitions", "to_stage_status", nullable=False)

    op.drop_column("opp_stage_transitions", "to_custom_fields")
    op.drop_column("opp_stage_transitions", "from_custom_fields")
    op.drop_column("lead_stage_transitions", "to_custom_fields")
    op.drop_column("lead_stage_transitions", "from_custom_fields")
