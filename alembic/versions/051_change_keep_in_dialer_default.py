"""Change keep_in_dialer default from true to false

Revision ID: 051_change_keep_in_dialer_default
Revises: 050_add_saas_user_columns
Create Date: 2026-02-19

New leads should not be added to the dialer queue by default.
Only leads matching specific rules (Ambetter/Oscar insurance, or
Salesforce "Attempted Contact" on 24h+ leads) get keep_in_dialer=true.

This only changes the DEFAULT for new rows. Existing leads are unaffected.
"""
from alembic import op


# revision identifiers
revision = "051_change_keep_in_dialer_default"
down_revision = "050_add_saas_user_columns"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "power_dialer_leads",
        "keep_in_dialer",
        server_default="false",
    )


def downgrade():
    op.alter_column(
        "power_dialer_leads",
        "keep_in_dialer",
        server_default="true",
    )
