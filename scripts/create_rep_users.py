"""
Create new Rep users for ClearPath
"""
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from app.core.security import get_password_hash
from datetime import datetime


def create_user(db, email: str, full_name: str, password: str, role: str = "clearpath_employee"):
    """Create a single user if they don't exist"""
    existing = db.query(User).filter(User.email == email).first()

    if existing:
        print(f"  User already exists: {email}")
        return existing

    user = User(
        email=email,
        hashed_password=get_password_hash(password),
        full_name=full_name,
        is_active=True,
        is_superuser=False,
        role=role,
        created_at=datetime.utcnow()
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    print(f"  Created: {email} (ID: {user.id})")
    return user


def main():
    """Create all rep users"""
    db = next(get_db())

    users_to_create = [
        {
            "email": "nella@clearpathtx.com",
            "full_name": "Nella Bartels",
            "password": "new12345",
            "role": "clearpath_employee"
        },
        {
            "email": "anthony@clearpathtx.com",
            "full_name": "Anthony Hayes",
            "password": "new12345",
            "role": "clearpath_employee"
        },
        {
            "email": "brendan@clearpathtx.com",
            "full_name": "Brendan Gruhn",
            "password": "new12345",
            "role": "clearpath_employee"
        },
        {
            "email": "eric@clearpathtx.com",
            "full_name": "Eric Menken",
            "password": "new123456",
            "role": "rep"
        },
        {
            "email": "alexander@clearpathtx.com",
            "full_name": "Alexander Boggs",
            "password": "new123456",
            "role": "rep"
        }
    ]

    print("Creating Rep users...")
    print("-" * 40)

    try:
        for user_data in users_to_create:
            create_user(
                db,
                email=user_data["email"],
                full_name=user_data["full_name"],
                password=user_data["password"],
                role=user_data["role"]
            )

        print("-" * 40)
        print("Done! All users created successfully.")

    except Exception as e:
        print(f"Error: {str(e)}")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    main()
