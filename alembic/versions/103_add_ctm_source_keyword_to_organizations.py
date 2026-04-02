"""Add ctm_source_keyword to organizations

Revision ID: 103_add_ctm_source_keyword
Revises: 102_add_lead_source_mappings_and_saved_views
Create Date: 2026-04-01

Adds ctm_source_keyword column so SaaS orgs can see their own CTM dashboard data.
The keyword is matched against LOWER(source) in call_level_data.
"""
from alembic import op
import sqlalchemy as sa

revision = "103_add_ctm_source_keyword"
down_revision = "101_add_prospector_folders_and_custom_columns"
branch_labels = None
depends_on = None


def upgrade():
    # Add column
    op.add_column(
        "organizations",
        sa.Column("ctm_source_keyword", sa.String(100), nullable=True),
    )

    # Seed known SaaS clients
    op.execute("""
        UPDATE organizations SET ctm_source_keyword = 'flagler'
        WHERE id = 'cf436d1f-fe96-4a84-a15e-7530d8eb6b90';
    """)
    op.execute("""
        UPDATE organizations SET ctm_source_keyword = 'wellness haven'
        WHERE id = 'f5229620-1c68-41fc-9b33-2a0ab328bdeb';
    """)
    op.execute("""
        UPDATE organizations SET ctm_source_keyword = 'quadrant'
        WHERE id = '054b0798-cc0d-4797-a558-bb099662255c';
    """)


def downgrade():
    op.drop_column("organizations", "ctm_source_keyword")
