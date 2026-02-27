"""Merge 3 migration heads into single head

Merges:
- 049_add_template_type (message_templates branch)
- 055_add_google_ads_discovery_columns (google ads branch)
- 056_add_fb_messenger_fields (main branch)

Revision ID: 057_merge_all_heads
Revises: 049_add_template_type, 055_add_google_ads_discovery_columns, 056_add_fb_messenger_fields
Create Date: 2026-02-24
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "057_merge_all_heads"
down_revision = (
    "049_add_template_type",
    "055_add_google_ads_discovery_columns",
    "056_add_fb_messenger_fields",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
