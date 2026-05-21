# Technical Debt — Epic 12 Multi-Facility Follow-Ups

Items deferred during Epic 12 (multi-facility tenancy) that are NOT blockers
for shipping but should be tracked. Each entry includes scope, blast radius,
and a one-paragraph migration plan.

---

## 0. Facility attribution model (rearchitected — informational only)

The Phase 4 plan originally stamped `facility_id` on every sync row at
write time and required CPTS Backend / Meta Pipeline to know our mapping
rules. That was reversed: attribution is now derived at READ time via
`app/services/facility_derivation.py` + `FacilityResolver` caches. See
`docs/multi-facility/derivation-architecture.md` for the keep-vs-derive
split and how to add new fact tables.

Tickets 4.1 (CTM), 4.2 (Salesforce), 4.4 (Google Ads) become obsolete —
no sync-side work is required. The mapping change is instant when an
override row is updated; no backfill, no worker.

This entry is informational. There is no debt to pay off.

---

## 1. `facility_registry.py` → `FacilityResolver` consolidation

**Files affected:** `app/llm/facility_registry.py` (the file itself, 1015
lines) and 7 importers:
- `app/llm/call_analysis_api.py`
- `app/llm/cross_platform_insights.py`
- `app/llm/facility_matcher.py`
- `app/llm/google_insights.py`
- `app/llm/insights_generator.py`
- `app/llm/meta_insights.py`
- `app/llm/smart_query_parser.py`

**Why it's still in place:** `FacilityRegistry` pre-dates Epic 12. It does
two jobs (ad-account grouping + fuzzy name matching) and the canonical
Epic 12 replacement (`app/services/facility_resolver.py`) covers only the
first. The 7 importers all use the fuzzy-name path.

**Migration plan:**
1. Add fuzzy-name matching to `FacilityResolver` (or extract to a helper).
2. Migrate the 15 hardcoded internal-org mappings (`FACILITY_REGISTRY_DATA`,
   lines 78-217 of facility_registry.py) into seed data on the
   `facility_campaign_overrides` table (Phase 2.5b/c primitives).
3. Swap consumers one at a time. Each consumer can be its own small PR.
4. Delete `facility_registry.py` after all 7 consumers migrate.

**Estimated effort:** 1-2 weeks of focused work across 8 files. Not a
blocker for Epic 12 shipping — read paths work as-is.

**Owner:** TBD.

---

## 2. CRM `crm_leads` empty_ui columns — 116 cols of wired-but-unused UI

**Context:** Per `docs/crm-leads-column-audit-v2.md` and
`docs/crm-leads-usage-trace.md`, the CRM `crm_leads` table has 116
columns that are fully wired through the UI ↔ PATCH ↔ DB round-trip but
have never been populated by any user. They consume schema surface,
storage, and cognitive load on every CRM detail page render.

**Why they're still here:** Dropping them requires a per-family product
decision (do we retire the UI section, or activate the feature?). The
candidate families:
- Travel / Flight / Airline (~25 cols)
- `sec_*` secondary insurance (9 cols)
- `rx_*` prescriptions (3 cols)
- Refer-out workflow (8 cols)
- Patient demographics (5 cols)
- VOB / Benefits numerics (~15 cols)
- Marketing attribution IDs (~10 cols)
- Plus single-column outliers

**Plan when picked up:** product decision per family → if retire:
remove UI section in `LeadDetailSalesforce.tsx` and `DetailSections.tsx`
+ remove Pydantic schema fields + drop columns in a batch migration.
The audit script (`scripts/audit_crm_leads_v2.py`) is re-runnable to
refresh buckets after each batch.

**Estimated effort:** Per family: 30 min - 2 hours. Total to retire all:
~1 week if all families get the "retire" treatment.

**Owner:** Product + Eng.

---

## 3. `_HAS_TAKEAWAY_FACILITY` style introspection guards elsewhere

**Status:** Removed from `app/workers/synth_takeaway_tasks.py` in commit
`ff0070c3` (migration 223). Removed from `app/workers/clarion_brief_tasks.py`
and `app/routes/command_center_api.py` in commit `d0f487b7` (migration 224).

If a future agent introduces another "does this column exist yet?"
introspection guard, the pattern to follow is: ship the migration that
adds the column, then strip the guard. Don't leave transitional code in
the worker — it accumulates and makes the substrate state ambiguous.

---

## 4. `ec1_*` / `ec2_*` emergency contact retirement (deferred)

**Status:** Batch 3 of the `crm_leads` cleanup dropped these 10 columns
(commit `ca36e576`) but the live CRM still rendered the Emergency Contacts
section via `LeadDetailSalesforce.tsx`. Batch 3 was reverted (commit
`4d1160c9`) to keep the UI functional.

**Plan when picked up:** product decision — either keep the EC section
(no change needed) or retire it. If retiring: remove the section from
`LeadDetailSalesforce.tsx`, remove `EmergencyContactsSection` from
`DetailSections.tsx`, remove fields from `LeadUpdateRequest` / `LeadDetail`
Pydantic classes + crmApi.ts TS types + drop columns.

**Owner:** Product + Eng.

---

## 5. CPTS-orphaned columns on other tables

**Context:** Batch 4 (commit `5e264e20`) dropped 10 CPTS-orphaned columns
from `crm_leads` (CPTS no longer writes to that table). If CPTS has
stopped writing to other shared tables too, similar dead-column sweeps
may be worth running.

**Plan when picked up:** for each shared table (call_level_data,
campaign_performance, etc.), check if CPTS still owns it. If not, run a
per-table audit (same shape as `scripts/audit_crm_leads_v2.py`) to find
columns with historical data and no current ORM/UI/code consumers.

**Owner:** Eng.
