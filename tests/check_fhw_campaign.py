#!/usr/bin/env python3
"""
Script to check for FHW campaign in the AWS database
"""
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Database connection
DATABASE_URI = "postgresql://postgres:$Shrugged552!@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres?sslmode=require"

def check_fhw_campaigns():
    """Check all tables for campaigns containing 'FHW'"""
    try:
        engine = create_engine(DATABASE_URI)
        Session = sessionmaker(bind=engine)
        session = Session()

        print("=" * 80)
        print("SEARCHING FOR 'FHW' CAMPAIGN IN DATABASE")
        print("=" * 80)

        # Check campaign_performance table
        print("\n1. Checking campaign_performance table...")
        result = session.execute(text("""
            SELECT DISTINCT campaign_id, campaign_name, campaign_status
            FROM campaign_performance
            WHERE UPPER(campaign_name) LIKE '%FHW%'
            ORDER BY campaign_name
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Found {len(rows)} campaign(s):")
            for row in rows:
                print(f"   - Campaign ID: {row[0]}")
                print(f"     Name: {row[1]}")
                print(f"     Status: {row[2]}")
                print()
        else:
            print("   No campaigns found with 'FHW' in name")

        # Check ad_group_performance table
        print("\n2. Checking ad_group_performance table...")
        result = session.execute(text("""
            SELECT DISTINCT campaign_id, campaign_name
            FROM ad_group_performance
            WHERE UPPER(campaign_name) LIKE '%FHW%'
            ORDER BY campaign_name
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Found {len(rows)} campaign(s):")
            for row in rows:
                print(f"   - Campaign ID: {row[0]}")
                print(f"     Name: {row[1]}")
                print()
        else:
            print("   No campaigns found with 'FHW' in name")

        # Check keyword_performance table
        print("\n3. Checking keyword_performance table...")
        result = session.execute(text("""
            SELECT DISTINCT campaign_id, campaign_name
            FROM keyword_performance
            WHERE UPPER(campaign_name) LIKE '%FHW%'
            ORDER BY campaign_name
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Found {len(rows)} campaign(s):")
            for row in rows:
                print(f"   - Campaign ID: {row[0]}")
                print(f"     Name: {row[1]}")
                print()
        else:
            print("   No campaigns found with 'FHW' in name")

        # Check crm_enhancement table
        print("\n4. Checking crm_enhancement table...")
        result = session.execute(text("""
            SELECT DISTINCT campaign_id, campaign_name
            FROM crm_enhancement
            WHERE UPPER(campaign_name) LIKE '%FHW%'
            ORDER BY campaign_name
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Found {len(rows)} campaign(s):")
            for row in rows:
                print(f"   - Campaign ID: {row[0]}")
                print(f"     Name: {row[1]}")
                print()
        else:
            print("   No campaigns found with 'FHW' in name")

        # Check call_level_data table
        print("\n5. Checking call_level_data table...")
        result = session.execute(text("""
            SELECT DISTINCT campaign_id, COUNT(*) as call_count
            FROM call_level_data
            WHERE campaign_id IN (
                SELECT DISTINCT campaign_id
                FROM campaign_performance
                WHERE UPPER(campaign_name) LIKE '%FHW%'
            )
            GROUP BY campaign_id
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Found calls for {len(rows)} FHW campaign(s):")
            for row in rows:
                print(f"   - Campaign ID {row[0]}: {row[1]} calls")
                print()
        else:
            print("   No call data found for FHW campaigns")

        # Get recent campaign activity for FHW
        print("\n6. Getting recent FHW campaign performance data...")
        result = session.execute(text("""
            SELECT
                campaign_id,
                campaign_name,
                DATE(date) as performance_date,
                impressions,
                clicks,
                conversions,
                cost_micros / 1000000.0 as cost_dollars,
                roas
            FROM campaign_performance
            WHERE UPPER(campaign_name) LIKE '%FHW%'
            ORDER BY date DESC
            LIMIT 10
        """))
        rows = result.fetchall()
        if rows:
            print(f"   Recent performance data (last 10 records):")
            for row in rows:
                print(f"   Date: {row[2]} | Campaign: {row[1]}")
                print(f"   Impressions: {row[3]:,} | Clicks: {row[4]:,} | Conversions: {row[5]:.2f}")
                print(f"   Cost: ${row[6]:,.2f} | ROAS: {row[7]:.2f if row[7] else 'N/A'}")
                print()
        else:
            print("   No recent performance data found")

        session.close()
        print("=" * 80)
        print("SEARCH COMPLETE")
        print("=" * 80)

    except Exception as e:
        print(f"Error connecting to database: {e}")
        sys.exit(1)

if __name__ == "__main__":
    check_fhw_campaigns()
