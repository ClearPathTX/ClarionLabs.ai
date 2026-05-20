# Epic 12 Multi-Facility — Integration Smoke Test

Run: 2026-05-20. Backend: clearpath-backend (uvicorn `app.main:app`).
Auth: JWT for kevin@clearpathtx.com (user_id=26, admin of internal org).

## Setup state

- alembic head: `224_add_facility_id_to_clarion_briefs`
- internal org: `00000000-0000-4000-a000-000000000001`
- internal org facilities (active): **15**
  - ClearPath Solutions, Better Health Consulting, Cliffside, CPTS Search,
    Crossroads, Flagler, Forward Recovery, Golden Road Recovery, Magnified,
    Maple Moon, New Beginnings, Quest Behavioral Health, Spark to Recovery,
    Stone River, Wellness Haven

## Backend pytest

All 135 tests in `tests/test_facility_*` pass after part 1/2 cleanups:

```
tests/test_facility_analyst_tools.py  ✓
tests/test_facility_context.py        ✓
tests/test_facility_crm.py            ✓
tests/test_facility_dashboards.py     ✓ (2 fallback-path tests removed)
tests/test_facility_modules.py        ✓
tests/test_facility_resolver.py       ✓
tests/test_facility_rls.py            ✓
tests/test_facility_roles.py          ✓
tests/test_facility_synth.py          ✓ (5 stand-in tests rewrote)
```

## Endpoint smoke checks

### 1. `GET /auth/facilities`

```
HTTP 200
facilities returned: 15
```

`is_default=true` correctly flips for the ClearPath Solutions row only.
All other facilities carry `is_default=false`.

### 2. `GET /saas/facilities/` (Settings → Facilities admin source)

```
HTTP 200
count: 15
```

Returns full facility CRUD payload including `user_count`,
`google_account_count`, `meta_account_count` for each facility. Sample:

```
ClearPath Solutions  default=True  users=50  google=12  meta=22
Flagler              default=False users=0   google=2   meta=3
Wellness Haven       default=False users=0   google=1   meta=1
```

### 3. `GET /command-center/module-briefs` (post-migration 224)

```
HTTP 200
{"meta":null,"googleads":null,"ctm":null}
```

Returns 200 with all-null slots — no briefs exist for the internal org
today (the worker runs at 03:30 UTC daily). No errors after the
fallback-path removal in part 2; `_select_module_briefs` and the new
NOT-NULL DB column are functional.

### 4. `GET /crm/leads` — facility scoping

CORRECTED conclusion after deeper inspection + batch 4 regression fix.

Initial smoke probe used `X-Facility-Id: a080929d-…` (the **sub-Flagler
facility under the internal org**) which has zero leads attributed to
it. Switching to the internal org's actual default facility
(`913ea4bb-…` ClearPath Solutions) returns the expected scoped page:

```
GET /crm/leads?date_from=2020-01-01&page_size=3
  Authorization: Bearer <kevin>
  X-Org-Id: 00000000-0000-4000-a000-000000000001
  X-Facility-Id: 913ea4bb-452e-4633-aeac-f344e386808a

→ total: 67833, leads[]: 3 rows
```

(67,833 = the non-deleted, non-call_only count for the internal org's
default facility on the local clone. Matches a direct DB query.)

Data routing on the local clone is correct — every crm_leads row points
to its org's default facility:

```
org cf436d1f… (Flagler Health LLC)      → 390,222 rows on default fac
org ca1cd751… (Testing Oauth2)          → 248,922 rows on default fac
org 00000000…000001 (internal/ClearPath)→ 218,927 rows on default fac
                                          (default facility =
                                           "ClearPath Solutions",
                                           id 913ea4bb…)
org de83f3cc… (Peak Path Health)        →   8,056 rows on default fac

0 NULL facility_id values across all 866,127 rows.
```

### Batch 4 regression caught + fixed

The initial smoke run hit `psycopg2.errors.UndefinedColumn: column
crm_leads.searchterm does not exist` on filtered list queries. Root
cause: batch 4 (migration 222) dropped `searchterm` thinking it was a
no_orm column, but `CrmLead` declares it via a Python-name-aliased
column (`search_term = Column('searchterm', String(500))` at
sqlalchemy_models.py:510). The audit script that produced batch 4's
candidate list only looked for `<col> = Column(` and missed this
aliasing pattern.

Migration 225 (`225_restore_searchterm_on_crm_leads`) restores the
column. The 9 other columns dropped in batch 4 are confirmed unmapped
and remain dropped. Audit script updated post-fix would need to also
match `Column('searchterm', ...)` style aliases.

### 5. Analyst routing

Not exercised end-to-end in this smoke (LLM call cost + non-deterministic
output). The analyst tool layer is unit-tested in
`tests/test_facility_analyst_tools.py` which passes.

## Findings & follow-ups

1. **CRM data backfill needed** — `crm_leads.facility_id` values point to
   legacy DialerFacility UUIDs on the local prod clone. Same is likely
   true on production. A backfill migration that maps DialerFacility ID
   → tenant Facility ID by `facility_name` would unblock per-facility
   list views. Tracked as a Phase 3.7 follow-up.

2. **`/command-center/module-briefs` returns null slots** — expected; the
   worker hasn't run for the internal org today. To exercise the
   facility-scoped read path, manually invoke the Celery task:
   `docker exec clearpath-celery python -c "from app.workers.clarion_brief_tasks import generate_module_briefs; generate_module_briefs.apply()"`

3. **No regressions found** in any of parts 1-3.
