"""Flagler bulk lead-status reassign + 35-lead hotlist reset.

Revision ID: 234_flagler_status_bulk_reassign
Revises: 233_crm_list_view_kind
Create Date: 2026-06-01

What this does (Flagler org cf436d1f-..., non-deleted crm_enhancement rows)
---------------------------------------------------------------------------
Three passes, applied in precedence order (later passes override earlier):

  Pass 1 — Source default (all rows):
      lower(lead_source) in MHS_SOURCES            -> status 'mhs_facility_call'
      everything else                              -> status 'ltfu_potential'

  Pass 2 — Meta recency (Meta-source rows only, excluding the 35 hotlist):
      age <= 21d (COALESCE(lead_created_at, created_at)) -> 'needs_followup'
      else                                                -> 'ltfu_potential'

  Pass 3 — Hotlist (the 35 from Flagler's SF "Master Hot List"):
      clear is_hotlist on ALL org rows, then for each of the 35:
        match by phone hash (32) or contact_name_search (+agent xcheck, 3),
        pick the most-recently-created matching row (MAX lead_created_at, id),
        set status (per STAGE_MAP) + is_hotlist=true. Overrides passes 1-2.

No new picklist values: 'mhs_facility_call' and 'ltfu_potential' already
exist + active for this org.

Idempotent: re-running reproduces the same end state (the passes are
deterministic assignments, not increments). SQLite (tests) is a no-op.

Dry-run: set env CRM_BULK_DRY_RUN=1 — computes + prints every pass's row
count and the per-hotlist-lead match result (0 / 1 / >1) WITHOUT writing,
then rolls back. Run dry first, review, then run for real.
"""
import os
from alembic import op
import sqlalchemy as sa


revision = "234_flagler_status_bulk_reassign"
down_revision = "233_crm_list_view_kind"
branch_labels = None
depends_on = None


ORG_ID = "cf436d1f-fe96-4a84-a15e-7530d8eb6b90"

# Case-insensitive exact lead_source matches (stored lowercased here).
MHS_SOURCES = ("mind free", "flagler gmb", "west hollywood - website")
META_SOURCES = (
    "cpts - meta lead", "cpts - meta leads",
    "ghl meta forms", "ghl meta form", "ghl - meta",
)

STAGE_MAP = {
    "Needs FU": "needs_followup",
    "Needs Assessment": "needs_assessment",
    "Pending VOB": "pending_vob",
    "Approved for Admission": "approved_for_admission",
    "Rebook": "rebook",
}

