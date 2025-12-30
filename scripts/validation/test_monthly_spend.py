"""
Test query: What's my total ad spend across all campaigns this month?
"""
import sys
import os
from datetime import datetime

# Add app directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.query_parser import QueryParser
from app.db.session import MarketingSessionLocal

# Create a database session
db = MarketingSessionLocal()

try:
    # Initialize components
    query_parser = QueryParser()
    data_fetcher = EnhancedDataFetcher(db)

    # Parse the query
    user_query = "What's my total ad spend across all campaigns this month?"
    print(f"\n{'='*100}")
    print(f"USER QUERY: {user_query}")
    print(f"{'='*100}\n")

    parsed = query_parser.parse(user_query)
    print("PARSED QUERY:")
    print(f"  - Date Range: {parsed['date_range']['description']}")
    print(f"  - Start Date: {parsed['date_range']['start_date']}")
    print(f"  - End Date: {parsed['date_range']['end_date']}")
    print(f"  - Metrics: {parsed['metrics']}")
    print()

    # Fetch data
    import asyncio

    async def fetch_data():
        data = await data_fetcher.fetch_comprehensive_data(
            campaign_ids=parsed['entities']['campaign_ids'] or None,
            start_date=parsed['date_range']['start_date'],
            end_date=parsed['date_range']['end_date'],
            metrics_focus=parsed['metrics']
        )
        return data

    result = asyncio.run(fetch_data())

    # Calculate total spend
    if result.get('campaign_performance'):
        print(f"\n{'='*100}")
        print(f"TOTAL AD SPEND - {parsed['date_range']['description'].upper()}")
        print(f"{'='*100}\n")

        total_spend = 0
        campaigns_data = {}

        for record in result['campaign_performance']:
            campaign_id = record['campaign_id']
            campaign_name = record['campaign_name']
            cost = record.get('cost', 0)
            total_spend += cost

            if campaign_id not in campaigns_data:
                campaigns_data[campaign_id] = {
                    'name': campaign_name,
                    'spend': 0,
                    'conversions': 0,
                    'clicks': 0,
                    'impressions': 0
                }
            campaigns_data[campaign_id]['spend'] += cost
            campaigns_data[campaign_id]['conversions'] += record.get('conversions', 0)
            campaigns_data[campaign_id]['clicks'] += record.get('clicks', 0)
            campaigns_data[campaign_id]['impressions'] += record.get('impressions', 0)

        # Display results
        print(f"📅 Period: {parsed['date_range']['start_date']} to {parsed['date_range']['end_date']}")
        print(f"📊 Total Campaigns: {len(campaigns_data)}")
        print(f"\n💰 TOTAL AD SPEND: ${total_spend:,.2f}\n")

        # Breakdown by campaign
        print(f"{'='*100}")
        print("SPEND BY CAMPAIGN:")
        print(f"{'='*100}\n")

        # Sort by spend
        sorted_campaigns = sorted(
            campaigns_data.items(),
            key=lambda x: x[1]['spend'],
            reverse=True
        )

        for i, (campaign_id, data) in enumerate(sorted_campaigns, 1):
            spend_pct = (data['spend'] / total_spend * 100) if total_spend > 0 else 0
            print(f"{i}. {data['name']}")
            print(f"   Spend: ${data['spend']:,.2f} ({spend_pct:.1f}% of total)")
            print(f"   Conversions: {data['conversions']:.0f}")
            print(f"   Clicks: {data['clicks']:,}")
            print(f"   Impressions: {data['impressions']:,}")
            if data['spend'] > 0 and data['conversions'] > 0:
                cpa = data['spend'] / data['conversions']
                print(f"   Cost per Conversion: ${cpa:,.2f}")
            print()

        print(f"{'='*100}\n")

    else:
        print("❌ No campaign performance data found for this period.\n")

finally:
    db.close()
