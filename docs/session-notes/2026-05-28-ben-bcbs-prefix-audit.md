# 2026-05-28 — B.E.N. BCBS alpha-prefix audit + validation-channel investigation

## What started this

BCBS policies persistently return wrong in-network / out-of-network benefit data.
Goal for the session: a full audit of the B.E.N. code, and integrate a curated
CSV of ~18.8k BCBS alpha-prefix → plan-name mappings (`docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv`)
to increase BCBS coverage. Continuation of in-progress work from a prior session
that crashed mid-stream.

Branch: `feat/ben-verifications-search`.

## Working-tree state at end of session (all uncommitted)

```
M app/routes/ben/eligibility.py
M app/services/smart_payer_service.py
M app/services/stedi_service.py
M app/workers/ben_eligibility_tasks.py
M app/workers/celery_app.py
M tests/test_ben.py
?? alembic/versions/218_bcbs_prefix_confidence.py
?? scripts/import_bcbs_prefix_reference.py
?? scripts/seed_bcbs_prefixes.py
?? scripts/validate_bcbs_prefixes.py            # created this session
?? scripts/_tmp_*                                # scratch (see Cleanup)
?? docs/ben/audit-workflow.md                    # excellent current-state map; READ FIRST
?? docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv        # the curated reference (~18.8k rows)
```

