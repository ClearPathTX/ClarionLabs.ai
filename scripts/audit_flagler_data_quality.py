"""Audit + backfill Flagler imported-lead data quality.

Addresses two Issues from FLAGLER_TESTING_ISSUES.md from Michelle's 2026-05-28
testing pass:

  Issue 5 — Most leads display "Pending VOB" because status defaults to
            pending_vob post-import-normalization. We don't know what the
            original Salesforce status was for each row (the import wizard
            didn't preserve a `source_status` column). This script audits
            the current distribution and emits a JSON snapshot so the
            operator can decide whether to (a) re-run the import with a
            source_status capture, (b) manually backfill from an export, or
            (c) accept current state and document it.

  Issue 6 — Dedup keys on (contact_phone_hash OR contact_email_hash OR
            contact_name_hash). Rows with NULL hashes bypass dedup entirely.
            Flagler shows only 1,064 duplicates hidden on 82,315 rows —
            suspiciously low for a 388K-row Salesforce import. This script
            counts NULL-hash rows and (with --backfill) re-computes hashes
            from the encrypted source columns.

Usage (audit-only, default):
    docker exec clearpath-backend python scripts/audit_flagler_data_quality.py

Usage (backfill mode — Issue 6 hashes only; Issue 5 needs manual work):
    docker exec clearpath-backend python scripts/audit_flagler_data_quality.py --backfill

Usage (production, via one-off ECS task — admin SSO required):
    AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \\
      --cluster clearpath-prod --task-definition clearpath-backend \\
      --launch-type FARGATE \\
      --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \\
      --overrides '{"containerOverrides":[{"name":"backend","command":["python","scripts/audit_flagler_data_quality.py","--backfill"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \\
      --region us-east-2
"""

import argparse
import sys

from loguru import logger
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.core.pii_encryption import compute_pii_hash
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    CRMEnhancement,
    Organization,
    OrganizationMember,
    User,
)


FLAGLER_ADMIN_EMAILS = (
    "onboardin@flagler.com",
    "onboarding@flagler.com",
)
FLAGLER_ORG_NAME_HINTS = ("flagler",)


def find_flagler_org(db: Session) -> Organization:
    for email in FLAGLER_ADMIN_EMAILS:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            continue
        member = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == "active",
            )
            .order_by(OrganizationMember.created_at.asc())
            .first()
        )
        if member:
            org = db.query(Organization).filter(Organization.id == member.organization_id).first()
            if org:
                return org
    for hint in FLAGLER_ORG_NAME_HINTS:
        org = db.query(Organization).filter(Organization.name.ilike(f"%{hint}%")).first()
        if org:
            return org
    raise RuntimeError("Could not locate Flagler organization.")


def audit_status_distribution(db: Session, org_id: str) -> None:
    """Issue 5 — report status + stage distribution across Flagler leads."""
    logger.info("=" * 60)
    logger.info("ISSUE 5 — Stage / Status distribution audit")
    logger.info("=" * 60)

    total = (
        db.query(func.count(CRMEnhancement.id))
        .filter(CRMEnhancement.organization_id == org_id)
        .scalar()
    )
    logger.info(f"Total Flagler leads: {total}")

    rows = (
        db.query(CRMEnhancement.status, func.count(CRMEnhancement.id))
        .filter(CRMEnhancement.organization_id == org_id)
        .group_by(CRMEnhancement.status)
        .order_by(func.count(CRMEnhancement.id).desc())
        .all()
    )
    logger.info("\nStatus distribution:")
    for status, count in rows:
        pct = (count / total * 100) if total else 0.0
        logger.info(f"  {status or '(null)':<30} {count:>10,} ({pct:5.1f}%)")

    # crm_enhancement has stage_name as well in some schemas — query via raw
    # SQL so we don't fail if the column hasn't been added on a given env.
    try:
        stage_rows = db.execute(text("""
            SELECT stage_name, COUNT(*) AS n
              FROM crm_enhancement
             WHERE organization_id = :org_id
             GROUP BY stage_name
             ORDER BY n DESC
             LIMIT 30
        """), {"org_id": org_id}).fetchall()
        logger.info("\nStage_name distribution:")
        for stage, count in stage_rows:
            pct = (count / total * 100) if total else 0.0
            logger.info(f"  {stage or '(null)':<30} {count:>10,} ({pct:5.1f}%)")
    except Exception as exc:
        logger.info(f"  (stage_name column not present or query failed: {exc})")

    logger.info(
        "\nIssue 5 next steps:\n"
        "  - If most rows show status='pending_vob', the import wizard lost\n"
        "    the original SF Lead Status. Two options:\n"
        "    (a) Re-import with the SF Lead Status column mapped through\n"
        "        a status normalization map (see\n"
        "        docs/IMPORT_WIZARD_DEBUG_CONTEXT.md).\n"
        "    (b) Run a one-off UPDATE from a fresh SF export joined on\n"
        "        crm_enhancement.lead_id_sf_external or similar.\n"
        "  - This script does NOT auto-backfill status because the source\n"
        "    of truth (the original SF status per row) isn't reachable from\n"
        "    inside the application DB."
    )


