"""
CRM Email Template Service — render and send per-org, per-facility email templates.

Maps CRMEnhancement (lead) fields to Salesforce-style {{placeholder}} variables.
Templates are stored in crm_email_templates with optional per-facility overrides.

Usage:
    from app.services.crm_email_template_service import render_and_send_template
    render_and_send_template(db, lead, "welcome_letter")
    render_and_send_template(db, lead, "admin_alert", facility_email="intake@facility.com")
"""

import re
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CRMEmailTemplate, CRMEnhancement


# ─── Salesforce merge field → CRMEnhancement attribute mapping ───────────
# Keys are the {{placeholder}} names used in templates.  Values are either
# a direct attribute name or a callable (lead) → str.

def _patient_name(lead):
    return lead.contact_name or lead.patient_name or "Patient"

def _first_name_last_initial(lead):
    name = lead.contact_name or lead.patient_name or ""
    parts = name.strip().split()
    if len(parts) >= 2:
        return f"{parts[0]} {parts[-1][0]}."
    return name

def _arrival_date_time(lead):
    val = (
        getattr(lead, "arrival_datetime", None)
        or getattr(lead, "projected_admit_datetime", None)
    )
    if val is None:
        return "TBD"
    if hasattr(val, "strftime"):
        return val.strftime("%B %d, %Y at %I:%M %p")
    return str(val)

def _departure_date_time(lead):
    val = getattr(lead, "departure_datetime", None)
    if val is None:
        return "TBD"
    if hasattr(val, "strftime"):
        return val.strftime("%B %d, %Y at %I:%M %p")
    return str(val)

def _safe(lead, attr, default=""):
    val = getattr(lead, attr, None)
    return str(val) if val else default


def _date_of_birth(lead):
    val = getattr(lead, "patient_dob", None)
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%m/%d/%Y")
    return str(val)


FIELD_MAP = {
    # Patient Info — column names verified against CRMEnhancement model
    "patient_name":          _patient_name,
    "first_name_last_initial": _first_name_last_initial,
    "name":                  _patient_name,
    "state":                 lambda l: _safe(l, "contact_state") or _safe(l, "state"),
    "home_state":            lambda l: _safe(l, "contact_state") or _safe(l, "state"),
    "gender":                lambda l: _safe(l, "patient_gender"),
    "date_of_birth":         _date_of_birth,
    "birthdate":             _date_of_birth,
    "phone":                 lambda l: _safe(l, "guest_phone") or _safe(l, "contact_phone"),
    "mobile":                lambda l: _safe(l, "guest_phone") or _safe(l, "contact_phone"),
    "email":                 lambda l: _safe(l, "contact_email"),
    "description":           lambda l: _safe(l, "appearance_description") or _safe(l, "travel_description") or _safe(l, "call_note"),

    # Insurance
    "insurance_provider":    lambda l: _safe(l, "insurance_name") or _safe(l, "insurance_picklist"),
    "member_id":             lambda l: _safe(l, "policy_number"),
    "rx_bin":                lambda l: _safe(l, "rx_bin"),
    "rx_group":              lambda l: _safe(l, "rx_group"),
    "rx_pcn":                lambda l: _safe(l, "rx_pcn"),
    "how_is_pt_insured":     lambda l: _safe(l, "how_pt_remaining_insured"),

    # Clinical
    "doc_or_mh":             lambda l: _safe(l, "sa_or_mh") or _safe(l, "substance_usage"),
    "projected_loc":         lambda l: _safe(l, "projected_loc") or _safe(l, "desired_loc"),
    "medical_conditions":    lambda l: _safe(l, "medical_issues"),
    "medications":           lambda l: _safe(l, "current_medications"),
    "psych_diagnosis":       lambda l: _safe(l, "psych_issues"),
    "los":                   lambda l: _safe(l, "committed_length_of_stay"),
    "special_notes":         lambda l: _safe(l, "special_notes"),

    # Travel
    "travel_type":           lambda l: _safe(l, "travel_type"),
    "travel_notes":          lambda l: _safe(l, "travel_notes"),
    "flight_numbers":        lambda l: _safe(l, "flight_number"),
    "departure_date_time":   _departure_date_time,
    "arrival_date_time":     _arrival_date_time,
    "flight_route":          lambda l: _safe(l, "flight_route"),
    "confirmation_number":   lambda l: _safe(l, "flight_confirmation") or _safe(l, "confirmation_number"),

    # Lead Source
    "lead_source":           lambda l: _safe(l, "lead_source"),
    "inbound_referral_organization": lambda l: _safe(l, "referred_by") or _safe(l, "referral_source"),

    # Facility
    "facility_name":         lambda l: _safe(l, "facility_name"),
}