**Nothing applied yet**: migration 218 not run, seed not run, CSV not imported.
The in-progress code is largely complete but untested (Docker was down this session,
so `pytest` in the container wasn't run).

## What the in-progress work does (prior session)

Promotes the `bcbs_prefix_mappings` table from a learned-only cache into the
**single source of truth** for BCBS alpha-prefix → home-plan resolution:

- **Migration 218** — adds `confidence SMALLINT` (idempotent), backfills
  manual/seed→100, learned→50.
- **`lookup_bcbs_by_prefix` rewrite** (`smart_payer_service.py:322`) — new cascade:
  table (canonical + learned, trust-gated) → in-code seed → Stedi alias search →
  **unknown prefix returns `home_plan_known=False, name=None`** instead of the old
  wrong-but-confident `"BCBS Texas"` default. Genuinely good fix — callers must now
  check `home_plan_known` before trusting `name`.
- **Trust gating** (`_lookup_prefix_in_table`) — canonical sources
  (`manual`/`seed`/`reference`) always trusted; learned rows need
  `confidence ≥ 50` AND `seen_count ≥ 2`.
- **`seed_canonical_prefixes()`** — loads the in-code map into the table as
  `source='manual', confidence=100` (ON CONFLICT DO NOTHING).
- **Import script** (`import_bcbs_prefix_reference.py`) — loads the CSV as
  `source='reference', confidence=90`; protects `manual`/`seed` rows on conflict.
- **Parser fixes** (`stedi_service.py`) — alphanumeric prefix extraction
  (`P2A`, `H9B` were silently dropped before), capture `administered_by_id` from
  `benefitsRelatedEntities` (PR / Party Performing Verification, NOT IL), AAA code
  `52` added to the BlueCard-hub retry set.
- **Quarterly refresh worker** (`ben_eligibility_tasks.refresh_bcbs_prefix_mappings`,
  beat-scheduled in `celery_app.py`) — self-heals canonical seed, surfaces
  learned→canonical promotion candidates, reports (never auto-applies) external
  additions.
- **14 new tests** in `tests/test_ben.py` (prefix extraction, resolution contract,
  table gating).

## Root-cause finding — the in-code map is partly WRONG and currently wins

The prior session's own import dry-run (`scripts/_tmp_import_dryrun.txt`) found
**85 conflicts** between the in-code `BCBS_ALPHA_PREFIX_MAP` and the curated CSV.
The smoking gun (`smart_payer_service.py:74-79`):

```
VMY, XEE, YHJ, PFP, VGR, MIF  →  all "Florida Blue", hard-coded stedi_id=ULXRI
```

Only **VMY** was probe-confirmed. The CSV says the other five are five *different*
plans in five *different* states (XEE→Blue Shield of CA, YHJ→Anthem OH, PFP→Premera,
VGR→Anthem CT, MIF→Anthem OH). Someone confirmed `VMY→ULXRI` worked, then attached
five unverified prefixes to the same hard-coded trading-partner ID. **Those five now
hard-route to Florida Blue's EDI endpoint** → rejection or foreign/thin 271 → wrong
or missing INN/OON benefits. This is the reported bug.

Design flaw enabling it: the import treats the *entire* in-code map as
`manual`/confidence-100 (protected), so importing the CSV does **not** correct
these — it only "reports them for review." The wrong entries keep winning.

Counter-example proving "CSV always wins" is also unsafe: `VBG`
(`smart_payer_service.py:152`) — in-code says Blue Shield of CA, confirmed against a
live 271; the CSV says Anthem Maine and is wrong there.

## Validation-channel investigation (the main thing we learned today)

Question explored: can we validate the CSV's prefix→plan mappings against an
authoritative system?

1. **Stedi payer directory — does NOT work for prefix validation.** Stedi's
   `aliases` field is payer/EDI IDs (`00590`, `TXBCBS`, `BCBSIL`), **not** BlueCard
   alpha prefixes. Searching Stedi for `XJJ` / `VMY` / `PWF` returns **0 items**.
   - **Audit bug discovered:** the "Stedi alias search" tier in the production
     resolver (`smart_payer_service.py:413`, step 3 of `lookup_bcbs_by_prefix`) is
     effectively **dead code for BlueCard prefixes** — it never hits. The comment
     claiming it "often returns a usable home-plan stedi_id" is empirically false.
   - Stedi *is* excellent at the other direction: plan **name → trading-partner ID**
     (`Florida Blue`→`ULXRI`, `Anthem Blue Cross`→`LAESW`, `BCBS of Illinois`→`DTQAZ`).
     Useful for the coverage problem (only 57/169 CSV plan names resolve via the
     normalizer today; Stedi name-search resolves far more).
2. **bcbs.com — official prefix finder exists, decided NOT to scrape.** The page
   has a real prefix lookup; reverse-engineered the endpoint to
   `POST https://www.bcbs.com/planfinder/{type}` (Next.js app, urlencoded body with
   the `member-id` prefix). Automating it is brittle/ToS-gray. **User decided to
   stop this route** and validate prefixes another way.
3. **Empirical 271 probe** — authoritative but needs a real active member ID per
   prefix; this is what the runtime learning loop already captures from live checks.

## Decision (user)

> "Start with the CSV as a base and patch errors as they occur. It seems like most
> are accurate."

So: **import the curated CSV as the base/source of truth and fix-forward.** User
will validate prefixes via a separate method (TBD) rather than scraping bcbs.com.

## Key design tension to resolve before importing (IMPORTANT for tomorrow)

"Patch errors as they occur" conflicts with the current protection logic:

- `reference` is in `_CANONICAL_SOURCES`, so `record_learned_mapping` will **refuse
  to overwrite** a reference row even with strong 271 corroboration. If a CSV prefix
  is wrong, the live-271 learning loop **cannot** auto-correct it. That defeats
  "patch as errors occur."
- **Decision needed:** either (a) drop `reference` out of the always-protected set
  so high-`seen_count` learned 271s can override it, or (b) keep reference protected
  but rely on the quarterly refresh + manual fixes. Recommend (a) with a high
  corroboration bar, since the CSV is explicitly a best-effort base.

Also, to make the CSV the base, the wrong in-code entries must stop winning:
- **Must-fix regardless of policy:** delete/correct the 5 unverified direct-routed
  Florida-Blue prefixes `XEE, YHJ, PFP, VGR, MIF` (and re-check the other DIRECT-ROUTED
  conflicts flagged in `_tmp_import_dryrun.txt`: `VNS`→IL, `DDE`→Highmark DE,
  `NDB`→ND, `VBG`→BSCA[keep]). These hard-route today.
- Keep only the empirically-confirmed in-code entries as protected canonical
  (those with dated 271-probe provenance: VMY, XJJ, XJB→Florida Blue; PWF→Anthem CA;
  VBG→Blue Shield CA; SMW/BCX/VNS/BCB→DTQAZ [verify VNS]; DDE→Highmark DE;
  NDB/YQJ→ND). Let the CSV own everything else.

## Prior-session items audit (planned vs implemented)

Background Explore agent reviewed all BEN session notes vs current code: ~82% of
tracked items shipped. Relevant gaps still open:
- `feat/ben-aso-plan-kb` — curated per-(payer, group) benefit overlay for ASO trust
  plans (the real fix for ASO "no benefits"). Not built; gated on a VerifyTX
  discovery call.
- Generalize the FEP dependent-mismatch retry beyond FEP (the "Caras" pattern).
- `process_batch_eligibility` still calls Stedi but never persists rows
  (`ben_eligibility_tasks.py`).
- SaaS dashboard B.E.N. tile hidden even when the feature is enabled.
- PHI: pre-commit lint rule + full-codebase PHI-logging audit + CloudWatch historical
  purge (compliance-gated).
None of these are the INN/OON routing bug; the prefix work is the live thread.

## Artifacts created this session

- `scripts/validate_bcbs_prefixes.py` — Stedi cross-check validator. **Its
  prefix-as-alias premise is invalid** (see finding #1). Still useful if repurposed
  to do plan-name → trading-partner-ID resolution for CSV coverage. Decide tomorrow:
  repurpose or delete.
- `docs/ben/audit-workflow.md` — (from prior session) the authoritative end-to-end
  B.E.N. map. Read this first when resuming.

## Cleanup done

- Removed this session's pure-scratch probe (`scripts/_tmp_stedi_probe.py`) and the
  5-row smoke-test output (`scripts/bcbs_prefix_validation.csv`).
- Pre-existing `scripts/_tmp_bcbs_analyze.py`, `_tmp_bcbs_report.txt`,
  `_tmp_import_dryrun.txt` left in place (prior-session scratch; contain the
  dry-run + conflict analysis referenced above — useful, delete when done).

## Next steps (tomorrow)

1. Decide the `reference`-protection policy (tension above) — recommend letting
   high-corroboration 271 learning override `reference` rows.
2. Remove/correct the wrong direct-routed in-code prefixes (XEE/YHJ/PFP/VGR/MIF +
   re-check VNS/DDE/NDB); keep only probe-confirmed in-code entries as protected.
3. Bring Docker up; run `pytest tests/test_ben.py` for the 14 new tests; confirm
   migration 218 chains off `217_ctm_call_transfer_schema`.
4. Run migration 218 + `seed_bcbs_prefixes.py` + `import_bcbs_prefix_reference.py --apply`
   (staging first).
5. Optionally repurpose `validate_bcbs_prefixes.py` to resolve CSV plan names →
   Stedi trading-partner IDs (expands direct-routing coverage beyond the 57/169 the
   normalizer resolves today).
6. User to determine their separate prefix-validation method.
