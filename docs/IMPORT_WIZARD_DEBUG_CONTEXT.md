# Import Wizard Debug Context

## What Was Built
The CRM Import Wizard was redesigned to handle real Salesforce Weekly Export ZIPs (270MB+, 400K+ rows). Branch: `CRM-upgrades`.

## Architecture
1. **Analyze** (`POST /crm/import-wizard/analyze`) — streams ZIP to `/tmp`, parses 100 sample rows per CSV, stores ~10KB session metadata in Redis
2. **Execute** (`POST /crm/import-wizard/execute`) — returns `job_id` immediately, runs import in background thread (dev) or Celery task (production)  
3. **Status** (`GET /crm/import-wizard/status/{job_id}`) — polls Redis for progress

## Key Files
- `app/routes/crm/import_wizard.py` — endpoints, sync fallback runs in `threading.Thread`
- `app/services/crm_import_service.py` — `CRMImportOrchestrator` with `execute_from_file()`, batch processing, progress callbacks
- `app/services/crm_import_mapper.py` — SF field maps for Lead/Contact/Account/Opportunity
- `app/workers/crm_import_tasks.py` — Celery task (not active in local dev, worker needs rebuild)
- `Front_End_UI/clearpath-ui/src/pages/DataImportWizard.tsx` — async execute + progress polling UI
- `Front_End_UI/clearpath-ui/src/services/crmApi.ts` — `importWizardApi.execute()` returns `{job_id}`, `importWizardApi.status(jobId)` polls progress

## The Real Salesforce ZIP (`WE_00D4x0000030CtOEAU_1.ZIP`, 270MB)
- Lead.csv: 404,738 rows, 111 cols, 268.6 MB
- Contact.csv: 56,361 rows, 69 cols, 22.8 MB
- Account.csv: 46,408 rows, 81 cols, 25.1 MB
- Opportunity.csv: 45,145 rows, 267 cols, 70.1 MB

## Current State: Import Works ✅ (all bugs fixed)
Full import completes successfully: 401K leads + 45K opportunities + 183K contacts + 43K accounts + 4.8K insurance records.

### Bugs Fixed This Session

**1. OOM Kill at ~395K leads (root cause: loading all rows into memory)**
- `execute_from_file()`'s `get_rows()` did `list(csv.DictReader(f))` which loaded 404K rows × 111 columns into a Python list (~2GB RAM). The Docker VM only has 7.6 GiB total, so the kernel OOM-killed uvicorn.
- **Fix**: `get_rows()` now returns a `(row_count, generator)` tuple. The generator yields one row at a time from disk (~5KB peak instead of ~2GB). `_run()` handles both tuple (streaming) and list (legacy) returns. `_import_object()` accepts a `sample` parameter for custom field type inference instead of passing all rows.

**2. RLS context lost between objects (was the originally suspected bug)**
- After `commit()` / `rollback()` / `expunge_all()`, PostgreSQL `SET ROLE app_user` and `SET app.current_org_id` were lost. Subsequent objects would query without org isolation.
- **Fix**: Added `_ensure_rls()` method to `CRMImportOrchestrator`. Called in `_run()` before each `_import_object()`, and after every `commit()+expunge_all()` and `rollback()` in all 4 import methods.

**3. pgvector INSERT type mismatch**
- `call_note_embedding` column (`Vector(1536)`) caused `DatatypeMismatch` during SQLAlchemy's `insertmanyvalues` batch INSERT — parameters cast to `::TEXT` instead of `::vector`.
- **Fix**: Added `server_default=sa.text("NULL")` to the column in `sqlalchemy_models.py`. SQLAlchemy now omits the column from INSERT when unset.

**4. Missing `crm_lead_insurance` table**
- The ORM model existed but the table was never created in the local DB.
- **Fix**: Created migration `137_crm_lead_insurance.py` and ran it via `psql` directly.

**5. Salesforce status values not normalized**
- Imported leads kept raw SF status values (`No Funds/State Insurance`, `New`, `Qualified`, etc.) instead of Clarion CRM statuses (`new`, `contacted`, `qualified`, `disqualified`, etc.). The Kanban board didn't recognize them.
- **Fix**: Added `_SF_STATUS_MAP` dict and `_normalize_status()` function in `crm_import_service.py`. Ran a one-time SQL UPDATE on 443K existing leads.

