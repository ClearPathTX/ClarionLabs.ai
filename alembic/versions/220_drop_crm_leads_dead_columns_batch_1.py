"""Drop dead columns from crm_enhancement — batch 1 (Epic 13 Phase 2.9c).

Drops 16 columns from crm_enhancement identified as dead by the Phase 2.9b
audit (docs/crm-leads-column-audit.md) and re-verified via grep + DB
state on commit 53b6aeb8 (the feature/multi-facility-epic HEAD at the
time this migration was authored).

Each column dropped meets ALL THREE criteria:
- 0 non-NULL values on `subscriber_ssn_encrypted` (0 rows) OR singleton
  `false` for all 866K rows on the `live_vob_*` per-facility flags.
- 0 INSERT/UPDATE/SELECT references against `crm_enhancement` in `app/` or
  `Front_End_UI/clearpath-ui/src/` at commit 53b6aeb8. (The
  `live_vob_*` column names also exist on `power_dialer_leads` and
  ARE referenced there — those references are unaffected by this
  migration because the column is dropped from `crm_enhancement` only.)
- The legacy `live_vob_*` per-facility booleans were explicitly
  retired by migration 096_facility_flags_jsonb in favour of the
  `facility_vob_flags` JSONB column on `crm_enhancement`. Migration 096's
  docstring states the old columns "are kept for backward
  compatibility during rollout" — this migration completes that
  retirement on the `crm_enhancement` side.

Columns dropped (16 total):
  - subscriber_ssn_encrypted    (definitely_dead per audit; 0 rows;
                                 only ref is in the audit-redaction
                                 SENSITIVE_FIELDS set, kept as a
                                 future-proof entry)
  - live_vob_bright_mission     (singleton `false`; retired by 096)
  - live_vob_flagler            (singleton `false`; retired by 096)
  - live_vob_forward_recovery   (singleton `false`; retired by 096)
  - live_vob_golden_road        (singleton `false`; retired by 096)
  - live_vob_maple_moon         (singleton `false`; retired by 096)
  - live_vob_momentous          (singleton `false`; retired by 096)
  - live_vob_nectar             (singleton `false`; retired by 096)
  - live_vob_new_beginnings     (singleton `false`; retired by 096)
  - live_vob_pathways           (singleton `false`; retired by 096)
  - live_vob_prism              (singleton `false`; retired by 096)
  - live_vob_quest2recovery     (singleton `false`; retired by 096)
  - live_vob_quest_bh           (singleton `false`; retired by 096)
  - live_vob_simonds            (singleton `false`; retired by 096)
  - live_vob_spark_to_recovery  (singleton `false`; retired by 096)
  - live_vob_wellness_haven     (singleton `false`; retired by 096)

Not in scope for batch 1 (deferred to batch 2):
  - `admit_alert_<facility>` per-facility booleans (17 cols). Same
    retirement story as `live_vob_*` but holding for a second PR so
    each batch ships independently verifiable.
  - The 100+ other `maybe_dead` columns from the audit — most have
    non-trivial code references (wide SELECT projections, Pydantic
    schemas) that need per-column triage.

Revision ID: 220_drop_crm_leads_dead_columns_batch_1
Revises: 219_extend_rls_with_facility_filter
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "220_drop_crm_leads_dead_columns_batch_1"
down_revision: Union[str, None] = "219_extend_rls_with_facility_filter"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (column_name, type-for-downgrade, nullable-for-downgrade)
# The Boolean columns originally had server_default 'false' but on
# downgrade we re-add them as plain nullable Booleans — the original
# data is gone and there is no application code that reads or writes
# these on `crm_enhancement` (the same-named columns on `power_dialer_leads`
# are untouched by this migration).
_COLUMNS_TO_DROP = (
    ("subscriber_ssn_encrypted", sa.String(255), True),
    ("live_vob_bright_mission", sa.Boolean(), True),
    ("live_vob_flagler", sa.Boolean(), True),
    ("live_vob_forward_recovery", sa.Boolean(), True),
    ("live_vob_golden_road", sa.Boolean(), True),
    ("live_vob_maple_moon", sa.Boolean(), True),
    ("live_vob_momentous", sa.Boolean(), True),
    ("live_vob_nectar", sa.Boolean(), True),
    ("live_vob_new_beginnings", sa.Boolean(), True),
    ("live_vob_pathways", sa.Boolean(), True),
    ("live_vob_prism", sa.Boolean(), True),
    ("live_vob_quest2recovery", sa.Boolean(), True),
    ("live_vob_quest_bh", sa.Boolean(), True),
    ("live_vob_simonds", sa.Boolean(), True),
    ("live_vob_spark_to_recovery", sa.Boolean(), True),
    ("live_vob_wellness_haven", sa.Boolean(), True),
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
    # Re-add columns as nullable. No data backfill — the dropped data is gone.
    for col_name, col_type, nullable in reversed(_COLUMNS_TO_DROP):
        if col_name not in existing_columns:
            op.add_column(
                "crm_enhancement",
                sa.Column(col_name, col_type, nullable=nullable),
            )
