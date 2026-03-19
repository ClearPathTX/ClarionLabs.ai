"""
Batch encryption of existing BEN table PII data.

Run via ECS one-off task after deploying migration 079.
Uses unscoped session (no RLS) to process all orgs.

Usage:
    python scripts/encrypt_ben_data.py                  # Live run
    python scripts/encrypt_ben_data.py --dry-run        # Preview only
    python scripts/encrypt_ben_data.py --batch-size 50  # Custom batch size
"""

import argparse
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.pii_encryption import (
    encrypt_pii,
    decrypt_pii,
    is_pii_encrypted,
    compute_pii_hash,
    encrypt_pii_json,
    is_pii_encryption_enabled,
)
from app.core.pii_masking import mask_name, mask_phone, mask_email


def get_unscoped_session():
    """Create a session without RLS (for cross-org batch processing)."""
    engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
    Session = sessionmaker(bind=engine)
    return Session()


def encrypt_ben_patients(session, dry_run=False, batch_size=100):
    """Encrypt PII fields on ben_patients and compute hashes."""
    from app.models.sqlalchemy_models import BenPatient

    total = session.query(BenPatient).count()
    logger.info(f"ben_patients: {total} total rows")

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        patients = session.query(BenPatient).order_by(BenPatient.id).offset(offset).limit(batch_size).all()
        if not patients:
            break

        batch_encrypted = 0
        for p in patients:
            # Check if already encrypted (use first_name as sentinel)
            if p.first_name and is_pii_encrypted(p.first_name):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt patient {p.id} - {mask_name(p.first_name or '')} {mask_name(p.last_name or '')}")
                encrypted_count += 1
                continue

            # Encrypt PII fields (TypeDecorator handles this on write, but we need
            # to trigger it by re-setting the values)
            p.first_name = p.first_name
            p.last_name = p.last_name
            p.date_of_birth = p.date_of_birth
            if p.phone:
                p.phone = p.phone
            if p.email:
                p.email = p.email
            if p.ssn_last_four:
                p.ssn_last_four = p.ssn_last_four
            if p.address_line1:
                p.address_line1 = p.address_line1
            if p.address_line2:
                p.address_line2 = p.address_line2
            if p.city:
                p.city = p.city
            if p.zip_code:
                p.zip_code = p.zip_code

            # Compute hash columns
            p.first_name_hash = compute_pii_hash(p.first_name, "name") if p.first_name else None
            p.last_name_hash = compute_pii_hash(p.last_name, "name") if p.last_name else None
            p.dob_hash = compute_pii_hash(str(p.date_of_birth), "default") if p.date_of_birth else None
            p.phone_hash = compute_pii_hash(p.phone, "phone") if p.phone else None
            p.email_hash = compute_pii_hash(p.email, "email") if p.email else None
            p.ssn_last_four_hash = compute_pii_hash(p.ssn_last_four, "default") if p.ssn_last_four else None

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_encrypted} patients encrypted")

        offset += batch_size

    logger.info(f"ben_patients: {encrypted_count} encrypted, {skipped_count} skipped (already encrypted)")
    return encrypted_count


def encrypt_ben_policies(session, dry_run=False, batch_size=100):
    """Encrypt PII fields on ben_insurance_policies and compute hashes."""
    from app.models.sqlalchemy_models import BenInsurancePolicy

    total = session.query(BenInsurancePolicy).count()
    logger.info(f"ben_insurance_policies: {total} total rows")

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        policies = session.query(BenInsurancePolicy).order_by(BenInsurancePolicy.id).offset(offset).limit(batch_size).all()
        if not policies:
            break

        batch_encrypted = 0
        for pol in policies:
            if pol.member_id and is_pii_encrypted(pol.member_id):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt policy {pol.id}")
                encrypted_count += 1
                continue

            pol.member_id = pol.member_id
            if pol.group_number:
                pol.group_number = pol.group_number
            if pol.subscriber_first_name:
                pol.subscriber_first_name = pol.subscriber_first_name
            if pol.subscriber_last_name:
                pol.subscriber_last_name = pol.subscriber_last_name
            if pol.subscriber_dob:
                pol.subscriber_dob = pol.subscriber_dob

            pol.member_id_hash = compute_pii_hash(pol.member_id, "default") if pol.member_id else None

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_encrypted} policies encrypted")

        offset += batch_size

    logger.info(f"ben_insurance_policies: {encrypted_count} encrypted, {skipped_count} skipped")
    return encrypted_count


def encrypt_ben_checks(session, dry_run=False, batch_size=100):
    """Encrypt PII fields and JSONB payloads on ben_eligibility_checks."""
    from app.models.sqlalchemy_models import BenEligibilityCheck

    total = session.query(BenEligibilityCheck).count()
    logger.info(f"ben_eligibility_checks: {total} total rows")

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        checks = session.query(BenEligibilityCheck).order_by(BenEligibilityCheck.id).offset(offset).limit(batch_size).all()
        if not checks:
            break

        batch_encrypted = 0
        for chk in checks:
            # Use subscriber_name as sentinel for string PII
            if chk.subscriber_name and is_pii_encrypted(chk.subscriber_name):
                skipped_count += 1
                continue

            # Skip rows with no PII to encrypt
            has_pii = any([
                chk.subscriber_name, chk.subscriber_member_id,
                chk.subscriber_phone, chk.subscriber_email,
                chk.dependent_name, chk.request_payload, chk.response_payload,
            ])
            if not has_pii:
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt check {chk.id}")
                encrypted_count += 1
                continue

            # Re-set PII fields to trigger TypeDecorator encryption
            if chk.subscriber_name:
                chk.subscriber_name = chk.subscriber_name
            if chk.subscriber_member_id:
                chk.subscriber_member_id = chk.subscriber_member_id
            if chk.subscriber_phone:
                chk.subscriber_phone = chk.subscriber_phone
            if chk.subscriber_email:
                chk.subscriber_email = chk.subscriber_email
            if chk.dependent_name:
                chk.dependent_name = chk.dependent_name
            if chk.subscriber_dob_from_response:
                chk.subscriber_dob_from_response = chk.subscriber_dob_from_response
            if chk.dependent_dob_from_response:
                chk.dependent_dob_from_response = chk.dependent_dob_from_response
            if chk.request_payload:
                chk.request_payload = chk.request_payload
            if chk.response_payload:
                chk.response_payload = chk.response_payload

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_encrypted} checks encrypted")

        offset += batch_size

    logger.info(f"ben_eligibility_checks: {encrypted_count} encrypted, {skipped_count} skipped")
    return encrypted_count


def main():
    parser = argparse.ArgumentParser(description="Encrypt existing BEN table PII data")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing")
    parser.add_argument("--batch-size", type=int, default=100, help="Rows per commit batch")
    args = parser.parse_args()

    if not is_pii_encryption_enabled():
        logger.error("PII_ENCRYPTION_KEY is not configured. Cannot encrypt data.")
        sys.exit(1)

    logger.info(f"Starting BEN data encryption (dry_run={args.dry_run}, batch_size={args.batch_size})")

    session = get_unscoped_session()
    try:
        p = encrypt_ben_patients(session, dry_run=args.dry_run, batch_size=args.batch_size)
        pol = encrypt_ben_policies(session, dry_run=args.dry_run, batch_size=args.batch_size)
        c = encrypt_ben_checks(session, dry_run=args.dry_run, batch_size=args.batch_size)

        logger.info(f"Done. Totals: {p} patients, {pol} policies, {c} checks encrypted")
    except Exception as e:
        logger.error(f"Encryption failed: {e}")
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
