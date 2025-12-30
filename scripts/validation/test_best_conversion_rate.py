"""
Test query: Which campaign has the best conversion rate?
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
    user_query = "Which campaign has the best conversion rate?"
    print(f"\n{'='*100}")
    print(f"USER QUERY: {user_query}")
    print(f"{'='*100}\n")

    parsed = query_parser.parse(user_query)
    print("PARSED QUERY:")
    print(f"  - Date Range: {parsed['date_range']['description']}")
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

    # Calculate conversion rates by campaign
    if result.get('campaign_performance'):
        print(f"\n{'='*100}")
        print("CAMPAIGNS RANKED BY CONVERSION RATE:")
        print(f"{'='*100}\n")

        campaigns_data = {}

        for record in result['campaign_performance']:
            campaign_id = record['campaign_id']
            campaign_name = record['campaign_name']

            if campaign_id not in campaigns_data:
                campaigns_data[campaign_id] = {
                    'name': campaign_name,
                    'total_clicks': 0,
                    'total_conversions': 0,
                    'total_spend': 0,
                    'total_impressions': 0,
                    'conversion_rates': []
                }

            campaigns_data[campaign_id]['total_clicks'] += record.get('clicks', 0)
            campaigns_data[campaign_id]['total_conversions'] += record.get('conversions', 0)
            campaigns_data[campaign_id]['total_spend'] += record.get('cost', 0)
            campaigns_data[campaign_id]['total_impressions'] += record.get('impressions', 0)

            # Store individual conversion rates if available
            if record.get('ctr'):
                campaigns_data[campaign_id]['conversion_rates'].append(record['ctr'])

        # Calculate overall conversion rate and sort
        campaign_list = []
        for campaign_id, data in campaigns_data.items():
            # Calculate conversion rate: conversions / clicks
            if data['total_clicks'] > 0:
                conversion_rate = (data['total_conversions'] / data['total_clicks']) * 100
            else:
                conversion_rate = 0

            # Calculate CTR: clicks / impressions
            if data['total_impressions'] > 0:
                ctr = (data['total_clicks'] / data['total_impressions']) * 100
            else:
                ctr = 0

            # Calculate CPA: spend / conversions
            if data['total_conversions'] > 0:
                cpa = data['total_spend'] / data['total_conversions']
            else:
                cpa = 0

            campaign_list.append({
                'id': campaign_id,
                'name': data['name'],
                'conversion_rate': conversion_rate,
                'ctr': ctr,
                'conversions': data['total_conversions'],
                'clicks': data['total_clicks'],
                'impressions': data['total_impressions'],
                'spend': data['total_spend'],
                'cpa': cpa
            })

        # Sort by conversion rate (descending)
        campaign_list.sort(key=lambda x: x['conversion_rate'], reverse=True)

        for i, campaign in enumerate(campaign_list, 1):
            print(f"{i}. {campaign['name']}")
            print(f"   Campaign ID: {campaign['id']}")
            print(f"   🎯 Conversion Rate: {campaign['conversion_rate']:.2f}%")
            print(f"   Conversions: {campaign['conversions']:.0f} / {campaign['clicks']:,} clicks")
            print(f"   CTR: {campaign['ctr']:.2f}%")
            print(f"   Impressions: {campaign['impressions']:,}")
            print(f"   Total Spend: ${campaign['spend']:,.2f}")
            print(f"   Cost per Conversion: ${campaign['cpa']:,.2f}")

            # Performance assessment
            if campaign['conversion_rate'] >= 10.0:
                assessment = "🔥 EXCELLENT - Industry leading"
            elif campaign['conversion_rate'] >= 5.0:
                assessment = "✅ VERY GOOD - Above average"
            elif campaign['conversion_rate'] >= 2.0:
                assessment = "👍 GOOD - Average performance"
            elif campaign['conversion_rate'] >= 1.0:
                assessment = "⚠️  FAIR - Below average"
            else:
                assessment = "❌ POOR - Needs immediate optimization"

            print(f"   Assessment: {assessment}")
            print(f"   {'-'*90}\n")

        print(f"\n{'='*100}")
        print("SUMMARY:")
        print(f"{'='*100}\n")

        best = campaign_list[0]
        worst = campaign_list[-1]
        avg_conv_rate = sum(c['conversion_rate'] for c in campaign_list) / len(campaign_list)

        print(f"Total Campaigns: {len(campaign_list)}")
        print(f"Best Conversion Rate: {best['conversion_rate']:.2f}% ({best['name']})")
        print(f"Worst Conversion Rate: {worst['conversion_rate']:.2f}% ({worst['name']})")
        print(f"Average Conversion Rate: {avg_conv_rate:.2f}%")
        print(f"\n🏆 WINNER: {best['name']}")
        print(f"   Converting {best['conversions']:.0f} out of {best['clicks']:,} clicks ({best['conversion_rate']:.2f}%)")
        print()

    else:
        print("❌ No campaign performance data found for this period.\n")

finally:
    db.close()
