"""
Batch encryption of existing CPTS-shared table PII data.

Run via ECS one-off task after deploying migration 088.
Uses unscoped session (no RLS) to process all orgs.

IMPORTANT: CPTS Backend must be updated with PII encryption key + write-path
hashes BEFORE running this script on shared tables.

Tables:
    - crm_enhancement
    - call_level_data
    - organization_salesforce_leads
    - organization_salesforce_contacts

Usage:
    python scripts/encrypt_cpts_tables_data.py                  # Live run
    python scripts/encrypt_cpts_tables_data.py --dry-run        # Preview only
    python scripts/encrypt_cpts_tables_data.py --batch-size 50  # Custom batch size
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
    is_pii_encrypted,
    compute_pii_hash,
    is_pii_encryption_enabled,
)
from app.core.pii_masking import mask_name, mask_phone, mask_email


def get_unscoped_session():
    """Create a session without RLS (for cross-org batch processing)."""
    engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
    Session = sessionmaker(bind=engine)
    return Session()


def encrypt_crm_enhancement(session, dry_run=False, batch_size=200):
    """Encrypt PII fields on crm_enhancement and compute hashes."""
    from app.models.sqlalchemy_models import CRMEnhancement

    total = session.query(CRMEnhancement).count()
    logger.info(f"crm_enhancement: {total} total rows")

    pii_fields = [
        'name', 'phone',  # legacy
        'contact_name', 'contact_phone', 'contact_email',
        'contact_address', 'contact_city', 'contact_zip',
    ]

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        batch = (
            session.query(CRMEnhancement)
            .order_by(CRMEnhancement.id)
            .offset(offset)
            .limit(batch_size)
            .all()
        )
        if not batch:
            break

        batch_encrypted = 0
        for record in batch:
            # Idempotent check: use contact_name as sentinel
            sentinel = record.contact_name or record.name
            if sentinel and is_pii_encrypted(sentinel):
                skipped_count += 1
                continue

            # Compute hashes from plaintext before encryption
            if record.contact_phone and not record.contact_phone_hash:
                record.contact_phone_hash = compute_pii_hash(record.contact_phone, "phone")
            if record.contact_email and not record.contact_email_hash:
                record.contact_email_hash = compute_pii_hash(record.contact_email, "email")
            if record.contact_name and not record.contact_name_hash:
                record.contact_name_hash = compute_pii_hash(record.contact_name, "name")

            if dry_run:
                logger.info(f"[DRY RUN] Would encrypt crm_enhancement id={record.id}")
                encrypted_count += 1
                continue

            # Re-set fields to trigger TypeDecorator encryption
            for field in pii_fields:
                val = getattr(record, field, None)
                if val:
                    setattr(record, field, val)

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"Committed batch at offset {offset}: {batch_encrypted} records encrypted")

        offset += batch_size

    logger.info(f"crm_enhancement: encrypted={encrypted_count}, skipped={skipped_count}")
    return encrypted_count


def encrypt_call_level_data(session, dry_run=False, batch_size=500):
    """Encrypt PII fields on call_level_data using raw SQL.

    Uses raw SQL because call_level_data has composite PK (call_id, organization_id)
    and SQLAlchemy ORM bulk updates fail when duplicate call_ids exist across orgs.
    """
    from sqlalchemy import text
    from app.core.pii_encryption import encrypt_pii

    total = session.execute(text("SELECT count(*) FROM call_level_data")).scalar()
    logger.info(f"call_level_data: {total} total rows")

    pii_fields = ['caller_phone', 'transcript', 'city', 'zip_code']

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        rows = session.execute(
            text("SELECT call_id, organization_id, caller_phone, transcript, city, zip_code "
                 "FROM call_level_data ORDER BY call_id, organization_id LIMIT :limit OFFSET :offset"),
            {"limit": batch_size, "offset": offset}
        ).fetchall()
        if not rows:
            break

        batch_encrypted = 0
        for row in rows:
            call_id, org_id, caller_phone, transcript, city, zip_code = row

            # Idempotent check
            if caller_phone and is_pii_encrypted(caller_phone):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"[DRY RUN] Would encrypt call_level_data call_id={call_id}")
                encrypted_count += 1
                continue

            enc_phone = encrypt_pii(caller_phone) if caller_phone else None
            enc_transcript = encrypt_pii(transcript) if transcript else None
            enc_city = encrypt_pii(city) if city else None
            enc_zip = encrypt_pii(zip_code) if zip_code else None
            phone_hash = compute_pii_hash(caller_phone, "phone") if caller_phone else None

            session.execute(
                text("UPDATE call_level_data SET caller_phone=:phone, transcript=:transcript, "
                     "city=:city, zip_code=:zip, caller_phone_hash=:ph "
                     "WHERE call_id=:cid AND organization_id=:oid"),
                {"phone": enc_phone, "transcript": enc_transcript, "city": enc_city,
                 "zip": enc_zip, "ph": phone_hash, "cid": call_id, "oid": org_id}
            )

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"Committed batch at offset {offset}: {batch_encrypted} records encrypted")

        offset += batch_size

    logger.info(f"call_level_data: encrypted={encrypted_count}, skipped={skipped_count}")
    return encrypted_count


def encrypt_salesforce_leads(session, dry_run=False, batch_size=200):
    """Encrypt PII fields on organization_salesforce_leads and compute hashes."""
    from app.models.sqlalchemy_models import OrganizationSalesforceLead

    total = session.query(OrganizationSalesforceLead).count()
    logger.info(f"organization_salesforce_leads: {total} total rows")

    pii_fields = [
        'first_name', 'last_name', 'name',
        'email', 'phone', 'mobile_phone', 'fax',
        'street', 'city', 'postal_code',
    ]

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        batch = (
            session.query(OrganizationSalesforceLead)
            .order_by(OrganizationSalesforceLead.id)
            .offset(offset)
            .limit(batch_size)
            .all()
        )
        if not batch:
            break

        batch_encrypted = 0
        for record in batch:
            # Idempotent check: use email as sentinel
            sentinel = record.email or record.first_name
            if sentinel and is_pii_encrypted(sentinel):
                skipped_count += 1
                continue

            # Compute hashes from plaintext before encryption
            if record.email and not record.email_hash:
                record.email_hash = compute_pii_hash(record.email, "email")
            if record.phone and not record.phone_hash:
                record.phone_hash = compute_pii_hash(record.phone, "phone")
            if record.name and not record.name_hash:
                record.name_hash = compute_pii_hash(record.name, "name")

            if dry_run:
                logger.info(f"[DRY RUN] Would encrypt salesforce_lead id={record.id}")
                encrypted_count += 1
                continue

            # Re-set fields to trigger TypeDecorator encryption
            for field in pii_fields:
                val = getattr(record, field, None)
                if val:
                    setattr(record, field, val)

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"Committed batch at offset {offset}: {batch_encrypted} records encrypted")

        offset += batch_size

    logger.info(f"organization_salesforce_leads: encrypted={encrypted_count}, skipped={skipped_count}")
    return encrypted_count


def encrypt_salesforce_contacts(session, dry_run=False, batch_size=200):
    """Encrypt PII fields on organization_salesforce_contacts and compute hashes."""
    from app.models.sqlalchemy_models import OrganizationSalesforceContact

    total = session.query(OrganizationSalesforceContact).count()
    logger.info(f"organization_salesforce_contacts: {total} total rows")

    pii_fields = [
        'first_name', 'last_name', 'name',
        'email', 'phone', 'mobile_phone', 'home_phone', 'other_phone', 'fax',
        'assistant_name', 'assistant_phone',
        'mailing_street', 'mailing_city', 'mailing_postal_code',
        'other_street', 'other_city', 'other_postal_code',
    ]
    # birthdate is EncryptedDate — re-setting triggers TypeDecorator too
    date_fields = ['birthdate']

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    while offset < total:
        batch = (
            session.query(OrganizationSalesforceContact)
            .order_by(OrganizationSalesforceContact.id)
            .offset(offset)
            .limit(batch_size)
            .all()
        )
        if not batch:
            break

        batch_encrypted = 0
        for record in batch:
            # Idempotent check: use email as sentinel
            sentinel = record.email or record.first_name
            if sentinel and is_pii_encrypted(sentinel):
                skipped_count += 1
                continue

            # Compute hashes from plaintext before encryption
            if record.email and not record.email_hash:
                record.email_hash = compute_pii_hash(record.email, "email")
            if record.phone and not record.phone_hash:
                record.phone_hash = compute_pii_hash(record.phone, "phone")
            if record.name and not record.name_hash:
                record.name_hash = compute_pii_hash(record.name, "name")

            if dry_run:
                logger.info(f"[DRY RUN] Would encrypt salesforce_contact id={record.id}")
                encrypted_count += 1
                continue

            # Re-set fields to trigger TypeDecorator encryption
            for field in pii_fields:
                val = getattr(record, field, None)
                if val:
                    setattr(record, field, val)
            for field in date_fields:
                val = getattr(record, field, None)
                if val:
                    setattr(record, field, val)

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"Committed batch at offset {offset}: {batch_encrypted} records encrypted")

        offset += batch_size

    logger.info(f"organization_salesforce_contacts: encrypted={encrypted_count}, skipped={skipped_count}")
    return encrypted_count


def main():
    parser = argparse.ArgumentParser(description="Encrypt PII data on CPTS-shared tables")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing")
    parser.add_argument("--batch-size", type=int, default=200, help="Records per batch (default: 200)")
    args = parser.parse_args()

    if not is_pii_encryption_enabled():
        logger.error("PII_ENCRYPTION_KEY is not configured. Cannot encrypt data.")
        sys.exit(1)

    if not getattr(settings, "PII_HASH_KEY", None):
        logger.error("PII_HASH_KEY is not configured. Cannot compute search hashes.")
        sys.exit(1)

    session = get_unscoped_session()

    try:
        logger.info("=" * 60)
        logger.info("CPTS-shared tables PII encryption")
        logger.info(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
        logger.info(f"Batch size: {args.batch_size}")
        logger.info("=" * 60)

        total = 0
        total += encrypt_crm_enhancement(session, args.dry_run, args.batch_size)
        total += encrypt_call_level_data(session, args.dry_run, args.batch_size)
        total += encrypt_salesforce_leads(session, args.dry_run, args.batch_size)
        total += encrypt_salesforce_contacts(session, args.dry_run, args.batch_size)

        logger.info("=" * 60)
        logger.info(f"Total records {'would be' if args.dry_run else ''} encrypted: {total}")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"Encryption failed: {e}", exc_info=True)
        session.rollback()
        sys.exit(1)
    finally:
        session.close()


if __name__ == "__main__":
    main()
