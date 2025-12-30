#!/usr/bin/env python3
"""
Create clearpath_app_db database and run migrations
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.core.config import settings

def main():
    print("=" * 80)
    print("Creating clearpath_app_db Database")
    print("=" * 80)

    # Connect to postgres database (not clarion_postgres)
    base_uri = f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/postgres?sslmode=require"

    print(f"\nStep 1: Connecting to PostgreSQL server...")
    print(f"Server: {settings.POSTGRES_SERVER}")

    try:
        # Create engine with isolation level for database creation
        engine = create_engine(base_uri, isolation_level="AUTOCOMMIT")

        with engine.connect() as conn:
            # Check if database already exists
            result = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = 'clearpath_app_db'"))
            exists = result.fetchone()

            if exists:
                print("\n✅ Database 'clearpath_app_db' already exists!")
            else:
                print("\nStep 2: Creating database 'clearpath_app_db'...")
                conn.execute(text("CREATE DATABASE clearpath_app_db"))
                print("✅ Database created successfully!")

            # Verify it was created
            result = conn.execute(text("SELECT datname FROM pg_database WHERE datname IN ('clarion_postgres', 'clearpath_app_db') ORDER BY datname"))
            databases = result.fetchall()

            print("\nDatabases on this server:")
            for db in databases:
                print(f"  - {db[0]}")

        print("\n" + "=" * 80)
        print("✅ Step 1 Complete: Database created!")
        print("=" * 80)
        print("\nNext step: Run the migration script to create tables")
        print("Command: python scripts/run_migrations.py")

        return 0

    except Exception as e:
        print(f"\n❌ Error: {e}")
        print("\nTroubleshooting:")
        print("1. Check that your .env file has the correct POSTGRES_PASSWORD")
        print("2. Verify AWS security group allows your IP on port 5432")
        print("3. Confirm the password in .env matches your RDS password")
        return 1

if __name__ == "__main__":
    sys.exit(main())
