# Facility attribution — keep vs. derive

One-page reference for the Epic 12 / Phase 4 rearchitect that moved
attribution-style `facility_id` from stamped columns to read-time
derivation.

## The split

Two categories of facility-scoped tables, two patterns.

### Keep `facility_id` as a stamped column

These rows are **generated for** a specific facility, with no upstream
attribution source to derive from. The column is part of the row's
identity. Stays as today.

| Table | Why it stays |
|---|---|
| `synth_report_takeaways` | Generated per-(org, facility, report_type, window). Dedup query uses `facility_id IS NOT DISTINCT FROM`. |
| `clarion_briefs` | Generated per-(org, facility, module, day). |
| `crm_leads` | Single-tenant (Flagler today). Revisit when CRM goes multi-tenant. |
| `organization_salesforce_opportunities` | Phase 3.6 sibling kept as-is. |
| (User/membership tables, joins) | `user_facility_assignments.facility_id` etc — primary-key column. |

### Derive `facility_id` at read time

These rows are written by syncs (CPTS Backend, Meta Pipeline). The
syncs don't know — and don't care — which facility a row belongs to.
Clarion derives facility on every read via `FacilityResolver` caches
plus mapping tables. When an override changes, the next read returns
the new facility — no migration, no worker, no drift.

| Table | Derivation source |
|---|---|
| `call_level_data` | `tracking_number` (formatted phone) → `organization_ctm_tracking_numbers.facility_id` |
| `campaign_performance` (Google Ads) | `customer_id` → `organization_google_ads_accounts.facility_id` OR `campaign_id` → `facility_campaign_overrides` |
| `meta_ads_insights_daily` | `account_id` → `organization_meta_ads_accounts.facility_id` OR `campaign_id` → `facility_campaign_overrides` |
| `organization_meta_leads` | `campaign_id` → meta account/override (same as insights) |
| `organization_salesforce_leads` | `lead_source` → `facility_lead_source_overrides` |

## How to consume from code

The single entry point is `app/services/facility_derivation.py`:

```python
from app.services.facility_derivation import (
    derive_call_facility,
    derive_campaign_perf_facility,
    derive_meta_insights_facility,
    derive_meta_leads_facility,
    derive_sf_lead_facility,
)
from app.services.facility_resolver import FacilityResolver

# In a Celery worker or async-handler scope:
resolver = FacilityResolver.warm_for_org(db, org_id)
query = db.query(CallLevelData).filter(CallLevelData.organization_id == org_id)
query = derive_call_facility(query, facility_id, resolver)  # adds facility scope
```

Conventions every helper follows:
- `facility_id=None` → query unchanged (all-facilities mode for org admins)
- Facility with no mapped accounts/numbers → query filters to zero rows
  (sentinel match) instead of leaking org-wide data
- Caches via `FacilityResolver.warm_for_org` so per-call lookups stay O(1)

## How to add a new fact table

1. Decide: does it have an upstream attribution source, or is it
   generated for a facility?
2. If upstream → write a new `derive_<table>_facility(query, facility_id,
   resolver)` helper and a unit test in
   `tests/test_facility_derivation.py`. Don't add `facility_id`
   to the model.
3. If identity → add `facility_id` as a real column (FK to
   `facilities.id`), stamp it at create time, scope reads via the
   existing `apply_facility_filter` in `app/core/tenant.py`.

## What the syncs (CPTS / Meta Pipeline) need to do

**Nothing.** That's the whole point of the rearchitect.

Phase 4 originally specified per-sync changes (4.1 CTM, 4.2 SF, 4.4
Google Ads) that asked CPTS / Meta Pipeline to call the FacilityResolver
at write time. Those tickets are obsolete — the syncs continue writing
rows exactly as they do today.

## Reassignment semantics

Changing a mapping is now O(1):

```sql
-- Reassign Campaign 12345 from Facility A → Facility B:
UPDATE facility_campaign_overrides
SET facility_id = '<facility-B-uuid>'
WHERE platform = 'google' AND account_id = '...' AND campaign_id = '12345';
```

Next query through `derive_campaign_perf_facility(...)` returns the new
mapping. No backfill of `campaign_performance` rows, no worker tick to
wait for, no drift window. The FacilityResolver's per-request cache is
rebuilt on every new resolver instance (no TTL).

## Related code

- `app/services/facility_resolver.py` — caches + methods (warm_for_org, resolve_*, get_facility_*)
- `app/services/facility_derivation.py` — read-time query helpers
- `app/core/tenant.py::apply_facility_filter` — Phase 3 helper for tables that KEEP `facility_id`

## Migrations

- `223_add_facility_id_to_synth_substrate_tables` — added facility_id to synth/sf-opp/campaign tables (Phase 3.6 completion)
- `224_add_facility_id_to_clarion_briefs` — kept (identity table)
- `227_drop_facility_id_from_sync_tables` — drops the 5 sync columns + reverts call_level_data RLS to org-only
