"""
Seed database with test data for local load testing.

Usage:
    LOAD_TEST_USER_PASSWORD=<password> python -m tests.load.seed_data

Creates:
    - A dedicated load test user (loadtest@clarionlabs.ai)
    - Sample CRM leads for list/detail operations
"""
import os
import sys

from dotenv import load_dotenv

# Load .env from project root before app imports
load_dotenv()

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import User, Organization, OrganizationMember
from app.core.security import get_password_hash

LOAD_TEST_EMAIL = os.getenv("LOAD_TEST_USER_EMAIL", "loadtest@clarionlabs.ai")
LOAD_TEST_PASSWORD = os.getenv("LOAD_TEST_USER_PASSWORD", "")
LOAD_TEST_ORG_SLUG = "loadtest-org"


def seed():
    if not LOAD_TEST_PASSWORD:
        print("Error: LOAD_TEST_USER_PASSWORD env var is required.")
        print("Set it in your .env file or pass it directly:")
        print("  LOAD_TEST_USER_PASSWORD=<password> python -m tests.load.seed_data")
        sys.exit(1)
    db = SessionLocal()
    try:
        # 1. Create or find load test user
        user = db.query(User).filter(User.email == LOAD_TEST_EMAIL).first()
        if not user:
            user = User(
                email=LOAD_TEST_EMAIL,
                hashed_password=get_password_hash(LOAD_TEST_PASSWORD),
                full_name="Load Test User",
                is_active=True,
                is_superuser=False,
                role="admin",
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            print(f"Created load test user: {LOAD_TEST_EMAIL} (ID: {user.id})")
        else:
            print(f"Load test user already exists: {LOAD_TEST_EMAIL} (ID: {user.id})")

        # 2. Create or find load test organization
        org = db.query(Organization).filter(
            Organization.slug == LOAD_TEST_ORG_SLUG
        ).first()
        if not org:
            org = Organization(
                name="Load Test Organization",
                slug=LOAD_TEST_ORG_SLUG,
                industry="testing",
            )
            db.add(org)
            db.commit()
            db.refresh(org)
            print(f"Created load test org: {org.name} (ID: {org.id})")
        else:
            print(f"Load test org already exists: {org.name} (ID: {org.id})")

        # 3. Create org membership if missing
        membership = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == org.id,
        ).first()
        if not membership:
            membership = OrganizationMember(
                user_id=user.id,
                organization_id=org.id,
                role="admin",
                status="active",
            )
            db.add(membership)
            db.commit()
            print(f"Added user {user.id} to org {org.id} as admin")
        else:
            print(f"Membership already exists (ID: {membership.id})")

        print("Seed data complete.")
    except Exception as e:
        print(f"Error: {e}")
        db.rollback()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    seed()