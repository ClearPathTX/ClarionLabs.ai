"""
Seed Flagler-specific welcome_letter and admin_alert email templates.

Templates were captured from Flagler's Salesforce instance (via Michelle Lago) on
2026-05-08. The welcome letter content originates from West Hollywood ATC and
has been adapted with {{facility_name}}, {{facility_phone}}, and
{{facility_address}} placeholders so Flagler (and any other facility) can render
the same letter with their own branding.

Salesforce-style {!Opportunity.X__c} merge fields and our own {{placeholder}}
syntax are both supported by crm_email_template_service.render_template().

Idempotent — re-running updates body_html only if --force is passed.

Usage (local):
    docker exec clearpath-backend python scripts/seed_flagler_email_templates.py

Usage (production, via one-off ECS task — admin SSO required):
    AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \\
      --cluster clearpath-prod --task-definition clearpath-backend \\
      --launch-type FARGATE \\
      --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \\
      --overrides '{"containerOverrides":[{"name":"backend","command":["python","scripts/seed_flagler_email_templates.py"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \\
      --region us-east-2
"""

import argparse
import sys

from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    CRMEmailTemplate,
    Organization,
    OrganizationMember,
    User,
)


# ─── Org lookup ──────────────────────────────────────────────────────────

FLAGLER_ADMIN_EMAILS = (
    "onboardin@flagler.com",
    "onboarding@flagler.com",
)
FLAGLER_ORG_NAME_HINTS = ("flagler",)


def find_flagler_org(db: Session) -> Organization:
    """Locate the Flagler organization by admin user email, then by name hint."""
    # Primary: admin user email → OrganizationMember → Organization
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

    # Fallback: organization name contains 'flagler'
    for hint in FLAGLER_ORG_NAME_HINTS:
        org = db.query(Organization).filter(Organization.name.ilike(f"%{hint}%")).first()
        if org:
            logger.info(f"Found Flagler org by name hint '{hint}': {org.name} ({org.id})")
            return org

    raise RuntimeError(
        "Could not locate Flagler organization. Check that the admin user "
        f"({FLAGLER_ADMIN_EMAILS[0]}) exists and has an active OrganizationMember row, "
        "or that an organization name contains 'flagler'."
    )


# ─── Template content (from Michelle's Salesforce export, 2026-05-08) ────

WELCOME_LETTER_SUBJECT = "Welcome to {{facility_name}} — your arrival details"

