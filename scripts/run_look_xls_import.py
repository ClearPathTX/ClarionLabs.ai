"""
One-time script: Process LOOKxls.xls through the insurance normalizer
and attempt live Stedi 270/271 eligibility checks for each record.

Usage:
    python scripts/run_look_xls_import.py
"""
import os, sys, asyncio, json
from datetime import datetime, date
from html.parser import HTMLParser
from typing import Optional, List, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from loguru import logger
from app.services.insurance_normalizer import normalize_insurance
from app.services.stedi_service import StediService


# ── HTML-XLS parser ────────────────────────────────────────────────────────

class _HTMLTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.headers = [], []
        self._cur_row, self._cur_cell, self._in_cell, self._hdr_done = [], "", False, False

    def handle_starttag(self, tag, _attrs):
        if tag in ("td", "th"):
            self._in_cell, self._cur_cell = True, ""

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._cur_row.append(self._cur_cell.strip())
            self._in_cell = False
        elif tag == "tr" and self._cur_row:
            if not self._hdr_done:
                self.headers = [h.strip() for h in self._cur_row]
                self._hdr_done = True
            else:
                self.rows.append(self._cur_row[:])
            self._cur_row = []

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell += data

    def handle_entityref(self, name):
        if self._in_cell and name == "amp":
            self._cur_cell += "&"


def parse_xls(path: str) -> List[Dict]:
    with open(path, encoding="ISO-8859-1") as f:
        content = f.read()
    p = _HTMLTableParser()
    p.feed(content)
    _MAP = {
        "first name": "first_name", "last name": "last_name",
        "dob": "dob", "insurance": "insurance",
        "plan type": "plan_type", "group id": "group_id",
        "lead source": "lead_source", "stage status": "stage_status",
        "street": "street",
    }
    col_map = {i: _MAP[h.lower().strip()] for i, h in enumerate(p.headers) if h.lower().strip() in _MAP}
    records = []
    for row in p.rows:
        r = {v: "" for v in _MAP.values()}
        for i, key in col_map.items():
            r[key] = row[i].strip() if i < len(row) else ""
        records.append(r)
    return records


def parse_date(s: str) -> Optional[date]:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


# ── Payer fallback chains ───────────────────────────────────────────────────
#
# When a generic/hub payer returns unknown after 3 passes, try these alternate
# payer IDs (demo-only, no member/group ID) in order.
#
# QDTRP = BCBS Texas (BlueCard routing hub) — used when we have generic "Blue
#   Cross Blue Shield" with no state hint. The hub won't recognise out-of-TX
#   members; we fan out to other major BCBS state plans.
#
# LAESW = Anthem Blue Cross CA — used for generic "Anthem" / "Anthem BCBS"
#   with no state. Fan out to Anthem plans in other common behavioural-health
#   states (OH, IN, GA, WI, VA, CO, KY, NV, MO, CT routing via TX).
#
PAYER_FALLBACK_CHAINS: Dict[str, List[str]] = {
    # Generic BCBS → try major state plans
    "QDTRP": [
        "DTQAZ",  # BCBS Illinois
        "ULXRI",  # Florida Blue
        "EWDCI",  # BCBS Massachusetts
        "SPWHX",  # BCBS Michigan
        "VDCLI",  # BCBS Georgia
        "UPICO",  # BCBS North Carolina
        "DCIYM",  # BCBS Alabama
        "NYNYD",  # BCBS South Carolina
        "OLQXL",  # Empire BCBS New York
        "SRICT",  # Highmark (PA)
        "PYJGI",  # Wellmark (IA/SD)
        "BSNZF",  # Premera (WA/AK)
    ],
    # Generic Anthem → try Anthem state plans
    "LAESW": [
        "RVDFM",  # Anthem BCBS Ohio
        "VIVLO",  # Anthem BCBS Indiana
        "VDCLI",  # Anthem BCBS Georgia
        "VLFZU",  # Anthem BCBS Wisconsin
        "TAUOB",  # Blue Shield of California (separate from Anthem CA)
    ],
}

