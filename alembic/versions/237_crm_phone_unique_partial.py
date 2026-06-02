"""Partial UNIQUE INDEX on (organization_id, contact_phone_hash) for live CRM leads.

Revision ID: 237_crm_phone_unique_partial
Revises: 236_crm_phone_dupe_backfill
Create Date: 2026-06-02

Closes the CTM/Meta intake phone-hash race at the database layer. After
this index exists, any concurrent INSERT path that would create a
second live row with the same (organization_id, contact_phone_hash)
will raise IntegrityError — which the intake funnel catches and
converts to an "upsert against the winning row" outcome
(see app/services/crm_prospect_intake.py).

Partial predicate: `WHERE contact_phone_hash IS NOT NULL AND is_deleted
IS NOT TRUE`. Matches the dedup query in crm_prospect_intake.py:173-178
exactly. NULL phone_hashes are excluded so leads with no phone (manual
entry, web form without phone, GCLID-only leads) don't accidentally
collide. Soft-deleted rows are excluded so the index is consistent with
how the rest of the CRM treats deleted rows — a restored lead must be
unique vs the live set at restore time.

Pre-flight gate: this migration asserts zero conflicting groups before
creating the index. Migration 236 should have already cleaned existing
dupes; if anything leaked in between (e.g. between the 236 backfill and
this index build), this raises with the list of conflicting groups so
we can investigate before the index attempt — which would otherwise
fail with `ERROR: could not create unique index ...`.

CREATE INDEX CONCURRENTLY: no AccessExclusive lock, doesn't block
reads or writes during build. Index build time on a ~14M-row table is
typically 1–5 minutes on prod RDS; runs in the background, no
service downtime.

Idempotent: `CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS`. Re-run
of `alembic upgrade head` is a no-op once the index exists.

Index name `ix_crm_enh_phone_org_active_uniq` chosen to avoid clash
with existing `ix_crm_enhancement_phone_hash_org` (non-unique btree on
the same columns; that one stays as the general-purpose lookup index).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = "237_crm_phone_unique_partial"
down_revision = "236_crm_phone_dupe_backfill"
branch_labels = None
depends_on = None


INDEX_NAME = "ix_crm_enh_phone_org_active_uniq"


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite tests skip. The intake-funnel code change still runs the
        # IntegrityError retry path defensively; SQLite never raises so the
        # retry path is dead code in tests, which is fine.
        return

    insp = inspect(bind)
    if "crm_enhancement" not in insp.get_table_names():
        return

    existing = {ix["name"] for ix in insp.get_indexes("crm_enhancement")}
    if INDEX_NAME in existing:
        return

    # ── Pre-flight: refuse to attempt the unique index if conflicts remain
    # Migration 236 should have cleaned these; if not, surface the problem
    # with a clear error before the slow CONCURRENTLY build fails.
    conflict_row = bind.execute(text("""
        SELECT count(*) AS conflicting_groups,
               coalesce(sum(rowcount - 1), 0) AS extra_rows,
               coalesce(max(rowcount), 0) AS worst
        FROM (
            SELECT organization_id, contact_phone_hash, count(*) AS rowcount
            FROM crm_enhancement
            WHERE contact_phone_hash IS NOT NULL
              AND is_deleted IS NOT TRUE
            GROUP BY organization_id, contact_phone_hash
            HAVING count(*) > 1
        ) g
    """)).fetchone()

    if conflict_row and conflict_row.conflicting_groups > 0:
        raise RuntimeError(
            f"[237_crm_phone_unique_partial] cannot create unique index — "
            f"{conflict_row.conflicting_groups} live conflicting groups "
            f"({conflict_row.extra_rows} extra rows, worst={conflict_row.worst}). "
            f"Run migration 236 (or re-run it) to clean dupes first."
        )

    # Settings for the CONCURRENTLY build — no statement_timeout, modest
    # lock_timeout so we fail fast on contention rather than hanging.
    op.execute("SET statement_timeout = 0")
    op.execute("SET lock_timeout = '30s'")

    op.execute("COMMIT")  # CONCURRENTLY can't run inside a transaction
    op.execute(f"""
        CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {INDEX_NAME}
          ON crm_enhancement (organization_id, contact_phone_hash)
          WHERE contact_phone_hash IS NOT NULL
            AND is_deleted IS NOT TRUE
    """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("COMMIT")
    op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {INDEX_NAME}")