WELCOME_LETTER_HTML = """\
<table border="0" width="100%" cellspacing="0" cellpadding="0">
<tr><td style="padding:0;">
<table style="border:1px solid #cccccc; border-collapse:collapse;" border="0" width="600" cellspacing="0" cellpadding="0" align="center">
<tr><td style="padding:20px 0; font-family:Arial, sans-serif; background:#000;" align="center">
  {{facility_logo_url}}
</td></tr>
<tr><td style="padding:40px 30px;" bgcolor="#ffffff">
<table border="0" width="100%" cellspacing="0" cellpadding="0">
<tr><td style="color:#250787; font-family:Arial, sans-serif; font-size:20px;">
  <strong>Welcome to {{facility_name}}</strong>
</td></tr>
<tr><td style="padding:20px 0 30px; color:#000; font-family:Arial, sans-serif; font-size:16px; line-height:22px;">

<p>Hi {{first_name_last_initial}},</p>

<p>We would like to take this opportunity in welcoming you to {{facility_name}}. We look forward to helping you take the first step on the lifelong journey of recovery! Your time at {{facility_name}} will provide the tools and skills to lead a full, rewarding and recovery filled life through support, education and treatment.</p>

<p>We have you scheduled to arrive at {{facility_name}} on <strong>{{arrival_date_time}}</strong>. I will also ask you to call {{facility_name}} Admissions at <strong>{{facility_phone}}</strong> once you are en route to the airport, this will assure we may properly prepare for your arrival.</p>

<p><strong>The address for {{facility_name}}</strong> is {{facility_address}}. Your travel itinerary will be provided by your Admissions Coordinator. Please be certain to arrive at the airport at least two hours prior to your departure time. Our staff will be tracking your flight and will be waiting in baggage claim for you. On arrival to the facility, you will be greeted by members of our nursing and technician staff who will assist you and begin the intake process.</p>

<p>{{facility_name}} will encourage family, friends and loved ones to be part of your treatment process by sending letters, cards and arranging phone calls while you are in treatment. Your privacy is important to us. It will be necessary for you to add person(s) you wish to be in contact with by placing them on consent. This active consent form will allow us to receive mail and other forms of communication with specific people you wish to remain in contact with while you are in our facility. Our address has been provided if you would like to give it to your family. This active consent will be completed upon your arrival.</p>

<p>You or a family member will be able to set up a client account following admission. This can be used to cover incidental expenses such as additional clothing, toiletries, medication co-pays, tobacco products, and other store items.</p>

<p>Also, please see below what to bring. It has been a pleasure and privilege to participate in the start of your new life.</p>

<p>If you have any questions or concerns before or during travel, please feel free to call <strong>{{facility_phone}}</strong>.</p>

<h2 style="color:#250787;">What to pack for your stay at {{facility_name}}:</h2>

<h3>Documents:</h3>
<ul>
  <li>Picture ID</li>
  <li>Insurance Card</li>
  <li>Any additional medical records</li>
</ul>

<h3>Clothing:</h3>
<ul>
  <li>Appropriate, non-revealing clothing with no drug/alcohol/sexual themes</li>
  <li>Comfortable clothing for 7-10 days (Laundry facilities and supplies provided)</li>
  <li>Bathing Suit (during summer months)</li>
  <li>Exercise attire</li>
</ul>

<h3>Personal Hygiene Supplies:</h3>
<ul>
  <li>Bring essential toiletries (toothbrush/toothpaste, dental floss, shampoo/conditioner, soap, hair products and tools, deodorant, shaving gear, nail clippers, blow dryer, etc.)</li>
  <li>Any products containing alcohol will be locked up for the safety of the community</li>
</ul>

<h3>Don't forget:</h3>
<ul>
  <li>Labeled prescription medications</li>
  <li>Stamps and envelopes for writing letters home</li>
  <li>Recovery-Related literature (e.g., inspirational or self-help books and magazines)</li>
  <li>Tobacco: Cigarettes, e-cigarettes*, smokeless tobacco — <em>*Please only bring unopened containers/pods/liquid. Only sealed packages will be allowed for use. Any opened cigarette packs, vape juice, etc. will be locked up for the safety of the community.</em></li>
</ul>

<h3>Please do not bring:</h3>
<ul>
  <li>Any item containing alcohol including mouthwash, hand sanitizer or sprays containing alcohol</li>
  <li>Electronic devices such as cameras, laptops, tablets, mp3 players, iPod, etc.</li>
  <li>No perfume, cologne, scented lotions, nail polish, nail polish remover, hair dye, straight edge razors, hats, hair coverings, etc.</li>
  <li>Magazines</li>
  <li>Valuables such as expensive jewelry, large amounts of money, etc.</li>
  <li>No firearms, knives or weapons of any kind</li>
</ul>

<p>The {{facility_name}} Team is looking forward to your arrival and hope you have a safe trip.</p>

</td></tr></table>
</td></tr></table>
</td></tr></table>
"""


ADMIN_ALERT_SUBJECT = "Admit Alert: {{patient_name}} — {{arrival_date_time}}"

