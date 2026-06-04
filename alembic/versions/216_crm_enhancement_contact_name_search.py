"""Add crm_enhancement.contact_name_search + pg_trgm GIN index.

Revision ID: 216_crm_enhancement_contact_name_search
Revises: 215_schedule_rotation_engine
Create Date: 2026-05-26

Why this column exists
----------------------
``crm_enhancement.contact_name`` is stored as ``EncryptedString`` (AES-GCM
ciphertext). That makes ``ilike '%kim%'`` impossible — the encrypted bytes
have no substring relationship with the plaintext. The Prospects search
endpoint currently matches on ``lead_id``, ``gclid``, ``facility_name``,
and the HMAC hash columns (exact match only) — but not patient name, so
QA reports "Kim Burbank" returning zero results even when the lead exists.

``contact_name_search`` is a non-encrypted, lowercased, trimmed projection
of ``contact_name`` used purely for substring search via pg_trgm. The
plaintext PII surface is intentional and scoped — the column is org-scoped
behind RLS like every other CRM column, and the value is already what the
authenticated user just typed into the search box.

Sync
----
A ``before_insert`` / ``before_update`` listener on the ``CRMEnhancement``
ORM model writes this column on every save (see
``app/models/sqlalchemy_models.py``). For the existing ~1.4M rows, see the
Celery backfill task ``backfill_crm_contact_name_search`` in
``app/workers/crm_search_backfill_tasks.py``.

Idempotency
-----------
- ``ADD COLUMN IF NOT EXISTS`` so CPTS Backend can safely replay.
- ``CREATE EXTENSION IF NOT EXISTS pg_trgm`` (already enabled by 055; safe
  to re-run).
- ``CREATE INDEX CONCURRENTLY IF NOT EXISTS`` — non-transactional, so we
  ``op.execute("COMMIT")`` first per the established pattern in
  ``055_add_full_name_search_index.py``.
"""
from alembic import op


revision = "216_crm_enhancement_contact_name_search"
down_revision = "215_schedule_rotation_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ADD COLUMN runs inside a transaction (safe + atomic).
    op.execute(
        "ALTER TABLE crm_enhancement "
        "ADD COLUMN IF NOT EXISTS contact_name_search VARCHAR(255)"
    )

    # CONCURRENTLY requires non-transactional mode — close the alembic txn
    # before the index DDL. Anything after this point cannot rely on the
    # column being inside an open transaction.
    op.execute("COMMIT")

    # pg_trgm is idempotent and already enabled by 055; keep this here so
    # the migration is self-contained if 055 is ever squashed away.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # GIN trigram index on the lowercased projection. Matches the pattern
    # from 055 (power_dialer_leads.full_name) so future devs recognize the
    # shape. Backfill of existing rows happens via the Celery task, not in
    # this migration — backfilling 1.4M encrypted-name rows synchronously
    # would block the migration for an indeterminate time and risk the
    # CPTS alembic-conflict path firing.
    op.execute(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
        "ix_crm_enhancement_contact_name_search_trgm "
        "ON crm_enhancement USING gin (contact_name_search gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("COMMIT")
    op.execute("DROP INDEX IF EXISTS ix_crm_enhancement_contact_name_search_trgm")
    op.execute(
        "ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS contact_name_search"
    )
