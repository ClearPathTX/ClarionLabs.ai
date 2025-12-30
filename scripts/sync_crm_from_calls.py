#!/usr/bin/env python3
"""
Sync CRM Enhancement data from Call Level Data

This script populates crm_enhancement table from call_level_data
WITHOUT modifying the database schema - works with existing columns only.

Usage:
    python3 scripts/sync_crm_from_calls.py [--backfill] [--dry-run]

Options:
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


def sync_calls_to_crm(backfill=False, dry_run=False):
    """
    Sync calls from call_level_data to crm_enhancement

    Args:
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
                # Generate lead ID (format: L-{call_id})
                lead_id = f"L-{call['call_id']}"

                # Get campaign name
                campaign_name = get_campaign_name(call['campaign_id'], cursor)

                # Determine lead source based on available data
                if call['city'] and call['state']:
                    lead_source = f"Google Ads - {call['city']}, {call['state']}"
                else:
                    lead_source = "Google Ads"

                # Determine initial status based on call duration
                # Short calls (<30 sec) = "Not Interested", longer = "New Lead"
                if call['call_duration_seconds'] and call['call_duration_seconds'] < 30:
                    status = "Not Interested"
                elif call['call_duration_seconds'] and call['call_duration_seconds'] >= 180:
                    status = "Contacted"
                else:
                    status = "New Lead"

                # Insert into crm_enhancement (without ON CONFLICT since there's no unique constraint)
                insert_query = """
                    INSERT INTO crm_enhancement (
                        lead_id,
                        gclid,
                        campaign_id,
                        campaign_name,
                        ad_group_id,
                        status,
                        lead_created_at,
                        vob_verified,
                        admitted,
                        lead_source,
                        created_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                """

                cursor.execute(insert_query, (
                    lead_id,
                    call['gclid'],
                    call['campaign_id'],
                    campaign_name,
                    call['ad_group_id'],
                    status,
                    call['call_datetime'],  # Use call_datetime as lead_created_at
                    False,  # vob_verified default to False
                    False,  # admitted default to False
                    lead_source,
                    datetime.now()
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
  python3 scripts/sync_crm_from_calls.py

  # Backfill all historical calls
  python3 scripts/sync_crm_from_calls.py --backfill

  # Test what would be synced without making changes
  python3 scripts/sync_crm_from_calls.py --backfill --dry-run
        """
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
        synced = sync_calls_to_crm(backfill=args.backfill, dry_run=args.dry_run)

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
