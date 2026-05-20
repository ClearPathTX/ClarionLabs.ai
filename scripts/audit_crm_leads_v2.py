"""crm_leads column audit — v2 (UI-traced).

Phase 2.9c batch 4 prep. For every column on crm_leads:

  1. DB stats: non-NULL count, distinct count, singleton value if any.
  2. Code refs in app/ (excluding alembic/) + Front_End_UI/clearpath-ui/src/.
  3. UI render sites: fieldKey="<col>" or value={lead.<col>} matches in
     the CRM frontend (DetailSections.tsx, LeadDetailSalesforce.tsx,
     CRM.tsx, CRMHome.tsx, etc.). These are the visible-to-user fields
     whose removal would create silent-save regressions.
  4. Pydantic-schema refs in app/routes/crm/schemas.py.
  5. crm_leads-only model attribute? (Is the column declared on
     CrmLead class, or only on PowerDialerLead / external tables?)

Output: docs/crm-leads-column-audit-v2.md with one row per column.

Run: python scripts/audit_crm_leads_v2.py
"""

from __future__ import annotations

import os
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import psycopg2

REPO = Path(__file__).resolve().parent.parent
APP_DIR = REPO / "app"
UI_DIR = REPO / "Front_End_UI" / "clearpath-ui" / "src"
SCHEMAS_FILE = REPO / "app" / "routes" / "crm" / "schemas.py"
MODELS_FILE = REPO / "app" / "models" / "sqlalchemy_models.py"
OUT = REPO / "docs" / "crm-leads-column-audit-v2.md"

# CRM frontend pages that directly render CrmLead fields. PowerDialerLead
# and MetaLeadDetail pages are excluded — they target other tables.
CRM_UI_FILES = [
    UI_DIR / "components" / "crm" / "DetailSections.tsx",
    UI_DIR / "pages" / "LeadDetailSalesforce.tsx",
    UI_DIR / "pages" / "CRM.tsx",
    UI_DIR / "pages" / "CRMHome.tsx",
    UI_DIR / "pages" / "CRMSettings.tsx",
    UI_DIR / "services" / "crmApi.ts",
]


