#!/usr/bin/env python3
"""
Check Forward Recovery metrics from November 2-9, 2024
Campaign ID: 23027192055
"""
import sys
import os
from sqlalchemy import create_engine, text

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.core.config import settings

def main():
    print("=" * 80)
    print("Forward Recovery Metrics: November 2-9, 2025")
    print("Campaign: ForwardRecovery|CPTS | Search Campaign")
    print("Campaign ID: 23027192055")
    print("=" * 80)

    # Create database engine
    engine = create_engine(settings.DATABASE_URI)

    # Date range
    start_date = '2025-11-02'
    end_date = '2025-11-09'
    campaign_id = 23027192055

    with engine.connect() as conn:
        # CRM Enhancement Data (Leads, VOB, Admissions)
        print("\n📊 CRM Enhancement Data (Leads & Conversions):")
        print("-" * 80)

        crm_query = text("""
            SELECT
                COUNT(DISTINCT lead_id) as total_leads,
                COUNT(CASE WHEN vob_verified = true THEN 1 END) as vob_verified,
                COUNT(CASE WHEN admitted = true THEN 1 END) as admissions,
                COUNT(DISTINCT gclid) as unique_clicks
            FROM crm_enhancement
            WHERE campaign_id = :campaign_id
              AND lead_created_at >= CAST(:start_date AS timestamp)
              AND lead_created_at <= CAST(:end_date AS timestamp) + INTERVAL '1 day'
        """)

        crm_result = conn.execute(crm_query, {
            'campaign_id': campaign_id,
            'start_date': start_date,
            'end_date': end_date
        }).fetchone()

        if crm_result:
            print(f"  Total Leads: {crm_result[0]:,}")
            print(f"  VOB Verified: {crm_result[1]:,}")
            print(f"  Admissions: {crm_result[2]:,}")
            print(f"  Unique Clicks (GCLID): {crm_result[3]:,}")

            if crm_result[0] > 0:
                vob_rate = (crm_result[1] / crm_result[0]) * 100
                admit_rate = (crm_result[2] / crm_result[0]) * 100
                print(f"  VOB Verification Rate: {vob_rate:.1f}%")
                print(f"  Admission Rate: {admit_rate:.1f}%")
        else:
            print("  No CRM data for this period")

        # Call Level Data
        print("\n📞 Call Data:")
        print("-" * 80)

        call_query = text("""
            SELECT
                COUNT(DISTINCT call_id) as total_calls,
                AVG(call_duration_seconds) as avg_call_duration,
                COUNT(CASE WHEN call_outcome = 'qualified' THEN 1 END) as qualified_calls
            FROM call_level_data
            WHERE campaign_id = :campaign_id
              AND call_datetime >= CAST(:start_date AS timestamp)
              AND call_datetime <= CAST(:end_date AS timestamp) + INTERVAL '1 day'
        """)

        call_result = conn.execute(call_query, {
            'campaign_id': campaign_id,
            'start_date': start_date,
            'end_date': end_date
        }).fetchone()

        if call_result and call_result[0]:
            print(f"  Total Calls: {call_result[0]:,}")
            print(f"  Avg Call Duration: {int(call_result[1])} seconds ({int(call_result[1]/60)} min {int(call_result[1]%60)} sec)" if call_result[1] else "  Avg Call Duration: N/A")
            print(f"  Qualified Calls: {call_result[2]:,}" if call_result[2] else "  Qualified Calls: 0")
        else:
            print("  No call data for this period")

        # Daily Breakdown from CRM
        print("\n📅 Daily Breakdown (from CRM data):")
        print("-" * 80)

        daily_query = text("""
            SELECT
                DATE(lead_created_at) as date,
                COUNT(DISTINCT lead_id) as leads,
                COUNT(CASE WHEN vob_verified = true THEN 1 END) as vob_verified,
                COUNT(CASE WHEN admitted = true THEN 1 END) as admissions
            FROM crm_enhancement
            WHERE campaign_id = :campaign_id
              AND lead_created_at >= CAST(:start_date AS timestamp)
              AND lead_created_at <= CAST(:end_date AS timestamp) + INTERVAL '1 day'
            GROUP BY DATE(lead_created_at)
            ORDER BY DATE(lead_created_at)
        """)

        daily_results = conn.execute(daily_query, {
            'campaign_id': campaign_id,
            'start_date': start_date,
            'end_date': end_date
        }).fetchall()

        if daily_results:
            print(f"  {'Date':<12} {'Leads':>8} {'VOB':>8} {'Admits':>8}")
            print("  " + "-" * 40)
            for row in daily_results:
                date_str = row[0].strftime('%Y-%m-%d') if row[0] else 'N/A'
                print(f"  {date_str:<12} {row[1]:>8} {row[2]:>8} {row[3]:>8}")
        else:
            print("  No daily data available")

        # Lead Source Breakdown
        print("\n📍 Lead Source Breakdown:")
        print("-" * 80)

        source_query = text("""
            SELECT
                lead_source,
                COUNT(DISTINCT lead_id) as leads,
                COUNT(CASE WHEN vob_verified = true THEN 1 END) as vob_verified,
                COUNT(CASE WHEN admitted = true THEN 1 END) as admissions
            FROM crm_enhancement
            WHERE campaign_id = :campaign_id
              AND lead_created_at >= CAST(:start_date AS timestamp)
              AND lead_created_at <= CAST(:end_date AS timestamp) + INTERVAL '1 day'
              AND lead_source IS NOT NULL
            GROUP BY lead_source
            ORDER BY COUNT(DISTINCT lead_id) DESC
        """)

        source_results = conn.execute(source_query, {
            'campaign_id': campaign_id,
            'start_date': start_date,
            'end_date': end_date
        }).fetchall()

        if source_results:
            print(f"  {'Source':<30} {'Leads':>8} {'VOB':>8} {'Admits':>8}")
            print("  " + "-" * 58)
            for row in source_results:
                source = row[0] if row[0] else "Unknown"
                print(f"  {source:<30} {row[1]:>8} {row[2]:>8} {row[3]:>8}")
        else:
            print("  No lead source data available")

        # Status Breakdown
        print("\n📋 Lead Status Breakdown:")
        print("-" * 80)

        status_query = text("""
            SELECT
                status,
                COUNT(DISTINCT lead_id) as count
            FROM crm_enhancement
            WHERE campaign_id = :campaign_id
              AND lead_created_at >= CAST(:start_date AS timestamp)
              AND lead_created_at <= CAST(:end_date AS timestamp) + INTERVAL '1 day'
              AND status IS NOT NULL
            GROUP BY status
            ORDER BY COUNT(DISTINCT lead_id) DESC
        """)

        status_results = conn.execute(status_query, {
            'campaign_id': campaign_id,
            'start_date': start_date,
            'end_date': end_date
        }).fetchall()

        if status_results:
            print(f"  {'Status':<30} {'Count':>8}")
            print("  " + "-" * 40)
            for row in status_results:
                status = row[0] if row[0] else "Unknown"
                print(f"  {status:<30} {row[1]:>8}")
        else:
            print("  No status data available")

    print("\n" + "=" * 80)
    print("✅ Query Complete")
    print("=" * 80)

if __name__ == "__main__":
    main()