# Regex to find {{placeholder}} and Salesforce-style {!Opportunity.Field__c}
_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")
_SF_MERGE_RE = re.compile(r"\{!Opportunity\.(\w+)\}")


def _normalize_sf_field(sf_field: str) -> str:
    """Convert Salesforce field names to our placeholder keys.

    e.g. 'Insurance_Provider__c' → 'insurance_provider'
         'First_Name_Last_Intiail__c' → 'first_name_last_initial'
    """
    # Strip __c suffix
    name = re.sub(r"__c$", "", sf_field)
    # Convert CamelCase/PascalCase to snake_case
    name = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)
    # Lowercase
    name = name.lower()
    # Fix known typos from the Salesforce templates
    name = name.replace("intiail", "initial")
    return name


def render_template(template_html: str, lead: CRMEnhancement, extra_vars: Optional[dict] = None) -> str:
    """Replace {{placeholder}} and {!Opportunity.Field__c} with lead data.

    extra_vars: additional key/value pairs (e.g. facility_logo_url from org settings)
    that override FIELD_MAP and lead attributes.
    """
    extras = extra_vars or {}

    def _resolve(key: str) -> str:
        # Extra vars take priority (org-level settings like logo_url)
        if key in extras and extras[key]:
            return str(extras[key])
        resolver = FIELD_MAP.get(key)
        if resolver:
            return resolver(lead)
        val = getattr(lead, key, None)
        return str(val) if val else ""

    def _replace_sf(match):
        sf_field = match.group(1)
        key = _normalize_sf_field(sf_field)
        return _resolve(key)

    def _replace_placeholder(match):
        key = match.group(1).lower()
        return _resolve(key)

    # Replace Salesforce-style merge fields first
    result = _SF_MERGE_RE.sub(_replace_sf, template_html)
    # Then our own {{placeholder}} syntax
    result = _PLACEHOLDER_RE.sub(_replace_placeholder, result)
    return result


def render_subject(subject: str, lead: CRMEnhancement) -> str:
    """Replace placeholders in email subject line."""
    return render_template(subject, lead)


def get_template(
    db: Session,
    org_id: str,
    template_type: str,
    facility_name: Optional[str] = None,
) -> Optional[CRMEmailTemplate]:
    """Find the best-matching active template.

    Priority: facility-specific > org default (facility_name=NULL).
    """
    # Try facility-specific first
    if facility_name:
        template = db.query(CRMEmailTemplate).filter(
            CRMEmailTemplate.organization_id == org_id,
            CRMEmailTemplate.template_type == template_type,
            CRMEmailTemplate.facility_name == facility_name,
            CRMEmailTemplate.is_active == True,
        ).first()
        if template:
            return template

    # Fall back to org default
    return db.query(CRMEmailTemplate).filter(
        CRMEmailTemplate.organization_id == org_id,
        CRMEmailTemplate.template_type == template_type,
        CRMEmailTemplate.facility_name == None,
        CRMEmailTemplate.is_active == True,
    ).first()


def render_and_send_template(
    db: Session,
    lead: CRMEnhancement,
    template_type: str,
    to_email: Optional[str],
    facility_name: Optional[str] = None,
) -> bool:
    """Find template, render it, and send via email service.

    Returns True on success, False on failure or missing template/recipient.
    """
    if not to_email:
        logger.debug(f"Skipping {template_type}: no recipient email provided for lead {lead.id}")
        return False

    org_id = lead.organization_id
    if not org_id:
        logger.warning(f"Cannot send {template_type}: lead {lead.id} has no org_id")
        return False

    template = get_template(db, org_id, template_type, facility_name)
    if not template:
        logger.info(f"No {template_type} template for org {org_id}, facility={facility_name}")
        return False

    # Resolve org-level variables (logo, etc.) that don't live on the lead
    extra_vars: dict = {}
    try:
        from app.models.sqlalchemy_models import Organization
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            settings = org.settings or {}
            logo = settings.get("branding", {}).get("logo_url")
            if logo:
                extra_vars["facility_logo_url"] = logo
    except Exception:
        pass

    rendered_html = render_template(template.body_html, lead, extra_vars=extra_vars)
    rendered_subject = render_subject(template.subject, lead)

    try:
        from app.services.email_service import email_service
        return email_service.send_email(
            to_email=to_email,
            subject=rendered_subject,
            body_html=rendered_html,
            body_text=None,
        )
    except Exception as e:
        logger.error(f"Failed to send {template_type} email to {to_email}: {e}")
        return False


# ─── Admit trigger orchestration ─────────────────────────────────────────

