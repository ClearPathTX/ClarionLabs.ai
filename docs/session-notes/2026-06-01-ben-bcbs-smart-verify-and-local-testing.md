# 2026-06-01 — B.E.N. BCBS: smart_verify self-heal, in-request upgrade, local-test findings

Continuation of the BCBS routing thread (see `2026-05-29-ben-bcbs-routing-strategy.md`
and `-session-handoff.md`). This session: moved the BCBS work to its own branch,
stood up a full local test stack, and found/fixed several real bugs by running live
Stedi checks against policies that had misbehaved in prod and cross-checking VerifyTx.

Branch: **`feat/ben-bcbs-routing`** (based on `main`). Committed baseline:
`8b1de6de` (the response-as-truth + self-healing prefix map work). **Everything
below this session is UNCOMMITTED on top of that commit.**

---

## TL;DR — what we learned

The phase-b/c self-heal was wired into `check_eligibility` only. The B.E.N. UI's
primary endpoint is **`smart_verify`**, which bypassed all of it. Fixing that (plus a
thin→direct in-request upgrade) makes a single verification route → learn the home
plan → re-query direct → return the rich 271 in one click. Also fixed a frontend
display bug and several fresh-local-DB data gaps.

---

## Uncommitted code changes this session (3 files, on top of 8b1de6de)

```
M app/routes/ben/eligibility.py     (smart_verify self-heal wiring; shared helper;
                                      BenInsurancePolicy.id fix; thin→direct upgrade)
M app/services/stedi_service.py      (ASO detector skips QDTRP hub responses)
M Front_End_UI/clearpath-ui/src/pages/BEN.tsx  (result card uses backend payer)
```

### 1. `smart_verify` never applied the self-heal — FIXED
`_promote_and_learn_administered_by` (administered_by→authoritative-payer promotion +
`record_learned_mapping`), `_maybe_bluecard_hub_retry` (phase-C wrong-route), and
`administered_by` persistence all lived **only** in `check_eligibility`. Extracted a
**shared helper** `_promote_and_learn_administered_by(...) -> Optional[str]` (returns
the resolved direct home-plan Stedi ID) and wired BOTH endpoints to: hub-retry →
resolve/learn/promote → upgrade → FEP/BH → persist. `smart_verify` now also persists
`administered_by_name/id` on the saved check.

