#!/usr/bin/env python3
"""
CTM First Call Analysis - Accurate Response Time Tracking

Pulls call records from CallTrackingMetrics API and matches to power_dialer_leads
to calculate ACTUAL first call response times (not last call).
"""

import os
import sys
sys.path.insert(0, os.getcwd())

import psycopg2
import psycopg2.extras
from datetime import datetime, timezone
from app.services.ctm_call_fetcher import CTMCallFetcher

env_vars = {}
with open('.env') as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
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

def normalize_phone(phone: str) -> str:
    """Normalize phone number to match CTM format."""
    if not phone:
        return ""
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    return digits

def main():
    print("\n" + "="*80)
    print("📞 CTM FIRST CALL ANALYSIS - Last 7 Days")
    print("="*80 + "\n")

    # Fetch calls from CTM
    print("📊 Fetching call records from CTM API...")
    fetcher = CTMCallFetcher()
    first_calls = fetcher.get_first_calls_by_phone(days=7)

    if not first_calls:
        print("❌ No calls found in CTM for the last 7 days")
        print("   Please verify CTM API credentials are correct")
        return

    print(f"✅ Found {len(first_calls)} unique phone numbers with calls in last 7 days\n")

    # Connect to database
    conn = get_conn()

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:

        # Get leads from last 7 days
        print("="*80)
        print("📈 MATCHING CTM CALLS TO POWER DIALER LEADS")
        print("="*80 + "\n")

        cur.execute("""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                created_time,
                last_call_at
            FROM power_dialer_leads
            WHERE created_time >= NOW() - INTERVAL '7 days'
            ORDER BY created_time DESC
        """)

        leads = cur.fetchall()
        matched = 0
        not_matched = 0
        response_times = []

        print(f"{'Lead ID':<8} {'Name':<20} {'Phone':<15} {'Created':<20} {'First Call':<20} {'Hours':<8} {'Status':<20}")
        print("-" * 130)

        for lead in leads:
            lead_phone = normalize_phone(lead['phone_number'])

            if lead_phone in first_calls:
                ctm_call = first_calls[lead_phone]
                matched += 1

                if lead['created_time'] and ctm_call.call_datetime:
                    # Convert to UTC for proper comparison
                    if ctm_call.call_datetime.tzinfo:
                        call_datetime_utc = ctm_call.call_datetime.astimezone(timezone.utc).replace(tzinfo=None)
                    else:
                        call_datetime_utc = ctm_call.call_datetime

                    lead_created_utc = lead['created_time'].replace(tzinfo=None)
                    time_diff = call_datetime_utc - lead_created_utc
                    hours = time_diff.total_seconds() / 3600
                    response_times.append(hours)

                    created_str = lead['created_time'].strftime("%m-%d %H:%M")
                    call_str = call_datetime_utc.strftime("%m-%d %H:%M")
                    hours_str = f"{hours:.1f}"
                    status = f"✅ MATCHED ({hours:.1f}h)"

                    print(f"{lead['id']:<8} {(lead['full_name'] or '—')[:19]:<20} {lead_phone[-10:]:<15} {created_str:<20} {call_str:<20} {hours_str:<8} {status:<20}")
                else:
                    print(f"{lead['id']:<8} {(lead['full_name'] or '—')[:19]:<20} {lead_phone[-10:]:<15} {'—':<20} {'—':<20} {'—':<8} {'⚠️ MATCHED (no time)':<20}")
            else:
                not_matched += 1

        # Summary statistics
        print("\n\n" + "="*80)
        print("📊 MATCHING RESULTS")
        print("="*80 + "\n")

        total_leads = len(leads)
        print(f"Total leads (last 7 days):        {total_leads:,}")
        print(f"Matched to CTM calls:            {matched:,} ({100*matched/total_leads:.1f}%)")
        print(f"No call record found:            {not_matched:,} ({100*not_matched/total_leads:.1f}%)")

        if response_times:
            avg_hours = sum(response_times) / len(response_times)
            min_hours = min(response_times)
            max_hours = max(response_times)
            response_times.sort()
            median_hours = response_times[len(response_times)//2]

            print(f"\n\n✅ FIRST CALL RESPONSE TIME (Accurate Data from CTM):")
            print("-" * 80)
            print(f"   Average:     {avg_hours:.2f} hours ({avg_hours/24:.2f} days)")
            print(f"   Median:      {median_hours:.2f} hours ({median_hours/24:.2f} days)")
            print(f"   Min:         {min_hours:.2f} hours")
            print(f"   Max:         {max_hours:.2f} hours")

            print(f"\n\n📊 COMPARISON: last_call_at vs CTM First Call")
            print("-" * 80)

            # Get last_call_at metrics for same period
            cur.execute("""
                SELECT
                    ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours
                FROM power_dialer_leads
                WHERE created_time >= NOW() - INTERVAL '7 days'
                    AND last_call_at IS NOT NULL
            """)

            last_call_result = cur.fetchone()

            print(f"{'Metric':<30} {'last_call_at':<20} {'CTM First Call':<20}")
            print("-" * 70)
            print(f"{'Average':<30} {float(last_call_result['avg_hours']) if last_call_result['avg_hours'] else 0:<20.2f} {avg_hours:<20.2f}")
            print(f"{'Median':<30} {float(last_call_result['median_hours']) if last_call_result['median_hours'] else 0:<20.2f} {median_hours:<20.2f}")

            if last_call_result['avg_hours']:
                improvement = (float(last_call_result['avg_hours']) - avg_hours) / float(last_call_result['avg_hours']) * 100
                print(f"\n💡 CTM data shows {improvement:.0f}% {'LOWER' if improvement > 0 else 'HIGHER'} response times than last_call_at")
                if improvement > 0:
                    print(f"   This suggests some leads are being called multiple times")
        else:
            print("❌ No response time data available (no matched calls with timestamps)")

        print(f"\n\n✅ SAMPLE MATCHED LEADS:")
        print("-" * 80)

        sample_count = 0
        for lead in leads[:10]:
            lead_phone = normalize_phone(lead['phone_number'])
            if lead_phone in first_calls and sample_count < 5:
                ctm_call = first_calls[lead_phone]
                if lead['created_time'] and ctm_call.call_datetime:
                    # Convert to UTC for proper comparison
                    if ctm_call.call_datetime.tzinfo:
                        call_datetime_utc = ctm_call.call_datetime.astimezone(timezone.utc).replace(tzinfo=None)
                    else:
                        call_datetime_utc = ctm_call.call_datetime

                    lead_created_utc = lead['created_time'].replace(tzinfo=None)
                    time_diff = call_datetime_utc - lead_created_utc
                    hours = time_diff.total_seconds() / 3600
                    print(f"\n📞 {lead['full_name']}")
                    print(f"   Lead Created:  {lead['created_time'].strftime('%Y-%m-%d %H:%M:%S')}")
                    print(f"   First Call:    {call_datetime_utc.strftime('%Y-%m-%d %H:%M:%S')}")
                    print(f"   Response Time: {hours:.1f} hours ({hours/24:.2f} days)")
                    print(f"   Facility:      {lead['facility_name']}")
                    print(f"   Call Outcome:  {ctm_call.call_outcome}")
                    sample_count += 1

    conn.close()

    print(f"\n{'='*80}")
    print("✅ CTM FIRST CALL ANALYSIS COMPLETE")
    print(f"{'='*80}\n")

if __name__ == "__main__":
    main()
