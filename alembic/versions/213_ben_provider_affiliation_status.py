"""ben_eligibility_checks: provider_affiliation_status + plan_is_hmo_like

Merges the two parallel `212_*` heads on main and adds three columns powering
the HMO/EPO non-affiliated-provider remap on `ben_eligibility_checks`:

- provider_affiliation_status: "affiliated" | "non_affiliated" | NULL
- plan_is_hmo_like: TRUE when insuranceTypeCode in {HM, HN, EP}
- non_affiliated_remap_applied: TRUE when the parser actually remapped
  net="N" financials into the in-network columns

Why: BCBS-TX (and other HMO/EPO payers) returns financial values tagged
inPlanNetworkIndicatorCode="N" along with a "BENEFITS RETURNED BASED ON
NON-AFFILIATED PROVIDER STATUS." note. Because HMO/EPO plans have no real
OON tier, the "N" is a provider-affiliation flag, not a tier flag. The
parser now remaps those values into the IN-network columns so the UI no
longer shows empty INN + populated OON for HMO patients with non-affiliated
providers. These columns drive a UI banner explaining the situation.

Idempotent — uses IF NOT EXISTS checks so CPTS Backend (sharing this DB)
can replay safely.

Revision ID: 213_ben_provider_affiliation_status
Revises: 212_b_notes, 212_bcbs_prefix_learned
Create Date: 2026-05-22
"""

from alembic import op
import sqlalchemy as sa


revision = "213_ben_provider_affiliation_status"
down_revision = ("212_b_notes", "212_bcbs_prefix_learned")
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE ben_eligibility_checks
        ADD COLUMN IF NOT EXISTS provider_affiliation_status VARCHAR(20),
        ADD COLUMN IF NOT EXISTS plan_is_hmo_like BOOLEAN,
        ADD COLUMN IF NOT EXISTS non_affiliated_remap_applied BOOLEAN
        """
    )


def downgrade():
    op.execute(
        """
        ALTER TABLE ben_eligibility_checks
        DROP COLUMN IF EXISTS non_affiliated_remap_applied,
        DROP COLUMN IF EXISTS plan_is_hmo_like,
        DROP COLUMN IF EXISTS provider_affiliation_status
        """
    )