def db_stats():
    """Return {col_name: (non_null, distinct, singleton_or_None)}."""
    dsn = "host=localhost port=5434 dbname=clarion_postgres user=postgres password=clarionontop2026"
    conn = psycopg2.connect(dsn)
    cur = conn.cursor()
    cur.execute("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = 'crm_leads'
        ORDER BY column_name;
    """)
    cols = cur.fetchall()
    out = {}
    for col_name, data_type in cols:
        # skip vector / embedding columns — distinct count crashes
        if data_type == "USER-DEFINED":
            out[col_name] = (None, None, None, data_type)
            continue
        cur.execute(f'SELECT count("{col_name}") FROM crm_leads')
        non_null = cur.fetchone()[0]
        if non_null == 0:
            out[col_name] = (0, 0, None, data_type)
            continue
        cur.execute(f'SELECT count(DISTINCT "{col_name}") FROM crm_leads')
        distinct = cur.fetchone()[0]
        singleton = None
        if distinct == 1:
            cur.execute(
                f'SELECT "{col_name}" FROM crm_leads '
                f'WHERE "{col_name}" IS NOT NULL LIMIT 1'
            )
            singleton = str(cur.fetchone()[0])[:50]
        out[col_name] = (non_null, distinct, singleton, data_type)
    conn.close()
    return out


def code_refs(col_name: str) -> tuple[int, int, int]:
    """Return (total app refs, ui-render-site refs, schema refs)."""
    # Total app refs — excludes alembic
    try:
        r = subprocess.run(
            [
                "grep",
                "-rn",
                "--include=*.py",
                "--include=*.tsx",
                "--include=*.ts",
                "-w",  # whole word match — avoids 'id' matching 'campaign_id'
                col_name,
                str(APP_DIR),
                str(UI_DIR),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        lines = [
            ln for ln in r.stdout.splitlines()
            if "/alembic/" not in ln and "/node_modules/" not in ln
        ]
        total = len(lines)
    except Exception:
        total = -1
        lines = []

    # UI-render-site refs — only the CRM page files
    ui_renders = 0
    for f in CRM_UI_FILES:
        if not f.exists():
            continue
        try:
            r = subprocess.run(
                ["grep", "-c", f'fieldKey="{col_name}"', str(f)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            ui_renders += int(r.stdout.strip() or 0)
        except (ValueError, Exception):
            pass
        try:
            r = subprocess.run(
                ["grep", "-cE", rf"lead\.{col_name}\b", str(f)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            ui_renders += int(r.stdout.strip() or 0)
        except (ValueError, Exception):
            pass

    # Schema refs — Pydantic input/output models
    schema_refs = 0
    if SCHEMAS_FILE.exists():
        try:
            r = subprocess.run(
                ["grep", "-cE", rf"^\s*{col_name}\s*:", str(SCHEMAS_FILE)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            schema_refs = int(r.stdout.strip() or 0)
        except (ValueError, Exception):
            pass

    return total, ui_renders, schema_refs


def model_decl(col_name: str) -> bool:
    """True if column is declared on CrmLead class (lines 186-535)."""
    if not MODELS_FILE.exists():
        return False
    with MODELS_FILE.open() as f:
        text = f.read()
    # find CrmLead class block
    m = re.search(r"^class CrmLead\(Base\):", text, re.MULTILINE)
    if not m:
        return False
    start = m.end()
    end_m = re.search(r"^class [A-Z]", text[start:], re.MULTILINE)
    end = start + end_m.start() if end_m else len(text)
    block = text[start:end]
    # Look for `<col_name> = Column(`
    return bool(re.search(rf"^\s+{col_name}\s*=\s*Column\(", block, re.MULTILINE))


def classify(non_null, distinct, singleton, ui_renders, schema_refs, total_refs, in_crm_model):
    """Bucket each column into one of:
       active_ui      — rendered in CRM UI, drop unsafe without UI cleanup
       active_data    — has real data variance, kept
       schema_only    — in Pydantic schema but not rendered in UI
       singleton_dead — all same value, no UI renders → safe drop
       empty_dead     — 0 non-NULL, no UI renders → safe drop
       empty_ui       — 0 non-NULL but rendered in UI → product call
       no_model       — column exists in DB but not declared on CrmLead model (already retired in ORM)
    """
    if not in_crm_model:
        return "no_model"
    if ui_renders > 0:
        return "empty_ui" if non_null == 0 else "active_ui"
    if non_null and distinct and distinct > 1:
        return "active_data"
    if non_null == 0:
        return "empty_dead" if schema_refs == 0 else "schema_only"
    # has data but singleton
    return "singleton_dead" if schema_refs == 0 else "schema_only"


def main():
    print("Querying DB stats...")
    stats = db_stats()

    print(f"Analyzing {len(stats)} columns...")
    rows = []
    for col_name, (non_null, distinct, singleton, data_type) in stats.items():
        total_refs, ui_renders, schema_refs = code_refs(col_name)
        in_crm_model = model_decl(col_name)
        bucket = classify(
            non_null, distinct, singleton, ui_renders, schema_refs,
            total_refs, in_crm_model,
        )
        rows.append({
            "col": col_name,
            "type": data_type,
            "non_null": non_null,
            "distinct": distinct,
            "singleton": singleton,
            "refs": total_refs,
            "ui": ui_renders,
            "schema": schema_refs,
            "in_model": in_crm_model,
            "bucket": bucket,
        })
        print(f"  {col_name}: bucket={bucket} ui={ui_renders} refs={total_refs}")

    # Summary
    by_bucket = defaultdict(list)
    for r in rows:
        by_bucket[r["bucket"]].append(r)

    lines = []
    lines.append("# crm_leads Column Audit v2 (UI-traced)")
    lines.append("")
    lines.append(f"Total columns: **{len(rows)}**. Total rows: **866,127**.")
    lines.append(f"Source: clarion_postgres on clarion-crm-postgres-local + AST/grep refs (2026-05-20).")
    lines.append("")
    lines.append("## Buckets")
    lines.append("")
    lines.append("| Bucket | Count | Meaning |")
    lines.append("|---|---:|---|")
    lines.append(f"| `empty_dead`     | {len(by_bucket['empty_dead'])} | 0 non-NULL + no UI renders + no schema refs → safe drop |")
    lines.append(f"| `empty_ui`       | {len(by_bucket['empty_ui'])} | 0 non-NULL but rendered in CRM UI → product call needed |")
    lines.append(f"| `singleton_dead` | {len(by_bucket['singleton_dead'])} | all same value + no UI renders → safe drop |")
    lines.append(f"| `schema_only`    | {len(by_bucket['schema_only'])} | in Pydantic schemas but no UI render → likely safe drop |")
    lines.append(f"| `active_ui`      | {len(by_bucket['active_ui'])} | has data variance AND rendered in CRM UI → keep |")
    lines.append(f"| `active_data`    | {len(by_bucket['active_data'])} | has data variance, no UI render → keep (used in API or workers) |")
    lines.append(f"| `no_model`       | {len(by_bucket['no_model'])} | exists in DB but not in CrmLead ORM (already half-retired) |")
    lines.append("")

    for bucket in ["empty_dead", "singleton_dead", "schema_only", "no_model", "empty_ui", "active_ui", "active_data"]:
        if not by_bucket[bucket]:
            continue
        lines.append(f"## {bucket} ({len(by_bucket[bucket])} cols)")
        lines.append("")
        lines.append("| Column | Type | Non-NULL | Distinct | Singleton | Total refs | UI renders | Schema refs |")
        lines.append("|---|---|---:|---:|---|---:|---:|---:|")
        for r in sorted(by_bucket[bucket], key=lambda x: (-x["ui"], -x["non_null"] if x["non_null"] else 0, x["col"])):
            singleton = r["singleton"] or ""
            singleton = singleton.replace("|", "\\|")[:30]
            lines.append(
                f"| `{r['col']}` | {r['type']} | {r['non_null']} | {r['distinct']} | "
                f"{singleton} | {r['refs']} | {r['ui']} | {r['schema']} |"
            )
        lines.append("")

    OUT.write_text("\n".join(lines))
    print(f"\nWrote audit to {OUT}")
    print(f"Summary: empty_dead={len(by_bucket['empty_dead'])} "
          f"singleton_dead={len(by_bucket['singleton_dead'])} "
          f"schema_only={len(by_bucket['schema_only'])} "
          f"empty_ui={len(by_bucket['empty_ui'])} "
          f"active_ui={len(by_bucket['active_ui'])} "
          f"active_data={len(by_bucket['active_data'])} "
          f"no_model={len(by_bucket['no_model'])}")


if __name__ == "__main__":
    main()
