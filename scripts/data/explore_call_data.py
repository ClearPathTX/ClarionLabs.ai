#!/usr/bin/env python3
"""
Explore call tracking data in clarion_postgres database
"""
import os
import sys
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime
import json

# Load environment variables
load_dotenv()

# Database connection parameters
DB_CONFIG = {
    'host': os.getenv('POSTGRES_SERVER'),
    'port': os.getenv('POSTGRES_PORT', '5432'),
    'database': os.getenv('POSTGRES_DB'),
    'user': os.getenv('POSTGRES_USER'),
    'password': os.getenv('POSTGRES_PASSWORD')
}

def execute_query(query, params=None):
    """Execute a query and return results"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(query, params)

        # Check if query returns results
        if cur.description:
            results = cur.fetchall()
            return results
        else:
            conn.commit()
            return []
    except Exception as e:
        print(f"Error: {e}")
        return None
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

def main():
    print("=" * 80)
    print("CLARION POSTGRES DATABASE - CALL TRACKING DATA EXPLORATION")
    print("=" * 80)
    print()

    # 1. List all tables
    print("📋 ALL TABLES IN DATABASE:")
    print("-" * 80)
    tables_query = """
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = 'public'
    ORDER BY table_name;
    """
    tables = execute_query(tables_query)
    if tables:
        for table in tables:
            print(f"  • {table['table_name']}")
    print()

    # 2. Find call-related tables
    print("📞 CALL-RELATED TABLES:")
    print("-" * 80)
    call_tables_query = """
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = 'public'
    AND (table_name LIKE '%call%' OR table_name LIKE '%phone%' OR table_name LIKE '%conversion%')
    ORDER BY table_name;
    """
    call_tables = execute_query(call_tables_query)
    if call_tables:
        for table in call_tables:
            print(f"  • {table['table_name']}")
    else:
        print("  No tables found with 'call', 'phone', or 'conversion' in name")
    print()

    # 3. Explore each call-related table
    if call_tables:
        for table_info in call_tables:
            table_name = table_info['table_name']
            print(f"\n{'=' * 80}")
            print(f"TABLE: {table_name}")
            print(f"{'=' * 80}")

            # Get column information
            columns_query = """
            SELECT
                column_name,
                data_type,
                character_maximum_length,
                is_nullable,
                column_default
            FROM information_schema.columns
            WHERE table_schema = 'public'
            AND table_name = %s
            ORDER BY ordinal_position;
            """
            columns = execute_query(columns_query, (table_name,))

            if columns:
                print(f"\n📊 SCHEMA ({len(columns)} columns):")
                print("-" * 80)
                for col in columns:
                    max_len = f"({col['character_maximum_length']})" if col['character_maximum_length'] else ""
                    nullable = "NULL" if col['is_nullable'] == 'YES' else "NOT NULL"
                    default = f" DEFAULT {col['column_default']}" if col['column_default'] else ""
                    print(f"  • {col['column_name']:30} {col['data_type']}{max_len:15} {nullable}{default}")

            # Get row count
            count_query = f"SELECT COUNT(*) as count FROM {table_name};"
            count_result = execute_query(count_query)
            row_count = count_result[0]['count'] if count_result else 0
            print(f"\n📈 TOTAL ROWS: {row_count:,}")

            if row_count > 0:
                # Get date range if there's a date/timestamp column
                date_columns = [col['column_name'] for col in columns
                               if col['data_type'] in ('timestamp without time zone', 'timestamp with time zone', 'date')
                               or 'date' in col['column_name'].lower() or 'time' in col['column_name'].lower()]

                if date_columns:
                    date_col = date_columns[0]  # Use first date column found
                    date_range_query = f"""
                    SELECT
                        MIN({date_col}) as earliest,
                        MAX({date_col}) as latest
                    FROM {table_name}
                    WHERE {date_col} IS NOT NULL;
                    """
                    date_range = execute_query(date_range_query)
                    if date_range and date_range[0]['earliest']:
                        print(f"\n📅 DATE RANGE ({date_col}):")
                        print(f"  • Earliest: {date_range[0]['earliest']}")
                        print(f"  • Latest:   {date_range[0]['latest']}")

                # Show sample rows
                print(f"\n📝 SAMPLE DATA (first 3 rows):")
                print("-" * 80)
                sample_query = f"SELECT * FROM {table_name} LIMIT 3;"
                samples = execute_query(sample_query)

                if samples:
                    for i, row in enumerate(samples, 1):
                        print(f"\n  Row {i}:")
                        for key, value in row.items():
                            # Format value for display
                            if isinstance(value, datetime):
                                value_str = value.strftime('%Y-%m-%d %H:%M:%S')
                            elif value is None:
                                value_str = "NULL"
                            elif isinstance(value, (dict, list)):
                                value_str = json.dumps(value, indent=2)
                            else:
                                value_str = str(value)

                            # Truncate long values
                            if len(value_str) > 100:
                                value_str = value_str[:97] + "..."

                            print(f"    {key:25} = {value_str}")

                # Show latest rows
                if date_columns:
                    date_col = date_columns[0]
                    print(f"\n🆕 LATEST DATA (3 most recent by {date_col}):")
                    print("-" * 80)
                    latest_query = f"SELECT * FROM {table_name} ORDER BY {date_col} DESC LIMIT 3;"
                    latest = execute_query(latest_query)

                    if latest:
                        for i, row in enumerate(latest, 1):
                            print(f"\n  Row {i}:")
                            for key, value in row.items():
                                # Format value for display
                                if isinstance(value, datetime):
                                    value_str = value.strftime('%Y-%m-%d %H:%M:%S')
                                elif value is None:
                                    value_str = "NULL"
                                elif isinstance(value, (dict, list)):
                                    value_str = json.dumps(value, indent=2)
                                else:
                                    value_str = str(value)

                                # Truncate long values
                                if len(value_str) > 100:
                                    value_str = value_str[:97] + "..."

                                print(f"    {key:25} = {value_str}")

            print()

    print("\n" + "=" * 80)
    print("EXPLORATION COMPLETE")
    print("=" * 80)

if __name__ == "__main__":
    main()
