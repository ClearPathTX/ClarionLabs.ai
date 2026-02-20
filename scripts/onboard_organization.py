"""
Onboard a new organization into Clarion.

Creates:
  1. Organization record
  2. (Optional) User + OrganizationMember
  3. (Optional) OrganizationGoogleAdsAccount rows

Standalone script — connects to DB directly via DATABASE_URL env var.
No app module imports needed.

Usage:
  # Dry run
  DATABASE_URL="postgresql://..." python3 scripts/onboard_organization.py \
    --name "Quadrant" --slug "quadrant" --dry-run

  # Full onboarding
  DATABASE_URL="postgresql://..." python3 scripts/onboard_organization.py \
    --name "Quadrant" \
    --slug "quadrant" \
    --industry "addiction_treatment" \
    --tier "professional" \
    --google-ads-cid 1234567890 "Facility A" \
    --google-ads-cid 9876543210 "Facility B" \
    --user-email "nick@example.com" \
    --user-name "Nick P" \
    --user-password "tempPass123"
"""

import argparse
import os
import sys
import uuid
from datetime import datetime

import bcrypt as _bcrypt
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    create_engine,
    text,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

Base = declarative_base()


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (compatible with passlib bcrypt hashes)."""
    return _bcrypt.hashpw(password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")


# Minimal model definitions (just the columns we need)
class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String(36), primary_key=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False)
    industry = Column(String(50), nullable=True)
    subscription_tier = Column(String(50), default="professional")
    subscription_status = Column(String(50), default="active")
    status = Column(String(20), default="active")
    created_at = Column(DateTime)
    updated_at = Column(DateTime)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255))
    first_name = Column(String(100))
    last_name = Column(String(100))
    role = Column(String(50), default="client")
    user_type = Column(String(20), default="saas")
    is_active = Column(Boolean, default=True)
    is_email_verified = Column(Boolean, default=True)
    created_at = Column(DateTime)


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), nullable=False)
    user_id = Column(Integer, nullable=False)
    role = Column(String(50), default="member")
    status = Column(String(20), default="active")
    created_at = Column(DateTime)


class OrganizationGoogleAdsAccount(Base):
    __tablename__ = "organization_google_ads_accounts"
    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), nullable=False)
    customer_id = Column(BigInteger, nullable=False)
    customer_name = Column(String(255))
    is_active = Column(Boolean, default=True)
    connected_at = Column(DateTime)


def parse_args():
    parser = argparse.ArgumentParser(description="Onboard a new organization")

    # Organization (required)
    parser.add_argument("--name", required=True, help="Organization display name")
    parser.add_argument("--slug", required=True, help="URL-safe slug (must be unique)")
    parser.add_argument("--industry", default="addiction_treatment",
                        help="Industry (default: addiction_treatment)")
    parser.add_argument("--tier", default="professional",
                        choices=["internal", "free", "professional"],
                        help="Subscription tier (default: professional)")

    # User (optional)
    parser.add_argument("--user-email", help="User email")
    parser.add_argument("--user-name", help="User full name (e.g. 'Jane Doe')")
    parser.add_argument("--user-password", help="User initial password (will be bcrypt hashed)")

    # Google Ads accounts (optional, repeatable)
    parser.add_argument("--google-ads-cid", nargs=2, action="append",
                        metavar=("CID", "NAME"),
                        help="Google Ads customer ID and account name (repeatable)")

    # Options
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be created without writing to DB")

    args = parser.parse_args()

    # Validate: if any user arg is provided, all must be provided
    user_args = [args.user_email, args.user_name, args.user_password]
    if any(user_args) and not all(user_args):
        parser.error("--user-email, --user-name, and --user-password must all be provided together")

    return args


def onboard(args):
    org_id = str(uuid.uuid4())
    now = datetime.utcnow()

    # Parse user name into first/last
    first_name, last_name = None, None
    if args.user_name:
        parts = args.user_name.strip().split(None, 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

    # Hash password
    hashed_password = None
    if args.user_password:
        hashed_password = hash_password(args.user_password)

    if args.dry_run:
        print("\n=== DRY RUN (no DB writes) ===\n")
        print(f"Organization:")
        print(f"  id:                {org_id}")
        print(f"  name:              {args.name}")
        print(f"  slug:              {args.slug}")
        print(f"  industry:          {args.industry}")
        print(f"  subscription_tier: {args.tier}")
        print(f"  status:            active")

        if args.user_email:
            print(f"\nUser:")
            print(f"  email:         {args.user_email}")
            print(f"  full_name:     {args.user_name}")
            print(f"  first_name:    {first_name}")
            print(f"  last_name:     {last_name}")
            print(f"  role:          client")
            print(f"  user_type:     saas")
            print(f"  password:      {args.user_password} (will be bcrypt hashed)")
            print(f"  org membership: owner")

        if args.google_ads_cid:
            print(f"\nGoogle Ads Accounts:")
            for cid, name in args.google_ads_cid:
                print(f"  CID: {cid}  Name: {name}")

        print("\nRe-run without --dry-run to execute.")
        return

    # Connect to DB
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("ERROR: DATABASE_URL environment variable is required")
        print("  e.g. DATABASE_URL='postgresql://user:pass@host:5432/clarion_postgres'")
        sys.exit(1)

    engine = create_engine(database_url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Check slug uniqueness
        result = db.execute(
            text("SELECT id FROM organizations WHERE slug = :slug"),
            {"slug": args.slug},
        ).fetchone()
        if result:
            print(f"ERROR: Organization with slug '{args.slug}' already exists (id={result[0]})")
            sys.exit(1)

        # 1. Create organization
        org = Organization(
            id=org_id,
            name=args.name,
            slug=args.slug,
            industry=args.industry,
            subscription_tier=args.tier,
            subscription_status="active",
            status="active",
            created_at=now,
            updated_at=now,
        )
        db.add(org)
        db.flush()
        print(f"[1/3] Organization created: {org.name} (id={org.id})")

        # 2. Create user + membership (if requested)
        user = None
        if args.user_email:
            # Check if user already exists
            existing = db.execute(
                text("SELECT id FROM users WHERE email = :email"),
                {"email": args.user_email},
            ).fetchone()

            if existing:
                user_id = existing[0]
                print(f"[2/3] User {args.user_email} already exists (id={user_id}), linking to org...")
            else:
                user = User(
                    email=args.user_email,
                    hashed_password=hashed_password,
                    full_name=args.user_name,
                    first_name=first_name,
                    last_name=last_name,
                    role="client",
                    user_type="saas",
                    is_active=True,
                    is_email_verified=True,
                    created_at=now,
                )
                db.add(user)
                db.flush()
                user_id = user.id
                print(f"[2/3] User created: {args.user_email} (id={user_id})")

            # Create membership
            member = OrganizationMember(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                user_id=user_id,
                role="owner",
                status="active",
                created_at=now,
            )
            db.add(member)
            db.flush()
            print(f"      Membership: user {user_id} -> org {org.id} (role=owner)")
        else:
            print("[2/3] User creation skipped (no --user-email)")

        # 3. Link Google Ads accounts
        if args.google_ads_cid:
            for cid_str, acct_name in args.google_ads_cid:
                cid = int(cid_str)
                gads = OrganizationGoogleAdsAccount(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    customer_id=cid,
                    customer_name=acct_name,
                    is_active=True,
                    connected_at=now,
                )
                db.add(gads)
                print(f"[3/3] Google Ads linked: CID {cid} ({acct_name})")
        else:
            print("[3/3] Google Ads linking skipped (no --google-ads-cid)")

        # Commit
        db.commit()

        # Summary
        print("\n" + "=" * 60)
        print("ONBOARDING COMPLETE")
        print("=" * 60)
        print(f"Organization ID:  {org.id}")
        print(f"Organization:     {org.name} ({org.slug})")
        if args.user_email:
            print(f"User ID:          {user_id}")
            print(f"User Email:       {args.user_email}")
            print(f"User Password:    {args.user_password}")
        if args.google_ads_cid:
            print(f"Google Ads CIDs:  {', '.join(cid for cid, _ in args.google_ads_cid)}")
        print("=" * 60)
        print(f"\nSave the Organization ID above -- needed for CPTS-backend config.")

    except Exception as e:
        db.rollback()
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    args = parse_args()
    onboard(args)
