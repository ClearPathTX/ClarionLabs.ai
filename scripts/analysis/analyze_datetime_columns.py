#!/usr/bin/env python3
"""
Analyze created_time and last_call_at columns in Clarion PostgreSQL database.
Shows data types, nulls, date ranges, and distributions.
"""

import os
import sys
from datetime import datetime, timedelta
from collections import Counter
import statistics

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def get_db_connection():
    """Connect to Clarion PostgreSQL database"""
    try:
        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_SERVER"),
            port=os.getenv("POSTGRES_PORT", "5432"),
            database=os.getenv("POSTGRES_DB"),
            user=os.getenv("POSTGRES_USER"),
            password=os.getenv("POSTGRES_PASSWORD")
        )
        return conn
    except psycopg2.Error as e:
        print(f"❌ Database connection failed: {e}")
        sys.exit(1)

def analyze_column(conn, table_name, column_name):
    """Analyze a specific column in a table"""
    print(f"\n{'='*70}")
    print(f"📊 Analyzing: {table_name}.{column_name}")
    print(f"{'='*70}")

    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        try:
            # Get basic statistics
            query = f"""
            SELECT
                COUNT(*) as total_rows,
                COUNT({column_name}) as non_null_count,
                COUNT(*) - COUNT({column_name}) as null_count,
                ROUND(100.0 * COUNT({column_name}) / NULLIF(COUNT(*), 0), 2) as non_null_percent,
                MIN({column_name}) as min_value,
                MAX({column_name}) as max_value,
                MAX({column_name}) - MIN({column_name}) as date_range
            FROM {table_name}
            """

            cur.execute(query)
            stats = cur.fetchone()

            print(f"\n📈 Basic Statistics:")
            print(f"  Total rows:        {stats['total_rows']:,}")
            print(f"  Non-null count:    {stats['non_null_count']:,}")
            print(f"  Null count:        {stats['null_count']:,}")
            print(f"  Non-null percent:  {stats['non_null_percent']}%")

            if stats['non_null_count'] > 0:
                print(f"  Earliest value:    {stats['min_value']}")
                print(f"  Latest value:      {stats['max_value']}")
                if stats['date_range']:
                    print(f"  Date range span:   {stats['date_range']}")

            # Get distribution by date
            if stats['non_null_count'] > 0:
                print(f"\n📅 Distribution by Date (last 10 dates):")
                query = f"""
                SELECT
                    DATE({column_name}) as date,
                    COUNT(*) as count
                FROM {table_name}
                WHERE {column_name} IS NOT NULL
                GROUP BY DATE({column_name})
                ORDER BY DATE({column_name}) DESC
                LIMIT 10
                """

                cur.execute(query)
                dates = cur.fetchall()
                for row in dates:
                    print(f"  {row['date']}: {row['count']:,} records")

                # Distribution by month
                print(f"\n📅 Distribution by Month (last 12 months):")
                query = f"""
                SELECT
                    DATE_TRUNC('month', {column_name})::DATE as month,
                    COUNT(*) as count
                FROM {table_name}
                WHERE {column_name} IS NOT NULL
                GROUP BY DATE_TRUNC('month', {column_name})
                ORDER BY DATE_TRUNC('month', {column_name}) DESC
                LIMIT 12
                """

                cur.execute(query)
                months = cur.fetchall()
                for row in months:
                    print(f"  {row['month']}: {row['count']:,} records")

                # Distribution by hour of day (if applicable)
                print(f"\n⏰ Distribution by Hour of Day:")
                query = f"""
                SELECT
                    EXTRACT(HOUR FROM {column_name})::INT as hour,
                    COUNT(*) as count
                FROM {table_name}
                WHERE {column_name} IS NOT NULL
                GROUP BY EXTRACT(HOUR FROM {column_name})
                ORDER BY hour
                """

                cur.execute(query)
                hours = cur.fetchall()
                hour_dict = {row['hour']: row['count'] for row in hours}
                for hour in range(24):
                    count = hour_dict.get(hour, 0)
                    bar = "█" * (count // max(1, max(hour_dict.values()) // 20))
                    print(f"  {hour:02d}:00 - {hour:02d}:59  {bar} {count:,}")

                # Recency analysis
                print(f"\n📍 Recency Analysis (days since last value):")
                query = f"""
                SELECT
                    MAX({column_name}) as latest_date,
                    EXTRACT(DAY FROM NOW() - MAX({column_name})) as days_ago
                FROM {table_name}
                WHERE {column_name} IS NOT NULL
                """

                cur.execute(query)
                recency = cur.fetchone()
                if recency['latest_date']:
                    print(f"  Latest value date: {recency['latest_date']}")
                    print(f"  Days since latest: {int(recency['days_ago'])} days ago")

                # Future dates check
                print(f"\n⚠️  Data Quality Checks:")
                query = f"""
                SELECT
                    COUNT(*) as future_dates
                FROM {table_name}
                WHERE {column_name} > NOW()
                """

                cur.execute(query)
                future = cur.fetchone()
                if future['future_dates'] > 0:
                    print(f"  ⚠️  Future dates found: {future['future_dates']:,}")
                else:
                    print(f"  ✅ No future dates found")

        except psycopg2.Error as e:
            print(f"  ❌ Error analyzing {column_name}: {e}")

def main():
    """Main analysis function"""
    print("\n" + "="*70)
    print("🔍 CLARION POSTGRES DATABASE - DATETIME COLUMN ANALYSIS")
    print("="*70)

    conn = get_db_connection()

    # First, find all tables with these columns
    print(f"\n{'='*70}")
    print("📋 Searching for tables with created_time and last_call_at...")
    print(f"{'='*70}")

    tables_to_analyze = []
    with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute("""
            SELECT DISTINCT table_name, column_name
            FROM information_schema.columns
            WHERE column_name IN ('created_time', 'last_call_at')
            ORDER BY table_name, column_name
        """)

        columns = cur.fetchall()
        if columns:
            print("\nFound in these tables:")
            for col in columns:
                print(f"  • {col['table_name']}.{col['column_name']}")
                tables_to_analyze.append((col['table_name'], col['column_name']))
        else:
            print("No tables found with these column names")
            conn.close()
            return

    # Analyze each column found
    for table_name, column_name in tables_to_analyze:
        analyze_column(conn, table_name, column_name)

    conn.close()
    print(f"\n{'='*70}")
    print("✅ Analysis Complete")
    print(f"{'='*70}\n")

if __name__ == "__main__":
    main()