ADMIN_ALERT_HTML = """\
<table border="0" width="600" cellspacing="0" cellpadding="0" align="center" style="font-family:Arial, sans-serif; font-size:12pt; border-collapse:collapse;">
<tr><td style="background:#000; padding:15px; text-align:center;">
  <span style="color:#fff; font-size:24px; font-weight:bold;">Admit Alert</span>
</td></tr>
<tr><td style="background:#fff; padding:20px;">

<p style="font-size:16pt; font-weight:bold; margin:0 0 10px;">Committed Admit Alert / Travel Details</p>

<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse; border-color:#ccc; width:100%; font-size:12pt;">
  <tr style="border-bottom:2px solid #000;"><td colspan="2" style="font-weight:bold; font-size:12pt;">Patient Info</td></tr>
  <tr><td style="width:40%;">Patient name:</td><td>{{patient_name}}</td></tr>
  <tr><td>Home State:</td><td>{{state}}</td></tr>
  <tr><td>Insurance Provider:</td><td>{{insurance_provider}}</td></tr>
  <tr><td>Member ID:<br>Rx Bin:<br>Rx Group:<br>Rx PCN:</td><td>{{member_id}}<br>{{rx_bin}}<br>{{rx_group}}<br>{{rx_pcn}}</td></tr>
  <tr><td>Gender:</td><td>{{gender}}</td></tr>
  <tr><td>Date of birth:</td><td>{{date_of_birth}}</td></tr>
  <tr><td>DOC / MH:</td><td>{{doc_or_mh}}</td></tr>
  <tr><td>Level of care:</td><td>{{projected_loc}}</td></tr>
  <tr><td>Medical Conditions:</td><td>{{medical_conditions}}</td></tr>
  <tr><td>Medications:</td><td>{{medications}}</td></tr>
  <tr><td>Psych Diagnosis:</td><td>{{psych_diagnosis}}</td></tr>
  <tr><td>Committed length of stay:</td><td>{{los}}</td></tr>
  <tr><td>How is Pt. remaining insured:</td><td>{{how_is_pt_insured}}</td></tr>
  <tr><td>Special Notes:</td><td>{{special_notes}}</td></tr>
  <tr><td colspan="2">&nbsp;</td></tr>
  <tr style="border-bottom:2px solid #000;"><td colspan="2" style="font-weight:bold;">Travel Details</td></tr>
  <tr><td>Travel Type:</td><td>{{travel_type}}</td></tr>
  <tr><td>Travel Notes:</td><td>{{travel_notes}}</td></tr>
  <tr><td>Flight Number(s):</td><td>{{flight_numbers}}</td></tr>
  <tr><td>Departure Date/Time:</td><td>{{departure_date_time}}</td></tr>
  <tr><td>Arrival Date/Time:</td><td>{{arrival_date_time}}</td></tr>
  <tr><td>Flight Route:</td><td>{{flight_route}}</td></tr>
  <tr><td>Flight Confirmation #:</td><td>{{confirmation_number}}</td></tr>
  <tr><td>Pt. Description:<br>Guest Phone Number:</td><td>{{description}}<br>{{phone}}</td></tr>
  <tr><td>Lead Source:</td><td>{{lead_source}}<br>{{inbound_referral_organization}}</td></tr>
</table>

</td></tr>
<tr><td style="background:#000; height:5px;"></td></tr>
</table>
"""


TEMPLATES = [
    ("welcome_letter", WELCOME_LETTER_SUBJECT, WELCOME_LETTER_HTML),
    ("admin_alert",   ADMIN_ALERT_SUBJECT,   ADMIN_ALERT_HTML),
]


# ─── Seed logic ──────────────────────────────────────────────────────────

def seed_flagler_templates(db: Session, force: bool = False) -> dict:
    """Insert (or update with --force) Flagler's email templates. Returns counts."""
    org = find_flagler_org(db)

    inserted = 0
    updated = 0
    skipped = 0

    for ttype, subject, body in TEMPLATES:
        existing = db.query(CRMEmailTemplate).filter(
            CRMEmailTemplate.organization_id == org.id,
            CRMEmailTemplate.template_type == ttype,
            CRMEmailTemplate.facility_name == None,  # org default — applies to all Flagler facilities
        ).first()

        if existing is None:
            db.add(CRMEmailTemplate(
                organization_id=org.id,
                template_type=ttype,
                facility_name=None,
                subject=subject,
                body_html=body,
                is_active=True,
            ))
            inserted += 1
            logger.info(f"Inserted {ttype} template for {org.name}")
        elif force:
            existing.subject = subject
            existing.body_html = body
            existing.is_active = True
            updated += 1
            logger.info(f"Updated {ttype} template for {org.name} (--force)")
        else:
            skipped += 1
            logger.info(f"Skipping {ttype} (already exists; pass --force to overwrite)")

    db.commit()

    # Surface configuration gaps so the operator knows what to set next.
    settings = org.settings or {}
    facility_email = (settings.get("crm") or {}).get("facility_contact_email")
    if not facility_email:
        logger.warning(
            f"⚠ {org.name} has no `crm.facility_contact_email` set in settings. "
            "Admin alerts will be skipped on admit until this is configured. "
            "Set via CRM Settings → Organization Settings → Facility Contact Email."
        )

    return {
        "org_id": org.id,
        "org_name": org.name,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "facility_contact_email_configured": bool(facility_email),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Flagler email templates.")
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite subject/body of existing templates (default: skip if present).",
    )
    args = parser.parse_args()

    db: Session = SessionLocal()
    try:
        result = seed_flagler_templates(db, force=args.force)
        logger.info(f"Seed complete: {result}")
        return 0
    except Exception as e:
        logger.error(f"Seed failed: {e}")
        db.rollback()
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
