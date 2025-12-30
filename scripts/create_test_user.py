"""
Create a test user directly in the database
"""
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from datetime import datetime

# Simple password: "demo123"
# Pre-hashed with bcrypt (bcrypt.hashpw(b"demo123", bcrypt.gensalt()))
DEMO_PASSWORD_HASH = "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMeshKEXGM8H7qJ5w6Rq0V.b6K"

def create_test_user():
    db = next(get_db())

    try:
        # Check if demo user already exists
        existing = db.query(User).filter(User.email == "demo@test.com").first()

        if existing:
            print(f"✅ Demo user already exists: demo@test.com")
            print(f"   Password: demo123")
            return

        # Create new demo user
        demo_user = User(
            email="demo@test.com",
            hashed_password=DEMO_PASSWORD_HASH,
            full_name="Demo User",
            is_active=True,
            is_superuser=False,
            created_at=datetime.utcnow()
        )

        db.add(demo_user)
        db.commit()
        db.refresh(demo_user)

        print(f"✅ Demo user created successfully!")
        print(f"   Email: demo@test.com")
        print(f"   Password: demo123")
        print(f"   User ID: {demo_user.id}")

    except Exception as e:
        print(f"❌ Error creating user: {str(e)}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    create_test_user()
