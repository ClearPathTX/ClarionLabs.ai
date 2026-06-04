# 2026-06-02 — B.E.N. BCBS: name resolution, plan-type fallback, save-FK hardening

Continuation of the BCBS routing thread (see `2026-06-01-ben-bcbs-smart-verify-and-local-testing.md`).
This session was driven by live local re-tests of a real **XBE** policy (member
`XBE100011634282`, group `6111A0025`, Maple Moon Recovery as provider) whose home
plan is **BlueCross BlueShield of South Carolina** (confirmed via BCBS's own
prefix-lookup site). Each fix below came from reading the actual 271 + backend logs.

Branch: **`feat/ben-bcbs-routing`** (off `main`, committed baseline `8b1de6de`).
**Everything this session is UNCOMMITTED on top of 8b1de6de** (and on top of the
2026-06-01 uncommitted work — it was never committed either, so the working tree
now carries BOTH sessions' changes).

---

## TL;DR

The XBE check returned the **right benefits** all along (the parser was correct),
but three separate bugs degraded the displayed payer, the plan type, and the save:

1. The normalizer collapsed the concatenated Stedi spelling
   `"BlueCross BlueShield of South Carolina"` → generic `"Blue Cross Blue Shield"`.
2. The in-request thin→direct **upgrade** re-queried the direct plan (NYNYD), whose
   271 names the payer with the **abbreviation `"BLUECROSS BLUESHIELD OF SC"`** →
   generic again, *overwriting* the correctly-promoted name.
3. The upgrade set `policy.payer_id = NYNYD`, but NYNYD wasn't in the **local**
   `ben_payers` subset → FK violation → the whole save silently rolled back (the
   verification still returned 200, so it "worked" but never appeared in the list).

Plus two cleanups: `plan_type` showed `-` (BlueCard 271s declare only `C1/Commercial`,
not PPO/HMO), and `/ben/payers/search` 500'd on every BCBS member-ID.

**VerifyTx cross-check:** VerifyTx labeled this policy "BCBS of Arizona" — that's its
**stale static prefix table** (the very thing this project rejects). The live 271 only
contains TX (responder) + SC (home plan). BCBS's site agrees: **XBE = South Carolina**.

---

## Uncommitted change set (6 files, on top of 8b1de6de + the 2026-06-01 work)

```
M app/services/insurance_normalizer.py   (BlueCross/BlueShield concatenation fold)
M app/services/stedi_service.py           (2026-06-01 ASO/QDTRP skip + plan_type Commercial fallback)
M app/routes/ben/eligibility.py           (2026-06-01 smart_verify self-heal + thin→direct upgrade,
                                           PLUS this session: generic-promotion guard, upgrade
                                           name carry-forward, _ensure_ben_payer FK guard)
M app/routes/ben/payers.py                (unknown-prefix None-name crash fix)
M Front_End_UI/clearpath-ui/src/pages/BEN.tsx  (2026-06-01 result card uses verified payer)
M tests/test_ben.py                       (+16 new tests this session)
```

Full B.E.N. suite: **46 failed / 341 passed** (the 46 are the long-standing
pre-existing route-DI failures — calling route fns directly makes `Query(None)`
defaults truthy; one is `test_bcbs_illinois_state_specific_query_surfaces_dtqaz`).
**0 new failures**, 16 new tests green.

---

## Fix 1 — normalizer concatenation fold (`insurance_normalizer.py`)

`normalize_insurance` cleaned input by folding `and`/`&` and collapsing spaces, but
NOT the concatenated `BlueCross`/`BlueShield` spelling Stedi 271s use. So
`"BlueCross BlueShield of South Carolina"` missed the exact-map key
`"blue cross blue shield of south carolina"` and fell to the generic BCBS catch-all.

```python
normalized_key = re.sub(r"blue\s*(cross|shield)", r"blue \1", normalized_key)
```

**Verified safe empirically**: ran a before/after diff over all 165 `_EXACT_MAP`
keys + freeform variants. Only **4 changed, all improvements** (SC, Anthem BlueCross,
BlueShield of California, concatenated-TX); **161 byte-identical**; zero non-BCBS
payers (Ambetter/Cigna/UHC/Aetna/Humana) affected.

## Fix 2 — generic-promotion guard (`_promote_and_learn_administered_by`)

If `administered_by` only resolves to the bare generic `"Blue Cross Blue Shield"`
(no specific plan identified), **keep the specific responder name and learn nothing**
— don't regress the display or pollute the prefix map. (I dropped the originally-
proposed "never learn QDTRP" guard: BCBS-TX and FEP legitimately route via QDTRP, so
blocking it would break real mappings.)