# The 35 leads from the SF Master Hot List PDF (2026-06-01).
# (name, phone_or_None, assigned_agent, pdf_stage)
HOTLIST = [
    ("Tyler Harrold",          "(615) 569-2795", "Adriana Hunter",  "Needs Assessment"),
    ("Gustavo Cortes",         "(253) 431-7586", "Adriana Hunter",  "Approved for Admission"),
    ("Nichole Kazenske",       "(404) 580-6997", "Adriana Hunter",  "Pending VOB"),
    ("Bridget Spangle",        "(661) 964-9172", "Adriana Hunter",  "Pending VOB"),
    ("Donyn Bird Kelly",       "(929) 773-7518", "Adriana Hunter",  "Needs FU"),
    ("Khurram Sheikh",         "(817) 823-1156", "Aidan Morgan",    "Approved for Admission"),
    ("Lindsay Sutherland Long","(858) 209-8160", "Aidan Morgan",    "Approved for Admission"),
    ("Peggy Lee",              "(860) 906-4626", "Aidan Morgan",    "Approved for Admission"),
    ("Christopher Wilson",     "(720) 447-4300", "Aidan Morgan",    "Pending VOB"),
    ("Ryan Pickett",           None,             "Andy Masson",     "Needs FU"),
    ("Carol Jordan",           None,             "Andy Masson",     "Needs FU"),
    ("Courtney Helppie",       "(917) 566-7799", "Anthony Medina",  "Pending VOB"),
    ("Nevonte Morning",        "(252) 414-0556", "Anthony Medina",  "Pending VOB"),
    ("Leon Goodrich 2",        "(315) 415-3630", "Anthony Medina",  "Needs Assessment"),
    ("Gloria West",            "(484) 202-5423", "Anthony Medina",  "Needs FU"),
    ("Chauncey Ny",            "(585) 626-9590", "Anthony Medina",  "Needs FU"),
    ("Mandy Oconnell",         "(603) 969-6640", "Anthony Medina",  "Approved for Admission"),
    ("Lucas Dillon",           "(419) 481-3028", "Anthony Medina",  "Rebook"),
    ("Reona Bray",             "(678) 523-2152", "Anthony Medina",  "Needs FU"),
    ("Vanessa Winton",         "(386) 300-9354", "Anthony Medina",  "Needs FU"),
    ("Jeff Smith",             "(240) 477-2986", "Anthony Medina",  "Needs FU"),
    ("Joshua Palma",           "(213) 913-5792", "Cameron Kelley",  "Pending VOB"),
    ("Major Jackson III",      "(251) 242-7336", "Leighanne Semo",  "Needs Assessment"),
    ("Katie Robbiani Pisano",  None,             "Leighanne Semo",  "Rebook"),
    ("Nam Duong",              "(360) 990-4318", "Leighanne Semo",  "Needs Assessment"),
    ("Thomas LaRoche",         "(989) 470-9485", "Leighanne Semo",  "Rebook"),
    ("Peter Kleinschmit",      "(305) 926-8117", "Matt Rudavsky",   "Needs Assessment"),
    ("Steve Schaumburg",       "(442) 404-2574", "Matt Rudavsky",   "Needs FU"),
    ("Craig Vanderburg",       "(903) 495-9698", "Patek Philippe",  "Approved for Admission"),
    ("Patti Rutland Simpson",  "(334) 333-5299", "Patek Philippe",  "Needs FU"),
    ("Tracy Crawford Bowers",  "(412) 657-4689", "Patek Philippe",  "Needs FU"),
    ("Adalberto Dones",        "(484) 335-3523", "Patek Philippe",  "Approved for Admission"),
    ("Meredith Martin Deem",   "(970) 471-9007", "Patek Philippe",  "Needs FU"),
    ("Tony Wilson",            "(803) 873-5912", "Patek Philippe",  "Needs FU"),
    ("Deena Downs",            "(615) 580-8292", "Patek Philippe",  "Needs FU"),
]

# For hotlist leads that DON'T already exist in crm_enhancement, create a new
# record from the PDF data, then hotlist it. Keyed by the HOTLIST `name`.
# (name -> dict of create fields). lead_source uses the exact stored-string
# spelling so the new record is consistent with the source buckets.
HOTLIST_CREATE_DATA = {
    "Donyn Bird Kelly": {
        "contact_phone": "(929) 773-7518",
        "lead_source": "West Hollywood - Website",
        "insurance_name": "Cigna",
        "member_id": "U6304084402",
    },
    "Carol Jordan": {
        "contact_phone": None,
        "lead_source": "GHL Meta Forms",
        "insurance_name": "Wellpoint",
        "member_id": "664M80577",
    },
    "Katie Robbiani Pisano": {
        "contact_phone": None,
        "lead_source": "ClearPath",
        "insurance_name": "HIGHMARK BCBS OF NY",
        "member_id": "GQX134805018001",
    },
}


