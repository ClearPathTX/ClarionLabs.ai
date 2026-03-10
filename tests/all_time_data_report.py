#!/usr/bin/env python3
"""All-Time Data Report - AWS Database"""
from sqlalchemy import create_engine, text
from app.core.config import settings
from datetime import datetime

engine = create_engine(settings.DATABASE_URI)

with engine.connect() as conn:
    print("\n" + "="*80)
    print(f"AWS DATABASE - ALL-TIME DATA REPORT")
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)

    # 1. Ad Group Performance - All Campaigns
    print("\n1. AD GROUP PERFORMANCE DATA - ALL CAMPAIGNS")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MIN(date) as earliest_date,
            MAX(date) as latest_date,
            COUNT(DISTINCT date) as days_tracked,
            COUNT(DISTINCT campaign_name) as unique_campaigns,
            SUM(clicks) as total_clicks,
            SUM(impressions) as total_impressions,
            SUM(conversions) as total_conversions,
            CASE WHEN SUM(clicks) > 0 THEN SUM(conversions)*100.0/SUM(clicks) ELSE 0 END as conversion_rate
        FROM ad_group_performance
    """))
    row = result.fetchone()
    print(f"Date Range: {row[0]} to {row[1]}")
    print(f"Days Tracked: {row[2]}")
    print(f"Unique Campaigns: {row[3]}")
    print(f"Total Clicks: {row[4]:,}")
    print(f"Total Impressions: {row[5]:,}")
    print(f"Total Conversions: {row[6]}")
    print(f"Conversion Rate: {row[7]:.2f}%")

    # Top Campaigns by Clicks
    print("\nTop 10 Campaigns by Clicks (All-Time):")
    result = conn.execute(text("""
        SELECT
            campaign_name,
            SUM(clicks) as clicks,
            SUM(impressions) as impressions,
            SUM(conversions) as conversions,
            CASE WHEN SUM(clicks) > 0 THEN SUM(conversions)*100.0/SUM(clicks) ELSE 0 END as conv_rate
        FROM ad_group_performance
        GROUP BY campaign_name
        ORDER BY clicks DESC
        LIMIT 10
    """))
    for i, row in enumerate(result, 1):
        print(f"  {i}. {row[0][:50]}")
        print(f"     Clicks: {row[1]:,} | Impressions: {row[2]:,} | Conv: {row[3]} ({row[4]:.2f}%)")

    # 2. Wellness Haven Specific - All Time
    print("\n2. WELLNESS HAVEN CAMPAIGN - ALL-TIME")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MIN(date) as earliest_date,
            MAX(date) as latest_date,
            COUNT(DISTINCT date) as days_tracked,
            SUM(clicks) as total_clicks,
            SUM(impressions) as total_impressions,
            SUM(conversions) as total_conversions,
            CASE WHEN SUM(clicks) > 0 THEN SUM(conversions)*100.0/SUM(clicks) ELSE 0 END as conversion_rate,
            CASE WHEN SUM(impressions) > 0 THEN SUM(clicks)*100.0/SUM(impressions) ELSE 0 END as ctr
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
    """))
    row = result.fetchone()
    print(f"Campaign Period: {row[0]} to {row[1]}")
    print(f"Days Active: {row[2]}")
    print(f"Total Clicks: {row[3]:,}")
    print(f"Total Impressions: {row[4]:,}")
    print(f"Total Conversions: {row[5]}")
    print(f"Conversion Rate: {row[6]:.2f}%")
    print(f"Click-Through Rate: {row[7]:.2f}%")

    # Monthly Performance for Wellness Haven
    print("\nWellness Haven - Monthly Breakdown:")
    result = conn.execute(text("""
        SELECT
            TO_CHAR(date, 'YYYY-MM') as month,
            COUNT(DISTINCT date) as days,
            SUM(clicks) as clicks,
            SUM(impressions) as impressions,
            SUM(conversions) as conversions
        FROM ad_group_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
        GROUP BY TO_CHAR(date, 'YYYY-MM')
        ORDER BY month DESC
    """))
    for row in result:
        print(f"  {row[0]} | Days: {row[1]:>2} | Clicks: {row[2]:>4} | Impressions: {row[3]:>6} | Conv: {row[4]:>4}")

    # 3. Call Level Data - All Time
    print("\n3. CALL LEVEL DATA - ALL-TIME")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MIN(call_datetime) as earliest_call,
            MAX(call_datetime) as latest_call,
            COUNT(*) as total_calls,
            COUNT(DISTINCT call_datetime::date) as days_with_calls,
            AVG(call_duration_seconds) as avg_duration,
            MAX(call_duration_seconds) as max_duration,
            MIN(call_duration_seconds) as min_duration
        FROM call_level_data
    """))
    row = result.fetchone()
    print(f"Call Period: {row[0]} to {row[1]}")
    print(f"Total Calls: {row[2]:,}")
    print(f"Days with Calls: {row[3]}")
    print(f"Avg Duration: {row[4]:.1f} seconds ({row[4]/60:.1f} minutes)")
    print(f"Max Duration: {row[5]} seconds ({row[5]/60:.1f} minutes)")
    print(f"Min Duration: {row[6]} seconds")

    # Call Outcomes
    print("\nCall Outcomes (All-Time):")
    result = conn.execute(text("""
        SELECT call_outcome, COUNT(*) as count, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER(), 2) as percentage
        FROM call_level_data
        GROUP BY call_outcome
        ORDER BY count DESC
    """))
    for row in result:
        print(f"  {row[0]:25s}: {row[1]:>4} calls ({row[2]:>5}%)")

    # Top Cities by Call Volume
    print("\nTop 10 Cities by Call Volume:")
    result = conn.execute(text("""
        SELECT city, COUNT(*) as calls
        FROM call_level_data
        WHERE city IS NOT NULL
        GROUP BY city
        ORDER BY calls DESC
        LIMIT 10
    """))
    for i, row in enumerate(result, 1):
        print(f"  {i:>2}. {row[0]:25s}: {row[1]:>3} calls")

    # 4. CRM Enhancement Data - All Time
    print("\n4. CRM ENHANCEMENT DATA - ALL-TIME")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MIN(lead_created_at) as earliest_lead,
            MAX(lead_created_at) as latest_lead,
            COUNT(*) as total_leads,
            COUNT(DISTINCT campaign_name) as unique_campaigns,
            SUM(CASE WHEN vob_verified THEN 1 ELSE 0 END) as vob_verified_count,
            SUM(CASE WHEN admitted THEN 1 ELSE 0 END) as admitted_count
        FROM crm_enhancement
    """))
    row = result.fetchone()
    print(f"Lead Period: {row[0]} to {row[1]}")
    print(f"Total Leads: {row[2]:,}")
    print(f"Unique Campaigns: {row[3]}")
    print(f"VOB Verified: {row[4]} ({row[4]*100.0/row[2]:.1f}%)")
    print(f"Admitted: {row[5]} ({row[5]*100.0/row[2]:.1f}%)")

    # Leads by Campaign
    print("\nTop 10 Campaigns by Lead Count:")
    result = conn.execute(text("""
        SELECT
            campaign_name,
            COUNT(*) as leads,
            SUM(CASE WHEN vob_verified THEN 1 ELSE 0 END) as vob_verified,
            SUM(CASE WHEN admitted THEN 1 ELSE 0 END) as admitted
        FROM crm_enhancement
        GROUP BY campaign_name
        ORDER BY leads DESC
        LIMIT 10
    """))
    for i, row in enumerate(result, 1):
        print(f"  {i}. {row[0][:50]}")
        print(f"     Leads: {row[1]} | VOB: {row[2]} | Admitted: {row[3]}")

    # Wellness Haven CRM Data
    print("\nWellness Haven - CRM Details:")
    result = conn.execute(text("""
        SELECT
            COUNT(*) as total_leads,
            SUM(CASE WHEN vob_verified THEN 1 ELSE 0 END) as vob_verified,
            SUM(CASE WHEN admitted THEN 1 ELSE 0 END) as admitted,
            COUNT(DISTINCT status) as unique_statuses,
            AVG(rate) as avg_rate
        FROM crm_enhancement
        WHERE campaign_name LIKE '%Wellness Haven%'
    """))
    row = result.fetchone()
    print(f"  Total Leads: {row[0]}")
    print(f"  VOB Verified: {row[1]} ({row[1]*100.0/row[0]:.1f}%)")
    print(f"  Admitted: {row[2]} ({row[2]*100.0/row[0]:.1f}%)")
    print(f"  Unique Statuses: {row[3]}")
    if row[4]:
        print(f"  Average Rate: ${row[4]:,.2f}")

    # 5. Keyword Performance - All Time
    print("\n5. KEYWORD PERFORMANCE - ALL-TIME")
    print("-" * 80)
    result = conn.execute(text("""
        SELECT
            MIN(date) as earliest_date,
            MAX(date) as latest_date,
            COUNT(DISTINCT keyword) as unique_keywords,
            COUNT(DISTINCT campaign_name) as unique_campaigns,
            SUM(clicks) as total_clicks,
            SUM(impressions) as total_impressions,
            SUM(conversions) as total_conversions
        FROM keyword_performance
    """))
    row = result.fetchone()
    print(f"Date Range: {row[0]} to {row[1]}")
    print(f"Unique Keywords: {row[2]:,}")
    print(f"Unique Campaigns: {row[3]}")
    print(f"Total Clicks: {row[4]:,}")
    print(f"Total Impressions: {row[5]:,}")
    print(f"Total Conversions: {row[6]}")

    # Top Keywords - Wellness Haven
    print("\nWellness Haven - Top 10 Keywords by Clicks:")
    result = conn.execute(text("""
        SELECT
            keyword,
            SUM(clicks) as clicks,
            SUM(impressions) as impressions,
            SUM(conversions) as conversions
        FROM keyword_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
        GROUP BY keyword
        ORDER BY clicks DESC
        LIMIT 10
    """))
    for i, row in enumerate(result, 1):
        print(f"  {i:>2}. {row[0][:50]:50s} | Clicks: {row[1]:>4}, Conv: {row[3]}")

    # Top Keywords - Wellness Haven by Conversions
    print("\nWellness Haven - Top 10 Keywords by Conversions:")
    result = conn.execute(text("""
        SELECT
            keyword,
            SUM(conversions) as conversions,
            SUM(clicks) as clicks,
            SUM(impressions) as impressions
        FROM keyword_performance
        WHERE campaign_name LIKE '%Wellness Haven%'
        GROUP BY keyword
        ORDER BY conversions DESC
        LIMIT 10
    """))
    for i, row in enumerate(result, 1):
        print(f"  {i:>2}. {row[0][:50]:50s} | Conv: {row[1]:>4}, Clicks: {row[2]:>4}")

    # 6. Overall Summary
    print("\n" + "="*80)
    print("OVERALL DATABASE SUMMARY")
    print("="*80)
    result = conn.execute(text("""
        SELECT
            (SELECT COUNT(*) FROM ad_group_performance) as google_ads_rows,
            (SELECT COUNT(*) FROM call_level_data) as call_rows,
            (SELECT COUNT(*) FROM crm_enhancement) as crm_rows,
            (SELECT COUNT(*) FROM keyword_performance) as keyword_rows
    """))
    row = result.fetchone()
    print(f"Total Records in Database:")
    print(f"  - Ad Group Performance: {row[0]:,} rows")
    print(f"  - Call Level Data: {row[1]:,} rows")
    print(f"  - CRM Enhancement: {row[2]:,} rows")
    print(f"  - Keyword Performance: {row[3]:,} rows")
    print(f"  - TOTAL: {sum(row):,} rows")

    print("\n" + "="*80)
