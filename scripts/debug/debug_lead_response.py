#!/usr/bin/env python3
"""
Debug: Look at the actual lead response time data to find outliers
"""
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
import pytz

load_dotenv()

DATABASE_URL = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"

engine = create_engine(DATABASE_URL)

# Get last Monday-Friday date range
today = datetime.now(pytz.UTC).date()
days_since_friday = (today.weekday() - 4) % 7
if days_since_friday == 0:
    last_friday = today - timedelta(days=2)
    last_monday = last_friday - timedelta(days=4)
elif today.weekday() == 5:
    last_friday = today - timedelta(days=1)
    last_monday = last_friday - timedelta(days=4)
elif today.weekday() == 6:
    last_friday = today - timedelta(days=2)
    last_monday = last_friday - timedelta(days=4)
else:
    last_friday = today - timedelta(days=(today.weekday() - 4))
    last_monday = last_friday - timedelta(days=4)

print(f"📅 Last Business Week: {last_monday} to {last_friday}\n")

# Query to see actual data
query = text("""
SELECT
    id,
    meta_lead_id,
    phone_number,
    created_time,
    last_call_at,
    dialer_status,
    ROUND(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600, 2) as hours_to_call
FROM power_dialer_leads
WHERE
    created_time IS NOT NULL
    AND last_call_at IS NOT NULL
    AND DATE(created_time AT TIME ZONE 'America/New_York') >= :monday_date
    AND DATE(created_time AT TIME ZONE 'America/New_York') <= :friday_date
    AND EXTRACT(DOW FROM created_time AT TIME ZONE 'America/New_York') BETWEEN 1 AND 5
    AND EXTRACT(HOUR FROM created_time AT TIME ZONE 'America/New_York') >= 10
    AND EXTRACT(HOUR FROM created_time AT TIME ZONE 'America/New_York') < 18
ORDER BY hours_to_call DESC
LIMIT 20;
""")

try:
    with engine.connect() as connection:
        result = connection.execute(query, {
            "monday_date": last_monday,
            "friday_date": last_friday
        })

        print("🔍 TOP 20 SLOWEST RESPONSES:\n")
        print(f"{'ID':<6} {'Phone':<15} {'Created':<25} {'Called':<25} {'Hours':<10}")
        print("-" * 95)

        for row in result:
            lead_id, meta_id, phone, created, called, status, hours = row
            print(f"{lead_id:<6} {phone:<15} {str(created):<25} {str(called):<25} {hours:<10.2f}")

        print("\n" + "=" * 95)

        # Now check for negative response times (called before created)
        query2 = text("""
        SELECT COUNT(*)
        FROM power_dialer_leads
        WHERE
            created_time IS NOT NULL
            AND last_call_at IS NOT NULL
            AND last_call_at < created_time
            AND DATE(created_time AT TIME ZONE 'America/New_York') >= :monday_date
            AND DATE(created_time AT TIME ZONE 'America/New_York') <= :friday_date
        """)

        result2 = connection.execute(query2, {
            "monday_date": last_monday,
            "friday_date": last_friday
        })

        negative_count = result2.scalar()
        print(f"\n⚠️  Leads with NEGATIVE response time (called before created): {negative_count}")

        # Check timezone info
        query3 = text("""
        SELECT created_time, last_call_at FROM power_dialer_leads
        WHERE created_time IS NOT NULL AND last_call_at IS NOT NULL
        LIMIT 1
        """)

        result3 = connection.execute(query3)
        row3 = result3.fetchone()
        if row3:
            print(f"\n🕐 Sample Timestamps:")
            print(f"Created: {row3[0]} (Type: {type(row3[0])})")
            print(f"Called:  {row3[1]} (Type: {type(row3[1])})")

except Exception as e:
    print(f"❌ Error: {e}")
