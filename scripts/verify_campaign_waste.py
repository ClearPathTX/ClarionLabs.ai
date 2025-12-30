#!/usr/bin/env python3
"""
Verify Campaign Waste Analysis
Checks specific campaigns for wasted spend and performance metrics
"""
import os
import sys
from datetime import datetime
import pandas as pd
from sqlalchemy import create_engine, text

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.core.config import settings

def verify_campaign_data():
    """Verify the specific campaigns mentioned by the user"""

    engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)

    print("\n" + "="*100)
    print("CAMPAIGN WASTE VERIFICATION - DRUG & ALCOHOL REHAB ANALYSIS")
    print("="*100 + "\n")

    # Campaign names to search for
    campaign_searches = [
        "drug and alcohol rehab centers",
        "program for addicts",
        "rehab nearby"
    ]

    # First, let's find all campaigns that match these names
    print("🔍 Searching for campaigns...\n")

    campaign_query = """
    SELECT DISTINCT
        campaign_name,
        campaign_id,
        MIN(date) as earliest_date,
        MAX(date) as latest_date,
        COUNT(DISTINCT date) as days_active
    FROM campaign_performance
    WHERE LOWER(campaign_name) LIKE :search
    GROUP BY campaign_name, campaign_id
    ORDER BY campaign_name
    """

    all_campaigns = []
    for search_term in campaign_searches:
        df = pd.read_sql(
            text(campaign_query),
            engine,
            params={'search': f'%{search_term}%'}
        )
        if not df.empty:
            print(f"Found campaigns matching '{search_term}':")
            print(df.to_string(index=False))
            print()
            all_campaigns.extend(df['campaign_id'].tolist())

    if not all_campaigns:
        print("❌ No campaigns found matching the search terms!")
        print("\nLet me search for similar campaigns in the database...")

        # Search for any rehab-related campaigns
        similar_query = """
        SELECT DISTINCT campaign_name, campaign_id
        FROM campaign_performance
        WHERE LOWER(campaign_name) LIKE '%rehab%'
           OR LOWER(campaign_name) LIKE '%addict%'
           OR LOWER(campaign_name) LIKE '%alcohol%'
           OR LOWER(campaign_name) LIKE '%drug%'
        ORDER BY campaign_name
        LIMIT 20
        """
        df_similar = pd.read_sql(similar_query, engine)
        if not df_similar.empty:
            print("Similar campaigns found:")
            print(df_similar.to_string(index=False))
        return

    print("\n" + "="*100)
    print("DETAILED CAMPAIGN ANALYSIS")
    print("="*100 + "\n")

    # For each campaign, get detailed metrics
    for campaign_id in all_campaigns:
        detailed_query = """
        SELECT
            c.campaign_name,
            c.campaign_id,
            MIN(c.date) as period_start,
            MAX(c.date) as period_end,
            COUNT(DISTINCT c.date) as days_active,
            SUM(c.cost) as total_cost,
            AVG(c.cost) as avg_daily_cost,
            SUM(c.clicks) as total_clicks,
            SUM(c.impressions) as total_impressions,
            AVG(c.average_cpc) as avg_cpc,
            AVG(c.ctr) as avg_ctr,
            AVG(c.quality_score) as avg_quality_score,
            SUM(c.conversions) as total_conversions,
            CASE
                WHEN SUM(c.conversions) > 0 THEN SUM(c.cost) / SUM(c.conversions)
                ELSE NULL
            END as cost_per_conversion
        FROM campaign_performance c
        WHERE c.campaign_id = :campaign_id
        GROUP BY c.campaign_name, c.campaign_id
        """

        df = pd.read_sql(text(detailed_query), engine, params={'campaign_id': campaign_id})

        if not df.empty:
            row = df.iloc[0]

            print(f"📊 Campaign: {row['campaign_name']}")
            print(f"   Campaign ID: {row['campaign_id']}")
            print("-" * 100)

            # Period
            period_start = pd.to_datetime(row['period_start'])
            period_end = pd.to_datetime(row['period_end'])
            days_active = row['days_active']
            months_active = days_active / 30.0

            print(f"Period: {period_start.strftime('%b %d, %Y')} - {period_end.strftime('%b %d, %Y')}")
            print(f"Days Active: {days_active} days ({months_active:.1f} months)")
            print()

            # Cost Analysis
            total_cost = row['total_cost'] or 0
            avg_daily_cost = row['avg_daily_cost'] or 0

            print(f"💰 COST ANALYSIS:")
            print(f"   Total Spend: ${total_cost:,.2f}")
            print(f"   Avg Daily Spend: ${avg_daily_cost:,.2f}")
            print(f"   Estimated Monthly Burn: ${avg_daily_cost * 30:,.2f}")
            print()

            # Performance Metrics
            print(f"📈 PERFORMANCE:")
            print(f"   Clicks: {row['total_clicks'] or 0:,}")
            print(f"   Impressions: {row['total_impressions'] or 0:,}")
            print(f"   Avg CPC: ${row['avg_cpc'] or 0:.2f}")
            print(f"   Avg CTR: {(row['avg_ctr'] or 0):.2%}")
            print(f"   Quality Score: {row['avg_quality_score'] or 0:.1f}")
            print()

            # Conversion Analysis
            conversions = row['total_conversions'] or 0
            cost_per_conv = row['cost_per_conversion']

            print(f"📞 CONVERSIONS (CALLS):")
            print(f"   Total Conversions: {conversions}")
            if cost_per_conv:
                print(f"   Cost Per Conversion: ${cost_per_conv:,.2f}")
            else:
                print(f"   Cost Per Conversion: N/A (no conversions)")
            print()

            # Now check call tracking data
            call_query = """
            SELECT COUNT(*) as call_count
            FROM call_level_data
            WHERE campaign_id = :campaign_id
            """
            call_df = pd.read_sql(text(call_query), engine, params={'campaign_id': campaign_id})
            actual_calls = call_df.iloc[0]['call_count']

            print(f"📞 CALL TRACKING DATA:")
            print(f"   Tracked Calls: {actual_calls}")
            print()

            # Assessment
            print("🚨 ASSESSMENT:")
            if total_cost > 10000 and conversions == 0:
                print(f"   ⚠️  CRITICAL: ${total_cost:,.2f} spent with ZERO conversions!")
            elif total_cost > 5000 and conversions <= 1:
                print(f"   ⚠️  WARNING: ${total_cost:,.2f} spent for only {conversions} conversion(s)")
                if cost_per_conv:
                    print(f"   ⚠️  Cost per conversion: ${cost_per_conv:,.2f}")

            quality_score = row['avg_quality_score'] or 0
            if quality_score < 3:
                print(f"   ⚠️  POOR QUALITY SCORE: {quality_score:.1f} (Google is penalizing this campaign)")

            if avg_daily_cost > 500:
                print(f"   ⚠️  HIGH DAILY BURN: ${avg_daily_cost:,.2f}/day")

            print("\n" + "="*100 + "\n")

    # Summary across all campaigns
    print("📊 OVERALL SUMMARY")
    print("="*100)

    summary_query = """
    SELECT
        SUM(c.cost) as total_wasted,
        SUM(c.conversions) as total_conversions,
        AVG(c.quality_score) as avg_quality_score,
        MIN(c.date) as earliest_date,
        MAX(c.date) as latest_date
    FROM campaign_performance c
    WHERE c.campaign_id = ANY(:campaign_ids)
    """

    summary_df = pd.read_sql(
        text(summary_query),
        engine,
        params={'campaign_ids': all_campaigns}
    )

    if not summary_df.empty:
        row = summary_df.iloc[0]
        total_wasted = row['total_wasted'] or 0
        total_convs = row['total_conversions'] or 0
        avg_qs = row['avg_quality_score'] or 0

        print(f"\n💸 Total Wasted Across All Campaigns: ${total_wasted:,.2f}")
        print(f"📞 Total Conversions: {total_convs}")
        print(f"⭐ Average Quality Score: {avg_qs:.1f}")

        if total_convs > 0:
            print(f"💵 Cost Per Conversion: ${total_wasted/total_convs:,.2f}")
        else:
            print(f"💵 Cost Per Conversion: INFINITE (no conversions!)")

    print("\n" + "="*100 + "\n")

if __name__ == "__main__":
    try:
        verify_campaign_data()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
