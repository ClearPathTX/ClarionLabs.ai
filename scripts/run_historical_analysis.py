#!/usr/bin/env python3
"""
Manual Script: Trigger Historical Search Term Analysis

This script runs the ONE-TIME historical analysis task manually.
Use this to process all historical data immediately after deployment.

Usage:
    python scripts/run_historical_analysis.py

What it does:
    1. Analyzes ALL 730+ days of search term data
    2. Generates top 50 keyword opportunities per campaign
    3. Generates top 50 negative keywords per campaign
    4. Establishes baseline for weekly incremental learning

Estimated Runtime: 5-15 minutes depending on data volume
"""

import os
import sys
from datetime import datetime

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from app.workers.search_term_tasks import optimize_search_terms_historical


def main():
    """Run historical analysis manually"""

    print("\n" + "="*80)
    print("CLEARPATH ML ANALYTICS - HISTORICAL SEARCH TERM ANALYSIS")
    print("="*80)
    print(f"Started at: {datetime.utcnow().isoformat()}")
    print("")
    print("What will happen:")
    print("  1. Process ALL 730+ days of search term historical data")
    print("  2. Analyze each campaign separately")
    print("  3. Score keyword opportunities (0-100)")
    print("  4. Score negative keywords (0-100)")
    print("  5. Save top 50 of each per campaign to database")
    print("  6. Establish baseline for weekly incremental analysis")
    print("")
    print("⏱️  Estimated runtime: 5-15 minutes")
    print("⚠️  Do NOT interrupt this process!")
    print("")
    print("-"*80)
    print("")

    try:
        # Run the task synchronously (not via Celery)
        logger.info("Starting historical analysis task...")
        result = optimize_search_terms_historical.apply()

        # Get result
        if result:
            print(f"\n✅ SUCCESS!\n")
            print(f"Status: {result.get('status')}")
            print(f"Total campaigns: {result.get('total_campaigns')}")
            print(f"Processed: {result.get('processed_campaigns')}")
            print(f"Keyword opportunities: {result.get('keyword_recommendations')}")
            print(f"Negative keywords: {result.get('negative_recommendations')}")
            print(f"Data analyzed: {result.get('data_analyzed')}")
            print(f"Next step: {result.get('next_step')}")
            print(f"Completed at: {result.get('timestamp')}")
        else:
            print(f"\n⚠️  Task returned no result (may still be processing in background)")
            print(f"Check logs for details")

    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        logger.error(f"Historical analysis failed: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    print("\n" + "="*80)
    print("✅ Historical analysis complete!")
    print("="*80)
    print("")
    print("Next steps:")
    print("  1. Weekly optimization will run automatically: Sunday 2:30 AM")
    print("  2. Daily measurement runs: 6 AM (measures 7-day-old recommendations)")
    print("  3. Weekly trend analysis: Monday 3 AM (learns from results)")
    print("")
    print("To view recommendations:")
    print("  - Query search_term_keyword_recommendations table")
    print("  - Query search_term_negative_recommendations table")
    print("  - Use API endpoints in Phase 4")
    print("")


if __name__ == "__main__":
    main()
