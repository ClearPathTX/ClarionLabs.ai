"""Drop dead columns from crm_leads — batch 3 (Epic 13 Phase 2.9c).

Drops the entire `ec1_*` / `ec2_*` (emergency contact) family from
`crm_leads` — 10 columns total. Audit (docs/crm-leads-column-audit.md)
classifies them as "emergency contact 1/2 — never populated".

Per the Phase 2.9b audit, on the local prod-clone (866,127 rows):

- `ec1_name`, `ec1_phone`, `ec1_email`, `ec1_relationship`,
  `ec2_name`, `ec2_phone`, `ec2_email`, `ec2_relationship` — 0 non-NULL
  rows each. Never populated.
- `ec1_email_opt_in`, `ec2_email_opt_in` — singleton `true` on all 866K
  rows from a server-default that never flipped. Zero application code
  references (audit refs=0).

Code touched alongside this migration (same commit):
- `app/models/sqlalchemy_models.py` — remove the 8 ec1_/ec2_ string Column
  declarations from `CrmLead`. The 2 *_email_opt_in booleans were never
  declared on the CrmLead model (they exist only in the DB).
- `app/routes/crm/leads.py` — remove the welcome-letter EC fan-out at
  lines 1645-1648 that read `lead.ec1_email` / `lead.ec2_email`. Data
  was always None, so the `if ec_email:` branch never fired.
- `app/routes/crm/schemas.py` — remove the 8 ec1_/ec2_ Optional[str]
  fields from the CRM lead create/update input schemas. Pydantic just
  ignores unknown extras, so old clients sending them won't break.

NOT touched (intentional):
- `app/models/sqlalchemy_models.py` PowerDialerLead at lines 2928-2935
  has its own ec1_/ec2_ columns typed as EncryptedString — actively
  used by the power-dialer flow. Untouched.
- `app/models/power_dialer_schemas.py` — Pydantic schemas for the
  PowerDialerLead surface; the same field names there map to
  power_dialer_leads, not crm_leads. Untouched.
- `app/services/audit_service.py:35-38` lists ec1/ec2 field names in
  the SENSITIVE_FIELDS masking set. That set is generic across all
  audit log resources and still applies to power_dialer_leads. Untouched.

Revision ID: 222_drop_crm_leads_dead_columns_batch_3
Revises: 221_drop_crm_leads_dead_columns_batch_2
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "222_drop_crm_leads_dead_columns_batch_3"
down_revision: Union[str, None] = "221_drop_crm_leads_dead_columns_batch_2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (column_name, type-for-downgrade, nullable-for-downgrade)
_COLUMNS_TO_DROP = (
    ("ec1_name", sa.String(255), True),
    ("ec1_phone", sa.String(50), True),
    ("ec1_email", sa.String(255), True),
    ("ec1_relationship", sa.String(100), True),
    ("ec2_name", sa.String(255), True),
    ("ec2_phone", sa.String(50), True),
    ("ec2_email", sa.String(255), True),
    ("ec2_relationship", sa.String(100), True),
    ("ec1_email_opt_in", sa.Boolean(), True),
    ("ec2_email_opt_in", sa.Boolean(), True),
)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_leads")}
    for col_name, _type, _nullable in _COLUMNS_TO_DROP:
        if col_name in existing_columns:
            op.drop_column("crm_leads", col_name)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_leads")}
    for col_name, col_type, nullable in reversed(_COLUMNS_TO_DROP):
        if col_name not in existing_columns:
            op.add_column(
                "crm_leads",
                sa.Column(col_name, col_type, nullable=nullable),
            )
