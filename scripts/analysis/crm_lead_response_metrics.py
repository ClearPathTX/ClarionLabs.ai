#!/usr/bin/env python3
"""
CRM Lead Response Time & Admission Analytics
Shows when leads came in, how long until first call, and admission status.
"""

import os
import sys
sys.path.insert(0, os.getcwd())

import psycopg2
import psycopg2.extras
from datetime import datetime, timedelta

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
    print("🔍 CRM LEAD RESPONSE TIME & ADMISSION ANALYTICS")
    print("="*80)

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # 1. Overall Response Time Metrics
        print_section("1. OVERALL RESPONSE TIME METRICS")

        cur.execute("""
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as leads_called,
                COUNT(CASE WHEN last_call_at IS NULL THEN 1 END) as leads_not_called,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours_to_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours_to_call,
                ROUND(MIN(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as min_minutes_to_call,
                ROUND(MAX(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as max_minutes_to_call
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL
        """)

        row = cur.fetchone()
        print(f"📈 Total Leads Analyzed:        {row['total_leads']:,}")
        print(f"   Leads Called:                {row['leads_called']:,} ({row['pct_called']}%)")
        print(f"   Leads Not Yet Called:        {row['leads_not_called']:,} ({100 - row['pct_called']}%)")
        print()
        print(f"⏱️  RESPONSE TIME STATISTICS:")
        print(f"   Average Time to First Call:  {row['avg_hours_to_call']} hours")
        print(f"   Median Time to First Call:   {row['median_hours_to_call']} hours")
        print(f"   Fastest Response:            {row['min_minutes_to_call']} minutes")
        print(f"   Slowest Response:            {row['max_minutes_to_call']} minutes")

        # 2. Admission Metrics
        print_section("2. ADMISSION METRICS")

        cur.execute("""
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN admitted = TRUE THEN 1 END) as admitted_count,
                COUNT(CASE WHEN admitted = FALSE THEN 1 END) as not_admitted_count,
                COUNT(CASE WHEN admitted IS NULL THEN 1 END) as unknown_status,
                ROUND(100.0 * COUNT(CASE WHEN admitted = TRUE THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as admission_rate
            FROM power_dialer_leads
        """)

        row = cur.fetchone()
        print(f"✅ Admitted:                   {row['admitted_count']:,} ({row['admission_rate']}%)")
        print(f"❌ Not Admitted:               {row['not_admitted_count']:,}")
        print(f"❓ Unknown Status:             {row['unknown_status']:,}")

        # 3. Response Time by Admission Status
        print_section("3. RESPONSE TIME BY ADMISSION STATUS")

        cur.execute("""
            SELECT
                CASE
                    WHEN admitted = TRUE THEN '✅ Admitted'
                    WHEN admitted = FALSE THEN '❌ Not Admitted'
                    ELSE '❓ Unknown'
                END as admission_status,
                COUNT(*) as lead_count,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL
            GROUP BY admitted
            ORDER BY admitted DESC NULLS LAST
        """)

        for row in cur.fetchall():
            print(f"\n{row['admission_status']}")
            print(f"  Total Leads:      {row['lead_count']:,}")
            print(f"  Called:           {row['called_count']:,} ({row['pct_called']}%)")
            print(f"  Avg Time to Call: {row['avg_hours']} hours")
            print(f"  Median Time:      {row['median_hours']} hours")

        # 4. Response Time by Facility
        print_section("4. TOP 10 FACILITIES - RESPONSE TIME & ADMISSION")

        cur.execute("""
            SELECT
                facility_name,
                COUNT(*) as lead_count,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                COUNT(CASE WHEN admitted = TRUE THEN 1 END) as admitted_count,
                ROUND(100.0 * COUNT(CASE WHEN admitted = TRUE THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as admission_rate
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL AND facility_name IS NOT NULL
            GROUP BY facility_name
            ORDER BY lead_count DESC
            LIMIT 10
        """)

        rows = cur.fetchall()
        print(f"{'Facility':<25} {'Leads':<8} {'Called':<8} {'Avg Hrs':<10} {'Admitted':<10} {'Admit %':<8}")
        print("-" * 80)
        for row in rows:
            print(f"{row['facility_name'][:24]:<25} {row['lead_count']:<8} {row['called_count']:<8} "
                  f"{row['avg_hours']:<10} {row['admitted_count']:<10} {row['admission_rate']}%")

        # 5. Response Time Distribution
        print_section("5. RESPONSE TIME DISTRIBUTION (Hours Until First Call)")

        cur.execute("""
            WITH bucketed AS (
                SELECT
                    CASE
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 1 THEN '0-1 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 4 THEN '1-4 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 24 THEN '4-24 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 72 THEN '1-3 days'
                        ELSE '>3 days'
                    END as response_bucket
                FROM power_dialer_leads
                WHERE last_call_at IS NOT NULL AND created_time IS NOT NULL
            )
            SELECT
                response_bucket,
                COUNT(*) as count,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage
            FROM bucketed
            GROUP BY response_bucket
            ORDER BY
                CASE response_bucket
                    WHEN '0-1 hours' THEN 1
                    WHEN '1-4 hours' THEN 2
                    WHEN '4-24 hours' THEN 3
                    WHEN '1-3 days' THEN 4
                    ELSE 5
                END
        """)

        for row in cur.fetchall():
            bar = "█" * (int(row['percentage']) // 5)
            print(f"{row['response_bucket']:<15} {row['count']:>6} records {bar} {row['percentage']}%")

        # 6. Recent Leads - Quick View
        print_section("6. LATEST 20 LEADS - STATUS CHECK")

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                created_time,
                last_call_at,
                ROUND(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600, 1) as hours_to_call,
                admitted,
                status,
                dialer_status
            FROM power_dialer_leads
            ORDER BY created_time DESC
            LIMIT 20
        """)

        print(f"{'ID':<6} {'Name':<20} {'Status':<12} {'Called?':<10} {'Hrs to Call':<12} {'Admitted?':<10}")
        print("-" * 80)
        for row in cur.fetchall():
            called_status = "✅ Yes" if row['last_call_at'] else "⏳ No"
            admitted_status = "✅ Yes" if row['admitted'] else ("❌ No" if row['admitted'] is False else "?")
            hours = f"{row['hours_to_call']:.1f}" if row['hours_to_call'] else "—"
            print(f"{row['id']:<6} {row['full_name'][:19]:<20} {(row['status'] or '—')[:11]:<12} "
                  f"{called_status:<10} {hours:<12} {admitted_status:<10}")

    conn.close()
    print(f"\n{'='*80}")
    print("✅ Analysis Complete")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
