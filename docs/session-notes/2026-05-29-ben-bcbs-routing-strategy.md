# 2026-05-29 — B.E.N. BCBS routing strategy: response-as-truth + self-healing prefix cache

## What started this

Continuation of the BCBS alpha-prefix thread (see `2026-05-28-ben-bcbs-prefix-audit.md`
and `docs/ben/audit-workflow.md`). The curated ~18.8k-row CSV
(`docs/ben/BCBS_ALPHA_PREFIX_MAPPING.csv`) is partly stale: many prefixes are
accurate, some are wrong, and BCBS continuously issues/reassigns alpha and
alphanumeric prefixes across ~33 independent Blue plans. The official BlueCard
guidance is explicitly "verify current coverage through the plan/portal/EDI —
arbitrary prefix mapping risks incorrect claim routing."

Question for the session: **is there a better way than maintaining a correct
static prefix list?** Answer: yes — stop treating any prefix list as the source
of truth.

Branch: `feat/ben-verifications-search`.

## Core finding — the trust hierarchy is inverted

The prefix is a *prediction* of the home plan. The 271 response is *ground
truth*. Today the code has it backwards: the static/curated map **wins over** the
live response. It should be the reverse.

Every BlueCard 271 already carries authoritative home-plan identity we currently
treat as secondary:

- `NM1*PR` payer segment → real responding Blue plan + its **stable CMS Blue
  plan code** (e.g. `G00621` = BCBS IL). Captured today as
  `payer_id_from_response` but not used to validate routing.
