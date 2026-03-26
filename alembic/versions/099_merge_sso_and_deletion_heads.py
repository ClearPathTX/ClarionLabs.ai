"""Merge SSO and user deletion migration heads.

Revision ID: 099_merge_sso_and_deletion_heads
Revises: 098_add_sso_fields, 093_add_user_deletion_fields
Create Date: 2026-03-26
"""

revision = '099_merge_sso_and_deletion_heads'
down_revision = ('098_add_sso_fields', '093_add_user_deletion_fields')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
