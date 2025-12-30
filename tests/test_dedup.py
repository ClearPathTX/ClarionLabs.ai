#!/usr/bin/env python3
"""Test script to verify deduplicated keyword performance query returns 40 conversions"""

import os
import sys
from datetime import datetime, date
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Load environment variables
load_dotenv()

# Database connection
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}"

# Create engine
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

def test_deduplicated_query():
    """Test the deduplicated keyword performance query"""
    db = SessionLocal()

    try:
        # November 2025 date range for Wellness Haven
        start_date = date(2025, 11, 1)
        end_date = date(2025, 11, 30)

        # Wellness Haven campaign IDs (from context)
        wellness_haven_campaign_ids = [23224330689]  # Wellness Haven campaign

        print("=" * 80)
        print("TESTING DEDUPLICATED KEYWORD PERFORMANCE QUERY")
        print(f"Date Range: {start_date} to {end_date}")
        print(f"Campaign IDs: {wellness_haven_campaign_ids}")
        print("=" * 80)
        print()

        # Test 1: Count raw rows (before deduplication)
        print("TEST 1: Raw keyword rows (before deduplication)")
        print("-" * 80)
        raw_query = """
        SELECT COUNT(*) as row_count,
               SUM(conversions) as total_conversions
        FROM keyword_performance
        WHERE date >= :start_date
        AND date <= :end_date
        AND campaign_id IN (23224330689)
        """

        raw_result = db.execute(text(raw_query), {
            "start_date": start_date,
            "end_date": end_date
        }).fetchone()

        print(f"Raw keyword rows: {raw_result.row_count}")
        print(f"Sum of raw conversions: {raw_result.total_conversions}")
        print()

        # Test 2: Deduplicated query
        print("TEST 2: Deduplicated keyword rows (DISTINCT ON keyword, date, ad_group)")
        print("-" * 80)
        dedup_query = """
        SELECT
            COUNT(*) as dedup_row_count,
            SUM(conversions) as total_conversions,
            SUM(clicks) as total_clicks,
            ROUND(SUM(cost_micros) / 1000000::numeric, 2) as total_cost
        FROM (
            SELECT DISTINCT ON (keyword_text, date, ad_group_name)
                keyword_text,
                date,
                ad_group_name,
                conversions,
                clicks,
                cost_micros
            FROM keyword_performance
            WHERE date >= :start_date
            AND date <= :end_date
            AND campaign_id IN (23224330689)
            ORDER BY keyword_text, date, ad_group_name, clicks DESC, conversions DESC
        ) deduped
        """

        dedup_result = db.execute(text(dedup_query), {
            "start_date": start_date,
            "end_date": end_date
        }).fetchone()

        print(f"Deduplicated rows: {dedup_result.dedup_row_count}")
        print(f"Total conversions (deduplicated): {dedup_result.total_conversions}")
        print(f"Total clicks: {dedup_result.total_clicks}")
        print(f"Total cost: ${dedup_result.total_cost}")
        print()

        # Test 3: Show top keywords by conversions
        print("TEST 3: Top keywords by conversions (deduplicated)")
        print("-" * 80)
        top_keywords_query = """
        SELECT
            keyword_text,
            SUM(conversions) as conversions,
            SUM(clicks) as clicks,
            COUNT(*) as day_count,
            ROUND(SUM(cost_micros) / 1000000::numeric, 2) as cost
        FROM (
            SELECT DISTINCT ON (keyword_text, date, ad_group_name)
                keyword_text,
                date,
                conversions,
                clicks,
                cost_micros
            FROM keyword_performance
            WHERE date >= :start_date
            AND date <= :end_date
            AND campaign_id IN (23224330689)
            ORDER BY keyword_text, date, ad_group_name, clicks DESC, conversions DESC
        ) deduped
        GROUP BY keyword_text
        ORDER BY conversions DESC
        LIMIT 10
        """

        top_keywords = db.execute(text(top_keywords_query), {
            "start_date": start_date,
            "end_date": end_date
        }).fetchall()

        total_conversions = 0
        for idx, kw in enumerate(top_keywords, 1):
            total_conversions += float(kw.conversions) if kw.conversions else 0
            print(f"{idx}. {kw.keyword_text}")
            print(f"   Conversions: {kw.conversions} | Clicks: {kw.clicks} | Days: {kw.day_count} | Cost: ${kw.cost}")

        print()
        print(f"Total conversions from top 10: {total_conversions}")
        print()

        # Test 4: Verify exact match with Google Ads CSV (40 conversions)
        print("TEST 4: VERIFICATION")
        print("-" * 80)
        if dedup_result.total_conversions == 40:
            print("✅ SUCCESS! Deduplicated query returns exactly 40 conversions")
            print("   This matches the Google Ads CSV export for November 2025")
        else:
            print(f"❌ MISMATCH: Expected 40 conversions, got {dedup_result.total_conversions}")
            print("   Need to investigate further")

        print()
        print("=" * 80)

    except Exception as e:
        print(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    test_deduplicated_query()
