#!/usr/bin/env python3
"""
Test Campaign Tab System - Linking Campaign Info with Alerts

This script demonstrates the new comprehensive campaign overview
that links marketing data with campaign alerts.
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func, distinct, and_
from app.db.session import MarketingSessionLocal, AppSessionLocal
from app.models.sqlalchemy_models import AdGroupPerformance, CampaignAlert, User

def format_number(num):
    """Format number with commas"""
    if num is None:
        return "0"
    return f"{int(num):,}"

def format_currency(num):
    """Format number as currency"""
    if num is None:
        return "$0.00"
    return f"${num:,.2f}"

def format_percentage(num):
    """Format number as percentage"""
    if num is None:
        return "0.00%"
    return f"{num:.2f}%"

def main():
    print("=" * 100)
    print("CAMPAIGN TAB SYSTEM - Comprehensive Campaign Overview".center(100))
    print("=" * 100)

    marketing_db = MarketingSessionLocal()
    app_db = AppSessionLocal()

    try:
        # Get first user for testing
        user = app_db.query(User).first()
        if not user:
            print("\n❌ No users found in database")
            return 1

        print(f"\n👤 User: {user.email}")
        print(f"📊 Generating campaign overview with linked alerts...\n")

        # Get all campaigns with metrics
        campaigns = marketing_db.query(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            func.count(AdGroupPerformance.id).label('total_records'),
            func.sum(AdGroupPerformance.impressions).label('total_impressions'),
            func.sum(AdGroupPerformance.clicks).label('total_clicks'),
            func.sum(AdGroupPerformance.conversions).label('total_conversions'),
            func.avg(AdGroupPerformance.click_through_rate).label('avg_ctr'),
            func.avg(AdGroupPerformance.average_cpc).label('avg_cpc'),
            func.avg(AdGroupPerformance.roas).label('avg_roas'),
            func.min(AdGroupPerformance.date).label('first_date'),
            func.max(AdGroupPerformance.date).label('last_date')
        ).group_by(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name
        ).order_by(
            AdGroupPerformance.campaign_name
        ).all()

        print(f"Found {len(campaigns)} campaigns\n")
        print("=" * 100)

        for i, camp in enumerate(campaigns, 1):
            # Get ad group count
            ad_group_count = marketing_db.query(
                func.count(distinct(AdGroupPerformance.ad_group_id))
            ).filter(
                AdGroupPerformance.campaign_id == camp.campaign_id
            ).scalar()

            # Get alerts for this campaign
            campaign_alerts = app_db.query(CampaignAlert).filter(
                and_(
                    CampaignAlert.user_id == user.id,
                    CampaignAlert.campaign_id == camp.campaign_id
                )
            ).all()

            active_alerts = sum(1 for alert in campaign_alerts if alert.is_active)

            # Print campaign header
            print(f"\n📋 CAMPAIGN {i}: {camp.campaign_name}")
            print(f"{'─' * 100}")
            print(f"Campaign ID: {camp.campaign_id}")
            print(f"Date Range: {camp.first_date.strftime('%Y-%m-%d')} to {camp.last_date.strftime('%Y-%m-%d')}")

            # Print metrics section
            print(f"\n📊 PERFORMANCE METRICS:")
            print(f"  • Impressions:     {format_number(camp.total_impressions):>15}")
            print(f"  • Clicks:          {format_number(camp.total_clicks):>15}")
            print(f"  • Conversions:     {camp.total_conversions:>15.1f}")
            print(f"  • Avg CTR:         {format_percentage(camp.avg_ctr):>15}")
            print(f"  • Avg CPC:         {format_currency(camp.avg_cpc):>15}")
            print(f"  • Avg ROAS:        {camp.avg_roas:>14.2f}x")
            print(f"  • Ad Groups:       {format_number(ad_group_count):>15}")
            print(f"  • Data Records:    {format_number(camp.total_records):>15}")

            # Print alerts section
            if campaign_alerts:
                print(f"\n🔔 CAMPAIGN ALERTS ({len(campaign_alerts)} total, {active_alerts} active):")
                for alert in campaign_alerts:
                    status_icon = "✅" if alert.is_active else "⏸️"
                    print(f"  {status_icon} Alert #{alert.id}:")
                    print(f"     - Type: {alert.alert_type.upper()}")
                    print(f"     - Condition: {alert.alert_type} {alert.comparison_operator} {alert.threshold_value}")
                    print(f"     - Notification: {alert.notification_method}")
                    print(f"     - Status: {'ACTIVE' if alert.is_active else 'PAUSED'}")
            else:
                print(f"\n🔔 CAMPAIGN ALERTS:")
                print(f"  ℹ️  No alerts configured for this campaign")
                print(f"     To create an alert, use: POST /api/v1/notifications/alerts")

            print(f"\n{'─' * 100}")

        # Print summary
        print(f"\n{'=' * 100}")
        print("SUMMARY")
        print(f"{'=' * 100}")

        total_impressions = sum(c.total_impressions or 0 for c in campaigns)
        total_clicks = sum(c.total_clicks or 0 for c in campaigns)
        total_conversions = sum(c.total_conversions or 0 for c in campaigns)

        all_alerts = app_db.query(CampaignAlert).filter(
            CampaignAlert.user_id == user.id
        ).all()

        total_alerts = len(all_alerts)
        active_alert_count = sum(1 for alert in all_alerts if alert.is_active)

        print(f"\n📈 OVERALL PERFORMANCE:")
        print(f"  • Total Campaigns:     {len(campaigns)}")
        print(f"  • Total Impressions:   {format_number(total_impressions)}")
        print(f"  • Total Clicks:        {format_number(total_clicks)}")
        print(f"  • Total Conversions:   {total_conversions:.1f}")
        if total_impressions > 0:
            overall_ctr = (total_clicks / total_impressions) * 100
            print(f"  • Overall CTR:         {overall_ctr:.2f}%")

        print(f"\n🔔 ALERT SUMMARY:")
        print(f"  • Total Alerts:        {total_alerts}")
        print(f"  • Active Alerts:       {active_alert_count}")
        print(f"  • Paused Alerts:       {total_alerts - active_alert_count}")

        # Show which campaigns have alerts
        campaigns_with_alerts = set(alert.campaign_id for alert in all_alerts)
        campaigns_without_alerts = [c for c in campaigns if c.campaign_id not in campaigns_with_alerts]

        if campaigns_without_alerts:
            print(f"\n⚠️  CAMPAIGNS WITHOUT ALERTS:")
            for camp in campaigns_without_alerts:
                print(f"  • {camp.campaign_name} (ID: {camp.campaign_id})")

        print(f"\n{'=' * 100}")
        print("✅ Campaign Tab System Test Complete!")
        print(f"{'=' * 100}")

        print("\n📚 API ENDPOINTS:")
        print("  • GET  /api/v1/notifications/campaigns/details")
        print("    → Get all campaigns with metrics and alerts")
        print("\n  • GET  /api/v1/notifications/campaigns/{campaign_id}/details")
        print("    → Get specific campaign with metrics and alerts")
        print("\n  • POST /api/v1/notifications/alerts")
        print("    → Create new campaign alert")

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
