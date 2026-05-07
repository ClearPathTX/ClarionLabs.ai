"""Add VOB workflow fields + secondary subscriber relationship to crm_enhancement.

New lead-level fields for Salesforce-parity VOB section:
rx_bin, rx_pcn, rx_group, vob_pulled_by_user_id, vob_priority,
vob_working, vob_pulled_date, sec_subscriber_relationship.

Revision ID: 161_crm_vob_workflow_fields
Revises: 160_meta_form_created_time
"""

from alembic import op
import sqlalchemy as sa

revision = "161_crm_vob_workflow_fields"
down_revision = "160_meta_form_created_time"
branch_labels = None
depends_on = None


def upgrade():
    existing = sa.inspect(op.get_bind()).get_columns("crm_enhancement")
    existing_names = {c["name"] for c in existing}

    new_columns = [
        ("rx_bin", sa.String(50)),
        ("rx_pcn", sa.String(50)),
        ("rx_group", sa.String(50)),
        ("vob_pulled_by_user_id", sa.Integer()),
        ("vob_priority", sa.String(50)),
        ("vob_working", sa.Boolean()),
        ("vob_pulled_date", sa.DateTime()),
        ("sec_subscriber_relationship", sa.String(100)),
        ("probability", sa.Numeric(5, 2)),
    ]

    for col_name, col_type in new_columns:
        if col_name not in existing_names:
            op.add_column("crm_enhancement", sa.Column(col_name, col_type, nullable=True))


def downgrade():
    for col_name in [
        "rx_bin", "rx_pcn", "rx_group",
        "vob_pulled_by_user_id", "vob_priority",
        "vob_working", "vob_pulled_date",
        "sec_subscriber_relationship",
        "probability",
    ]:
        op.drop_column("crm_enhancement", col_name)
