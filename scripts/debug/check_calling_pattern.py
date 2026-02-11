#!/usr/bin/env python3
"""
Check calling pattern - when are leads actually being called?
"""
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
import pytz

load_dotenv()

DATABASE_URL = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"

engine = create_engine(DATABASE_URL)

query = text("""
SELECT
    DATE(created_time AT TIME ZONE 'America/New_York') as creation_date,
    DATE(last_call_at AT TIME ZONE 'America/New_York') as call_date,
    COUNT(*) as count,
    ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600), 2) as avg_hours
FROM power_dialer_leads
WHERE
    created_time IS NOT NULL
    AND last_call_at IS NOT NULL
    AND created_time >= '2026-02-02'::timestamp
    AND created_time <= '2026-02-06'::timestamp
GROUP BY
    DATE(created_time AT TIME ZONE 'America/New_York'),
    DATE(last_call_at AT TIME ZONE 'America/New_York')
ORDER BY creation_date, call_date;
""")

try:
    with engine.connect() as connection:
        result = connection.execute(query)

        print("📊 LEADS BY CREATION DATE vs CALL DATE:\n")
        print(f"{'Created':<15} {'Called':<15} {'Count':<8} {'Avg Hours':<12}")
        print("-" * 55)

        for row in result:
            created, called, count, avg_hours = row
            print(f"{str(created):<15} {str(called):<15} {count:<8} {avg_hours:<12.2f}")

except Exception as e:
    print(f"❌ Error: {e}")