## Fix 3 — upgrade name carry-forward (`check_eligibility` + `smart_verify`)

Root cause of "still shows generic after re-run": the thin→direct upgrade fired a
direct 270 to NYNYD; the NYNYD 271 names the payer `"BLUECROSS BLUESHIELD OF SC"`
(abbrev → generic), and since the upgrade replaces `parsed`, the promotion was lost.
Fix: capture `_promoted_payer_name` before the upgrade and restore it after a
successful upgrade — we upgraded *to* that home plan, so its canonical name is
authoritative and the direct 271's abbreviation can't regress it.

```python
_promoted_payer_name = parsed.get("payer_name_from_response")
... upgrade ...
if _upgraded:
    resolved_payer_id = _home_plan_direct_id      # (identified_payer_id in smart_verify)
    if _promoted_payer_name:
        parsed["payer_name_from_response"] = _promoted_payer_name
```

## Fix 4 — plan_type "Commercial" fallback (`stedi_service.parse_response`)

`plan_type` was `-` because BlueCard 271s carry only `insuranceTypeCode "C1"` /
`insuranceType "Commercial"` (a *financing class*, not a network type), with no
PPO/HMO declared anywhere. Per the user (VerifyTx shows "Commercial"), added a
last-resort fallback after the network-type scan: if `plan_type` is still empty,
use the benefit's `insuranceType` label (`.title()` → "Commercial"). **A declared
network type always wins** (the fallback only runs when `plan_type` is empty).
`plan_type` is display/filter-only — no branching logic depends on its value
(HMO-like benefit logic uses the separate `plan_is_hmo_like` flag), so widening
its domain is safe. NOTE: existing saved rows keep their empty value until re-verified;
the list cell (`BEN.tsx:3722`) still renders `—` only when genuinely empty.

## Fix 5 — `_ensure_ben_payer` FK guard (`eligibility.py`)

The upgrade set `policy.payer_id = NYNYD`; the `ben_insurance_policies.payer_id →
ben_payers` FK rolled back the entire save because NYNYD wasn't in the **local**
7-row `ben_payers` subset. `smart_verify` swallows the DB error and returns 200, so
it was **silent data loss** (correct on-screen, never in the list). New helper does an
idempotent get-or-insert of a minimal `ben_payers` stub before the payer_id is used
as a policy FK; wired into `smart_verify` (policy creation) and `check_eligibility`
(the prefix-authoritative `policy.payer_id` write). No-op in prod (directory complete);
self-heals fresh/local DBs.

**Prod impact of the original bug: NONE.** Verified read-only against prod
`ben_payers` (3,777 rows): `NYNYD = "BlueCross BlueShield of South Carolina"` IS
present. The FK violation was purely the local subset. (This also confirms NYNYD is a
real, synced Stedi trading-partner — the direct upgrade to it returned a valid 271.)

## Fix 6 — `/ben/payers/search` None crash (`payers.py`)

An unknown BCBS prefix returns `{"name": None, ... "home_plan_known": False}`;
line 119 called `.lower()` on it → 500 on every BCBS member-ID (the pre-verify chip).
Guarded `derived_name` for `None` — skip name-based matching + the full-name fallback
search instead of crashing.

---

## Local DB state (persisted, `:5433`)
- `ben_payers`: **8 rows** now — the original 7 + **`NYNYD`** (BlueCross BlueShield of
  South Carolina), added manually this session AND now auto-added by `_ensure_ben_payer`.
- `bcbs_prefix_mappings`: still has the polluted `XBE → "Blue Cross Blue Shield" /
  QDTRP / conf 50` learned row from before the fixes. It is NOT trusted (conf 50,
  seen 1 → routes via hub anyway) and **self-heals to `XBE → BCBS SC / NYNYD`** on the
  next XBE check (promotion now disagrees → `record_learned_mapping` demote+correct).
  Left in place to watch the self-heal fire; delete it for a clean re-test if preferred:
  `DELETE FROM bcbs_prefix_mappings WHERE prefix='XBE';`
