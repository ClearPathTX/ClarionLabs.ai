"""
Seed Flagler-specific CRM picklist values.

Captures org-specific picklist customizations Michelle requested during the
2026-05-28 testing pass (Issues 12 + 14 from FLAGLER_TESTING_ISSUES.md):

  - "program"               → add "Flagler" as the default option
  - "admit_alert_facility"  → add "Flagler" as the default option

Both are org-scoped (organization_id = Flagler) and additive — does NOT
deactivate the system-default values (Detox/Residential/PHP/IOP/OP for
program). If Michelle later confirms she wants ONLY "Flagler" visible, run
with --exclusive to deactivate the system rows for the Flagler org.

Idempotent: re-running is a no-op unless seed values change.

Usage (local):
    docker exec clearpath-backend python scripts/seed_flagler_picklists.py

Usage (production, via one-off ECS task — admin SSO required):
    AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \\
      --cluster clearpath-prod --task-definition clearpath-backend \\
      --launch-type FARGATE \\
      --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \\
      --overrides '{"containerOverrides":[{"name":"backend","command":["python","scripts/seed_flagler_picklists.py"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \\
      --region us-east-2

Usage (default IAM profile, exec into a running task):
    PATH="$HOME/.local/bin:$PATH" AWS_PROFILE=default aws ecs execute-command \\
      --cluster clearpath-prod \\
      --task <TASK_ID> \\
      --container backend \\
      --command "python scripts/seed_flagler_picklists.py" \\
      --region us-east-2 --interactive
"""

import argparse
import sys
import uuid

from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    CRMPicklistValue,
    Organization,
    OrganizationMember,
    User,
)


# ─── Org lookup (mirrors scripts/seed_flagler_email_templates.py) ──────────

FLAGLER_ADMIN_EMAILS = (
    "onboardin@flagler.com",
    "onboarding@flagler.com",
)
FLAGLER_ORG_NAME_HINTS = ("flagler",)


def find_flagler_org(db: Session) -> Organization:
    """Locate the Flagler organization by admin user email, then by name hint."""
    for email in FLAGLER_ADMIN_EMAILS:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            continue
        member = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == "active",
            )
            .order_by(OrganizationMember.created_at.asc())
            .first()
        )
        if member:
            org = db.query(Organization).filter(Organization.id == member.organization_id).first()
            if org:
                logger.info(f"Found Flagler org via {email} → membership: {org.name} ({org.id})")
                return org

    for hint in FLAGLER_ORG_NAME_HINTS:
        org = db.query(Organization).filter(Organization.name.ilike(f"%{hint}%")).first()
        if org:
            logger.info(f"Found Flagler org by name hint '{hint}': {org.name} ({org.id})")
            return org

    raise RuntimeError(
        "Could not locate Flagler organization. Tried admin emails "
        f"{FLAGLER_ADMIN_EMAILS} and name hints {FLAGLER_ORG_NAME_HINTS}."
    )


# ─── Picklist values to seed ───────────────────────────────────────────────

FLAGLER_PICKLIST_VALUES = [
    # Issue 14 — Manager → Program dropdown
    # System defaults are LOC values (Detox/Residential/PHP/IOP/OP). Flagler
    # uses "Program" in the Salesforce sense (facility/brand), so add their
    # brand name as an additional option. display_order=100 puts it after the
    # system rows (which seed at 0/10/20/30/40). Override to display_order=0
    # if Michelle wants Flagler shown first.
    {
        "picklist_name": "program",
        "value": "flagler",
        "label": "Flagler",
        "display_order": 100,
        "is_default": True,
    },
    # Issue 12 — Admit Alert → Facility dropdown
    # No system seed exists for admit_alert_facility (each org defines their
    # own facility list). Seed the single Flagler entry.
    {
        "picklist_name": "admit_alert_facility",
        "value": "flagler",
        "label": "Flagler",
        "display_order": 0,
        "is_default": True,
    },
]

# Picklists whose system-default rows should be deactivated for Flagler when
# --exclusive is passed. Only applies to picklists where Flagler wants to
# replace the system option set, not extend it.
EXCLUSIVE_DEACTIVATE_PICKLISTS = ("program",)


def seed_flagler_picklists(db: Session, org_id: str, exclusive: bool = False) -> int:
    """Insert Flagler-scoped picklist rows. Returns count of new rows inserted."""
    inserted = 0
    for item in FLAGLER_PICKLIST_VALUES:
        existing = (
            db.query(CRMPicklistValue)
            .filter(
                CRMPicklistValue.organization_id == org_id,
                CRMPicklistValue.picklist_name == item["picklist_name"],
                CRMPicklistValue.value == item["value"],
            )
            .first()
        )
        if existing:
            # Idempotent: refresh display_order + is_default + label in case
            # the seed values changed. Don't touch is_active in case the org
            # admin manually disabled it.
            changed = False
            if existing.display_order != item["display_order"]:
                existing.display_order = item["display_order"]
                changed = True
            if existing.is_default != item["is_default"]:
                existing.is_default = item["is_default"]
                changed = True
            if existing.label != item["label"]:
                existing.label = item["label"]
                changed = True
            if changed:
                logger.info(
                    f"  updated picklist value: {item['picklist_name']} = "
                    f"{item['value']} (org={org_id})"
                )
            else:
                logger.info(
                    f"  picklist value exists: {item['picklist_name']} = "
                    f"{item['value']} (org={org_id})"
                )
            continue

        db.add(CRMPicklistValue(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            picklist_name=item["picklist_name"],
            value=item["value"],
            label=item["label"],
            display_order=item["display_order"],
            color=None,
            is_default=item["is_default"],
            is_active=True,
            is_system=False,
            metadata_json=None,
        ))
        inserted += 1
        logger.info(
            f"  picklist value CREATED: {item['picklist_name']} = "
            f"{item['value']} (org={org_id})"
        )

    if exclusive:
        # Deactivate system-default rows for picklists where Flagler wants
        # only their custom option visible.
        flagler_values = {
            item["value"]
            for item in FLAGLER_PICKLIST_VALUES
            if item["picklist_name"] in EXCLUSIVE_DEACTIVATE_PICKLISTS
        }
        for picklist_name in EXCLUSIVE_DEACTIVATE_PICKLISTS:
            rows = (
                db.query(CRMPicklistValue)
                .filter(
                    CRMPicklistValue.organization_id == org_id,
                    CRMPicklistValue.picklist_name == picklist_name,
                    CRMPicklistValue.is_active.is_(True),
                )
                .all()
            )
            for row in rows:
                if row.value in flagler_values:
                    continue
                row.is_active = False
                logger.info(
                    f"  deactivated {picklist_name} = {row.value} for Flagler "
                    f"(--exclusive)"
                )

    return inserted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exclusive",
        action="store_true",
        help="Deactivate system-default rows for picklists in "
             "EXCLUSIVE_DEACTIVATE_PICKLISTS so only Flagler's custom values "
             "appear in the dropdown. Default: additive (keep system rows).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        org = find_flagler_org(db)
        inserted = seed_flagler_picklists(db, org.id, exclusive=args.exclusive)
        db.commit()
        logger.info(f"OK — inserted {inserted} new picklist value(s)")
        return 0
    except Exception as exc:
        db.rollback()
        logger.exception(f"FAILED: {exc}")
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