def _resolve_facility_contact_email(org_settings: dict, facility_name: Optional[str]) -> Optional[str]:
    """Pick the right admin-alert inbox for the lead's facility.

    Multi-facility orgs populate crm.facility_contact_emails (a {facility_name:
    email} map). Single-facility orgs use crm.facility_contact_email. The
    per-facility entry wins when present; otherwise we fall back to the
    legacy single value so existing orgs keep working without migration.
    """
    crm = (org_settings or {}).get("crm", {})
    per_facility = crm.get("facility_contact_emails") or {}
    if facility_name and isinstance(per_facility, dict):
        email = per_facility.get(facility_name)
        if email:
            return email
    return crm.get("facility_contact_email") or None


def dispatch_admit_emails(db: Session, lead: CRMEnhancement) -> list[dict]:
    """Fire every admit-triggered email and report what happened.

    Returns a list of dicts: ``{template_type, recipient, success, error}``.
    Callers persist these as system notes on the lead timeline so failures
    are visible in the UI instead of silently logged.

    Honours patient_email_opt_in, ec1_email_opt_in, ec2_email_opt_in. Routes
    the admin alert via _resolve_facility_contact_email.
    """
    from app.models.sqlalchemy_models import Organization

    facility = lead.facility_name
    results: list[dict] = []

    def _attempt(template_type: str, recipient: Optional[str]) -> None:
        if not recipient:
            return
        try:
            ok = render_and_send_template(db, lead, template_type, recipient, facility)
            results.append({
                "template_type": template_type,
                "recipient": recipient,
                "success": bool(ok),
                "error": None if ok else "send returned False",
            })
        except Exception as exc:
            results.append({
                "template_type": template_type,
                "recipient": recipient,
                "success": False,
                "error": str(exc),
            })

    # ── Welcome letter → patient ─────────────────────────────────────────
    if getattr(lead, "patient_email_opt_in", True):
        _attempt("welcome_letter", getattr(lead, "contact_email", None))

    # ── Welcome letter → emergency contacts (each gated by its own opt-in) ─
    if getattr(lead, "ec1_email_opt_in", True):
        _attempt("welcome_letter", getattr(lead, "ec1_email", None))
    if getattr(lead, "ec2_email_opt_in", True):
        _attempt("welcome_letter", getattr(lead, "ec2_email", None))

    # ── Admin alert → facility inbox (per-facility lookup w/ fallback) ───
    org_id = lead.organization_id
    if org_id:
        try:
            org = db.query(Organization).filter(Organization.id == org_id).first()
            settings = (org.settings if org else {}) or {}
        except Exception:
            settings = {}
        admin_recipient = _resolve_facility_contact_email(settings, facility)
        _attempt("admin_alert", admin_recipient)

    return results


# ─── Default template HTML ───────────────────────────────────────────────
# Converted from Flagler's Salesforce templates with {!Opportunity.X__c}
# replaced by {{placeholder}} variables.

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

ADMIN_ALERT_HTML = """\
<table border="0" width="600" cellspacing="0" cellpadding="0" align="center" style="font-family: Arial, sans-serif; font-size: 12pt;">
<tr><td style="background: #000; padding: 15px; text-align: center;">
  <span style="color: #fff; font-size: 24px; font-weight: bold;">Admit Alert</span>
</td></tr>
<tr><td style="background: #fff; padding: 20px;">
<p style="font-size: 16pt; font-weight: bold;">Committed Admit Alert / Travel Details</p>
<table border="1" cellspacing="0" cellpadding="6" style="border-collapse: collapse; border-color: #ccc; width: 100%; font-size: 12pt;">
<tr style="border-bottom: 2px solid #000;"><td colspan="2" style="font-weight: bold; font-size: 12pt;">Patient Info</td></tr>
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
<tr style="border-bottom: 2px solid #000;"><td colspan="2" style="font-weight: bold;">Travel Details</td></tr>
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
<tr><td style="background: #000; height: 5px;"></td></tr>
</table>
"""


def seed_default_templates(db: Session, org_id: str) -> int:
    """Seed welcome_letter and admin_alert templates for an org. Idempotent."""
    inserted = 0
    for ttype, subject, body in [
        ("welcome_letter", "Welcome to {{facility_name}} — your arrival details", WELCOME_LETTER_HTML),
        ("admin_alert", "Admit Alert: {{patient_name}} — {{arrival_date_time}}", ADMIN_ALERT_HTML),
    ]:
        exists = db.query(CRMEmailTemplate).filter(
            CRMEmailTemplate.organization_id == org_id,
            CRMEmailTemplate.template_type == ttype,
            CRMEmailTemplate.facility_name == None,
        ).first()
        if not exists:
            db.add(CRMEmailTemplate(
                organization_id=org_id,
                template_type=ttype,
                facility_name=None,
                subject=subject,
                body_html=body,
                is_active=True,
            ))
            inserted += 1

    if inserted:
        db.commit()
        logger.info(f"Seeded {inserted} email template(s) for org {org_id}")
    return inserted
