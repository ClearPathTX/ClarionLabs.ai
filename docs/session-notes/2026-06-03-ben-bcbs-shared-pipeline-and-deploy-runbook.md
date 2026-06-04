# 2026-06-03 — B.E.N. BCBS: shared routing pipeline, normalizer widening, CRM parity + DEPLOY RUNBOOK

Branch: **`feat/ben-bcbs-routing`** (off `main`, committed baseline `8b1de6de`).
Everything below the baseline is **uncommitted** and ready to commit/push.

This note (a) summarizes the full BCBS-routing effort culminating in this session
and (b) is the **deploy runbook** — the exact, ordered steps to run once the code
is merged and deployed (migrations + canonical seed + reference-CSV import).

Prior session detail: `2026-06-01-ben-bcbs-smart-verify-and-local-testing.md`,
`2026-06-02-ben-bcbs-name-resolution-plantype-fk.md`,
`2026-05-29-ben-bcbs-routing-strategy.md` / `-session-handoff.md`.

---

## 1. What this work delivers

**Core reframe (multi-session):** a static alpha-prefix→plan map can't be kept
correct (BCBS reissues prefixes; no offline oracle). Instead the **271 response is
source of truth**, the prefix is a routing *hint*, and live responses **self-heal**
the `bcbs_prefix_mappings` table (demote-fast / promote-slow trust tiers).

### This session (2026-06-03)

1. **Live XBE check confirmed end-to-end** — member `XBE100011634282` now resolves
   to *Blue Cross Blue Shield of South Carolina* / plan type *Commercial* and the
   check appears in the Verifications list (the prior FK-rollback silent-data-loss
   is fixed). The `XBE` prefix row self-healed to `NYNYD / SC`.

2. **Normalizer widening** (`app/services/insurance_normalizer.py`) — opens the
   self-heal loop for the long tail. The promote/learn gate fires only on a
   *specific* canonical name, so:
   - **State derivation** in the BCBS catch-all (`_derive_bcbs_state_plan` +
     `_US_STATES`): an unmatched BlueCard name with a US state → `Blue Cross Blue
     Shield of <State>` (name-only, no guessed Stedi id) instead of bare generic.
   - **Word-boundary + skip-generic-keys** in the prefix/substring passes — also
     fixes the `BCBS of Montana → Missouri` mis-match.
   - **3 verified-id gaps added**: Mississippi `AGBDX`, North Dakota `AWBDZ`,
     Empire/NY `OLQXL` (these get the in-request direct upgrade, not just
     self-heal), plus Blue KC / Excellus / Puerto Rico / DC.
   - **Result** (audit over all 18,799 CSV rows / 169 unique names): self-heal-
     eligible names **69 → 167**; only 2 stragglers (a CSV typo, a paren-wrapped PR
     name). No specific→generic regressions; non-BCBS payers untouched.

3. **Shared routing pipeline** — NEW `app/services/ben_eligibility_routing.py`.
   The 8 routing helpers (hub fallback / wrong-route self-heal, administered_by
   promotion + prefix learning, in-request thin→direct upgrade, FEP / BH-carve-out
   retries, `_ensure_ben_payer`) moved here verbatim, plus a single orchestrator
   **`run_bcbs_routing()`**. **All three** check entry points now call it:
   `POST /ben/eligibility/check`, `POST /ben/smart-verify`, **and the CRM's
   `POST /crm/leads/{id}/run-vob-check`** — ending the three-way divergence. The
   CRM VOB previously returned thin BlueCard-hub benefits and never learned the
   home plan; it now has full parity. (Helpers re-exported from `eligibility.py`
   so existing unit tests keep targeting them.)

4. **Latent bugs surfaced by full local + CRM testing (pre-existing, now fixed):**
   - **Policy FK guard** (`app/routes/ben/patients.py`) — `create_policy` /
     `update_policy` inserted `payer_id` with no guard; a payer absent from a
     non-prod `ben_payers` directory FK-violated → 500 → UI "failed to fetch".
     Added the same `_ensure_ben_payer` guard the eligibility/CRM paths use.
   - **`payer_contact_info` type** (`app/routes/crm/schemas.py` + `crmApi.ts`) —
     `parse_response` stores it as a **dict** (`{phone,fax,email,url}`), but
     `BenEligibilityData` typed it `str` → the lead panel 500'd for any payer that
     returned contact info (e.g. Medica). Retyped to `Optional[Dict[str, Any]]`,
     matching the standalone tool.

