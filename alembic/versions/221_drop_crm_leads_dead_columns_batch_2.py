"""Drop dead columns from crm_enhancement — batch 2 (Epic 13 Phase 2.9c).

Drops 17 per-facility `admit_alert_*` boolean columns from `crm_enhancement`.
These are the deferred-from-batch-1 columns called out in migration 220's
docstring.

Each column dropped meets the same three criteria as batch 1:

- Singleton `false` for all 866,127 rows on local prod-clone — zero `true`
  values, zero NULLs. The boolean has held one bit of zero entropy since
  the JSONB retirement migration.
- The legacy `admit_alert_<facility>` per-facility booleans were retired
  by migration 096_facility_flags_jsonb in favour of the
  `facility_admit_alerts` JSONB column on `crm_enhancement`. The model comment
  at sqlalchemy_models.py:449 confirms: "Admit alert flags — stored in
  facility_admit_alerts JSONB (boolean columns retired, still in DB)".
- 0 INSERT/UPDATE/SELECT references against `crm_enhancement.admit_alert_<...>`
  in `app/` or `Front_End_UI/clearpath-ui/src/`. Existing references hit
  the same-named columns on `power_dialer_leads` (via
  `powerDialerLeadsApi.ts` + `power_dialer_schemas.py`) or use the
  JSONB column (`leads.py:1578-1583` writes `facility_admit_alerts`).
  Those references are unaffected — the column is dropped from
  `crm_enhancement` only; `power_dialer_leads.admit_alert_*` remains intact.

The `admit_alert_facility` VARCHAR is NOT dropped — it is still actively
read/written by CRM (`leads.py`, `LeadDetailSalesforce.tsx:1212`,
`DetailSections.tsx:364`, `crmApi.ts:382`, `schemas.py:255/501`).

Columns dropped (17 total):
  - admit_alert_bright_mission
  - admit_alert_flagler
  - admit_alert_forward_recovery
  - admit_alert_golden_road
  - admit_alert_maple_moon
  - admit_alert_mindfree
  - admit_alert_momentous
  - admit_alert_nectar
  - admit_alert_new_beginnings
  - admit_alert_pathways
  - admit_alert_prism
  - admit_alert_quest2recovery
  - admit_alert_quest_bh
  - admit_alert_simonds
  - admit_alert_spark_to_recovery
  - admit_alert_wellness_haven
  - admit_alert_west_hollywood

Revision ID: 221_drop_crm_leads_dead_columns_batch_2
Revises: 220_drop_crm_leads_dead_columns_batch_1
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "221_drop_crm_leads_dead_columns_batch_2"
down_revision: Union[str, None] = "220_drop_crm_leads_dead_columns_batch_1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (column_name, type-for-downgrade, nullable-for-downgrade)
# Downgrade re-adds as plain nullable Booleans — the original data was
# already singleton `false`, so we don't bother with a server_default.
_COLUMNS_TO_DROP = (
    ("admit_alert_bright_mission", sa.Boolean(), True),
    ("admit_alert_flagler", sa.Boolean(), True),
    ("admit_alert_forward_recovery", sa.Boolean(), True),
    ("admit_alert_golden_road", sa.Boolean(), True),
    ("admit_alert_maple_moon", sa.Boolean(), True),
    ("admit_alert_mindfree", sa.Boolean(), True),
    ("admit_alert_momentous", sa.Boolean(), True),
    ("admit_alert_nectar", sa.Boolean(), True),
    ("admit_alert_new_beginnings", sa.Boolean(), True),
    ("admit_alert_pathways", sa.Boolean(), True),
    ("admit_alert_prism", sa.Boolean(), True),
    ("admit_alert_quest2recovery", sa.Boolean(), True),
    ("admit_alert_quest_bh", sa.Boolean(), True),
    ("admit_alert_simonds", sa.Boolean(), True),
    ("admit_alert_spark_to_recovery", sa.Boolean(), True),
    ("admit_alert_wellness_haven", sa.Boolean(), True),
    ("admit_alert_west_hollywood", sa.Boolean(), True),
)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_enhancement" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_enhancement")}
    for col_name, _type, _nullable in _COLUMNS_TO_DROP:
        if col_name in existing_columns:
            op.drop_column("crm_enhancement", col_name)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_enhancement" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_enhancement")}
    for col_name, col_type, nullable in reversed(_COLUMNS_TO_DROP):
        if col_name not in existing_columns:
            op.add_column(
                "crm_enhancement",
                sa.Column(col_name, col_type, nullable=nullable),
            )
