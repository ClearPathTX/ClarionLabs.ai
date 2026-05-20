"""crm_leads usage audit — code-path tracing for empty_ui columns.

The v2 audit classified 116 columns as "0 data but rendered in CRM UI".
That's correct but doesn't answer the deeper question: are these columns
actively wired into the read/write pipeline, or are they just orphaned
UI widgets that silently no-op?

For each empty_ui column, this probe checks 6 read/write surfaces:

  1. In LeadUpdateRequest schema → user can PATCH it
  2. In LeadDetail schema → API surfaces it on GET
  3. Read via `lead.<col>` in app/services/ → backend service uses it
  4. Read via `CrmLead.<col>` in any module → ORM-level query / aggregate
  5. Read via `lead.<col>` in app/llm/ → analyst fetcher uses it
  6. Read via `lead.<col>` in app/workers/ → background job uses it

A column with all sixes empty is truly dead — drop it. A column with
only "1 + 2" is wired through but never read by code (UI ↔ DB write-only).
A column with "3" or "4" or "5" or "6" is genuinely used by code.

Output: docs/crm-leads-usage-trace.md
"""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_DIR = REPO / "app"
SCHEMAS = REPO / "app" / "routes" / "crm" / "schemas.py"
OUT = REPO / "docs" / "crm-leads-usage-trace.md"


# The 116 empty_ui columns from audit v2.
EMPTY_UI_COLS = [
    "financial_notes", "patient_name", "primary_subscriber", "amount_collected",
    "arrival_datetime", "billing_account_number", "coinsurance_percent", "copay",
    "current_legal_issues", "current_medications", "date_processed", "deductible",
    "deductible_met", "departure_datetime", "desired_loc", "discussed_treatment_plan",
    "first_name_last_initial", "flight_route", "funds_collected", "hotlist_note",
    "how_pt_remaining_insured", "is_refer_out", "marketing_phone", "medical_issues",
    "needs_fmla_cobra", "oop_met", "out_of_pocket_max", "patient_age", "patient_dob",
    "patient_gender", "prior_treatment", "processed_by_user_id",
    "projected_admit_datetime", "projected_discharge_plan", "psych_issues",
    "refer_out_insurance_type", "refer_out_note", "sa_or_mh", "sec_group_number",
    "sec_insurance_provider", "sec_member_id", "sec_plan_type", "sec_provider_phone",
    "sec_subscriber_employer", "sec_subscriber_name", "special_notes",
    "subscriber_dob", "subscriber_employer", "substance_usage", "total_amount_collected",
    "transferred_to", "travel_notes", "travel_type", "type_of_payment",
    "verify_tx_link", "willing_to_travel", "ad_campaign_name", "ad_group_assignment",
    "closer_user_id", "facebook_click_id", "landing_url_ctm", "meta_chat_url",
    "additional_funds_by_user_id", "additional_funds_collected", "additional_funds_date",
    "adgid", "admit_alert_facility", "airline_flight", "airport_location",
    "alumni_followup_stage", "appearance_description", "assessment_status",
    "booked_date", "campid", "chat_id", "committed_length_of_stay",
    "confirmation_number", "conversion_time", "cost_hfa_travel", "ct_paid_for_travel",
    "date_of_commitment", "deductible_remaining", "did_pt_admit", "facility_buckets",
    "flight_cost", "flight_number", "follow_up_notes", "gbraid", "guest_phone",
    "hfa_discussed_for_travel", "last_missed_call_datetime", "lead_record_type",
    "oop_remaining", "projected_loc", "promissory_note", "reason_for_refer_out",
    "referral_source", "referred_to", "rx_bin", "rx_group", "rx_pcn",
    "sec_subscriber_dob", "sec_subscriber_relationship", "travel_admit_alert",
    "travel_close_date", "travel_cost", "travel_description", "vob_priority",
    "vob_pulled_by_user_id", "vob_pulled_date", "vob_working", "wbraid",
    "website_booked_on", "ad_group_name", "form_name", "insurance_picklist",
]


def in_schema_class(class_name: str, col: str) -> bool:
    """True if `col: Optional[...]` line exists inside the named Pydantic class."""
    with SCHEMAS.open() as f:
        text = f.read()
    import re
    m = re.search(rf"^class {class_name}\b", text, re.MULTILINE)
    if not m:
        return False
    start = m.end()
    next_class = re.search(r"^class \w+", text[start:], re.MULTILINE)
    end = start + next_class.start() if next_class else len(text)
    block = text[start:end]
    return bool(re.search(rf"^\s+{col}\s*:", block, re.MULTILINE))


