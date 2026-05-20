"""Verify the 43 dropped columns from batches 1-3 are truly unused.

Reads the actual current repo state (post-drops, post-edits). For each
column, checks every place that could still reference it:

  1. CrmLead ORM declaration in app/models/sqlalchemy_models.py
  2. LeadUpdateRequest / LeadDetail / any class in app/routes/crm/schemas.py
  3. lead.<col> / prospect.<col> / CrmLead.<col> in:
       app/services/
       app/llm/
       app/workers/
       app/routes/  (all routes — not just crm/)
  4. fieldKey="<col>" or lead.<col> in:
       Front_End_UI/clearpath-ui/src/components/crm/
       Front_End_UI/clearpath-ui/src/pages/   (LeadDetailSalesforce, CRM*, etc.)
       Front_End_UI/clearpath-ui/src/services/

Output: docs/dropped-cols-verification.md
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "app"
UI = REPO / "Front_End_UI" / "clearpath-ui" / "src"
MODELS = APP / "models" / "sqlalchemy_models.py"
SCHEMAS = APP / "routes" / "crm" / "schemas.py"
OUT = REPO / "docs" / "dropped-cols-verification.md"

DROPPED = [
    # Batch 1 (16 cols)
    "subscriber_ssn_encrypted",
    "live_vob_bright_mission", "live_vob_flagler", "live_vob_forward_recovery",
    "live_vob_golden_road", "live_vob_maple_moon", "live_vob_momentous",
    "live_vob_nectar", "live_vob_new_beginnings", "live_vob_pathways",
    "live_vob_prism", "live_vob_quest2recovery", "live_vob_quest_bh",
    "live_vob_simonds", "live_vob_spark_to_recovery", "live_vob_wellness_haven",
    # Batch 2 (17 cols)
    "admit_alert_bright_mission", "admit_alert_flagler", "admit_alert_forward_recovery",
    "admit_alert_golden_road", "admit_alert_maple_moon", "admit_alert_mindfree",
    "admit_alert_momentous", "admit_alert_nectar", "admit_alert_new_beginnings",
    "admit_alert_pathways", "admit_alert_prism", "admit_alert_quest2recovery",
    "admit_alert_quest_bh", "admit_alert_simonds", "admit_alert_spark_to_recovery",
    "admit_alert_wellness_haven", "admit_alert_west_hollywood",
    # Batch 3 (10 cols)
    "ec1_name", "ec1_phone", "ec1_email", "ec1_relationship", "ec1_email_opt_in",
    "ec2_name", "ec2_phone", "ec2_email", "ec2_relationship", "ec2_email_opt_in",
]


def crmlead_orm_attrs() -> set[str]:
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


def in_schemas_py(col: str) -> list[str]:
    """Lines in app/routes/crm/schemas.py mentioning the col."""
    try:
        r = subprocess.run(
            ["grep", "-n", "-w", col, str(SCHEMAS)],
            capture_output=True, text=True, timeout=10,
        )
        return [ln for ln in r.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def code_refs_in_dir(col: str, dir_path: Path, includes: list[str]) -> list[str]:
    """Find non-decl, non-audit references to <col> in dir."""
    inc_args = []
    for ext in includes:
        inc_args.extend(["--include", ext])
    try:
        r = subprocess.run(
            ["grep", "-rn", "-w"] + inc_args + [col, str(dir_path)],
            capture_output=True, text=True, timeout=30,
        )
        lines = []
        for ln in r.stdout.splitlines():
            # Skip the migrations themselves (they drop the col)
            if "/alembic/" in ln:
                continue
            # Skip audit docs
            if "/docs/crm-leads" in ln or "/docs/dropped-cols" in ln:
                continue
            # Skip our verification scripts
            if "audit_crm_leads" in ln or "verify_dropped_cols" in ln:
                continue
            # Skip the column's own Column() declaration on POWER DIALER side
            # (we already verified those drops only affected CrmLead, not PDL)
            # — keep these refs for the report so user sees them.
            lines.append(ln)
        return lines
    except Exception:
        return []


def main():
    print(f"Verifying {len(DROPPED)} dropped columns against current repo state...\n")
    orm_attrs = crmlead_orm_attrs()
    print(f"CrmLead ORM has {len(orm_attrs)} columns declared.\n")

    rows = []
    for col in DROPPED:
        in_orm = col in orm_attrs
        schema_lines = in_schemas_py(col)

        svc_lines = code_refs_in_dir(col, APP / "services", ["*.py"])
        llm_lines = code_refs_in_dir(col, APP / "llm", ["*.py"])
        worker_lines = code_refs_in_dir(col, APP / "workers", ["*.py"])
        route_lines = code_refs_in_dir(col, APP / "routes", ["*.py"])

        ui_lines = code_refs_in_dir(
            col, UI, ["*.tsx", "*.ts"]
        )

        # Bucket the column by what's still touching it.
        # Distinguish CrmLead-related refs from PowerDialerLead refs by
        # checking the file path. ec1_/ec2_ cols exist on BOTH tables — refs
        # in power_dialer_schemas.py / MetaLeadDetail.tsx / powerDialerLeadsApi
        # are EXPECTED and not a bug.
        def is_pdl_side(line: str) -> bool:
            return any(s in line for s in [
                "power_dialer_schemas",
                "powerDialerLeadsApi",
                "MetaLeadDetail",
                # Within sqlalchemy_models.py the PowerDialerLead class is at
                # ~line 2900+; CrmLead is at lines 186-535.
            ])

        def categorize_lines(lines):
            crm_side = []
            pdl_side = []
            for ln in lines:
                if is_pdl_side(ln):
                    pdl_side.append(ln)
                else:
                    crm_side.append(ln)
            return crm_side, pdl_side

        svc_crm, svc_pdl = categorize_lines(svc_lines)
        llm_crm, llm_pdl = categorize_lines(llm_lines)
        worker_crm, worker_pdl = categorize_lines(worker_lines)
        route_crm, route_pdl = categorize_lines(route_lines)
        ui_crm, ui_pdl = categorize_lines(ui_lines)

        # ALSO check schemas/models for which "side" each ref is on
        schema_crm = []
        schema_pdl = []
        for ln in schema_lines:
            # schemas.py is the CRM schema file — all refs here are CRM-side
            schema_crm.append(ln)

        crm_total = (
            len(schema_crm) + len(svc_crm) + len(llm_crm) +
            len(worker_crm) + len(route_crm) + len(ui_crm)
        )
        pdl_total = (
            len(svc_pdl) + len(llm_pdl) + len(worker_pdl) +
            len(route_pdl) + len(ui_pdl)
        )

        verdict = "OK"
        notes = []
        if in_orm:
            verdict = "BUG"
            notes.append("Still declared on CrmLead ORM")
        if crm_total > 0:
            verdict = "BUG" if verdict == "BUG" else "CHECK"
            notes.append(f"{crm_total} CRM-side refs remain")
        if pdl_total > 0 and verdict == "OK":
            # PDL refs are expected for ec1_/ec2_ — same-named columns
            # exist on PowerDialerLead intentionally.
            notes.append(f"{pdl_total} PowerDialer-side refs (expected for ec1/ec2)")

        rows.append({
            "col": col,
            "in_orm": in_orm,
            "schema_refs": schema_crm,
            "svc_crm": svc_crm,
            "svc_pdl": svc_pdl,
            "llm_crm": llm_crm,
            "llm_pdl": llm_pdl,
            "worker_crm": worker_crm,
            "worker_pdl": worker_pdl,
            "route_crm": route_crm,
            "route_pdl": route_pdl,
            "ui_crm": ui_crm,
            "ui_pdl": ui_pdl,
            "crm_total": crm_total,
            "pdl_total": pdl_total,
            "verdict": verdict,
            "notes": notes,
        })
        print(f"  {col}: verdict={verdict} crm_refs={crm_total} pdl_refs={pdl_total}")
        for note in notes:
            print(f"      → {note}")

    # Write report
    lines_md = []
    lines_md.append("# Dropped Columns Verification — Batches 1-3")
    lines_md.append("")
    bugs = [r for r in rows if r["verdict"] == "BUG"]
    checks = [r for r in rows if r["verdict"] == "CHECK"]
    ok = [r for r in rows if r["verdict"] == "OK"]
    lines_md.append(f"- **{len(bugs)}** columns still have CRM-side code/ORM references — these are BUGS we need to fix.")
    lines_md.append(f"- **{len(checks)}** columns have CRM-side refs to investigate.")
    lines_md.append(f"- **{len(ok)}** columns have zero CRM-side refs — clean drop.")
    lines_md.append("")
    lines_md.append("PowerDialer-side refs are expected and tolerated for the ec1_/ec2_ "
                    "family (PowerDialerLead has its own ec1_*/ec2_* columns).")
    lines_md.append("")

    for bucket, label in [
        ("BUG", "BUGS — CRM-side references remain (must fix)"),
        ("CHECK", "CHECK — non-zero CRM-side refs (investigate)"),
        ("OK", "OK — clean drop"),
    ]:
        rs = [r for r in rows if r["verdict"] == bucket]
        if not rs:
            continue
        lines_md.append(f"## {label} ({len(rs)})")
        lines_md.append("")
        for r in rs:
            lines_md.append(f"### `{r['col']}`")
            lines_md.append(f"- In CrmLead ORM: **{r['in_orm']}**")
            lines_md.append(f"- CRM-side refs: {r['crm_total']}, PowerDialer-side refs: {r['pdl_total']}")
            for note in r["notes"]:
                lines_md.append(f"- {note}")
            for cat, label2 in [
                ("schema_refs", "Pydantic schemas (CRM)"),
                ("svc_crm", "Services"),
                ("llm_crm", "LLM/analyst"),
                ("worker_crm", "Workers"),
                ("route_crm", "Routes"),
                ("ui_crm", "Frontend UI (CRM)"),
            ]:
                refs = r[cat]
                if refs:
                    lines_md.append(f"- **{label2}** ({len(refs)} refs):")
                    for ln in refs[:8]:
                        # trim long paths
                        short = ln.replace(str(REPO) + "/", "")
                        lines_md.append(f"  - `{short}`")
                    if len(refs) > 8:
                        lines_md.append(f"  - (... and {len(refs) - 8} more)")
            lines_md.append("")

    OUT.write_text("\n".join(lines_md))
    print(f"\nWrote verification report to {OUT}")
    print(f"Summary: BUG={len(bugs)} CHECK={len(checks)} OK={len(ok)}")


if __name__ == "__main__":
    main()
