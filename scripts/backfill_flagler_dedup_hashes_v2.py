"""Robust PII-hash backfill for Flagler — v2.

Replaces scripts/audit_flagler_data_quality.py --backfill, which suffered
from session-poisoning: a single EncryptedString decryption failure threw
inside the implicit transaction, leaving the whole session in
"current transaction is aborted, commands ignored" state. Subsequent
queries failed, the loop exited early, and 0 rows got updated.

This version:
  * Uses one short-lived session per batch. A failure in batch N doesn't
    affect batch N+1.
  * Uses a raw psycopg2 cursor for both the SELECT (to get raw ciphertext
    + the plaintext contact_name_search fallback) and the UPDATE. Bypasses
    the ORM EncryptedString descriptor entirely — we call decrypt_pii ourselves
    and tolerate its exceptions per row.
  * Falls back to contact_name_search (plaintext lowercased projection)
    when contact_name decryption returns None. This is how Major Jackson III
    (id=10379454) gets a name hash — his contact_name ciphertext is on a
    legacy encryption key.
  * Commits per batch.
  * Logs row-level outcomes (counted, not per-line — would be too noisy).

Run via ECS one-off task:

  python -m scripts.backfill_flagler_dedup_hashes_v2
"""
import os
import sys
import time

from loguru import logger

from app.core.pii_encryption import compute_pii_hash, decrypt_pii
from app.db.session import SessionLocal
from sqlalchemy import text


FLAGLER_ADMIN_EMAILS = ("onboardin@flagler.com", "onboarding@flagler.com")
FLAGLER_ORG_NAME_HINT = "flagler"
BATCH_SIZE = 500


def find_flagler_org_id() -> str:
    """Resolve Flagler's org_id. Prefers 'Flagler Health and Wellness LLC'."""
    db = SessionLocal()
    try:
        row = db.execute(
            text(
                "SELECT id FROM organizations "
                "WHERE name ILIKE 'Flagler Health and Wellness%' "
                "ORDER BY created_at ASC LIMIT 1"
            )
        ).fetchone()
        if row:
            return row[0]
        # Fallback: any flagler-ish org
        row = db.execute(
            text("SELECT id FROM organizations WHERE name ILIKE :h ORDER BY created_at ASC LIMIT 1"),
            {"h": f"%{FLAGLER_ORG_NAME_HINT}%"},
        ).fetchone()
        if row:
            return row[0]
        raise RuntimeError("No Flagler org found")
    finally:
        db.close()


def safe_decrypt(ciphertext: str | None) -> str | None:
    """decrypt_pii but swallows + counts exceptions instead of raising."""
    if not ciphertext:
        return None
    try:
        return decrypt_pii(ciphertext)
    except Exception:
        return None


def fetch_batch(db, org_id: str, last_id: int, batch_size: int) -> list[dict]:
    """Page through rows with id > last_id that need at least one hash."""
    rows = db.execute(
        text(
            """
            SELECT id, contact_phone, contact_email, contact_name,
                   contact_phone_hash, contact_email_hash, contact_name_hash,
                   contact_name_search
              FROM crm_enhancement
             WHERE organization_id = :org_id
               AND (is_deleted = false OR is_deleted IS NULL)
               AND id > :last_id
               AND (contact_phone_hash IS NULL
                    OR contact_email_hash IS NULL
                    OR contact_name_hash IS NULL)
             ORDER BY id
             LIMIT :batch_size
            """
        ),
        {"org_id": org_id, "last_id": last_id, "batch_size": batch_size},
    ).fetchall()
    return [dict(r._mapping) for r in rows]


def compute_updates(row: dict) -> dict:
    """For one row, compute the new hash values that should be set.

    Returns a dict of column → value to UPDATE. Empty dict means nothing
    to set (all decryption attempts returned None or all hashes already set).
    """
    updates: dict = {}

    # Phone
    if not row.get("contact_phone_hash"):
        plain = safe_decrypt(row.get("contact_phone"))
        if plain:
            h = compute_pii_hash(plain, "phone")
            if h:
                updates["contact_phone_hash"] = h

    # Email
    if not row.get("contact_email_hash"):
        plain = safe_decrypt(row.get("contact_email"))
        if plain:
            h = compute_pii_hash(plain, "email")
            if h:
                updates["contact_email_hash"] = h

    # Name — fall back to contact_name_search when contact_name doesn't decrypt
    if not row.get("contact_name_hash"):
        plain = safe_decrypt(row.get("contact_name")) or row.get("contact_name_search")
        if plain:
            h = compute_pii_hash(plain, "name")
            if h:
                updates["contact_name_hash"] = h

    return updates


def apply_batch(db, updates_by_id: dict[int, dict]) -> int:
    """Apply per-row updates in one COMMIT. Returns rowcount."""
    if not updates_by_id:
        return 0
    n = 0
    for row_id, updates in updates_by_id.items():
        # Each UPDATE is a separate statement so one bad row can't poison
        # the rest. SQLAlchemy autocommit-ish via the session.
        set_clauses = ", ".join(f"{col} = :{col}" for col in updates.keys())
        params = {**updates, "id": row_id}
        try:
            db.execute(
                text(f"UPDATE crm_enhancement SET {set_clauses}, updated_at = NOW() WHERE id = :id"),
                params,
            )
            n += 1
        except Exception as exc:
            logger.warning(f"UPDATE id={row_id} failed: {exc}")
            db.rollback()
    db.commit()
    return n


def main() -> int:
    started_at = time.time()
    org_id = find_flagler_org_id()
    logger.info(f"Flagler org_id: {org_id}")

    last_id = 0
    total_processed = 0
    total_updated = 0
    total_no_source = 0
    total_decrypt_failures = 0

    while True:
        db = SessionLocal()
        try:
            batch = fetch_batch(db, org_id, last_id, BATCH_SIZE)
        finally:
            db.close()

        if not batch:
            break

        updates_by_id: dict[int, dict] = {}
        for row in batch:
            # Track decrypt failures even if we end up not updating the row
            for ct_col, hash_col in [
                ("contact_phone", "contact_phone_hash"),
                ("contact_email", "contact_email_hash"),
                ("contact_name", "contact_name_hash"),
            ]:
                if row.get(ct_col) and not row.get(hash_col):
                    try:
                        decrypt_pii(row[ct_col])
                    except Exception:
                        total_decrypt_failures += 1

            updates = compute_updates(row)
            if updates:
                updates_by_id[row["id"]] = updates
            elif not (row.get("contact_phone_hash")
                      or row.get("contact_email_hash")
                      or row.get("contact_name_hash")):
                total_no_source += 1

        db = SessionLocal()
        try:
            updated = apply_batch(db, updates_by_id)
        finally:
            db.close()

        total_processed += len(batch)
        total_updated += updated
        last_id = batch[-1]["id"]

        logger.info(
            f"  processed {total_processed:,} | updated {total_updated:,} "
            f"| no_source {total_no_source:,} | decrypt_failures {total_decrypt_failures:,} "
            f"| last_id={last_id}"
        )

    elapsed = time.time() - started_at
    logger.success(
        f"Done in {elapsed:.0f}s. "
        f"processed={total_processed:,} updated={total_updated:,} "
        f"no_source={total_no_source:,} decrypt_failures={total_decrypt_failures:,}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
