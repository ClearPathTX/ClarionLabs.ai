"""
Fix or create a working test user
"""
import bcrypt
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from datetime import datetime

def fix_user():
    db = next(get_db())

    # Generate a fresh hash with the current bcrypt version
    password = "demo123"
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    hashed_str = hashed.decode('utf-8')

    print(f"Generated hash: {hashed_str}")

    try:
        # Try to find existing user
        user = db.query(User).filter(User.email == "demo@test.com").first()

        if user:
            # Update existing user's password
            user.hashed_password = hashed_str
            db.commit()
            print(f"✅ Updated password for: demo@test.com")
        else:
            # Create new user
            user = User(
                email="demo@test.com",
                hashed_password=hashed_str,
                full_name="Demo User",
                is_active=True,
                is_superuser=False,
                created_at=datetime.utcnow()
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            print(f"✅ Created new user: demo@test.com")

        print(f"\n🔑 Login Credentials:")
        print(f"   Email: demo@test.com")
        print(f"   Password: demo123")
        print(f"   User ID: {user.id}")

        # Test the password
        test_result = bcrypt.checkpw(password.encode('utf-8'), hashed)
        print(f"\n✓ Password verification test: {'PASSED' if test_result else 'FAILED'}")

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    fix_user()
