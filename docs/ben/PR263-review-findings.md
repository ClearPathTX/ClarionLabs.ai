# PR #263 — `feat/ben-bcbs-routing` review findings

Reviewer: in-depth pass on the BCBS routing pipeline. Reviewed after merging `origin/main`
(commit `8c5ee0a6`). Scope: the routing brain (`ben_eligibility_routing.py`), the three
call sites, the self-healing prefix map (`smart_payer_service.py`), the normalizer widening,
the worker, and the migration.

## Severity legend
- 🔴 HIGH — correctness bug that defeats a stated goal of the PR
- 🟡 MEDIUM — latent crash / inconsistency
- 🟢 LOW — cleanup / nit

---

## Status (2026-06-04)
- 🔴 #1 — **FIXED** in `eligibility.py` (upgrade-first latch) + regression test
  `TestCheckEligibilityLatchesUpgradedRoute` (verified red without the fix).
- 🟡 #2 — **RESOLVED by removal**: `check_expiring_coverage` retired at the team's
  request. Task function + both beat entries (celery_app.py, task_manager.py) +
  sync-monitor entry + tests deleted. Null-guard moot.
- 🟢 #3 — **FIXED**: `record_learned_mapping` write now runs in a SAVEPOINT
  (`db.begin_nested`) and no longer force-commits or session-rolls-back the shared
  session. Tests `test_write_runs_in_savepoint_without_session_commit` +
  `test_write_failure_rolls_back_savepoint_not_session` (latter verified red against
  the old `db.rollback()` behavior).
- 🟢 #4 — **FIXED**: removed the misleading no-op `get_db()` wrapper in
  `ben_eligibility_tasks.py`; `refresh_bcbs_prefix_mappings` calls
  `get_unscoped_session()` directly. Module docstring corrected (was "coverage-lapse
  detection only").

## Merge-resolution reconciliation (2026-06-04)
The main-merge conflict in `LeadDetailSalesforce.tsx` had pitted Matt's
"Add to VOB Queue" / persistent "In VOB Queue" panel button (PR body lists it as a
deliverable) against main's `handleSubmitToVerify` (Flagler 2026-06-03 client ask:
always-present submit that auto-advances the lead to Pending VOB). The initial
resolution kept main's flow but dropped Matt's idempotency indicator. **Reconciled**
so both survive: when the latest check is already in `vobRecords`, the panel shows
Matt's "In VOB Queue" badge; otherwise it shows main's stage-advancing
"Submit to Verify" button. Verified `tsc --noEmit` + `npm run build` clean.

---

## 🔴 1. `check_eligibility` clobbers a successful direct upgrade back to QDTRP  [FIXED]

**Files:** `app/routes/ben/eligibility.py:380-391`, `app/services/ben_eligibility_routing.py:719,757-758`

`run_bcbs_routing` computes `hub_answered` **once, before** the thin→direct upgrade
(routing.py:719) and returns it unchanged. By contract (asserted in
`tests/test_ben.py::TestRunBcbsRoutingOrchestrator::test_hub_answer_promotes_learns_and_upgrades`,
lines 4585-4588), after a *successful* upgrade the result is simultaneously:

- `hub_answered = True`
- `upgraded = True`
- `resolved_payer_id = <direct home-plan id, e.g. NYNYD>`  (NOT QDTRP)

The `check_eligibility` route latches the policy on `hub_answered` alone:

```python
if (_routing.hub_answered
    and prefix_resolved_payer_id
    and prefix_resolved_payer_id != "QDTRP"
    and policy.payer_id != "QDTRP"):
    policy.payer_id = "QDTRP"      # <-- fires even when we upgraded to a direct route
```

So when the in-request upgrade succeeds — the exact convergence the PR is built to
achieve — the route **throws away the resolved direct home-plan id and pins the policy
to the QDTRP hub**. The next check re-routes through the thin hub instead of going
direct, defeating the upgrade.

