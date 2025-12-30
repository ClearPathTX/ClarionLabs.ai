"""
Verify if a user's password is correct (for testing purposes)
"""
import sys
from pathlib import Path

# Add parent directory to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import User
from app.core.security import verify_password

def check_password(email: str, password: str):
    """Check if a password is correct for a user"""
    db = AppSessionLocal()

    try:
        # Find user by email
        user = db.query(User).filter(User.email == email).first()

        if not user:
            print(f"❌ User not found: {email}")
            return False

        # Verify password
        is_valid = verify_password(password, user.hashed_password)

        print("=" * 70)
        print(f"User: {user.full_name} ({user.email})")
        print(f"User ID: {user.id}")
        print(f"Password Test: {'✅ CORRECT' if is_valid else '❌ INCORRECT'}")
        print(f"Last Updated: {user.updated_at}")
        print("=" * 70)

        return is_valid

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return False
    finally:
        db.close()

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python verify_password.py <email> <password>")
        print("Example: python verify_password.py benjamin@clearpathtx.com Camaross2002")
        sys.exit(1)

    email = sys.argv[1]
    password = sys.argv[2]
    check_password(email, password)