### 2. In-request thin→direct upgrade — NEW (`_maybe_thin_to_direct_upgrade`)
When a BlueCard-hub (QDTRP) 271 reveals the real home plan (administered_by → a direct
Stedi ID), fire ONE more 270 directly to that plan so the single verification ends on
the rich, direct 271 — no manual re-run / cross-patient convergence needed. Trigger
(user's choice): **any hub route where we hold a usable direct ID** (≠ QDTRP). Fires
at most once; falls back to the hub response on error/empty/AAA-bounce/dead-end. Runs
BEFORE FEP/BH so those evaluate the direct response. Wired into both endpoints; on
upgrade, the effective `payer_id` is updated to the direct ID. **Pipeline was
reordered** so resolve/learn/upgrade happen right after the hub-retry latch (before
FEP/BH and before `db_check` population) — needed so the direct response flows into
persistence. Tests: full `tests/test_ben.py` = **46 failed / 325 passed**, identical
to baseline (the 46 are the pre-existing route-DI failures; 0 new).

### 3. `smart_verify` created `BenInsurancePolicy` without `id` — FIXED
`BenInsurancePolicy.id` is `String(36)` with **no model default**; `smart_verify`
created the policy without setting `id` (unlike the patient/check it creates). Prod is
masked by a migration-added DB default; a `create_all` DB isn't, so the insert
NULL-violated and the whole check rolled back. Now sets `id=str(uuid.uuid4())`.

### 4. ASO false-positive on hub responses — FIXED
`_detect_aso_thin_pattern` fired "Self-Insured Trust Plan" on ANY thin Active+group+
`code U` 271 — including thin **QDTRP hub** responses (thin by ROUTING, not by a
self-insured SPD). Added an early `return False` when
`response.tradingPartnerServiceId == 'QDTRP'`: we can't distinguish ASO-thin from
hub-thin, so defer the call until the prefix converges to a direct home-plan route.

### 5. Frontend: initial result card showed the wrong payer — FIXED (`BEN.tsx`)
Typing a BCBS-looking member ID auto-runs a client-side payer search (BEN.tsx ~1147)
that pre-fills `formData.payer_id`/`payer_name` from `best_match`. That routes submit
into **PATH B** (payer-known), whose result card rendered `formData.payer_name` (the
pre-verification guess) and never updated it from the check result. So the card showed
e.g. "BCBS of Texas" while the saved record + list/detail showed the verified "BCBS of
Illinois." Fix: after the check returns, prefer `check.payer_name_from_response`:
```js
if (check?.payer_name_from_response) { resolvedPayerName = check.payer_name_from_response }
```

---

## Test findings (real policies, live Stedi, vs VerifyTx)

- **XOF** (member `XOF…`, group STREATOR HIGH SCHOOL DISTRICT 40 = Illinois): unknown
  prefix → QDTRP hub → thin TX response. 271 carried home plan BCBS IL (`G00621`). With
  the fixes: learns `XOF → BCBS IL / DTQAZ`, promotes display to IL, and the thin→direct
  upgrade re-queries DTQAZ for the rich 271 — all in one check.
- **SMW**: correct prefix → static seed BCBS IL → routes direct to DTQAZ; saved as IL.
  The TX-in-initial-card was the frontend bug above (#5), not routing.
- **OON vs INN** (decoded the direct DTQAZ 271): every cost-sharing `EB` segment was
  network `N` (out-of-network) — `EB*1 ... MH ... W` confirmed Mental Health **active
  (both networks)**, OON deductible $10k ind / $20k fam, OON OOP $21k/$42k, coinsurance
  ~20% inpatient / 40–50% prof+hospital. Conclusion: **Maple Moon Recovery is
  out-of-network** with this BCBS IL PPO; the OON tier is the relevant one. "OON-only"
  ≠ no coverage — INN just wasn't itemized for an OON provider.
- **"Unknown" vs "Not Covered"**: on a hub response, `EB*V` = *Cannot Process* (not
  `EB*I` Non-Covered). Asserting "Not Covered" from absence/Cannot-Process would be a
  dangerous false negative — "Unknown" is correct there; the verdict belongs on the
  DIRECT 271.

---

## Local test stack — how to bring it back up tomorrow

Docker (Postgres `:5433`, Redis `:6380`) has `restart: unless-stopped` so the
containers survive; the native uvicorn + Vite processes do NOT (they were backgrounded
this session and will be gone). DB is `clarion_postgres_local`, data persists in the
docker volume.

```bash
# 0. (if Docker Desktop was restarted) containers auto-start; confirm:
docker ps --filter name=clarion --format '{{.Names}}\t{{.Status}}'

# 1. Backend (native uvicorn) — local DB + Redis + real STEDI_API_KEY from .env
PYTHONPATH=. PYTHONIOENCODING=utf-8 ENVIRONMENT=development \
  POSTGRES_SERVER=localhost POSTGRES_PORT=5433 POSTGRES_USER=postgres \
  POSTGRES_PASSWORD=localdev123 POSTGRES_DB=clarion_postgres_local \
  REDIS_URL=redis://localhost:6380/0 CELERY_BROKER_URL=redis://localhost:6380/0 \
  CELERY_RESULT_BACKEND=redis://localhost:6380/0 \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# (no --reload was used; restart the process after backend code edits)

# 2. Frontend (Vite, HMR) — .env.local already points at 127.0.0.1:8000
npm --prefix Front_End_UI/clearpath-ui run dev    # http://localhost:5173
```

**Login:** `bentest@local.dev` / `BenTest!2026` (saas owner → all caps via
`effective_capability` owner short-circuit). Frontend login form hits `/saas/login`
then falls back to `/auth/login`.

### Local DB state (persisted)
- `bcbs_prefix_mappings`: 99 canonical (`manual`/conf 100) + 1 learned (`XOF → DTQAZ`,
  seen=1). Migration 218 `confidence` column applied by hand (model lacks it).
- `ben_payers`: **7 rows pulled from PROD** (real names) for the Stedi IDs our BCBS
  routing references: AWBDZ, DTQAZ (BCBS IL), ILQUL, LAESW, QDTRP, TAUOB, ULXRI.
  Prod's full `ben_payers` is **3,777 rows** (the entire synced Stedi directory) — we
  only mirror the subset we touch. **Non-BCBS test payers will hit the
  `ben_insurance_policies.payer_id → ben_payers` FK** until their Stedi ID is added
  (pull from prod the same way; see below).
- 1 saved check (SMW → BCBS IL).

### Fresh-DB data gaps already patched (don't re-hit these)
The local DB was rebuilt from `create_all` (not the alembic chain), so several
prod-via-migration artifacts were missing and fixed by hand:
- `organizations.is_legacy` column (added)
- internal org `00000000-0000-4000-a000-000000000001` (Internal/Clarion) — required by
  the auth audit-log FK (seeded)
- new users need `is_email_verified=true` (HIPAA gate on `/saas/login`)
- `bcbs_prefix_mappings.confidence` column (added)
- `ben_payers` subset (seeded from prod)

### Pulling more `ben_payers` rows from prod (read-only)
Uses the **default AWS profile** (IAM user `Matt`, works for ECS). Run a one-off task
on `clearpath-migrate` (single `backend` container, has POSTGRES_* secrets), logs to
`/ecs/clearpath-backend`. **In Git Bash set `MSYS_NO_PATHCONV=1`** or the leading-slash
log-group name gets mangled. Pattern (see `scripts/_tmp_benpayers_export_overrides.json`):
run-task with a `python -c` command that `SELECT`s the rows and `print`s JSON between
`BENPAYERS_START`/`BENPAYERS_END` markers, wait for STOPPED, read the CloudWatch stream
`ecs/backend/<task-id>`, extract + load locally. **It's read-only on prod — a SELECT,
never a write.** Network: subnets `subnet-089b98fccbc590247,subnet-08d4c54a342129324`,
SG `sg-093af133e442f1a78`, region `us-east-2`.

---

## Resume checklist (tomorrow)

1. **Commit this session's fixes** on `feat/ben-bcbs-routing` (3 files: `eligibility.py`,
   `stedi_service.py`, `BEN.tsx`). Suggested as one commit (or split backend/frontend).
2. **Add focused tests** before/with the commit: `smart_verify` learning+promotion;
   ASO QDTRP-suppression; thin→direct upgrade (mock the direct 270); the PATH-B
   result-card payer (frontend — at least a note/manual check).
3. **(optional) `/ben/payers/search` best-match for SMW returned BCBS-TX** — the
   *pre-verification* client-side chip is wrong (harmless now that the card uses the
   verified result, but worth fixing so the chip is right before clicking Verify).
4. Still pending from the prior handoff: **run migration 218** on staging, **CSV
   `--apply` import**, **Phase D (Insurance Discovery)** on its own branch, **ASO plan
   KB** (`feat/ben-aso-plan-kb`).

## Temp files to clean up (not committed, `_tmp_`-prefixed)
`scripts/_tmp_benpayers_export_overrides.json`, `scripts/_tmp_benpayers_prod.json`
(+ the older `scripts/_tmp_bcbs_*`).

## Gotchas re-confirmed
- Bash tool on Windows: use `python` (not `python3`); set `MSYS_NO_PATHCONV=1` for AWS
  CLI calls with leading-slash args (log groups).
- `docker exec` needs `-i` to accept a heredoc on stdin (a seed silently wrote 0 rows
  without it).
- `subscriber_member_id` is Fernet-encrypted at rest — read the alpha prefix from the
  271 x12 in the backend logs, not the DB column.
