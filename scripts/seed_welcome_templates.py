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
            "Hey {first_name}, this is Sarah with the Admissions Center \u2014 we received your request. "
            "You're not alone in this, and we can help today. "
            "A live representative will be calling you shortly. "
            "If texting is easier right now, just reply here."
        ),
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "After-Hours Weekday Welcome",
        "template_type": "after_hours_weekday",
        "content": (
            "Hey {first_name}, this is Sarah with the Admissions Center \u2014 we received your request. "
            "You're not alone in this, and we can help.\n\n"
            "We're outside of calling hours right now, but I'll be giving you a call "
            "tomorrow to talk through your options and answer any questions.\n\n"
            "What would be the best time to call you? (Morning, Afternoon, Evening)\n\n"
            "If texting is easier right now, just reply here."
        ),
        "is_active": True,
        "priority": 10,
    },
    {
        "name": "Friday/Weekend Welcome",
        "template_type": "friday_weekend",
        "content": (
            "Hey {first_name}, this is Sarah with the Admissions Center \u2014 we received your request. "
            "You're not alone in this, and we can help.\n\n"
            "We're outside of office hours for the weekend, but I'll be calling you on "
            "Monday to go over your options and help you figure out next steps.\n\n"
            "What time on Monday would be best for a quick call \u2014 morning, afternoon, or evening?\n\n"
            "If texting is easier right now, just reply here."
        ),
        "is_active": True,
        "priority": 10,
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
