#!/usr/bin/env python3
"""
Query impression share by campaign
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from sqlalchemy import func
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance

def query_impression_share():
    """Query impression share metrics by campaign"""

    print("=" * 100)
    print("IMPRESSION SHARE BY CAMPAIGN (Last 30 Days)")
    print("=" * 100)
    print()

    db = MarketingSessionLocal()

    try:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        # Query campaign_performance for impression share metrics
        results = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            func.avg(CampaignPerformance.search_impression_share).label('avg_search_impression_share'),
            func.avg(CampaignPerformance.search_top_impression_share).label('avg_top_impression_share'),
            func.avg(CampaignPerformance.search_absolute_top_impression_share).label('avg_absolute_top_share'),
            func.avg(CampaignPerformance.top_impression_percentage).label('avg_top_impression_pct'),
            func.avg(CampaignPerformance.absolute_top_impression_percentage).label('avg_absolute_top_pct'),
            func.sum(CampaignPerformance.impressions).label('total_impressions'),
            func.sum(CampaignPerformance.clicks).label('total_clicks'),
            func.count(CampaignPerformance.id).label('data_points')
        ).filter(
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name
        ).order_by(
            func.avg(CampaignPerformance.search_impression_share).desc()
        ).all()

        if not results:
            print("No impression share data found")
            return

        # Print header
        print(f"{'Campaign':<50} {'Search IS':<12} {'Top IS':<12} {'Abs Top IS':<12} {'Impressions':<12} {'Clicks':<10}")
        print("-" * 110)

        total_impressions = 0
        campaigns_with_data = 0

        for row in results:
            search_is = float(row.avg_search_impression_share or 0)
            top_is = float(row.avg_top_impression_share or 0)
            abs_top_is = float(row.avg_absolute_top_share or 0)
            impressions = int(row.total_impressions or 0)
            clicks = int(row.total_clicks or 0)

            # Only show campaigns with actual data
            if impressions > 0:
                campaign_name = row.campaign_name[:48] if row.campaign_name else "Unknown"
                print(f"{campaign_name:<50} {search_is:<11.2f}% {top_is:<11.2f}% {abs_top_is:<11.2f}% {impressions:<12,} {clicks:<10,}")

                total_impressions += impressions
                if search_is > 0:
                    campaigns_with_data += 1

        print("-" * 110)
        print(f"{'TOTAL':<50} {'':12} {'':12} {'':12} {total_impressions:<12,}")
        print()
        print(f"Total campaigns with data: {campaigns_with_data}")
        print()

        # Show campaigns sorted by different metrics
        print("\n" + "=" * 100)
        print("TOP 5 CAMPAIGNS BY IMPRESSION SHARE")
        print("=" * 100)

        top_campaigns = sorted(
            [r for r in results if r.avg_search_impression_share and r.avg_search_impression_share > 0],
            key=lambda x: float(x.avg_search_impression_share or 0),
            reverse=True
        )[:5]

        for i, row in enumerate(top_campaigns, 1):
            search_is = float(row.avg_search_impression_share or 0)
            top_is = float(row.avg_top_impression_share or 0)
            abs_top_is = float(row.avg_absolute_top_share or 0)

            print(f"\n{i}. {row.campaign_name}")
            print(f"   Search Impression Share: {search_is:.2f}%")
            print(f"   Top Impression Share: {top_is:.2f}%")
            print(f"   Absolute Top Impression Share: {abs_top_is:.2f}%")
            print(f"   Total Impressions: {int(row.total_impressions or 0):,}")

        # Check for campaigns with low impression share (< 50%)
        print("\n" + "=" * 100)
        print("CAMPAIGNS WITH LOW IMPRESSION SHARE (< 50%)")
        print("=" * 100)

        low_is_campaigns = [
            r for r in results
            if r.avg_search_impression_share and 0 < float(r.avg_search_impression_share) < 50
        ]

        if low_is_campaigns:
            for row in low_is_campaigns:
                search_is = float(row.avg_search_impression_share or 0)
                print(f"\n⚠️  {row.campaign_name}")
                print(f"   Search Impression Share: {search_is:.2f}%")
                print(f"   Missing ~{100 - search_is:.0f}% of available impressions")
        else:
            print("\n✅ No campaigns with critically low impression share")

        print()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    query_impression_share()
