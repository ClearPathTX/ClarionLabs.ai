"""
Seed the 4 time-aware welcome message templates into the message_templates table.

Usage:
    python scripts/seed_welcome_templates.py

Safe to re-run — skips templates that already exist by template_type.
"""
import sys
import os

sys.path.insert(0, os.path.realpath(os.path.join(os.path.dirname(__file__), '..')))

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import MessageTemplate

DEFAULT_ORG_ID = "00000000-0000-4000-a000-000000000001"

TEMPLATES = [
    {
        "name": "Business Hours Welcome",
        "template_type": "business_hours",
        "content": (
            "Hey, this is {facility_name} \u2014 we saw you submitted a form. "
            "A live representative will reach out to you shortly."
        ),
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "After-Hours Weekday Welcome",
        "template_type": "after_hours_weekday",
        "content": (
            "Hi {first_name}, I'm with {facility_name}. I just saw your form come through "
            "and wanted to reach out.\n\n"
            "We're outside of calling hours right now, but I'll be giving you a call "
            "tomorrow to talk through your options and answer any questions.\n\n"
            "What would be the best time to call you? (Morning, Afternoon, Evening)\n\n"
            "If there's anything you want to share before then, you can text me here anytime \U0001f90d"
        ),
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "Friday/Weekend Welcome",
        "template_type": "friday_weekend",
        "content": (
            "Hi {first_name}, I'm with {facility_name}. I just received your form "
            "and wanted to reach out right away.\n\n"
            "We're outside of office hours for the weekend, but I'll be calling you on "
            "Monday to go over your options and help you figure out next steps.\n\n"
            "What time on Monday would be best for a quick call \u2014 morning, afternoon, or evening?\n\n"
            "If there's anything you want to share before then, you can text me here anytime \U0001f90d"
        ),
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "Salesforce Rep Outreach",
        "template_type": "salesforce_button",
        "content": (
            "Hey, thank you for reaching out to {facility_name} and taking the first step "
            "toward your recovery. That takes real courage, and we're honored you contacted us.\n\n"
            "Our team is available Monday\u2013Friday, 10 AM\u20136 PM EST. One of our admissions "
            "specialists will try calling soon. Is there a best time to reach you?\n\n"
            "You can reply to this message anytime, and someone will follow up shortly. "
            "We're here to help."
        ),
        "is_active": True,
        "priority": 20,
    },
]


def seed_templates():
    db = SessionLocal()
    try:
        created = 0
        skipped = 0

        for tmpl in TEMPLATES:
            existing = (
                db.query(MessageTemplate)
                .filter(
                    MessageTemplate.template_type == tmpl["template_type"],
                    MessageTemplate.organization_id == DEFAULT_ORG_ID,
                )
                .first()
            )
            if existing:
                print(f"  SKIP  {tmpl['name']} (already exists, id={existing.id})")
                skipped += 1
                continue

            record = MessageTemplate(
                organization_id=DEFAULT_ORG_ID,
                name=tmpl["name"],
                template_type=tmpl["template_type"],
                content=tmpl["content"],
                is_active=tmpl["is_active"],
                priority=tmpl["priority"],
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            print(f"  ADD   {tmpl['name']} (id={record.id})")
            created += 1

        print(f"\nDone: {created} created, {skipped} skipped")

    finally:
        db.close()


if __name__ == "__main__":
    seed_templates()