Two distinct defects, both in this route only (the CRM `vob.py` path latches on
`resolved_payer_id` and is correct; `smart_verify` doesn't persist a policy):

  a. The QDTRP latch should be gated on `not _routing.upgraded`.
  b. When `_routing.upgraded` is True, `policy.payer_id` should be set to
     `_routing.resolved_payer_id` (the confirmed direct home plan) — `check_eligibility`
     currently never persists the upgraded direct id at all (only the CRM path does),
     an inconsistency between the two flows the PR claims to unify.

**Suggested fix (route side):**

```python
if _routing.upgraded and resolved_payer_id and resolved_payer_id != policy.payer_id:
    _ensure_ben_payer(db, resolved_payer_id, parsed.get("payer_name_from_response") or policy.payer_name)
    policy.payer_id = resolved_payer_id
elif (_routing.hub_answered
      and prefix_resolved_payer_id
      and prefix_resolved_payer_id != "QDTRP"
      and policy.payer_id != "QDTRP"):
    policy.payer_id = "QDTRP"
```

**Missing coverage:** no test exercises how `check_eligibility` consumes
`hub_answered`/`upgraded`/`resolved_payer_id`. Add a route-level test for the
upgrade-succeeds path asserting `policy.payer_id == <direct id>`, not QDTRP.

---

## 🟡 2. `check_expiring_coverage` crashes on orphaned check relations  [RESOLVED — task removed]

**File:** `app/workers/ben_eligibility_tasks.py` (was lines 85-96)

Iterated `expiring` checks and dereferenced `patient.last_name` / `policy.payer_name`
with no null guard. The list endpoint (`eligibility.py:843`) explicitly guards for
checks whose `patient`/`policy` relation is missing, proving orphaned rows exist.

Resolution: the team retired the weekly coverage-lapse alert entirely ("we do not
want to use that anymore at all"). The task function was deleted (mirroring the prior
auto_reverify_census / process_batch_eligibility removals so it can't be re-enabled by
editing only a schedule), along with both beat entries (celery_app.py, task_manager.py),
the sync_monitor_api.py monitor entry, and the TestCheckExpiringCoverage tests. The
quarterly `refresh_bcbs_prefix_mappings` task remains. If coverage-expiry alerting is
ever wanted again, rebuild it with null-safe patient/policy handling.

---

## 🟢 3. `record_learned_mapping` rollback can drop the route's pending `policy.payer_id`  [FIXED]

**File:** `app/services/smart_payer_service.py:665-669`

On a learning failure it calls `db.rollback()` on the **request-scoped** session. At
that point `check_eligibility` has an uncommitted `policy.payer_id = prefix_resolved_payer_id`
(eligibility.py:274) that the rollback would discard. Self-heals on the next check, so
low severity — but the learning helper reaching into the caller's transaction is a
sharp edge. Consider a SAVEPOINT (`db.begin_nested()`) for the learning write, or
document that callers must not hold uncommitted state across the call.

---

## 🟢 4. `ben_eligibility_tasks.get_db()` is a misleading no-op wrapper  [FIXED]

**File:** `app/workers/ben_eligibility_tasks.py:42-49`

The `try/return/except` can never take the except branch (nothing between assignment
and return raises). It's not a generator or context manager despite the name. Either
inline `get_unscoped_session()` at the two call sites or make it a real
`@contextmanager`. Cosmetic.

---

## Things that are RIGHT (verified, not just skimmed)

- **Three-path unification** via `run_bcbs_routing` is real; CRM `vob.py` and
  `smart_verify` consume the result correctly. Only `check_eligibility`'s latch is wrong (#1).
- **Convergence model** (demote-fast / promote-slow): learned rows trusted at
  `seen_count >= 2`, reference at `confidence >= 90`, immutable `manual`/`seed` never
  auto-overwritten. Sound and well-documented.
- **`_lookup_prefix_in_table`** degrades gracefully if the `confidence` column is absent
  (pre-migration), so deploy ordering (code before migration) won't hard-fail routing.
- **`_contains_word_bounded`** is a manual boundary scan (no regex injection on dynamic
  keys) and fixes the real "bcbs of montana" → "bcbs of mo" false match.
- **Worker is conservative** — read-only / report-only, no unauthorized 270/271s,
  external sources never auto-applied. Directly addresses the prior "BEN is changing
  my work" support tickets.
- **`_ensure_ben_payer`** FK guard prevents a freshly-routed home plan from silently
  rolling back the whole save. Good defensive design.
- **18 service-layer unit tests pass** (orchestrator, phase-c hub fallback, upgrade
  name-preservation, prefix gating, ensure-ben-payer).

## Pre-existing (NOT introduced by this PR — flagged separately)

46 failures in `tests/test_ben.py` exist on the PR branch independent of the main merge
(404s on note/team/history routes, pydantic/MagicMock errors in `build_check_response`).
These look like a test-harness/fixture problem (routes not mounted in the test app, or
seed data missing under SQLite), not production bugs. Worth a separate fix pass.
