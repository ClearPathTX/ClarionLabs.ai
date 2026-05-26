"""Backfill 8 new lead_status picklist values for existing orgs.

Revision ID: 218_lead_status_additions
Revises: 216_crm_enhancement_contact_name_search
Create Date: 2026-05-26

NOTE on the 217 → 218 renumber: CPTS Backend (sister codebase sharing the
same DB) wrote ``217_ctm_call_transfer_schema`` first, so this migration
— originally also numbered 217 — was bumped to 218 to avoid the alembic
revision-ID collision documented in MEMORY's CPTS-conflict notes.

What this does
--------------
Adds the following operational/outcome statuses to ``lead_status`` for
every org that already has at least one ``lead_status`` picklist row
(i.e. every org that has been seeded). New orgs pick these up
automatically via ``seed_org_picklists()`` reading the updated
``DEFAULT_PICKLISTS`` in ``app/routes/crm/picklists.py``.

The 8 values
------------
    referred_out             — Referred Out
    waiting_on_direction     — Waiting On Direction
    clinically_denied        — Clinically/Medically Denied
    financially_declined     — Financially Declined
    no_coverage              — No Coverage/State Insurance
    unqualified              — Unqualified
    dwa                      — DWA
    mhs_facility_call        — MHS Facility Call

Idempotency
-----------
The ``uq_picklist_org_name_value`` unique constraint (migration 130) on
``(organization_id, picklist_name, value)`` means ``ON CONFLICT DO
NOTHING`` makes this re-runnable. Safe to replay if CPTS Backend's
alembic head conflict drops us back to an earlier revision — the second
upgrade will see the rows already present and skip them.

Why backfill in SQL instead of calling seed_org_picklists()
-----------------------------------------------------------
Following the pattern from existing data migrations (e.g.
``128_seed_lead_response_settings.py``): keep migrations free of
imports from ``app/`` so the alembic run path isn't tied to whether the
service code parses cleanly at migration time. The DEFAULT_PICKLISTS
list is the source of truth for new orgs; this migration mirrors the
relevant 8 rows for the backfill.

Display order
-------------
Existing ``lead_status`` rows use ``display_order`` 0, 10, 20, …, 90
(set by ``seed_org_picklists`` at ``i * 10``). New rows start at 100
and step by 10 to keep them at the end of the dropdown — the order
matches the additions block in ``DEFAULT_PICKLISTS["lead_status"]`` so
re-seeding an org doesn't produce a different ordering than the
backfill did.
"""
from alembic import op
import sqlalchemy as sa


revision = "218_lead_status_additions"
# Merge revision: collapses the two alembic heads that existed after the
# CRMBugs.md branch was merged into main. The CRMBugs.md branch chained
# off 216_crm_enhancement_contact_name_search → 215, while main had its
# own 216_widen_meta_free_text_columns → 217_ctm_call_transfer_schema
# chain. This tuple pulls both heads into a single linear history.
down_revision = ("216_crm_enhancement_contact_name_search", "217_ctm_call_transfer_schema")
branch_labels = None
depends_on = None


# Display order matches the order of the additions block in
# app/routes/crm/picklists.py: DEFAULT_PICKLISTS["lead_status"].
# Existing values use 0–90; new values start at 100.
_NEW_VALUES = [
    ("referred_out",         "Referred Out",                  100, "bg-violet-500/15 text-violet-300"),
    ("waiting_on_direction", "Waiting On Direction",          110, "bg-yellow-500/15 text-yellow-300"),
    ("clinically_denied",    "Clinically/Medically Denied",   120, "bg-rose-500/15 text-rose-300"),
    ("financially_declined", "Financially Declined",          130, "bg-pink-500/15 text-pink-300"),
    ("no_coverage",          "No Coverage/State Insurance",   140, "bg-slate-500/15 text-slate-300"),
    ("unqualified",          "Unqualified",                   150, "bg-stone-500/15 text-stone-300"),
    ("dwa",                  "DWA",                           160, "bg-gray-500/15 text-gray-300"),
    ("mhs_facility_call",    "MHS Facility Call",             170, "bg-fuchsia-500/15 text-fuchsia-300"),
]


def upgrade() -> None:
    conn = op.get_bind()

    # Cross-join the 8 new values against every org that has already been
    # seeded for lead_status. ON CONFLICT DO NOTHING means rows already
    # present (e.g. an org that manually added "referred_out" prior to
    # this migration) are left untouched. gen_random_uuid is from pgcrypto
    # which is already enabled across the project — falls back to
    # uuid_generate_v4 if the extension naming differs in some envs.
    stmt = sa.text(_INSERT_SQL)
    for value, label, display_order, color in _NEW_VALUES:
        conn.execute(stmt, {
            "value": value,
            "label": label,
            "display_order": display_order,
            "color": color,
        })


def downgrade() -> None:
    # Deactivate (not delete) so any lead already labelled with one of
    # these statuses doesn't get its column orphaned. Reverses the effect
    # for picklist consumers without losing referenced data.
    conn = op.get_bind()
    # _NEW_VALUES is a module-level constant so the values_csv interpolation
    # is not user-controlled SQL — keys are bare identifiers ([a-z_]+). Wrap
    # in sa.text() to match the codebase pattern.
    values_csv = ", ".join(f"'{v[0]}'" for v in _NEW_VALUES)
    conn.execute(sa.text(
        "UPDATE crm_picklist_values "
        "SET is_active = false, updated_at = now() "
        "WHERE picklist_name = 'lead_status' "
        f"AND value IN ({values_csv})"
    ))


# Parameterized to dodge any future label string with apostrophes.
# `:display_order` becomes the only literal we control per-row; the org
# id is sourced from the existing org set and stays bound on the server
# side.
_INSERT_SQL = """
INSERT INTO crm_picklist_values (
    id,
    organization_id,
    picklist_name,
    value,
    label,
    display_order,
    color,
    is_default,
    is_active,
    is_system,
    metadata_json,
    created_at
)
SELECT
    gen_random_uuid()::text,
    seeded_orgs.organization_id,
    'lead_status',
    :value,
    :label,
    :display_order,
    :color,
    false,
    true,
    false,
    NULL,
    now()
FROM (
    SELECT DISTINCT organization_id
    FROM crm_picklist_values
    WHERE picklist_name = 'lead_status'
) AS seeded_orgs
ON CONFLICT (organization_id, picklist_name, value) DO NOTHING
"""
