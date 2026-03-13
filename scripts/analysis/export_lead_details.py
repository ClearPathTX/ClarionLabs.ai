#!/usr/bin/env python3
"""
Export detailed lead information for analysis.
Provides different views of lead cohorts.
"""

import os
import sys
sys.path.insert(0, os.getcwd())

import psycopg2
import psycopg2.extras
import csv
from datetime import datetime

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

def export_to_csv(filename, rows, columns):
    """Export query results to CSV"""
    with open(filename, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(zip(columns, row)))
    print(f"✅ Exported to {filename}")

def main():
    conn = get_conn()

    print("\n" + "="*80)
    print("📊 LEAD COHORT ANALYSIS - Detailed Export")
    print("="*80)

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # 1. LEADS NOT YET CALLED (6,510)
        print("\n📋 1. LEADS NOT YET CALLED (Status: Ready for Outreach)")
        print("-" * 80)

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                campaign_name,
                created_time,
                status,
                dialer_status,
                lead_score,
                vob_verified,
                attempts,
                keep_in_dialer
            FROM power_dialer_leads
            WHERE last_call_at IS NULL
            ORDER BY created_time DESC
            LIMIT 500
        """)

        not_called = cur.fetchall()
        print(f"Total not called: 6,510")
        print(f"Showing: {len(not_called)} leads")

        # Print summary
        print(f"\n{'ID':<8} {'Name':<20} {'Phone':<15} {'Facility':<20} {'Created':<20} {'Status':<15}")
        print("-" * 100)
        for i, row in enumerate(not_called[:20], 1):
            created = row['created_time'].strftime("%Y-%m-%d %H:%M") if row['created_time'] else "—"
            print(f"{row['id']:<8} {(row['full_name'] or '—')[:19]:<20} {(row['phone_number'] or '—')[:14]:<15} "
                  f"{(row['facility_name'] or '—')[:19]:<20} {created:<20} {(row['status'] or '—')[:14]:<15}")

        if len(not_called) > 20:
            print(f"... and {len(not_called) - 20} more")

        # 2. LEADS WITH SLOWEST RESPONSE TIME
        print("\n\n📋 2. LEADS WITH SLOWEST RESPONSE TIME (Called, but took long)")
        print("-" * 80)

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                campaign_name,
                created_time,
                last_call_at,
                ROUND(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600, 1) as hours_to_call,
                status,
                admitted
            FROM power_dialer_leads
            WHERE last_call_at IS NOT NULL
            ORDER BY (last_call_at - created_time) DESC
            LIMIT 500
        """)

        slowest = cur.fetchall()
        print(f"Showing: {len(slowest)} slowest response leads\n")

        print(f"{'ID':<8} {'Name':<20} {'Facility':<20} {'Hours to Call':<15} {'Admitted':<10}")
        print("-" * 75)
        for i, row in enumerate(slowest[:20], 1):
            admitted_str = "✅ Yes" if row['admitted'] else ("❌ No" if row['admitted'] is False else "?")
            hours = f"{row['hours_to_call']:.1f}" if row['hours_to_call'] else "—"
            print(f"{row['id']:<8} {(row['full_name'] or '—')[:19]:<20} {(row['facility_name'] or '—')[:19]:<20} "
                  f"{hours:<15} {admitted_str:<10}")

        if len(slowest) > 20:
            print(f"... and {len(slowest) - 20} more")

        # 3. LEADS WITH FASTEST RESPONSE TIME (What works)
        print("\n\n📋 3. LEADS WITH FASTEST RESPONSE TIME (Best Performance)")
        print("-" * 80)

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                campaign_name,
                created_time,
                last_call_at,
                ROUND(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600, 1) as hours_to_call,
                status,
                admitted
            FROM power_dialer_leads
            WHERE last_call_at IS NOT NULL
            ORDER BY (last_call_at - created_time) ASC
            LIMIT 500
        """)

        fastest = cur.fetchall()
        print(f"Showing: {len(fastest)} fastest response leads\n")

        print(f"{'ID':<8} {'Name':<20} {'Facility':<20} {'Hours to Call':<15} {'Admitted':<10}")
        print("-" * 75)
        for i, row in enumerate(fastest[:20], 1):
            admitted_str = "✅ Yes" if row['admitted'] else ("❌ No" if row['admitted'] is False else "?")
            hours = f"{row['hours_to_call']:.2f}" if row['hours_to_call'] else "—"
            print(f"{row['id']:<8} {(row['full_name'] or '—')[:19]:<20} {(row['facility_name'] or '—')[:19]:<20} "
                  f"{hours:<15} {admitted_str:<10}")

        if len(fastest) > 20:
            print(f"... and {len(fastest) - 20} more")

        # 4. MOST RECENT LEADS
        print("\n\n📋 4. MOST RECENT LEADS (Last 500 Incoming)")
        print("-" * 80)

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                campaign_name,
                created_time,
                last_call_at,
                status,
                dialer_status,
                lead_score
            FROM power_dialer_leads
            ORDER BY created_time DESC
            LIMIT 500
        """)

        recent = cur.fetchall()
        print(f"Showing: {len(recent)} most recent leads\n")

        print(f"{'ID':<8} {'Name':<20} {'Facility':<20} {'Created':<20} {'Called':<10} {'Score':<8}")
        print("-" * 90)
        for i, row in enumerate(recent[:20], 1):
            created = row['created_time'].strftime("%Y-%m-%d %H:%M") if row['created_time'] else "—"
            called = "✅" if row['last_call_at'] else "⏳"
            print(f"{row['id']:<8} {(row['full_name'] or '—')[:19]:<20} {(row['facility_name'] or '—')[:19]:<20} "
                  f"{created:<20} {called:<10} {row['lead_score'] or 0:<8}")

        if len(recent) > 20:
            print(f"... and {len(recent) - 20} more")

        # 5. BY FACILITY - QUEUE STATUS
        print("\n\n📋 5. QUEUE STATUS BY FACILITY")
        print("-" * 80)

        cur.execute("""
            SELECT
                facility_name,
                COUNT(*) as total,
                COUNT(CASE WHEN last_call_at IS NULL THEN 1 END) as pending,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NULL THEN 1 END) / COUNT(*), 1) as pct_pending,
                COUNT(CASE WHEN admitted = TRUE THEN 1 END) as admitted
            FROM power_dialer_leads
            GROUP BY facility_name
            ORDER BY pending DESC
            LIMIT 20
        """)

        by_facility = cur.fetchall()
        print(f"\n{'Facility':<25} {'Total':<8} {'Pending':<10} {'Called':<10} {'% Pending':<12} {'Admitted':<10}")
        print("-" * 80)
        for row in by_facility:
            print(f"{(row['facility_name'] or '—')[:24]:<25} {row['total']:<8} {row['pending']:<10} "
                  f"{row['called']:<10} {row['pct_pending']}%{' ':<9} {row['admitted']:<10}")

        # 6. DIALER STATUS BREAKDOWN
        print("\n\n📋 6. DIALER STATUS BREAKDOWN")
        print("-" * 80)

        cur.execute("""
            SELECT
                dialer_status,
                COUNT(*) as count,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) as percentage
            FROM power_dialer_leads
            WHERE dialer_status IS NOT NULL
            GROUP BY dialer_status
            ORDER BY count DESC
        """)

        dialer_statuses = cur.fetchall()
        print(f"\n{'Status':<25} {'Count':<10} {'Percentage':<12}")
        print("-" * 50)
        for row in dialer_statuses:
            print(f"{(row['dialer_status'] or '—'):<25} {row['count']:<10} {row['percentage']}%")

        # 7. LEAD SCORE ANALYSIS
        print("\n\n📋 7. LEAD SCORE ANALYSIS")
        print("-" * 80)

        cur.execute("""
            WITH scored AS (
                SELECT
                    CASE
                        WHEN lead_score >= 80 THEN 'High (80+)'
                        WHEN lead_score >= 60 THEN 'Medium (60-79)'
                        WHEN lead_score >= 40 THEN 'Low (40-59)'
                        WHEN lead_score >= 1 THEN 'Very Low (1-39)'
                        ELSE 'No Score'
                    END as score_range,
                    last_call_at,
                    created_time
                FROM power_dialer_leads
            )
            SELECT
                score_range,
                COUNT(*) as count,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) / COUNT(*), 1) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600), 1) as avg_response_hours
            FROM scored
            GROUP BY score_range
            ORDER BY
                CASE score_range
                    WHEN 'High (80+)' THEN 1
                    WHEN 'Medium (60-79)' THEN 2
                    WHEN 'Low (40-59)' THEN 3
                    WHEN 'Very Low (1-39)' THEN 4
                    ELSE 5
                END
        """)

        score_analysis = cur.fetchall()
        print(f"\n{'Score Range':<18} {'Count':<10} {'Called':<10} {'% Called':<12} {'Avg Response':<15}")
        print("-" * 70)
        for row in score_analysis:
            print(f"{row['score_range']:<18} {row['count']:<10} {row['called']:<10} "
                  f"{row['pct_called']}%{' ':<8} {row['avg_response_hours'] or '—':<15}")

    conn.close()
    print(f"\n{'='*80}")
    print("✅ Analysis Complete")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
