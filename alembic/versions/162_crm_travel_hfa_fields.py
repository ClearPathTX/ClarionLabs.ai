"""Add travel and HFA fields to crm_enhancement.

New columns for Salesforce-parity Travel section:
guest_phone, travel_description, website_booked_on, travel_close_date,
confirmation_number, ct_paid_for_travel, booked_date, travel_cost,
promissory_note, travel_admit_alert.

Revision ID: 162_crm_travel_hfa_fields
Revises: 162_pre_screen_expansion
"""

from alembic import op
import sqlalchemy as sa

revision = "162_crm_travel_hfa_fields"
down_revision = "162_pre_screen_expansion"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = {c["name"] for c in insp.get_columns("crm_enhancement")}

    new_columns = [
        ("guest_phone", sa.String(50)),
        ("travel_description", sa.Text()),
        ("website_booked_on", sa.String(255)),
        ("travel_close_date", sa.DateTime()),
        ("confirmation_number", sa.String(100)),
        ("ct_paid_for_travel", sa.Boolean()),
        ("booked_date", sa.DateTime()),
        ("travel_cost", sa.Numeric(12, 2)),
        ("promissory_note", sa.Text()),
        ("travel_admit_alert", sa.Boolean()),
    ]

    for col_name, col_type in new_columns:
        if col_name not in existing:
            op.add_column("crm_enhancement", sa.Column(col_name, col_type, nullable=True))


def downgrade():
    columns = [
        "guest_phone",
        "travel_description",
        "website_booked_on",
        "travel_close_date",
        "confirmation_number",
        "ct_paid_for_travel",
        "booked_date",
        "travel_cost",
        "promissory_note",
        "travel_admit_alert",
    ]
    for col_name in columns:
        op.drop_column("crm_enhancement", col_name)
