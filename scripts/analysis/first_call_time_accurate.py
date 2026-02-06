#!/usr/bin/env python3
"""
CORRECTED Lead Response Time Analysis using rep_active_calls for accurate first call timestamps

Uses the rep_active_calls table which has:
- lead_id (links to power_dialer_leads.id)
- started_at (actual call start time)

This avoids the last_call_at problem where multiple calls inflate response times.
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
    print("✅ FIRST CALL TIME ANALYSIS - Using rep_active_calls")
    print("="*80)

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # STEP 1: Validate rep_active_calls table structure
        print_section("STEP 1: Validating rep_active_calls Structure")

        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_name = 'rep_active_calls'
            ORDER BY ordinal_position
        """)

        columns = cur.fetchall()
        print("Columns in rep_active_calls:")
        for col in columns:
            print(f"  • {col['column_name']:<20} {col['data_type']}")

        # STEP 2: Get sample data to understand the structure
        print_section("STEP 2: Sample Data from rep_active_calls")

        cur.execute("""
            SELECT
                id,
                lead_id,
                started_at,
                answered_at,
                ended_at,
                duration_seconds,
                status,
                lead_name
            FROM rep_active_calls
            WHERE lead_id IS NOT NULL
            LIMIT 5
        """)

        samples = cur.fetchall()
        print(f"Found {len(samples)} sample records with lead_id:\n")
        for row in samples:
            print(f"  Call ID {row['id']}: lead_id={row['lead_id']}, started={row['started_at']}, duration={row['duration_seconds']}s")

        # STEP 3: Check link between rep_active_calls and power_dialer_leads
        print_section("STEP 3: Checking Lead ID Links")

        cur.execute("""
            SELECT
                COUNT(DISTINCT rac.lead_id) as total_unique_lead_ids,
                COUNT(DISTINCT CASE WHEN rac.lead_id IN (SELECT id FROM power_dialer_leads) THEN rac.lead_id END) as linked_to_power_dialer
            FROM rep_active_calls rac
            WHERE rac.lead_id IS NOT NULL
        """)

        result = cur.fetchone()
        print(f"Total unique lead_ids in rep_active_calls: {result['total_unique_lead_ids']:,}")
        print(f"Lead IDs linked to power_dialer_leads: {result['linked_to_power_dialer']:,}")

        # STEP 4: Get first call time per lead (accurate!)
        print_section("OVERALL METRICS - Using First Call from rep_active_calls")

        cur.execute("""
            WITH first_calls AS (
                -- Get the FIRST call for each lead
                SELECT
                    lead_id,
                    MIN(started_at) as first_call_time,
                    COUNT(*) as total_calls_for_lead
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                    AND started_at IS NOT NULL
                GROUP BY lead_id
            )
            SELECT
                COUNT(pdl.id) as total_leads,
                COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) as leads_with_calls,
                ROUND(100.0 * COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(pdl.id), 0), 2) as pct_with_calls,
                ROUND(AVG(EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as avg_hours_to_first_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as median_hours,
                ROUND(MIN(EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as min_hours,
                ROUND(MAX(EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as max_hours
            FROM power_dialer_leads pdl
            LEFT JOIN first_calls fc ON pdl.id = fc.lead_id
            WHERE pdl.created_time IS NOT NULL
        """)

        result = cur.fetchone()

        print(f"📈 Overall Metrics (ACCURATE - Using First Call):")
        print(f"   Total Leads:              {result['total_leads']:,}")
        print(f"   With Call Records:        {result['leads_with_calls']:,} ({result['pct_with_calls']}%)")
        print(f"   Average Response Time:    {result['avg_hours_to_first_call']} hours ({result['avg_hours_to_first_call']/24:.1f} days)")
        print(f"   Median Response Time:     {result['median_hours']} hours ({result['median_hours']/24:.1f} days)")
        print(f"   Range:                    {result['min_hours']} to {result['max_hours']} hours")

        # STEP 5: Compare old vs new metrics
        print_section("COMPARISON: OLD (last_call_at) vs NEW (first call)")

        # Get old metrics using last_call_at
        cur.execute("""
            SELECT
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called_count
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL AND last_call_at IS NOT NULL
        """)

        old_result = cur.fetchone()

        print(f"{'Metric':<30} {'OLD (last_call_at)':<25} {'NEW (first call)':<25}")
        print(f"-" * 80)
        print(f"{'Average Response':<30} {f'{old_result['avg_hours']} hours':<25} {f'{result['avg_hours_to_first_call']} hours':<25}")
        print(f"{'Median':<30} {f'{old_result['median_hours']} hours':<25} {f'{result['median_hours']} hours':<25}")
        print(f"{'Called Count':<30} {f'{old_result['called_count']:,}':<25} {f'{result['leads_with_calls']:,}':<25}")

        improvement = ((float(old_result['avg_hours']) - float(result['avg_hours_to_first_call'])) / float(old_result['avg_hours']) * 100) if old_result['avg_hours'] else 0
        print(f"\n✅ The NEW method shows {improvement:.1f}% lower response time (more accurate!)")

        # STEP 6: This week metrics
        print_section("THIS WEEK - Using FIRST Call")

        cur.execute("""
            WITH first_calls AS (
                SELECT
                    lead_id,
                    MIN(started_at) as first_call_time
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                    AND started_at IS NOT NULL
                GROUP BY lead_id
            )
            SELECT
                COUNT(pdl.id) as total_leads,
                COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) as leads_with_calls,
                ROUND(100.0 * COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(pdl.id), 0), 2) as pct_with_calls,
                ROUND(AVG(EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as avg_hours_to_first_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as median_hours
            FROM power_dialer_leads pdl
            LEFT JOIN first_calls fc ON pdl.id = fc.lead_id
            WHERE pdl.created_time >= NOW() - INTERVAL '7 days'
                AND pdl.created_time IS NOT NULL
        """)

        result = cur.fetchone()

        print(f"📈 This Week (CORRECTED):")
        print(f"   Total Leads:              {result['total_leads']:,}")
        print(f"   With Calls:               {result['leads_with_calls']:,} ({result['pct_with_calls']}%)")
        print(f"   Average to First Call:    {result['avg_hours_to_first_call']} hours ({result['avg_hours_to_first_call']/24:.1f} days)")
        print(f"   Median:                   {result['median_hours']} hours ({result['median_hours']/24:.1f} days)")

        # STEP 7: By facility
        print_section("BY FACILITY - Using FIRST Call")

        cur.execute("""
            WITH first_calls AS (
                SELECT
                    lead_id,
                    MIN(started_at) as first_call_time
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                    AND started_at IS NOT NULL
                GROUP BY lead_id
            )
            SELECT
                pdl.facility_name,
                COUNT(pdl.id) as lead_count,
                COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN fc.first_call_time IS NOT NULL THEN 1 END) / NULLIF(COUNT(pdl.id), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600)::numeric, 2) as avg_hours
            FROM power_dialer_leads pdl
            LEFT JOIN first_calls fc ON pdl.id = fc.lead_id
            WHERE pdl.created_time IS NOT NULL
            GROUP BY pdl.facility_name
            ORDER BY lead_count DESC
            LIMIT 15
        """)

        print(f"{'Facility':<25} {'Total':<8} {'Called':<8} {'%':<8} {'Avg Hours':<12}")
        print("-" * 75)
        for row in cur.fetchall():
            print(f"{(row['facility_name'] or '—')[:24]:<25} {row['lead_count']:<8} {row['called_count']:<8} \
{row['pct_called']:<8} {row['avg_hours'] or '—':<12}")

        # STEP 8: Distribution of response times
        print_section("RESPONSE TIME DISTRIBUTION")

        cur.execute("""
            WITH first_calls AS (
                SELECT
                    lead_id,
                    MIN(started_at) as first_call_time
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                    AND started_at IS NOT NULL
                GROUP BY lead_id
            ),
            with_times AS (
                SELECT
                    EXTRACT(EPOCH FROM (fc.first_call_time - pdl.created_time)) / 3600 as hours_to_call
                FROM power_dialer_leads pdl
                LEFT JOIN first_calls fc ON pdl.id = fc.lead_id
                WHERE pdl.created_time IS NOT NULL
                    AND fc.first_call_time IS NOT NULL
            ),
            bucketed AS (
                SELECT
                    CASE
                        WHEN hours_to_call <= 1 THEN '0-1 hours'
                        WHEN hours_to_call <= 4 THEN '1-4 hours'
                        WHEN hours_to_call <= 24 THEN '4-24 hours'
                        WHEN hours_to_call <= 72 THEN '1-3 days'
                        ELSE '>3 days'
                    END as bucket
                FROM with_times
            )
            SELECT
                bucket,
                COUNT(*) as count,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage
            FROM bucketed
            GROUP BY bucket
            ORDER BY
                CASE bucket
                    WHEN '0-1 hours' THEN 1
                    WHEN '1-4 hours' THEN 2
                    WHEN '4-24 hours' THEN 3
                    WHEN '1-3 days' THEN 4
                    ELSE 5
                END
        """)

        print(f"{'Time Window':<15} {'Count':<10} {'Percentage':<12}")
        print("-" * 40)
        for row in cur.fetchall():
            print(f"{row['bucket']:<15} {row['count']:<10} {row['percentage']}%")

        # STEP 9: Show multi-call analysis
        print_section("MULTI-CALL ANALYSIS")

        cur.execute("""
            WITH call_counts AS (
                SELECT
                    lead_id,
                    COUNT(*) as call_count
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                GROUP BY lead_id
            )
            SELECT
                call_count,
                COUNT(*) as leads_with_n_calls,
                ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM call_counts), 2) as percentage
            FROM call_counts
            GROUP BY call_count
            ORDER BY call_count
            LIMIT 10
        """)

        print(f"{'# of Calls':<15} {'Leads':<10} {'Percentage':<12}")
        print("-" * 40)
        for row in cur.fetchall():
            print(f"{row['call_count']:<15} {row['leads_with_n_calls']:<10} {row['percentage']}%")

        # STEP 10: Key findings summary
        print_section("KEY FINDINGS")

        cur.execute("""
            WITH call_counts AS (
                SELECT COUNT(*) as total_leads FROM power_dialer_leads WHERE created_time IS NOT NULL
            ),
            leads_with_multiple_calls AS (
                SELECT COUNT(DISTINCT lead_id) as count
                FROM rep_active_calls
                WHERE lead_id IS NOT NULL
                GROUP BY lead_id
                HAVING COUNT(*) > 1
            )
            SELECT
                ccl.total_leads,
                COUNT(DISTINCT rac.lead_id) as leads_with_calls,
                (SELECT count FROM leads_with_multiple_calls) as leads_with_multiple_calls
            FROM call_counts ccl, rep_active_calls rac
            GROUP BY ccl.total_leads
        """)

        try:
            result = cur.fetchone()
            if result:
                total = result['total_leads']
                with_calls = result['leads_with_calls'] or 0
                multiple = result['leads_with_multiple_calls'] or 0
                print(f"\n✅ Total leads in system:        {total:,}")
                print(f"✅ Leads with at least 1 call:  {with_calls:,} ({(with_calls/total*100) if total else 0:.1f}%)")
                print(f"✅ Leads with multiple calls:   {multiple:,} ({(multiple/total*100) if total else 0:.1f}%)")
                print(f"\n💡 The rep_active_calls approach correctly handles multi-call scenarios")
                print(f"   by using MIN(started_at) to capture only the FIRST call time.")
        except:
            print("Could not retrieve multi-call analysis")

    conn.close()

    print(f"\n{'='*80}")
    print("✅ ACCURATE FIRST CALL ANALYSIS COMPLETE")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
