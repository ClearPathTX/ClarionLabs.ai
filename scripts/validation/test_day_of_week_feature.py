#!/usr/bin/env python3
"""
Test the new day-of-week feature
"""
import sys
import asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from app.db.session import MarketingSessionLocal
from app.llm.query_parser import QueryParser
from app.llm.data_fetcher import EnhancedDataFetcher

async def test_day_of_week_feature():
    """Test the day-of-week query feature"""

    print("=" * 80)
    print("TESTING DAY-OF-WEEK FEATURE")
    print("=" * 80)
    print()

    # Test 1: Query Parser Detection
    print("TEST 1: Query Parser Detection")
    print("-" * 80)

    parser = QueryParser()
    test_queries = [
        "Show me campaign performance by day of week",
        "What are my best days for conversions?",
        "Campaign performance per day",
        "Daily breakdown of last 30 days"
    ]

    for query in test_queries:
        parsed = parser.parse(query)
        print(f"\nQuery: '{query}'")
        print(f"  Detected dimensions: {parsed['dimensions']}")
        print(f"  Day of week detected: {'day_of_week' in parsed['dimensions']}")

    print()
    print()

    # Test 2: Data Fetcher
    print("TEST 2: Data Fetcher")
    print("-" * 80)

    db = MarketingSessionLocal()
    try:
        fetcher = EnhancedDataFetcher(db)

        # Parse a day-of-week query
        query = "Show me campaign performance by day of week"
        parsed = parser.parse(query)

        print(f"\nFetching data for: '{query}'")
        print(f"  Date Range: {parsed['date_range']['description']}")
        print(f"  Dimensions: {parsed['dimensions']}")
        print()

        # Fetch comprehensive data
        data = await fetcher.fetch_comprehensive_data(
            campaign_ids=None,
            start_date=parsed['date_range']['start_date'],
            end_date=parsed['date_range']['end_date'],
            metrics_focus=parsed['metrics'],
            dimensions=parsed['dimensions']
        )

        # Check if day-of-week data was fetched
        if 'day_of_week_performance' in data:
            print("✅ Day-of-week data successfully fetched!")
            print()
            print("Results:")
            print(f"{'Day':<12} {'Clicks':<10} {'Impressions':<12} {'Cost':<12} {'Conversions':<12} {'ROAS':<8}")
            print("-" * 80)

            for row in data['day_of_week_performance']:
                print(f"{row['day']:<12} {row['clicks']:<10,} {row['impressions']:<12,} ${row['cost']:<11,.2f} {row['conversions']:<12.1f} {row['roas']:<7.2f}x")

            print()
            print(f"Total days with data: {len(data['day_of_week_performance'])}")

        else:
            print("❌ Day-of-week data not found in results")
            print(f"Available keys: {list(data.keys())}")

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

    print()
    print("=" * 80)
    print("TEST COMPLETE")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(test_day_of_week_feature())
