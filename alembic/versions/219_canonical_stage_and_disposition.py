"""Backfill canonical Stage + Disposition picklist values per F1+F9 client ask.

Revision ID: 219_canonical_stage_and_disposition
Revises: 218_lead_status_additions
Create Date: 2026-05-27

What this does
--------------
Implements CRM_CLIENT_FEEDBACK F1 + F9: the client supplied a 17-value
canonical Disposition list and asked for "Pending VOB" to be the first
Stage. This migration backfills both picklists for every existing org.

Stage (``lead_status``) additions for the canonical pipeline:
    pending_vob              — Pending VOB           (is_default = TRUE)
    needs_followup           — Needs F/U
    needs_assessment         — Needs Assessment
    approved_for_admission   — Approved for Admission
    pending_admit            — Pending Admit
    rebook                   — Rebook
    long_term_follow_up      — Long Term Follow Up
    (admitted + referred_out already exist via migration 218)

Disposition: full replacement of the prior call-outcome defaults with the
17-value client-canonical set. The legacy 12 values are deactivated
(is_active = false) so the dropdown only shows the new set, but rows are
preserved for historical data continuity.

Legacy disposition values deactivated:
    no_answer, left_voicemail, contacted, callback_scheduled,
    not_interested, wrong_number, not_qualified, spam, duplicate,
    insurance_issue, qualified, appointment_set

Idempotency
-----------
Uses ON CONFLICT DO NOTHING on the unique
``(organization_id, picklist_name, value)`` index from migration 130.
Re-runnable.

Default flag for Stage
----------------------
Sets ``pending_vob`` as ``is_default = true`` on lead_status and
unsets the old default (``new``). Idempotent — running this twice is
a no-op after the first run.
"""
from alembic import op
import sqlalchemy as sa


revision = "219_canonical_stage_and_disposition"
down_revision = "218_lead_status_additions"
branch_labels = None
depends_on = None


# ---------------------------------------------------------------------------
# Stage additions — display_order continues from 218's max of 170
# ---------------------------------------------------------------------------
_NEW_STAGE_VALUES = [
    ("pending_vob",            "Pending VOB",            180, "bg-amber-500/15 text-amber-300",  True),
    ("needs_followup",         "Needs F/U",              190, "bg-yellow-500/15 text-yellow-300", False),
    ("needs_assessment",       "Needs Assessment",       200, "bg-cyan-500/15 text-cyan-300",    False),
    ("approved_for_admission", "Approved for Admission", 210, "bg-emerald-500/15 text-emerald-300", False),
    ("pending_admit",          "Pending Admit",          220, "bg-blue-500/15 text-blue-300",    False),
    ("rebook",                 "Rebook",                 230, "bg-purple-500/15 text-purple-300", False),
    ("long_term_follow_up",    "Long Term Follow Up",    240, "bg-teal-500/15 text-teal-300",    False),
]


# ---------------------------------------------------------------------------
# Disposition canonical set (F9). Order matches the client's list.
# ---------------------------------------------------------------------------
_NEW_DISPOSITION_VALUES = [
    ("needs_followup",         "Needs F/U",                       0, True),
    ("needs_assessment",       "Needs Assessment",               10, False),
    ("pending_vob",            "Pending VOB",                    20, False),
    ("approved_for_admission", "Approved for Admission",         30, False),
    ("pending_admit",          "Pending Admit",                  40, False),
    ("rebook",                 "Rebook",                         50, False),
    ("admitted",               "Admitted",                       60, False),
    ("referred_out",           "Referred Out",                   70, False),
    ("long_term_follow_up",    "Long Term Follow Up",            80, False),
    ("do_not_call",            "Do not call",                    90, False),
    ("waiting_on_direction",   "Waiting On Direction",          100, False),
    ("clinically_denied",      "Clinically/Medically Denied",   110, False),
    ("financially_declined",   "Financially Declined",          120, False),
    ("no_coverage",            "No Coverage/State Insurance",   130, False),
    ("unqualified",            "Unqualified",                   140, False),
    ("dwa",                    "DWA",                           150, False),
    ("mhs_facility_call",      "MHS Facility Call",             160, False),
]


# Legacy disposition values that get deactivated (not deleted — rows with
# these dispositions stay readable but the value disappears from the
# dropdown). Mirrors the _DISPOSITION_DEACTIVATE set in
# app/routes/crm/picklists.py: seed_org_picklists.
_LEGACY_DISPOSITION_VALUES_TO_DEACTIVATE = [
    "no_answer", "left_voicemail", "contacted", "callback_scheduled",
    "not_interested", "wrong_number", "not_qualified", "spam",
    "duplicate", "insurance_issue", "qualified", "appointment_set",
]


