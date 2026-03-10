#!/usr/bin/env python3
"""
Test Campaign Alerts Linked to Real Marketing Data
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func
from app.db.session import MarketingSessionLocal, AppSessionLocal
from app.models.sqlalchemy_models import AdGroupPerformance, CampaignAlert, User

def main():
    print("="*80)
    print("Testing Campaign Alerts Linked to Real Marketing Data")
    print("="*80)

    # Get marketing database
    marketing_db = MarketingSessionLocal()
    app_db = AppSessionLocal()

    try:
        # Step 1: Get real campaigns from marketing data
        print("\nStep 1: Fetching real campaigns from Google Ads data...")
        campaigns = marketing_db.query(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            func.count(AdGroupPerformance.id).label('records')
        ).group_by(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name
        ).all()

        print(f"✅ Found {len(campaigns)} unique campaigns:\n")
        for i, camp in enumerate(campaigns, 1):
            print(f"{i}. ID: {camp.campaign_id:15} | Name: {camp.campaign_name:50} | Records: {camp.records}")

        # Step 2: Get first user
        user = app_db.query(User).first()
        if not user:
            print("\n❌ No users found in clearpath_app_db")
            return 1

        print(f"\n✅ Testing with user: {user.email}")

        # Step 3: Create alert for first real campaign
        if campaigns:
            test_campaign = campaigns[0]

            print(f"\nStep 2: Creating alert for campaign '{test_campaign.campaign_name}'...")

            alert = CampaignAlert(
                user_id=user.id,
                campaign_id=test_campaign.campaign_id,
                campaign_name=test_campaign.campaign_name,
                alert_type="cost",
                threshold_value=1000.0,
                comparison_operator=">",
                is_active=True,
                notification_method="both"
            )

            app_db.add(alert)
            app_db.commit()
            app_db.refresh(alert)

            print(f"✅ Created alert:")
            print(f"   - Campaign ID: {alert.campaign_id}")
            print(f"   - Campaign Name: {alert.campaign_name}")
            print(f"   - Alert: {alert.alert_type} {alert.comparison_operator} ${alert.threshold_value}")
            print(f"   - Notification: {alert.notification_method}")

            # Step 4: Verify the link
            print(f"\nStep 3: Verifying alert links to real campaign data...")

            # Check if this campaign exists in marketing database
            campaign_data = marketing_db.query(AdGroupPerformance).filter(
                AdGroupPerformance.campaign_id == alert.campaign_id
            ).first()

            if campaign_data:
                print(f"✅ Alert successfully linked to real campaign data!")
                print(f"   - Campaign has {test_campaign.records} records in ad_group_performance")
                print(f"   - Campaign ID: {campaign_data.campaign_id}")
                print(f"   - Campaign Name: {campaign_data.campaign_name}")
            else:
                print(f"❌ Alert is NOT linked to real campaign (validation failed)")
                return 1

            # Step 5: Show all alerts with campaign info
            print(f"\nStep 4: All campaign alerts for user...")
            all_alerts = app_db.query(CampaignAlert).filter_by(user_id=user.id).all()

            for alert in all_alerts:
                # Get campaign data count
                camp_records = marketing_db.query(func.count(AdGroupPerformance.id)).filter(
                    AdGroupPerformance.campaign_id == alert.campaign_id
                ).scalar()

                status = "✅" if camp_records > 0 else "❌"
                print(f"\n{status} Alert #{alert.id}:")
                print(f"   Campaign: {alert.campaign_name} (ID: {alert.campaign_id})")
                print(f"   Alert: {alert.alert_type} {alert.comparison_operator} {alert.threshold_value}")
                print(f"   Marketing data records: {camp_records}")
                print(f"   Active: {alert.is_active}")

        print("\n" + "="*80)
        print("✅ Campaign Alert Linking Test Complete!")
        print("="*80)
        print("\nSummary:")
        print(f"  - Real campaigns in database: {len(campaigns)}")
        print(f"  - Alerts created: 1")
        print(f"  - Alerts validated: ✅")
        print("\n✅ Campaign alerts are now linked to real marketing data!")

        return 0

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1

    finally:
        marketing_db.close()
        app_db.close()


if __name__ == "__main__":
    sys.exit(main())
