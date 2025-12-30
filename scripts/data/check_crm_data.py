#!/usr/bin/env python3
"""
Check CRM data freshness and completeness
"""
import os
import sys
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta

# Load environment variables
load_dotenv()

# Database connection parameters
DB_CONFIG = {
    'host': os.getenv('POSTGRES_SERVER'),
    'port': os.getenv('POSTGRES_PORT', '5432'),
    'database': os.getenv('POSTGRES_DB'),
    'user': os.getenv('POSTGRES_USER'),
    'password': os.getenv('POSTGRES_PASSWORD')
}

def execute_query(query, params=None):
    """Execute a query and return results"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(query, params)

        if cur.description:
            results = cur.fetchall()
            return results
        else:
            conn.commit()
            return []
    except Exception as e:
        print(f"Error: {e}")
        return None
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

def main():
    print("=" * 80)
    print("CRM DATA FRESHNESS CHECK")
    print("=" * 80)
    print()

    # Check if crm_enhancement table exists
    print("1️⃣  CHECKING CRM TABLE EXISTENCE:")
    print("-" * 80)
    table_check = """
    SELECT EXISTS (
        SELECT FROM information_schema.tables
        WHERE table_schema = 'public'
        AND table_name = 'crm_enhancement'
    );
    """
    exists = execute_query(table_check)
    if exists and exists[0]['exists']:
        print("✅ crm_enhancement table EXISTS")
    else:
        print("❌ crm_enhancement table DOES NOT EXIST")
        print("\n⚠️  ISSUE: The CRM table is missing from the database!")
        return
    print()

    # Get CRM table schema
    print("2️⃣  CRM TABLE SCHEMA:")
    print("-" * 80)
    schema_query = """
    SELECT column_name, data_type, is_nullable, column_default
    FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'crm_enhancement'
    ORDER BY ordinal_position;
    """
    columns = execute_query(schema_query)
    if columns:
        for col in columns:
            nullable = "NULL" if col['is_nullable'] == 'YES' else "NOT NULL"
            default = f" DEFAULT {col['column_default']}" if col['column_default'] else ""
            print(f"  • {col['column_name']:25} {col['data_type']:20} {nullable}{default}")
    print()

    # Get total count
    print("3️⃣  TOTAL RECORDS IN CRM:")
    print("-" * 80)
    count_query = "SELECT COUNT(*) as count FROM crm_enhancement;"
    count = execute_query(count_query)
    total_count = count[0]['count'] if count else 0
    print(f"  Total Leads: {total_count:,}")
    print()

    # Check date range
    print("4️⃣  DATA DATE RANGE:")
    print("-" * 80)
    date_range_query = """
    SELECT
        MIN(created_at) as earliest_created,
        MAX(created_at) as latest_created,
        MIN(call_datetime) as earliest_call,
        MAX(call_datetime) as latest_call
    FROM crm_enhancement;
    """
    date_range = execute_query(date_range_query)
    if date_range:
        row = date_range[0]
        print(f"  Created At Range:")
        print(f"    Earliest: {row['earliest_created']}")
        print(f"    Latest:   {row['latest_created']}")
        print(f"  Call DateTime Range:")
        print(f"    Earliest: {row['earliest_call']}")
        print(f"    Latest:   {row['latest_call']}")

        # Calculate how old the latest data is
        if row['latest_created']:
            now = datetime.now()
            latest = row['latest_created']
            age = now - latest
            print(f"\n  ⏰ Latest record is {age.days} days, {age.seconds // 3600} hours old")
    print()

    # Compare with call_level_data
    print("5️⃣  COMPARING WITH call_level_data:")
    print("-" * 80)
    call_data_query = """
    SELECT
        COUNT(*) as total_calls,
        MIN(call_datetime) as earliest,
        MAX(call_datetime) as latest
    FROM call_level_data;
    """
    call_data = execute_query(call_data_query)
    if call_data:
        row = call_data[0]
        print(f"  call_level_data:")
        print(f"    Total Calls: {row['total_calls']:,}")
        print(f"    Latest Call: {row['latest']}")

        # Check for missing records
        missing_query = """
        SELECT COUNT(*) as missing
        FROM call_level_data cld
        LEFT JOIN crm_enhancement crm ON cld.call_id = crm.call_id
        WHERE crm.call_id IS NULL;
        """
        missing = execute_query(missing_query)
        if missing:
            missing_count = missing[0]['missing']
            print(f"\n  ⚠️  MISSING FROM CRM: {missing_count} calls from call_level_data are NOT in crm_enhancement")

            if missing_count > 0:
                # Show which calls are missing
                missing_calls_query = """
                SELECT
                    cld.call_id,
                    cld.call_datetime,
                    cld.caller_phone,
                    cld.call_duration_seconds,
                    cld.keyword
                FROM call_level_data cld
                LEFT JOIN crm_enhancement crm ON cld.call_id = crm.call_id
                WHERE crm.call_id IS NULL
                ORDER BY cld.call_datetime DESC
                LIMIT 10;
                """
                missing_calls = execute_query(missing_calls_query)
                print(f"\n  📋 SAMPLE OF MISSING CALLS (showing up to 10):")
                for call in missing_calls:
                    print(f"    • Call ID: {call['call_id']} | {call['call_datetime']} | {call['caller_phone']} | Duration: {call['call_duration_seconds']}s | Keyword: {call['keyword']}")
    print()

    # Check recent records (last 7 days)
    print("6️⃣  RECENT ACTIVITY (Last 7 days):")
    print("-" * 80)
    seven_days_ago = datetime.now() - timedelta(days=7)
    recent_query = """
    SELECT
        DATE(call_datetime) as date,
        COUNT(*) as calls
    FROM crm_enhancement
    WHERE call_datetime >= %s
    GROUP BY DATE(call_datetime)
    ORDER BY date DESC;
    """
    recent = execute_query(recent_query, (seven_days_ago,))
    if recent:
        print("  Calls per day:")
        for row in recent:
            print(f"    {row['date']}: {row['calls']:,} calls")
    else:
        print("  ❌ No calls in the last 7 days!")
    print()

    # Check for leads created today
    print("7️⃣  TODAY'S ACTIVITY:")
    print("-" * 80)
    today_query = """
    SELECT COUNT(*) as today_count
    FROM crm_enhancement
    WHERE DATE(call_datetime) = CURRENT_DATE;
    """
    today = execute_query(today_query)
    if today:
        today_count = today[0]['today_count']
        print(f"  Leads created today: {today_count}")
        if today_count == 0:
            print("  ⚠️  WARNING: No leads created today!")
    print()

    # Check VOB and Admission status distribution
    print("8️⃣  STATUS DISTRIBUTION:")
    print("-" * 80)
    status_query = """
    SELECT
        vob_status,
        admission_status,
        COUNT(*) as count
    FROM crm_enhancement
    GROUP BY vob_status, admission_status
    ORDER BY count DESC;
    """
    statuses = execute_query(status_query)
    if statuses:
        print("  VOB Status | Admission Status | Count")
        for row in statuses:
            vob = row['vob_status'] or 'NULL'
            adm = row['admission_status'] or 'NULL'
            print(f"  {vob:15} | {adm:20} | {row['count']:,}")
    print()

    # Check latest 5 records
    print("9️⃣  LATEST 5 RECORDS IN CRM:")
    print("-" * 80)
    latest_query = """
    SELECT
        lead_id,
        call_id,
        caller_phone,
        call_datetime,
        call_duration_seconds,
        campaign_name,
        keyword,
        vob_status,
        admission_status,
        created_at
    FROM crm_enhancement
    ORDER BY created_at DESC
    LIMIT 5;
    """
    latest = execute_query(latest_query)
    if latest:
        for i, row in enumerate(latest, 1):
            print(f"\n  Record {i}:")
            print(f"    Lead ID:      {row['lead_id']}")
            print(f"    Call ID:      {row['call_id']}")
            print(f"    Phone:        {row['caller_phone']}")
            print(f"    Call Time:    {row['call_datetime']}")
            print(f"    Duration:     {row['call_duration_seconds']}s")
            print(f"    Campaign:     {row['campaign_name']}")
            print(f"    Keyword:      {row['keyword']}")
            print(f"    VOB Status:   {row['vob_status']}")
            print(f"    Admission:    {row['admission_status']}")
            print(f"    Created:      {row['created_at']}")
    print()

    print("=" * 80)
    print("SUMMARY & RECOMMENDATIONS")
    print("=" * 80)

    # Generate recommendations
    recommendations = []

    if total_count == 0:
        recommendations.append("⚠️  CRITICAL: CRM table is empty! No leads are being tracked.")

    if date_range and date_range[0]['latest_created']:
        latest = date_range[0]['latest_created']
        now = datetime.now()
        age_hours = (now - latest).total_seconds() / 3600
        if age_hours > 24:
            recommendations.append(f"⚠️  Data is stale: Latest record is {age_hours:.1f} hours old")

    if missing and missing[0]['missing'] > 0:
        recommendations.append(f"⚠️  Sync Issue: {missing[0]['missing']} calls from call_level_data are missing in CRM")

    if today and today[0]['today_count'] == 0:
        recommendations.append("⚠️  No leads created today - check data pipeline")

    if recommendations:
        print("\n🔍 ISSUES FOUND:")
        for rec in recommendations:
            print(f"  {rec}")

        print("\n💡 RECOMMENDED ACTIONS:")
        print("  1. Check if the CRM sync job/script is running")
        print("  2. Verify the data pipeline from call_level_data to crm_enhancement")
        print("  3. Check for errors in application logs")
        print("  4. Ensure the CRM API endpoint is properly syncing new calls")
        print("  5. Consider implementing a scheduled job to sync missing records")
    else:
        print("\n✅ No major issues detected!")

    print()

if __name__ == "__main__":
    main()