- Several saved XBE checks with the OLD generic name / empty plan_type — re-verify to
  regenerate correctly.

## Local stack restart (same as 2026-06-01)
Docker pg `:5433` / redis `:6380` survive (`restart: unless-stopped`); uvicorn + Vite
do not. Backend was restarted ~6× this session (no `--reload`; restart after each
backend edit). Commands:
```bash
PYTHONPATH=. PYTHONIOENCODING=utf-8 ENVIRONMENT=development \
  POSTGRES_SERVER=localhost POSTGRES_PORT=5433 POSTGRES_USER=postgres \
  POSTGRES_PASSWORD=localdev123 POSTGRES_DB=clarion_postgres_local \
  REDIS_URL=redis://localhost:6380/0 CELERY_BROKER_URL=redis://localhost:6380/0 \
  CELERY_RESULT_BACKEND=redis://localhost:6380/0 \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
npm --prefix Front_End_UI/clearpath-ui run dev
```
Login `bentest@local.dev` / `BenTest!2026`. Kill backend before restart:
`PID=$(netstat -ano | grep ":8000" | grep LISTENING | awk '{print $5}' | head -1); taskkill //F //PID $PID`

## Read-only prod query pattern (used to check NYNYD)
ECS one-off on `clearpath-migrate` (single backend container, has POSTGRES_* secrets),
default AWS profile (IAM user `Matt`). `MSYS_NO_PATHCONV=1` for the `/ecs/...` log group.
run-task → `aws ecs wait tasks-stopped` → `aws logs get-log-events --log-stream-name
ecs/backend/<task-id>`. Network: subnets `subnet-089b98fccbc590247,subnet-08d4c54a342129324`,
SG `sg-093af133e442f1a78`, region `us-east-2`. **SELECT only — never a write.**

---

## Resume checklist (tomorrow)

1. **Confirm the live XBE re-run** end-to-end: correct payer
   ("Blue Cross Blue Shield of South Carolina"), plan type "Commercial", and the
   check **appears in the Verifications list** (save no longer rolls back).
2. **Commit** this session + the 2026-06-01 work. The tree now carries TWO sessions'
   uncommitted changes across 6 files; consider grouping logically, e.g.:
   - `feat(ben): self-heal smart_verify + thin→direct upgrade` (2026-06-01 core)
   - `fix(ben): resolve concatenated/abbreviated BCBS names; plan-type Commercial fallback`
   - `fix(ben): guard policy payer FK + unknown-prefix payer search crash`
   …or one squashed BCBS commit. Run the suite (`pytest tests/test_ben.py`) first.
3. **Optional hardenings noted but NOT done:**
   - `/ben/payers/search` best-match chip is still wrong pre-verification for some
     prefixes (cosmetic now that the card uses the verified result).
   - Consider surfacing the swallowed `smart_verify` DB-save failure to the user
     instead of a silent 200 (defense beyond `_ensure_ben_payer`).
4. **Still pending from prior handoffs:** push/PR the branch; run **migration 218** on
   staging; CSV `--apply` import (staging-first); **Phase D** (Stedi Insurance
   Discovery) on its own branch; **ASO plan KB** (`feat/ben-aso-plan-kb`).

## Temp files to clean up (uncommitted, `_tmp_`-prefixed, NOT for commit)
`scripts/_tmp_bcbs_analyze.py`, `scripts/_tmp_bcbs_report.txt`,
`scripts/_tmp_benpayers_export_overrides.json`, `scripts/_tmp_benpayers_prod.json`,
`scripts/_tmp_import_dryrun.txt`. (The `_tmp_normalizer_*` verification files from this
session were already removed.)

## Gotchas re-confirmed / new
- `member_id` Query-default truthiness is why the route-DI tests fail when called
  directly — not a real bug; don't let it masquerade as a regression.
- `administered_by_name` in the parser = the 271 **"Party Performing Verification"**
  (`NM1*VER`) segment — for BlueCard that's the home plan (here BCBS SC, `00401`).
- A direct plan's own 271 can name itself **less** specifically than the hub's VER
  segment ("OF SC" vs "of South Carolina") — hence the carry-forward.
- Backend has no `--reload`; restart after every backend edit (hit this repeatedly).