**6. Pydantic `qualifying_factors` / `labels` validation error**
- Salesforce export stored these as semicolon-delimited strings, but the schema expects `List[str]`.
- **Fix**: Added `@field_validator("qualifying_factors", "labels", mode="before")` to `LeadListItem` and `LeadDetail` in `schemas.py` that splits strings on `;`.

**7. Frontend nginx proxy too narrow + SPA route conflict**
- Nginx only proxied `/crm/(leads|calls|analytics|filters)` — new endpoints like `/crm/contacts`, `/crm/team`, `/crm/import-wizard`, etc. got served `index.html` instead.
- The SPA sub-route `^/crm/leads/.+` matched API paths like `/crm/leads/my` before the proxy rule.
- **Fix**: Expanded proxy rule to include all CRM sub-routes. Changed SPA rule to only match numeric IDs (`/crm/leads/\d+$`).

**8. Frontend `VITE_API_URL` defaulting to `http://localhost:8000`**
- Docker build hardcoded `VITE_API_URL=http://localhost:8000` — browser made direct cross-origin requests instead of going through nginx proxy.
- **Fix**: Changed `config.ts` to treat empty string as intentional same-origin (`envUrl !== undefined && envUrl !== null`). Must build with `VITE_API_URL=""`.

**9. TypeScript build errors (12+)**
- Unused imports/variables across 7 files blocked the Docker frontend build.
- **Fix**: Removed all unused imports and declarations in DetailSections.tsx, Sparkline.tsx, CRMContext.tsx, CRMHome.tsx, DataImportWizard.tsx, Opportunities.tsx, App.tsx.

## Current Issue: Auth / "Failed to fetch"
The nginx proxy is confirmed working (curl returns JSON 401). The My Opportunities page shows "Failed to fetch" — the browser is authenticated but requests may not be carrying the `saas_token`. Check `localStorage.getItem('saas_token')` in browser console. If null, re-login at `/saas/login`.

## Data Currently in DB (Flagler org: `5ceb1ed5-5dbb-4523-af57-df6c61a32806`)
- **Leads**: 401,267 (SF-IMPORT-*)
- **Opportunities**: 45,145 (SF-OPP-*)
- **Contacts**: 183,909
- **Accounts**: 43,660
- **Insurance**: 4,884
- **User**: `onboarding@flagler.com` (user_id=82, role=owner)

## Status Normalization Map (applied to all 443K leads)
| Clarion Status | Count | Mapped From |
|---|---|---|
| disqualified | 187,696 | No Funds/State Insurance, Not Seeking Help, NOT SA/MH, Unqualified, Adolescent, Al-Anon |
| new | 109,685 | New, Privacy Policy Not Pulled |
| closed_lost | 45,805 | closed_lost, Long Term Sober |
| qualified | 44,631 | Qualified, Potential Private Pay, Potential Cash Pay |
| contacted | 39,117 | Missed Call, CB DNLVM/LVM, Hang Up, Dead Air, Facility/Comp Call, Language barrier, Spanish Speaking, Working |
| follow_up | 11,614 | Follow-Up, LTFU Potential |
| admitted | 4,512 | admitted |

## Performance Fixes Applied
- Streaming row generator (never loads full CSV into memory)
- `db.expunge_all()` after every 5K-row batch commit (prevents ORM memory bloat)
- `_ensure_rls()` after every commit/rollback (prevents RLS context loss)
- Deferred insurance record creation (batch flush instead of per-row flush)
- Streaming ZIP extraction to temp file (4MB chunks)
- 10-minute DB statement timeout
- Error message truncation to 200 chars

## Local Dev Notes
- Backend container mounts `app/` → volume changes apply immediately (but requires restart for module reload)
- Celery container does NOT mount `app/` — needs `docker-compose build celery` for new code
- Frontend must be built with `VITE_API_URL="" docker-compose build frontend`
- CRM DB env vars point to main DB (`clarion_postgres`), not separate `clarion_crm`
- `ENVIRONMENT=development` → always uses background thread, not Celery
- DO NOT `docker restart clearpath-backend` during an import — kills the thread
- After any backend code change that affects imports: `docker restart clearpath-backend`