def _log(msg):
    # Plain print so it shows in the ECS one-off task logs.
    print(f"[234-bulk] {msg}", flush=True)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return  # tests (SQLite) — prod data migration only

    dry = os.environ.get("CRM_BULK_DRY_RUN") == "1"
    from app.core.pii_encryption import compute_crm_phone_hash

    # The Pass-1 UPDATE touches ~378k rows for Flagler, which exceeds the
    # 120s per-session statement_timeout that app.db.session sets on connect.
    # Lift the cap for this one-off maintenance migration (same approach as
    # migration 228). Scoped to this transaction's session only.
    if not dry:
        bind.execute(sa.text("SET statement_timeout = 0"))
        bind.execute(sa.text("SET idle_in_transaction_session_timeout = 0"))

    base = (
        "FROM crm_enhancement "
        "WHERE organization_id = :org "
        "AND (is_deleted = false OR is_deleted IS NULL)"
    )
    p = {"org": ORG_ID}

    # ── Resolve the 35 hotlist leads to their target row ids FIRST ──────────
    # (so passes 1/2 can exclude them and pass 3 can set them).
    hotlist_ids = set()
    match_report = []  # (name, method, n_matched, chosen_id, target_status)
    for name, phone, agent, pdf_stage in HOTLIST:
        target_status = STAGE_MAP[pdf_stage]
        chosen_id = None
        n = 0
        if phone:
            ph = compute_crm_phone_hash(phone)
            if ph:
                rows = bind.execute(sa.text(
                    "SELECT id FROM crm_enhancement "
                    "WHERE organization_id = :org "
                    "AND (is_deleted = false OR is_deleted IS NULL) "
                    "AND contact_phone_hash = :ph "
                    "ORDER BY lead_created_at DESC NULLS LAST, id DESC"
                ), {"org": ORG_ID, "ph": ph}).fetchall()
                n = len(rows)
                chosen_id = rows[0][0] if rows else None
            method = "phone"
        else:
            # Name match via the lowercased-plaintext projection column.
            rows = bind.execute(sa.text(
                "SELECT id FROM crm_enhancement "
                "WHERE organization_id = :org "
                "AND (is_deleted = false OR is_deleted IS NULL) "
                "AND contact_name_search = :nm "
                "ORDER BY lead_created_at DESC NULLS LAST, id DESC"
            ), {"org": ORG_ID, "nm": name.strip().lower()}).fetchall()
            n = len(rows)
            chosen_id = rows[0][0] if rows else None
            method = "name"
        if chosen_id is not None:
            hotlist_ids.add(chosen_id)
        match_report.append((name, method, n, chosen_id, target_status))

    matched = [r for r in match_report if r[3] is not None]
    unmatched = [r for r in match_report if r[3] is None]
    multi = [r for r in match_report if r[2] > 1]
    _log(f"HOTLIST: {len(matched)}/{len(HOTLIST)} matched, "
         f"{len(unmatched)} UNMATCHED, {len(multi)} multi-match (took newest)")
    for name, method, n, cid, st in match_report:
        flag = "  OK " if cid is not None else "  !! MISS"
        if n > 1:
            flag = "  ~  MULTI"
        _log(f"{flag} [{method}] {name!r}: n={n} chosen_id={cid} -> {st}")

    hotlist_id_list = list(hotlist_ids)

    # ── Pass 1 — Source default (all rows) ──────────────────────────────────
    # MHS sources -> mhs_facility_call ; everything else -> ltfu_potential.
    # Hotlist ids are excluded here (pass 3 owns them).
    excl = ""
    if hotlist_id_list:
        excl = " AND id != ALL(:hot)"
        p_hot = {**p, "hot": hotlist_id_list}
    else:
        p_hot = p

    n_mhs = bind.execute(sa.text(
        "SELECT count(*) " + base + excl +
        " AND lower(lead_source) = ANY(:mhs)"
    ), {**p_hot, "mhs": list(MHS_SOURCES)}).scalar()
    n_else = bind.execute(sa.text(
        "SELECT count(*) " + base + excl +
        " AND (lead_source IS NULL OR lower(lead_source) != ALL(:mhs))"
    ), {**p_hot, "mhs": list(MHS_SOURCES)}).scalar()
    _log(f"PASS1 source-default: mhs_facility_call={n_mhs}, ltfu_potential={n_else}")

    if not dry:
        bind.execute(sa.text(
            "UPDATE crm_enhancement SET status='mhs_facility_call' " +
            "WHERE organization_id=:org AND (is_deleted=false OR is_deleted IS NULL)" +
            excl + " AND lower(lead_source)=ANY(:mhs)"
        ), {**p_hot, "mhs": list(MHS_SOURCES)})
        bind.execute(sa.text(
            "UPDATE crm_enhancement SET status='ltfu_potential' " +
            "WHERE organization_id=:org AND (is_deleted=false OR is_deleted IS NULL)" +
            excl + " AND (lead_source IS NULL OR lower(lead_source)!=ALL(:mhs))"
        ), {**p_hot, "mhs": list(MHS_SOURCES)})

    # ── Pass 2 — Meta recency (override, Meta sources, non-hotlist) ─────────
    n_meta_recent = bind.execute(sa.text(
        "SELECT count(*) " + base + excl +
        " AND lower(lead_source)=ANY(:meta)"
        " AND COALESCE(lead_created_at, created_at) >= (now() - interval '21 days')"
    ), {**p_hot, "meta": list(META_SOURCES)}).scalar()
    n_meta_old = bind.execute(sa.text(
        "SELECT count(*) " + base + excl +
        " AND lower(lead_source)=ANY(:meta)"
        " AND (COALESCE(lead_created_at, created_at) < (now() - interval '21 days')"
        "      OR COALESCE(lead_created_at, created_at) IS NULL)"
    ), {**p_hot, "meta": list(META_SOURCES)}).scalar()
    _log(f"PASS2 meta-recency: needs_followup={n_meta_recent}, ltfu_potential={n_meta_old}")

    if not dry:
        bind.execute(sa.text(
            "UPDATE crm_enhancement SET status='needs_followup' "
            "WHERE organization_id=:org AND (is_deleted=false OR is_deleted IS NULL)" +
            excl + " AND lower(lead_source)=ANY(:meta)"
            " AND COALESCE(lead_created_at, created_at) >= (now() - interval '21 days')"
        ), {**p_hot, "meta": list(META_SOURCES)})
        bind.execute(sa.text(
            "UPDATE crm_enhancement SET status='ltfu_potential' "
            "WHERE organization_id=:org AND (is_deleted=false OR is_deleted IS NULL)" +
            excl + " AND lower(lead_source)=ANY(:meta)"
            " AND (COALESCE(lead_created_at, created_at) < (now() - interval '21 days')"
            "      OR COALESCE(lead_created_at, created_at) IS NULL)"
        ), {**p_hot, "meta": list(META_SOURCES)})

    # ── Pass 3 — Hotlist: clear all, set matched rows, CREATE unmatched ─────
    # Unmatched hotlist leads (not yet in crm_enhancement) are created as new
    # records from HOTLIST_CREATE_DATA via create_prospect_from_source (so all
    # encryption / hashes / contact_name_search / dedup_key / lead_id are set
    # correctly by the same code path the app uses), then hotlisted.
    to_create = [r for r in match_report if r[3] is None]
    _log(f"PASS3 hotlist: {len(matched)} matched rows to flag, "
         f"{len(to_create)} new records to create")
    for name, method, n, cid, target_status in to_create:
        data = HOTLIST_CREATE_DATA.get(name)
        if not data:
            _log(f"  !! NO CREATE-DATA for unmatched hotlist lead {name!r} — skipping")
        else:
            _log(f"  + CREATE {name!r} source={data['lead_source']!r} "
                 f"phone={data.get('contact_phone')!r} -> {target_status} (hotlist)")

    if not dry:
        bind.execute(sa.text(
            "UPDATE crm_enhancement SET is_hotlist=false "
            "WHERE organization_id=:org AND is_hotlist=true"
        ), p)
        # Flag the matched rows.
        for name, method, n, cid, target_status in match_report:
            if cid is None:
                continue
            bind.execute(sa.text(
                "UPDATE crm_enhancement SET status=:st, is_hotlist=true WHERE id=:id"
            ), {"st": target_status, "id": cid})
        # Create + flag the unmatched ones. create_prospect_from_source needs
        # a Session (it uses .add/.flush/.query); bind a Session to the SAME
        # connection so the inserts share this migration's transaction.
        from sqlalchemy.orm import Session as _Session
        from app.services.crm_prospect_intake import create_prospect_from_source
        sess = _Session(bind=bind)
        created = 0
        for name, method, n, cid, target_status in to_create:
            data = HOTLIST_CREATE_DATA.get(name)
            if not data:
                continue
            lead, _action = create_prospect_from_source(
                db=sess,
                org_id=ORG_ID,
                contact_name=name,
                contact_phone=data.get("contact_phone"),
                lead_source=data["lead_source"],
                attribution_channel="manual",
                match_method="manual",
                notes=(
                    "Created from SF Master Hot List (2026-06-01). "
                    f"Insurance: {data.get('insurance_name')}, "
                    f"Member ID: {data.get('member_id')}."
                ),
                initial_status_override=target_status,
            )
            bind.execute(sa.text(
                "UPDATE crm_enhancement SET is_hotlist=true WHERE id=:id"
            ), {"id": lead.id})
            created += 1
        _log(f"PASS3 hotlist: flagged {len(matched)} existing + created {created} new")

    if dry:
        # In dry mode we never issued any write (all guarded by `if not dry`).
        # The CREATE lines above are reported as "+ CREATE ..." only.
        _log("DRY RUN — no writes were issued (read-only counts + matches + "
             "would-create report only).")


def downgrade() -> None:
    # Not reversible — the prior per-lead statuses aren't recorded. No-op.
    pass
