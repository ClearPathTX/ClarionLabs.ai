#!/usr/bin/env python3
"""
Verify Campaign Data for Wellness Haven - Oct 14-21
"""
from datetime import datetime
from sqlalchemy import create_engine, text
from app.core.config import settings

def verify_campaign_data():
    """Check actual data for Wellness Haven campaign Oct 14-21"""
    print("=" * 80)
    print("WELLNESS HAVEN CAMPAIGN DATA VERIFICATION")
    print("October 14-21, 2025")
    print("=" * 80)

    try:
        engine = create_engine(settings.DATABASE_URI)

        with engine.connect() as conn:
            # First, let's check what date ranges we actually have
            print("\n📅 DATE RANGES IN DATABASE")
            print("-" * 80)

            # Check ad_group_performance dates
            print("\n1. Ad Group Performance:")
            result = conn.execute(text("""
                SELECT
                    MIN(date) as earliest_date,
                    MAX(date) as latest_date,
                    COUNT(DISTINCT date) as unique_dates,
                    COUNT(*) as total_rows
                FROM ad_group_performance
            """))
            row = result.fetchone()
            if row:
                print(f"   Earliest: {row[0]}")
                print(f"   Latest: {row[1]}")
                print(f"   Unique dates: {row[2]}")
                print(f"   Total rows: {row[3]}")

            # Check call_level_data dates
            print("\n2. Call Level Data:")
            result = conn.execute(text("""
                SELECT
                    MIN(call_datetime::date) as earliest_date,
                    MAX(call_datetime::date) as latest_date,
                    COUNT(DISTINCT call_datetime::date) as unique_dates,
                    COUNT(*) as total_rows
                FROM call_level_data
            """))
            row = result.fetchone()
            if row:
                print(f"   Earliest: {row[0]}")
                print(f"   Latest: {row[1]}")
                print(f"   Unique dates: {row[2]}")
                print(f"   Total rows: {row[3]}")

            # Check CRM data dates
            print("\n3. CRM Enhancement Data:")
            result = conn.execute(text("""
                SELECT
                    MIN(lead_created_at::date) as earliest_date,
                    MAX(lead_created_at::date) as latest_date,
                    COUNT(DISTINCT lead_created_at::date) as unique_dates,
                    COUNT(*) as total_rows
                FROM crm_enhancement
            """))
            row = result.fetchone()
            if row:
                print(f"   Earliest: {row[0]}")
                print(f"   Latest: {row[1]}")
                print(f"   Unique dates: {row[2]}")
                print(f"   Total rows: {row[3]}")

            # Check keyword_performance dates
            print("\n4. Keyword Performance Data:")
            result = conn.execute(text("""
                SELECT
                    MIN(date) as earliest_date,
                    MAX(date) as latest_date,
                    COUNT(DISTINCT date) as unique_dates,
                    COUNT(*) as total_rows
                FROM keyword_performance
            """))
            row = result.fetchone()
            if row:
                print(f"   Earliest: {row[0]}")
                print(f"   Latest: {row[1]}")
                print(f"   Unique dates: {row[2]}")
                print(f"   Total rows: {row[3]}")

            # Now let's check for Wellness Haven campaign
            print("\n" + "=" * 80)
            print("🔍 WELLNESS HAVEN CAMPAIGN SEARCH")
            print("=" * 80)

            # Search in ad_group_performance
            print("\n1. Ad Group Performance - Campaign Name Search:")
            result = conn.execute(text("""
                SELECT DISTINCT campaign_name
                FROM ad_group_performance
                WHERE LOWER(campaign_name) LIKE '%wellness%'
                   OR LOWER(campaign_name) LIKE '%haven%'
                ORDER BY campaign_name
            """))
            campaigns = result.fetchall()
            if campaigns:
                for (campaign_name,) in campaigns:
                    print(f"   ✓ {campaign_name}")
            else:
                print("   ✗ No 'Wellness Haven' campaigns found")

            # Search in keyword_performance
            print("\n2. Keyword Performance - Campaign Name Search:")
            result = conn.execute(text("""
                SELECT DISTINCT campaign_name
                FROM keyword_performance
                WHERE LOWER(campaign_name) LIKE '%wellness%'
                   OR LOWER(campaign_name) LIKE '%haven%'
                ORDER BY campaign_name
            """))
            campaigns = result.fetchall()
            if campaigns:
                for (campaign_name,) in campaigns:
                    print(f"   ✓ {campaign_name}")
            else:
                print("   ✗ No 'Wellness Haven' campaigns found")

            # Search in CRM
            print("\n3. CRM Enhancement - Campaign Name Search:")
            result = conn.execute(text("""
                SELECT DISTINCT campaign_name
                FROM crm_enhancement
                WHERE LOWER(campaign_name) LIKE '%wellness%'
                   OR LOWER(campaign_name) LIKE '%haven%'
                ORDER BY campaign_name
            """))
            campaigns = result.fetchall()
            if campaigns:
                for (campaign_name,) in campaigns:
                    print(f"   ✓ {campaign_name}")
            else:
                print("   ✗ No 'Wellness Haven' campaigns found")

            # If we find Wellness Haven, get detailed data
            print("\n" + "=" * 80)
            print("📊 DETAILED WELLNESS HAVEN DATA (if found)")
            print("=" * 80)

            # Get data for October 2024 (assuming 2024 since 2025 is future)
            print("\nSearching for October 2024 data...")

            result = conn.execute(text("""
                SELECT
                    campaign_name,
                    date,
                    SUM(clicks) as clicks,
                    SUM(impressions) as impressions,
                    AVG(click_through_rate) as ctr,
                    SUM(conversions) as conversions,
                    SUM(cost_micros)/1000000.0 as cost
                FROM ad_group_performance
                WHERE (LOWER(campaign_name) LIKE '%wellness%' OR LOWER(campaign_name) LIKE '%haven%')
                  AND date >= '2024-10-14'
                  AND date <= '2024-10-21'
                GROUP BY campaign_name, date
                ORDER BY date
            """))

            ads_data = result.fetchall()
            if ads_data:
                print("\n✓ Found Google Ads data for Oct 14-21, 2024:")
                total_clicks = 0
                total_impressions = 0
                total_conversions = 0
                total_cost = 0

                for row in ads_data:
                    campaign, date, clicks, impressions, ctr, conversions, cost = row
                    print(f"\n  Date: {date}")
                    print(f"  Campaign: {campaign}")
                    print(f"  Clicks: {clicks}")
                    print(f"  Impressions: {impressions}")
                    print(f"  CTR: {ctr:.2%}")
                    print(f"  Conversions: {conversions}")
                    print(f"  Cost: ${cost:,.2f}")

                    total_clicks += clicks or 0
                    total_impressions += impressions or 0
                    total_conversions += conversions or 0
                    total_cost += cost or 0

                print("\n  " + "-" * 40)
                print(f"  TOTALS for Oct 14-21:")
                print(f"  Total Clicks: {total_clicks}")
                print(f"  Total Impressions: {total_impressions}")
                print(f"  Total Conversions: {total_conversions}")
                print(f"  Total Cost: ${total_cost:,.2f}")
            else:
                print("\n✗ No data found for Oct 14-21, 2024")

                # Try Oct 2023
                print("\nSearching for October 2023 data...")
                result = conn.execute(text("""
                    SELECT
                        campaign_name,
                        MIN(date) as earliest,
                        MAX(date) as latest,
                        COUNT(*) as records
                    FROM ad_group_performance
                    WHERE (LOWER(campaign_name) LIKE '%wellness%' OR LOWER(campaign_name) LIKE '%haven%')
                    GROUP BY campaign_name
                """))
                data = result.fetchall()
                if data:
                    print("\nFound Wellness Haven data for different dates:")
                    for campaign, earliest, latest, records in data:
                        print(f"  {campaign}")
                        print(f"    Date range: {earliest} to {latest}")
                        print(f"    Records: {records}")

            # Check all distinct campaigns
            print("\n" + "=" * 80)
            print("📋 ALL CAMPAIGNS IN DATABASE")
            print("=" * 80)

            result = conn.execute(text("""
                SELECT DISTINCT campaign_name, COUNT(*) as records
                FROM ad_group_performance
                GROUP BY campaign_name
                ORDER BY campaign_name
            """))

            all_campaigns = result.fetchall()
            print(f"\nFound {len(all_campaigns)} unique campaigns:")
            for campaign_name, count in all_campaigns:
                print(f"  • {campaign_name} ({count} records)")

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    verify_campaign_data()
