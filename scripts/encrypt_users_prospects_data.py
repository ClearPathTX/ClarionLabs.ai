"""
Batch encryption of existing users and prospects PII data.

Run via ECS one-off task after deploying migration 081.
CRITICAL: Must be run BEFORE switching login queries to email_hash.

Usage:
    python scripts/encrypt_users_prospects_data.py                  # Live run
    python scripts/encrypt_users_prospects_data.py --dry-run        # Preview only
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.pii_encryption import (
    is_pii_encrypted,
    compute_pii_hash,
    is_pii_encryption_enabled,
)
from app.core.pii_masking import mask_email


def get_unscoped_session():
    engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
    Session = sessionmaker(bind=engine)
    return Session()


def encrypt_users(session, dry_run=False):
    """Encrypt PII fields on users and backfill email_hash."""
    from app.models.sqlalchemy_models import User

    total = session.query(User).count()
    logger.info(f"users: {total} total rows")

    encrypted_count = 0
    hash_backfilled = 0
    skipped_count = 0

    # Process in batches of 50 (user table is small)
    batch_size = 50
    offset = 0

    pii_fields = ['email', 'full_name', 'first_name', 'last_name',
                  'facility_name', 'facility_address', 'facility_phone', 'facility_tax_id']

    while offset < total:
        users = session.query(User).order_by(User.id).offset(offset).limit(batch_size).all()
        if not users:
            break

        batch_count = 0
        for user in users:
            # Backfill email_hash if missing (critical for login)
            if not user.email_hash and user.email:
                # Get plaintext email (may already be encrypted if re-running)
                email_plain = user.email
                user.email_hash = compute_pii_hash(email_plain, "email")
                hash_backfilled += 1

            # Check if already encrypted
            if user.email and is_pii_encrypted(user.email):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt user {user.id} - {mask_email(user.email or '')}")
                encrypted_count += 1
                continue

            # Re-set PII fields to trigger TypeDecorator encryption
            for field in pii_fields:
                val = getattr(user, field, None)
                if val:
                    setattr(user, field, val)

            batch_count += 1
            encrypted_count += 1

        if not dry_run and (batch_count > 0 or hash_backfilled > 0):
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_count} encrypted, {hash_backfilled} hashes backfilled")
            hash_backfilled = 0  # Reset for next batch logging

        offset += batch_size

    logger.info(f"users: {encrypted_count} encrypted, {skipped_count} skipped")
    return encrypted_count


def encrypt_prospects(session, dry_run=False):
    """Encrypt PII fields on prospects and compute hashes using raw SQL.

    Uses raw SQL to avoid ORM model/DB column mismatch (e.g. user_id
    exists in model but not yet in production DB).
    """
    from sqlalchemy import text
    from app.core.pii_encryption import encrypt_pii

    total_row = session.execute(text("SELECT count(*) FROM prospects")).scalar()
    logger.info(f"prospects: {total_row} total rows")

    encrypted_count = 0
    skipped_count = 0
    batch_size = 200
    offset = 0

    while offset < total_row:
        rows = session.execute(
            text("SELECT id, name, formatted_address, phone FROM prospects ORDER BY id LIMIT :limit OFFSET :offset"),
            {"limit": batch_size, "offset": offset}
        ).fetchall()
        if not rows:
            break

        batch_count = 0
        for row in rows:
            pid, name, addr, phone = row

            if name and is_pii_encrypted(name):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt prospect {pid}")
                encrypted_count += 1
                continue

            enc_name = encrypt_pii(name) if name else None
            enc_addr = encrypt_pii(addr) if addr else None
            enc_phone = encrypt_pii(phone) if phone else None
            phone_hash = compute_pii_hash(phone, "phone") if phone else None
            name_hash = compute_pii_hash(name, "name") if name else None

            session.execute(
                text("UPDATE prospects SET name=:name, formatted_address=:addr, phone=:phone, phone_hash=:ph, name_hash=:nh WHERE id=:id"),
                {"name": enc_name, "addr": enc_addr, "phone": enc_phone, "ph": phone_hash, "nh": name_hash, "id": pid}
            )

            batch_count += 1
            encrypted_count += 1

        if not dry_run and batch_count > 0:
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_count} prospects encrypted")

        offset += batch_size

    logger.info(f"prospects: {encrypted_count} encrypted, {skipped_count} skipped")
    return encrypted_count


def main():
    parser = argparse.ArgumentParser(description="Encrypt users and prospects PII data")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not is_pii_encryption_enabled():
        logger.error("PII_ENCRYPTION_KEY is not configured.")
        sys.exit(1)

    logger.info(f"Starting users/prospects encryption (dry_run={args.dry_run})")

    session = get_unscoped_session()
    try:
        u = encrypt_users(session, dry_run=args.dry_run)
        p = encrypt_prospects(session, dry_run=args.dry_run)
        logger.info(f"Done. {u} users, {p} prospects encrypted")
    except Exception as e:
        logger.error(f"Encryption failed: {e}")
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
