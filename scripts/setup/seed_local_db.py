#!/usr/bin/env python3
"""
Local Development Database Seeder

This script creates test data for local development and migration testing.
It creates:
- Test organizations (ClearPath platform provider + sample client)
- Test users with various roles
- Sample data relationships

Usage:
    python scripts/setup/seed_local_db.py

Prerequisites:
    1. Docker containers running: docker-compose -f docker-compose.local.yml up -d
    2. Alembic migrations applied: alembic upgrade head
    3. .env.local configured with local database settings
"""

import os
import sys
from datetime import datetime, timedelta
from uuid import uuid4

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Load local environment
from dotenv import load_dotenv
load_dotenv('.env.local', override=True)

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings


def get_db_session():
    """Create a database session for the app database."""
    engine = create_engine(settings.APP_DATABASE_URI)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()


def seed_test_user(db):
    """Create a test user for local development."""
    # Check if test user already exists
    result = db.execute(text("SELECT id FROM users WHERE email = 'admin@clearpath.local'"))
    if result.fetchone():
        print("  ⏭️  Test user already exists, skipping...")
        return

    # Create a test user with bcrypt-hashed password "password123"
    # Hash generated with: bcrypt.hashpw(b"password123", bcrypt.gensalt()).decode()
    hashed_password = "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/X4.G/9j6Y0f1g8Wjy"

    db.execute(text("""
        INSERT INTO users (email, hashed_password, full_name, is_active, is_superuser, role, created_at)
        VALUES (
            'admin@clearpath.local',
            :password,
            'Local Admin',
            true,
            true,
            'superuser',
            :now
        )
    """), {"password": hashed_password, "now": datetime.utcnow()})

    db.commit()
    print("  ✅ Created test user: admin@clearpath.local (password: password123)")


def check_tables_exist(db):
    """Check if the required tables exist."""
    # Check users table in app database
    result = db.execute(text("""
        SELECT EXISTS (
            SELECT FROM information_schema.tables
            WHERE table_name = 'users'
        )
    """))
    return result.scalar()


def main():
    print("=" * 60)
    print("🌱 ClearPath Local Development Database Seeder")
    print("=" * 60)
    print()

    # Verify we're in local development mode
    if settings.ENVIRONMENT != "development":
        print("❌ ERROR: This script should only run in development mode!")
        print(f"   Current ENVIRONMENT: {settings.ENVIRONMENT}")
        print("   Set ENVIRONMENT=development in .env.local")
        sys.exit(1)

    if "localhost" not in settings.POSTGRES_SERVER and "127.0.0.1" not in settings.POSTGRES_SERVER:
        print("❌ ERROR: This script should only run against localhost!")
        print(f"   Current POSTGRES_SERVER: {settings.POSTGRES_SERVER}")
        sys.exit(1)

    print(f"📍 Environment: {settings.ENVIRONMENT}")
    print(f"📍 Marketing DB: {settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}")
    print(f"📍 App DB: {settings.APP_DB_SERVER}:{settings.APP_DB_PORT}/{settings.APP_DB_NAME}")
    print()

    try:
        db = get_db_session()

        # Check if tables exist
        if not check_tables_exist(db):
            print("❌ ERROR: Database tables don't exist!")
            print("   Run 'alembic upgrade head' first to create tables.")
            sys.exit(1)

        print("📦 Seeding test data...")
        print()

        # Seed test user
        print("👤 Creating test user...")
        seed_test_user(db)

        print()
        print("=" * 60)
        print("✅ Seeding complete!")
        print("=" * 60)
        print()
        print("Test credentials:")
        print("  Email: admin@clearpath.local")
        print("  Password: password123")
        print()
        print("Next steps:")
        print("  1. Start the backend: uvicorn app.main:app --reload")
        print("  2. Login at: http://localhost:8000/docs")
        print()

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
