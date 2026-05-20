"""crm_leads round-trip audit.

For every column on crm_leads, determine if the CRM round-trip is live:

  user types in UI  →  PATCH writes column  →  GET reads column  →  UI displays

A column is "live in the CRM" iff ALL FOUR exist:
  1. column declared on CrmLead ORM
  2. field in LeadUpdateRequest Pydantic schema (PATCH accepts it)
  3. field in LeadDetail Pydantic schema (GET returns it)
  4. fieldKey="<col>" or lead.<col> renders in the CRM detail page
     (DetailSections.tsx + LeadDetailSalesforce.tsx)

A column is "dead in the CRM" iff:
  - in ORM model BUT not in LeadDetail (GET can't surface it) — write-only
  - in LeadDetail BUT not in LeadUpdateRequest — read-only (rare; usually
    only computed/audit fields like created_at)
  - in both schemas BUT not rendered in any CRM detail page — write/read
    plumbing exists but the user can't see or edit it

Output: docs/crm-leads-round-trip.md
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_DIR = REPO / "app"
UI_DIR = REPO / "Front_End_UI" / "clearpath-ui" / "src"
SCHEMAS = REPO / "app" / "routes" / "crm" / "schemas.py"
MODELS = REPO / "app" / "models" / "sqlalchemy_models.py"
OUT = REPO / "docs" / "crm-leads-round-trip.md"

# UI files that render CrmLead detail (the CRM round-trip surface).
# Excluded: MetaLeadDetail.tsx (PowerDialerLead surface, different table).
CRM_UI_FILES = [
    UI_DIR / "components" / "crm" / "DetailSections.tsx",
    UI_DIR / "pages" / "LeadDetailSalesforce.tsx",
]

import psycopg2


def db_columns_with_data():
    """Returns {col_name: non_null_count} for all crm_leads columns."""
    conn = psycopg2.connect(
        "host=localhost port=5434 dbname=clarion_postgres user=postgres password=clarionontop2026"
    )
    cur = conn.cursor()
    cur.execute("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = 'crm_leads'
        ORDER BY column_name;
    """)
    cols = [r[0] for r in cur.fetchall() if r[1] != "USER-DEFINED"]
    out = {}
    for c in cols:
        cur.execute(f'SELECT count("{c}") FROM crm_leads')
        out[c] = cur.fetchone()[0]
    conn.close()
    return out


def crmlead_orm_attrs() -> set[str]:
    """Return the set of column names declared on the CrmLead class."""
    with MODELS.open() as f:
        text = f.read()
    m = re.search(r"^class CrmLead\(Base\):", text, re.MULTILINE)
    if not m:
        return set()
    start = m.end()
    end_m = re.search(r"^class [A-Z]", text[start:], re.MULTILINE)
    end = start + end_m.start() if end_m else len(text)
    block = text[start:end]
    return set(re.findall(r"^\s+(\w+)\s*=\s*Column\(", block, re.MULTILINE))


def schema_class_attrs(class_name: str) -> set[str]:
    with SCHEMAS.open() as f:
        text = f.read()
    m = re.search(rf"^class {class_name}\b", text, re.MULTILINE)
    if not m:
        return set()
    start = m.end()
    next_class = re.search(r"^class \w+", text[start:], re.MULTILINE)
    end = start + next_class.start() if next_class else len(text)
    block = text[start:end]
    return set(re.findall(r"^\s+(\w+)\s*:", block, re.MULTILINE))


def ui_renders_count(col: str) -> int:
    """Count fieldKey="<col>" + lead.<col> appearances across CRM UI files."""
    count = 0
    for f in CRM_UI_FILES:
        if not f.exists():
            continue
        with f.open() as fh:
            text = fh.read()
        count += text.count(f'fieldKey="{col}"')
        count += len(re.findall(rf"\blead\.{col}\b", text))
    return count


