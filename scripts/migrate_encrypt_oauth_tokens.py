#!/usr/bin/env python3
"""
Migration Script: Encrypt Existing OAuth Tokens

This script migrates existing plaintext OAuth tokens to encrypted format
using Fernet symmetric encryption.

IMPORTANT:
- Make sure ENCRYPTION_KEY is set in .env before running
- Run this script once after deploying the encryption changes
- The script is idempotent - already encrypted tokens will be skipped

Usage:
    python scripts/migrate_encrypt_oauth_tokens.py

    # Dry run (no changes made):
    python scripts/migrate_encrypt_oauth_tokens.py --dry-run
"""

import os
import sys
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from sqlalchemy.orm import Session
from loguru import logger

from app.db.session import get_app_db, app_engine
from app.models.saas_models import SaaSoAuthConnection
from app.core.encryption import (
    encrypt_token,
    is_token_encrypted,
    is_encryption_configured,
    validate_encryption_setup
)


def migrate_tokens(dry_run: bool = False) -> dict:
    """
    Migrate all plaintext OAuth tokens to encrypted format.

    Args:
        dry_run: If True, only report what would be done without making changes

    Returns:
        Dictionary with migration statistics
    """
    stats = {
        "total_connections": 0,
        "access_tokens_migrated": 0,
        "refresh_tokens_migrated": 0,
        "already_encrypted": 0,
        "null_tokens": 0,
        "errors": []
    }

    # Validate encryption setup
    validation = validate_encryption_setup()
    if not validation["encryption_key_valid"]:
        logger.error("Encryption is not properly configured!")
        for error in validation["errors"]:
            logger.error(f"  - {error}")
        return stats

    logger.info("=" * 60)
    logger.info("OAuth Token Encryption Migration")
    logger.info("=" * 60)
    logger.info(f"Mode: {'DRY RUN (no changes)' if dry_run else 'LIVE'}")
    logger.info(f"Encryption configured: {validation['encryption_key_valid']}")
    logger.info("")

    # Create a database session
    db: Session = next(get_app_db())

    try:
        # Get all OAuth connections
        connections = db.query(SaaSoAuthConnection).all()
        stats["total_connections"] = len(connections)

        logger.info(f"Found {len(connections)} OAuth connections to process")
        logger.info("")

        for conn in connections:
            logger.info(f"Processing: user_id={conn.user_id}, service={conn.service}")

            # Process access token
            if conn.access_token_encrypted:
                if is_token_encrypted(conn.access_token_encrypted):
                    logger.debug(f"  Access token already encrypted")
                    stats["already_encrypted"] += 1
                else:
                    logger.info(f"  Encrypting access token...")
                    if not dry_run:
                        encrypted = encrypt_token(conn.access_token_encrypted)
                        conn.access_token_encrypted = encrypted
                    stats["access_tokens_migrated"] += 1
            else:
                stats["null_tokens"] += 1

            # Process refresh token
            if conn.refresh_token_encrypted:
                if is_token_encrypted(conn.refresh_token_encrypted):
                    logger.debug(f"  Refresh token already encrypted")
                    stats["already_encrypted"] += 1
                else:
                    logger.info(f"  Encrypting refresh token...")
                    if not dry_run:
                        encrypted = encrypt_token(conn.refresh_token_encrypted)
                        conn.refresh_token_encrypted = encrypted
                    stats["refresh_tokens_migrated"] += 1
            else:
                stats["null_tokens"] += 1

        if not dry_run:
            db.commit()
            logger.info("")
            logger.info("Changes committed to database")

    except Exception as e:
        logger.error(f"Migration error: {e}")
        stats["errors"].append(str(e))
        db.rollback()
    finally:
        db.close()

    # Print summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("Migration Summary")
    logger.info("=" * 60)
    logger.info(f"Total connections processed: {stats['total_connections']}")
    logger.info(f"Access tokens migrated: {stats['access_tokens_migrated']}")
    logger.info(f"Refresh tokens migrated: {stats['refresh_tokens_migrated']}")
    logger.info(f"Already encrypted (skipped): {stats['already_encrypted']}")
    logger.info(f"Null tokens (skipped): {stats['null_tokens']}")
    if stats["errors"]:
        logger.error(f"Errors: {len(stats['errors'])}")
        for error in stats["errors"]:
            logger.error(f"  - {error}")
    logger.info("")

    if dry_run:
        logger.info("DRY RUN COMPLETE - No changes were made")
        logger.info("Run without --dry-run to apply changes")
    else:
        logger.info("MIGRATION COMPLETE")

    return stats


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(
        description="Migrate OAuth tokens from plaintext to encrypted format"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without modifying the database"
    )

    args = parser.parse_args()

    # Check if encryption is configured
    if not is_encryption_configured():
        logger.error("ENCRYPTION_KEY is not configured in environment!")
        logger.error("Please set ENCRYPTION_KEY in .env file before running migration.")
        logger.error("Generate a key with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
        sys.exit(1)

    stats = migrate_tokens(dry_run=args.dry_run)

    # Exit with error code if there were errors
    if stats["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
