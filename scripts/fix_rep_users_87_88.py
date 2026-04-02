"""
Fix rep users 87 (Eric Menken) and 88 (Alexander Boggs).

Problems:
  1. email_hash is NULL — login lookup fails in production
  2. No OrganizationMember record — tenant context returns 403

Fix:
  1. Backfill email_hash using PII_HASH_KEY
  2. Re-hash password with get_password_hash (ensures correct bcrypt format)
  3. Create OrganizationMember in the ClearPath TX org with role='member'

Run via ECS one-off task:
  python scripts/fix_rep_users_87_88.py
"""
import sys
from sqlalchemy import text

from app.db.session import SessionLocal
from app.core.pii_encryption import compute_pii_hash
from app.core.security import get_password_hash
from app.models.sqlalchemy_models import User, Organization, OrganizationMember

USERS = [
    {"id": 87, "email": "eric@clearpathtx.com",      "full_name": "Eric Menken",      "password": "new123456"},
    {"id": 88, "email": "alexander@clearpathtx.com", "full_name": "Alexander Boggs",  "password": "new123456"},
]

ORG_SEARCH_TERMS = ["clearpath", "clear path", "clearpathtx"]


def find_clearpath_org(db):
    """Find the ClearPath TX organization by name or slug."""
    orgs = db.query(Organization).all()
    for org in orgs:
        name_lower = (org.name or "").lower()
        slug_lower = (org.slug or "").lower()
        if any(term in name_lower or term in slug_lower for term in ORG_SEARCH_TERMS):
            return org

    # Fallback: print all orgs so user can identify manually
    print("\nCould not auto-detect ClearPath org. Available orgs:")
    for org in orgs:
        print(f"  id={org.id}  slug={org.slug}  name={org.name}  status={org.status}")
    return None


def fix_user(db, user_data, org_id):
    user = db.query(User).filter(User.id == user_data["id"]).first()
    if not user:
        print(f"  ERROR: User ID {user_data['id']} not found in DB")
        return False

    email = user_data["email"]
    uid = user_data["id"]

    # 1. Backfill email_hash
    new_hash = compute_pii_hash(email, "email")
    if new_hash is None:
        print(f"  ERROR: compute_pii_hash returned None — is PII_HASH_KEY set?")
        return False

    old_hash = user.email_hash
    user.email_hash = new_hash
    print(f"  [{uid}] email_hash: {old_hash or 'NULL'} → {new_hash[:16]}...")

    # 2. Re-hash password (ensures correct bcrypt format, not pre-hashed)
    user.hashed_password = get_password_hash(user_data["password"])
    print(f"  [{uid}] password re-hashed (raw bcrypt)")

    # 3. Ensure role is 'rep'
    if user.role != "rep":
        user.role = "rep"
        print(f"  [{uid}] role set to 'rep'")

    # 4. Create OrganizationMember if missing
    existing_membership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == uid,
            OrganizationMember.organization_id == org_id,
        )
        .first()
    )
    if existing_membership:
        print(f"  [{uid}] OrganizationMember already exists (status={existing_membership.status})")
        if existing_membership.status != "active":
            existing_membership.status = "active"
            print(f"  [{uid}] membership status set to 'active'")
    else:
        membership = OrganizationMember(
            organization_id=org_id,
            user_id=uid,
            role="member",
            status="active",
        )
        db.add(membership)
        print(f"  [{uid}] OrganizationMember created in org {org_id}")

    return True


def main():
    db = SessionLocal()
    try:
        org = find_clearpath_org(db)
        if not org:
            print("\nABORTED: Could not find ClearPath org.")
            sys.exit(1)

        print(f"\nUsing org: id={org.id}  name={org.name}  slug={org.slug}")
        print("-" * 60)

        all_ok = True
        for user_data in USERS:
            print(f"\nFixing {user_data['full_name']} ({user_data['email']}):")
            ok = fix_user(db, user_data, org.id)
            if not ok:
                all_ok = False

        if all_ok:
            db.commit()
            print("\n" + "=" * 60)
            print("SUCCESS — both users fixed and committed.")
            print("They can now log in at the frontend with:")
            for u in USERS:
                print(f"  {u['email']}  /  {u['password']}")
        else:
            db.rollback()
            print("\nROLLBACK — fix one or more errors above before retrying.")
            sys.exit(1)

    except Exception as e:
        db.rollback()
        print(f"\nUNEXPECTED ERROR: {e}")
        import traceback; traceback.print_exc()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
