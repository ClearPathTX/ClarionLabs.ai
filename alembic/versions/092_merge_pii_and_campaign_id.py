"""Merge PII encryption branch with campaign_id branch.

Two branches diverged from 084:
  - 085_add_campaign_id_to_conversion_actions (standalone)
  - 085_encrypt_pii_ben_tables → ... → 091_grant_app_user_all_tables

This migration merges them into a single head.

Revision ID: 092_merge_pii_and_campaign_id
Revises: 085_add_campaign_id_to_conversion_actions, 091_grant_app_user_all_tables
Create Date: 2026-03-19
"""

revision = '092_merge_pii_and_campaign_id'
down_revision = ('085_add_campaign_id_to_conversion_actions', '091_grant_app_user_all_tables')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
