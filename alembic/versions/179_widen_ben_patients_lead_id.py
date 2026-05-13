"""Widen ben_patients.lead_id from uuid -> varchar(36) so integer-PK lead IDs fit.

Revision ID: 179_widen_ben_patients_lead_id
Revises: 178_add_referred_to_contact_id

Background:
- The ORM model has always declared ben_patients.lead_id as String(36).
- The physical column type in production / local is `uuid` (legacy — table was
  created by Base.metadata.create_all() from an older model version, never via
  Alembic). The two have been out of sync silently for months.
- CRMOpportunity uses UUID PKs, CRMEnhancement uses integer PKs. Running a VOB
  check on a CRMEnhancement-backed lead (the common case) inserts e.g.
  '9930186' which Postgres rejects against a uuid column with
    `invalid input syntax for type uuid: "9930186"`.

Fix: convert the column to varchar(36). uuid values cast cleanly to text, and
both integer-string lead IDs and CRMOpportunity UUIDs fit in 36 chars. The
existing btree index on lead_id is automatically rebuilt by Postgres during
ALTER COLUMN TYPE.

Idempotent — runs only if the column is currently uuid. Safe to re-run.
"""

from alembic import op
import sqlalchemy as sa


revision = "179_widen_ben_patients_lead_id"
down_revision = "178_add_referred_to_contact_id"
branch_labels = None
depends_on = None


def _current_type(conn) -> str | None:
    row = conn.execute(sa.text(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'ben_patients' AND column_name = 'lead_id'"
    )).fetchone()
    return row[0] if row else None


def upgrade():
    conn = op.get_bind()
    current = _current_type(conn)
    if current == "uuid":
        op.execute(
            "ALTER TABLE ben_patients "
            "ALTER COLUMN lead_id TYPE varchar(36) USING lead_id::text"
        )


def downgrade():
    # Reverting to uuid would fail for any rows containing integer-string lead
    # IDs (e.g. '9930186'). Intentionally no-op so we don't corrupt data.
    pass
