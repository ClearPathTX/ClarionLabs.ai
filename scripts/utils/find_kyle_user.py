#!/usr/bin/env python3
"""
Script to find Kyle's user information from the database
"""
import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Add the app directory to the path so we can import models
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.models.sqlalchemy_models import User

def main():
    # Get database connection string for app database
    APP_DB_SERVER = os.getenv("APP_DB_SERVER", "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com")
    APP_DB_USER = os.getenv("APP_DB_USER", "postgres")
    APP_DB_PASSWORD = os.getenv("APP_DB_PASSWORD")
    APP_DB_NAME = os.getenv("APP_DB_NAME", "clearpath_app_db")
    APP_DB_PORT = os.getenv("APP_DB_PORT", "5432")

    if not APP_DB_PASSWORD:
        print("❌ Error: APP_DB_PASSWORD not set in environment variables")
        return

    # Create database connection
    database_uri = f"postgresql://{APP_DB_USER}:{APP_DB_PASSWORD}@{APP_DB_SERVER}:{APP_DB_PORT}/{APP_DB_NAME}?sslmode=require"

    print("Connecting to database...")
    try:
        engine = create_engine(database_uri)
        Session = sessionmaker(bind=engine)
        session = Session()

        # Query for kyle@clearpathtx.com
        email = "kyle@clearpathtx.com"
        print(f"\nSearching for user: {email}")
        print("-" * 60)

        user = session.query(User).filter(User.email == email).first()

        if user:
            print("\n✅ User found!")
            print(f"\nUser ID: {user.id}")
            print(f"Email: {user.email}")
            print(f"Full Name: {user.full_name}")
            print(f"Is Active: {user.is_active}")
            print(f"Is Superuser: {user.is_superuser}")
            print(f"Created At: {user.created_at}")
            print(f"Last Login: {user.last_login}")
            print(f"\n⚠️  Password Hash (bcrypt): {user.hashed_password[:20]}...")
            print("\nNote: The password is hashed using bcrypt and cannot be retrieved.")
            print("If Kyle needs to log in and doesn't know the password, you should:")
            print("  1. Use a password reset function")
            print("  2. Or manually set a new password using the security.get_password_hash() function")
        else:
            print(f"\n❌ User not found with email: {email}")
            print("\nChecking if any users exist in the database...")
            user_count = session.query(User).count()
            print(f"Total users in database: {user_count}")

            if user_count > 0:
                print("\nExisting users:")
                all_users = session.query(User).all()
                for u in all_users:
                    print(f"  - {u.email} (ID: {u.id}, Active: {u.is_active})")

        session.close()

    except Exception as e:
        print(f"\n❌ Error connecting to database: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
