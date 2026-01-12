#!/usr/bin/env python3
"""
Run the dialer tracking columns migration.
This script reads the SQL migration file and executes it using SQLAlchemy.
"""
import os
from sqlalchemy import create_engine, text

# Get database connection from environment variables
db_url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"

print(f"📊 Connecting to database: {os.getenv('POSTGRES_SERVER')}/{os.getenv('POSTGRES_DB')}")

engine = create_engine(db_url)

# Read migration SQL file
migration_file = '/app/migrations/add_dialer_tracking_columns.sql'
print(f"📄 Reading migration from: {migration_file}")

with open(migration_file, 'r') as f:
    migration_sql = f.read()

# Execute migration
try:
    with engine.connect() as conn:
        # Split by semicolon and execute each statement
        statements = [s.strip() for s in migration_sql.split(';') if s.strip()]

        for i, statement in enumerate(statements, 1):
            print(f"🔧 Executing statement {i}/{len(statements)}...")
            conn.execute(text(statement))
            conn.commit()

        print("✅ Migration executed successfully!")
        print(f"   - Added {len(statements)} database changes")

except Exception as e:
    print(f"❌ Migration failed: {e}")
    raise

print("\n🎉 Database migration complete!")
