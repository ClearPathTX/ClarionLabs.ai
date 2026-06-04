"""Perf: dedup_key + is_pipeline_visible + supporting indexes for the leads list

Revision ID: 228_perf_dedup_key_and_pipeline_visible
Revises: 227_salesforce_sync
Create Date: 2026-05-29

The Opportunities/Leads list at /crm/prospects runs a 4.5-second query at
Flagler scale (413K eligible rows) because:

  1. The dedup key COALESCE(contact_phone_hash, contact_email_hash,
     contact_name_hash) is computed inline -> can't use an index ->
     forced Seq Scan + huge sort.

  2. The EXCLUDED_STATUSES filter in opportunities.py:list_opportunities is
     a 40-element NOT IN predicate against status. Postgres can't index-
     scan that effectively -> contributes to the seq scan path.

This migration adds:

  * `dedup_key TEXT GENERATED ALWAYS AS COALESCE(contact_phone_hash,
    contact_email_hash, contact_name_hash) STORED` plus a btree index on
    (organization_id, dedup_key, COALESCE(last_activity_at, lead_created_at)
    DESC NULLS LAST, id DESC) so the DISTINCT ON dedup becomes index-served.

  * `is_pipeline_visible BOOLEAN GENERATED ALWAYS AS (status NOT IN (...))
    STORED` -- precomputes the EXCLUDED check from opportunities.py. A
    partial index `(organization_id, lead_created_at DESC) WHERE
    is_pipeline_visible AND NOT is_deleted` covers the common case.

Idempotent: uses IF NOT EXISTS / column-existence checks. Safe to re-run
under CPTS replay. The CONCURRENTLY index creates are wrapped per the
established pattern (CommitTransaction then CREATE INDEX CONCURRENTLY).

Adds ~50MB to the table (generated columns are stored) and ~80MB to the
indexes at Flagler scale. Cheap relative to current 4.5s query cost.

Backfill of existing rows: STORED generated columns are computed
automatically on UPDATE. We don't need an explicit UPDATE pass --
Postgres materializes them on row write. The new partial index is built
CONCURRENTLY so no table lock. Expected query time after: ~150ms.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "228_perf_dedup_key_and_pipeline_visible"
down_revision = "227_salesforce_sync"
branch_labels = None
depends_on = None


# Status values excluded from the leads/opportunities pipeline view. Must
# match EXCLUDED_STATUSES in app/routes/crm/opportunities.py exactly.
EXCLUDED_STATUSES = (
    "prospect", "call_only", "closed_lost", "disqualified",
    "do not call", "spam", "invalid number", "duplicate", "duplicate call",
    "hang up/dead air", "hangup", "no answer", "not answering", "answered",
    "busy", "failed",
    "state insurance/medicaid/medicare/no insurance",
    "state insurance/no coverage",
    "not seeking substance abuse/wrong number",
    "looking for a different facility",
    "looking for treatment in there area",
    "financially denied", "clinically denied",
    "no out of network benefits", "adolescent under 18", "spanish only",
    "facility call", "facility call/ existing client", "careers",
    "referred out", "referred out - cpts handled",
    "referred out - facility handled", "referred out admitted",
    "transferred_prism", "transferred - quadrant referral",
    "transferred - quadrant viable vob",
    "transferred - peak path referral",
    "transferred - peak path viable vob",
    "transferred - compassion viable vob",
    "transferred - compassion referral",
    "transferred - treatment x viable vob",
    "transferred - treatment x referral",
    "transferred - epiphany viable vob",
    "web-form never made contact", "pending referral",
    "unqualified/ not mh or sud",
)


def _excluded_array_literal() -> str:
    """Render EXCLUDED_STATUSES as a Postgres array literal for the
    GENERATED ALWAYS AS expression. Each element wrapped in single quotes,
    embedded single quotes doubled."""
    quoted = []
    for s in EXCLUDED_STATUSES:
        escaped = s.replace("'", "''")
        quoted.append(f"'{escaped}'")
    return "ARRAY[" + ", ".join(quoted) + "]::text[]"


def upgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect != "postgresql":
        # SQLite (tests) — skip. The generated columns + concurrent indexes
        # are PG-specific; the dedup performance issue only matters at
        # production scale anyway.
        return

    insp = inspect(bind)
    if "crm_enhancement" not in insp.get_table_names():
        return

    # Cap how long ALTER TABLE will wait for an ACCESS EXCLUSIVE lock.
    # If a long-running query is holding a lock on crm_enhancement (e.g.
    # an analyst tool's full-table scan or a stuck CTM webhook commit),
    # we'd rather fail the migration cleanly than block prod traffic.
    # 30s is generous; a healthy DB grants the lock instantly.
    op.execute("SET lock_timeout = '30s'")
    op.execute("SET statement_timeout = 0")

    existing_cols = {c["name"] for c in insp.get_columns("crm_enhancement")}
    existing_idx = {ix["name"] for ix in insp.get_indexes("crm_enhancement")}

    # ----- Generated column: dedup_key ---------------------------------------
    if "dedup_key" not in existing_cols:
        op.execute("""
            ALTER TABLE crm_enhancement
              ADD COLUMN dedup_key TEXT
              GENERATED ALWAYS AS (
                COALESCE(contact_phone_hash,
                         contact_email_hash,
                         contact_name_hash)
              ) STORED
        """)

    # ----- Generated column: is_pipeline_visible -----------------------------
    # Precomputes "row should appear in the leads/opportunities pipeline list".
    # Mirrors the logic in app/routes/crm/opportunities.py:list_opportunities.
    # Excluded statuses are case-insensitive, so we lower() inside the
    # expression. The is_deleted check is NOT folded in because we want the
    # column to be deletion-agnostic (the API still has its own is_deleted
    # filter, and we want soft-deletes restorable without recomputing this).
    if "is_pipeline_visible" not in existing_cols:
        op.execute(f"""
            ALTER TABLE crm_enhancement
              ADD COLUMN is_pipeline_visible BOOLEAN
              GENERATED ALWAYS AS (
                status IS NULL OR
                NOT (lower(status) = ANY ({_excluded_array_literal()}))
              ) STORED
        """)

    # ----- dedup_key index ---------------------------------------------------
    # Composite supporting the DISTINCT ON dedup query:
    #   (org_id, dedup_key, dedup_sort_ts DESC, id DESC)
    # PG can index-scan in this exact order to satisfy DISTINCT ON + ORDER BY.
    # Concurrent build avoids locking the table during creation.
    if "ix_crm_enh_dedup" not in existing_idx:
        op.execute("COMMIT")  # CREATE INDEX CONCURRENTLY can't run in a tx
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_dedup
              ON crm_enhancement (
                organization_id,
                dedup_key,
                COALESCE(last_activity_at, lead_created_at) DESC NULLS LAST,
                id DESC
              )
              WHERE is_deleted = false OR is_deleted IS NULL
        """)

    # ----- dedup_key index narrowed by is_pipeline_visible -------------------
    # Same shape as ix_crm_enh_dedup but additionally narrowed to
    # is_pipeline_visible=true. This is the index the rewritten
    # list_opportunities() dedup CTE targets. Without is_pipeline_visible
    # in the partial WHERE, the planner falls back to Seq Scan because
    # it can't tell the index covers the predicate (the original
    # ix_crm_enh_dedup partial WHERE only covered is_deleted).
    if "ix_crm_enh_dedup_pipeline" not in existing_idx:
        op.execute("COMMIT")
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_dedup_pipeline
              ON crm_enhancement (
                organization_id,
                dedup_key,
                COALESCE(last_activity_at, lead_created_at) DESC NULLS LAST,
                id DESC
              )
              WHERE is_pipeline_visible
                AND (is_deleted = false OR is_deleted IS NULL)
        """)

    # ----- Pipeline-visible partial index ------------------------------------
    # Covers the typical leads list: "give me page 1, sorted by lead_created_at
    # desc, filtered to pipeline-visible non-deleted rows for this org".
    if "ix_crm_enh_pipeline_recent" not in existing_idx:
        op.execute("COMMIT")
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_pipeline_recent
              ON crm_enhancement (
                organization_id,
                lead_created_at DESC NULLS LAST,
                id DESC
              )
              WHERE is_pipeline_visible
                AND (is_deleted = false OR is_deleted IS NULL)
        """)

    # ----- Activity-based sort partial index ---------------------------------
    # Same coverage but for sort_by=last_activity_at (the legacy default
    # mentioned in the docstrings). Cheap to add now while we're here.
    if "ix_crm_enh_pipeline_activity" not in existing_idx:
        op.execute("COMMIT")
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_enh_pipeline_activity
              ON crm_enhancement (
                organization_id,
                last_activity_at DESC NULLS LAST,
                id DESC
              )
              WHERE is_pipeline_visible
                AND (is_deleted = false OR is_deleted IS NULL)
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("COMMIT")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_enh_pipeline_activity")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_enh_pipeline_recent")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_enh_dedup")
    op.execute("ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS is_pipeline_visible")
    op.execute("ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS dedup_key")
