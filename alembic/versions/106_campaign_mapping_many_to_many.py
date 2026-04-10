"""Change campaign mapping from one-to-one to many-to-many

Revision ID: 106_campaign_mapping_many_to_many
Revises: 105_add_lead_source_campaign_mappings
Create Date: 2026-04-09

One lead source can map to multiple campaigns. Change unique constraint
from (org_id, source_value) to (org_id, source_value, campaign_id).
"""
from alembic import op

revision = "106_campaign_mapping_many_to_many"
down_revision = "105_add_lead_source_campaign_mappings"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("uq_org_lead_source_campaign_mapping", "organization_lead_source_campaign_mappings", type_="unique")
    op.create_unique_constraint(
        "uq_org_lead_source_campaign_mapping",
        "organization_lead_source_campaign_mappings",
        ["organization_id", "source_value", "campaign_id"],
    )


def downgrade():
    op.drop_constraint("uq_org_lead_source_campaign_mapping", "organization_lead_source_campaign_mappings", type_="unique")
    op.create_unique_constraint(
        "uq_org_lead_source_campaign_mapping",
        "organization_lead_source_campaign_mappings",
        ["organization_id", "source_value"],
    )
