#!/usr/bin/env python3
"""
Quick script to check the latest dates in AWS RDS database tables
"""
import psycopg2
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

# Database connection parameters
DB_CONFIG = {
    "host": os.getenv("POSTGRES_SERVER", "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com"),
    "database": os.getenv("POSTGRES_DB", "clarion_postgres"),
    "user": os.getenv("POSTGRES_USER", "postgres"),
    "password": os.getenv("POSTGRES_PASSWORD"),
    "port": int(os.getenv("POSTGRES_PORT", "5432"))
}

def check_latest_dates():
    """Check latest dates across all tables with date columns"""

    try:
        # Connect to the database
        print(f"🔌 Connecting to AWS RDS PostgreSQL...")
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        print(f"✅ Connected successfully!\n")

        # Define tables and their date columns
        table_checks = [
            ("keyword_performance", "date", "Keyword Performance Data"),
            ("call_level_data", "call_datetime", "Call Level Data"),
            ("crm_enhancement", "lead_created_at", "CRM Enhancement (Leads)"),
            ("ad_group_performance", "date", "Ad Group Performance"),
            ("campaign_performance", "date", "Campaign Performance"),
            ("users", "created_at", "Users"),
            ("conversations", "created_at", "Conversations"),
            ("messages", "created_at", "Messages"),
            ("notifications", "created_at", "Notifications"),
        ]

        print("=" * 80)
        print("📅 LATEST DATA DATES IN AWS DATABASE")
        print("=" * 80)

        results = []

        for table_name, date_column, description in table_checks:
            try:
                # Get row count
                cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
                row_count = cursor.fetchone()[0]

                if row_count == 0:
                    results.append({
                        "table": table_name,
                        "description": description,
                        "count": 0,
                        "latest_date": "No data",
                        "oldest_date": "No data"
                    })
                    continue

                # Get latest date
                cursor.execute(f"SELECT MAX({date_column}) FROM {table_name}")
                latest_date = cursor.fetchone()[0]

                # Get oldest date
                cursor.execute(f"SELECT MIN({date_column}) FROM {table_name}")
                oldest_date = cursor.fetchone()[0]

                results.append({
                    "table": table_name,
                    "description": description,
                    "count": row_count,
                    "latest_date": latest_date,
                    "oldest_date": oldest_date
                })

            except Exception as e:
                results.append({
                    "table": table_name,
                    "description": description,
                    "count": "Error",
                    "latest_date": f"Error: {str(e)}",
                    "oldest_date": "N/A"
                })

        # Print results
        for result in results:
            print(f"\n📊 {result['description']}")
            print(f"   Table: {result['table']}")
            print(f"   Total Rows: {result['count']:,}" if isinstance(result['count'], int) else f"   Total Rows: {result['count']}")

            if result['count'] != 0 and result['count'] != "Error":
                print(f"   📍 Latest Date: {result['latest_date']}")
                print(f"   📍 Oldest Date: {result['oldest_date']}")
            else:
                print(f"   Status: {result['latest_date']}")

        print("\n" + "=" * 80)

        # Get most recent data overall
        latest_overall = None
        latest_table = None
        for result in results:
            if isinstance(result['latest_date'], datetime):
                if latest_overall is None or result['latest_date'] > latest_overall:
                    latest_overall = result['latest_date']
                    latest_table = result['description']

        if latest_overall:
            print(f"\n🎯 MOST RECENT DATA: {latest_overall}")
            print(f"   Found in: {latest_table}")
            print(f"   Database last updated: {latest_overall.strftime('%B %d, %Y at %I:%M %p')}")

        print("\n" + "=" * 80)

        cursor.close()
        conn.close()
        print("\n✅ Database connection closed.")

    except Exception as e:
        print(f"❌ Error connecting to database: {e}")
        return

if __name__ == "__main__":
    check_latest_dates()