5. **CRM UX fixes** (frontend):
   - VOB modal **auto-closes on success** (result renders in the lead panel);
     stays open on error so inputs stay correctable.
   - **"View in B.E.N."** deep-links to the exact verification —
     `…/ben?check=<id>` — and is **SaaS-aware** (`/saas/ben` vs `/ben`; the `/ben`
     route is internal-only and was bouncing SaaS users to the dashboard).
   - **"Add to VOB Queue"** relocated from the (now auto-closing) modal to the
     lead's B.E.N. panel, next to Re-verify / View in B.E.N., with an "In VOB
     Queue" state when the latest check is already queued.
   - Verification detail page now has a **single context-aware back arrow**
     (detail → list, list → dashboard) — SaaS was rendering two.

### Earlier sessions (already covered in their own notes)
- 2026-06-01: `smart_verify` self-heal wiring, in-request thin→direct upgrade, ASO
  QDTRP-skip, frontend payer-name fix, `BenInsurancePolicy.id` fix.
- 2026-06-02: BlueCross/BlueShield concatenation fold, generic-promotion guard,
  upgrade name carry-forward, `plan_type` "Commercial" fallback, `_ensure_ben_payer`
  FK guard, `/ben/payers/search` None-crash fix.

---

## 2. Files changed (uncommitted, on top of `8b1de6de`)

```
NEW app/services/ben_eligibility_routing.py        shared run_bcbs_routing() + 8 helpers
M   app/routes/ben/eligibility.py                  endpoints call run_bcbs_routing; re-export helpers
M   app/routes/ben/patients.py                     _ensure_ben_payer guard on create/update policy
M   app/routes/ben/payers.py                        unknown-prefix None-name crash fix (06-02)
M   app/routes/crm/vob.py                           CRM VOB calls run_bcbs_routing; verified payer to lead
M   app/routes/crm/schemas.py                       payer_contact_info: str -> Dict[str,Any]
M   app/services/insurance_normalizer.py            state derivation, word-boundary, +ids
M   app/services/stedi_service.py                   ASO/QDTRP skip + plan_type Commercial fallback (06-01/02)
M   tests/test_ben.py                               +state-derivation, +orchestrator tests; repointed patches
M   Front_End_UI/.../components/crm/RunVobCheckModal.tsx   auto-close on success
M   Front_End_UI/.../pages/LeadDetailSalesforce.tsx        View-in-BEN deep-link + Add-to-Queue button
M   Front_End_UI/.../pages/BEN.tsx                         single context-aware back arrow
M   Front_End_UI/.../services/crmApi.ts                    payer_contact_info object type
```

**Tests:** full `tests/test_ben.py` = **46 failed / 352 passed** — the 46 are the
long-standing pre-existing route-DI failures (calling route fns directly makes
`Query(None)` defaults truthy); **0 new failures**. Frontend `tsc --noEmit`: 0 errors.

Temp files NOT for commit (clean up): `scripts/_tmp_bcbs_analyze.py`,
`scripts/_tmp_bcbs_report.txt`, `scripts/_tmp_benpayers_export_overrides.json`,
`scripts/_tmp_benpayers_prod.json`, `scripts/_tmp_import_dryrun.txt`,
`scripts/_tmp_normalizer_csv_audit.py`, `.env.dockerlocal`.

---

## 3. Database requirements — migrations (all exist; nothing to generate)

| Requirement | Migration | In `main`? | Idempotent |
|---|---|---|---|
| `bcbs_prefix_mappings` table | `212_bcbs_prefix_learned` | ✅ (commit `99cac501`) | `CREATE TABLE IF NOT EXISTS` |
| `bcbs_prefix_mappings.confidence` | `218_bcbs_prefix_confidence` | ❌ — **this branch** (`8b1de6de`) | `ADD COLUMN IF NOT EXISTS` + backfill |
| `administered_by_name` / `_id` on checks | `094_add_ben_administered_by` | ✅ | — |
| Everything else (routing refactor, normalizer, FK guard, contact-info, frontend) | — | no schema change | — |

**Chain (verified intact, single head `218`):**
```
211 ─┬─ 212_b_notes ───────────────┐
     └─ 212_bcbs_prefix_learned ───┴─ 213 ─┬─ 214_ben_is_aso ──┐
                                           └─ 215_schedule ────┴─ 216 ─ 217 ─ 218 (HEAD)
```
`212_bcbs_prefix_learned` is merged by `213` (not dangling). Main's head is `217`;
`218` (down_revision `217`) extends it cleanly → one linear head after merge, no
multiple-heads conflict.

**Production status:** prod has not *applied* the bcbs work yet — `alembic upgrade
head` on deploy creates the table (212) and adds `confidence` (218). Both idempotent.

---

## 4. POST-MERGE / DEPLOY RUNBOOK  ⬅ the actionable part

Run **in this order**. Do **staging first**, verify, then production. All steps are
idempotent and safe to re-run. AWS: `AWS_PROFILE=AdministratorAccess-101248947959`,
region `us-east-2`.

