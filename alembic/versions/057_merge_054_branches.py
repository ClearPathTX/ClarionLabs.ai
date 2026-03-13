"""Merge 054 branches: google ads discovery + fb messenger

Revision ID: 057_merge_054_branches
Revises: 055_add_google_ads_discovery_columns, 056_add_fb_messenger_fields
Create Date: 2026-02-24

Merges two branches that both forked from 054:
- 055_add_google_ads_discovery_columns (google ads account metadata)
- 055_add_full_name_search_index -> 056_add_fb_messenger_fields (lead search + messenger)
"""

revision = "057_merge_054_branches"
down_revision = ("055_add_google_ads_discovery_columns", "056_add_fb_messenger_fields")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