- `administered_by` → true home plan when routed via the BlueCard hub
  (captured as `administered_by_name`; already drives learning, but the learned
  row can't override `reference`/`manual`/`seed`).

So the alpha prefix's *only* legitimate job is a **routing optimization**: when we
have a high-confidence mapping, route DIRECT to the home plan to get a rich 271
(full benefits) instead of the thin BlueCard-hub response. It must never be the
authority on *who the member is with* — the response is.

## Why the curated-list approach is structurally doomed (not just "old list")

- **The prefix is not a stable key.** New/reassigned prefixes land continuously;
  any snapshot is wrong the next day. BCBS's own guidance says don't rely on a
  static map (BCBSTX BlueCard prefixes; Excellus BlueCard FAQ).
- **No offline oracle to validate against.** Established 2026-05-28: Stedi's
  `aliases` field is payer/EDI IDs, NOT BlueCard prefixes (so the "Stedi alias
  search" tier at `smart_payer_service.py:399` is dead code for prefixes), and we
  decided not to scrape bcbs.com. There is no way to batch-verify 18.8k rows.
- **Wrong-but-confident is worse than empty.** The dry-run found 85 conflicts;
  the smoking gun (`smart_payer_service.py:74-79`) hard-routes 5 unverified
  prefixes to Florida Blue's `ULXRI`, producing rejections / foreign / thin 271s.

## The model: route → verify → self-heal

Every live check becomes a validation datapoint. No manual validation channel
needed. Three layers (most machinery already exists):

**Layer 1 — prefix as routing HINT (optimization only).**
Keep prefix→direct-route when confidence is high (rich 271 vs thin hub). This is
the only reason the map exists.

**Layer 2 — verify the route on every call; self-correct when wrong.**
Currently `_maybe_bluecard_hub_retry` (`eligibility.py:104`) only fires on
*provider*-enrollment AAA codes `43/50/51/52`. But when the **prefix routed to
the wrong plan**, the symptom is a *member*-not-found AAA (`67/72/75/79`) or a
thin/empty 271 from a plan that doesn't own the member — currently misread as
"fix the member ID." Add: a prefix-direct-routed BCBS check that returns
member-not-found (or empty benefits) falls back to the QDTRP BlueCard hub (routes
correctly via BlueExchange regardless of home plan), reads
`administered_by` / `payer_id_from_response`, and **corrects the map** (flip the
wrong entry, drop its confidence). This self-heals `XEE` et al. the first time a
real member hits them.

**Layer 3 — Insurance Discovery for unknown/low-confidence prefixes.**
Replace the thin-hub-only fallback. Stedi Insurance Discovery takes demographics
(+ member ID if present) and returns the *actual* payer, plan, member ID, group,
and a confidence indicator — no prefix map involved. Flow for an unknown prefix:
Discovery → real payer → route DIRECT for a rich 271 → learn prefix→plan.
Caveats: slower (up to ~120s), higher per-call cost, not 100%, medical-only — so
it's a fallback/enrichment path, NOT the default for every check.
`INSURANCE_DISCOVERY_URL` already wired at `stedi_service.py:447`.

Net: the map becomes a **self-healing cache** — seeded by the CSV, validated and
repaired by live responses, gaps filled by Discovery. No manual curation, no
scraping, no stale-list problem. BCBS's "verify through the portal" caveat is
satisfied because we verify against the live response every time.

## What changes vs. today

| Concern | Today | Proposed |
|---|---|---|
| Map authority | static/CSV `reference` is canonical, beats live 271 | live 271 (corroborated) wins; CSV/static are seeds |
| `_CANONICAL_SOURCES` | includes `reference` | drop `reference`; only hand-verified `manual`/`seed` immutable |
| Wrong-route detection | provider-enrollment AAA only (43/50/51/52) | also member-not-found (67/72/75/79) + thin-benefit on direct BCBS routes → hub re-route + correct |
| Unknown prefix | thin hub 271, hope to learn from administered_by | Insurance Discovery → real payer → direct rich 271 → learn |
| Validation channel | "TBD separate method" (unsolved) | every live check is a validation datapoint |

## Plan / sequencing

**(a) Immediate must-fixes — this branch, small + safe.**
1. Delete the 5 hard-routed wrong prefixes `XEE, YHJ, PFP, VGR, MIF`
   (`smart_payer_service.py:75-79`). Keep probe-confirmed `VMY` (+ `XJJ`, `XJB`).
   Deleting → unknown prefix → `home_plan_known=False` → routes via QDTRP hub →
   gets an answer + learns the real plan from `administered_by`. Correct behavior.
2. Leave `VNS / DDE / NDB` AS-IS for now (flagged to verify). They carry
   `stedi_id`s and are in the probe keep-list; removing a correct stedi_id would
   *regress* to thin hub responses. The Layer-2 self-heal loop will catch them if
   wrong, or resolve via a live probe. Do NOT change blindly.
3. `VBG` → Blue Shield of California (`TAUOB`) — KEEP. Empirically confirmed
   against a live 271 (2026-05-21); the CSV's "Anthem Maine" is wrong here. This
   is the canonical example of why empirical 271 > scraped directory.

**(b) Trust-hierarchy redesign — next, carefully.**
- Move `reference` out of `_CANONICAL_SOURCES` (`smart_payer_service.py:258`).
  CAUTION: not a one-liner. Reference rows import at `confidence=90, seen_count=1`;
  `_lookup_prefix_in_table` requires `seen_count >= _OBSERVED_SEEN_MIN (2)` for
  non-canonical rows, so naively de-canonicalizing `reference` would make the
  entire CSV untrusted and break routing. Needs a confidence-based trust tier
  (e.g. trust `reference` on confidence>=90 alone; let corroborated learned 271s,
  seen_count>=3 with agreeing payer ID, override it). Do this together with the
  corroboration logic — not as a quick fix.

**(c) Wrong-route self-heal loop (Layer 2).**
- Extend the hub-retry trigger to member-not-found AAA (67/72/75/79) + thin-benefit
  on direct BCBS routes; on hub success, correct the offending map row
  (flip/down-confidence) using `administered_by` / `payer_id_from_response`.

**(d) Insurance Discovery fallback (Layer 3) — its own branch.**
- Wire Discovery as the unknown/low-confidence resolver feeding direct routing +
  learning. Gate on cost/latency (fallback only).

## How self-heal works (convergence model) — for agents

The "missing information" comes from the **271 itself**: every BlueCard 271 carries
`administered_by_name` (the real home plan when a hub answered) and
`payer_id_from_response` (the responding plan's stable CMS Blue plan code, e.g.
`G00621`). When these reveal a different/own home plan, `eligibility.py:816` calls
`record_learned_mapping(prefix → home_plan)`.

**Two distinct mechanisms — don't conflate:**

1. **In-request retries (server-side, ONE agent click).** `_maybe_bluecard_hub_retry`,
   `_maybe_fep_dependent_retry`, `_maybe_bh_carveout_retry` fire extra 270s
   internally and return one consolidated result. The agent never sees this and
   does **not** re-run anything.

2. **Cross-patient learning (the self-heal).** The learned/corrected row benefits
   the **next** check for that prefix, not the current one, and is asymmetric:
   - **Demote fast:** a single disagreeing 271 corrects a wrong `reference` row to a
     fresh `learned` observation (seen_count=1 → not yet trusted → routes via hub).
     The wrong direct route STOPS on the very first error.
   - **Promote slow:** the corrected plan needs `seen_count ≥ _OBSERVED_SEEN_MIN (2)`
     of corroborating 271s before we route DIRECT to it again.

   Convergence for a brand-new/unknown prefix:

   | check | route | effect |
   |---|---|---|
   | 1st | QDTRP hub | answer returned; record (seen=1, not yet trusted) |
   | 2nd | QDTRP hub | corroborate (seen=2, now trusted) |
   | 3rd+ | direct → home plan | rich 271, full benefits |

**Do agents run verifications twice?**
- *For correctness:* **no** — once phase (c) extends the hub-retry trigger to
  member-not-found AAA (67/72/75/79), a wrong direct route auto-falls-back to the
  hub in the same request; the agent gets the right answer on the first click.
- *For benefit depth:* one narrow, optional case — the first patient on a brand-new
  prefix may get a thin hub 271 (eligibility-only). Re-running after the prefix
  converges to direct routing yields the richer response. Opportunistic, not
  required. (NB: this is NOT the ASO case — ASO 271s are thin by design regardless
  of routing.) Phase (c) can close even this by auto-firing one direct 270 in-request
  when a check learns a new direct stedi_id mid-flight and is holding a thin response.

- **ASO / self-insured trust plans (~60% of BCBS "no benefits" reports).** The
  271 is thin BY DESIGN regardless of perfect routing — routing fixes don't touch
  these. That's `feat/ben-aso-plan-kb` (group-number-keyed benefit overlay).
- **"Smart prefixes / AI member routing across all Blue plans" for 2026** seen in
  some RCM blogs is vendor speculation, not a shipped API. The
  response-as-truth + Discovery approach works with what Stedi exposes today.

## References

- Stedi Insurance Discovery: https://www.stedi.com/docs/healthcare/insurance-discovery
- Stedi Insurance Discovery API: https://www.stedi.com/docs/api-reference/healthcare/post-insurance-discovery
- BCBSTX BlueCard prefixes (verify, don't rely on static map): https://www.bcbstx.com/provider/claims/claims-eligibility/bluecard-prefix
- Excellus BlueCard FAQ (BlueExchange inter-plan routing): https://provider.excellusbcbs.com/resources/bluecard-faq

## Progress this session

- [x] Wrote this strategy note.
- [x] Must-fix #1: deleted XEE/YHJ/PFP/VGR/MIF from `BCBS_ALPHA_PREFIX_MAP`
  (`smart_payer_service.py`). Replaced with a provenance comment. `py_compile`
  clean. Confirmed against `scripts/_tmp_import_dryrun.txt`: all five were
  DIRECT-ROUTED conflicts (XEE→BSCA, YHJ→Anthem OH, PFP→Premera, VGR→Anthem CT,
  MIF→Anthem OH per the reference CSV). Test suite only asserts XJJ/VMY
  extraction + routing — none of the deleted five — so no test regression.
- [x] Must-fix #2: VNS / DDE / NDB resolved via user's direct BCBS prefix lookups
  (2026-05-29):
  - **DDE → KEPT.** User-confirmed Highmark BCBS of **Delaware** (ILQUL) = in-code.
    The reference CSV's "Highmark PA" is the wrong one. In-code wins.
  - **NDB → REMOVED.** User + CSV agree it's **Anthem BCBS of Wisconsin**, not
    BCBS North Dakota. The in-code AWBDZ (North Dakota) was the wrong trading
    partner. No probe-confirmed Anthem-WI Stedi ID, so removed → QDTRP hub →
    self-heal. YQJ stays ND (not flagged).
  - **VNS → REMOVED.** Could NOT be found via direct BCBS lookup; CSV says MA,
    in-code said IL; never probe-confirmed. Home plan genuinely unknown → removed
    → QDTRP hub → self-heal. BCX/BCB/SMW stay IL (not flagged).
  - All `py_compile` clean.
- [x] Must-fix #3: VBG kept (Blue Shield of CA / TAUOB) — empirically 271-confirmed.

## Naming-variant finding (raised by user 2026-05-29)

User flagged: the CSV writes "Blue Cross Blue Shield of Texas" but the official
BCBS lookup returns "Blue Cross **and** Blue Shield of Texas". Does the mismatch
affect Stedi responses?

**Answer: not for routing when a stedi_id is present** — the 270 routes on the
opaque `tradingPartnerServiceId` (e.g. QDTRP), never on the display name. The name
only matters in three *name→ID resolution* paths:
  1. import-time `_resolve_stedi` (CSV name → Stedi ID via normalize_insurance);
  2. route-time fallback `search_payers(name)` for rows WITHOUT a stedi_id
     (name string is sent as a Stedi payer-search query — variant changes ranking);
  3. `administered_by` learning (271 payer name → Stedi ID for the learned row).

For "BCBS of Texas" specifically it's safe: exact-match (step 1) fails on the
"and" variant (`_strip` keeps the word "and"), but the token-subset fuzzy step
(`insurance_normalizer.py:276`) scores on canonical-token coverage and resolves it
at 1.0. **Real exposure is the long-tail regional names NOT in the normalizer's
`_CANONICAL`** — those fail all 3 steps → name-only import → route-time search on a
variant string → possibly wrong/thin response.

Reinforces the core strategy: **key on stable IDs (CMS Blue plan code like G00621,
Stedi trading-partner ID), not name strings.** Response-as-truth learning (phase c/d)
sidesteps naming variants entirely.

Recommended cheap win for phase b: strip standalone "and" tokens in
`_normalize_key` so "blue cross and blue shield of X" == "blue cross blue shield
of X" at exact-match (confidence 1.0) instead of relying on the fuzzy step.

## Phase B - DONE this session (reference de-canonicalization + self-heal)

Implemented the trust-hierarchy inversion. Files:
`app/services/smart_payer_service.py`, `scripts/import_bcbs_prefix_reference.py`,
`app/workers/ben_eligibility_tasks.py`, `tests/test_ben.py`. All py_compile clean.

- **Trust tiers** replace the flat `_CANONICAL_SOURCES`:
  `_IMMUTABLE_SOURCES = ('manual','seed')` (never auto-overwritten);
  `reference` trusted for routing at `confidence >= _REFERENCE_CONFIDENCE_MIN (90)`
  but now CORRECTABLE; `learned` trusted only at `confidence>=50 AND seen>=2`.
- **`_lookup_prefix_in_table`** rewritten to the three-tier gate.
- **`record_learned_mapping`** rewritten SELECT-first with demote-fast /
  promote-slow: 271 agrees -> bump seen_count (source/confidence preserved); 271
  disagrees -> correct a `reference`/`learned` row to a fresh `learned` observation
  (conf 50, seen 1) so the wrong route stops immediately and the new plan needs
  re-corroboration before routing direct. `manual`/`seed` untouched.
- **New helpers** `_plan_identity_matches` / `_normalized_plan_key` (stedi-id
  decisive, else normalized canonical name; the and/& collapse the normalizer
  already does covers the "Blue Cross [and] Blue Shield" CSV-vs-271 variant).
- **Import script** WHERE now protects `('manual','seed','learned')` - a CSV
  re-import can no longer clobber a live-271 correction.
- **Refresh task** docstring updated (reference<->271 conflicts now auto-resolve).
- **Tests appended**: `TestPrefixTrustTiersPhaseB` (5) +
  `TestRecordLearnedMappingSelfHeal` (5) = 10 new, pure-logic with fake DBs.

### Test results (pytest DOES run locally - prior BEN notes were wrong about this)

Full `python -m pytest tests/test_ben.py`:
- WITH phase b: 366 collected -> 319 passed, 46 failed, 1 xfailed.
- BASELINE (all uncommitted edits git-stashed to HEAD): 292 passed, 46 failed.
- **The invariant that matters: 46 failed in BOTH runs - phase b adds 0 new
  failures.** All 10 new phase-b tests pass; existing BCBS prefix tests
  (`TestBcbsPrefixTableGating`, `TestBcbsPrefixResolution`,
  `TestBcbsPrefixExtraction`) still pass after the `_lookup_prefix_in_table` rewrite.

**The 46 failures are PRE-EXISTING and unrelated to BCBS routing** (identical count
with edits stashed). They share one root cause - a route dependency-injection
signature mismatch ("db is passed as http_request and ctx as db") already on
`feat/ben-verifications-search`, NOT introduced here. One,
`TestPayersSearchNormalizerFallback::test_bcbs_illinois_state_specific_query_surfaces_dtqaz`,
is a mock-shape bug in `app/routes/ben/payers.py:121` (`p.name` is a MagicMock, not
str). Both flagged for a separate cleanup pass; neither is a phase-b regression.

## Phase C - DONE this session (wrong-route self-heal trigger)

Closes the gap that made demote-fast fire only on hub-routed checks. Now a route WE
chose from the alpha prefix that comes back member-not-found or empty falls back to
the BlueCard hub in the SAME request; the downstream administered_by learning then
corrects the bad mapping. File: `app/routes/ben/eligibility.py`, `tests/test_ben.py`.
py_compile clean.

- **New `_AAA_MEMBER_NOT_FOUND_CODES = {67, 72, 75, 79}`** - member/subscriber not
  found (the symptom of a prefix pointing at a plan that doesn't own the member).
- **New `_is_routing_dead_end(parsed, response_payload)`** - True only when a 271
  carried NO verdict at all (is_active None, no plan, no group, zero benefits).
  Deliberately excludes ASO thin-Active (is_active True) so a self-insured trust
  never looks like a misroute.
- **`_maybe_bluecard_hub_retry` extended** with `route_was_prefix_resolved`. Two
  triggers: (1) provider-enrollment AAA 43/50/51/52 (unchanged, any route);
  (2) phase-c wrong-route - ONLY when `route_was_prefix_resolved` AND
  (member-not-found AAA OR dead-end). User-picked payers never trigger (2): a
  not-found there is a data-entry issue, surfaced not masked.
- **Call site** passes `route_was_prefix_resolved=bool(prefix_resolved_payer_id)`.
- **Stale-latch fix (important).** The route persists prefix_resolved_payer_id onto
  policy.payer_id BEFORE the Stedi call. If the prefix was wrong, the disagreeing
  271 demotes the mapping to learned/seen=1 (untrusted) - so the NEXT check's prefix
  lookup returns home_plan_known=False, prefix_resolved_payer_id is None, the
  resolver falls back to the STALE policy.payer_id, re-attempts the same failing
  direct route, and phase c can't fire (route_was_prefix_resolved=False). Fix: when
  the hub answers after a direct prefix route failed, persist policy.payer_id=QDTRP
  so repeat checks on that policy hit the always-answering hub and keep corroborating
  the real home plan; once it re-corroborates (seen>=2) the prefix override routes
  direct again.

### Convergence (same policy, wrong prefix) after phase c

| check | stored payer_id | route | outcome |
|---|---|---|---|
| 1 | (none) | prefix -> wrong plan X | member-not-found -> hub fallback -> answer; learn correct plan Y (seen=1); persist payer_id=QDTRP |
| 2 | QDTRP | hub | answer; corroborate Y (seen=2 -> trusted) |
| 3 | QDTRP | prefix override -> Y direct | rich 271 |

### Test results (genuine full run; pytest runs locally)

Appended `TestIsRoutingDeadEnd` (6) + `TestWrongRouteHubFallbackPhaseC` (6) = 12 new
(async driven via `asyncio.run`, `stedi_service` mocked with `AsyncMock`). All 12
pass.

Full `python -m pytest tests/test_ben.py`: **378 collected -> 331 passed, 46 failed,
1 xfailed.** The 46 are PRE-EXISTING and unchanged from the phase-b baseline (292
passed / 46 failed with all edits stashed) - phases b+c together add +39 passing
(10 + 12 + the 17 prior-passing that the env-var-filtered runs had hidden) and **0
new failures**. NOTE/CORRECTION to the phase-b section above: the 46 are NOT all
`TestWidgetVerify`; they span route-handler classes (`TestBuildCheckResponse`,
`TestEligibilityCheck*`, `TestEligibilityCheckGet/History`, `TestNotesCRUD`,
`TestTeamAssignment`, `TestE2EWorkflows`, `TestMultiTenancy`, `TestStediRequestBuilder`,
`TestProductionBugs::test_refresh_eligibility_wrong_args_bug`, and
`TestPayersSearchNormalizerFallback::test_bcbs_illinois_state_specific_query_surfaces_dtqaz`).
Common root cause: a route dependency-injection signature mismatch ("db is passed as
http_request and ctx as db") already on `feat/ben-verifications-search`. Zero
failures in any BCBS / prefix / phase-b / phase-c class.

## Not done (deferred by design - see Plan d)

- Insurance Discovery fallback (phase d) - unknown/low-confidence prefix -> Stedi
  Insurance Discovery (demographics -> real payer) -> direct rich 271 -> learn.
  Replaces the thin-hub-only fallback for genuinely unknown prefixes.
- Optional phase-c polish: when a check learns a NEW direct stedi_id mid-request and
  is holding a thin hub response, auto-fire one direct 270 in-request to upgrade
  benefit depth (removes the one opportunistic "run twice for full benefits" edge
  case). Low priority.
- CSV import (`import_bcbs_prefix_reference.py --apply`) - unblocked by phase b
  (lands as overridable `reference`). Run staging-first after review/merge +
  migration 218 applied.
- The cheap `and`/`&` exact-match normalizer tweak (optional polish).
- PRE-EXISTING (separate fix pass): the 46 route DI test failures above - not BCBS,
  not touched here.
