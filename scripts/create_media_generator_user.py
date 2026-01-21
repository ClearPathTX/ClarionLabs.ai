"""
Create a Media Generator user with restricted access
User can only access the Media Generator feature
"""
import os
import sys
from datetime import datetime

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bcrypt
from sqlalchemy import create_engine, text


def get_password_hash(password: str) -> str:
    """Hash password using bcrypt"""
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def main():
    """Create Michael Ullman's media generator account"""

    # Get database URL from environment
    from dotenv import load_dotenv
    load_dotenv()

    db_server = os.getenv("APP_DB_SERVER", os.getenv("POSTGRES_SERVER"))
    db_user = os.getenv("APP_DB_USER", os.getenv("POSTGRES_USER"))
    db_password = os.getenv("APP_DB_PASSWORD", os.getenv("POSTGRES_PASSWORD"))
    db_name = os.getenv("APP_DB_NAME", "clearpath_app_db")
    db_port = os.getenv("APP_DB_PORT", "5432")

    database_url = f"postgresql://{db_user}:{db_password}@{db_server}:{db_port}/{db_name}"

    engine = create_engine(database_url)

    # User details
    email = "michael@mat-digital.com"
    first_name = "Michael"
    last_name = "Ullman"
    password = "new12345"
    full_name = f"{first_name} {last_name}"
    hashed_password = get_password_hash(password)
    role = "media_generator"

    print("Creating Media Generator user...")
    print("-" * 40)

    try:
        with engine.connect() as conn:
            # Check if user exists
            result = conn.execute(
                text("SELECT id, email, role FROM users WHERE email = :email"),
                {"email": email}
            )
            existing = result.fetchone()

            if existing:
                print(f"  User already exists: {email} (ID: {existing[0]})")
                print(f"  Updating role to 'media_generator'...")
                conn.execute(
                    text("""
                        UPDATE users
                        SET role = :role,
                            full_name = :full_name,
                            hashed_password = :hashed_password,
                            is_active = true,
                            updated_at = :updated_at
                        WHERE email = :email
                    """),
                    {
                        "role": role,
                        "full_name": full_name,
                        "hashed_password": hashed_password,
                        "email": email,
                        "updated_at": datetime.utcnow()
                    }
                )
                conn.commit()
                print(f"  Updated successfully!")
            else:
                # Insert new user
                conn.execute(
                    text("""
                        INSERT INTO users (email, hashed_password, full_name, is_active, is_superuser, role, created_at, updated_at)
                        VALUES (:email, :hashed_password, :full_name, true, false, :role, :created_at, :updated_at)
                    """),
                    {
                        "email": email,
                        "hashed_password": hashed_password,
                        "full_name": full_name,
                        "role": role,
                        "created_at": datetime.utcnow(),
                        "updated_at": datetime.utcnow()
                    }
                )
                conn.commit()

                # Get the new user ID
                result = conn.execute(
                    text("SELECT id FROM users WHERE email = :email"),
                    {"email": email}
                )
                new_user = result.fetchone()
                print(f"  Created: {email} (ID: {new_user[0]})")

        print("-" * 40)
        print("Done! User created successfully.")
        print("")
        print("User Details:")
        print(f"  Email: {email}")
        print(f"  Name: {full_name}")
        print(f"  Password: {password}")
        print(f"  Role: {role} (can only access Media Generator)")

    except Exception as e:
        print(f"Error: {str(e)}")
        raise


if __name__ == "__main__":
    main()
