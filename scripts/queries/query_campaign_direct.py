"""
Query campaign performance for the last 30 days - Direct Database Access
"""
import os
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Database connection from .env
DATABASE_URL = "postgresql://postgres:$Shrugged552!@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Calculate date range
end_date = datetime.now()
start_date = end_date - timedelta(days=30)

print(f"\n{'='*100}")
print(f"CAMPAIGN PERFORMANCE - Last 30 Days ({start_date.date()} to {end_date.date()})")
print(f"{'='*100}\n")

# Query campaign performance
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
        CAST(AVG(campaign_budget_amount) AS NUMERIC(10,2)) as avg_budget,
        MAX(bidding_strategy_type) as bid_strategy,
        CAST(AVG(click_through_rate) * 100 AS NUMERIC(5,2)) as avg_ctr_pct,
        CAST(AVG(conversion_rate) * 100 AS NUMERIC(5,2)) as avg_conv_rate_pct
    FROM campaign_performance
    WHERE date >= :start_date AND date <= :end_date
    GROUP BY campaign_id, campaign_name, campaign_status, campaign_type
    ORDER BY total_cost DESC
""")

with SessionLocal() as session:
    result = session.execute(query, {"start_date": start_date, "end_date": end_date})
    rows = result.fetchall()

    if not rows:
        print("No campaign performance data found for the last 30 days.\n")
    else:
        print(f"Found {len(rows)} campaigns with activity in the last 30 days:\n")

        for row in rows:
            print(f"Campaign: {row.campaign_name}")
            print(f"  - Campaign ID: {row.campaign_id}")
            print(f"  - Status: {row.campaign_status}")
            print(f"  - Type: {row.campaign_type}")
            print(f"  - Days Active: {row.days_active}")
            print(f"  - Total Cost: ${row.total_cost:,.2f}")
            print(f"  - Budget (avg): ${row.avg_budget:,.2f}" if row.avg_budget else "  - Budget: N/A")
            print(f"  - Total Impressions: {row.total_impressions:,}")
            print(f"  - Total Clicks: {row.total_clicks:,}")
            print(f"  - CTR: {row.avg_ctr_pct}%" if row.avg_ctr_pct else "  - CTR: N/A")
            print(f"  - Total Conversions: {row.total_conversions}")
            print(f"  - Conversion Rate: {row.avg_conv_rate_pct}%" if row.avg_conv_rate_pct else "  - Conversion Rate: N/A")
            print(f"  - ROAS: {row.avg_roas}" if row.avg_roas else "  - ROAS: N/A")
            print(f"  - Bid Strategy: {row.bid_strategy}")
            print(f"  {'-'*90}\n")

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
