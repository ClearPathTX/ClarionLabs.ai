#!/usr/bin/env python3
"""Check latest data in AWS database"""
from sqlalchemy import create_engine, text
from app.core.config import settings

engine = create_engine(settings.DATABASE_URI)

with engine.connect() as conn:
    print("\n=== LATEST DATA SUMMARY ===\n")

    # Get latest 10 dates from ad_group_performance for Wellness Haven
    print("Latest Google Ads Data (Wellness Haven):")
    result = conn.execute(text("""
        SELECT date, campaign_name, clicks, impressions, conversions
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
        ORDER BY date DESC
        LIMIT 10
    """))
    for row in result:
        print(f"  {row[0]} | Clicks: {row[2]}, Impressions: {row[3]}, Conversions: {row[4]}")

    # Get latest call data
    print("\n\nLatest Call Data (last 10):")
    result = conn.execute(text("""
        SELECT call_datetime, campaign_name, call_status, call_duration_seconds
        FROM call_level_data
        WHERE campaign_name LIKE '%Wellness Haven%'
        ORDER BY call_datetime DESC
        LIMIT 10
    """))
    for row in result:
        print(f"  {row[0]} | Status: {row[2]}, Duration: {row[3]}s")

    # Get latest CRM data
    print("\n\nLatest CRM Data (last 10):")
    result = conn.execute(text("""
        SELECT lead_created_at, campaign_name, lead_status, lead_value
        FROM crm_enhancement
        WHERE campaign_name LIKE '%Wellness Haven%'
        ORDER BY lead_created_at DESC
        LIMIT 10
    """))
    for row in result:
        print(f"  {row[0]} | Status: {row[2]}, Value: ${row[3]}")
