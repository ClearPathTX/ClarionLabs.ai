"""
Test AI Analyst query: Which campaigns have the highest ROAS?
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
    user_query = "Which campaigns have the highest ROAS?"
    print(f"\n{'='*100}")
    print(f"USER QUERY: {user_query}")
    print(f"{'='*100}\n")

    parsed = query_parser.parse(user_query)
    print("PARSED QUERY:")
    print(f"  - Date Range: {parsed['date_range']['description']}")
    print(f"  - Metrics: {parsed['metrics']}")
    print(f"  - Report Type: {parsed['report_type']}")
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

    # Analyze ROAS by campaign
    if result.get('campaign_performance'):
        print(f"\n{'='*100}")
        print("CAMPAIGNS RANKED BY ROAS:")
        print(f"{'='*100}\n")

        # Aggregate by campaign
        campaigns = {}
        for record in result['campaign_performance']:
            campaign_id = record['campaign_id']
            if campaign_id not in campaigns:
                campaigns[campaign_id] = {
                    'name': record['campaign_name'],
                    'total_cost': 0,
                    'total_conversion_value': 0,
                    'conversions': 0,
                    'clicks': 0,
                    'impressions': 0,
                    'roas_values': []
                }
            campaigns[campaign_id]['total_cost'] += record.get('cost', 0)
            campaigns[campaign_id]['total_conversion_value'] += record.get('conversion_value', 0)
            campaigns[campaign_id]['conversions'] += record.get('conversions', 0)
            campaigns[campaign_id]['clicks'] += record.get('clicks', 0)
            campaigns[campaign_id]['impressions'] += record.get('impressions', 0)
            if record.get('roas'):
                campaigns[campaign_id]['roas_values'].append(record['roas'])

        # Calculate average ROAS and sort
        campaign_list = []
        for campaign_id, data in campaigns.items():
            avg_roas = sum(data['roas_values']) / len(data['roas_values']) if data['roas_values'] else 0
            # Also calculate ROAS from totals
            calculated_roas = data['total_conversion_value'] / data['total_cost'] if data['total_cost'] > 0 else 0

            campaign_list.append({
                'id': campaign_id,
                'name': data['name'],
                'avg_roas': avg_roas,
                'calculated_roas': calculated_roas,
                'total_cost': data['total_cost'],
                'total_conversion_value': data['total_conversion_value'],
                'conversions': data['conversions'],
                'clicks': data['clicks'],
                'impressions': data['impressions']
            })

        # Sort by average ROAS (descending)
        campaign_list.sort(key=lambda x: x['avg_roas'], reverse=True)

        for i, campaign in enumerate(campaign_list, 1):
            print(f"{i}. {campaign['name']}")
            print(f"   Campaign ID: {campaign['id']}")
            print(f"   Average ROAS: {campaign['avg_roas']:.2f}x")
            print(f"   Calculated ROAS: {campaign['calculated_roas']:.2f}x")
            print(f"   Total Spend: ${campaign['total_cost']:,.2f}")
            print(f"   Conversion Value: ${campaign['total_conversion_value']:,.2f}")
            print(f"   Conversions: {campaign['conversions']:.0f}")
            print(f"   Clicks: {campaign['clicks']:,}")
            print(f"   Impressions: {campaign['impressions']:,}")

            # Performance assessment
            if campaign['avg_roas'] >= 4.0:
                assessment = "🔥 EXCELLENT - Highly profitable"
            elif campaign['avg_roas'] >= 2.0:
                assessment = "✅ GOOD - Profitable"
            elif campaign['avg_roas'] >= 1.0:
                assessment = "⚠️  BREAK EVEN - Needs optimization"
            else:
                assessment = "❌ UNPROFITABLE - Immediate action needed"

            print(f"   Assessment: {assessment}")
            print(f"   {'-'*90}\n")

        print(f"\n{'='*100}")
        print("SUMMARY:")
        print(f"{'='*100}\n")
        print(f"Total Campaigns: {len(campaign_list)}")
        print(f"Best ROAS: {campaign_list[0]['avg_roas']:.2f}x ({campaign_list[0]['name']})")
        print(f"Worst ROAS: {campaign_list[-1]['avg_roas']:.2f}x ({campaign_list[-1]['name']})")

        profitable = [c for c in campaign_list if c['avg_roas'] >= 1.0]
        print(f"Profitable Campaigns: {len(profitable)}/{len(campaign_list)}")
        print()

finally:
    db.close()
