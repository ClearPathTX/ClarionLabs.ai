"""Add stage transition history tables with PostgreSQL triggers

Revision ID: 104_add_stage_transitions
Revises: 103_add_ctm_source_keyword
Create Date: 2026-04-03

Tracks stage_status changes on SF leads and stage_name changes on SF opportunities.
PostgreSQL triggers fire on UPDATE to capture every transition automatically,
regardless of which codebase (ClarionLabs, CPTS, Meta Pipeline) writes the change.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "104_add_stage_transitions"
down_revision = "103_add_ctm_source_keyword"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"

    # ── lead_stage_transitions ──
    existing = sa.inspect(conn).get_table_names()

    if "lead_stage_transitions" not in existing:
        op.create_table(
            "lead_stage_transitions",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("lead_id", sa.Integer, nullable=False),
            sa.Column("salesforce_id", sa.String(18)),
            sa.Column("from_stage_status", sa.String(100)),
            sa.Column("to_stage_status", sa.String(100), nullable=False),
            sa.Column("from_status", sa.String(100)),
            sa.Column("to_status", sa.String(100)),
            sa.Column("transitioned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_lst_org_lead_time", "lead_stage_transitions", ["organization_id", "lead_id", "transitioned_at"])
        op.create_index("ix_lst_org_time", "lead_stage_transitions", ["organization_id", "transitioned_at"])

    if "opp_stage_transitions" not in existing:
        op.create_table(
            "opp_stage_transitions",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), nullable=False),
            sa.Column("opportunity_id", sa.Integer, nullable=False),
            sa.Column("salesforce_id", sa.String(18)),
            sa.Column("from_stage_name", sa.String(100)),
            sa.Column("to_stage_name", sa.String(100), nullable=False),
            sa.Column("transitioned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_ost_org_opp_time", "opp_stage_transitions", ["organization_id", "opportunity_id", "transitioned_at"])
        op.create_index("ix_ost_org_time", "opp_stage_transitions", ["organization_id", "transitioned_at"])

    # ── RLS + Triggers (PostgreSQL only) ──
    if not is_pg:
        return

    # RLS for lead_stage_transitions
    op.execute("ALTER TABLE lead_stage_transitions ENABLE ROW LEVEL SECURITY")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'org_isolation_lead_stage_transitions') THEN
                CREATE POLICY org_isolation_lead_stage_transitions ON lead_stage_transitions
                    USING (organization_id = current_setting('app.organization_id', true));
            END IF;
        END $$;
    """)

    # RLS for opp_stage_transitions
    op.execute("ALTER TABLE opp_stage_transitions ENABLE ROW LEVEL SECURITY")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'org_isolation_opp_stage_transitions') THEN
                CREATE POLICY org_isolation_opp_stage_transitions ON opp_stage_transitions
                    USING (organization_id = current_setting('app.organization_id', true));
            END IF;
        END $$;
    """)

    # ── Trigger: track lead stage_status changes ──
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
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_lead_stage_transition') THEN
                CREATE TRIGGER trg_lead_stage_transition
                AFTER UPDATE ON organization_salesforce_leads
                FOR EACH ROW
                WHEN (OLD.stage_status IS DISTINCT FROM NEW.stage_status)
                EXECUTE FUNCTION track_lead_stage_transition();
            END IF;
        END $$;
    """)

    # ── Trigger: track opportunity stage_name changes ──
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

    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_opp_stage_transition') THEN
                CREATE TRIGGER trg_opp_stage_transition
                AFTER UPDATE ON organization_salesforce_opportunities
                FOR EACH ROW
                WHEN (OLD.stage_name IS DISTINCT FROM NEW.stage_name)
                EXECUTE FUNCTION track_opp_stage_transition();
            END IF;
        END $$;
    """)

    # ── Backfill: insert initial transition rows for existing leads/opps ──
    # Uses current stage_status as the "to" value with created_date as timestamp.
    op.execute("""
        INSERT INTO lead_stage_transitions (organization_id, lead_id, salesforce_id, from_stage_status, to_stage_status, from_status, to_status, transitioned_at)
        SELECT organization_id, id, salesforce_id, NULL, stage_status, NULL, status, COALESCE(created_date, synced_at, NOW())
        FROM organization_salesforce_leads
        WHERE stage_status IS NOT NULL
        ON CONFLICT DO NOTHING;
    """)

    op.execute("""
        INSERT INTO opp_stage_transitions (organization_id, opportunity_id, salesforce_id, from_stage_name, to_stage_name, transitioned_at)
        SELECT organization_id, id, salesforce_id, NULL, stage_name, COALESCE(created_date, synced_at, NOW())
        FROM organization_salesforce_opportunities
        WHERE stage_name IS NOT NULL
        ON CONFLICT DO NOTHING;
    """)


def downgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"

    if is_pg:
        op.execute("DROP TRIGGER IF EXISTS trg_lead_stage_transition ON organization_salesforce_leads;")
        op.execute("DROP FUNCTION IF EXISTS track_lead_stage_transition();")
        op.execute("DROP TRIGGER IF EXISTS trg_opp_stage_transition ON organization_salesforce_opportunities;")
        op.execute("DROP FUNCTION IF EXISTS track_opp_stage_transition();")

    op.drop_table("opp_stage_transitions")
    op.drop_table("lead_stage_transitions")
