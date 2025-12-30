#!/usr/bin/env python3
"""
Test script to verify AWS RDS Postgres database connectivity
"""
import sys
from sqlalchemy import create_engine, text
from app.core.config import settings

def test_connection():
    """Test the database connection"""
    print("=" * 60)
    print("AWS RDS Postgres Connection Test")
    print("=" * 60)

    # Display connection details (masking password)
    print(f"\nConnection Details:")
    print(f"  Server: {settings.POSTGRES_SERVER}")
    print(f"  Port: {settings.POSTGRES_PORT}")
    print(f"  Database: {settings.POSTGRES_DB}")
    print(f"  User: {settings.POSTGRES_USER}")
    print(f"  Password: {'*' * len(settings.POSTGRES_PASSWORD)}")

    try:
        print(f"\nAttempting to connect to database...")
        engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)

        # Test connection
        with engine.connect() as connection:
            # Get database version
            result = connection.execute(text("SELECT version();"))
            version = result.scalar()

            # Get current database
            result = connection.execute(text("SELECT current_database();"))
            current_db = result.scalar()

            # Get table count
            result = connection.execute(text("""
                SELECT count(*)
                FROM information_schema.tables
                WHERE table_schema = 'public';
            """))
            table_count = result.scalar()

            # List some tables
            result = connection.execute(text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name
                LIMIT 10;
            """))
            tables = [row[0] for row in result]

            print(f"\n✓ Connection successful!")
            print(f"\nDatabase Information:")
            print(f"  Database: {current_db}")
            print(f"  Total tables: {table_count}")
            print(f"\nFirst 10 tables:")
            for i, table in enumerate(tables, 1):
                print(f"  {i}. {table}")

            print(f"\nPostgreSQL Version:")
            print(f"  {version}")

            print("\n" + "=" * 60)
            print("Connection test PASSED")
            print("=" * 60)

            return True

    except Exception as e:
        print(f"\n✗ Connection failed!")
        print(f"\nError: {str(e)}")
        print("\nTroubleshooting:")
        print("  1. Check your .env file has correct credentials")
        print("  2. Verify network connectivity to AWS")
        print("  3. Ensure security group allows your IP")
        print("  4. Confirm database credentials are correct")

        print("\n" + "=" * 60)
        print("Connection test FAILED")
        print("=" * 60)

        return False

if __name__ == "__main__":
    success = test_connection()
    sys.exit(0 if success else 1)