def audit_dedup_hashes(db: Session, org_id: str) -> dict[str, int]:
    """Issue 6 — count rows with NULL hashes that bypass dedup."""
    logger.info("=" * 60)
    logger.info("ISSUE 6 — Dedup hash coverage audit")
    logger.info("=" * 60)

    total = (
        db.query(func.count(CRMEnhancement.id))
        .filter(CRMEnhancement.organization_id == org_id)
        .scalar()
    )

    counts: dict[str, int] = {}
    for col_name in ("contact_phone_hash", "contact_email_hash", "contact_name_hash"):
        col = getattr(CRMEnhancement, col_name, None)
        if col is None:
            counts[col_name] = -1
            logger.warning(f"  {col_name}: column not on model — skipping")
            continue
        null_count = (
            db.query(func.count(CRMEnhancement.id))
            .filter(
                CRMEnhancement.organization_id == org_id,
                col.is_(None),
            )
            .scalar()
        )
        counts[col_name] = null_count
        pct = (null_count / total * 100) if total else 0.0
        logger.info(f"  {col_name:<25} NULL on {null_count:>10,} / {total:,} rows ({pct:5.1f}%)")

    # How many rows have NO hash at all (bypass dedup entirely)?
    if all(getattr(CRMEnhancement, c, None) is not None for c in (
        "contact_phone_hash", "contact_email_hash", "contact_name_hash"
    )):
        no_hash = (
            db.query(func.count(CRMEnhancement.id))
            .filter(
                CRMEnhancement.organization_id == org_id,
                CRMEnhancement.contact_phone_hash.is_(None),
                CRMEnhancement.contact_email_hash.is_(None),
                CRMEnhancement.contact_name_hash.is_(None),
            )
            .scalar()
        )
        pct = (no_hash / total * 100) if total else 0.0
        logger.info(f"\n  Rows with NO hash at all (bypass dedup): {no_hash:,} ({pct:5.1f}%)")
        counts["no_hash_at_all"] = no_hash

    return counts


def backfill_dedup_hashes(db: Session, org_id: str, batch_size: int = 1000) -> int:
    """Issue 6 — re-compute contact_*_hash from encrypted source columns.

    Walks Flagler rows where any hash is NULL but the corresponding source
    column has a value. Re-computing the hash is safe because:
      - The hash is deterministic (compute_pii_hash uses a stable HMAC key).
      - Existing rows that already have a hash are skipped.

    2026-05-29: hardened against EncryptedString decryption failures.
    Some legacy rows (e.g. Major Jackson III, id=10379454) have non-NULL
    ciphertext in `contact_name` / `contact_phone` but the descriptor
    fails to decrypt (older key, corrupt ciphertext, etc.), so the
    Python value is None and the original script silently skipped them.
    Now we ALSO fall back to `contact_name_search` for the name hash
    (it's the lowercased-plaintext projection added by migration 216),
    and we log unhandled decryption surprises instead of dropping them.
    """
    logger.info("=" * 60)
    logger.info("ISSUE 6 — Dedup hash backfill")
    logger.info("=" * 60)

    updated = 0
    skipped_no_source = 0
    decrypt_errors = 0
    offset = 0
    while True:
        batch = (
            db.query(CRMEnhancement)
            .filter(
                CRMEnhancement.organization_id == org_id,
                or_(
                    CRMEnhancement.contact_phone_hash.is_(None),
                    CRMEnhancement.contact_email_hash.is_(None),
                    CRMEnhancement.contact_name_hash.is_(None),
                ),
            )
            .order_by(CRMEnhancement.id)
            .offset(offset)
            .limit(batch_size)
            .all()
        )
        if not batch:
            break

        for row in batch:
            changed = False
            # Phone — try decrypting contact_phone first.
            if not row.contact_phone_hash:
                phone_plain = None
                try:
                    phone_plain = row.contact_phone
                except Exception as exc:
                    decrypt_errors += 1
                    logger.debug(f"  id={row.id} contact_phone decrypt failed: {exc}")
                if phone_plain:
                    row.contact_phone_hash = compute_pii_hash(phone_plain, "phone")
                    changed = True

            # Email — same pattern.
            if not row.contact_email_hash:
                email_plain = None
                try:
                    email_plain = row.contact_email
                except Exception as exc:
                    decrypt_errors += 1
                    logger.debug(f"  id={row.id} contact_email decrypt failed: {exc}")
                if email_plain:
                    row.contact_email_hash = compute_pii_hash(email_plain, "email")
                    changed = True

            # Name — fall back to contact_name_search (plaintext) when
            # contact_name doesn't decrypt. The migration-216 ORM listener
            # populates contact_name_search whenever contact_name is set,
            # so this catches the legacy rows.
            if not row.contact_name_hash:
                name_plain = None
                try:
                    name_plain = row.contact_name
                except Exception as exc:
                    decrypt_errors += 1
                    logger.debug(f"  id={row.id} contact_name decrypt failed: {exc}")
                if not name_plain:
                    name_plain = row.contact_name_search  # already lowercased
                if name_plain:
                    row.contact_name_hash = compute_pii_hash(name_plain, "name")
                    changed = True

            if changed:
                updated += 1
            else:
                # All three source columns either NULL or undecryptable
                # with no fallback — nothing we can do for this row.
                skipped_no_source += 1

        db.commit()
        logger.info(
            f"  processed {offset + len(batch):,} rows · "
            f"backfilled {updated:,} · skipped {skipped_no_source:,} · "
            f"decrypt_errors {decrypt_errors:,}"
        )
        offset += batch_size

    logger.info(
        f"Done — backfilled {updated:,} rows. "
        f"(skipped {skipped_no_source:,} unsalvageable, "
        f"{decrypt_errors:,} silent decrypt errors)"
    )
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="In addition to auditing, re-compute NULL contact_*_hash values "
             "from the encrypted source columns (Issue 6). Issue 5 status "
             "backfill is NOT automated.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Backfill batch size (default 1000).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        org = find_flagler_org(db)
        logger.info(f"Flagler org: {org.name} ({org.id})")

        audit_status_distribution(db, org.id)
        audit_dedup_hashes(db, org.id)

        if args.backfill:
            backfill_dedup_hashes(db, org.id, batch_size=args.batch_size)

        logger.info("\nDone.")
        return 0
    except Exception as exc:
        db.rollback()
        logger.exception(f"FAILED: {exc}")
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