def main():
    print("Reading DB columns...")
    db_cols = db_columns_with_data()
    print(f"  {len(db_cols)} columns in crm_leads")

    print("Reading ORM declarations...")
    orm_attrs = crmlead_orm_attrs()
    print(f"  {len(orm_attrs)} columns declared on CrmLead")

    print("Reading Pydantic schemas...")
    update_attrs = schema_class_attrs("LeadUpdateRequest")
    detail_attrs = schema_class_attrs("LeadDetail")
    print(f"  {len(update_attrs)} fields in LeadUpdateRequest")
    print(f"  {len(detail_attrs)} fields in LeadDetail")

    print("Counting UI render sites...")
    rows = []
    for col in sorted(db_cols.keys()):
        in_orm = col in orm_attrs
        in_update = col in update_attrs
        in_detail = col in detail_attrs
        ui_n = ui_renders_count(col)
        non_null = db_cols[col]

        # Round-trip status
        # We deliberately do NOT require non_null > 0 — that's the data side,
        # which user already verified via audit v2. Here we just care about
        # the round-trip wiring.
        if not in_orm:
            status = "no_orm"          # column exists in DB but no ORM mapping
        elif in_update and in_detail and ui_n > 0:
            status = "live_round_trip" # full CRM loop is wired
        elif in_update and in_detail and ui_n == 0:
            status = "api_only"        # PATCH+GET work but no UI
        elif in_detail and not in_update:
            status = "read_only"       # GET surfaces it; PATCH ignores (likely computed)
        elif in_update and not in_detail:
            status = "write_only"      # PATCH accepts but GET drops it (orphan)
        elif in_orm and not in_update and not in_detail:
            status = "orm_only"        # ORM-mapped but not in either schema
        else:
            status = "other"

        rows.append({
            "col": col,
            "in_orm": in_orm,
            "in_update": in_update,
            "in_detail": in_detail,
            "ui": ui_n,
            "non_null": non_null,
            "status": status,
        })

    from collections import defaultdict
    by_status = defaultdict(list)
    for r in rows:
        by_status[r["status"]].append(r)

    lines = []
    lines.append("# crm_leads CRM Round-Trip Audit")
    lines.append("")
    lines.append(f"Total columns: **{len(rows)}**. Total rows: 866,127.")
    lines.append("")
    lines.append("## The round-trip test")
    lines.append("")
    lines.append("For each column we check 4 conditions:")
    lines.append("- **ORM** — declared on `CrmLead` class (writable via setattr loop)")
    lines.append("- **Update** — field in `LeadUpdateRequest` Pydantic schema (PATCH accepts it)")
    lines.append("- **Detail** — field in `LeadDetail` Pydantic schema (GET returns it)")
    lines.append("- **UI** — `fieldKey=\"<col>\"` or `lead.<col>` in `DetailSections.tsx` or `LeadDetailSalesforce.tsx`")
    lines.append("")
    lines.append("`non_null` is the count of populated rows — informational only.")
    lines.append("A column with 0 non-NULL but full round-trip wiring is still LIVE — the user just hasn't typed in it yet.")
    lines.append("")
    lines.append("## Verdict summary")
    lines.append("")
    lines.append("| Status | Count | Meaning |")
    lines.append("|---|---:|---|")
    lines.append(f"| `live_round_trip` | {len(by_status['live_round_trip'])} | Full CRM loop wired — user CAN edit and see this column |")
    lines.append(f"| `api_only`        | {len(by_status['api_only'])} | API accepts PATCH and returns on GET, but no CRM UI field |")
    lines.append(f"| `read_only`       | {len(by_status['read_only'])} | GET returns it but PATCH ignores (usually computed) |")
    lines.append(f"| `write_only`      | {len(by_status['write_only'])} | PATCH accepts but GET drops (orphan plumbing) |")
    lines.append(f"| `orm_only`        | {len(by_status['orm_only'])} | ORM-mapped but not in either Pydantic schema |")
    lines.append(f"| `no_orm`          | {len(by_status['no_orm'])} | Column exists in DB but no ORM mapping (CPTS-managed) |")
    lines.append("")

    for status in ["live_round_trip", "api_only", "read_only", "write_only", "orm_only", "no_orm"]:
        rs = by_status[status]
        if not rs:
            continue
        lines.append(f"## {status} ({len(rs)} cols)")
        lines.append("")
        lines.append("| Column | ORM | Update | Detail | UI renders | Non-NULL rows |")
        lines.append("|---|:-:|:-:|:-:|:-:|---:|")
        for r in sorted(rs, key=lambda x: (-x["ui"], -x["non_null"], x["col"])):
            lines.append(
                f"| `{r['col']}` | {'Y' if r['in_orm'] else '-'} | "
                f"{'Y' if r['in_update'] else '-'} | "
                f"{'Y' if r['in_detail'] else '-'} | "
                f"{r['ui']} | {r['non_null']} |"
            )
        lines.append("")

    OUT.write_text("\n".join(lines))
    print(f"\nWrote round-trip audit to {OUT}")
    print(f"Summary: " + " ".join(f"{k}={len(v)}" for k, v in by_status.items()))


if __name__ == "__main__":
    main()
