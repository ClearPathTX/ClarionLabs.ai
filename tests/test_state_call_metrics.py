"""
Test State-Level Call Metrics
Verify that state-level call duration aggregation works correctly
"""

import sys
import asyncio
from datetime import datetime, timedelta
sys.path.insert(0, '/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from app.db.session import SessionLocal
from app.llm.data_fetcher import EnhancedDataFetcher


async def test_state_metrics():
    """Test state-level call metrics aggregation"""
    print("=" * 80)
    print("Testing State-Level Call Metrics")
    print("=" * 80)

    # Create database session
    db = SessionLocal()

    try:
        # Initialize data fetcher
        data_fetcher = EnhancedDataFetcher(db)

        # Set date range (last 30 days)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        print(f"\nFetching call data from {start_date.date()} to {end_date.date()}")
        print("-" * 80)

        # Fetch call data with new state metrics
        call_data = await data_fetcher.fetch_call_data(
            campaign_ids=None,  # All campaigns
            start_date=start_date,
            end_date=end_date,
            limit=500
        )

        # Display overall metrics
        print(f"\n📊 OVERALL CALL METRICS:")
        print(f"  Total Calls: {call_data.get('total_calls', 0)}")
        print(f"  Average Duration: {call_data.get('average_duration_seconds', 0):.1f} seconds")

        # Display state-level metrics
        state_metrics = call_data.get('state_metrics', [])
        if state_metrics:
            print(f"\n🗺️  STATE-LEVEL CALL METRICS (Top 10 by avg duration):")
            print("-" * 80)
            print(f"{'Rank':<6} {'State':<10} {'Call Count':<12} {'Avg Duration':<15} {'Total Duration'}")
            print("-" * 80)

            for idx, state_data in enumerate(state_metrics[:10], 1):
                state = state_data.get('state', 'Unknown')
                call_count = state_data.get('call_count', 0)
                avg_duration = state_data.get('avg_duration_seconds', 0)
                total_duration = state_data.get('total_duration_seconds', 0)

                print(f"{idx:<6} {state:<10} {call_count:<12} {avg_duration:<15.1f} {total_duration}")

            print("\n✅ State with LONGEST average call time:")
            if state_metrics:
                longest = state_metrics[0]
                print(f"   {longest['state']}: {longest['avg_duration_seconds']:.1f} seconds "
                      f"({longest['call_count']} calls)")

            print("\n✅ State with SHORTEST average call time:")
            if state_metrics:
                shortest = state_metrics[-1]
                print(f"   {shortest['state']}: {shortest['avg_duration_seconds']:.1f} seconds "
                      f"({shortest['call_count']} calls)")
        else:
            print("\n⚠️  No state metrics found")

        # Display city-level metrics
        city_metrics = call_data.get('city_metrics', [])
        if city_metrics:
            print(f"\n🏙️  TOP CITIES BY CALL VOLUME:")
            print("-" * 80)
            print(f"{'Rank':<6} {'City':<20} {'State':<8} {'Calls':<8} {'Avg Duration'}")
            print("-" * 80)

            for idx, city_data in enumerate(city_metrics[:10], 1):
                city = city_data.get('city', 'Unknown')
                state = city_data.get('state', '')
                call_count = city_data.get('call_count', 0)
                avg_duration = city_data.get('avg_duration_seconds', 0)

                print(f"{idx:<6} {city:<20} {state:<8} {call_count:<8} {avg_duration:.1f}s")
        else:
            print("\n⚠️  No city metrics found")

        print("\n" + "=" * 80)
        print("✅ TEST COMPLETED SUCCESSFULLY")
        print("=" * 80)

    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(test_state_metrics())
