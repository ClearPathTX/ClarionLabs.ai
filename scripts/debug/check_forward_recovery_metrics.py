#!/usr/bin/env python3
"""
Check Forward Recovery metrics from November 2-9, 2024
"""
import sys
import os
from sqlalchemy import create_engine, text
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.core.config import settings

def main():
    print("=" * 80)
    print("Forward Recovery Metrics: November 2-9, 2024")
    print("=" * 80)

    # Create database engine
    engine = create_engine(settings.DATABASE_URI)

    # Date range
    start_date = '2024-11-02'
    end_date = '2024-11-09'

    with engine.connect() as conn:
        # First, find Forward Recovery campaign(s)
        print("\n🔍 Finding Forward Recovery campaigns...")

        campaign_query = text("""
            SELECT DISTINCT
                campaign_id,
                campaign_name,
                facility_name
            FROM campaign_performance
            WHERE facility_name ILIKE '%forward%recovery%'
               OR campaign_name ILIKE '%forward%recovery%'
            ORDER BY campaign_id
        """)

        campaigns = conn.execute(campaign_query).fetchall()

        if not campaigns:
            print("❌ No campaigns found for Forward Recovery")
            print("\nSearching for similar facilities...")

            # Try broader search
            similar_query = text("""
                SELECT DISTINCT facility_name
                FROM campaign_performance
                WHERE facility_name ILIKE '%forward%'
                   OR facility_name ILIKE '%recovery%'
                ORDER BY facility_name
                LIMIT 20
            """)

            similar = conn.execute(similar_query).fetchall()
            if similar:
                print("\nFound these similar facilities:")
                for facility in similar:
                    print(f"  - {facility[0]}")

            return

        print(f"\n✅ Found {len(campaigns)} campaign(s) for Forward Recovery:\n")
        for camp in campaigns:
            print(f"  Campaign ID: {camp[0]}")
            print(f"  Campaign Name: {camp[1]}")
            print(f"  Facility: {camp[2]}")
            print()

        # Get metrics for each campaign
        for campaign_id, campaign_name, facility_name in campaigns:
            print("\n" + "=" * 80)
            print(f"Campaign: {campaign_name}")
            print(f"Campaign ID: {campaign_id}")
            print(f"Date Range: {start_date} to {end_date}")
            print("=" * 80)

            # Campaign Performance Metrics
            perf_query = text("""
                SELECT
                    COUNT(DISTINCT date) as days_with_data,
                    SUM(impressions) as total_impressions,
                    SUM(clicks) as total_clicks,
                    SUM(conversions) as total_conversions,
                    SUM(cost) as total_cost,
                    AVG(quality_score) as avg_quality_score,
                    AVG(ctr) as avg_ctr,
                    AVG(cpc) as avg_cpc,
                    AVG(cpa) as avg_cpa
                FROM campaign_performance
                WHERE campaign_id = :campaign_id
                  AND date >= :start_date
                  AND date <= :end_date
            """)

            result = conn.execute(perf_query, {
                'campaign_id': campaign_id,
                'start_date': start_date,
                'end_date': end_date
            }).fetchone()

            if result and result[0]:
                print("\n📊 Campaign Performance:")
                print(f"  Days with data: {result[0]}")
                print(f"  Total Impressions: {result[1]:,}" if result[1] else "  Total Impressions: 0")
                print(f"  Total Clicks: {result[2]:,}" if result[2] else "  Total Clicks: 0")
                print(f"  Total Conversions: {result[3]:,}" if result[3] else "  Total Conversions: 0")
                print(f"  Total Cost: ${result[4]:,.2f}" if result[4] else "  Total Cost: $0.00")
                print(f"  Avg Quality Score: {result[5]:.2f}" if result[5] else "  Avg Quality Score: N/A")
                print(f"  Avg CTR: {result[6]:.2f}%" if result[6] else "  Avg CTR: N/A")
                print(f"  Avg CPC: ${result[7]:.2f}" if result[7] else "  Avg CPC: N/A")
                print(f"  Avg CPA: ${result[8]:.2f}" if result[8] else "  Avg CPA: N/A")
            else:
                print("\n⚠️  No campaign performance data for this date range")

            # Lead/Call Data
            lead_query = text("""
                SELECT
                    COUNT(DISTINCT call_id) as total_calls,
                    COUNT(DISTINCT CASE WHEN lead_id IS NOT NULL THEN lead_id END) as total_leads,
                    COUNT(CASE WHEN vob_status = 'verified' THEN 1 END) as vob_verified,
                    COUNT(CASE WHEN admission_status = 'admitted' THEN 1 END) as admissions,
                    AVG(call_duration_seconds) as avg_call_duration
                FROM call_level_data
                WHERE campaign_id = :campaign_id
                  AND date >= :start_date
                  AND date <= :end_date
            """)

            lead_result = conn.execute(lead_query, {
                'campaign_id': campaign_id,
                'start_date': start_date,
                'end_date': end_date
            }).fetchone()

            if lead_result and lead_result[0]:
                print("\n📞 Call & Lead Data:")
                print(f"  Total Calls: {lead_result[0]:,}")
                print(f"  Total Leads: {lead_result[1]:,}" if lead_result[1] else "  Total Leads: 0")
                print(f"  VOB Verified: {lead_result[2]:,}")
                print(f"  Admissions: {lead_result[3]:,}")
                print(f"  Avg Call Duration: {int(lead_result[4])} seconds" if lead_result[4] else "  Avg Call Duration: N/A")
            else:
                print("\n⚠️  No call/lead data for this date range")

            # Daily Breakdown
            daily_query = text("""
                SELECT
                    date,
                    impressions,
                    clicks,
                    conversions,
                    cost,
                    ctr,
                    cpc
                FROM campaign_performance
                WHERE campaign_id = :campaign_id
                  AND date >= :start_date
                  AND date <= :end_date
                ORDER BY date
            """)

            daily_results = conn.execute(daily_query, {
                'campaign_id': campaign_id,
                'start_date': start_date,
                'end_date': end_date
            }).fetchall()

            if daily_results:
                print("\n📅 Daily Breakdown:")
                print(f"  {'Date':<12} {'Impressions':>12} {'Clicks':>8} {'Conv':>6} {'Cost':>10} {'CTR':>8} {'CPC':>8}")
                print("  " + "-" * 76)
                for row in daily_results:
                    date_str = row[0].strftime('%Y-%m-%d') if row[0] else 'N/A'
                    impr = f"{row[1]:,}" if row[1] else "0"
                    clicks = f"{row[2]:,}" if row[2] else "0"
                    conv = f"{row[3]:,}" if row[3] else "0"
                    cost = f"${row[4]:,.2f}" if row[4] else "$0.00"
                    ctr = f"{row[5]:.2f}%" if row[5] else "N/A"
                    cpc = f"${row[6]:.2f}" if row[6] else "N/A"
                    print(f"  {date_str:<12} {impr:>12} {clicks:>8} {conv:>6} {cost:>10} {ctr:>8} {cpc:>8}")
            else:
                print("\n⚠️  No daily data available")

    print("\n" + "=" * 80)
    print("✅ Query Complete")
    print("=" * 80)

if __name__ == "__main__":
    main()