# Group-number prefix hints for Anthem state routing.
# Anthem national employer contracts often embed a state code at the start of
# the group number (e.g. "GA8374M003" → Georgia).
_ANTHEM_GROUP_PREFIX_MAP: Dict[str, str] = {
    "GA": "VDCLI",  # Georgia
    "OH": "RVDFM",  # Ohio
    "IN": "VIVLO",  # Indiana
    "WI": "VLFZU",  # Wisconsin
    "VA": None,     # No verified ID yet — skip
    "CO": None,
    "KY": None,
}


def _anthem_payer_from_group(group_id: str) -> Optional[str]:
    """
    Infer Anthem state plan from group number prefix (e.g. "GA8374M003" → VDCLI).
    Returns verified Stedi payer ID or None.
    """
    prefix2 = group_id[:2].upper()
    result = _ANTHEM_GROUP_PREFIX_MAP.get(prefix2)
    return result  # may be None


# ── Main ───────────────────────────────────────────────────────────────────

async def main():
    xls_path = "/Users/benjamincastro/Downloads/LOOKxls.xls"
    records = parse_xls(xls_path)
    print(f"\n{'='*70}")
    print(f"  LOOKxls.xls — {len(records)} records")
    print(f"{'='*70}\n")

    svc = StediService()
    provider_npi  = os.getenv("DEFAULT_FACILITY_NPI", "1184384786")
    provider_name = os.getenv("DEFAULT_FACILITY_NAME", "Maple Moon Recovery")
    provider_tax  = os.getenv("DEFAULT_FACILITY_TAXONOMY", "324500000X")

    results = {
        "total": len(records), "normalized": 0, "attempted": 0,
        "success": 0, "failed": 0, "skipped": 0,
        "rows": []
    }

    for i, rec in enumerate(records):
        last_name  = rec.get("last_name", "").strip()
        first_name = rec.get("first_name", "").strip()
        dob_raw    = rec.get("dob", "").strip()
        insurance  = rec.get("insurance", "").strip()
        group_id   = rec.get("group_id", "").strip()
        plan_type  = rec.get("plan_type", "").strip()
        stage      = rec.get("stage_status", "").strip()

        row_result = {
            "row": i + 1,
            "name": f"{first_name} {last_name}".strip(),
            "dob": dob_raw,
            "raw_insurance": insurance,
            "group_id": group_id,
            "stage": stage,
            "payer_canonical": None,
            "stedi_payer_id": None,
            "payer_confidence": 0,
            "check_status": "skipped",
            "coverage_active": None,
            "coverage_status": None,
            "plan_name": None,
            "ind_deductible": None,
            "ind_oop_max": None,
            "coinsurance": None,
            "error": None,
        }

        # Normalize payer
        payer = normalize_insurance(insurance)
        row_result["payer_canonical"] = payer.canonical_name
        row_result["stedi_payer_id"]  = payer.stedi_payer_id
        row_result["payer_confidence"] = payer.confidence

        if payer.canonical_name:
            results["normalized"] += 1

        dob = parse_date(dob_raw)

        # Gate: need at minimum name + DOB + a resolvable commercial payer.
        # group_id is no longer required — records without one go straight to
        # the demo-only pass.
        can_check = (
            bool(last_name)
            and dob is not None
            and payer.is_commercial
            and payer.canonical_name is not None
            and (payer.stedi_payer_id is not None or payer.search_query is not None)
        )

        if not can_check:
            reasons = []
            if not last_name:              reasons.append("no last name")
            if not dob:                    reasons.append("no/invalid DOB")
            if not payer.is_commercial:    reasons.append(f"not commercial ({insurance!r})")
            if not payer.canonical_name:   reasons.append("payer unresolved")
            row_result["error"] = "Skipped: " + ", ".join(reasons)
            results["skipped"] += 1
            results["rows"].append(row_result)
            continue

        # Resolve payer ID — use hardcoded ID or search Stedi
        payer_id = payer.stedi_payer_id
        if not payer_id and payer.search_query:
            try:
                from app.services.smart_payer_service import get_smart_payer_service
                smart = get_smart_payer_service()
                found = smart.search_payers(payer.search_query, limit=1)
                if found:
                    payer_id = found[0].id
                    row_result["stedi_payer_id"] = payer_id
            except Exception as e:
                row_result["error"] = f"Payer search failed: {e}"
                results["skipped"] += 1
                results["rows"].append(row_result)
                continue

        if not payer_id:
            row_result["error"] = "Payer ID unresolvable"
            results["skipped"] += 1
            results["rows"].append(row_result)
            continue

        # ── Pass construction ───────────────────────────────────────────────
        # Pass 1: groupNumber (only when we have a group_id)
        # Pass 2: memberId    (same value; payers that need it there)
        # Pass 3: demo-only   (always; name + DOB, no ID)
        # Pass 4+: alternate payer IDs (demo-only) when passes 1-3 all fail
        #          and the original payer is a known generic hub.
        results["attempted"] += 1
        row_result["check_status"] = "attempted"

        print(f"[{i+1:3d}/{len(records)}] {first_name} {last_name} | {payer.canonical_name} ({payer_id}) | DOB {dob_raw} | ID {group_id or '—'}")

        def _is_lookup_failure(parsed: dict) -> bool:
            """True when the payer couldn't find the subscriber (worth retrying)."""
            if parsed.get("is_active"):
                return False
            aaa = parsed.get("aaa_errors") or []
            if aaa:
                return True
            status = (parsed.get("coverage_status") or "").lower()
            return status in ("", "unknown")

        # Core 3-pass sequence
        passes = []
        if group_id:
            passes.append(("groupNumber", payer_id, dict(member_id=None, group_number=group_id)))
            passes.append(("memberId",    payer_id, dict(member_id=group_id, group_number=None)))
        passes.append(("demo-only", payer_id, dict(member_id=None, group_number=None)))

        # Alternate-payer fallback passes (demo-only only)
        fallback_ids = list(PAYER_FALLBACK_CHAINS.get(payer_id, []))

        # For generic Anthem: if group_id prefix hints at a specific state plan,
        # bump that plan to the front of the fallback list.
        if payer_id == "LAESW" and group_id:
            hinted = _anthem_payer_from_group(group_id)
            if hinted and hinted in fallback_ids:
                fallback_ids.remove(hinted)
                fallback_ids.insert(0, hinted)
            elif hinted:
                fallback_ids.insert(0, hinted)

        for alt_id in fallback_ids:
            passes.append((f"alt-{alt_id}", alt_id, dict(member_id=None, group_number=None)))

        try:
            parsed = None
            resp = None
            used_pass = None
            used_payer_id = payer_id

            for pass_name, pass_payer_id, id_kwargs in passes:
                try:
                    _req, resp = await svc.check_eligibility(
                        payer_id=pass_payer_id,
                        first_name=first_name or "UNKNOWN",
                        last_name=last_name,
                        date_of_birth=dob,
                        provider_name=provider_name,
                        provider_npi=provider_npi,
                        provider_taxonomy=provider_tax,
                        max_retries=1,
                        **id_kwargs,
                    )
                    parsed = svc.parse_response(resp)
                    used_pass = pass_name
                    used_payer_id = pass_payer_id
                    if not _is_lookup_failure(parsed):
                        break
                except Exception as pass_err:
                    logger.debug(f"Pass {pass_name} ({pass_payer_id}) failed: {pass_err}")
                    continue
                await asyncio.sleep(0.2)

            row_result["check_status"]    = "success"
            row_result["coverage_active"] = parsed.get("is_active")
            row_result["coverage_status"] = parsed.get("coverage_status")
            row_result["plan_name"]       = parsed.get("plan_name")
            row_result["ind_deductible"]  = parsed.get("ind_deductible_total")
            row_result["ind_oop_max"]     = parsed.get("ind_oop_max")
            row_result["coinsurance"]     = parsed.get("coinsurance_percent")
            row_result["lookup_pass"]     = used_pass
            row_result["used_payer_id"]   = used_payer_id

            status_icon = "✅" if parsed.get("is_active") else ("❓" if (parsed.get("coverage_status") or "").lower() in ("", "unknown") else "❌")
            print(f"         {status_icon} [{used_pass}] Coverage: {parsed.get('coverage_status')} | "
                  f"Plan: {(parsed.get('plan_name') or '')[:30]} | "
                  f"Ded: ${parsed.get('ind_deductible_total') or 'N/A'} | "
                  f"OOP: ${parsed.get('ind_oop_max') or 'N/A'}")
            results["success"] += 1

        except Exception as e:
            err = str(e)
            row_result["check_status"] = "error"
            row_result["error"] = err[:200]
            print(f"         ⚠️  Error: {err[:120]}")
            results["failed"] += 1

        await asyncio.sleep(0.3)
        results["rows"].append(row_result)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'='*70}")
    print("  RESULTS SUMMARY")
    print(f"{'='*70}")
    print(f"  Total records   : {results['total']}")
    print(f"  Payer normalized: {results['normalized']}")
    print(f"  Skipped         : {results['skipped']} (missing data / non-commercial)")
    print(f"  Stedi checks    : {results['attempted']} attempted")
    print(f"    ✅ Success     : {results['success']}")
    print(f"    ❌ Failed      : {results['failed']}")
    print()

    errors = [r for r in results["rows"] if r["check_status"] == "error"]
    if errors:
        print("  Failed checks:")
        for r in errors[:10]:
            print(f"    Row {r['row']:3d} {r['name']:<25} {r['error'][:80]}")

    successes = [r for r in results["rows"] if r["check_status"] == "success"]
    if successes:
        active   = [r for r in successes if r.get("coverage_active")]
        inactive = [r for r in successes if not r.get("coverage_active") and (r.get("coverage_status") or "").lower() not in ("", "unknown")]
        unknown  = [r for r in successes if not r.get("coverage_active") and (r.get("coverage_status") or "").lower() in ("", "unknown")]
        print(f"  Active  (confirmed): {len(active)}")
        print(f"  Inactive (confirmed): {len(inactive)}")
        print(f"  Unknown (exhausted) : {len(unknown)}")

        if active:
            print("\n  Active coverage detail:")
            for r in active:
                print(f"    {r['name']:<25} | {r['payer_canonical']:<30} | pass={r.get('lookup_pass')} | "
                      f"Ded=${r['ind_deductible'] or 'N/A'} OOP=${r['ind_oop_max'] or 'N/A'}")

    skipped = [r for r in results["rows"] if r["check_status"] == "skipped"]
    skip_reasons: Dict[str, int] = {}
    for r in skipped:
        reason = r.get("error", "Unknown")
        skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
    if skip_reasons:
        print("\n  Skip reasons:")
        for reason, count in sorted(skip_reasons.items(), key=lambda x: -x[1]):
            print(f"    {count:3d}x  {reason}")

    # Pass breakdown
    from collections import Counter
    pass_counter: Counter = Counter()
    for r in successes:
        pass_counter[r.get("lookup_pass", "?")] += 1
    print("\n  Pass breakdown (successful checks):")
    for pass_name, count in pass_counter.most_common():
        print(f"    {count:3d}x  {pass_name}")

    out_path = "/Users/benjamincastro/Downloads/look_xls_stedi_results.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\n  Full results saved to: {out_path}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    asyncio.run(main())
