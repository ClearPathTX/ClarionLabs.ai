#!/usr/bin/env python3
"""
Sync CRM Enhancement data from Call Level Data

Populates crm_enhancement from call_level_data via the universal intake
service (create_prospect_from_source), which handles cross-source phone
dedup, GCLID dedup, PII encryption, workflow rules, and audit logging.

All new leads enter as status='prospect' so reps can manually qualify
and convert them to opportunities.

Usage:
    python3 scripts/sync_crm_from_calls.py --org-id <ORG_ID> [--backfill] [--dry-run]

Options:
    --org-id      Organization ID (required for multi-tenant isolation)
    --backfill    Sync all historical calls (default: only new calls)
    --dry-run     Show what would be synced without making changes
"""

import os
import sys
from typing import Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

# Add parent directory to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


def _get_campaign_name(db: Session, campaign_id: Optional[str]) -> str:
    """Get campaign name from campaign_performance table."""
    if not campaign_id:
        return "Unknown Campaign"
    try:
        result = db.execute(
            text("SELECT campaign_name FROM campaign_performance WHERE campaign_id = :cid LIMIT 1"),
            {"cid": campaign_id},
        ).fetchone()
        return result[0] if result else f"Campaign {campaign_id}"
    except Exception as e:
        logger.warning(f"Could not fetch campaign name for {campaign_id}: {e}")
        return f"Campaign {campaign_id}"


def sync_calls_to_crm(
    org_id: str,
    *,
    backfill: bool = False,
    dry_run: bool = False,
    db: Optional[Session] = None,
) -> int:
    """
    Sync calls from call_level_data to crm_enhancement as prospects.

    Routes every call through create_prospect_from_source() so Google Ads
    prospects get the same treatment as CTM and Meta: cross-source phone
    dedup, PII encryption, workflow rules, and audit logging.

    Args:
        org_id: Organization ID (required for multi-tenant isolation).
        backfill: If True, sync all calls. If False, only last 30 days.
        dry_run: If True, report what would be synced without changes.
        db: SQLAlchemy session. If None, creates one (for CLI usage).

    Returns:
        Number of new prospects created (excludes deduped).
    """
    from app.services.crm_prospect_intake import create_prospect_from_source

    owns_session = db is None
    if owns_session:
        from app.db.session import SessionLocal
        db = SessionLocal()

    try:
        logger.info(
            f"[GOOGLE-ADS-SYNC] Starting for org {org_id} | "
            f"{'BACKFILL ALL' if backfill else 'NEW ONLY'} | "
            f"{'DRY RUN' if dry_run else 'LIVE'}"
        )

        # Find calls not yet in CRM (by GCLID)
        time_filter = "" if backfill else "AND cld.call_datetime >= NOW() - INTERVAL '30 days'"
        query = text(f"""
            SELECT
                cld.gclid,
                cld.call_id,
                cld.caller_phone,
                cld.call_datetime,
                cld.call_duration_seconds,
                cld.campaign_id,
                cld.ad_group_id,
                cld.city,
                cld.state,
                cld.keyword
            FROM call_level_data cld
            LEFT JOIN crm_enhancement crm ON cld.gclid = crm.gclid
            WHERE cld.gclid IS NOT NULL
            AND crm.gclid IS NULL
            {time_filter}
            ORDER BY cld.call_datetime ASC
        """)

        rows = db.execute(query).fetchall()
        logger.info(f"[GOOGLE-ADS-SYNC] Found {len(rows)} calls to sync")

        if not rows:
            return 0

        for i, row in enumerate(rows[:5], 1):
            logger.info(f"  {i}. {row.call_datetime} | {row.caller_phone} | {row.keyword}")

        if dry_run:
            logger.info(f"[GOOGLE-ADS-SYNC] DRY RUN: would sync {len(rows)} calls")
            return len(rows)

        synced = 0
        deduped = 0
        errors = 0

        for row in rows:
            try:
                campaign_name = _get_campaign_name(db, row.campaign_id)

                if row.city and row.state:
                    lead_source = f"Google Ads - {row.city}, {row.state}"
                else:
                    lead_source = "Google Ads"

                lead, action = create_prospect_from_source(
                    db=db,
                    org_id=org_id,
                    contact_phone=row.caller_phone,
                    contact_city=row.city,
                    contact_state=row.state,
                    lead_source=lead_source,
                    attribution_channel="google_ads",
                    match_method="gclid",
                    gclid=row.gclid,
                    campaign_id=str(row.campaign_id) if row.campaign_id else None,
                    campaign_name=campaign_name,
                    ad_group_id=str(row.ad_group_id) if row.ad_group_id else None,
                )
                db.commit()

                if action == "created":
                    synced += 1
                else:
                    deduped += 1

                if (synced + deduped) % 50 == 0:
                    logger.info(
                        f"[GOOGLE-ADS-SYNC] Progress: {synced} created, "
                        f"{deduped} deduped / {len(rows)} total"
                    )

            except Exception as e:
                logger.error(f"[GOOGLE-ADS-SYNC] Error syncing call {row.call_id}: {e}")
                errors += 1
                db.rollback()

        logger.info(
            f"[GOOGLE-ADS-SYNC] Complete: {synced} created, {deduped} deduped, {errors} errors"
        )
        return synced

    except Exception as e:
        logger.error(f"[GOOGLE-ADS-SYNC] Fatal error: {e}")
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def main():
    """CLI entry point."""
    import argparse
    from dotenv import load_dotenv
    load_dotenv()

    parser = argparse.ArgumentParser(
        description='Sync CRM data from call_level_data',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Sync only new calls (last 30 days)
  python3 scripts/sync_crm_from_calls.py --org-id <ORG_ID>

  # Backfill all historical calls
  python3 scripts/sync_crm_from_calls.py --org-id <ORG_ID> --backfill

  # Test what would be synced without making changes
  python3 scripts/sync_crm_from_calls.py --org-id <ORG_ID> --backfill --dry-run
        """
    )

    parser.add_argument('--org-id', required=True, help='Organization ID')
    parser.add_argument('--backfill', action='store_true', help='Sync all historical calls')
    parser.add_argument('--dry-run', action='store_true', help='Show without making changes')

    args = parser.parse_args()

    try:
        synced = sync_calls_to_crm(org_id=args.org_id, backfill=args.backfill, dry_run=args.dry_run)
        if args.dry_run:
            logger.info(f"Run without --dry-run to actually sync {synced} records")
        else:
            logger.success(f"Successfully synced {synced} calls to CRM!")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Sync failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
