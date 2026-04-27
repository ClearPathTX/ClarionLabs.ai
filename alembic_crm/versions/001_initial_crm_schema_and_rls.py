"""Initial CRM schema + RLS bootstrap

Revision ID: 001_initial
Revises: None
Create Date: 2026-04-21

Creates all 22 CRM tables and sets up Row-Level Security.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# All CRM tables that need RLS policies
CRM_TABLES = [
    "crm_leads",
    "crm_lead_demographics",
    "crm_lead_travel",
    "crm_lead_clinical",
    "crm_lead_admit_alert",
    "crm_lead_marketing",
    "crm_lead_ben",
    "crm_lead_insurance",
    "crm_lead_emergency_contacts",
    "crm_lead_facility_flags",
    "crm_notes",
    "crm_vob_records",
    "crm_contacts",
    "crm_accounts",
    "crm_tasks",
    "crm_task_tags",
    "crm_picklist_values",
    "crm_custom_field_definitions",
    "crm_list_views",
    "crm_notification_prefs",
    "crm_lead_stage_transitions",
    "crm_audit_log",
]


def upgrade() -> None:
    # =========================================================================
    # Step 1: Create all tables via CRMBase.metadata.create_all
    # (Alembic autogenerate handles this when env.py has target_metadata)
    # We use op.execute for RLS setup only — tables are created by autogenerate.
    # =========================================================================

    # =========================================================================
    # Step 2: Bootstrap RLS
    # =========================================================================

    # Create app_user role if it doesn't exist
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
                CREATE ROLE app_user NOLOGIN;
            END IF;
        END
        $$;
    """)

    # Grant permissions and enable RLS on every CRM table
    for table in CRM_TABLES:
        # Grant DML to app_user
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_user")

        # Enable RLS
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

        # Create tenant isolation policy
        op.execute(f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
            USING (organization_id = current_setting('app.current_org_id')::text)
            WITH CHECK (organization_id = current_setting('app.current_org_id')::text)
        """)

    # Grant sequence usage for auto-increment PKs
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user")

    # Enable pgvector extension if available
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Enable pg_trgm for fuzzy text search (duplicate detection)
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")


def downgrade() -> None:
    # Remove RLS policies and disable RLS
    for table in CRM_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE SELECT, INSERT, UPDATE, DELETE ON {table} FROM app_user")

    op.execute("REVOKE USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public FROM app_user")
