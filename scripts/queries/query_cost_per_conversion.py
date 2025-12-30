#!/usr/bin/env python3
"""
Query average cost per conversion by campaign
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import func
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance

def query_avg_cost_per_conversion():
    """Query average cost per conversion by campaign from campaign_performance table"""

    print("=" * 80)
    print("AVERAGE COST PER CONVERSION BY CAMPAIGN")
    print("=" * 80)
    print()

    db = MarketingSessionLocal()

    try:
        # Query campaign_performance table
        # NOTE: cost_per_conversion is stored in micros, need to divide by 1,000,000
        results = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            func.avg(CampaignPerformance.cost_per_conversion).label('avg_cost_per_conversion_micros'),
            func.count(CampaignPerformance.id).label('data_points'),
            func.min(CampaignPerformance.date).label('earliest_date'),
            func.max(CampaignPerformance.date).label('latest_date')
        ).filter(
            CampaignPerformance.cost_per_conversion.isnot(None),
            CampaignPerformance.cost_per_conversion > 0
        ).group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name
        ).order_by(
            func.avg(CampaignPerformance.cost_per_conversion).desc()
        ).all()

        if not results:
            print("No data found in campaign_performance table")
            return

        # Print results
        for row in results:
            # Convert from micros to dollars
            avg_cost_dollars = row.avg_cost_per_conversion_micros / 1_000_000

            print(f"Campaign: {row.campaign_name}")
            print(f"  Campaign ID: {row.campaign_id}")
            print(f"  Avg Cost Per Conversion: ${avg_cost_dollars:.2f}")
            print(f"  Data Points: {row.data_points}")
            print(f"  Date Range: {row.earliest_date.strftime('%Y-%m-%d')} to {row.latest_date.strftime('%Y-%m-%d')}")
            print()

        # Summary
        print("-" * 80)
        print(f"Total Campaigns: {len(results)}")

        overall_avg_micros = sum(r.avg_cost_per_conversion_micros for r in results) / len(results)
        overall_avg_dollars = overall_avg_micros / 1_000_000
        print(f"Overall Average Cost Per Conversion: ${overall_avg_dollars:.2f}")
        print()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    query_avg_cost_per_conversion()
