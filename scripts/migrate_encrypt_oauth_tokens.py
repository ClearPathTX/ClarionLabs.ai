#!/usr/bin/env python3
"""
Migrate OAuth Tokens to Encrypted Storage

This script encrypts all plaintext OAuth tokens stored in saas_oauth_connections.
It's idempotent - already encrypted tokens will be skipped.

Prerequisites:
- ENCRYPTION_KEY must be set in environment variables
- Database migrations must be applied (alembic upgrade head)

Usage:
    python scripts/migrate_encrypt_oauth_tokens.py [--dry-run]

Options:
    --dry-run   Show what would be encrypted without making changes
"""

import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime
from loguru import logger

from app.db.session import SessionLocal
from app.models.saas_models import SaaSoAuthConnection
from app.core.encryption import encrypt_token, is_encrypted


def migrate_tokens(dry_run: bool = False):
    """
    Encrypt all plaintext OAuth tokens in the database.

    Args:
        dry_run: If True, show what would be done without making changes
    """
    logger.info("Starting OAuth token encryption migration...")

    if dry_run:
        logger.info("DRY RUN MODE - No changes will be made")

    db = SessionLocal()

    try:
        # Get all OAuth connections
        connections = db.query(SaaSoAuthConnection).all()
        logger.info(f"Found {len(connections)} OAuth connections to process")

        encrypted_count = 0
        already_encrypted_count = 0
        error_count = 0

        for conn in connections:
            try:
                needs_update = False

                # Check and encrypt access token
                if conn.access_token_encrypted:
                    if is_encrypted(conn.access_token_encrypted):
                        logger.debug(f"Connection {conn.id} ({conn.service}): access token already encrypted")
                    else:
                        if not dry_run:
                            conn.access_token_encrypted = encrypt_token(conn.access_token_encrypted)
                        needs_update = True
                        logger.info(f"Connection {conn.id} ({conn.service}): encrypting access token")

                # Check and encrypt refresh token
                if conn.refresh_token_encrypted:
                    if is_encrypted(conn.refresh_token_encrypted):
                        logger.debug(f"Connection {conn.id} ({conn.service}): refresh token already encrypted")
                    else:
                        if not dry_run:
                            conn.refresh_token_encrypted = encrypt_token(conn.refresh_token_encrypted)
                        needs_update = True
                        logger.info(f"Connection {conn.id} ({conn.service}): encrypting refresh token")

                if needs_update:
                    if not dry_run:
                        conn.updated_at = datetime.utcnow()
                    encrypted_count += 1
                else:
                    already_encrypted_count += 1

            except Exception as e:
                logger.error(f"Error processing connection {conn.id}: {e}")
                error_count += 1

        if not dry_run:
            db.commit()
            logger.info("Changes committed to database")

        # Summary
        logger.info("=" * 50)
        logger.info("Migration Summary:")
        logger.info(f"  Total connections: {len(connections)}")
        logger.info(f"  Newly encrypted: {encrypted_count}")
        logger.info(f"  Already encrypted: {already_encrypted_count}")
        logger.info(f"  Errors: {error_count}")

        if dry_run:
            logger.info("DRY RUN COMPLETE - Run without --dry-run to apply changes")
        else:
            logger.info("Migration complete!")

        return error_count == 0

    except Exception as e:
        logger.error(f"Migration failed: {e}")
        db.rollback()
        return False

    finally:
        db.close()


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Encrypt OAuth tokens stored in plaintext"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes"
    )
    args = parser.parse_args()

    # Configure logging
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        level="INFO"
    )

    # Check ENCRYPTION_KEY is set
    from app.core.config import settings
    if not settings.ENCRYPTION_KEY:
        logger.error("ENCRYPTION_KEY is not set in environment variables!")
        logger.error("Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
        sys.exit(1)

    success = migrate_tokens(dry_run=args.dry_run)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
