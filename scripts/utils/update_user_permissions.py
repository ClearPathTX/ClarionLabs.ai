"""
DEPRECATED - Phase 7 Multi-Tenant Migration (2026-01-27)

This script is OBSOLETE. The allowed_campaign_ids and allowed_customer_ids
columns have been removed from the users table. Access control is now
handled by Row Level Security (RLS) via organization_id.

To manage user access, use Organization membership via the organizations
and organization_members tables instead.
"""
import sys
from sqlalchemy import create_engine, text
from app.core.config import settings

def update_user_permissions(email: str, role: str = None, grant_all_access: bool = False):
    """
    Update user permissions.

    Args:
        email: User's email address
        role: Optional role to set (clearpath_employee, client, admin)
        grant_all_access: If True for clearpath_employee, sets allowed_*_ids to null (full access)
    """
    # Connect to app database
    engine = create_engine(settings.APP_DATABASE_URI)

    with engine.connect() as conn:
        # First, check if user exists
        result = conn.execute(
            text("SELECT id, email, role, allowed_campaign_ids, allowed_customer_ids FROM users WHERE email = :email"),
            {"email": email}
        )
        user = result.fetchone()

        if not user:
            print(f"❌ User not found: {email}")
            return False

        print(f"✅ Found user:")
        print(f"   ID: {user[0]}")
        print(f"   Email: {user[1]}")
        print(f"   Current Role: {user[2]}")
        print(f"   Current Allowed Campaigns: {user[3]}")
        print(f"   Current Allowed Customers: {user[4]}")
        print()

        # Prepare update
        updates = []
        params = {"email": email}

        if role:
            updates.append("role = :role")
            params["role"] = role
            print(f"📝 Setting role to: {role}")

        if grant_all_access:
            # For clearpath_employee, null = access to all
            updates.append("allowed_campaign_ids = NULL")
            updates.append("allowed_customer_ids = NULL")
            print(f"🔓 Granting full access (NULL = all campaigns/customers)")

        if not updates:
            print("⚠️  No updates specified. Use role= or grant_all_access=True")
            return False

        # Execute update
        update_query = f"UPDATE users SET {', '.join(updates)} WHERE email = :email"
        conn.execute(text(update_query), params)
        conn.commit()

        # Verify update
        result = conn.execute(
            text("SELECT id, email, role, allowed_campaign_ids, allowed_customer_ids FROM users WHERE email = :email"),
            {"email": email}
        )
        updated_user = result.fetchone()

        print()
        print(f"✅ User updated successfully:")
        print(f"   New Role: {updated_user[2]}")
        print(f"   New Allowed Campaigns: {updated_user[3]}")
        print(f"   New Allowed Customers: {updated_user[4]}")

        return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python update_user_permissions.py <email> [role] [--grant-all]")
        print()
        print("Examples:")
        print("  python update_user_permissions.py benjamin@clearpathtx.com --grant-all")
        print("  python update_user_permissions.py benjamin@clearpathtx.com clearpath_employee --grant-all")
        print("  python update_user_permissions.py client@test.com client")
        sys.exit(1)

    email = sys.argv[1]
    role = None
    grant_all = False

    if len(sys.argv) > 2:
        for arg in sys.argv[2:]:
            if arg == "--grant-all":
                grant_all = True
            elif arg in ["clearpath_employee", "client", "admin"]:
                role = arg

    print(f"🔧 Updating permissions for: {email}")
    print()

    success = update_user_permissions(email, role=role, grant_all_access=grant_all)

    if success:
        print()
        print("✅ Done! The user now has updated permissions.")
        print("   They may need to log out and log back in for changes to take effect.")
    else:
        print()
        print("❌ Update failed.")
        sys.exit(1)
