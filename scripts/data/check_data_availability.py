#!/usr/bin/env python3
"""
Check available historical data for ML training
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from datetime import datetime
from sqlalchemy import create_engine, text
from app.core.config import settings
import pandas as pd

def check_data_availability():
    """Check how much historical data we have"""

    # Create database connection
    DATABASE_URL = (
        f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    )

    engine = create_engine(DATABASE_URL)

    print("="*80)
    print("CHECKING HISTORICAL DATA AVAILABILITY")
    print("="*80)

    # Check campaign performance data
    query = """
    SELECT
        MIN(date) as earliest_date,
        MAX(date) as latest_date,
        COUNT(DISTINCT date) as total_days,
        COUNT(DISTINCT campaign_id) as total_campaigns,
        COUNT(*) as total_records,
        SUM(CASE WHEN clicks > 0 THEN 1 ELSE 0 END) as records_with_clicks,
        SUM(CASE WHEN conversions > 0 THEN 1 ELSE 0 END) as records_with_conversions
    FROM campaign_performance
    WHERE date IS NOT NULL
    """

    result = pd.read_sql(query, engine)
    print("\n📊 Campaign Performance Data:")
    print("-"*40)
    for col in result.columns:
        val = result[col].iloc[0]
        if 'date' in col and val is not None:
            print(f"  {col:25s}: {val}")
        elif isinstance(val, (int, float)):
            print(f"  {col:25s}: {val:,.0f}")
        else:
            print(f"  {col:25s}: {val}")

    # Check keyword performance data
    query2 = """
    SELECT
        MIN(date) as earliest_date,
        MAX(date) as latest_date,
        COUNT(DISTINCT date) as total_days,
        COUNT(DISTINCT keyword) as unique_keywords,
        COUNT(*) as total_records,
        SUM(impressions) as total_impressions,
        SUM(clicks) as total_clicks
    FROM daily_keyword_perf
    WHERE date IS NOT NULL
    """

    result2 = pd.read_sql(query2, engine)
    print("\n🔑 Keyword Performance Data:")
    print("-"*40)
    for col in result2.columns:
        val = result2[col].iloc[0]
        if 'date' in col and val is not None:
            print(f"  {col:25s}: {val}")
        elif isinstance(val, (int, float)):
            print(f"  {col:25s}: {val:,.0f}")
        else:
            print(f"  {col:25s}: {val}")

    # Check daily calls data
    query3 = """
    SELECT
        MIN(date) as earliest_date,
        MAX(date) as latest_date,
        COUNT(DISTINCT date) as total_days,
        COUNT(DISTINCT campaign_id) as campaigns_with_calls,
        SUM(call_count) as total_calls,
        SUM(answered_count) as total_answered,
        AVG(avg_call_duration) as avg_duration_seconds
    FROM daily_calls
    WHERE date IS NOT NULL
    """

    result3 = pd.read_sql(query3, engine)
    print("\n📞 Call Data:")
    print("-"*40)
    for col in result3.columns:
        val = result3[col].iloc[0]
        if 'date' in col and val is not None:
            print(f"  {col:25s}: {val}")
        elif isinstance(val, (int, float)):
            if 'duration' in col:
                print(f"  {col:25s}: {val:.1f} seconds")
            else:
                print(f"  {col:25s}: {val:,.0f}")
        else:
            print(f"  {col:25s}: {val}")

    # Calculate date range
    if result['earliest_date'].iloc[0] and result['latest_date'].iloc[0]:
        earliest = pd.to_datetime(result['earliest_date'].iloc[0])
        latest = pd.to_datetime(result['latest_date'].iloc[0])
        days_of_data = (latest - earliest).days
        months_of_data = days_of_data / 30.44

        print("\n📅 Data Timeline:")
        print("-"*40)
        print(f"  Total days of data: {days_of_data:,.0f} days")
        print(f"  Total months of data: {months_of_data:.1f} months")
        print(f"  Data freshness: {(datetime.now() - latest).days} days old")

    print("\n" + "="*80)
    print("✅ Data check complete!")
    print("="*80)

    return result, result2, result3

if __name__ == "__main__":
    check_data_availability()