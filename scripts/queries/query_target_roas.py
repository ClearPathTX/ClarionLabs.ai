#!/usr/bin/env python3
"""
Query campaigns hitting their target ROAS
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime, timedelta
from sqlalchemy import func
from app.db.session import MarketingSessionLocal
from app.models.sqlalchemy_models import CampaignPerformance, AdGroupPerformance

def query_target_roas():
    """Check which campaigns are hitting their target ROAS"""

    print("=" * 80)
    print("CAMPAIGNS vs TARGET ROAS")
    print("=" * 80)
    print()

    db = MarketingSessionLocal()

    try:
        # Check if we have target_roas data at the ad group level
        print("Checking Ad Group Performance for target ROAS data...")
        print("-" * 80)

        # Get ad groups with target ROAS set
        ad_groups_with_targets = db.query(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            AdGroupPerformance.ad_group_id,
            AdGroupPerformance.ad_group_name,
            AdGroupPerformance.target_roas,
            AdGroupPerformance.effective_target_roas,
            func.sum(AdGroupPerformance.cost_micros).label('total_cost'),
            func.sum(AdGroupPerformance.conversion_value).label('total_conv_value'),
            func.sum(AdGroupPerformance.conversions).label('total_conversions')
        ).filter(
            AdGroupPerformance.target_roas.isnot(None),
            AdGroupPerformance.target_roas > 0
        ).group_by(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            AdGroupPerformance.ad_group_id,
            AdGroupPerformance.ad_group_name,
            AdGroupPerformance.target_roas,
            AdGroupPerformance.effective_target_roas
        ).all()

        if ad_groups_with_targets:
            print(f"\nFound {len(ad_groups_with_targets)} ad groups with target ROAS set:\n")

            # Group by campaign
            campaign_data = {}
            for ag in ad_groups_with_targets:
                campaign_id = ag.campaign_id
                if campaign_id not in campaign_data:
                    campaign_data[campaign_id] = {
                        'campaign_name': ag.campaign_name,
                        'ad_groups': [],
                        'total_cost': 0,
                        'total_conv_value': 0
                    }

                total_cost = float(ag.total_cost or 0) / 1_000_000
                total_conv_value = float(ag.total_conv_value or 0)
                actual_roas = (total_conv_value / total_cost) if total_cost > 0 else 0
                target_roas = float(ag.target_roas or 0) / 1_000_000  # Convert from micros
                effective_target = float(ag.effective_target_roas or 0) / 1_000_000

                campaign_data[campaign_id]['ad_groups'].append({
                    'name': ag.ad_group_name,
                    'target_roas': target_roas,
                    'effective_target': effective_target,
                    'actual_roas': actual_roas,
                    'cost': total_cost,
                    'conv_value': total_conv_value,
                    'conversions': float(ag.total_conversions or 0)
                })

                campaign_data[campaign_id]['total_cost'] += total_cost
                campaign_data[campaign_id]['total_conv_value'] += total_conv_value

            # Print results by campaign
            for campaign_id, data in campaign_data.items():
                campaign_roas = (data['total_conv_value'] / data['total_cost']) if data['total_cost'] > 0 else 0

                print(f"\n{'='*80}")
                print(f"Campaign: {data['campaign_name']}")
                print(f"Campaign ID: {campaign_id}")
                print(f"Overall Campaign ROAS: {campaign_roas:.2f}x")
                print(f"Total Spend: ${data['total_cost']:.2f}")
                print(f"Total Conversion Value: ${data['total_conv_value']:.2f}")
                print(f"\nAd Groups ({len(data['ad_groups'])}):")
                print("-" * 80)

                for ag in data['ad_groups']:
                    status = "✅ HITTING TARGET" if ag['actual_roas'] >= ag['target_roas'] else "❌ BELOW TARGET"
                    diff = ag['actual_roas'] - ag['target_roas']

                    print(f"\n  Ad Group: {ag['name']}")
                    print(f"    Target ROAS: {ag['target_roas']:.2f}x")
                    if ag['effective_target'] > 0:
                        print(f"    Effective Target: {ag['effective_target']:.2f}x")
                    print(f"    Actual ROAS: {ag['actual_roas']:.2f}x")
                    print(f"    Difference: {diff:+.2f}x")
                    print(f"    Status: {status}")
                    print(f"    Spend: ${ag['cost']:.2f}")
                    print(f"    Conv Value: ${ag['conv_value']:.2f}")
                    print(f"    Conversions: {ag['conversions']:.1f}")
        else:
            print("No ad groups found with target ROAS set.")

        # Now check campaign-level ROAS from campaign_performance
        print("\n" + "=" * 80)
        print("OVERALL CAMPAIGN ROAS (Last 30 Days)")
        print("=" * 80)
        print()

        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        campaigns = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            func.sum(CampaignPerformance.cost_micros).label('total_cost'),
            func.sum(CampaignPerformance.conversion_value).label('total_conv_value'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.avg(CampaignPerformance.roas).label('avg_roas')
        ).filter(
            CampaignPerformance.date >= start_date,
            CampaignPerformance.date <= end_date
        ).group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name
        ).order_by(
            func.sum(CampaignPerformance.conversion_value).desc()
        ).all()

        print(f"{'Campaign':<50} {'ROAS':<10} {'Spend':<15} {'Conv Value':<15} {'Conversions':<12}")
        print("-" * 110)

        for camp in campaigns:
            total_cost = float(camp.total_cost or 0) / 1_000_000
            total_value = float(camp.total_conv_value or 0)
            conversions = float(camp.total_conversions or 0)

            # Calculate actual ROAS
            actual_roas = (total_value / total_cost) if total_cost > 0 else 0

            # Show only campaigns with data
            if total_cost > 0:
                camp_name = camp.campaign_name[:48] if camp.campaign_name else "Unknown"
                print(f"{camp_name:<50} {actual_roas:<10.2f} ${total_cost:<14,.2f} ${total_value:<14,.2f} {conversions:<12.1f}")

        print()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    query_target_roas()
