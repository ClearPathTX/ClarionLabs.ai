#!/usr/bin/env python3
"""
Query campaign performance by day of week
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from sqlalchemy import func, extract
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance, AdGroupPerformance

def query_day_of_week():
    """Get campaign performance by day of week"""

    print("=" * 100)
    print("CAMPAIGN PERFORMANCE BY DAY OF WEEK")
    print("=" * 100)
    print()

    db = MarketingSessionLocal()

    try:
        # First, check ad_group_performance table for day_of_week data
        print("Checking ad_group_performance table for day_of_week column...")
        print("-" * 100)

        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        # Query ad_group_performance which has day_of_week column
        dow_data = db.query(
            AdGroupPerformance.day_of_week,
            func.sum(AdGroupPerformance.cost_micros).label('total_cost'),
            func.sum(AdGroupPerformance.clicks).label('total_clicks'),
            func.sum(AdGroupPerformance.impressions).label('total_impressions'),
            func.sum(AdGroupPerformance.conversions).label('total_conversions'),
            func.sum(AdGroupPerformance.conversion_value).label('total_conv_value'),
            func.count(AdGroupPerformance.id).label('data_points')
        ).filter(
            AdGroupPerformance.date >= start_date,
            AdGroupPerformance.date <= end_date,
            AdGroupPerformance.day_of_week.isnot(None)
        ).group_by(
            AdGroupPerformance.day_of_week
        ).order_by(
            AdGroupPerformance.day_of_week
        ).all()

        if dow_data and len(dow_data) > 0:
            print("\n✅ Found day_of_week data in ad_group_performance table!\n")
            print(f"{'Day':<12} {'Clicks':<10} {'Impressions':<12} {'Cost':<12} {'Conversions':<12} {'Conv Value':<12} {'CTR':<8} {'ROAS':<8}")
            print("-" * 100)

            day_order = ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY']

            # Sort by day order
            sorted_data = sorted(dow_data, key=lambda x: day_order.index(x.day_of_week) if x.day_of_week in day_order else 999)

            for row in sorted_data:
                cost = float(row.total_cost or 0) / 1_000_000
                clicks = int(row.total_clicks or 0)
                impressions = int(row.total_impressions or 0)
                conversions = float(row.total_conversions or 0)
                conv_value = float(row.total_conv_value or 0)

                ctr = (clicks / impressions * 100) if impressions > 0 else 0
                roas = (conv_value / cost) if cost > 0 else 0

                print(f"{row.day_of_week:<12} {clicks:<10,} {impressions:<12,} ${cost:<11,.2f} {conversions:<12.1f} ${conv_value:<11,.2f} {ctr:<7.2f}% {roas:<7.2f}x")

            print()
        else:
            print("❌ No day_of_week data found in ad_group_performance table.")
            print()

        # Alternative: Extract day of week from campaign_performance date column
        print("\n" + "=" * 100)
        print("ALTERNATIVE: Extracting day of week from campaign_performance.date column")
        print("=" * 100)
        print()

        # PostgreSQL: 0 = Sunday, 1 = Monday, ..., 6 = Saturday
        # We'll use EXTRACT(DOW FROM date)
        dow_extracted = db.query(
            extract('dow', CampaignPerformance.date).label('day_num'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost'),
            func.sum(CampaignPerformance.clicks).label('total_clicks'),
            func.sum(CampaignPerformance.impressions).label('total_impressions'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.sum(CampaignPerformance.conversion_value).label('total_conv_value'),
            func.count(CampaignPerformance.id).label('data_points')
        ).filter(
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).group_by(
            extract('dow', CampaignPerformance.date)
        ).order_by(
            extract('dow', CampaignPerformance.date)
        ).all()

        # Map day numbers to names (PostgreSQL: 0=Sun, 1=Mon, etc.)
        day_names = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

        print(f"{'Day':<12} {'Clicks':<10} {'Impressions':<12} {'Cost':<12} {'Conversions':<12} {'Conv Value':<12} {'CTR':<8} {'ROAS':<8} {'CPC':<8}")
        print("-" * 110)

        totals = {
            'clicks': 0,
            'impressions': 0,
            'cost': 0,
            'conversions': 0,
            'conv_value': 0
        }

        for row in dow_extracted:
            day_name = day_names[int(row.day_num)]
            cost = float(row.total_cost or 0) / 1_000_000
            clicks = int(row.total_clicks or 0)
            impressions = int(row.total_impressions or 0)
            conversions = float(row.total_conversions or 0)
            conv_value = float(row.total_conv_value or 0)

            ctr = (clicks / impressions * 100) if impressions > 0 else 0
            roas = (conv_value / cost) if cost > 0 else 0
            cpc = (cost / clicks) if clicks > 0 else 0

            totals['clicks'] += clicks
            totals['impressions'] += impressions
            totals['cost'] += cost
            totals['conversions'] += conversions
            totals['conv_value'] += conv_value

            print(f"{day_name:<12} {clicks:<10,} {impressions:<12,} ${cost:<11,.2f} {conversions:<12.1f} ${conv_value:<11,.2f} {ctr:<7.2f}% {roas:<7.2f}x ${cpc:<7.2f}")

        # Print totals
        print("-" * 110)
        total_ctr = (totals['clicks'] / totals['impressions'] * 100) if totals['impressions'] > 0 else 0
        total_roas = (totals['conv_value'] / totals['cost']) if totals['cost'] > 0 else 0
        total_cpc = (totals['cost'] / totals['clicks']) if totals['clicks'] > 0 else 0

        print(f"{'TOTAL':<12} {totals['clicks']:<10,} {totals['impressions']:<12,} ${totals['cost']:<11,.2f} {totals['conversions']:<12.1f} ${totals['conv_value']:<11,.2f} {total_ctr:<7.2f}% {total_roas:<7.2f}x ${total_cpc:<7.2f}")
        print()

        # Show best and worst days
        print("\n" + "=" * 100)
        print("KEY INSIGHTS")
        print("=" * 100)

        # Find best/worst by different metrics
        dow_list = []
        for row in dow_extracted:
            day_name = day_names[int(row.day_num)]
            cost = float(row.total_cost or 0) / 1_000_000
            clicks = int(row.total_clicks or 0)
            conversions = float(row.total_conversions or 0)
            conv_value = float(row.total_conv_value or 0)
            roas = (conv_value / cost) if cost > 0 else 0
            conv_rate = (conversions / clicks * 100) if clicks > 0 else 0

            dow_list.append({
                'day': day_name,
                'roas': roas,
                'conversions': conversions,
                'conv_rate': conv_rate,
                'cost': cost
            })

        if dow_list:
            best_roas = max(dow_list, key=lambda x: x['roas'])
            worst_roas = min(dow_list, key=lambda x: x['roas'])
            best_conv = max(dow_list, key=lambda x: x['conversions'])
            best_conv_rate = max(dow_list, key=lambda x: x['conv_rate'])
            highest_spend = max(dow_list, key=lambda x: x['cost'])

            print(f"\n🏆 Best ROAS: {best_roas['day']} ({best_roas['roas']:.2f}x)")
            print(f"📉 Worst ROAS: {worst_roas['day']} ({worst_roas['roas']:.2f}x)")
            print(f"🎯 Most Conversions: {best_conv['day']} ({best_conv['conversions']:.1f} conversions)")
            print(f"📈 Best Conversion Rate: {best_conv_rate['day']} ({best_conv_rate['conv_rate']:.2f}%)")
            print(f"💰 Highest Spend: {highest_spend['day']} (${highest_spend['cost']:.2f})")
            print()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    query_day_of_week()
