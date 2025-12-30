"""
Fetch campaign performance data via API endpoint
"""
import requests
from datetime import datetime, timedelta

# Calculate date range
end_date = datetime.now()
start_date = end_date - timedelta(days=30)

print(f"\n{'='*100}")
print(f"CAMPAIGN PERFORMANCE - Last 30 Days ({start_date.date()} to {end_date.date()})")
print(f"{'='*100}\n")

# Fetch campaign performance data via API
url = "http://localhost:8000/api/database/tables/campaign_performance"

try:
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    data = response.json()

    if not data or len(data) == 0:
        print("No campaign performance data found.\n")
    else:
        print(f"Retrieved {len(data)} records from campaign_performance table\n")

        # Filter data for last 30 days and aggregate by campaign
        campaigns = {}

        for record in data:
            # Parse date
            record_date = datetime.fromisoformat(record['date'].replace('Z', '+00:00'))

            # Check if within date range
            if start_date <= record_date <= end_date:
                campaign_id = record['campaign_id']

                if campaign_id not in campaigns:
                    campaigns[campaign_id] = {
                        'campaign_name': record['campaign_name'],
                        'campaign_status': record['campaign_status'],
                        'campaign_type': record['campaign_type'],
                        'days': set(),
                        'total_impressions': 0,
                        'total_clicks': 0,
                        'total_cost_micros': 0,
                        'total_conversions': 0,
                        'roas_values': [],
                        'budget_values': [],
                        'bid_strategy': record.get('bid_strategy_type'),
                        'ctr_values': [],
                        'conv_rate_values': []
                    }

                # Aggregate data
                campaigns[campaign_id]['days'].add(record_date.date())
                campaigns[campaign_id]['total_impressions'] += record.get('impressions', 0) or 0
                campaigns[campaign_id]['total_clicks'] += record.get('clicks', 0) or 0
                campaigns[campaign_id]['total_cost_micros'] += record.get('cost_micros', 0) or 0
                campaigns[campaign_id]['total_conversions'] += record.get('conversions', 0) or 0

                if record.get('roas') is not None:
                    campaigns[campaign_id]['roas_values'].append(record['roas'])
                if record.get('budget_amount') is not None:
                    campaigns[campaign_id]['budget_values'].append(record['budget_amount'])
                if record.get('click_through_rate') is not None:
                    campaigns[campaign_id]['ctr_values'].append(record['click_through_rate'])
                if record.get('conversion_rate') is not None:
                    campaigns[campaign_id]['conv_rate_values'].append(record['conversion_rate'])

        if not campaigns:
            print("No campaign data found for the last 30 days.\n")
        else:
            # Sort by total cost
            sorted_campaigns = sorted(
                campaigns.items(),
                key=lambda x: x[1]['total_cost_micros'],
                reverse=True
            )

            print(f"Found {len(sorted_campaigns)} campaigns with activity in the last 30 days:\n")

            for campaign_id, data in sorted_campaigns:
                total_cost = data['total_cost_micros'] / 1_000_000
                avg_roas = sum(data['roas_values']) / len(data['roas_values']) if data['roas_values'] else None
                avg_budget = sum(data['budget_values']) / len(data['budget_values']) if data['budget_values'] else None
                avg_ctr = sum(data['ctr_values']) / len(data['ctr_values']) * 100 if data['ctr_values'] else None
                avg_conv_rate = sum(data['conv_rate_values']) / len(data['conv_rate_values']) * 100 if data['conv_rate_values'] else None

                print(f"Campaign: {data['campaign_name']}")
                print(f"  - Campaign ID: {campaign_id}")
                print(f"  - Status: {data['campaign_status']}")
                print(f"  - Type: {data['campaign_type']}")
                print(f"  - Days Active: {len(data['days'])}")
                print(f"  - Total Cost: ${total_cost:,.2f}")
                print(f"  - Budget (avg): ${avg_budget:,.2f}" if avg_budget else "  - Budget: N/A")
                print(f"  - Total Impressions: {data['total_impressions']:,}")
                print(f"  - Total Clicks: {data['total_clicks']:,}")
                print(f"  - CTR: {avg_ctr:.2f}%" if avg_ctr else "  - CTR: N/A")
                print(f"  - Total Conversions: {data['total_conversions']:.2f}")
                print(f"  - Conversion Rate: {avg_conv_rate:.2f}%" if avg_conv_rate else "  - Conversion Rate: N/A")
                print(f"  - ROAS: {avg_roas:.2f}" if avg_roas else "  - ROAS: N/A")
                print(f"  - Bid Strategy: {data['bid_strategy']}")
                print(f"  {'-'*90}\n")

            # Summary stats
            print(f"\n{'='*100}")
            print("SUMMARY STATISTICS")
            print(f"{'='*100}\n")

            total_cost = sum(c['total_cost_micros'] for c in campaigns.values()) / 1_000_000
            total_impressions = sum(c['total_impressions'] for c in campaigns.values())
            total_clicks = sum(c['total_clicks'] for c in campaigns.values())
            total_conversions = sum(c['total_conversions'] for c in campaigns.values())

            print(f"Total Campaigns: {len(campaigns)}")
            print(f"Total Spend: ${total_cost:,.2f}")
            print(f"Total Impressions: {total_impressions:,}")
            print(f"Total Clicks: {total_clicks:,}")
            print(f"Total Conversions: {total_conversions:,.2f}")
            print(f"Overall CTR: {(total_clicks/total_impressions*100):.2f}%" if total_impressions > 0 else "Overall CTR: N/A")
            print(f"Overall Conversion Rate: {(total_conversions/total_clicks*100):.2f}%" if total_clicks > 0 else "Overall Conversion Rate: N/A")
            print(f"Average Cost per Conversion: ${(total_cost/total_conversions):.2f}" if total_conversions > 0 else "Average Cost per Conversion: N/A")
            print()

except requests.exceptions.RequestException as e:
    print(f"Error fetching data from API: {e}\n")
