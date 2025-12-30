"""
Test the AI Analyst with the same query
"""
import sys
import os
from datetime import datetime, timedelta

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
    user_query = "Show me campaign performance for the last 30 days"
    print(f"\n{'='*100}")
    print(f"USER QUERY: {user_query}")
    print(f"{'='*100}\n")

    parsed = query_parser.parse(user_query)
    print("PARSED QUERY:")
    print(f"  - Date Range: {parsed['date_range']['description']}")
    print(f"  - Start Date: {parsed['date_range']['start_date']}")
    print(f"  - End Date: {parsed['date_range']['end_date']}")
    print(f"  - Metrics: {parsed['metrics']}")
    print(f"  - Report Type: {parsed['report_type']}")
    print()

    # Fetch data using the same method as AI Analyst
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

    print(f"\n{'='*100}")
    print("DATA FETCHER RESULTS:")
    print(f"{'='*100}\n")

    for table_name, records in result.items():
        if records:
            print(f"✅ {table_name}: {len(records)} records")
        else:
            print(f"❌ {table_name}: 0 records")

    # Show campaign performance details
    if result.get('campaign_performance'):
        print(f"\n{'='*100}")
        print("CAMPAIGN PERFORMANCE DATA:")
        print(f"{'='*100}\n")

        campaigns = {}
        for record in result['campaign_performance']:
            campaign_id = record['campaign_id']
            if campaign_id not in campaigns:
                campaigns[campaign_id] = {
                    'name': record['campaign_name'],
                    'cost': 0,
                    'conversions': 0,
                    'clicks': 0,
                    'impressions': 0
                }
            campaigns[campaign_id]['cost'] += record.get('cost', 0)
            campaigns[campaign_id]['conversions'] += record.get('conversions', 0)
            campaigns[campaign_id]['clicks'] += record.get('clicks', 0)
            campaigns[campaign_id]['impressions'] += record.get('impressions', 0)

        for campaign_id, data in campaigns.items():
            print(f"Campaign: {data['name']}")
            print(f"  ID: {campaign_id}")
            print(f"  Cost: ${data['cost']:,.2f}")
            print(f"  Conversions: {data['conversions']}")
            print(f"  Clicks: {data['clicks']}")
            print(f"  Impressions: {data['impressions']}")
            print()

finally:
    db.close()
