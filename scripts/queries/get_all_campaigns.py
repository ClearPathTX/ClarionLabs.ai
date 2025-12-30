"""
Query all campaigns from the database using .env configuration
"""
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent.parent.parent / '.env'
load_dotenv(env_path)

# Build database URL from .env
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}"

print(f"Connecting to database: {POSTGRES_DB} at {POSTGRES_SERVER}")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# No date filter - get all campaigns all time
print(f"\n{'='*100}")
print(f"ALL CAMPAIGNS - ALL TIME")
print(f"{'='*100}\n")

# Query all unique campaigns
query = text("""
    SELECT
        campaign_id,
        campaign_name,
        campaign_status,
        campaign_type,
        COUNT(DISTINCT DATE(date)) as days_active,
        SUM(impressions) as total_impressions,
        SUM(clicks) as total_clicks,
        CAST(SUM(cost_micros) / 1000000.0 AS NUMERIC(10,2)) as total_cost,
        CAST(SUM(conversions) AS NUMERIC(10,2)) as total_conversions,
        CAST(AVG(roas) AS NUMERIC(10,2)) as avg_roas,
        CAST(AVG(campaign_budget_amount) / 1000000.0 AS NUMERIC(10,2)) as avg_budget,
        MAX(bidding_strategy_type) as bid_strategy,
        CAST(AVG(click_through_rate) * 100 AS NUMERIC(5,2)) as avg_ctr_pct,
        CAST(AVG(conversion_rate) * 100 AS NUMERIC(5,2)) as avg_conv_rate_pct,
        MIN(date) as first_seen,
        MAX(date) as last_seen
    FROM campaign_performance
    GROUP BY campaign_id, campaign_name, campaign_status, campaign_type
    ORDER BY total_cost DESC
""")

try:
    with SessionLocal() as session:
        result = session.execute(query)
        rows = result.fetchall()

        if not rows:
            print("No campaign performance data found.\n")
        else:
            print(f"Found {len(rows)} campaigns with activity (all time):\n")

            for i, row in enumerate(rows, 1):
                print(f"{i}. Campaign: {row.campaign_name}")
                print(f"   - Campaign ID: {row.campaign_id}")
                print(f"   - Status: {row.campaign_status}")
                print(f"   - Type: {row.campaign_type}")
                print(f"   - Active: {row.first_seen.date()} to {row.last_seen.date()} ({row.days_active} days)")
                print(f"   - Total Cost: ${row.total_cost:,.2f}")
                print(f"   - Budget (avg): ${row.avg_budget:,.2f}" if row.avg_budget else "   - Budget: N/A")
                print(f"   - Total Impressions: {row.total_impressions:,}")
                print(f"   - Total Clicks: {row.total_clicks:,}")
                print(f"   - CTR: {row.avg_ctr_pct}%" if row.avg_ctr_pct else "   - CTR: N/A")
                print(f"   - Total Conversions: {row.total_conversions}")
                print(f"   - Conversion Rate: {row.avg_conv_rate_pct}%" if row.avg_conv_rate_pct else "   - Conversion Rate: N/A")
                print(f"   - ROAS: {row.avg_roas}" if row.avg_roas else "   - ROAS: N/A")
                print(f"   - Bid Strategy: {row.bid_strategy}")
                print(f"   {'-'*90}\n")

            # Summary stats
            print(f"\n{'='*100}")
            print("SUMMARY STATISTICS")
            print(f"{'='*100}\n")

            total_cost = sum(row.total_cost for row in rows)
            total_impressions = sum(row.total_impressions for row in rows)
            total_clicks = sum(row.total_clicks for row in rows)
            total_conversions = sum(row.total_conversions for row in rows)

            print(f"Total Campaigns: {len(rows)}")
            print(f"Total Spend: ${total_cost:,.2f}")
            print(f"Total Impressions: {total_impressions:,}")
            print(f"Total Clicks: {total_clicks:,}")
            print(f"Total Conversions: {total_conversions:,.2f}")
            print(f"Overall CTR: {(total_clicks/total_impressions*100):.2f}%" if total_impressions > 0 else "Overall CTR: N/A")
            print(f"Overall Conversion Rate: {(total_conversions/total_clicks*100):.2f}%" if total_clicks > 0 else "Overall Conversion Rate: N/A")
            print(f"Average Cost per Conversion: ${(total_cost/total_conversions):.2f}" if total_conversions > 0 else "Average Cost per Conversion: N/A")
            print()

            # Also get campaign count by status
            print(f"\nCampaigns by Status:")
            status_counts = {}
            for row in rows:
                status_counts[row.campaign_status] = status_counts.get(row.campaign_status, 0) + 1

            for status, count in sorted(status_counts.items()):
                print(f"  - {status}: {count}")

            print()

except Exception as e:
    print(f"Error querying database: {e}")
    sys.exit(1)
