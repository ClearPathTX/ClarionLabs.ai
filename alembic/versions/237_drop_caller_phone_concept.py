"""Drop the vestigial caller_phone field-mapping concept.

`caller_phone` was a STANDARD_FIELD_CONCEPTS entry users could map a
Salesforce field to (with a "same as Phone" toggle), but nothing ever
consumed it: OrgSFContext only loads lead_status / lead_source /
opp_stage / opp_lead_source, there is no caller_phone column-expression
helper, and no query / synth report / analyst / worker ever read it. The
phone matching it claimed to power is done independently (PowerDialerLead
phone lookups, phone-hash matching, raw CTM tracking-number joins).

The concept has been removed from the constants, the field-mapping API
(incl. the same_as_phone path), the auto-map seed, and the frontend
wizard. This migration nulls out any orphaned rows that were mapped to
the now-invalid concept so the field-mapping completeness checks and the
analyst's field_coverage signal don't see a dangling concept.

NOTE: this only touches the `mapped_to_standard` *concept* pointer on
organization_salesforce_fields. The unrelated `call_level_data.caller_phone`
column (real CTM caller phone) and `caller_phone_hash` are untouched.

Idempotent: a conditional UPDATE; re-running is a no-op once rows are cleared.

Revision ID: 237_drop_caller_phone_concept
Revises: 236_create_kpi_threshold_overrides
Create Date: 2026-05-30
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "237_drop_caller_phone_concept"
down_revision: Union[str, None] = "236_create_kpi_threshold_overrides"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            UPDATE organization_salesforce_fields
               SET mapped_to_standard = NULL,
                   is_auto_mapped = FALSE,
                   mapping_confidence = NULL
             WHERE mapped_to_standard = 'caller_phone'
            """
        )
    )


def downgrade() -> None:
    # No-op: the original caller_phone mappings can't be reconstructed, and
    # the concept no longer exists in the application. Leaving the cleared
    # rows as-is is the correct downgrade state.
    pass
