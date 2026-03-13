#!/usr/bin/env python3
"""
Database Connection Check Script
Verifies database connectivity and shows table information
"""
import sys
from sqlalchemy import create_engine, text, inspect
from app.core.config import settings

def check_database():
    """Check database connection and display information"""
    print("=" * 70)
    print("DATABASE CONNECTION CHECK")
    print("=" * 70)

    # Display connection info (without password)
    print(f"\nDatabase Server: {settings.POSTGRES_SERVER}")
    print(f"Database Name: {settings.POSTGRES_DB}")
    print(f"Database User: {settings.POSTGRES_USER}")
    print(f"Database Port: {settings.POSTGRES_PORT}")

    try:
        # Create database engine
        print("\n🔌 Connecting to database...")
        engine = create_engine(settings.DATABASE_URI)

        # Test connection
        with engine.connect() as conn:
            result = conn.execute(text("SELECT version()"))
            version = result.scalar()
            print(f"✅ Connection successful!")
            print(f"\nPostgreSQL Version:\n{version}\n")

            # Get all tables
            print("=" * 70)
            print("TABLES IN DATABASE")
            print("=" * 70)

            result = conn.execute(text("""
                SELECT
                    table_name,
                    pg_size_pretty(pg_total_relation_size(quote_ident(table_name)::regclass)) as size
                FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """))

            tables = result.fetchall()

            if not tables:
                print("⚠️  No tables found in database")
            else:
                print(f"\nFound {len(tables)} tables:\n")
                for table_name, size in tables:
                    print(f"  📊 {table_name:<30} (Size: {size})")

                # Get row counts for each table
                print("\n" + "=" * 70)
                print("TABLE ROW COUNTS")
                print("=" * 70 + "\n")

                for table_name, _ in tables:
                    try:
                        # Use fast approximate count from pg_class
                        count_result = conn.execute(text(f"""
                            SELECT reltuples::bigint as estimate
                            FROM pg_class
                            WHERE relname = '{table_name}'
                        """))
                        count = count_result.scalar()

                        if count is None or count < 0:
                            # Fall back to exact count for small tables
                            count_result = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
                            count = count_result.scalar()
                            count_type = "exact"
                        else:
                            count_type = "approx"

                        print(f"  {table_name:<30} {count:>10,} rows ({count_type})")
                    except Exception as e:
                        print(f"  {table_name:<30} Error: {str(e)}")

                # Show sample data from key tables
                print("\n" + "=" * 70)
                print("SAMPLE DATA PREVIEW")
                print("=" * 70)

                # Tables we're interested in
                key_tables = ['keyword_performance', 'call_level_data', 'crm_enhancement', 'ad_group_performance']

                for table_name in key_tables:
                    # Check if table exists
                    if any(t[0] == table_name for t in tables):
                        print(f"\n📋 {table_name.upper()}")
                        print("-" * 70)

                        try:
                            # Get column names
                            col_result = conn.execute(text(f"""
                                SELECT column_name, data_type
                                FROM information_schema.columns
                                WHERE table_name = '{table_name}'
                                ORDER BY ordinal_position
                                LIMIT 10
                            """))
                            columns = col_result.fetchall()

                            print(f"Columns ({len(columns)} shown):")
                            for col_name, col_type in columns:
                                print(f"  - {col_name} ({col_type})")

                            # Get sample row
                            sample_result = conn.execute(text(f"""
                                SELECT * FROM {table_name}
                                ORDER BY RANDOM()
                                LIMIT 1
                            """))
                            sample_row = sample_result.fetchone()

                            if sample_row:
                                print(f"\nSample row (first 5 values):")
                                for i, (col_name, _) in enumerate(columns[:5]):
                                    value = sample_row[i] if i < len(sample_row) else "N/A"
                                    # Truncate long values
                                    if isinstance(value, str) and len(value) > 50:
                                        value = value[:47] + "..."
                                    print(f"  {col_name}: {value}")
                            else:
                                print("\n  (No data in table)")

                        except Exception as e:
                            print(f"  Error fetching sample: {str(e)}")

        print("\n" + "=" * 70)
        print("✅ DATABASE CHECK COMPLETE")
        print("=" * 70 + "\n")

    except Exception as e:
        print(f"\n❌ Connection failed: {str(e)}\n")
        print("Possible issues:")
        print("  1. Check your .env file has correct credentials")
        print("  2. Verify network connectivity to AWS RDS")
        print("  3. Check security group settings allow your IP")
        print("  4. Ensure database server is running")
        sys.exit(1)

if __name__ == "__main__":
    check_database()
