#!/usr/bin/env python3
"""
Provision a new SaaS client account.

Creates Organization + User + OrganizationMember + linked ad accounts.
Idempotent — safe to re-run if partially created.

Usage:
    python scripts/provision_client_account.py \
        --email admin@wellnesshaven.com \
        --password new12345 \
        --company "Wellness Haven" \
        --google-customer-id 3362544966 \
        --meta-account-id 823482156921775

Multiple ad accounts:
    --google-customer-id 111 --google-customer-id 222
    --meta-account-id aaa --meta-account-id bbb
"""

import argparse
import re
import sys
import uuid
import os

# Allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    User,
    Organization,
    OrganizationMember,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
)
from app.core.saas_security import get_password_hash


def provision_client(
    email: str,
    password: str,
    company_name: str,
    google_customer_ids: list,
    meta_account_ids: list,
):
    db = SessionLocal()
    try:
        # ── 1. User ────────────────────────────────────────────────────────────
        user = db.query(User).filter(User.email == email).first()
        if user:
            logger.warning(f"User {email} already exists (id={user.id}) — skipping creation")
        else:
            user = User(
                email=email,
                hashed_password=get_password_hash(password),
                full_name=company_name,
                company_name=company_name,
                user_type="saas",
                role="client",
                is_active=True,
                is_email_verified=True,  # Pre-verified for provisioned accounts
            )
            db.add(user)
            db.flush()
            logger.info(f"Created user: {email} (id={user.id})")

        # ── 2. Organization ────────────────────────────────────────────────────
        slug_base = re.sub(r"[^a-z0-9]+", "-", company_name.lower()).strip("-")
        org = db.query(Organization).filter(Organization.slug == slug_base).first()
        if org:
            logger.warning(f"Organization '{company_name}' already exists (id={org.id}) — using existing")
        else:
            org = Organization(
                id=str(uuid.uuid4()),
                name=company_name,
                slug=slug_base,
                industry="addiction_treatment",
                subscription_tier="professional",
                subscription_status="active",
                status="active",
            )
            db.add(org)
            db.flush()
            logger.info(f"Created organization: {company_name} (id={org.id})")

        # ── 3. OrganizationMember ──────────────────────────────────────────────
        member = db.query(OrganizationMember).filter(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.id,
        ).first()
        if member:
            logger.warning(f"Membership already exists for user={user.id} → org={org.id}")
        else:
            db.add(OrganizationMember(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                user_id=user.id,
                role="owner",
                status="active",
            ))
            logger.info(f"Created membership: user={user.id} → org={org.id} (owner)")

        # ── 4. Google Ads accounts ─────────────────────────────────────────────
        for cid in google_customer_ids:
            cid_int = int(cid)
            exists = db.query(OrganizationGoogleAdsAccount).filter(
                OrganizationGoogleAdsAccount.organization_id == org.id,
                OrganizationGoogleAdsAccount.customer_id == cid_int,
            ).first()
            if exists:
                logger.warning(f"Google Ads customer_id={cid} already linked to org={org.id}")
            else:
                db.add(OrganizationGoogleAdsAccount(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    customer_id=cid_int,
                    customer_name=company_name,
                    is_active=True,
                    discovered_from_data=True,
                    sync_enabled=True,
                ))
                logger.info(f"Linked Google Ads customer_id={cid} → org={org.id}")

        # ── 5. Meta Ads accounts ───────────────────────────────────────────────
        for mid in meta_account_ids:
            exists = db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.organization_id == org.id,
                OrganizationMetaAdsAccount.account_id == mid,
            ).first()
            if exists:
                logger.warning(f"Meta account_id={mid} already linked to org={org.id}")
            else:
                db.add(OrganizationMetaAdsAccount(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    account_id=mid,
                    account_name=company_name,
                    is_active=True,
                    sync_enabled=True,
                ))
                logger.info(f"Linked Meta account_id={mid} → org={org.id}")

        db.commit()

        logger.info("=" * 60)
        logger.info(f"✓ Account provisioned successfully")
        logger.info(f"  Company:         {company_name}")
        logger.info(f"  Organization ID: {org.id}")
        logger.info(f"  Login email:     {email}")
        logger.info(f"  Login password:  {password}")
        logger.info(f"  Google accounts: {google_customer_ids or 'none'}")
        logger.info(f"  Meta accounts:   {meta_account_ids or 'none'}")
        logger.info("=" * 60)

    except Exception as e:
        db.rollback()
        logger.error(f"Provisioning failed: {e}")
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Provision a SaaS client account")
    parser.add_argument("--email", required=True, help="Admin user email")
    parser.add_argument("--password", required=True, help="Admin user password")
    parser.add_argument("--company", required=True, help="Company/facility name")
    parser.add_argument(
        "--google-customer-id",
        action="append",
        default=[],
        dest="google_ids",
        metavar="CUSTOMER_ID",
        help="Google Ads customer ID (repeat for multiple)",
    )
    parser.add_argument(
        "--meta-account-id",
        action="append",
        default=[],
        dest="meta_ids",
        metavar="ACCOUNT_ID",
        help="Meta Ads account ID (repeat for multiple)",
    )
    args = parser.parse_args()

    provision_client(
        email=args.email,
        password=args.password,
        company_name=args.company,
        google_customer_ids=args.google_ids,
        meta_account_ids=args.meta_ids,
    )


if __name__ == "__main__":
    main()
