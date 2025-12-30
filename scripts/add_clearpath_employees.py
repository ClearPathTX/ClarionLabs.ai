"""
Add ClearPath employee users to the database
"""
import sys
from pathlib import Path

# Add parent directory to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import User
from app.core.security import get_password_hash
from datetime import datetime

# Employee information
EMPLOYEES = [
    {
        "email": "kyle@clearpathtx.com",
        "full_name": "Kyle Ingram",
    },
    {
        "email": "horacio@clearpathtx.com",
        "full_name": "Horacio Monterion",
    },
    {
        "email": "michael@clearpathtx.com",
        "full_name": "Michael Melgarejo",
    },
    {
        "email": "benjamin@clearpathtx.com",
        "full_name": "Benjamin Castro",
    },
]

# Default password for new employees (they should change this after first login)
DEFAULT_PASSWORD = "ClearPath2024!"

def add_employees():
    """Add ClearPath employee users to the database"""
    db = AppSessionLocal()

    try:
        print("=" * 70)
        print("Adding ClearPath Employee Users")
        print("=" * 70)

        added_count = 0
        skipped_count = 0

        for employee in EMPLOYEES:
            email = employee["email"]
            full_name = employee["full_name"]

            # Check if user already exists
            existing = db.query(User).filter(User.email == email).first()

            if existing:
                print(f"⏭️  SKIPPED: {full_name} ({email}) - already exists")
                skipped_count += 1
                continue

            # Create new employee user
            new_user = User(
                email=email,
                hashed_password=get_password_hash(DEFAULT_PASSWORD),
                full_name=full_name,
                is_active=True,
                is_superuser=True,  # ClearPath employees are superusers
                role="clearpath_employee",  # ClearPath employees have clearpath_employee role
                created_at=datetime.utcnow()
            )

            db.add(new_user)
            db.commit()
            db.refresh(new_user)

            print(f"✅ ADDED: {full_name} ({email})")
            print(f"   User ID: {new_user.id}")
            print(f"   Superuser: {new_user.is_superuser}")
            print(f"   Default Password: {DEFAULT_PASSWORD}")
            print()

            added_count += 1

        print("=" * 70)
        print(f"Summary: {added_count} users added, {skipped_count} users skipped")
        print("=" * 70)

        if added_count > 0:
            print(f"\n⚠️  IMPORTANT: Default password is '{DEFAULT_PASSWORD}'")
            print("   Users should change their password after first login!")

    except Exception as e:
        print(f"\n❌ Error adding employees: {str(e)}")
        db.rollback()
        raise
    finally:
        db.close()

if __name__ == "__main__":
    add_employees()
