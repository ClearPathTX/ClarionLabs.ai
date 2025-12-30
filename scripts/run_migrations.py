#!/usr/bin/env python3
"""
Run migrations to create tables in clearpath_app_db
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from app.core.config import settings

def main():
    print("=" * 80)
    print("Running Migrations for clearpath_app_db")
    print("=" * 80)

    # Read the migration SQL file
    migration_file = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'migrations',
        'create_clearpath_app_db.sql'
    )

    print(f"\nStep 1: Reading migration file...")
    print(f"File: {migration_file}")

    try:
        with open(migration_file, 'r') as f:
            migration_sql = f.read()
        print("✅ Migration file loaded")
    except FileNotFoundError:
        print(f"❌ Migration file not found: {migration_file}")
        return 1

    # Connect to clearpath_app_db
    print(f"\nStep 2: Connecting to clearpath_app_db...")
    print(f"Server: {settings.APP_DB_SERVER}")
    print(f"Database: {settings.APP_DB_NAME}")

    try:
        engine = create_engine(settings.APP_DATABASE_URI)

        with engine.connect() as conn:
            print("\n✅ Connected successfully!")

            # Execute the migration
            print(f"\nStep 3: Creating tables...")
            conn.execute(text(migration_sql))
            conn.commit()

            print("\n✅ Migration completed successfully!")

            # Verify tables were created
            print(f"\nStep 4: Verifying tables...")
            result = conn.execute(text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name
            """))

            tables = [row[0] for row in result.fetchall()]

            if len(tables) >= 6:
                print(f"✅ Found {len(tables)} tables:")
                for table in tables:
                    # Get row count
                    count_result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                    count = count_result.scalar()
                    print(f"  - {table:30s} ({count:,} rows)")

                # Check for sample users
                result = conn.execute(text("""
                    SELECT id, email, role, is_superuser
                    FROM users
                    ORDER BY id
                """))

                users = result.fetchall()
                if users:
                    print(f"\n✅ Sample users created:")
                    for user in users:
                        print(f"  - {user[1]:30s} (role: {user[2]}, superuser: {user[3]})")
                    print(f"\n  Default password: changeme123")

            else:
                print(f"⚠️  Expected at least 6 tables, but found {len(tables)}")

        print("\n" + "=" * 80)
        print("✅ All Steps Complete!")
        print("=" * 80)
        print("\nNext step: Test the database connections")
        print("Command: python scripts/test_db_connection.py")

        return 0

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())