def upgrade() -> None:
    conn = op.get_bind()

    # 1) Insert new Stage values for every org that already has lead_status seeded
    stmt = sa.text(_INSERT_STAGE_SQL)
    for value, label, display_order, color, is_default in _NEW_STAGE_VALUES:
        conn.execute(stmt, {
            "value": value, "label": label,
            "display_order": display_order, "color": color,
            "is_default": is_default,
        })

    # 2) Insert new Disposition values for every org that already has disposition seeded
    stmt = sa.text(_INSERT_DISPOSITION_SQL)
    for value, label, display_order, is_default in _NEW_DISPOSITION_VALUES:
        conn.execute(stmt, {
            "value": value, "label": label,
            "display_order": display_order, "is_default": is_default,
        })

    # 3) Stage default flip — clear `new` (and any other) defaults, then set `pending_vob`
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = false, updated_at = now() "
        "WHERE picklist_name = 'lead_status' AND is_default = true "
        "AND value <> 'pending_vob'"
    ))
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = true, updated_at = now() "
        "WHERE picklist_name = 'lead_status' AND value = 'pending_vob'"
    ))

    # 4) Disposition default — clear other defaults, set `needs_followup`
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = false, updated_at = now() "
        "WHERE picklist_name = 'disposition' AND is_default = true "
        "AND value <> 'needs_followup'"
    ))
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = true, updated_at = now() "
        "WHERE picklist_name = 'disposition' AND value = 'needs_followup'"
    ))

    # 5) Deactivate legacy disposition values — _LEGACY_VALUES is a module-level
    # constant (no user input) so direct interpolation is safe here.
    legacy_csv = ", ".join(f"'{v}'" for v in _LEGACY_DISPOSITION_VALUES_TO_DEACTIVATE)
    conn.execute(sa.text(
        "UPDATE crm_picklist_values "
        "SET is_active = false, updated_at = now() "
        f"WHERE picklist_name = 'disposition' AND value IN ({legacy_csv})"
    ))


def downgrade() -> None:
    conn = op.get_bind()

    # Reactivate legacy disposition values
    legacy_csv = ", ".join(f"'{v}'" for v in _LEGACY_DISPOSITION_VALUES_TO_DEACTIVATE)
    conn.execute(sa.text(
        "UPDATE crm_picklist_values "
        "SET is_active = true, updated_at = now() "
        f"WHERE picklist_name = 'disposition' AND value IN ({legacy_csv})"
    ))

    # Deactivate the new Stage + Disposition values added by this migration
    new_stage_csv = ", ".join(f"'{v[0]}'" for v in _NEW_STAGE_VALUES)
    conn.execute(sa.text(
        "UPDATE crm_picklist_values "
        "SET is_active = false, updated_at = now() "
        f"WHERE picklist_name = 'lead_status' AND value IN ({new_stage_csv})"
    ))

    new_disposition_csv = ", ".join(f"'{v[0]}'" for v in _NEW_DISPOSITION_VALUES)
    conn.execute(sa.text(
        "UPDATE crm_picklist_values "
        "SET is_active = false, updated_at = now() "
        f"WHERE picklist_name = 'disposition' AND value IN ({new_disposition_csv})"
    ))

    # Restore previous defaults
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = false "
        "WHERE picklist_name = 'lead_status' AND value = 'pending_vob'"
    ))
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = true "
        "WHERE picklist_name = 'lead_status' AND value = 'new'"
    ))
    conn.execute(sa.text(
        "UPDATE crm_picklist_values SET is_default = false "
        "WHERE picklist_name = 'disposition' AND value = 'needs_followup'"
    ))


# Cross-join new values against every org that has at least one lead_status row
_INSERT_STAGE_SQL = """
INSERT INTO crm_picklist_values (
    id, organization_id, picklist_name, value, label,
    display_order, color, is_default, is_active, is_system,
    metadata_json, created_at
)
SELECT
    gen_random_uuid()::text,
    seeded_orgs.organization_id,
    'lead_status',
    :value, :label, :display_order, :color, :is_default, true, true,
    NULL, now()
FROM (
    SELECT DISTINCT organization_id
    FROM crm_picklist_values
    WHERE picklist_name = 'lead_status'
) AS seeded_orgs
ON CONFLICT (organization_id, picklist_name, value) DO NOTHING
"""


_INSERT_DISPOSITION_SQL = """
INSERT INTO crm_picklist_values (
    id, organization_id, picklist_name, value, label,
    display_order, color, is_default, is_active, is_system,
    metadata_json, created_at
)
SELECT
    gen_random_uuid()::text,
    seeded_orgs.organization_id,
    'disposition',
    :value, :label, :display_order, NULL, :is_default, true, true,
    NULL, now()
FROM (
    SELECT DISTINCT organization_id
    FROM crm_picklist_values
    WHERE picklist_name = 'disposition'
) AS seeded_orgs
ON CONFLICT (organization_id, picklist_name, value) DO NOTHING
"""