def lead_ref_count(col: str, subdir: str) -> int:
    """Count `lead.<col>` or `prospect.<col>` style attribute reads in a subdir.

    Excludes the audit doc, scripts, and pure declarations.
    """
    try:
        r = subprocess.run(
            [
                "grep",
                "-rn",
                f"--include=*.py",
                "-E",
                rf"(lead|prospect|l|crm_lead)\.{col}\b",
                str(APP_DIR / subdir),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        # Drop alembic / audit dump rows / column declarations
        lines = [
            ln for ln in r.stdout.splitlines()
            if "/alembic/" not in ln
            and "audit_crm_leads" not in ln
            and "= Column(" not in ln
        ]
        return len(lines)
    except Exception:
        return -1


def crmlead_class_ref(col: str) -> int:
    """Count `CrmLead.<col>` references (ORM-level queries / aggregates)."""
    try:
        r = subprocess.run(
            [
                "grep",
                "-rn",
                "--include=*.py",
                "-E",
                rf"CrmLead\.{col}\b",
                str(APP_DIR),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        lines = [
            ln for ln in r.stdout.splitlines()
            if "/alembic/" not in ln and "= Column(" not in ln
        ]
        return len(lines)
    except Exception:
        return -1


def main():
    rows = []
    print(f"Tracing {len(EMPTY_UI_COLS)} columns...")
    for col in EMPTY_UI_COLS:
        in_update = in_schema_class("LeadUpdateRequest", col)
        in_detail = in_schema_class("LeadDetail", col)
        svc_refs = lead_ref_count(col, "services")
        llm_refs = lead_ref_count(col, "llm")
        worker_refs = lead_ref_count(col, "workers")
        crm_refs = lead_ref_count(col, "routes/crm")
        orm_refs = crmlead_class_ref(col)
        total_code_use = svc_refs + llm_refs + worker_refs + orm_refs
        # Note: crm_refs alone isn't "code use" — it includes schema mapping
        # and the generic setattr loop. Only services/llm/workers/orm count.

        # Verdict bucket
        if total_code_use == 0:
            if in_update or in_detail:
                verdict = "ui_passthrough"  # writable/readable via UI only
            else:
                verdict = "truly_dead"      # no schema, no code use
        elif total_code_use <= 2:
            verdict = "minor_use"
        else:
            verdict = "active_code"

        rows.append({
            "col": col,
            "in_update": in_update,
            "in_detail": in_detail,
            "svc": svc_refs,
            "llm": llm_refs,
            "worker": worker_refs,
            "crm": crm_refs,
            "orm": orm_refs,
            "verdict": verdict,
        })
        print(f"  {col}: verdict={verdict} svc={svc_refs} llm={llm_refs} "
              f"worker={worker_refs} orm={orm_refs} crm={crm_refs}")

    # Group by verdict for the doc
    from collections import defaultdict
    by_verdict = defaultdict(list)
    for r in rows:
        by_verdict[r["verdict"]].append(r)

    lines = []
    lines.append("# crm_leads Usage Trace — empty_ui Columns")
    lines.append("")
    lines.append(f"Columns probed: **{len(rows)}**.")
    lines.append("")
    lines.append("Goal: for the 116 `empty_ui` columns (0 non-NULL data + rendered "
                 "in CRM UI), determine if the column is *actively used by code* "
                 "or just wired through the UI ↔ DB write-path without any "
                 "service / analyst / worker code reading it back.")
    lines.append("")
    lines.append("## Method")
    lines.append("")
    lines.append("For each column count attribute-access reads:")
    lines.append("- `svc` — `lead.<col>` in `app/services/`")
    lines.append("- `llm` — `lead.<col>` in `app/llm/` (analyst fetchers)")
    lines.append("- `worker` — `lead.<col>` in `app/workers/` (Celery)")
    lines.append("- `orm` — `CrmLead.<col>` anywhere (ORM query/aggregate)")
    lines.append("- `crm` — `lead.<col>` in `app/routes/crm/` (informational; "
                 "this includes the generic setattr loop and schema mapping, "
                 "not used in the verdict)")
    lines.append("")
    lines.append("Verdict buckets:")
    lines.append("")
    lines.append("| Bucket | Count | Meaning |")
    lines.append("|---|---:|---|")
    lines.append(f"| `truly_dead`     | {len(by_verdict['truly_dead'])} | No code use AND not in Pydantic schemas → safe drop now |")
    lines.append(f"| `ui_passthrough` | {len(by_verdict['ui_passthrough'])} | In LeadUpdateRequest/LeadDetail but no code reads → safe to drop column + UI section together |")
    lines.append(f"| `minor_use`      | {len(by_verdict['minor_use'])} | 1-2 code references → review individually |")
    lines.append(f"| `active_code`    | {len(by_verdict['active_code'])} | 3+ code references → keep |")
    lines.append("")

    for bucket in ["truly_dead", "ui_passthrough", "minor_use", "active_code"]:
        if not by_verdict[bucket]:
            continue
        lines.append(f"## {bucket} ({len(by_verdict[bucket])} cols)")
        lines.append("")
        lines.append("| Column | In LeadUpdate | In LeadDetail | svc | llm | worker | orm | crm |")
        lines.append("|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|")
        for r in sorted(by_verdict[bucket], key=lambda x: x["col"]):
            lines.append(
                f"| `{r['col']}` | {'Y' if r['in_update'] else '-'} | "
                f"{'Y' if r['in_detail'] else '-'} | "
                f"{r['svc']} | {r['llm']} | {r['worker']} | {r['orm']} | {r['crm']} |"
            )
        lines.append("")

    OUT.write_text("\n".join(lines))
    print(f"\nWrote usage trace to {OUT}")
    print(f"Summary: truly_dead={len(by_verdict['truly_dead'])} "
          f"ui_passthrough={len(by_verdict['ui_passthrough'])} "
          f"minor_use={len(by_verdict['minor_use'])} "
          f"active_code={len(by_verdict['active_code'])}")


if __name__ == "__main__":
    main()
