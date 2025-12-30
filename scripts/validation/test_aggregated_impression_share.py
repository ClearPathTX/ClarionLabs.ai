#!/usr/bin/env python3
"""
Test aggregated impression share data
"""
import sys
import asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from app.db.session import MarketingSessionLocal
from app.llm.data_fetcher import EnhancedDataFetcher
import json

async def test_aggregated_impression_share():
    """Test the aggregated impression share by campaign"""

    print("=" * 100)
    print("TESTING AGGREGATED IMPRESSION SHARE BY CAMPAIGN")
    print("=" * 100)
    print()

    db = MarketingSessionLocal()

    try:
        fetcher = EnhancedDataFetcher(db)

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=30)

        print(f"Fetching data from {start_date} to {end_date}")
        print()

        # Fetch with aggregation by campaign
        result = await fetcher.fetch_comprehensive_data(
            campaign_ids=None,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=['impression_share'],
            dimensions=['campaign'],
            aggregation='average'
        )

        if 'campaign_performance' not in result:
            print("❌ No campaign_performance data returned")
            return

        data = result['campaign_performance']
        print(f"✅ Retrieved {len(data)} aggregated campaign records")
        print()

        # Display the aggregated data
        print(f"{'Campaign':<50} {'Search IS':<12} {'Top IS':<12} {'Abs Top IS':<12} {'Impressions':<12}")
        print("-" * 110)

        for record in data:
            campaign_name = record.get('campaign_name', 'Unknown')[:48]
            sis = record.get('search_impression_share', 0)
            stis = record.get('search_top_impression_share', 0)
            satis = record.get('search_absolute_top_impression_share', 0)
            impressions = record.get('impressions', 0)

            # Convert to percentages
            sis_pct = sis * 100
            stis_pct = stis * 100
            satis_pct = satis * 100

            print(f"{campaign_name:<50} {sis_pct:<11.2f}% {stis_pct:<11.2f}% {satis_pct:<11.2f}% {impressions:<12,}")

        print()
        print("=" * 100)
        print("DETAILED VIEW OF FIRST RECORD")
        print("=" * 100)
        print()
        print(json.dumps(data[0], indent=2, default=str))

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    asyncio.run(test_aggregated_impression_share())
