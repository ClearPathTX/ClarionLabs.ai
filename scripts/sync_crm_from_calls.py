#!/usr/bin/env python3
"""
Sync CRM Enhancement data from Call Level Data

This script populates crm_enhancement table from call_level_data.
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
from datetime import datetime
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor
from loguru import logger

# Add parent directory to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Load environment variables
load_dotenv()

from app.core.pii_encryption import compute_pii_hash

# Database connection
DB_CONFIG = {
    'host': os.getenv('POSTGRES_SERVER'),
    'port': int(os.getenv('POSTGRES_PORT', '5432')),
    'database': os.getenv('POSTGRES_DB'),
    'user': os.getenv('POSTGRES_USER'),
    'password': os.getenv('POSTGRES_PASSWORD')
}


def get_db_connection():
    """Get database connection"""
    return psycopg2.connect(**DB_CONFIG)


def get_campaign_name(campaign_id, cursor):
    """Get campaign name from campaign_performance table"""
    if not campaign_id:
        return "Unknown Campaign"

    try:
        cursor.execute("""
            SELECT campaign_name
            FROM campaign_performance
            WHERE campaign_id = %s
            LIMIT 1
        """, (campaign_id,))

        result = cursor.fetchone()
        return result[0] if result else f"Campaign {campaign_id}"
    except Exception as e:
        logger.warning(f"Could not fetch campaign name for {campaign_id}: {e}")
        return f"Campaign {campaign_id}"


def sync_calls_to_crm(org_id, backfill=False, dry_run=False):
    """
    Sync calls from call_level_data to crm_enhancement as prospects.

    Args:
        org_id: Organization ID (required for multi-tenant isolation).
        backfill: If True, sync all calls. If False, only sync new calls not in CRM.
        dry_run: If True, don't make any changes, just report what would be done.
    """
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)

    try:
        logger.info("Starting CRM sync from call_level_data...")
        logger.info(f"Mode: {'BACKFILL ALL' if backfill else 'NEW ONLY'} | {'DRY RUN' if dry_run else 'LIVE'}")

        # Find calls that are not in CRM (by GCLID)
        if backfill:
            # Sync all calls
            query = """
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
                ORDER BY cld.call_datetime ASC
            """
        else:
            # Only sync recent calls (last 30 days)
            query = """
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
                AND cld.call_datetime >= NOW() - INTERVAL '30 days'
                ORDER BY cld.call_datetime ASC
            """

        cursor.execute(query)
        calls_to_sync = cursor.fetchall()

        logger.info(f"Found {len(calls_to_sync)} calls to sync to CRM")

        if len(calls_to_sync) == 0:
            logger.success("✅ CRM is up to date! No calls to sync.")
            return 0

        # Show sample of what will be synced
        logger.info(f"\nSample of calls to sync (first 5):")
        for i, call in enumerate(calls_to_sync[:5], 1):
            logger.info(f"  {i}. {call['call_datetime']} | {call['caller_phone']} | {call['keyword']}")

        if dry_run:
            logger.info(f"\n🔍 DRY RUN: Would sync {len(calls_to_sync)} calls (no changes made)")
            return len(calls_to_sync)

        # Insert records into CRM
        synced_count = 0
        errors = 0

        for call in calls_to_sync:
            try:
                import uuid as _uuid
                lead_id = f"PROSPECT-{_uuid.uuid4().hex[:12].upper()}"

                # Get campaign name
                campaign_name = get_campaign_name(call['campaign_id'], cursor)

                # Lead source with optional geo info
                if call['city'] and call['state']:
                    lead_source = f"Google Ads - {call['city']}, {call['state']}"
                else:
                    lead_source = "Google Ads"

                # All leads enter as prospects — reps convert manually
                status = "prospect"

                # Compute phone hash for cross-source dedup
                phone_hash = None
                caller_phone = call.get('caller_phone')
                if caller_phone:
                    phone_hash = compute_pii_hash(caller_phone, "phone")

                insert_query = """
                    INSERT INTO crm_enhancement (
                        lead_id,
                        organization_id,
                        gclid,
                        campaign_id,
                        campaign_name,
                        ad_group_id,
                        status,
                        lead_source,
                        attribution_channel,
                        match_method,
                        contact_phone_hash,
                        is_manual_entry,
                        lead_created_at,
                        vob_verified,
                        admitted,
                        created_at,
                        updated_at,
                        last_activity_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s
                    )
                """

                now = datetime.now()
                cursor.execute(insert_query, (
                    lead_id,
                    org_id,
                    call['gclid'],
                    call['campaign_id'],
                    campaign_name,
                    call['ad_group_id'],
                    status,
                    lead_source,
                    'google_ads',       # attribution_channel
                    'gclid',            # match_method
                    phone_hash,
                    False,              # is_manual_entry
                    call['call_datetime'],
                    False,              # vob_verified
                    False,              # admitted
                    now,
                    now,
                    now,
                ))

                conn.commit()  # Commit each record individually
                synced_count += 1

                if synced_count % 50 == 0:
                    logger.info(f"Synced {synced_count}/{len(calls_to_sync)} records...")

            except Exception as e:
                import traceback
                logger.error(f"Error syncing call {call['call_id']}: {e}")
                if '--debug' in sys.argv:
                    logger.debug(traceback.format_exc())
                errors += 1
                conn.rollback()  # Rollback failed transaction
                continue

        logger.success(f"\n✅ Sync complete!")
        logger.info(f"   Synced: {synced_count} records")
        if errors > 0:
            logger.warning(f"   Errors: {errors} records failed")

        return synced_count

    except Exception as e:
        logger.error(f"Fatal error during sync: {e}")
        conn.rollback()
        raise

    finally:
        cursor.close()
        conn.close()


def main():
    """Main entry point"""
    import argparse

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

    parser.add_argument(
        '--org-id',
        required=True,
        help='Organization ID (required for multi-tenant isolation)'
    )

    parser.add_argument(
        '--backfill',
        action='store_true',
        help='Sync all historical calls (default: only new calls from last 30 days)'
    )

    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Show what would be synced without making changes'
    )

    args = parser.parse_args()

    try:
        synced = sync_calls_to_crm(org_id=args.org_id, backfill=args.backfill, dry_run=args.dry_run)

        if args.dry_run:
            logger.info(f"\n💡 Run without --dry-run to actually sync {synced} records")
        else:
            logger.success(f"\n🎉 Successfully synced {synced} calls to CRM!")

        sys.exit(0)

    except Exception as e:
        logger.error(f"❌ Sync failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
