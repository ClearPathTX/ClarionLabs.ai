#!/usr/bin/env python3
"""
Validate cost per conversion calculations
Compare different methods to see which is most accurate
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import func
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance

def validate_calculations():
    """Compare different calculation methods"""

    print("=" * 80)
    print("VALIDATION: Cost Per Conversion Calculation Methods")
    print("=" * 80)
    print()

    db = MarketingSessionLocal()

    try:
        # Pick one campaign to examine in detail
        campaign_id = 22396777377  # Wellness Haven

        print(f"Analyzing Campaign ID: {campaign_id} (Wellness Haven)")
        print("-" * 80)
        print()

        # Method 1: Average of daily cost_per_conversion (what we're currently doing)
        method1 = db.query(
            func.avg(CampaignPerformance.cost_per_conversion).label('avg_cpc')
        ).filter(
            CampaignPerformance.campaign_id == campaign_id,
            CampaignPerformance.cost_per_conversion.isnot(None),
            CampaignPerformance.cost_per_conversion > 0
        ).first()

        avg_method1 = (method1.avg_cpc / 1_000_000) if method1.avg_cpc else 0

        # Method 2: Total cost / Total conversions (more accurate)
        totals = db.query(
            func.sum(CampaignPerformance.cost_micros).label('total_cost'),
            func.sum(CampaignPerformance.conversions).label('total_conversions')
        ).filter(
            CampaignPerformance.campaign_id == campaign_id
        ).first()

        total_cost = (float(totals.total_cost) / 1_000_000) if totals.total_cost else 0
        total_conversions = float(totals.total_conversions) if totals.total_conversions else 0
        avg_method2 = (total_cost / total_conversions) if total_conversions > 0 else 0

        print(f"METHOD 1 (Average of daily cost_per_conversion):")
        print(f"  Result: ${avg_method1:.2f}")
        print()

        print(f"METHOD 2 (Total cost ÷ Total conversions):")
        print(f"  Total Cost: ${total_cost:.2f}")
        print(f"  Total Conversions: {total_conversions:.2f}")
        print(f"  Result: ${avg_method2:.2f}")
        print()

        # Show difference
        difference = abs(avg_method1 - avg_method2)
        percent_diff = (difference / avg_method1 * 100) if avg_method1 > 0 else 0

        print(f"DIFFERENCE: ${difference:.2f} ({percent_diff:.1f}%)")
        print()

        # Show sample daily data
        print("-" * 80)
        print("Sample Daily Data (last 10 days):")
        print("-" * 80)

        daily_data = db.query(
            CampaignPerformance.date,
            CampaignPerformance.cost_micros,
            CampaignPerformance.conversions,
            CampaignPerformance.cost_per_conversion
        ).filter(
            CampaignPerformance.campaign_id == campaign_id
        ).order_by(CampaignPerformance.date.desc()).limit(10).all()

        for row in daily_data:
            cost = (row.cost_micros / 1_000_000) if row.cost_micros else 0
            conversions = row.conversions or 0
            stored_cpc = (row.cost_per_conversion / 1_000_000) if row.cost_per_conversion else 0
            calculated_cpc = (cost / conversions) if conversions > 0 else 0

            print(f"Date: {row.date.strftime('%Y-%m-%d')}")
            print(f"  Cost: ${cost:.2f}")
            print(f"  Conversions: {conversions:.2f}")
            print(f"  Stored CPC: ${stored_cpc:.2f}")
            print(f"  Calculated CPC: ${calculated_cpc:.2f}")
            print()

        # Check all campaigns
        print("=" * 80)
        print("COMPARING METHODS FOR ALL CAMPAIGNS")
        print("=" * 80)
        print()

        campaigns = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name
        ).distinct().all()

        for camp in campaigns:
            # Method 1
            m1 = db.query(
                func.avg(CampaignPerformance.cost_per_conversion).label('avg_cpc')
            ).filter(
                CampaignPerformance.campaign_id == camp.campaign_id,
                CampaignPerformance.cost_per_conversion.isnot(None),
                CampaignPerformance.cost_per_conversion > 0
            ).first()

            # Method 2
            m2 = db.query(
                func.sum(CampaignPerformance.cost_micros).label('total_cost'),
                func.sum(CampaignPerformance.conversions).label('total_conversions')
            ).filter(
                CampaignPerformance.campaign_id == camp.campaign_id
            ).first()

            avg_m1 = (float(m1.avg_cpc) / 1_000_000) if m1 and m1.avg_cpc else 0
            total_cost = (float(m2.total_cost) / 1_000_000) if m2 and m2.total_cost else 0
            total_conv = float(m2.total_conversions) if m2 and m2.total_conversions else 0
            avg_m2 = (total_cost / total_conv) if total_conv and total_conv > 0 else 0

            diff = abs(avg_m1 - avg_m2)

            print(f"{camp.campaign_name[:50]}")
            print(f"  Method 1 (Avg): ${avg_m1:.2f}")
            print(f"  Method 2 (Sum): ${avg_m2:.2f}")
            print(f"  Difference: ${diff:.2f}")
            print()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    validate_calculations()
