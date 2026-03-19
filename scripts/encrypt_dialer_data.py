"""
Batch encryption of existing power_dialer_leads PII data.

Run via ECS one-off task after deploying migration 080.
Uses unscoped session (no RLS) to process all orgs.

Usage:
    python scripts/encrypt_dialer_data.py                  # Live run
    python scripts/encrypt_dialer_data.py --dry-run        # Preview only
    python scripts/encrypt_dialer_data.py --batch-size 250 # Custom batch size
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
from app.core.pii_masking import mask_phone


def get_unscoped_session():
    engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
    Session = sessionmaker(bind=engine)
    return Session()


def encrypt_dialer_leads(session, dry_run=False, batch_size=500):
    """Encrypt PII fields on power_dialer_leads and compute hashes."""
    from app.models.sqlalchemy_models import PowerDialerLead

    total = session.query(PowerDialerLead).count()
    logger.info(f"power_dialer_leads: {total} total rows")

    encrypted_count = 0
    skipped_count = 0
    offset = 0

    # PII string fields to re-set (triggers TypeDecorator encryption)
    pii_fields = [
        'full_name', 'phone_number', 'phone_raw',
        'contact_name', 'contact_phone', 'contact_email', 'contact_address',
        'contact_city', 'contact_zip',
        'patient_name',
        'ec1_name', 'ec1_phone', 'ec1_email',
        'ec2_name', 'ec2_phone', 'ec2_email',
        'policy_number', 'group_id', 'primary_subscriber',
    ]
    # Date fields (EncryptedDate)
    date_fields = ['patient_dob', 'subscriber_dob']

    while offset < total:
        leads = session.query(PowerDialerLead).order_by(PowerDialerLead.id).offset(offset).limit(batch_size).all()
        if not leads:
            break

        batch_encrypted = 0
        for lead in leads:
            # Check if already encrypted (use phone_number as sentinel)
            if lead.phone_number and is_pii_encrypted(lead.phone_number):
                skipped_count += 1
                continue

            if dry_run:
                logger.info(f"  [DRY RUN] Would encrypt lead {lead.id} - {mask_phone(lead.phone_number or '')}")
                encrypted_count += 1
                continue

            # Re-set PII fields to trigger TypeDecorator encryption
            for field in pii_fields:
                val = getattr(lead, field, None)
                if val:
                    setattr(lead, field, val)

            for field in date_fields:
                val = getattr(lead, field, None)
                if val:
                    setattr(lead, field, val)

            # Compute hash columns
            lead.phone_number_hash = compute_pii_hash(lead.phone_number, "phone") if lead.phone_number else None
            lead.phone_raw_hash = compute_pii_hash(lead.phone_raw, "phone") if lead.phone_raw else None
            lead.contact_email_hash = compute_pii_hash(lead.contact_email, "email") if lead.contact_email else None

            batch_encrypted += 1
            encrypted_count += 1

        if not dry_run and batch_encrypted > 0:
            session.commit()
            logger.info(f"  Committed batch at offset {offset}: {batch_encrypted} leads encrypted")

        offset += batch_size

    logger.info(f"power_dialer_leads: {encrypted_count} encrypted, {skipped_count} skipped (already encrypted)")
    return encrypted_count


def main():
    parser = argparse.ArgumentParser(description="Encrypt existing power_dialer_leads PII data")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing")
    parser.add_argument("--batch-size", type=int, default=500, help="Rows per commit batch")
    args = parser.parse_args()

    if not is_pii_encryption_enabled():
        logger.error("PII_ENCRYPTION_KEY is not configured. Cannot encrypt data.")
        sys.exit(1)

    logger.info(f"Starting dialer data encryption (dry_run={args.dry_run}, batch_size={args.batch_size})")

    session = get_unscoped_session()
    try:
        count = encrypt_dialer_leads(session, dry_run=args.dry_run, batch_size=args.batch_size)
        logger.info(f"Done. {count} leads encrypted")
    except Exception as e:
        logger.error(f"Encryption failed: {e}")
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
