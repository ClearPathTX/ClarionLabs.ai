"""Perf: partial indexes for MyLeads' owner_user_id / assigned_to_user_id

Revision ID: 229_perf_myleads_indexes
Revises: 228_perf_dedup_key_and_pipeline_visible
Create Date: 2026-05-29

MyLeads, the per-rep worklist, filters with the OR predicate:

    lead_owner_user_id = :uid OR assigned_to_user_id = :uid

At Flagler scale (~428k crm_enhancement rows) Postgres has the
ix_crm_enhancement_lead_owner and ix_crm_enhancement_assigned_to
single-column btrees but they don't combine well with the org+date sort
the endpoint needs. Adding two narrow partial composites lets the planner
BitmapOr these cheaply when both branches of the OR are eligible.

Partial-only on rows where the user-FK is set (most are NULL) keeps the
indexes small (~5MB each instead of ~30MB full) and write-cheap.

Idempotent under CPTS replay. Uses CREATE INDEX CONCURRENTLY outside any
transaction (op.execute("COMMIT") first, then the index creates) so live
writers aren't blocked.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "229_perf_myleads_indexes"
down_revision = "228_perf_dedup_key_and_pipeline_visible"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    insp = inspect(bind)
    if "crm_enhancement" not in insp.get_table_names():
        return

    existing = {ix["name"] for ix in insp.get_indexes("crm_enhancement")}

    # Same lock_timeout safety as migration 228.
    op.execute("SET lock_timeout = '30s'")
    op.execute("SET statement_timeout = 0")

    if "ix_crm_enh_owner_pipeline" not in existing:
        op.execute("COMMIT")
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_owner_pipeline
              ON crm_enhancement (
                organization_id,
                lead_owner_user_id,
                lead_created_at DESC NULLS LAST,
                id DESC
              )
              WHERE lead_owner_user_id IS NOT NULL
                AND (is_deleted = false OR is_deleted IS NULL)
        """)

    if "ix_crm_enh_assigned_pipeline" not in existing:
        op.execute("COMMIT")
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_assigned_pipeline
              ON crm_enhancement (
                organization_id,
                assigned_to_user_id,
                lead_created_at DESC NULLS LAST,
                id DESC
              )
              WHERE assigned_to_user_id IS NOT NULL
                AND (is_deleted = false OR is_deleted IS NULL)
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("COMMIT")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_enh_assigned_pipeline")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_enh_owner_pipeline")
