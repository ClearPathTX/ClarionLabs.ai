"""
Show information about a user by email
"""
import sys
from pathlib import Path

# Add parent directory to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import User

def show_user(email: str):
    """Display user information"""
    db = AppSessionLocal()

    try:
        # Find user by email
        user = db.query(User).filter(User.email == email).first()

        if not user:
            print(f"❌ User not found: {email}")
            return

        print("=" * 70)
        print(f"User ID: {user.id}")
        print(f"Email: {user.email}")
        print(f"Full Name: {user.full_name}")
        print(f"Active: {user.is_active}")
        print(f"Superuser: {user.is_superuser}")
        print(f"Created: {user.created_at}")
        print(f"Updated: {user.updated_at}")
        print(f"Last Login: {user.last_login}")
        print(f"Password Hash (first 50 chars): {user.hashed_password[:50]}...")
        print("=" * 70)

    except Exception as e:
        print(f"❌ Error: {str(e)}")
    finally:
        db.close()

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python show_user_info.py <email>")
        sys.exit(1)

    email = sys.argv[1]
    show_user(email)