### Step 0 — Merge + deploy code
```bash
# After PR merge to main:
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env staging --wait
# Frontend (S3 + CloudFront):
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-frontend.sh --env staging
```

### Step 1 — Run DB migrations (`alembic upgrade head`)
Creates `bcbs_prefix_mappings` (212) if absent + adds `confidence` (218).
```bash
# Local docker:
docker exec clearpath-backend python -m alembic upgrade head

# Production (ECS one-off — overrides BOTH containers):
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","alembic","upgrade","head"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```
> If CPTS overwrote `alembic_version` (shared DB): `UPDATE alembic_version SET
> version_num = '218_bcbs_prefix_confidence'` only if the schema is already at 218,
> then re-run `upgrade head`. Verify the table + column exist before seeding.

### Step 2 — Seed canonical prefixes (99 curated rows)
`source='manual'`, `confidence=100` — the authoritative layer the resolver reads
first. Never clobbers observation-learned rows. **Must run after migration 218.**
```bash
# Local:
docker exec clearpath-backend python scripts/seed_bcbs_prefixes.py
# Production (ECS one-off): same run-task as Step 1, command:
#   ["python","/app/scripts/seed_bcbs_prefixes.py"]
```
Expected output: `Seeded canonical BCBS prefixes: <n> inserted, <m> already present`.

### Step 3 — Import the reference CSV (~18.8k rows) — DRY-RUN, review, then `--apply`
Upserts `docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv` as the `reference` tier
(`confidence 90`) — correct home-plan identity for the long tail. **Default is
dry-run.** Never overwrites `manual`/`seed` rows (conflicts are reported for review
— this is the audit of the in-code map). Skips `Unassigned`/`Assigned` rows.
```bash
# 1) DRY-RUN — review the planned writes + any conflicts with hand-verified rows:
docker exec clearpath-backend python scripts/import_bcbs_prefix_reference.py \
    --file docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv

# 2) APPLY (staging first, then prod after review):
docker exec clearpath-backend python scripts/import_bcbs_prefix_reference.py \
    --file docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv --apply
# Production (ECS one-off): command
#   ["python","/app/scripts/import_bcbs_prefix_reference.py","--file","/app/docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv","--apply"]
```
> The reference import benefits from the **normalizer widening** in this branch:
> more plan names now resolve to a specific Stedi id, so more reference rows import
> with a direct-routing id rather than name-only. Run it **after** this branch's
> code is deployed.
>
> The CSV is **baked into the image** (the Dockerfile `COPY`s it explicitly and
> `.dockerignore` has a `!docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv` exception, since
> `docs/` is otherwise excluded), so `/app/docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv`
> exists inside the ECS one-off task. This is data-only — it does NOT auto-import;
> you still run Step 3 explicitly.

### Step 4 — Verify
```bash
# Row counts by tier:
SELECT source, count(*), count(stedi_payer_id) AS with_id FROM bcbs_prefix_mappings GROUP BY source;
#   expect: manual ~99 (conf 100), reference ~thousands (conf 90), learned = live
# Confidence column present + backfilled (no NULLs):
SELECT count(*) FROM bcbs_prefix_mappings WHERE confidence IS NULL;   -- expect 0
```
Then run one live VOB for a known BlueCard member (e.g. an XBE/SC policy) from
**both** the B.E.N. module and a CRM lead; confirm correct payer name, plan type,
list appearance, and that "View in B.E.N." deep-links to the verification.

---

## 5. Order matters / safety

- **212 → 218 → seed → reference import.** Seeding and the reference import both
  need the `confidence` column (218). The reference import writes the `reference`
  tier; canonical seed writes `manual`. Order keeps canonical authoritative.
- All four steps are **idempotent**. Re-running seed/import never clobbers
  hand-verified (`manual`/`seed`) rows; the migration uses IF-NOT-EXISTS guards.
- **Self-healing is live the moment the table + code are deployed** — even before
  the reference import, unknown prefixes converge from 271 `administered_by` reads
  (the import just pre-warms the long tail so the first check per prefix is rich).

---

## 6. Still outstanding (post-deploy / future)

- **Phase D** — Stedi Insurance Discovery fallback (own branch).
- **ASO plan KB** (`feat/ben-aso-plan-kb`) — self-insured-trust benefit lookups.
- Quarterly reference refresh / promotion workflow (reuses
  `seed_canonical_prefixes` + observation learning).
- Optional cleanup: prune the now-unreachable success result-view + unused
  `handleAddToQueue`/`addedVobId` state in `RunVobCheckModal.tsx` (dead since the
  modal auto-closes on success).
