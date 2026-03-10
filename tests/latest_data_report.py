#!/usr/bin/env python3
"""Latest Data Report - AWS Database"""
from sqlalchemy import create_engine, text
from app.core.config import settings
from datetime import datetime

engine = create_engine(settings.DATABASE_URI)

with engine.connect() as conn:
    print("\n" + "="*80)
    print(f"AWS DATABASE - LATEST DATA REPORT")
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)

    # 1. Google Ads Data
    print("\n1. AD GROUP PERFORMANCE DATA (Wellness Haven)")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MAX(date) as latest_date,
            COUNT(DISTINCT date) as days_tracked,
            SUM(clicks) as total_clicks,
            SUM(impressions) as total_impressions,
            SUM(conversions) as total_conversions
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
    """))
    row = result.fetchone()
    print(f"Latest Date: {row[0]}")
    print(f"Days Tracked: {row[1]}")
    print(f"Total Clicks: {row[2]:,}")
    print(f"Total Impressions: {row[3]:,}")
    print(f"Total Conversions: {row[4]}")

    print("\nLast 7 Days:")
    result = conn.execute(text("""
        SELECT date, SUM(clicks) as clicks, SUM(impressions) as impressions, SUM(conversions) as conversions
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
        GROUP BY date
        ORDER BY date DESC
        LIMIT 7
    """))
    for row in result:
        print(f"  {row[0]} | Clicks: {row[1]:>4}, Impressions: {row[2]:>5}, Conversions: {row[3]}")

    # 2. Call Level Data
    print("\n2. CALL LEVEL DATA")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MAX(call_datetime) as latest_call,
            COUNT(*) as total_calls,
            AVG(call_duration_seconds) as avg_duration
        FROM call_level_data
    """))
    row = result.fetchone()
    print(f"Latest Call: {row[0]}")
    print(f"Total Calls: {row[1]:,}")
    print(f"Avg Duration: {row[2]:.1f} seconds")

    print("\nRecent Calls (last 5):")
    result = conn.execute(text("""
        SELECT call_datetime, call_outcome, call_duration_seconds, city
        FROM call_level_data
        ORDER BY call_datetime DESC
        LIMIT 5
    """))
    for row in result:
        print(f"  {row[0]} | Outcome: {row[1]:20s} | Duration: {row[2]:>4}s | City: {row[3]}")

    # 3. CRM Enhancement Data
    print("\n3. CRM ENHANCEMENT DATA (Wellness Haven)")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MAX(lead_created_at) as latest_lead,
            COUNT(*) as total_leads,
            COUNT(DISTINCT lead_status) as unique_statuses
        FROM crm_enhancement
        WHERE campaign_name LIKE '%Wellness Haven%'
    """))
    row = result.fetchone()
    print(f"Latest Lead: {row[0]}")
    print(f"Total Leads: {row[1]:,}")
    print(f"Unique Statuses: {row[2]}")

    print("\nRecent Leads (last 5):")
    result = conn.execute(text("""
        SELECT lead_created_at, lead_status, lead_value
        FROM crm_enhancement
        WHERE campaign_name LIKE '%Wellness Haven%'
        ORDER BY lead_created_at DESC
        LIMIT 5
    """))
    for row in result:
        print(f"  {row[0]} | Status: {row[1]:15s} | Value: ${row[2]:,.2f}")

    # 4. Keyword Performance
    print("\n4. KEYWORD PERFORMANCE (Wellness Haven)")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MAX(date) as latest_date,
            COUNT(DISTINCT keyword) as unique_keywords,
            SUM(clicks) as total_clicks,
            SUM(conversions) as total_conversions
        FROM keyword_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
    """))
    row = result.fetchone()
    print(f"Latest Date: {row[0]}")
    print(f"Unique Keywords: {row[1]:,}")
    print(f"Total Clicks: {row[2]:,}")
    print(f"Total Conversions: {row[3]}")

    print("\nTop 5 Keywords (by clicks, last 30 days):")
    result = conn.execute(text("""
        SELECT keyword, SUM(clicks) as clicks, SUM(conversions) as conversions
        FROM keyword_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
          AND date >= CURRENT_DATE - INTERVAL '30 days'
        GROUP BY keyword
        ORDER BY clicks DESC
        LIMIT 5
    """))
    for row in result:
        print(f"  {row[0][:50]:50s} | Clicks: {row[1]:>4}, Conv: {row[2]}")

    # Overall Summary
    print("\n" + "="*80)
    print("SUMMARY - LAST 30 DAYS (Wellness Haven)")
    print("="*80)
    result = conn.execute(text("""
        SELECT
            COUNT(DISTINCT date) as active_days,
            SUM(clicks) as clicks,
            SUM(impressions) as impressions,
            SUM(conversions) as conversions,
            CASE WHEN SUM(clicks) > 0 THEN SUM(conversions)*100.0/SUM(clicks) ELSE 0 END as conversion_rate
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
          AND date >= CURRENT_DATE - INTERVAL '30 days'
    """))
    row = result.fetchone()
    print(f"Active Days: {row[0]}")
    print(f"Total Clicks: {row[1]:,}")
    print(f"Total Impressions: {row[2]:,}")
    print(f"Total Conversions: {row[3]}")
    print(f"Conversion Rate: {row[4]:.2f}%")

    print("\n" + "="*80)
