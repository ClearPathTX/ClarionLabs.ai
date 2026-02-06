#!/usr/bin/env python3
"""
Test database connections for both clarion_postgres and clearpath_app_db
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.core.config import settings

def test_connection(name, uri):
    """Test a database connection"""
    print(f"\n{'='*80}")
    print(f"Testing {name}")
    print(f"{'='*80}")

    try:
        # Create engine
        engine = create_engine(uri)

        # Test connection
        with engine.connect() as conn:
            # Test basic query
            result = conn.execute(text("SELECT version()"))
            version = result.scalar()
            print(f"✅ Connection successful!")
            print(f"PostgreSQL version: {version.split(',')[0]}")

            # Get database name
            result = conn.execute(text("SELECT current_database()"))
            db_name = result.scalar()
            print(f"Database: {db_name}")

            # List tables
            result = conn.execute(text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name
            """))
            tables = [row[0] for row in result.fetchall()]

            print(f"\nTables ({len(tables)}):")
            for table in tables:
                # Get row count
                try:
                    count_result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                    count = count_result.scalar()
                    print(f"  - {table:30s} ({count:,} rows)")
                except Exception as e:
                    print(f"  - {table:30s} (error getting count)")

            return True

    except Exception as e:
        print(f"❌ Connection failed!")
        print(f"Error: {e}")
        return False


def main():
    print("\n" + "="*80)
    print("ClearPath Database Connection Test")
    print("="*80)

    # Test marketing database
    marketing_success = test_connection(
        "Marketing Database (clarion_postgres)",
        settings.DATABASE_URI
    )

    # Test application database
    app_success = test_connection(
        "Application Database (clearpath_app_db)",
        settings.APP_DATABASE_URI
    )

    # Summary
    print(f"\n{'='*80}")
    print("Summary")
    print(f"{'='*80}")
    print(f"Marketing Database (clarion_postgres):  {'✅ PASS' if marketing_success else '❌ FAIL'}")
    print(f"Application Database (clearpath_app_db): {'✅ PASS' if app_success else '❌ FAIL'}")
    print(f"{'='*80}\n")

    if marketing_success and app_success:
        print("🎉 All database connections are working!")
        print("\nYou're ready to start the application:")
        print("  uvicorn app.main:app --reload --host 0.0.0.0 --port 8000")
        return 0
    else:
        print("⚠️  Some database connections failed. Please check:")
        print("  1. Database exists in AWS RDS")
        print("  2. .env file has correct connection details")
        print("  3. AWS security group allows your IP on port 5432")
        return 1


if __name__ == "__main__":
    sys.exit(main())
