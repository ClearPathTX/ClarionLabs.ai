"""Backfill: soft-delete live (organization_id, contact_phone_hash) dupes in crm_enhancement.

Revision ID: 236_crm_phone_dupe_backfill
Revises: 235_org_ctm_accounts
Create Date: 2026-06-02

Prep step for migration 237 which adds a partial UNIQUE INDEX on
(organization_id, contact_phone_hash) WHERE is_deleted IS NOT TRUE. Postgres
refuses to create a unique index on a column with existing duplicate values,
so this migration clears the prior leak first.

Backfill scope (verified on prod 2026-06-02):
  - 53,886 conflicting (org_id, phone_hash) groups
  - 229,079 extra live rows
  - worst single phone: 1,600 live rows

These accumulated because the CTM webhook (ctm_lead_sync.py) and the
shared intake funnel (crm_prospect_intake.py) both do a plain
SELECT-then-INSERT phone-hash dedup with no DB-level uniqueness and no
phone-keyed lock. When CTM fires multiple webhooks per call (transfer
legs, IVR-step events) within ~1s for the same caller, every webhook
queries before any has committed -> they all INSERT. A periodic
ad-hoc cleanup has been catching these after the fact; migration 237
closes the door at the source.

Strategy (idempotent, chunked by org for safety):
  - For each organization with live phone dupes, identify the winner per
    (org_id, phone_hash) group using window function:
        FIRST_VALUE(id) OVER (
          PARTITION BY organization_id, contact_phone_hash
          ORDER BY last_activity_at DESC NULLS LAST,
                   updated_at DESC NULLS LAST,
                   id ASC
        )
  - Soft-delete every non-winner row in the group (is_deleted=true,
    deleted_at=now()). deleted_by_user_id stays NULL — the audit_log
    surface differentiates manual vs system soft-deletes by user_id
    being null.
  - Commit per org so a transient error doesn't roll back the whole job.

Note loser preservation: this migration does NOT merge notes/tasks/files
from losers into the winner. The 229K losers are overwhelmingly
duplicate `📞 CTM call received` system notes from concurrent webhooks
for the same call — the winner's note is identical. If a future audit
finds material data on losers, restore via the Recycle Bin (single
UPDATE is_deleted=false) and run merge_leads() manually.

Re-runnable: every UPDATE has `WHERE is_deleted IS NOT TRUE` so a
second run after partial failure picks up where it left off. Postgres
skipped already-cleaned rows.

Estimated runtime on prod: minutes. Bounded by chunk-per-org commits;
each org's UPDATE writes at most (live_with_phone - distinct_phones)
rows, which is small for most orgs and bounded by ~80K for Flagler.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from loguru import logger


revision = "236_crm_phone_dupe_backfill"
down_revision = "235_org_ctm_accounts"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite tests skip — the unique-index migration 237 also no-ops on
        # SQLite, so the in-memory test DB never sees this constraint.
        return

    insp = inspect(bind)
    if "crm_enhancement" not in insp.get_table_names():
        return

    # Big UPDATE; disable statement_timeout for this migration only.
    op.execute("SET statement_timeout = 0")
    op.execute("SET lock_timeout = '30s'")

    # Discover orgs that have at least one live phone-hash dupe group.
    # This is the work-list. Per-org chunking limits any single
    # transaction's row count and lets us log progress.
    rows = bind.execute(text("""
        SELECT organization_id, count(*) AS extra_rows
        FROM (
            SELECT organization_id, contact_phone_hash, count(*) - 1 AS extra
            FROM crm_enhancement
            WHERE contact_phone_hash IS NOT NULL
              AND is_deleted IS NOT TRUE
            GROUP BY organization_id, contact_phone_hash
            HAVING count(*) > 1
        ) g
        GROUP BY organization_id
        ORDER BY extra_rows DESC
    """)).fetchall()

    if not rows:
        logger.info("[236_phone_dupe_backfill] no live dupes found — nothing to do")
        return

    total_orgs = len(rows)
    total_planned = sum(r.extra_rows for r in rows)
    logger.info(
        f"[236_phone_dupe_backfill] {total_orgs} org(s) with live phone-hash dupes; "
        f"~{total_planned} losers to soft-delete"
    )

    running_total = 0
    for idx, row in enumerate(rows, 1):
        org_id = row.organization_id
        planned = row.extra_rows

        # Commit any open implicit txn before per-org UPDATE so each org's
        # write is its own transaction. Matches the CONCURRENTLY pattern in
        # 228/229 for the same reason: bounded blast radius per op.
        op.execute("COMMIT")

        result = bind.execute(text("""
            UPDATE crm_enhancement t
            SET is_deleted = true,
                deleted_at = now()
            FROM (
                SELECT id,
                       FIRST_VALUE(id) OVER (
                         PARTITION BY organization_id, contact_phone_hash
                         ORDER BY last_activity_at DESC NULLS LAST,
                                  updated_at DESC NULLS LAST,
                                  id ASC
                       ) AS winner_id
                FROM crm_enhancement
                WHERE organization_id = :org_id
                  AND contact_phone_hash IS NOT NULL
                  AND is_deleted IS NOT TRUE
            ) winner
            WHERE t.id = winner.id
              AND t.id <> winner.winner_id
              AND t.is_deleted IS NOT TRUE
        """), {"org_id": org_id})

        # rowcount may be -1 on some psycopg2/SQLA combos for UPDATE
        # without RETURNING — clamp for logging only.
        affected = result.rowcount if result.rowcount and result.rowcount > 0 else planned
        running_total += affected

        if idx % 25 == 0 or idx == total_orgs:
            logger.info(
                f"[236_phone_dupe_backfill] {idx}/{total_orgs} orgs done — "
                f"{running_total} rows soft-deleted so far"
            )

    logger.success(
        f"[236_phone_dupe_backfill] complete — {running_total} loser rows "
        f"soft-deleted across {total_orgs} org(s)"
    )


def downgrade():
    # No automatic rollback — the soft-deleted rows are still recoverable
    # individually via UPDATE crm_enhancement SET is_deleted=false WHERE id=...
    # (the Recycle Bin UI exposes this).
    #
    # A blanket "restore all rows soft-deleted by this migration" UPDATE
    # would also undo unrelated soft-deletes that happened in the same
    # window — safer to leave restoration manual. If you need a bulk
    # restore set, query: SELECT id FROM crm_enhancement WHERE is_deleted
    # = true AND deleted_at BETWEEN <migration window>.
    pass
