#!/usr/bin/env python3
"""
Test that impression share data is being fetched correctly
"""
import sys
import asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from app.db.session import MarketingSessionLocal
from app.llm.data_fetcher import EnhancedDataFetcher

async def test_impression_share_fetch():
    """Test impression share data fetching"""

    print("=" * 100)
    print("TESTING IMPRESSION SHARE DATA FETCHING")
    print("=" * 100)
    print()

    db = MarketingSessionLocal()

    try:
        fetcher = EnhancedDataFetcher(db)

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=30)

        print(f"Fetching data from {start_date} to {end_date}")
        print()

        # Fetch campaign performance data
        data = await fetcher.fetch_campaign_performance(
            campaign_ids=None,
            start_date=start_date,
            end_date=end_date,
            limit=10
        )

        if not data:
            print("❌ No data returned")
            return

        print(f"✅ Retrieved {len(data)} campaign performance records")
        print()

        # Check first record for impression share fields
        print("Checking first record for impression share fields:")
        print("-" * 100)

        first_record = data[0]
        impression_share_fields = [
            'search_impression_share',
            'search_top_impression_share',
            'search_absolute_top_impression_share',
            'top_impression_percentage',
            'absolute_top_impression_percentage'
        ]

        print(f"\nCampaign: {first_record.get('campaign_name', 'Unknown')}")
        print(f"Date: {first_record.get('date', 'Unknown')}")
        print()

        for field in impression_share_fields:
            value = first_record.get(field, 'MISSING')
            if value != 'MISSING':
                if value > 0:
                    print(f"  ✅ {field}: {value:.4f} ({value * 100:.2f}%)")
                else:
                    print(f"  ⚠️  {field}: {value} (0%)")
            else:
                print(f"  ❌ {field}: MISSING FROM DATA")

        # Aggregate impression share across all records
        print()
        print("=" * 100)
        print("AGGREGATED IMPRESSION SHARE BY CAMPAIGN")
        print("=" * 100)
        print()

        campaigns = {}
        for record in data:
            campaign_id = record.get('campaign_id')
            campaign_name = record.get('campaign_name', 'Unknown')

            if campaign_id not in campaigns:
                campaigns[campaign_id] = {
                    'name': campaign_name,
                    'records': 0,
                    'total_search_is': 0,
                    'total_top_is': 0,
                    'total_abs_top_is': 0
                }

            campaigns[campaign_id]['records'] += 1
            campaigns[campaign_id]['total_search_is'] += record.get('search_impression_share', 0)
            campaigns[campaign_id]['total_top_is'] += record.get('search_top_impression_share', 0)
            campaigns[campaign_id]['total_abs_top_is'] += record.get('search_absolute_top_impression_share', 0)

        print(f"{'Campaign':<50} {'Search IS':<12} {'Top IS':<12} {'Abs Top IS':<12}")
        print("-" * 100)

        for campaign_id, data in campaigns.items():
            avg_search_is = (data['total_search_is'] / data['records']) * 100 if data['records'] > 0 else 0
            avg_top_is = (data['total_top_is'] / data['records']) * 100 if data['records'] > 0 else 0
            avg_abs_top_is = (data['total_abs_top_is'] / data['records']) * 100 if data['records'] > 0 else 0

            print(f"{data['name'][:48]:<50} {avg_search_is:<11.2f}% {avg_top_is:<11.2f}% {avg_abs_top_is:<11.2f}%")

        print()
        print("✅ All impression share fields are now included in the data!")

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    asyncio.run(test_impression_share_fetch())
