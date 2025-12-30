#!/usr/bin/env python3
"""
Create a test user for Database Explorer access
"""
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from sqlalchemy.orm import Session
from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import User
from app.core.security import get_password_hash

def create_test_user(
    email: str = "test@clearpath.com",
    password: str = "test123",
    full_name: str = "Test User"
):
    """Create a test user account"""
    db: Session = AppSessionLocal()

    try:
        # Check if user already exists
        existing_user = db.query(User).filter(User.email == email).first()

        if existing_user:
            print(f"✓ User already exists: {email}")
            print(f"\nLogin credentials:")
            print(f"  Email: {email}")
            print(f"  Password: {password}")
            return

        # Create new user
        hashed_password = get_password_hash(password)
        new_user = User(
            email=email,
            hashed_password=hashed_password,
            full_name=full_name,
            is_active=True,
            is_superuser=True
        )

        db.add(new_user)
        db.commit()
        db.refresh(new_user)

        print(f"✓ Successfully created test user!")
        print(f"\nLogin credentials:")
        print(f"  Email: {email}")
        print(f"  Password: {password}")
        print(f"\nYou can now login at: http://localhost:3001/login")

    except Exception as e:
        print(f"✗ Error creating user: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Create a test user for Database Explorer')
    parser.add_argument('--email', default='test@clearpath.com', help='User email')
    parser.add_argument('--password', default='test123', help='User password')
    parser.add_argument('--name', default='Test User', help='Full name')

    args = parser.parse_args()

    create_test_user(args.email, args.password, args.name)
