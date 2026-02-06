#!/usr/bin/env python3
"""
Query: Average response time for leads that came in last Monday-Friday 10am-6pm
"""
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
import pytz

# Load environment variables
load_dotenv()

# Database connection
DATABASE_URL = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"

engine = create_engine(DATABASE_URL)

# Get last Monday-Friday date range
today = datetime.now(pytz.UTC).date()
days_since_friday = (today.weekday() - 4) % 7  # 0 = Monday, 4 = Friday
if days_since_friday == 0:
    # Today is Friday, so last Friday-Monday is last week
    last_friday = today - timedelta(days=2)
    last_monday = last_friday - timedelta(days=4)
elif today.weekday() == 5:  # Saturday
    last_friday = today - timedelta(days=1)
    last_monday = last_friday - timedelta(days=4)
elif today.weekday() == 6:  # Sunday
    last_friday = today - timedelta(days=2)
    last_monday = last_friday - timedelta(days=4)
else:
    # Weekday in middle of week
    last_friday = today - timedelta(days=(today.weekday() - 4))
    last_monday = last_friday - timedelta(days=4)

print(f"📅 Last Business Week: {last_monday} to {last_friday}")
print(f"⏰ Time Window: 10:00 AM - 6:00 PM\n")

# Query for leads that came in during business hours last week
query = text("""
WITH last_week_leads AS (
    SELECT
        id,
        meta_lead_id,
        created_time,
        last_call_at,
        dialer_status,
        facility_name,
        phone_number
    FROM power_dialer_leads
    WHERE
        created_time IS NOT NULL
        AND DATE(created_time AT TIME ZONE 'America/New_York') >= :monday_date
        AND DATE(created_time AT TIME ZONE 'America/New_York') <= :friday_date
        AND EXTRACT(DOW FROM created_time AT TIME ZONE 'America/New_York') BETWEEN 1 AND 5
        AND EXTRACT(HOUR FROM created_time AT TIME ZONE 'America/New_York') >= 10
        AND EXTRACT(HOUR FROM created_time AT TIME ZONE 'America/New_York') < 18
)
SELECT
    COUNT(*) as total_leads,
    COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as leads_called,
    COUNT(CASE WHEN last_call_at IS NULL THEN 1 END) as leads_not_called,
    ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
        NULLIF(COUNT(*), 0), 2) as pct_called,
    ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours_to_call,
    ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as avg_minutes_to_call,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours_to_call,
    ROUND(MIN(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as min_minutes_to_call,
    ROUND(MAX(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as max_minutes_to_call
FROM last_week_leads
WHERE last_call_at IS NOT NULL;
""")

try:
    with engine.connect() as connection:
        result = connection.execute(query, {
            "monday_date": last_monday,
            "friday_date": last_friday
        })
        row = result.fetchone()

        if row:
            print("📊 RESULTS:\n")
            print(f"Total leads: {row[0]}")
            print(f"Leads called: {row[1]}")
            print(f"Leads not called: {row[2]}")
            print(f"% Called: {row[3]}%\n")

            if row[4] is not None:
                print(f"✅ Average response time: {row[4]} hours ({row[5]:.1f} minutes)")
                print(f"📈 Median response time: {row[6]} hours")
                if row[7] is not None and row[8] is not None:
                    print(f"⏱️  Fastest response: {row[7]:.1f} minutes")
                    print(f"🐢 Slowest response: {row[8]:.1f} minutes")
            else:
                print("❌ No calls made to leads from this period")
        else:
            print("❌ No leads found in that period")

except Exception as e:
    print(f"❌ Database error: {e}")
    print(f"\nConnection string: {DATABASE_URL}")
