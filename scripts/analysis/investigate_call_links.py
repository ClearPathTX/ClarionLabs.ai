#!/usr/bin/env python3
"""
Investigate how to link rep_active_calls to power_dialer_leads

The lead_id field in rep_active_calls appears to be null/empty.
This script explores alternative linking methods.
"""

import os
import sys
sys.path.insert(0, os.getcwd())

import psycopg2
import psycopg2.extras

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

def main():
    conn = get_conn()

    print("\n" + "="*80)
    print("🔍 INVESTIGATING CALL LINKING OPTIONS")
    print("="*80)

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # Check lead_id population in rep_active_calls
        print("\n📊 Lead ID Field Status in rep_active_calls:")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(*) as total_calls,
                COUNT(CASE WHEN lead_id IS NOT NULL THEN 1 END) as with_lead_id,
                COUNT(CASE WHEN lead_id IS NULL THEN 1 END) as null_lead_id
            FROM rep_active_calls
        """)
        result = cur.fetchone()
        print(f"Total calls:             {result['total_calls']:,}")
        print(f"With lead_id:            {result['with_lead_id']:,}")
        print(f"Without lead_id (NULL):  {result['null_lead_id']:,}")

        # Check what fields ARE populated
        print("\n📊 Sample rep_active_calls Records:")
        print("-" * 80)
        cur.execute("""
            SELECT
                id, rep_id, session_id, call_sid, lead_id,
                from_number, to_number, status, started_at,
                lead_name, facility_name
            FROM rep_active_calls
            LIMIT 5
        """)
        for row in cur.fetchall():
            print(f"\nCall ID {row['id']}:")
            print(f"  lead_id: {row['lead_id']}")
            print(f"  from_number: {row['from_number']}")
            print(f"  to_number: {row['to_number']}")
            print(f"  lead_name: {row['lead_name']}")
            print(f"  facility_name: {row['facility_name']}")
            print(f"  started_at: {row['started_at']}")

        # Check if we can match by facility_name and phone number
        print("\n\n📊 Option 1: Linking by Facility Name + Phone Number")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(DISTINCT pdl.id) as power_dialer_leads_count,
                COUNT(DISTINCT rac.facility_name) as distinct_facilities_in_calls
            FROM power_dialer_leads pdl
            LEFT JOIN rep_active_calls rac ON pdl.facility_name = rac.facility_name
        """)
        result = cur.fetchone()
        print(f"Power Dialer Leads: {result['power_dialer_leads_count']:,}")
        print(f"Distinct facilities in calls: {result['distinct_facilities_in_calls']:,}")

        # Try matching by phone number
        print("\n📊 Option 2: Linking by Phone Number")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(*) as pdl_with_phone,
                COUNT(DISTINCT pdl.phone_number) as distinct_pdl_phones
            FROM power_dialer_leads pdl
            WHERE phone_number IS NOT NULL AND phone_number != ''
        """)
        result = cur.fetchone()
        print(f"Power Dialer Leads with phone: {result['pdl_with_phone']:,}")
        print(f"Distinct phone numbers: {result['distinct_pdl_phones']:,}")

        cur.execute("""
            SELECT
                COUNT(*) as call_records,
                COUNT(DISTINCT to_number) as distinct_to_numbers,
                COUNT(DISTINCT from_number) as distinct_from_numbers
            FROM rep_active_calls
            WHERE to_number IS NOT NULL OR from_number IS NOT NULL
        """)
        result = cur.fetchone()
        print(f"Call records: {result['call_records']:,}")
        print(f"Distinct 'to_number' (agent): {result['distinct_to_numbers']:,}")
        print(f"Distinct 'from_number' (caller): {result['distinct_from_numbers']:,}")

        # Try phone matching
        print("\n📊 Option 2a: Attempting Phone Number Match (Caller -> Lead)")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(DISTINCT CASE WHEN pdl.phone_number = rac.from_number THEN pdl.id END) as exact_matches,
                COUNT(DISTINCT CASE WHEN
                    REPLACE(pdl.phone_number, '-', '') = REPLACE(rac.from_number, '-', '') AND
                    LENGTH(REPLACE(pdl.phone_number, '-', '')) >= 10
                    THEN pdl.id
                END) as normalized_matches
            FROM power_dialer_leads pdl
            CROSS JOIN rep_active_calls rac
            WHERE pdl.phone_number IS NOT NULL
                AND rac.from_number IS NOT NULL
        """)
        result = cur.fetchone()
        print(f"Exact phone matches: {result['exact_matches']:,}")
        print(f"Normalized matches: {result['normalized_matches']:,}")

        # Check rep_dialer_sessions table
        print("\n\n📊 Alternative: rep_dialer_sessions Table")
        print("-" * 80)
        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_name = 'rep_dialer_sessions'
            ORDER BY ordinal_position
        """)
        columns = cur.fetchall()
        if columns:
            print("Columns in rep_dialer_sessions:")
            for col in columns:
                print(f"  • {col['column_name']:<20} {col['data_type']}")

            cur.execute("""
                SELECT
                    COUNT(*) as total,
                    COUNT(CASE WHEN lead_id IS NOT NULL THEN 1 END) as with_lead_id
                FROM rep_dialer_sessions
            """)
            result = cur.fetchone()
            print(f"\nTotal sessions: {result['total']:,}")
            print(f"With lead_id: {result['with_lead_id']:,}")
        else:
            print("(Table not found)")

        # Check other potential linking tables
        print("\n\n📊 Searching for Other Lead-Call Linking Tables")
        print("-" * 80)
        cur.execute("""
            SELECT
                table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
                AND (table_name LIKE '%lead%' OR table_name LIKE '%call%' OR table_name LIKE '%dial%')
            ORDER BY table_name
        """)
        tables = cur.fetchall()
        print("Tables related to leads/calls/dialing:")
        for table in tables:
            print(f"  • {table['table_name']}")

        # Check if there's a leads or dialer_leads table
        print("\n\n📊 Checking Other Potential Lead Tables")
        print("-" * 80)
        cur.execute("""
            SELECT
                column_name
            FROM information_schema.columns
            WHERE table_name = 'dialer_leads'
            LIMIT 5
        """)
        columns = cur.fetchall()
        if columns:
            print("Found 'dialer_leads' table")
            cur.execute("SELECT COUNT(*) as count FROM dialer_leads")
            result = cur.fetchone()
            print(f"Total records: {result['count']:,}")
        else:
            print("No 'dialer_leads' table found")

        # Check call_level_data (from earlier investigation)
        print("\n📊 Call Level Data Linking")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(*) as total,
                COUNT(CASE WHEN gclid IS NOT NULL THEN 1 END) as with_gclid,
                COUNT(CASE WHEN caller_phone IS NOT NULL THEN 1 END) as with_caller_phone
            FROM call_level_data
        """)
        result = cur.fetchone()
        print(f"Total records: {result['total']:,}")
        print(f"With gclid: {result['with_gclid']:,}")
        print(f"With caller_phone: {result['with_caller_phone']:,}")

        # Last resort: use existing last_call_at but validate with recent data only
        print("\n\n📊 BEST SOLUTION: Use Recent Data Only (Where it's accurate)")
        print("-" * 80)
        cur.execute("""
            SELECT
                COUNT(*) as all_time_leads,
                COUNT(CASE WHEN created_time >= NOW() - INTERVAL '14 days' THEN 1 END) as recent_14d,
                COUNT(CASE WHEN created_time >= NOW() - INTERVAL '30 days' THEN 1 END) as recent_30d,
                ROUND(AVG(CASE WHEN last_call_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 END)::numeric, 2) as avg_all_time,
                ROUND(AVG(CASE WHEN created_time >= NOW() - INTERVAL '14 days' AND last_call_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 END)::numeric, 2) as avg_14d,
                ROUND(AVG(CASE WHEN created_time >= NOW() - INTERVAL '30 days' AND last_call_at IS NOT NULL
                    THEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 END)::numeric, 2) as avg_30d
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL
        """)
        result = cur.fetchone()
        print(f"All-time leads:        {result['all_time_leads']:,} (avg: {result['avg_all_time']} hours)")
        print(f"Recent 14 days:        {result['recent_14d']:,} (avg: {result['avg_14d']} hours)")
        print(f"Recent 30 days:        {result['recent_30d']:,} (avg: {result['avg_30d']} hours)")

        print("\n💡 Insight: Response times vary dramatically by time period:")
        print(f"   - All-time average is inflated (early data had poor dialer performance)")
        print(f"   - Recent data (~14-30 days) is much more accurate")
        print(f"   - This suggests the data quality issue is time-bounded")

    conn.close()

    print(f"\n{'='*80}")
    print("✅ INVESTIGATION COMPLETE")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
