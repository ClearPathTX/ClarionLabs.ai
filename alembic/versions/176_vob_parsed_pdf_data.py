"""Add parsed_pdf_data JSONB column to crm_vob_records.

Revision ID: 176_vob_parsed_pdf_data
Revises: 175_crm_email_templates

Stores the full parsed output from uploaded billing company VOB PDFs.
Key financial fields are also mapped to existing proper columns for querying.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "176_vob_parsed_pdf_data"
down_revision = "175_crm_email_templates"
branch_labels = None
depends_on = None


def upgrade():
    # Check if column already exists (idempotent)
    conn = op.get_bind()
    result = conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'crm_vob_records' AND column_name = 'parsed_pdf_data'"
    ))
    if result.fetchone() is None:
        op.add_column('crm_vob_records', sa.Column('parsed_pdf_data', JSONB, nullable=True))


def downgrade():
    op.drop_column('crm_vob_records', 'parsed_pdf_data')
