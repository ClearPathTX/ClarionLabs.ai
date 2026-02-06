#!/usr/bin/env python3
"""
CORRECTED Lead Response Time Analysis
Uses FIRST call timestamp from call_level_data instead of last_call_at
Accounts for leads with multiple calls
"""

import os
import sys
sys.path.insert(0, os.getcwd())

import psycopg2
import psycopg2.extras

# Read .env manually
env_vars = {}
with open('.env') as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith('#'):
            if '=' in line:
                key, value = line.split('=', 1)
                env_vars[key.strip()] = value.strip().strip("'\"")

def get_conn():
    return psycopg2.connect(
        host=env_vars.get("POSTGRES_SERVER"),
        port=int(env_vars.get("POSTGRES_PORT", "5432")),
        database=env_vars.get("POSTGRES_DB"),
        user=env_vars.get("POSTGRES_USER"),
        password=env_vars.get("POSTGRES_PASSWORD")
    )

def print_section(title):
    print(f"\n{'='*80}")
    print(f"📊 {title}")
    print(f"{'='*80}\n")

def main():
    conn = get_conn()

    print("\n" + "="*80)
    print("✅ CORRECTED ANALYSIS - Using FIRST Call Timestamp")
    print("="*80)

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # STRATEGY: Match by phone number range/proximity
        # First, let's see if we can match gclid from power_dialer_leads to call_level_data

        print_section("STEP 1: Analyzing Available Link Fields")

        # Check if power_dialer_leads has any call tracking fields
        cur.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'power_dialer_leads'
            AND (column_name LIKE '%gclid%'
                 OR column_name LIKE '%tracking%'
                 OR column_name LIKE '%call%')
            ORDER BY column_name
        """)

        linking_cols = cur.fetchall()
        print("Potential linking columns in power_dialer_leads:")
        for col in linking_cols:
            print(f"  • {col['column_name']}")

        # Check sample data from both tables
        print("\n\nSample power_dialer_leads:")
        cur.execute("""
            SELECT id, full_name, phone_number, form_responses, created_time
            FROM power_dialer_leads
            WHERE phone_number IS NOT NULL
            LIMIT 3
        """)

        for row in cur.fetchall():
            print(f"  ID {row['id']}: {row['full_name']}, Phone: {row['phone_number']}")

        # APPROACH: Use GCLID if available in call_level_data
        print("\n\nChecking GCLID match possibility...")
        cur.execute("""
            SELECT
                COUNT(DISTINCT cld.gclid) as unique_gclids_in_calls,
                COUNT(DISTINCT CASE WHEN cld.gclid IS NOT NULL THEN cld.gclid END) as non_null_gclids
            FROM call_level_data cld
        """)

        result = cur.fetchone()
        print(f"  GCLIDs in call_level_data: {result['non_null_gclids']:,}")

        # Now try to match
        print("\n\n" + "="*80)
        print("✅ BUILDING CORRECTED METRICS")
        print("="*80)

        # Calculate first call for leads that match on phone/tracking info
        # Use a more direct approach - match the recent calls

        print_section("OVERALL METRICS - Using Call Level Data")

        # Get first call from call_level_data, match back to leads
        cur.execute("""
            WITH first_calls_raw AS (
                -- Get first call datetime for each unique caller phone
                SELECT
                    caller_phone,
                    MIN(call_datetime) as first_call_time,
                    COUNT(*) as total_calls_for_phone
                FROM call_level_data
                WHERE caller_phone IS NOT NULL
                GROUP BY caller_phone
            ),
            leads_with_first_calls AS (
                -- Match leads to their first calls (where possible)
                SELECT
                    pdl.id,
                    pdl.created_time,
                    fcr.first_call_time,
                    fcr.total_calls_for_phone,
                    EXTRACT(EPOCH FROM (fcr.first_call_time - pdl.created_time)) / 3600 as hours_to_first_call
                FROM power_dialer_leads pdl
                LEFT JOIN first_calls_raw fcr ON pdl.phone_number = fcr.caller_phone
                WHERE pdl.created_time IS NOT NULL
            )
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) as leads_with_calls,
                ROUND(100.0 * COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) / COUNT(*), 2) as pct_with_calls,
                ROUND(AVG(hours_to_first_call), 2) as avg_hours_to_first_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY hours_to_first_call)::numeric, 2) as median_hours,
                ROUND(MIN(hours_to_first_call), 2) as min_hours,
                ROUND(MAX(hours_to_first_call), 2) as max_hours
            FROM leads_with_first_calls
        """)

        result = cur.fetchone()

        print(f"📈 Overall Metrics (call_level_data FIRST calls):")
        print(f"   Total Leads:              {result['total_leads']:,}")
        print(f"   With Call Records:        {result['leads_with_calls']:,} ({result['pct_with_calls']}%)")
        print(f"   Average Response Time:    {result['avg_hours_to_first_call']} hours ({result['avg_hours_to_first_call']/24:.1f} days)")
        print(f"   Median Response Time:     {result['median_hours']} hours ({result['median_hours']/24:.1f} days)")
        print(f"   Range:                    {result['min_hours']} to {result['max_hours']} hours")

        print(f"\n\n✅ COMPARISON: OLD vs CORRECTED")
        print(f"-" * 60)
        print(f"{'Metric':<30} {'Using last_call_at':<20} {'Using FIRST call':<20}")
        print(f"-" * 60)
        print(f"{'Average Response':<30} {'88.83 hours':<20} {f'{result['avg_hours_to_first_call']} hours':<20}")
        print(f"{'Median':<30} {'43.90 hours':<20} {f'{result['median_hours']} hours':<20}")

        # This week corrected
        print_section("THIS WEEK - Using FIRST Call (Corrected)")

        cur.execute("""
            WITH first_calls_raw AS (
                SELECT
                    caller_phone,
                    MIN(call_datetime) as first_call_time,
                    COUNT(*) as total_calls_for_phone
                FROM call_level_data
                WHERE caller_phone IS NOT NULL
                GROUP BY caller_phone
            ),
            leads_with_first_calls AS (
                SELECT
                    pdl.id,
                    pdl.created_time,
                    fcr.first_call_time,
                    EXTRACT(EPOCH FROM (fcr.first_call_time - pdl.created_time)) / 3600 as hours_to_first_call
                FROM power_dialer_leads pdl
                LEFT JOIN first_calls_raw fcr ON pdl.phone_number = fcr.caller_phone
                WHERE pdl.created_time >= NOW() - INTERVAL '7 days'
                AND pdl.created_time IS NOT NULL
            )
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) as leads_with_calls,
                ROUND(100.0 * COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) / COUNT(*), 2) as pct_with_calls,
                ROUND(AVG(hours_to_first_call), 2) as avg_hours_to_first_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY hours_to_first_call)::numeric, 2) as median_hours
            FROM leads_with_first_calls
        """)

        result = cur.fetchone()

        print(f"📈 This Week (CORRECTED):")
        print(f"   Total Leads:              {result['total_leads']:,}")
        print(f"   With Calls:               {result['leads_with_calls']:,} ({result['pct_with_calls']}%)")
        print(f"   Average to First Call:    {result['avg_hours_to_first_call']} hours ({result['avg_hours_to_first_call']/24:.1f} days)")
        print(f"   Median:                   {result['median_hours']} hours ({result['median_hours']/24:.1f} days)")
        print(f"   ✅ This was already ~accurate (10.94 hrs with last_call_at)")

        # By facility corrected
        print_section("BY FACILITY - Using FIRST Call (Corrected)")

        cur.execute("""
            WITH first_calls_raw AS (
                SELECT
                    caller_phone,
                    MIN(call_datetime) as first_call_time
                FROM call_level_data
                WHERE caller_phone IS NOT NULL
                GROUP BY caller_phone
            ),
            leads_with_first_calls AS (
                SELECT
                    pdl.facility_name,
                    pdl.id,
                    pdl.created_time,
                    fcr.first_call_time,
                    EXTRACT(EPOCH FROM (fcr.first_call_time - pdl.created_time)) / 3600 as hours_to_first_call
                FROM power_dialer_leads pdl
                LEFT JOIN first_calls_raw fcr ON pdl.phone_number = fcr.caller_phone
                WHERE pdl.created_time IS NOT NULL
            )
            SELECT
                facility_name,
                COUNT(*) as lead_count,
                COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) / NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(hours_to_first_call), 2) as avg_hours
            FROM leads_with_first_calls
            GROUP BY facility_name
            ORDER BY lead_count DESC
            LIMIT 15
        """)

        print(f"{'Facility':<25} {'Total':<8} {'Called':<8} {'%':<8} {'Avg Hours':<12}")
        print("-" * 75)
        for row in cur.fetchall():
            print(f"{(row['facility_name'] or '—')[:24]:<25} {row['lead_count']:<8} {row['called_count']:<8} "
                  f"{row['pct_called']:<8} {row['avg_hours'] or '—':<12}")

        # Historical trend
        print_section("HISTORICAL TREND - First Calls (Corrected)")

        cur.execute("""
            WITH first_calls_raw AS (
                SELECT
                    caller_phone,
                    MIN(call_datetime) as first_call_time
                FROM call_level_data
                WHERE caller_phone IS NOT NULL
                GROUP BY caller_phone
            ),
            leads_with_first_calls AS (
                SELECT
                    DATE(pdl.created_time) as created_date,
                    pdl.id,
                    fcr.first_call_time,
                    EXTRACT(EPOCH FROM (fcr.first_call_time - pdl.created_time)) / 3600 as hours_to_first_call
                FROM power_dialer_leads pdl
                LEFT JOIN first_calls_raw fcr ON pdl.phone_number = fcr.caller_phone
                WHERE pdl.created_time >= NOW() - INTERVAL '30 days'
                AND pdl.created_time IS NOT NULL
            )
            SELECT
                created_date,
                COUNT(*) as total,
                COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) as called,
                ROUND(100.0 * COUNT(CASE WHEN first_call_time IS NOT NULL THEN 1 END) / COUNT(*), 1) as pct,
                ROUND(AVG(hours_to_first_call), 2) as avg_hours
            FROM leads_with_first_calls
            GROUP BY created_date
            ORDER BY created_date DESC
        """)

        print(f"{'Date':<15} {'Total':<8} {'Called':<8} {'%':<8} {'Avg Hours':<12}")
        print("-" * 60)
        for row in cur.fetchall():
            date_str = row['created_date'].strftime("%Y-%m-%d") if row['created_date'] else "—"
            print(f"{date_str:<15} {row['total']:<8} {row['called']:<8} {row['pct']:<8} "
                  f"{row['avg_hours'] or '—':<12}")

    conn.close()

    print(f"\n{'='*80}")
    print("✅ CORRECTED ANALYSIS COMPLETE")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
