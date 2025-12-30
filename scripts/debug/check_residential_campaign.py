#!/usr/bin/env python3
"""
Check Residential & Inpatient Rehab campaign specifically
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from sqlalchemy import func
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance

def check_residential():
    """Check specific campaign with different date ranges"""

    campaign_id = 22734031656  # _CPTS | Search | Residential & Inpatient Rehab | US | mCPC

    print("=" * 80)
    print("RESIDENTIAL & INPATIENT REHAB CAMPAIGN ANALYSIS")
    print("Campaign ID:", campaign_id)
    print("=" * 80)
    print()

    db = MarketingSessionLocal()

    try:
        # All-time data
        all_time = db.query(
            func.sum(CampaignPerformance.cost_micros).label('total_cost'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.min(CampaignPerformance.date).label('earliest'),
            func.max(CampaignPerformance.date).label('latest')
        ).filter(
            CampaignPerformance.campaign_id == campaign_id
        ).first()

        all_time_cost = float(all_time.total_cost) / 1_000_000 if all_time.total_cost else 0
        all_time_conv = float(all_time.total_conversions) if all_time.total_conversions else 0
        all_time_cpa = all_time_cost / all_time_conv if all_time_conv > 0 else 0

        print("ALL-TIME DATA:")
        print(f"  Date Range: {all_time.earliest} to {all_time.latest}")
        print(f"  Total Cost: ${all_time_cost:.2f}")
        print(f"  Total Conversions: {all_time_conv:.2f}")
        print(f"  Cost Per Conversion: ${all_time_cpa:.2f}")
        print()

        # Last 30 days
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        last_30 = db.query(
            func.sum(CampaignPerformance.cost_micros).label('total_cost'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.min(CampaignPerformance.date).label('earliest'),
            func.max(CampaignPerformance.date).label('latest')
        ).filter(
            CampaignPerformance.campaign_id == campaign_id,
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).first()

        last_30_cost = float(last_30.total_cost) / 1_000_000 if last_30.total_cost else 0
        last_30_conv = float(last_30.total_conversions) if last_30.total_conversions else 0
        last_30_cpa = last_30_cost / last_30_conv if last_30_conv > 0 else 0

        print("LAST 30 DAYS:")
        print(f"  Date Range: {last_30.earliest} to {last_30.latest}")
        print(f"  Total Cost: ${last_30_cost:.2f}")
        print(f"  Total Conversions: {last_30_conv:.2f}")
        print(f"  Cost Per Conversion: ${last_30_cpa:.2f}")
        print()

        # AI Analyst says: $381.51 with 8 conversions and $3,052.09 spend
        print("AI ANALYST REPORTED:")
        print(f"  Total Cost: $3,052.09")
        print(f"  Total Conversions: 8")
        print(f"  Cost Per Conversion: $381.51")
        print()

        # Show daily breakdown
        print("-" * 80)
        print("DAILY BREAKDOWN (All Time):")
        print("-" * 80)

        daily = db.query(
            CampaignPerformance.date,
            CampaignPerformance.cost_micros,
            CampaignPerformance.conversions
        ).filter(
            CampaignPerformance.campaign_id == campaign_id
        ).order_by(CampaignPerformance.date).all()

        for row in daily:
            cost = float(row.cost_micros) / 1_000_000 if row.cost_micros else 0
            conv = float(row.conversions) if row.conversions else 0
            print(f"{row.date}: Cost=${cost:.2f}, Conversions={conv:.2f}")

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    check_residential()
