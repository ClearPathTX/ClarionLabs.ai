#!/usr/bin/env python3
"""
Backfill script to link existing recommendations to Google Ads changes.

This script processes recommendations from the past 30 days and attempts to
link them to actual Google Ads changes using the automatic matching logic.

Usage:
    python scripts/backfill_recommendation_linkages.py [--days 30] [--dry-run]

Options:
    --days:      Number of days to backfill (default: 30)
    --dry-run:   Show what would be done without making changes
"""
import sys
import argparse
from datetime import datetime, timedelta
from loguru import logger

# Add parent directory to path
sys.path.insert(0, '/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from app.core.config import settings
from app.db.session import SessionLocal, get_marketing_db_session
from app.workers.recommendation_linkage_tasks import link_recommendations_to_changes


def setup_logger(dry_run: bool = False):
    """Configure logging for the backfill process"""
    log_level = "DEBUG" if dry_run else "INFO"
    logger.remove()  # Remove default handler
    logger.add(
        sys.stderr,
        format="<level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
        level=log_level
    )
    logger.add(
        f"/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/logs/backfill_linkages_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function} - {message}",
        level="DEBUG"
    )


def backfill_linkages(days: int = 30, dry_run: bool = False):
    """
    Backfill recommendation-change linkages for the specified number of days.

    Args:
        days: Number of days to backfill
        dry_run: If True, show what would be done without making changes
    """
    setup_logger(dry_run)

    logger.info("=" * 80)
    logger.info("RECOMMENDATION LINKAGE BACKFILL")
    logger.info("=" * 80)
    logger.info(f"Configuration: days={days}, dry_run={dry_run}")
    logger.info("")

    try:
        app_db = SessionLocal()
        marketing_db = get_marketing_db_session()

        # Count existing unlinked recommendations
        query = """
            SELECT COUNT(*)
            FROM recommendation_feedback
            WHERE implementation_date >= :cutoff_date
            AND (recommendation_feedback_id IS NULL OR recommendation_feedback_id = '')
        """
        cutoff_date = datetime.now() - timedelta(days=days)
        count_result = app_db.execute(query, {"cutoff_date": cutoff_date}).scalar()

        logger.info(f"Found {count_result} unlinked recommendations from last {days} days")
        logger.info("")

        if dry_run:
            logger.info("DRY RUN MODE: No changes will be made")
            logger.info("Sample recommendations that would be processed:")
            query = """
                SELECT id, campaign_id, recommendation_type, implementation_date
                FROM recommendation_feedback
                WHERE implementation_date >= :cutoff_date
                LIMIT 10
            """
            results = app_db.execute(query, {"cutoff_date": cutoff_date}).fetchall()
            for rec in results:
                logger.info(f"  - Rec {rec[0]}: {rec[2]} in campaign {rec[1]} (implemented {rec[3]})")
            logger.info("")
            logger.info("To execute the backfill without --dry-run flag, run:")
            logger.info(f"  python scripts/backfill_recommendation_linkages.py --days {days}")
            return

        # Process the linkages
        logger.info("Processing recommendation-change linkages...")
        logger.info("This may take a few minutes depending on the number of recommendations")
        logger.info("")

        result = link_recommendations_to_changes()

        logger.success("=" * 80)
        logger.success("BACKFILL COMPLETE")
        logger.success("=" * 80)
        logger.success(f"Status: {result.get('status')}")
        logger.success(f"Recommendations processed: {result.get('total_processed', 0)}")
        logger.success(f"Linked (perfect match): {result.get('linked', 0)}")
        logger.success(f"Ambiguous (needs review): {result.get('ambiguous', 0)}")
        logger.success(f"No match found: {result.get('no_match', 0)}")
        logger.success("")
        logger.success("Next steps:")
        logger.success("1. Review ambiguous matches at: /change-history/events?filter=needs_review")
        logger.success("2. Use API to confirm matches: POST /change-history/recommendations/{id}/confirm-change/{change_id}")
        logger.success("3. Monitor daily automatic linkage at 3:15 AM UTC")

    except Exception as e:
        logger.error(f"Backfill failed: {e}", exc_info=True)
        return False

    finally:
        app_db.close()
        marketing_db.close()

    return True


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description="Backfill recommendation-change linkages",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Backfill last 30 days (default)
  python scripts/backfill_recommendation_linkages.py

  # Backfill last 60 days
  python scripts/backfill_recommendation_linkages.py --days 60

  # Preview what would happen (dry run)
  python scripts/backfill_recommendation_linkages.py --dry-run

  # Backfill 7 days with preview
  python scripts/backfill_recommendation_linkages.py --days 7 --dry-run
        """
    )

    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Number of days to backfill (default: 30)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without making them"
    )

    args = parser.parse_args()

    # Validate days argument
    if args.days < 1 or args.days > 365:
        print("Error: --days must be between 1 and 365")
        sys.exit(1)

    # Run the backfill
    success = backfill_linkages(days=args.days, dry_run=args.dry_run)

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
