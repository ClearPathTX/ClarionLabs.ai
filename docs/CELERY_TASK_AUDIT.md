# Celery Task Audit — 2026-05-12

**Purpose.** A reference + audit of every scheduled Celery task in
`app/core/task_manager.py`'s `beat_schedule`. For each task: what it does
in plain English, why the system needs it, who consumes its output, what
breaks if it stops, and behavioral evidence that it is (or isn't)
actually doing its job.

---

## Decision Matrix — what do we do with each task?

Each task is sorted into one of 5 buckets. The question for each is
*"if a real user opened the app right now, would they notice if this
task stopped firing?"*

- **KEEP** — working, tied to a live user-facing feature, leave alone.
- **FIX** — supposed to drive a live feature but is broken or stalled.
- **FINISH** — task is built, downstream feature is not yet shipped but
  is planned. Keep the task running so data accumulates; treat as
  dependency for the future product work.
- **DELETE** — task and its feature are both truly abandoned. (Used
  conservatively — when in doubt, FINISH.)
- **DEFER** — works, but low value or no current consumer; revisit
  later. No action needed now.

**Context that drove these classifications:**

- **Live features today**: AI Analyst + Pulse tab + Command Center,
  Auto-dialer + CRM + BEN, Mac mini SMS + trial lifecycle + onboarding.
- **Aspirational (backend ready, frontend not yet surfaced)**: search
  term recommendation panel, keyword opportunity recommendations, ad
  creative grading dashboard, anomaly alerts in Pulse (being built),
  recommendation feedback loop UI (rate/accept/reject + measurement
  follow-up). The backend routes already exist
  (`app/routes/recommendation_feedback_api.py`,
  `app/routes/visual_patterns_api.py`,
  `app/routes/google_ads_dashboard_api.py`) — only the UI is missing.
- **Conservative DELETE bias.** After per-task review with the user,
  13 tasks landed in DELETE — most are the ML-feedback-retraining
  loop (5 tasks) and the search-term tier-tuning loop (3 tasks)
  whose statistical assumptions don't fit our data volume. The
  feedback-CAPTURE skeleton stays in FINISH (a much simpler /
  attainable feature — see "Design note: AI recommendations +
  feedback capture" below). Everything else in DELETE is
  independently abandoned (campaign alerts UI never built, weekly
  digests with no opted-in users, activity-daily-report half-built,
  sentinel-retag obsolete after OAuth, Meta-anomaly redundant
  with #57).

Rows you flip from one bucket to another, just say which task numbers
move and where.

---

### KEEP (31 tasks) — working, tied to live features

| # | Task | Why keep |
|---|---|---|
| 16 | sync-fireflies-daily | 10k+ fireflies-sourced tasks; surfaces in user task dashboard |
| 21 | ben-check-expiring-coverage | BEN is a live feature; coverage-expiry alerts go to admin email |
| 22 | activity-batch-insert | 15M+ rows; backbone of audit log for security investigations |
| 24 | activity-cleanup-old | Retention enforcement (90d); table would grow unbounded otherwise |
| 25 | activity-cleanup-security-events | Compliance retention (365d) on resolved security events |
| 26 | mac-mini-poll-messages | Compat stub since agent moved to HTTP push; harmless no-op |
| 27 | mac-mini-health-check | 391k heartbeat rows; ops dashboard health source |
| 28 | mac-mini-cleanup-health-logs | Retention enforcement for #27's table |
| 29 | mac-mini-catchup-welcome-messages | 99.99% welcome coverage on 20k+ leads; safety net |
| 30 | retrain-meta-ml-models-weekly | 4-of-5 meta models retrain weekly; fatigue subtask is the FIX subitem |
| 33 | meta-leads-sync | Primary Meta lead intake; 5,319 leads ingested |
| 34 | meta-forms-discovery | Settings form-picker depends on this hourly enumeration |
| 35 | ctm-form-reactors-sync | Lead forwarding URLs cascade; critical when CTM rotates keys |
| 36 | publish-queue-depth | Drives queue-depth ECS auto-scaling |
| 37 | publish-db-pool-metrics | Drives db-pool-exhaustion alarm + scaling |
| 38 | publish-http-metrics | Drives p50/p95/p99 SLO dashboards |
| 39 | publish-task-failure-metrics | Worker health visibility |
| 43 | check-connection-health | Per-source health → notifications + Sync Dashboard |
| 44 | notify-failing-connections | 4k+ daily digest notifications; admins rely on this |
| 45 | check-meta-sync-health | Meta sync staleness watchdog; tight feedback loop |
| 46 | check-trial-expirations | SaaS trial state machine; payment leakage protection |
| 47 | send-trial-reminders | Trial-to-paid conversion touchpoint |
| 48 | process-onboarding-drip-emails | Day-1/3/5/7/10 activation emails for new orgs |
| 49 | reset-demo-data-daily | Demo org kept fresh for sales demos |
| 51 | transfer-sf-leads-to-tenant-orgs | Live SF → tenant CRM flow; 1,481 leads/24h |
| 52 | finalize-pending-call-attempts | Twilio reconciliation; 0 stuck calls in 7d (working) |
| 54 | refresh-state-of-business | Command Center hero ribbon for all 40 active orgs |
| 55 | generate-module-briefs | Launcher card status dots; 128 briefs/day |
| 56 | generate-clarion-starters | Console UI starter prompts |
| 59 | dialer-watchdog-kill-stuck-calls | Safety net for stuck Twilio calls; live dialer feature |
| 60 | crm-prospect-sync-all-orgs | 2,256 prospects in 7d; live CRM pipeline |

(31 tasks. Net count out of 60: KEEP 31 + FIX 6 + FINISH 10 + DEFER 2 + DELETE 11 = 60.)

---

### FIX (6 tasks) — must work for a live feature

| # | Task | What's broken / what to fix |
|---|---|---|
| 32 | embed-new-call-notes-daily | **478,152 call notes, ZERO embedded.** AI Analyst RAG over call notes is dead. Verify `OPENAI_API_KEY` env, that the task is in prod's `INCLUDE_MODULES`, manually invoke with one-note probe to surface the error. Backfill historical 478k after the unblock. |
| 41 | **weekly-synth-takeaways (Pulse)** — IN PROGRESS | **Code refactor landed on this branch — review good.** Window-split into separate `_7d` (weekly Mon) and `_30d` (monthly 1st) tasks with window-aware dedupe cutoffs; backward-compat shim retained; Phase 6 anomaly signal fold-in via `format_recent_anomalies`. **Remaining gap:** the beat schedule entry at `app/core/task_manager.py:758` still points to the combined `generate_synth_takeaways` task on the old weekly Monday 6 AM crontab — need to replace with two entries (`weekly-synth-takeaways-7d` Mon 6 AM → `_7d` task; `monthly-synth-takeaways-30d` 1st of month 6 AM → `_30d` task). The silent-`{}`-returns and `False`→`skipped` misclassification noted in the original audit are still present but lower priority now that retries actually fire. |
| 53 | recalculate-daily-stats | **Dialer rep History tab stale.** `rep_daily_stats.MAX(stat_date)` = 2026-05-04 (8 days behind) despite 6,466 recent calls. **Live consumer confirmed:** `Front_End_UI/clearpath-ui/src/components/dialer/HistoryTab.tsx:152` consumes `historyData.daily_stats` via `GET /auto-dialer/admin` → `app/routes/auto_dialer/admin.py:377-388` which queries `RepDailyStatsDB`. NOT the CTM dashboard. Check 02:15 UTC celery logs; add a "stat_date > 1 day stale" alarm. |
| 20 | ben-auto-reverify-census | **Daily re-verify produces 0 `auto_reverified` history rows** despite 396 eligibility checks total. BEN is live. Confirm whether eligible stale-patient query returns rows; check 08:00 UTC celery logs. |
| 57 | detect-anomalies-hourly | **0 `anomaly_detected` notifications ever.** Two-signal AND (z-score AND band-cross) likely too strict. Manually invoke with verbose logging; weaken gate. **Now also feeds Pulse:** `format_recent_anomalies` (added by the #41 Pulse refactor) appends `=== RECENT ANOMALIES ===` from `notifications WHERE notification_type='anomaly_detected'` into the Pulse takeaways prompt. So once #57 starts producing notifications, it makes Pulse smarter automatically. |
| 30 (sub) | fatigue-model never registers a version | 4 of 5 meta models retrain; fatigue is silently skipped. Minor FIX-subitem of an otherwise-WORKING #30. Add validation around `mgr.register_version()` for fatigue. |

---

### FINISH (10 tasks) — backend ready, frontend / feature work needed before these earn their keep

These tasks are running (or trying to run) and write to real tables. The
**reason they appear useless is that the consumer UI doesn't exist yet,
not because the tasks are broken.** Keep them running so data
accumulates while you build the frontend.

| # | Task | What needs to be built |
|---|---|---|
| 11 | **optimize-search-terms-weekly** | **One-line bug fix first:** `MarketingFeatureEngineer()` missing `db=` arg crashes every campaign; exception swallowed at line 236. After the fix, this surfaces ~20 keyword opportunities + 20 negative-keyword recommendations per campaign per week. Then build the **search-term recommendations panel** on the Google Ads dashboard to surface them. |
| 13 | measure-search-term-recommendations | Lightweight follow-up to #11 — marks recs as "measured" 7 days after implementation. Useful for the UI to show "this rec was acted on; here's the impact." |
| 14 | extract-search-term-learnings | **Pattern aggregator that feeds `proven_patterns.py`** — populates `search_term_learnings` table read at every analyst Google Ads insight call to inject account-tier / industry-tier / global-tier patterns into the Claude system prompt. **Not** the tier-tuning ML loop (that was #12/#15, deleted) — this is the pattern-population task that keeps in-context learning fresh. |
| 17 | daily-visual-analysis-and-grading | **Already WORKING and producing data:** 71k grades, 1.4k image features, 416 pattern weights, all refreshed daily. Needs the **ad creative grading dashboard** to surface it. **Cost flag:** runs Claude Vision against every new Meta ad image daily across 40 orgs — meaningful Anthropic spend while the UI doesn't exist. If the dashboard is more than ~3 months out, consider pausing the task and re-enabling closer to the UI ship date. |
| 5 | retrain-ml-models | **`ml_model_versions` empty for call/lead prediction.** TWO distinct issues: (a) empty training DataFrame — `/app/models/call_prediction/` exists but empty on disk, so the task hits `no_data` skip path; (b) even when training succeeds, `retrain_ml_models` writes pkl via `joblib.dump` but never calls `UnifiedModelVersionManager.register_version()`. Bug class is NOT the same as #11 (different feature-engineer class). See "Model training fix plan" for the full diagnosis + fix sequence. |
| 58 | tick-template-schedules-every-minute | **0 enabled `template_schedules` rows** — the workflow-multipliers feature (user-defined recurring AI Analyst queries) is built end-to-end on the backend but no users have created schedules yet. Cost is trivial (1 indexed SELECT against an empty table per minute). Keep running; ready for when the template-creation UI lands. |
| 3 | measure-recommendation-outcomes | Part of the AI-recommendation feedback **capture** loop (see design note below). Measures campaign metric deltas 7-14 days after a user implements a recommendation. Drives "your AI recs had a 73% success rate this month" trust signals + per-account context injected into future prompts. |
| 4 | measure-manual-actions | Same shape as #3 but for manually-applied changes reps log in the UI. Same downstream consumer: trust signals + prompt context. |
| 7 | link-recommendations-to-changes | Attribution: matches implemented recs to Google Ads change events (sets `recommendation_feedback_id` on the event). 80% confidence threshold has produced zero matches historically — needs to be tuned down (try 65-70%) once the rec UI is generating volume. |
| 9 | extract-change-learnings | **Same role as #14 but for Google Ads change events** — aggregates positive `google_ads_change_events` into `ml_change_learnings` patterns. Feeds `proven_patterns.py` at every analyst Google Ads insight call. Currently starved upstream (no measured-positive change events), but the task itself is the population path that revives once the feedback-capture feature ships and #3/#7 start producing data. |

**Tickets these would map to:**
1. "Fix search-term optimizer one-liner" (10 min)
2. "Build search-term recommendations UI on Google Ads dashboard" (~ days)
3. "Build ad creative grading dashboard" (~ days; data is already piling up)
4. "Fix ML retraining feature engineer arg" (10 min — same bug class as #1)
5. "Build AI recommendations + feedback capture UI" (larger; see design note below; unblocks #3, #4, #7 and brings 4 currently-dormant tasks back to life)

---

### Design note: AI recommendations + feedback capture (planned feature)

**Status today.** Clarion does NOT generate recommendations to users
today. The infrastructure is half-built: `recommendation_feedback` table
exists, API routes exist (`POST /feedback/implemented`,
`POST /feedback/rejected`, `PUT /feedback/{id}/decision`,
`PUT /feedback/{id}/rating`), and the measurement Celery task (#3)
exists. **What's missing**: any UI that surfaces an AI-generated
recommendation to a user with a thumbs-up/thumbs-down + implement
action. The last `recommendation_feedback` row was written
**2026-03-04 17:41 UTC** (69 days dead at audit time). 2,286 historical
rows total — most in `pending` status.

**Planned design (when the feature ships).** Clarion will surface
recommendations for Google Ads + Meta Ads + (possibly) Salesforce + CTM.
Each recommendation lives in `recommendation_feedback` with a
`feedback_status` lifecycle: `pending → implemented | rejected →
measuring → measured`. Users decide; the system measures 7-14 days
later.

**Critical design choice: capture, don't retrain.** The original design
(reflected in Celery tasks #6, #8, #9, #10, #42, all now DELETE)
imagined a self-improving ML loop where measured outcomes feed back
into model retraining as sample weights. **That doesn't work at our
scale**, and trying to make it work would be a multi-quarter
distraction. The honest math:

- **Volume.** Tier-aware ML feedback learning (global/industry/account
  tiers) needs ~50-200 measured outcomes per tier to extract
  statistically meaningful patterns. Historical data shows ~25 feedback
  rows/day across all 40 orgs. At that rate, account-tier learning
  (which needs per-account decision volume) never converges; even
  industry-tier learning takes a year+ to get useful signal.
- **Attribution.** When a rep implements "pause this keyword" and ROAS
  improves 15%, was it the pause, seasonality, a competitor pulling
  spend, or the 3 other changes the rep made the same day? The
  `link-recommendations-to-changes` task tries to attribute via Google
  Ads change events at 80% confidence and has produced zero matches
  ever. Marketing attribution is genuinely hard.
- **Reward signal.** "Success" isn't one number. A rec that lowers CPL
  but tanks lead quality looks like a win to the loop and a loss to
  the user.

**Three legitimate uses for captured feedback that don't require
retraining models:**

1. **Trust signal.** Surface "73% of Clarion's recs you implemented
   improved ROAS this month" so users develop confidence in the AI.
2. **Prompt-tuning signal.** When iterating Clarion's recommendation
   prompts, look at historical reject/fail patterns to see what kinds
   of recs flop. Tune the *prompt*, not the model.
3. **In-context personalization.** When generating future recs for an
   account, inject "this account rejected your last 3 bid-adjustment
   recs and implemented 2 keyword recs" into the prompt. Claude adapts
   in-context dramatically better than a retrained model would on this
   data volume.

**What this means for the Celery task list:**

- **KEEP in FINISH:** #3 (measure outcomes), #4 (measure manual
  actions), #7 (link to change events). These are the **capture +
  attribution skeleton** — enough to power the three legitimate uses
  above.
- **DELETE:** #6 (learn-from-feedback; the TODO that was never going
  to work), #8 (retrain-with-feedback), #9 (extract-change-learnings),
  #10 (analyze-recommendation-success rate), #42
  (evaluate-learning-quality). These are the ML-retraining-on-feedback
  loop — the part that doesn't make sense at our data volume. If we
  ever hit 10× the org count and 100× the feedback volume, we can
  reconsider Stage 2/3.

This is the same pragmatic pattern most marketing-AI products use,
they just don't say so out loud. "Our AI learns from your feedback" is
typically prompt engineering + in-context personalization, not online
model retraining.

---

### DELETE (11 tasks)

Tasks where the feature is either gone, redundant, or not worth
finishing. Pull the beat_schedule entry, the task definition, and the
task module if nothing else imports it.

| # | Task | Why delete |
|---|---|---|
| 1 | check-campaign-alerts-every-15-min | The campaign-alert-rules CRUD UI exists in the frontend (`Front_End_UI/.../services/notificationApi.ts`), but **no user is receiving alerts** today. Emails are sent via `email_service.send_campaign_alert_email` but there's no in-app notification panel filtering on `notification_type='campaign_alert'`. Decision: revisit if/when alerting becomes a real product surface; not worth running 1,200+ notifications/week into the void. |
| 2 | send-weekly-digests | 0 `weekly_digest` notifications in 30 days — task doesn't even write Notification rows, only sends emails. No evidence anyone is opted-in or actively wants this. Trial/onboarding/insight-digest features cover the "weekly summary" need better when they're built out. |
| 23 | activity-daily-report | Runs 4 COUNT queries against the 15M-row `user_activities` table every night, packages the numbers into a dict, logs them, throws the result away. Nobody reads the log. Half-built feature (the email send was never wired up). Cleaner to delete than to leave running. |
| 31 | meta-daily-anomaly-check | Redundant with `#57 detect-anomalies-hourly`, which already covers Meta CPM/CTR/frequency among its metrics AND writes `notifications` rows (which `format_recent_anomalies` feeds into Pulse). #31 returns its anomaly list from the Celery task and the value evaporates (no DB write — line 586 has the never-implemented TODO). Finishing #31 would duplicate #57's work; deleting it removes a daily compute cycle that produces nothing. |
| 50 | retag-sentinel-campaign-performance | Originally needed when Wellness Haven's Google Ads data was loaded into the sentinel org during testing without an OAuth connection. OAuth onboarding now works end-to-end, so every tenant's data lands under its own org from the start — sentinel-tagged rows shouldn't exist anymore. Task is doing six-hourly upserts that no longer match a real data path. |
| 12 | analyze-search-term-trends | Part of the per-tier ML confidence-tuning loop. The *aggregator* (#14) and the *runtime injector* (`proven_patterns.py`) are kept (Option B). What we're killing here is the tier-tuning step that adjusts confidence multipliers based on whether high-confidence recs actually performed well — needs ~50-200 measured recs per tier to extract signal and we're well below that. Vanilla scoring will be ~90% as good. |
| 15 | analyze-search-term-success | Observability for the tier-tuning loop being deleted (cascade with #12). The patterns themselves still feed Claude via `proven_patterns.py`; this reporting task is the part with no consumer. |
| 6 | learn-from-feedback | Has a permanent `# TODO` at line 160 — Stage 2 of the ML feedback loop was scaffolded but never implemented. See "Design note: AI recommendations + feedback capture" — at our data volume, retraining models from feedback doesn't work; the captured feedback's value is in trust signals + prompt iteration + in-context personalization, not online model training. |
| 8 | retrain-with-feedback | Stage 3 of the same dead-end loop as #6. Without a feedback-derived training signal, this is duplicate of #5 retrain-ml-models. |
| 10 | analyze-recommendation-success | Reporting on the tier-success-rate aggregation. `ml_change_learnings` patterns themselves stay (kept by #9) and get injected into prompts via `proven_patterns.py`; this task's "X% of bid-adjustment recs in healthcare succeeded globally" reporting has no consumer in the codebase or UI. |
| 42 | evaluate-learning-quality | Weekly QA on the rec-feedback-driven retraining loop we're not building. The capture-not-retrain design (see Design note) renders this redundant — once the rec UI ships, "trust signal" dashboards can compute success rates on demand from the API rather than running a weekly background QA task. |

If, when you read the FINISH list, any of those feel like "no, that's
not on the roadmap, kill it" — move them here too.

---

### DEFER (2 tasks) — deactivate but don't delete

Tasks for features that are not currently in active use but that the
user wants to preserve for future revival. Remove the beat_schedule
entry (so they stop firing) but keep the task module + function in
the codebase. When/if the feature ships, re-add the beat_schedule
entry.

| # | Task | Why defer |
|---|---|---|
| 18 | collect-copy-performance-daily | **AI ad copy generation feature is fully dormant** — `copy_generation_log` is empty (0 rows ever). The task itself runs against an empty table and produces nothing. Deactivate scheduling; preserve the task + service code so the copy-feedback loop is intact when/if the copy-generation UI ships. |
| 19 | retrain-copy-weights-weekly | Downstream of #18 — same dormancy. Deactivate scheduling; preserve code. |

---

### Ambiguous / I want your call

These I could go either way on. Tell me which bucket to put them in:

| # | Task | My read | Your call |
|---|---|---|---|
| 40 | weekly-insight-digest | Same ambiguity as #2 — 0 weekly_digest rows. SUSPECT. Is this a feature users actively want / are opted into? | FIX or DEFER? |
| 6 | learn-from-feedback (TODO at line 160) | The task scaffolding is there but Stage 2 of the loop is literally unimplemented. Either FINISH (with TODO scope) or DEFER (acknowledge it's a placeholder) | FINISH or DEFER? |

---

## Severity-ordered fix sequence (what to actually DO next)

Once you've reviewed the buckets above, the work falls in this order:

1. **Finish the #41 Pulse beat schedule wiring.** Code refactor on this branch looks good. Replace the `weekly-synth-takeaways` beat entry at `app/core/task_manager.py:758` with two entries pointing at the new split tasks (`weekly-synth-takeaways-7d` on Mon 6 AM → `generate_synth_takeaways_7d`; `monthly-synth-takeaways-30d` on 1st of month 6 AM → `generate_synth_takeaways_30d`). Mark FIXED once wired.
2. **One-line fix: search-term optimizer (#11).** Pass `db=marketing_db` to `MarketingFeatureEngineer(...)`. Same fix likely unblocks ML model registry writes (#5, #8) too.
3. **Probe: BEN auto-reverify (#20).** Find why 0 history rows; either no eligible patients or a silent crash.
4. **Embeddings fix (#32).** Single-note probe → find the actual error; bulk backfill 478k after unblock.
5. **Anomaly notifications fix (#57).** Weaken the two-signal AND gate so candidate anomalies start landing in `notifications`. Once flowing, Pulse takeaways pick them up automatically via `format_recent_anomalies`.
6. **Recalculate-daily-stats fix (#53).** Check 02:15 UTC logs; add staleness alarm.
7. **Delete dead tasks (#1, #50, #31).** Pull beat_schedule entries + task modules. Mechanical cleanup, low risk; mostly removes log noise and CloudWatch metrics from things nobody reads.
8. **Feedback loop revival (FINISH list).** The big one — UI for recommendation rating + measurement. Probably its own multi-ticket epic.
9. **Ad creative grading dashboard (FINISH list, #17).** Data is already there; just needs a page.
10. **Search-term recommendations UI (FINISH list, #11-15).** After step 2 unblocks data flow, build the panel.

Items 1-7 are an afternoon-or-two of focused work; #8-10 are real product work.

---

Verdicts:

- **WORKING** — recent fresh writes consistent with the schedule.
- **NO-OP** — task runs successfully but produces nothing (feature flag
  off, no eligible rows, empty inputs). Called out only when the no-op
  looks unintended.
- **BROKEN** — task crashes, swallows an exception, or writes nothing
  despite eligible inputs.
- **SUSPECT** — code path looks correct but DB evidence is inconclusive.
- **UNKNOWN** — needs more investigation.

## Environment

- **Branch:** `feature/analyst-polish-integration`
- **Celery entry point:** `app.worker` → `app.core.task_manager.celery_app`
  (verified `ps -ef`).
- **DB:** `clarion_postgres` on production RDS — reflects what the prod
  ECS worker has done. Local `docker-compose` celery hits the same DB.
  All audit queries are read-only.
- **Two container images at different staleness levels** (verified
  2026-05-12):
  - `clearpath-celery-beat`: task_manager.py is **920 lines** (current
    with source). Beat schedules ALL 60 tasks.
  - `clearpath-celery` (worker): task_manager.py is **691 lines**
    (stale). Its `INCLUDE_MODULES` is missing 13 task modules
    (`synth_takeaway`, `template_scheduler`, `dialer_watchdog`,
    `crm_prospect_sync`, `clarion_starter`, `clarion_brief`,
    `state_of_business`, `meta_forms_discovery`,
    `ctm_form_reactors_sync`, `anomaly_detection`, `thread_memory`,
    `project_memory`, `gdpr`). When beat publishes these task names
    locally, the worker has nothing registered to handle them — they
    sit in the broker until they expire.
  - **Prod ECS** has a separate, newer image. DB evidence shows several
    of the "missing-locally" tasks are actively writing rows
    (`clarion_briefs`, `clarion_starters`, `command_center_snapshots`,
    `crm_enhancement WHERE status='prospect'`), confirming prod's image
    has those modules.

When a verdict reads "WORKING (prod) / dead (local)" it means: prod ECS
worker runs it, local docker celery does not.

## How to use this document

- Quick scan: the **Findings Index** below shows every task's verdict
  in one row.
- Deep dive: per-task subsections explain **what + why + consumed by**
  and quote SQL evidence.
- The **Severity Summary** lists the highest-leverage broken tasks.

---

## Findings Index

| # | Task | Verdict | Headline |
|---|---|---|---|
| 1 | check-campaign-alerts-every-15-min | **DELETE** | Writes 1,212 notifications/7d but no frontend consumer surfaces them; alerting feature deferred |
| 2 | send-weekly-digests | **DELETE** | 0 `weekly_digest` notifications ever; no opted-in users; weekly-summary need covered by other features |
| 3 | measure-recommendation-outcomes | **FINISH** | Feedback-capture skeleton (see design note); lights up when rec UI ships |
| 4 | measure-manual-actions | **FINISH** | Same — feedback capture for manually-applied changes |
| 5 | retrain-ml-models | **FINISH** | Two issues: empty training DataFrame + missing model-registry wire-up. NOT the same bug as #11. See "Model training fix plan" |
| 6 | learn-from-feedback | **DELETE** | Permanent TODO; ML-feedback-retraining doesn't fit our data volume (see design note) |
| 7 | link-recommendations-to-changes | **FINISH** | Attribution layer for feedback capture; tune 80% threshold down once volume exists |
| 8 | retrain-with-feedback | **DELETE** | Stage 3 of the dead-end ML-feedback loop; duplicate of #5 without a feedback signal |
| 9 | extract-change-learnings | **FINISH** | Pattern aggregator; `ml_change_learnings` feeds `proven_patterns.py` runtime prompt injection |
| 10 | analyze-recommendation-success | **DELETE** | Cascade kill with #9 |
| 11 | optimize-search-terms-weekly | **FIX → FINISH** | One-line `db=` fix unblocks recommendations panel data; downstream UI is FINISH work |
| 12 | analyze-search-term-trends | **DELETE** | Per-tier confidence tuning; account volume too low for ML learning to extract signal |
| 13 | measure-search-term-recommendations | **FINISH** | Lightweight; marks "rec was acted on" for the UI |
| 14 | extract-search-term-learnings | **FINISH** | Pattern aggregator; `search_term_learnings` feeds `proven_patterns.py` runtime prompt injection |
| 15 | analyze-search-term-success | **DELETE** | Observability for tier-tuning loop being deleted |
| 16 | sync-fireflies-daily | WORKING | 10,352 fireflies-sourced tasks, latest today 04:39 |
| 17 | daily-visual-analysis-and-grading | **FINISH (cost flag)** | 71,423 ad_grades, refreshed today 01:00; needs ad-grading UI to be useful. Claude Vision spend is real while UI doesn't exist. |
| 18 | collect-copy-performance-daily | **DEFER** | `copy_generation_log` empty; AI copy-gen feature dormant. Deactivate scheduling, keep code for future revival. |
| 19 | retrain-copy-weights-weekly | **DEFER** | Downstream of #18; deactivate scheduling, keep code. |
| 20 | ben-auto-reverify-census | SUSPECT | 0 `auto_reverified` history entries despite 396 eligibility checks |
| 21 | ben-check-expiring-coverage | WORKING | Code clean; alerts returned for caller |
| 22 | activity-batch-insert | WORKING | 15M+ user_activities rows; flowing every 30s |
| 23 | activity-daily-report | **DELETE** | 4 COUNTs against 15M-row table nightly; result logged + thrown away; half-built feature |
| 24 | activity-cleanup-old | WORKING | 394k rows pending next Sun-3-AM cleanup |
| 25 | activity-cleanup-security-events | WORKING | Monthly; 541 events total |
| 26 | mac-mini-poll-messages | WORKING (NO-OP stub) | Real polling moved to agent HTTP push |
| 27 | mac-mini-health-check | WORKING | 391,238 heartbeat log rows, latest 17:00 today |
| 28 | mac-mini-cleanup-health-logs | WORKING | Logs rolling; 7-day retention enforced |
| 29 | mac-mini-catchup-welcome-messages | WORKING | 99.99% of 20,936 leads have welcome_message_sent_at |
| 30 | retrain-meta-ml-models-weekly | **PARTIAL** | 4 of 5 models retrain; `fatigue` never produces a version |
| 31 | meta-daily-anomaly-check | **DELETE** | Redundant with #57; never wrote notifications; #57 already covers Meta metrics |
| 32 | embed-new-call-notes-daily | **BROKEN** | 478,152 call notes, ZERO embedded |
| 33 | meta-leads-sync | WORKING | 5,319 meta leads, latest created 17:00 today |
| 34 | meta-forms-discovery | WORKING (prod) | 149 forms, last_seen 16:17 today |
| 35 | ctm-form-reactors-sync | WORKING (prod) | 110 reactors, last_synced 13:42 today |
| 36 | publish-queue-depth | WORKING | Heartbeat fresh (~1 min ago) |
| 37 | publish-db-pool-metrics | WORKING | Heartbeat present |
| 38 | publish-http-metrics | WORKING | Heartbeat present |
| 39 | publish-task-failure-metrics | WORKING | Signal handler + Redis counter |
| 40 | weekly-insight-digest | SUSPECT | 0 `weekly_digest` notifications ever; may have no opted-in users OR silent fail |
| 41 | **weekly-synth-takeaways (Pulse)** | **FIX in-progress** | Code refactor landed (window-split + window-aware dedupe + anomaly fold-in); beat schedule still points to combined task on old cadence — needs split-task wiring before FIXED |
| 42 | evaluate-learning-quality | **DELETE** | QA on the ML-feedback-retraining loop we're not building (see design note) |
| 43 | check-connection-health | WORKING | Heartbeat ~3h ago (within 6h schedule) |
| 44 | notify-failing-connections | WORKING | 4,096 sync_health notifications |
| 45 | check-meta-sync-health | WORKING | Heartbeat ~2 min ago |
| 46 | check-trial-expirations | WORKING | 8 trialing / 1 grace / 21 expired orgs — healthy state machine |
| 47 | send-trial-reminders | WORKING | Code clean, owners resolved correctly |
| 48 | process-onboarding-drip-emails | WORKING | 3 orgs in last 11d with `emails_sent` JSON marks |
| 49 | reset-demo-data-daily | WORKING | Demo org has 1,350 campaign_performance rows |
| 50 | retag-sentinel-campaign-performance | **DELETE** | Vestigial from pre-OAuth Wellness Haven testing; OAuth onboarding now lands tenant data directly under tenant org |
| 51 | transfer-sf-leads-to-tenant-orgs | WORKING | 1,481 SF leads transferred in last 24h |
| 52 | finalize-pending-call-attempts | WORKING | 0 NULL outcomes out of 6,466 call attempts in 7d |
| 53 | recalculate-daily-stats | **FIX** | `rep_daily_stats` last stat_date 2026-05-04 (8d stale); dialer History tab consumer confirmed (`HistoryTab.tsx:152`) |
| 54 | refresh-state-of-business | WORKING (prod) | 40 snapshots for 40 orgs, updated 17:00 today |
| 55 | generate-module-briefs | WORKING (prod) | 128 briefs (40 orgs × ~3 modules) generated today 03:31 |
| 56 | generate-clarion-starters | WORKING (prod) | 126 rows, generated today 05:54 |
| 57 | detect-anomalies-hourly | **BROKEN** | 0 `anomaly_detected` notifications ever |
| 58 | tick-template-schedules-every-minute | **FINISH** | 0 enabled schedules; trivial cost; feature on roadmap — leave running |
| 59 | dialer-watchdog-kill-stuck-calls | WORKING (prod) / dead (local) | Redis-only; no DB row to probe |
| 60 | crm-prospect-sync-all-orgs | WORKING (prod) | 2,256 prospects created in last 7d |

## Severity Summary

**Critical (action required):**

1. **`#41 weekly-synth-takeaways` (Pulse) — IN PROGRESS.** Code refactor
   on this branch is good (window-split into `_7d` weekly + `_30d`
   monthly tasks, window-aware dedupe cutoffs, Phase 6 anomaly
   fold-in via `format_recent_anomalies`). **Last step:** the beat
   schedule entry at `app/core/task_manager.py:758` still points to the
   combined `generate_synth_takeaways` task on weekly Mon 6 AM — replace
   with two entries pointing at the new split tasks.
2. **`#11 optimize-search-terms-weekly`** — one-line bug in
   `SearchTermKeywordOptimizer.__init__` crashes every campaign;
   exception swallowed. Fix unblocks the search-term recommendations
   panel data flow.
3. **`#32 embed-new-call-notes-daily`** — 478,152 call notes; ZERO
   embedded. Task has never written a row.
4. **`#57 detect-anomalies-hourly`** — 0 notifications ever. Two-signal
   AND gate too strict. Once it produces rows, the new
   `format_recent_anomalies` fold-in (added by the #41 refactor)
   automatically pulls them into Pulse takeaways.
5. **`#5 retrain-ml-models`** — `ml_model_versions` empty for
   `call_prediction`/`lead_prediction`. **Two distinct issues** —
   empty training DataFrame (call_level_data / keyword_performance
   feeding `create_training_dataset` is producing nothing) AND
   missing `UnifiedModelVersionManager.register_version()` wire-up
   even when training does succeed. Bug class is NOT the same as
   #11 — the audit's earlier "shared bug" theory was wrong. See
   the **"Model training fix plan"** section at the top of this doc
   for the full diagnosis. Also includes the Meta `fatigue` model
   subitem (4 of 5 Meta models train fine; fatigue hits its own
   empty-data filter inside `MetaFatigueFeatureEngineer`).

**To delete (11 tasks):** `#1`, `#2`, `#6`, `#8`, `#10`, `#12`,
`#15`, `#23`, `#31`, `#42`, `#50`. Six of these are the
ML-feedback-retraining loop that doesn't fit our data volume (see
"Design note: AI recommendations + feedback capture" above) and the
tier-tuning reporting tasks. The remaining five are
independently-decided abandoned features (#1 campaign alerts, #2
weekly digests, #23 activity report, #31 Meta anomaly check
redundant with #57, #50 sentinel retag obsolete after OAuth).
**Note:** `#9 extract-change-learnings` and `#14
extract-search-term-learnings` are kept in FINISH (Option B) — they
populate the `ml_change_learnings` / `search_term_learnings` tables
that `app/llm/proven_patterns.py` reads at every analyst insight call
for in-context prompt injection.

**To deactivate but keep (DEFER, 2 tasks):** `#18`, `#19` — copy
learning. AI ad copy generation feature is dormant; preserve code
for future revival, remove from beat_schedule.

**Suspect (needs investigation):**

- `#20` `ben-auto-reverify-census` — 396 eligibility checks total,
  0 with `action='auto_reverified'`. Daily 8 AM task not writing
  history.
- `#40` `weekly-insight-digest` — 0 notifications ever; could be no
  opted-in users or silent failure.
- `#30` (subitem) `fatigue` model never registers a version — 4 of 5
  meta models retrain weekly; fatigue silently skipped.

**Cross-cutting:** the local `clearpath-celery` worker image is stale
(missing 13 task modules). Rebuild to get parity with prod.

**Methodology note.** This pass used 7 parallel sub-agents (round 2)
with mandatory DB probes per task. One agent (Cat 7) fabricated a
"circular import causes worker bootstrap failure" diagnosis for
anomaly_detection / template_scheduler / dialer_watchdog — verified
false: those modules are simply missing from the local worker image (no
import is attempted, no bootstrap failure occurs). The same agent's DB
probes for `command_center_snapshots`, `clarion_briefs`,
`clarion_starters`, and `crm_enhancement WHERE status='prospect'` were
accurate and have been kept. All other high-impact verdicts were
independently spot-checked against live DB queries and worker logs.

---

## Model training fix plan — Google Ads + Meta fatigue

This is the master-list of supervised model training work needed to get
every ML model in the system training on schedule. The audit found that
**3 of the 7 supervised models never produce a saved version**: Google
Ads call_prediction, Google Ads lead_prediction, and Meta fatigue. All
three fail the same way at the surface — empty training datasets — but
each has a different upstream cause that needs its own diagnosis. The
4 that ARE training (Meta lead/creative/demographic/anomaly via #30)
serve as the working reference.

### Current model training inventory

| Platform | Model | Trainer | Trains on | Status |
|---|---|---|---|---|
| Google Ads | `call_prediction` | `#5` weekly | `keyword_performance` ⨝ `call_level_data` | ❌ Empty training set; `/app/models/call_prediction/` exists but empty |
| Google Ads | `lead_prediction` | `#5` weekly | `keyword_performance` ⨝ `crm_enhancement` | ❌ Empty training set; `/app/models/lead_prediction/` exists but empty |
| Google Ads | `search_term_optimizer` (rule-based) | `#11` weekly | `search_term_performance` per campaign | ❌ `MarketingFeatureEngineer()` missing `db=` arg — crashes every campaign |
| Meta Ads | `meta_lead_prediction` | `#30` weekly | `meta_ads_insights_daily` ⨝ lead outcomes | ✅ Latest version 2026-05-10 |
| Meta Ads | `meta_creative_prediction` | `#30` weekly | `meta_ads_insights_daily` ⨝ `meta_ads_creatives` | ✅ Latest 2026-04-26 |
| Meta Ads | `meta_demographic_optimizer` | `#30` weekly | `meta_ads_insights_daily` (demographic breakdowns) | ✅ Latest 2026-05-10 |
| Meta Ads | `meta_anomaly_detection` | `#30` weekly | `meta_ads_insights_daily` (rolling stats) | ✅ Latest 2026-05-10 |
| Meta Ads | `meta_fatigue_detection` | `#30` weekly | `meta_ads_insights_daily` (frequency + CTR trends) | ❌ Empty training set; `/app/models/meta_fatigue_detection/` directory doesn't even exist |

### Correction to a wrong theory from earlier audit passes

Earlier rounds of this doc claimed `#5 retrain-ml-models` and `#11
optimize-search-terms-weekly` share the same `MarketingFeatureEngineer(db=)`
bug. **That's wrong.** Verified by grep across the whole codebase: only
ONE call site has the missing `db` arg — `search_term_optimizer.py:56`.
`#5` uses `CallPredictionFeatureEngineer(db)` and
`LeadPredictionFeatureEngineer(db)`, which are different classes that
already pass `db` correctly. The audit's "bundle the fix with #11" line
was wishful thinking; these are independent fixes.

### Fix plan per model

#### 1. `optimize-search-terms-weekly` (#11) — the actual `db=` bug

**Diagnosis (confirmed).** `SearchTermKeywordOptimizer.__init__` at
`app/ml/search_term_optimizer.py:56` does:
```python
self.feature_engineer = MarketingFeatureEngineer()
```
But `MarketingFeatureEngineer.__init__` at
`app/ml/feature_engineering.py:27` is `def __init__(self, db: Session)`.
The call raises `TypeError: missing 1 required positional argument:
'db'`. The exception is swallowed at `search_term_tasks.py:236` so the
task reports `processed_campaigns=0` without surfacing the error.

**Fix.** One-line change at `search_term_optimizer.py:56`:
```python
self.feature_engineer = MarketingFeatureEngineer(db)
```
The `SearchTermKeywordOptimizer.__init__` already receives a `db`
parameter; just forward it. Also remove the bare `except` at
`search_term_tasks.py:236` or replace with `except Exception as e:
logger.exception(...)` so future per-campaign failures surface.

**Verification after fix.** Manually invoke
`optimize_search_terms_weekly` against one campaign and confirm
`search_term_keyword_recommendations` gets new rows. Watch next
Saturday 2:30 AM UTC run for ~20 recs/campaign × N campaigns.

#### 2. `retrain-ml-models` (#5) — Google Ads call + lead prediction

**Diagnosis.** Two separate problems, both real:

**(a) Empty training set.** Verified `/app/models/call_prediction/`
and `/app/models/lead_prediction/` are empty directories in prod —
the task hits the `if not call_df.empty:` else branch at
`ml_training_tasks.py:66-67` and `98-99` and returns
`{"status": "skipped", "reason": "no_data"}` without raising.

Possible causes for the empty DataFrame, in order of likelihood:
- `CallPredictionFeatureEngineer.create_training_dataset` joins
  `keyword_performance` against `call_level_data` filtered to the
  last 120 days. If `call_level_data` has stopped getting written
  (CTM forwarding issue, GCLID mapping issue), the join produces 0
  rows. Quick probe:
  `SELECT COUNT(*), MAX(call_datetime) FROM call_level_data WHERE
  call_datetime > now() - interval '14 days'`. If this is low or
  empty, that's the bug.
- The default `min_impressions=5` filter may be too strict for the
  current data. Lower to 1 and see if rows appear.
- The query may be hardcoded to specific org_ids or facility names
  from an older single-tenant era. Read `create_training_dataset`
  in `call_prediction.py:91-160` and `lead_prediction.py:41-160`
  carefully — look for hardcoded filters.

**(b) Missing model registry wiring.** Even when training DID
succeed historically, `retrain_ml_models` at lines 58 and 89 calls
`call_model.save()` / `lead_model.save()` which writes pkl files
via `joblib.dump` (`call_prediction.py:445`) but **never calls
`UnifiedModelVersionManager.register_version()`** the way
`meta_ml_tasks` does (see `meta_ml_tasks.py:305-318` for the
pattern). That's why `ml_model_versions WHERE model_type IN
('call_prediction','lead_prediction')` returns 0 even if pkl files
existed.

**Fix.**
1. Diagnose the empty-data cause first. Manually invoke
   `retrain_ml_models` with `loguru` at DEBUG level and capture the
   `create_training_dataset` sample count + the source-table row
   counts at the same time. If `call_level_data` is the bottleneck,
   that's a separate ticket (data ingestion, not ML training).
2. Once training produces a non-empty DataFrame, mirror the
   `meta_ml_tasks` pattern in `retrain_ml_models` to register each
   trained model in `ml_model_versions`. Per model:
   ```python
   from app.ml.model_registry import UnifiedModelVersionManager
   mgr = UnifiedModelVersionManager("call_prediction", db)
   version_string = mgr.next_version_string()
   mgr.register_version(
       models={
           "classifier": call_model.classifier,
           "regressor": call_model.regressor,
           "feature_columns": call_model.feature_columns,
       },
       version_string=version_string,
       metrics=call_metrics,
       feature_columns=call_model.feature_columns,
       training_data_info={"samples": len(call_df), "lookback_days": 120},
       training_started_at=training_started_at,
       set_as_active=True,
   )
   ```
   Same shape for `lead_prediction`. This is what makes the model
   queryable, auditable, and A/B-testable via `model_registry.py`.

**Verification after fix.**
`SELECT model_type, MAX(created_at), COUNT(*) FROM ml_model_versions
WHERE model_type IN ('call_prediction', 'lead_prediction') GROUP BY
1` should return 2 rows with fresh timestamps after the next Sun 2
AM run (or after a manual trigger).

Also verify `/call-analysis/recommendations` returns real
recommendations (the endpoint at `app/routes/call_analysis_api.py:276`
loads `CallPredictionModel` via `get_ml_model()`; once pkl files
exist on disk it should produce non-fallback responses).

#### 3. Meta fatigue model (#30 subitem)

**Diagnosis.** `meta_ml_tasks._train_fatigue_model` at
`meta_ml_tasks.py:258` is correctly wired — calls
`mgr.register_version()` like the other 4 Meta models do. It still
produces 0 versions, and `/app/models/meta_fatigue_detection/`
doesn't even exist on disk. That means the task is hitting the
`if df.empty:` early-return at line 274 every time:
```python
if df.empty:
    logger.warning("No training data for Meta Fatigue Detection")
    return {"model": "fatigue", "status": "skipped", "reason": "no_data"}
```

The other 4 Meta models train against `meta_ads_insights_daily` and
succeed. Fatigue uses the SAME table but with different feature
engineering — `MetaFatigueFeatureEngineer.create_training_dataset`
needs frequency + CTR + impression trends over time, and labels each
ad as "fatigued" or "healthy" based on rules (see
`meta_fatigue_detection.py:301`). Possible reasons it produces an
empty DataFrame while the other 4 don't:

- Fatigue labeling rules require a minimum trend window (e.g. 14+
  days of consecutive daily insights per ad). If most ads in
  production have shorter lifespans or sparse daily insights, the
  trend window never fills.
- The training query may require ad-level breakdowns where the
  others use account-level — fewer rows survive after grouping.
- A `min_impressions` or `min_lifetime` threshold somewhere may be
  too strict.

**Fix.**
1. Read `MetaFatigueFeatureEngineer.create_training_dataset` end to
   end (`app/ml/meta_fatigue_detection.py`, ~line 35-218) to find
   the row-discarding filters.
2. Run the query manually with logging at each filter step to see
   where rows get dropped. Likely the lookback window or min-trend
   filter.
3. If the issue is real data sparseness, either (a) lower the
   thresholds, or (b) document that fatigue needs more historical
   data and re-enable training after the data accumulates.

**Verification after fix.**
`SELECT COUNT(*), MAX(created_at) FROM ml_model_versions WHERE
model_type = 'fatigue'` should return >0 after the next Sun 1:30 AM
UTC run.

### Sequence (low-risk to high-leverage)

1. **#11 search-term optimizer one-liner** — 10 min code change, no
   data dependency. Easiest win.
2. **#5 diagnose empty training set** — manual invocation + DB probe;
   may reveal a separate data-ingestion issue.
3. **#5 add registry wiring** — once training data exists, copy the
   meta_ml_tasks pattern. ~30 min.
4. **#30 fatigue model diagnosis** — read the feature engineer, find
   the row-discarding filter, adjust or document the data-volume
   constraint.

Order matters: don't add registry wiring (#5 step 3) until training
actually produces a non-empty DataFrame, otherwise you'll register
empty/garbage models.

---

## 1. Recommendation outcomes + ML training + change learning

#### `check-campaign-alerts-every-15-min`
- **Module/function:** `app/core/task_manager.py:check_campaign_alerts`
- **Schedule:** every 15 min

**What this is and why it exists.** Continuously monitors active
campaign alerts (cost thresholds, CTR targets, ROAS limits) against
real-time Google Ads performance data. When an alert condition is met,
the task writes an in-app `Notification` and optionally sends email to
the alert owner. This is the real-time watchdog: campaigns can drift
from expectations within hours, and users want immediate notification
to react. Without it, small performance leaks compound until weekly
reviews.

- **Inputs:** `CampaignAlert` (rules + thresholds), `AdGroupPerformance`
  (last 7d aggregates), `UserEmailPreference` (notification opt-in)
- **Outputs:** `notifications` rows with
  `notification_type='campaign_alert'`; emails via
  `email_service.send_campaign_alert_email()`
- **Consumed by:** **No frontend consumer.** Verified: the
  campaign-alert *rules* CRUD UI exists in
  `Front_End_UI/clearpath-ui/src/services/notificationApi.ts`
  (settings page to create/edit alert thresholds), but no component
  filters `notifications` on `notification_type='campaign_alert'` and
  no notification panel surfaces the triggered alerts. Emails fire via
  `email_service.send_campaign_alert_email`, but users aren't actively
  receiving them as an intentional product feature.
- **Failure impact:** None today — no user-visible surface depends on
  this.
- **Verdict:** **DELETE**
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM notifications
  WHERE notification_type='campaign_alert' AND created_at > now() - 7d`
  → `(1212, 2026-05-12 16:47:05)`. 1.2k notifications/7d going into a
  table no UI reads. Decision (from user, 2026-05-12): "no users are
  receiving any alerts at all" — defer the alerting product surface to
  a future iteration.
- **Recommendation:** Pull the beat_schedule entry
  `check-campaign-alerts-every-15-min`. The `CampaignAlert` model +
  CRUD routes can stay (so future alerting work doesn't need to
  re-create the data model). Delete `email_service.send_campaign_alert_email`
  if nothing else uses it.

#### `send-weekly-digests`
- **Module/function:** `app/core/task_manager.py:send_weekly_digests`
- **Schedule:** Mon 9 AM UTC

**What this is and why it exists.** Sends a Monday-morning summary
email to users with `weekly_digest_enabled=true` aggregating 7-day
performance (spend, conversions, ROAS). Habit-forming touchpoint; many
managers never step back to see the weekly trend without a prompt.

- **Inputs:** `UserEmailPreference` (digest opt-in), `AdGroupPerformance`
  (last 7d)
- **Outputs:** Emails via `email_service.send_weekly_digest_email()`
  (note: does NOT write a `Notification` row, unlike campaign alerts)
- **Consumed by:** User email inbox
- **Failure impact:** Engagement metric drops; users miss the weekly
  state-of-business snapshot.
- **Verdict:** **DELETE**
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM notifications
  WHERE notification_type='weekly_digest'` → `(0, NULL)`. Note the
  task doesn't write notifications today (emails only); absence
  doesn't prove a silent failure, but combined with "no users have
  opted in" the task has no purpose today.
- **Code flags:** No Notification row written → no observability from
  the DB. Email errors are caught + logged but never surface.
- **Recommendation:** Pull the `send-weekly-digests` beat_schedule
  entry and remove the `send_weekly_digests` function from
  `task_manager.py`. Weekly-summary need is better covered by the
  trial/onboarding/insight-digest features when those mature.

#### `measure-recommendation-outcomes`
- **Module/function:** `app/workers/recommendation_tasks.py:measure_recommendation_outcomes`
- **Schedule:** Daily 3 AM UTC

**What this is and why it exists.** Stage 1 of the ML recommendation
feedback loop. Picks up rows in `recommendation_feedback` with
`feedback_status='measuring'` and `implementation_date ≈ 7 days ago`,
measures the actual 7-day post-impl impact (weighted score: 40% calls +
35% conversions + 25% cost efficiency), and transitions the row to
`feedback_status='implemented'` with `impact_score` and `success` set.
Without measurement, the rest of the feedback loop (extract learnings,
retrain) has nothing to learn from.

- **Inputs:** `recommendation_feedback` (status='measuring',
  implementation_date 7 days ago), `campaign_performance` (before/after)
- **Outputs:** Updates `recommendation_feedback.measurement_date`,
  `impact_score`, `success`, `feedback_status='implemented'`
- **Consumed by:** Future "AI recommendations + feedback capture"
  feature (see design note at top of doc). Powers trust-signal
  dashboards ("73% of Clarion's recs you implemented improved ROAS")
  + per-account context injection into future rec prompts. **Note:**
  the original downstream consumers (`extract_change_learnings` #9,
  `learn_from_feedback` #6, `retrain_with_feedback` #8) are being
  DELETED — this task is being repurposed from "Stage 1 of ML loop"
  to "measurement layer for feedback-capture UI."
- **Failure impact:** Once the rec UI ships, no after-the-fact
  evidence that a rec actually worked → no trust signal, no
  prompt-tuning data.
- **Verdict:** **FINISH** (kept for feedback-capture feature)
- **Evidence:** `SELECT COUNT(*), MAX(measurement_date) FROM
  recommendation_feedback WHERE measurement_date > now() - 7d` →
  `(0, NULL)`. 17 rows are stuck at `feedback_status='measuring'`
  from 2026-01-22 — they never advanced. Total table:
  `(2286, 2026-03-04 17:41:12)` — **`recommendation_feedback` has
  not received a single new row in 69 days.** Task isn't broken; it
  just has nothing to measure because the rec-decision UI doesn't
  exist yet.
- **Code flags:** None in the task itself.
- **Recommendation:** Keep. Lights up when the rec UI ships and
  starts populating `recommendation_feedback` with
  `status='measuring'` rows.

#### `measure-manual-actions`
- **Module/function:** `app/workers/manual_action_tasks.py:measure_pending_manual_actions`
- **Schedule:** Daily 4 AM UTC

**What this is and why it exists.** Same pattern as #3 but for
manually-applied Google Ads changes (e.g. "I paused this keyword"). Reps
log manual changes via the UI; this task measures their impact 7 days
later and marks them `feedback_status='completed'`. Enables learning
about which manual tactics work — without it, reps repeat failed actions
without knowing.

- **Inputs:** `manual_actions` (status='measuring', impl_date 7d ago),
  `CampaignPerformance` / `AdGroupPerformance`
- **Outputs:** Updates `manual_actions.measurement_date`, `impact_score`,
  `success`, `outcome_notes`, `feedback_status='completed'`
- **Consumed by:** Same as #3 — future feedback-capture feature
  (trust signals + prompt context). Original downstream `#9
  extract_change_learnings` is being DELETED.
- **Failure impact:** Once manual-action logging exists, no
  measurement layer to feed the trust signal.
- **Verdict:** **FINISH**
- **Evidence:** `SELECT COUNT(*), MAX(measurement_date) FROM
  manual_actions WHERE measurement_date > now() - 7d` → `(0, NULL)`.
  Likely either no manual actions are being logged, or none reach
  `feedback_status='measuring'`.
- **Code flags:** Uses `conversions` as a proxy for `calls` (lines
  183, 216) — may misrepresent phone-call volume.
- **Recommendation:** Keep. When the manual-action logging UI is
  surfaced (part of the feedback-capture epic), this task starts
  measuring outcomes.

#### `retrain-ml-models`
- **Module/function:** `app/workers/ml_training_tasks.py:retrain_ml_models`
- **Schedule:** Weekly Sun 2 AM UTC

**What this is and why it exists.** Weekly retraining of the call
prediction model (120d window) and lead prediction model (180d window).
ML models decay: ad-platform patterns shift, competitors change tactics,
feature distributions drift. Weekly retrain keeps the models aligned to
current reality. Without this, 3-month-old models make increasingly
poor predictions and recommendation quality plummets.

- **Inputs:** `CallPredictionFeatureEngineer(db).create_training_dataset()`
  queries `keyword_performance ⨝ call_level_data`;
  `LeadPredictionFeatureEngineer(db).create_training_dataset()` queries
  `keyword_performance ⨝ crm_enhancement`. **Note:** the audit's
  earlier theory that this shares the `MarketingFeatureEngineer(db=)`
  bug with #11 is wrong — these are different feature engineer classes
  that already pass `db` correctly.
- **Outputs (intended):** Model `.pkl` files under
  `./models/call_prediction/` and `./models/lead_prediction/`, plus a
  row in `ml_model_versions` per registry pattern.
- **Outputs (actual):** Neither. Directories exist but are empty;
  registry has zero rows for both model types.
- **Consumed by:** `/call-analysis/recommendations`,
  `/call-analysis/analyze`, `/call-analysis/compare`,
  `/call-analysis/chat` (`app/routes/call_analysis_api.py:276`+) —
  loads the model via `get_ml_model()` and wraps in
  `CallOptimizationEngine` for analyst-facing recommendations.
- **Failure impact:** The call/lead prediction endpoints fall back to
  rule-of-thumb logic (or fail outright) because there's no trained
  model on disk to load.
- **Verdict:** **FINISH**
- **Evidence:**
  - `SELECT COUNT(*) FROM ml_model_versions WHERE model_type IN
    ('call_prediction','lead_prediction')` → `0`.
  - Verified inside `clearpath-backend`: `/app/models/call_prediction/`
    and `/app/models/lead_prediction/` exist but contain zero files.
    Task hits the `if not call_df.empty:` else branch at
    `ml_training_tasks.py:66-67` (and `98-99` for leads) every run.
- **Code flags:** Two distinct issues.
  1. **Empty training DataFrame.** `create_training_dataset` returns
     an empty result, so the `if call_df.empty:` branch fires and the
     task logs `{"status":"skipped","reason":"no_data"}` without
     raising. Possible upstream causes: `call_level_data` not being
     populated, `keyword_performance` lookback misalignment, or a
     `min_impressions=5` filter too strict for current volume.
  2. **Missing model registry wiring.** Even if training DID succeed,
     `retrain_ml_models` at lines 58 and 89 only calls
     `call_model.save()` / `lead_model.save()` which writes pkl files
     via `joblib.dump`. It **never calls
     `UnifiedModelVersionManager.register_version()`** the way
     `meta_ml_tasks._train_*_model` does (see e.g.
     `meta_ml_tasks.py:305-318`). So `ml_model_versions` stays empty
     even on a successful train.
- **Recommendation:** See **"Model training fix plan"** section at
  the top of this doc for the diagnosis sequence. TL;DR:
  (1) manually invoke with DEBUG logging; probe `call_level_data`
  recency to find the empty-data cause; (2) once training produces a
  non-empty DataFrame, mirror the `meta_ml_tasks` pattern to register
  each trained model in `ml_model_versions`.

#### `learn-from-feedback`
- **Module/function:** `app/workers/ml_training_tasks.py:learn_from_feedback`
- **Schedule:** Daily 5 AM UTC

**What this is and why it exists.** Stage 2 of the feedback loop —
*intended* to analyze measured recommendations and feed the patterns
back into model retraining hyperparameters. Right now it reads measured
feedback, groups by type, logs the pattern, and **then does nothing**.

- **Inputs:** `recommendation_feedback` (status='measured', last 30d)
- **Outputs:** Logged pattern analysis only — no DB writes
- **Consumed by:** `retrain-with-feedback` (#8) was supposed to read the
  resulting weights, but those weights are never persisted
- **Failure impact:** The "L" in the ML feedback loop is missing —
  measured outcomes are calculated, logged, then discarded.
- **Verdict:** **DELETE**
- **Evidence:** Code line 160 explicitly says
  `# TODO: Implement feedback incorporation into model training`.
  Task runs, returns `{"status": "success", "feedback_analyzed": N}`,
  doesn't write any "learnings" or "weights" table.
- **Code flags:** Permanent TODO. Pattern analysis is in-memory only.
- **Recommendation:** **DELETE.** See "Design note: AI recommendations
  + feedback capture" at the top of this doc. At our data volume,
  retraining models from feedback doesn't work — the captured
  feedback's value is in trust signals + prompt iteration +
  in-context personalization, not online retraining. Pull the
  `learn-from-feedback` beat_schedule entry and remove
  `learn_from_feedback` from `ml_training_tasks.py`.

#### `link-recommendations-to-changes`
- **Module/function:** `app/workers/ml_training_tasks.py:link_recs_to_changes`
  → `app/workers/recommendation_linkage_tasks.py:link_recommendations_to_changes`
- **Schedule:** Daily 3:15 AM UTC

**What this is and why it exists.** Bridges "recommendation we gave the
user" ↔ "actual Google Ads change". When the user implements a
recommendation, an external `google_ads_change_events` row appears
(synced by the CPTS Backend codebase). This task matches the two on
campaign + timing + resource_type and writes
`google_ads_change_events.recommendation_feedback_id`. Without linkage,
we don't know which Google Ads changes resulted from our recommendations
vs. other reps or external APIs — measurement (#3) and learning
extraction (#9) both depend on this attribution.

- **Inputs:** `recommendation_feedback` (status='implemented', last 7d),
  `google_ads_change_events` (last 7d)
- **Outputs:** `google_ads_change_events.recommendation_feedback_id`,
  `match_confidence`, `match_method`, `potential_match_ids`
- **Consumed by:** **Future feedback-capture feature.** Attribution
  is what lets the trust-signal dashboard say "73% of Clarion's
  recs *that you actually applied* improved ROAS" instead of
  conflating Clarion recs with manual rep changes. Original
  downstream `#9 extract_change_learnings` is being DELETED.
- **Failure impact:** Without attribution, we can't separate
  Clarion-driven outcomes from rep-driven ones in the trust signal.
- **Verdict:** **FINISH**
- **Evidence:** `SELECT COUNT(*) FROM google_ads_change_events WHERE
  recommendation_feedback_id IS NOT NULL` → `0`. No event has ever
  been linked.
- **Code flags:** Auto-link only fires if exactly one match exists
  AND confidence ≥ 80% (lines 256–279). Ambiguous matches go to
  `potential_match_ids` on the *change* row, but the *recommendation*
  has no "awaiting linkage" status — so ambiguous recs become
  invisible.
- **Recommendation:** Keep. When the rec UI ships and
  `recommendation_feedback` starts getting rows, tune the auto-link
  threshold down (try 65-70%) and add logging for rejected matches
  so we can see whether the threshold or the match logic is the
  bottleneck.

#### `retrain-with-feedback`
- **Module/function:** `app/workers/ml_training_tasks.py:retrain_with_feedback`
- **Schedule:** Weekly Sun 5 AM UTC

**What this is and why it exists.** Stage 3 of the feedback loop —
retrains the same models as #5 but with sample weighting from
`ml_change_learnings` so that patterns proven successful in
recommendations get extra emphasis. Saved with
`is_feedback_trained=true`. This is the "continuous improvement" step.

- **Inputs:** `ml_change_learnings` (success patterns by type and tier),
  same training data as #5
- **Outputs:** Model `.pkl` + `ml_model_versions` row with
  `feedback_source` populated and `is_feedback_trained=true`
- **Consumed by:** Real-time recommendation engine (when
  `is_feedback_trained` versions are active)
- **Failure impact:** Models never incorporate feedback; recommendations
  never improve from measured outcomes.
- **Verdict:** **DELETE**
- **Evidence:** `SELECT COUNT(*), MAX(updated_at) FROM ml_model_versions
  WHERE is_feedback_trained=true` → `(0, NULL)`. No feedback-trained
  version has ever been saved.
- **Code flags:** Same shape of failure as #5 — empty data
  short-circuit silently succeeds.
- **Recommendation:** **DELETE.** See "Design note" — without a
  feedback retraining signal that fits our data volume, this is just
  a duplicate of #5. Pull the `retrain-with-feedback` beat_schedule
  entry and remove `retrain_with_feedback` from `ml_training_tasks.py`.

#### `extract-change-learnings`
- **Module/function:** `app/workers/change_learning_tasks.py:extract_change_learnings`
- **Schedule:** Daily 4 AM UTC

**What this is and why it exists.** Three-tier (global/industry/account)
aggregation of *positive* `google_ads_change_events` (impact_measured=
true, impact_score > 0). Upserts patterns into `ml_change_learnings`
with confidence scoring (20 + 8 × successful_count, capped at 85).
**This is what populates `ml_change_learnings` for `proven_patterns.py`
to read at every analyst Google Ads insight call** — the in-context
"AI learns from your feedback" path described in the Design note.

- **Inputs:** `google_ads_change_events` WHERE
  `recommendation_feedback_id IS NOT NULL AND impact_measured=true AND
  impact_score > 0`; `organizations` (industry field)
- **Outputs:** `ml_change_learnings` rows grouped by (pattern, tier)
- **Consumed by:** **`app/llm/proven_patterns.py:fetch_proven_patterns()`**
  — called from `app/llm/google_insights.py`, `app/llm/meta_insights.py`,
  and `app/routes/call_analysis_api.py` to inject account/industry/global-
  tier patterns into the Claude system prompt. The original downstream
  consumers (`retrain-with-feedback` #8, `analyze-recommendation-success`
  #10) are being DELETED — this task is repurposed from "Stage 2 of ML
  retraining loop" to "pattern aggregator for runtime prompt injection."
- **Failure impact:** Once the rec UI ships and starts producing
  measured outcomes, no aggregation step to roll them into reusable
  patterns → Claude prompts can't reference proven historical patterns
  for Google Ads.
- **Verdict:** **FINISH**
- **Evidence:** `SELECT COUNT(*) FROM google_ads_change_events WHERE
  impact_measured=true AND impact_score > 0` → `0`. Source query is
  empty because the rec-feedback flow isn't producing measured rows
  yet (waiting on the rec-capture UI + #3/#7 to come online).
- **Code flags:** None — code is correct, starved of input.
- **Recommendation:** Keep. Lights up once #3 + #7 produce measured
  + linked change events. Output table is already a real runtime
  consumer via `proven_patterns.py`.

#### `analyze-recommendation-success`
- **Module/function:** `app/workers/change_learning_tasks.py:analyze_recommendation_success_rate`
- **Schedule:** Daily 4:30 AM UTC

**What this is and why it exists.** Reporting task — groups
`ml_change_learnings` by tier × recommendation_type, computes avg
success_rate and avg impact, returns a summary dict. Insights are
"bid_adjustment recommendations are 85% successful globally but 60% in
healthcare". Used for dashboard reporting and ad-hoc analysis.

- **Inputs:** `ml_change_learnings` WHERE confidence ≥ 50
- **Outputs:** Logged success-rates dict; no DB writes
- **Consumed by:** Dashboards, ad-hoc reporting
- **Failure impact:** No insight into which recommendation types work
  by tier.
- **Verdict:** **DELETE**
- **Evidence:** `SELECT COUNT(*) FROM ml_change_learnings WHERE
  confidence >= 50` → `0`. Cascade kill with #9 — without input
  data, no observability to report on.
- **Code flags:** None — handles empty input correctly.
- **Recommendation:** **DELETE.** Cascade with #9. Pull
  `analyze-recommendation-success` from beat_schedule and remove from
  `change_learning_tasks.py`.

---

## 2. Search term optimizer + learning

#### `optimize-search-terms-weekly`
- **Module/function:** `app/workers/search_term_tasks.py:optimize_search_terms_weekly`
- **Schedule:** Sat 2:30 AM UTC

**What this is and why it exists.** Drives the **Search Terms
Recommendations panel** on the Google Ads dashboard
(`/google-ads-dashboard/search-term-recommendations`). Every Saturday,
runs `SearchTermKeywordOptimizer` over the last 30 days of search-term
performance per campaign, scores each search term (opportunity_score
0–100), and stores top-20 keyword recommendations + top-20 negative
keyword recommendations per campaign. Goal: surface high-intent search
terms users haven't yet bid on as keywords. Without it, the dashboard
panel never updates and users miss discoverable keywords every week.

- **Inputs:** `search_term_performance` (30d), `campaign_performance`
- **Outputs:** `search_term_keyword_recommendations` (opportunity_score,
  confidence, estimated_monthly_impact, status='pending');
  `search_term_negative_recommendations`
- **Consumed by:** Future search-term recommendations panel on the
  Google Ads dashboard (backend route exists at
  `app/routes/google_ads_dashboard_api.py`; frontend page not yet
  surfaced).
- **Failure impact:** Once the panel ships, no data to surface
  because the optimizer never produces rows.
- **Verdict:** **FIX → FINISH** (one-line fix, then data accumulates
  for the future UI)
- **Evidence:**
  - `SELECT COUNT(*), MAX(created_at) FROM
    search_term_keyword_recommendations` → `(1, 2025-12-22)`. One row;
    the December test fixture.
  - `SELECT COUNT(*) FROM search_term_negative_recommendations` → `0`.
  - Worker log 2026-05-09 02:30 (last scheduled run) shows the error
    on every single campaign:
    `MarketingFeatureEngineer.__init__() missing 1 required positional
    argument: 'db'`.
- **Code flags:** `SearchTermKeywordOptimizer.__init__` at
  `app/ml/search_term_optimizer.py:56` calls
  `MarketingFeatureEngineer()` with no args, but the engineer's
  `__init__` at `app/ml/feature_engineering.py:27` requires
  `db: Session`. Exception swallowed at `search_term_tasks.py:236` so
  the task summary reports `processed_campaigns=0` without raising.
  **The single highest-leverage 10-minute fix in this entire audit.**
  Verified by grep: this is the ONLY broken call site of
  `MarketingFeatureEngineer` in the codebase — `#5 retrain-ml-models`
  uses different feature-engineer classes and has separate problems
  (see "Model training fix plan" at the top).
- **Recommendation:** Change line 56 to
  `self.feature_engineer = MarketingFeatureEngineer(db)`. Also
  tighten the swallowed exception at `search_term_tasks.py:236` to
  `logger.exception(...)` so future per-campaign failures surface
  loudly. After fix, manually invoke for one campaign to confirm
  `search_term_keyword_recommendations` gets new rows; then watch
  next Saturday 2:30 AM UTC for the full run.

#### `analyze-search-term-trends`
- **Module/function:** `app/workers/search_term_tasks.py:analyze_search_term_trends`
- **Schedule:** Mon 3 AM UTC

**What this is and why it exists.** One week after Saturday's
optimizer, analyzes measured recommendations to validate confidence
calibration: did high-confidence recs actually perform well? Were any
low-confidence recs surprisingly good? Adjusts future scoring multipliers
(via `search_term_learnings`) based on the patterns it finds.

- **Inputs:** `search_term_keyword_recommendations` WHERE
  `status='measured' AND actual_impact IS NOT NULL`
- **Outputs:** Logged pattern analysis used by #14 to seed
  `search_term_learnings`
- **Consumed by:** #14, #15
- **Failure impact:** Confidence calibration never improves.
- **Verdict:** **DELETE**
- **Evidence:** Depends on #11's output → empty. Returns
  `{"status":"no_data","total_analyzed":0}`.
- **Recommendation:** **DELETE.** Part of the per-tier ML confidence
  tuning loop. At our account-level rec volume, tier-aware learning
  can't extract meaningful signal — vanilla scoring (from #11) without
  these adjustments will be ~90% as good. Pull
  `analyze-search-term-trends` from beat_schedule and remove
  `analyze_search_term_trends` from `search_term_tasks.py`.

#### `measure-search-term-recommendations`
- **Module/function:** `app/workers/search_term_tasks.py:measure_search_term_recommendations`
- **Schedule:** Daily 6 AM UTC

**What this is and why it exists.** Marks recs in `status='implemented'`
that were implemented ≥7 days ago as `status='measured'`. Sets
placeholder `actual_impact = 0.9 × estimated_monthly_impact` (90% for
keyword recs, 85% for negatives). Phase 4 will replace placeholders
with real Google Ads measurement.

- **Inputs:** `search_term_keyword_recommendations` and
  `search_term_negative_recommendations` (status='implemented',
  implemented_date ≤ 7d ago)
- **Outputs:** Updates the same rows: `actual_impact`,
  `measured_date`, `status='measured'`
- **Consumed by:** #14
- **Failure impact:** No measured data → #14 has no input.
- **Verdict:** **FINISH** (kept)
- **Evidence:** Local log 2026-05-12 14:17: "0 keyword + 0 negative
  measured". No measurable recs because #11 was broken.
- **Code flags:** Hardcoded 90%/85% multipliers (Phase 4 placeholders;
  comment marks them as such).
- **Recommendation:** Keep. Lightweight downstream of #11 — marks
  "rec was acted on" for the search-term recommendations UI. After
  #11 is fixed and recs flow, replace the 90%/85% placeholders with
  real Google Ads measurement.

#### `extract-search-term-learnings`
- **Module/function:** `app/workers/search_term_learning_tasks.py:extract_search_term_learnings`
- **Schedule:** Daily 6:30 AM UTC

**What this is and why it exists.** Three-tier extraction (global /
industry where n ≥ 3 / account where n ≥ 2) from measured search-term
recs over the last 30 days. Upserts patterns into `search_term_learnings`
with success_rate, avg_accuracy, confidence, measured_count. The tier
system biases learnings toward organization-specific data (50% account,
30% industry, 20% global). `get_scoring_adjustments()` (used during
optimization) reads these to adjust future recommendation scores.

- **Inputs:** `search_term_keyword_recommendations` WHERE
  `measured_date >= 30d ago`
- **Outputs:** `search_term_learnings` rows by (pattern, tier, org,
  industry)
- **Consumed by:** **`app/llm/proven_patterns.py:fetch_proven_patterns()`**
  — called from `google_insights.py`, `meta_insights.py`, and
  `call_analysis_api.py` to inject search-term patterns into the
  Claude prompt at runtime. `search_term_learnings` currently has 140
  patterns from a one-time `optimize_search_terms_historical` run; this
  task is what keeps them fresh once new measured recs flow.
- **Failure impact:** Existing patterns will get stale; analyst
  prompts keep referencing December 2025 data forever. No new
  account/industry-tier patterns ever get added.
- **Verdict:** **FINISH**
- **Evidence:** Depends on #13's output → currently empty (since #11
  produces no recs). Returns 0 measured.
- **Recommendation:** Keep. Lights up once #11's `db=` bug is fixed
  and rec measurement starts producing rows via #13. Output table is
  already a real runtime consumer via `proven_patterns.py`. **Not**
  to be confused with #12 / #15 (the per-tier confidence-tuning
  reporting), which are correctly deleted.

#### `analyze-search-term-success`
- **Module/function:** `app/workers/search_term_learning_tasks.py:analyze_search_term_success_rate`
- **Schedule:** Daily 7 AM UTC

**What this is and why it exists.** Reporting task — aggregates
`search_term_learnings` (confidence ≥ 50) by tier × recommendation_type
and logs the result. Ops monitor whether the learning pipeline is
producing patterns; users don't see it directly.

- **Inputs:** `search_term_learnings` (confidence ≥ 50)
- **Outputs:** Logged dict
- **Consumed by:** Ops/monitoring
- **Failure impact:** No observability on learning pipeline health.
- **Verdict:** **DELETE**
- **Evidence:** 140 patterns exist, all `tier='global'`, all from
  2025-12-22 (a one-time `optimize_search_terms_historical` run, NOT
  the weekly schedule). Task aggregates these correctly and logs e.g.
  `avg_success_rate: 67.03, pattern_count: 37`.
- **Code flags:** None — task is healthy; it's the underlying tier
  learning loop we're killing.
- **Recommendation:** **DELETE.** Observability on a tier-tuning
  loop we're not running. Pull `analyze-search-term-success` from
  beat_schedule and remove from `search_term_learning_tasks.py`.

---

## 3. Fireflies + visual grading + copy learning + BEN + activity

#### `sync-fireflies-daily`
- **Module/function:** `app/workers/fireflies_tasks.py:sync_fireflies_for_all_users`
- **Schedule:** Daily 6 PM UTC

**What this is and why it exists.** Fireflies is a third-party meeting
transcript/AI-notes service. This task fetches transcripts and action
items for each active user with a Fireflies connection and creates
`tasks` rows (`source='fireflies'`) so action items surface in the
user's task dashboard. Without it, users have to manually port action
items from Fireflies into ClearPath.

- **Inputs:** Fireflies API (via `fireflies_service`); active `User`
  rows with Fireflies tokens
- **Outputs:** `tasks` rows with `source='fireflies'` and
  `source_id`
- **Consumed by:** User task dashboard
- **Failure impact:** Meeting action items don't reach the task list;
  users must re-enter manually.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM tasks WHERE
  source='fireflies'` → `(10352, 2026-05-12 04:39:55)`. 10,352
  fireflies-sourced tasks; latest today 04:39 (yesterday's 18:00 run
  followed by overnight task processing).
- **Code flags:** None
- **Recommendation:** No action.

#### `daily-visual-analysis-and-grading`
- **Module/function:** `app/workers/visual_grading_tasks.py:daily_visual_analysis_and_grading`
- **Schedule:** Daily 1 AM UTC

**What this is and why it exists.** Heart of the visual ad performance
system. Three sub-tasks in sequence: (1) analyze new ad images from S3
via Claude Vision (extract features: faces, mood, text overlay,
composition, color); (2) grade every active ad by combining visual
quality with Meta performance (CTR, CPL) into an A–F grade;
(3) update `ml_visual_patterns` weights — which visual features
correlate with better performance per account. Drives the creative
optimization dashboard and pattern recommendations.

- **Inputs:** S3 (`S3_META_ADS_BUCKET`), `meta_ads_ads`,
  `meta_ads_insights_daily`, `ml_image_features`, `meta_ads_creatives`
- **Outputs:** `ml_image_features`, `ad_grades`, `ml_visual_patterns`
- **Consumed by:** Ad creative dashboard; pattern recommendations;
  visual insights API
- **Failure impact:** Ad grades become stale; users lose data-driven
  feedback on creative quality.
- **Verdict:** **FINISH (cost flag)**
- **Evidence:**
  - `ad_grades`: `(71423, 2026-05-12 01:00:36)` — 71k grades, latest
    today 1 AM.
  - `ml_image_features`: `(1438, 2026-05-12 01:00:24)` — refreshed today.
  - `ml_visual_patterns`: `(416, 2026-05-12 01:00:36)` — pattern weights
    updated today.
- **Code flags:** Uses `asyncio.run()` inside a `shared_task` — fine
  with prefork pool; would break with gevent.
- **Recommendation:** Keep producing data while you build the ad
  creative grading dashboard. **Cost flag**: Claude Vision spend is
  real (every new Meta ad image analyzed daily across 40 orgs). If
  the dashboard is more than ~3 months out, consider pausing the
  task (or scaling to weekly) and re-enabling closer to the UI ship
  date. All three target tables exist and are being written daily.

#### `collect-copy-performance-daily`
- **Module/function:** `app/workers/copy_learning_tasks.py:collect_copy_performance`
- **Schedule:** Daily 7:30 AM UTC (kwargs `days=7`)
- **What it does:** Joins `copy_generation_log` ↔
  `meta_ads_insights_daily` by ad_id to update CTR/CPL/performance_score
  for deployed copy variants. Closes the daily phase of the copy
  feedback loop: which copy patterns (urgency, hope, trust, emotion)
  drive actual results.

- **Inputs:** `copy_generation_log` (deployed copy entries),
  `meta_ads_insights_daily` (performance), `meta_ads_ads` (ad_id join)
- **Outputs:** Updates `copy_generation_log.performance_score`, ctr,
  cpl, `feedback_status='collected'`
- **Consumed by:** Weekly retrain (#19); copy optimization service
- **Failure impact:** Copy feedback loop never closes; pattern weights
  stay flat.
- **Verdict:** **DEFER** (deactivate but keep code)
- **Evidence:** `SELECT COUNT(*), MAX(updated_at) FROM
  copy_generation_log` → `(0, NULL)`. Table exists and schema is
  intact, but it's empty — AI ad copy generation feature is dormant.
- **Code flags:** Service swallows all exceptions and returns
  `{"status":"error"}` — masks failures upstream.
- **Recommendation:** **DEFER.** Pull the
  `collect-copy-performance-daily` beat_schedule entry to stop
  firing. Keep `copy_learning_tasks.py` + `copy_feedback_loop_service`
  in place so the feedback loop is intact when/if the
  copy-generation UI ships. Re-add the beat_schedule entry then.

#### `retrain-copy-weights-weekly`
- **Module/function:** `app/workers/copy_learning_tasks.py:retrain_copy_weights`
- **Schedule:** Weekly Sun 6 AM UTC
- **What it does:** Re-weights copy pattern categories based on the
  prior 7 days of collected performance data. Writes per-account
  pattern weights to `copy_pattern_weights`.

- **Inputs:** `copy_generation_log` (status='collected')
- **Outputs:** `copy_pattern_weights` (per-org pattern efficacy)
- **Consumed by:** Copy generation service (selects patterns biased
  toward what works in each account)
- **Failure impact:** Copy recommendations don't adapt to account-specific
  audiences.
- **Verdict:** **DEFER** (deactivate but keep code)
- **Evidence:** `SELECT COUNT(*), MAX(updated_at) FROM
  copy_pattern_weights` → `(0, NULL)`. Both `copy_generation_log`
  and `copy_pattern_weights` are present in the schema (verified
  `information_schema.tables`) but empty.
- **Code flags:** Same exception-swallowing service as #18.
- **Recommendation:** **DEFER.** Pull the `retrain-copy-weights-weekly`
  beat_schedule entry; keep `retrain_copy_weights` function +
  `copy_feedback_loop_service.run_weekly_training()`. Restore the
  beat entry when copy generation feature ships and #18 starts
  producing data. **Note:** Previous audit pass incorrectly claimed
  `ml_copy_pattern_weights` is missing — the table is actually
  `copy_pattern_weights` and it IS present (just empty).

#### `ben-auto-reverify-census`
- **Module/function:** `app/workers/ben_eligibility_tasks.py:auto_reverify_census`
- **Schedule:** Daily 8 AM UTC (kwargs `max_age_hours=24`)

**What this is and why it exists.** BEN = Behavioral Health Eligibility
Network. ClearPath's insurance verification system. Daily, this task
re-checks insurance eligibility for any patient whose last eligibility
check is over 24h old, via the Stedi API. Coverage changes trigger
alerts (lapsed coverage means a patient may not be billable;
re-activation means re-engagement opportunity). Critical for behavioral
health facilities to keep billing in sync with reality.

- **Inputs:** `ben_patients`, `ben_insurance_policies` (primary),
  `ben_eligibility_checks` (to find stale checks), Stedi API
- **Outputs:** New `ben_eligibility_checks` rows;
  `ben_check_history` (audit trail with `action='auto_reverified'`);
  coverage-lapse alerts
- **Consumed by:** Admin alerts; patient dashboard; billing pipeline
- **Failure impact:** Coverage lapses go undetected; bills go to lapsed
  policies; care/finance disconnect.
- **Verdict:** SUSPECT
- **Evidence:**
  - `SELECT COUNT(*), MAX(created_at) FROM ben_eligibility_checks` →
    `(396, 2026-05-12 15:42:26)`. Eligibility checks ARE being created
    and recent.
  - `SELECT COUNT(*) FROM ben_check_history WHERE
    action='auto_reverified'` → `0`. **The 8 AM auto-reverify task
    has never written a `auto_reverified` row to the history.**
  - Manual/initial checks are logging fine, but the auto-reverify path
    specifically isn't.
- **Code flags:** Task decorator lacks `bind=True, max_retries=3` — if
  the function raises an exception, no retry happens.
- **Recommendation:** Two diagnostics:
  - `SELECT COUNT(*) FROM ben_patients WHERE id NOT IN (SELECT DISTINCT
    patient_id FROM ben_eligibility_checks WHERE created_at > now() -
    24h)` — confirms whether eligible patients exist.
  - Check Celery worker logs for 08:00 UTC executions of
    `auto_reverify_census`.

#### `ben-check-expiring-coverage`
- **Module/function:** `app/workers/ben_eligibility_tasks.py:check_expiring_coverage`
- **Schedule:** Weekly Mon 9 AM UTC (kwargs `days_ahead=30`)

**What this is and why it exists.** Proactive scan for patients whose
insurance coverage ends within the next 30 days. Builds an alert list
(patient name, payer, member ID, days until expiration) so admins can
contact patients before coverage lapses mid-treatment. Returns the list
to the caller; downstream code is responsible for emailing it.

- **Inputs:** `ben_eligibility_checks` with `plan_end_date` set and
  `is_active=True`
- **Outputs:** Returns list of alerts (no DB write)
- **Consumed by:** Caller — admin alert system / patient outreach
- **Failure impact:** Coverage gaps mid-treatment; billing/compliance
  issues.
- **Verdict:** WORKING
- **Evidence:** Code path verified; 396 eligibility checks exist and
  task runs every Monday. Logic is straightforward (filter +
  serialize).
- **Code flags:** Task returns alerts but does NOT email — confirm
  downstream caller actually sends them.
- **Recommendation:** Verify the alert-emailing path. Otherwise the
  task is invisible work.

#### `activity-batch-insert`
- **Module/function:** `app/workers/activity_tasks.py:batch_insert_activities`
- **Schedule:** ~30s (jittered)

**What this is and why it exists.** Backbone of the user audit-log
system. Rather than block request handling with synchronous activity
writes, middleware queues activity records to Redis. This task pops up
to 100 records every ~30s and bulk-inserts them into `user_activities`.
Keeps requests fast while maintaining a complete audit trail for
security investigations + compliance.

- **Inputs:** Redis queue `activity_queue`
- **Outputs:** `user_activities` rows (bulk insert via
  `ActivityService.batch_log_activities()`)
- **Consumed by:** Security investigations; audit reports; compliance
- **Failure impact:** Audit-trail gaps; security event detection breaks.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*), MAX(created_at), MIN(created_at) FROM
  user_activities` → `(15002477, 2026-05-12 16:59:28, 2026-01-15
  21:22:42)`. 15M+ rows, latest entry < 1h ago. Local logs show
  successful 30s cadence.
- **Code flags:** Silent skip when Redis unavailable
  (`status='skipped', reason='redis_unavailable'`) — activities enqueued
  by middleware could be silently lost during Redis outages.
- **Recommendation:** Add a CloudWatch alarm on the skip count.

#### `activity-daily-report`
- **Module/function:** `app/workers/activity_tasks.py:generate_daily_report`
- **Schedule:** Daily 1 AM UTC

**What this is and why it exists.** Nightly summary of the previous
day's activity: total_requests, unique_users, security_events,
high_severity_events. Currently the report is generated and logged but
**not persisted or emailed** — admins would need to grep logs to read
it.

- **Inputs:** `user_activities`, `security_events` (yesterday's rows)
- **Outputs:** Dict returned to caller; logged
- **Consumed by:** Nobody automated — log-only
- **Failure impact:** None today.
- **Verdict:** **DELETE**
- **Evidence:** Code runs 4 COUNTs against `user_activities`
  (15M rows) + `security_events` every night, builds a dict, logs it,
  returns it to a result backend that expires in an hour. Nobody
  reads the log; nobody consumes the return value.
- **Recommendation:** **DELETE.** Pull `activity-daily-report` from
  beat_schedule and remove `generate_daily_report` from
  `activity_tasks.py`. Half-built feature (email send was never
  wired). Recreate it cleanly when/if an "admin nightly summary"
  feature is actually wanted.

#### `activity-cleanup-old`
- **Module/function:** `app/workers/activity_tasks.py:cleanup_old_activities`
- **Schedule:** Sun 3 AM UTC (kwargs `retention_days=90`)

**What this is and why it exists.** Enforces 90-day retention on
`user_activities`. Deletes in 10k-row batches to avoid table locks.

- **Inputs:** `user_activities` (created_at < 90d ago)
- **Outputs:** Deleted rows
- **Consumed by:** Storage management
- **Failure impact:** Table grows unbounded; storage costs rise; rows
  outstay compliance retention windows.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*) FROM user_activities WHERE created_at
  < now() - 90d` → `394192`. Next Sun 3 AM run will delete these.
- **Code flags:** None.
- **Recommendation:** None.

#### `activity-cleanup-security-events`
- **Module/function:** `app/workers/activity_tasks.py:cleanup_old_security_events`
- **Schedule:** Monthly 1st 4 AM UTC (kwargs `retention_days=365`)

**What this is and why it exists.** Compliance retention for security
events is 365 days (longer than activity log's 90d). This task deletes
**resolved** events older than 365 days (only resolved — ongoing
investigations are preserved).

- **Inputs:** `security_events` (is_resolved=true, created_at < 365d)
- **Outputs:** Deleted rows
- **Consumed by:** Storage / compliance management
- **Failure impact:** Same as #24; longer retention window so slower
  growth.
- **Verdict:** WORKING
- **Evidence:** `security_events` total = 541 rows; cleanup is monthly
  and the table is small.
- **Code flags:** No batching — could lock the table at scale.
- **Recommendation:** Add batching parity with #24 before SecurityEvent
  grows large.

---

## 4. Mac mini + meta ML + call notes + meta leads/forms + CTM

#### `mac-mini-poll-messages`
- **Module/function:** `app/workers/mac_mini_polling_tasks.py:poll_incoming_messages`
- **Schedule:** ~30s

**What this is and why it exists.** Originally polled the Mac mini SMS
fleet for inbound messages. Architecture changed: each Mac mini agent
now PUSHES inbound messages and heartbeats to ClarionLabs via HTTP POST
to `/device/inbound-messages`. The task is now a no-op stub that just
returns `{"status":"handled_by_agent"}` to keep beat happy.

- **Inputs:** Reads `MAC_MINI_ENABLED` flag
- **Outputs:** None
- **Consumed by:** Nothing (compat stub)
- **Failure impact:** None — true no-op
- **Verdict:** WORKING (no-op by design)
- **Evidence:** Local logs show `{'status':'handled_by_agent', ...}`
  every cycle.
- **Recommendation:** Keep as-is for Beat compatibility.

#### `mac-mini-health-check`
- **Module/function:** `app/workers/mac_mini_polling_tasks.py:health_check_fleet`
- **Schedule:** ~60s

**What this is and why it exists.** Checks each Mac mini device's last
heartbeat against a 90s staleness threshold. Devices that haven't
pushed a heartbeat in 90s are marked unhealthy. Persists results to
`mac_mini_health_log` for operational dashboards. Runs every 60s for
fast detection of fleet failures.

- **Inputs:** `mac_mini_devices`, `mac_mini_health_log`,
  `MAC_MINI_ENABLED`
- **Outputs:** Updates `mac_mini_devices.is_healthy` and
  `last_health_check`; appends `mac_mini_health_log`
- **Consumed by:** Fleet monitoring dashboards
- **Failure impact:** Devices not marked offline; ops won't notice
  failures.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*), MAX(checked_at) FROM
  mac_mini_health_log` → `(391238, 2026-05-12 17:00:47)`. Health logs
  flowing in real-time.
- **Recommendation:** No action.

#### `mac-mini-cleanup-health-logs`
- **Module/function:** `app/workers/mac_mini_polling_tasks.py:cleanup_old_health_logs`
- **Schedule:** Daily 2 AM UTC (kwargs `days_to_keep=7`)

**What this is and why it exists.** Deletes `mac_mini_health_log` rows
older than 7 days to keep the table bounded. At ~6 heartbeats/min × N
devices, retention matters — 391k rows is what current settings
sustain.

- **Inputs:** `mac_mini_health_log` (timestamp < 7d ago)
- **Outputs:** Deleted rows
- **Consumed by:** DB maintenance
- **Failure impact:** Table grows unbounded.
- **Verdict:** WORKING
- **Evidence:** Total 391k rows is consistent with current cadence × 7d
  retention. Some older rows present but expected to roll off at next
  2 AM run.
- **Code flags:** None.
- **Recommendation:** Consider extending to 30d for postmortem
  forensics if storage is not a concern.

#### `mac-mini-catchup-welcome-messages`
- **Module/function:** `app/workers/mac_mini_polling_tasks.py:catchup_welcome_messages`
- **Schedule:** Every 15 min

**What this is and why it exists.** Safety net for SMS welcome
messages. Some leads arrive without a source-specific welcome hook
firing (e.g. Meta lead webhook fails, CTM delay). Every 15 min, this
task scans `power_dialer_leads` created in the last 48h with
`welcome_message_sent_at IS NULL` and queues `send_welcome_message`.
Idempotent — once a welcome is queued, `welcome_message_sent_at` is
set and the lead never gets requeued.

- **Inputs:** `power_dialer_leads` (created_at last 48h,
  welcome_message_sent_at IS NULL)
- **Outputs:** Enqueues `send_welcome_message`; updates
  `welcome_message_sent_at`
- **Consumed by:** Welcome SMS pipeline
- **Failure impact:** New leads miss personalized welcome on first
  contact.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*) FILTER (WHERE
  welcome_message_sent_at IS NOT NULL), COUNT(*) FROM
  power_dialer_leads` → `(20935, 20936)`. 99.99% coverage.
- **Recommendation:** No action.

#### `retrain-meta-ml-models-weekly`
- **Module/function:** `app/workers/meta_ml_tasks.py:retrain_all_meta_models`
- **Schedule:** Weekly Sun 1:30 AM UTC (kwargs `lookback_days=120`)

**What this is and why it exists.** Weekly retraining of the 5 Meta Ads
ML models: **lead** (lead-conversion likelihood), **creative** (CTR /
CPL by ad creative), **fatigue** (audience saturation), **demographic**
(segment clustering), **anomaly** (unusual-metric detection). Active
versions feed AI Analyst recommendations. Weekly cadence balances drift
prevention against compute cost.

- **Inputs:** `meta_ads_insights_daily` (120d history)
- **Outputs:** Model `.pkl` per model_type;
  `ml_model_versions` rows
- **Consumed by:** AI Analyst recommendation engine
- **Failure impact:** Meta-Ads-specific predictions degrade.
- **Verdict:** WORKING (partial — 4 of 5 models)
- **Evidence:** `SELECT model_type, COUNT(*), MAX(created_at) FROM
  ml_model_versions WHERE model_type IN
  ('lead','creative','fatigue','demographic','anomaly') GROUP BY
  model_type` → 4 rows present (lead 12, creative 9, demographic 11,
  anomaly 11, latest 2026-05-10 02:14). **Fatigue model has 0
  versions ever.**
- **Code flags (fatigue specifically):** Verified inside
  `clearpath-backend`: `/app/models/meta_fatigue_detection/`
  **doesn't even exist** as a directory. That means
  `_train_fatigue_model` is hitting the `if df.empty:` early-return at
  `meta_ml_tasks.py:274-280` every run — the training task never
  reaches the `detector.save()` step which would auto-create the dir.
  `MetaFatigueFeatureEngineer.create_training_dataset` (in
  `app/ml/meta_fatigue_detection.py`) is the place to look: fatigue
  labeling requires multi-day frequency/CTR trend data, which is a
  stricter filter than the other 4 models' input shape. Either the
  trend window is too long for current data, or a `min_impressions` /
  `min_lifetime` filter is too strict. The other Meta models train
  against the same `meta_ads_insights_daily` table but with looser
  filters, which is why 4 of 5 succeed.
- **Recommendation:** See **"Model training fix plan"** at the top of
  this doc. TL;DR: instrument `MetaFatigueFeatureEngineer.create_training_dataset`
  with row counts at each filter step; find the filter that's dropping
  everything. Likely fix is loosening the trend-window or
  min-impressions threshold.

#### `meta-daily-anomaly-check`
- **Module/function:** `app/workers/meta_ml_tasks.py:check_meta_anomalies_daily`
- **Schedule:** Daily 10 AM UTC

**What this is and why it exists.** Loads the trained anomaly model
and scans today's Meta Ads metrics across all accounts for unusual
patterns (DBSCAN + Isolation Forest combinations). Should produce user
alerts. Currently produces zero alerts because the alert-dispatch step
is unimplemented.

- **Inputs:** Latest anomaly model from `ml_model_versions`; today's
  `meta_ads_insights_daily`
- **Outputs:** **Intended:** notifications. **Actual:** log lines only.
- **Consumed by:** **Intended:** notification center. **Actual:**
  nothing.
- **Failure impact:** None today — task value evaporates when Celery
  task ends. **Going forward**: redundant with `#57
  detect-anomalies-hourly`, which writes `notifications` for Meta CPM,
  CTR, and frequency (among other metrics).
- **Verdict:** **DELETE**
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM notifications
  WHERE notification_type='anomaly_detected'` → `(0, NULL)`. Zero
  notifications ever. Line 586 `# TODO: Send alerts/notifications` was
  never implemented. Code returns the anomaly list as the task return
  value (line 588-594) and never writes to the DB.
- **Code flags:** Line 586 TODO. The detector loads a separate
  `MetaAnomalyDetector` model (DBSCAN/IsolationForest) which is
  trained by #30 (`retrain-meta-ml-models-weekly`); that training is
  still worth keeping for any future Meta-specific anomaly use case,
  but this daily task itself is unused dead code.
- **Recommendation:** Pull the beat_schedule entry
  `meta-daily-anomaly-check` and remove `check_meta_anomalies_daily`
  from `meta_ml_tasks.py`. Keep `_train_anomaly_model` and the
  `MetaAnomalyDetector` class — the model is still produced by #30 and
  could be revived for Meta-specific deep anomaly checks if `#57`
  proves insufficient. **Decision (from user, 2026-05-12):** "with
  #57 covering Meta metrics already, this is redundant."

#### `embed-new-call-notes-daily`
- **Module/function:** `app/workers/call_notes_embedding_tasks.py:embed_new_call_notes_daily`
- **Schedule:** Daily 7 AM UTC

**What this is and why it exists.** The AI Analyst uses semantic
search (RAG pattern) to find relevant past call notes when answering
questions about a lead. This task embeds call notes from the last 24h
via OpenAI `text-embedding-3-small` and stores the vector in
`crm_enhancement.call_note_embedding`. Without it, the analyst can't
retrieve historically-relevant call context.

- **Inputs:** `crm_enhancement` (call notes created in last 24h with
  null embedding)
- **Outputs:** `crm_enhancement.call_note_embedding`,
  `embedding_generated_at`, `embedding_model`
- **Consumed by:** AI Analyst semantic-search endpoint over call notes
- **Failure impact:** AI Analyst can't find relevant past calls; RAG
  responses degrade.
- **Verdict:** **BROKEN**
- **Evidence:** `SELECT COUNT(*), COUNT(*) FILTER (WHERE
  call_note_embedding IS NOT NULL), MAX(embedding_generated_at) FROM
  crm_enhancement` → `(478152, 0, NULL)`. **Half a million call notes,
  ZERO embedded.** Task has never written an embedding row.
- **Code flags:** `embedding_service.embed_batch()` failure is silent
  (line 220 checks `if embedding:` and skips on falsy). No transaction
  rollback on exception. Whole-task failure is logged but no metric.
- **Recommendation:** Manually invoke with a single-note probe.
  Likely causes: (a) `OPENAI_API_KEY` not set in prod ECS env, (b)
  `EmbeddingService` instantiation fails silently, (c) the task isn't
  in prod ECS worker's `INCLUDE_MODULES`. After the unblock, run the
  one-time bulk embedder (`embed_all_call_notes()` line 17–102) to
  backfill the 478k existing notes.

#### `meta-leads-sync`
- **Module/function:** `app/workers/meta_leads_sync_tasks.py:sync_meta_leads`
- **Schedule:** ~180s (kwargs `days_back=3`)

**What this is and why it exists.** Pulls new Meta Lead Ads form
submissions every 3 minutes. Replaced the original EC2 cron job when
production migrated to ECS. Includes gap-recovery (auto-expand lookback
to 90d if heartbeat stale > 3 days) and 429 exponential backoff. Critical
path — Meta is a primary lead source.

- **Inputs:** Meta Lead Ads API; Redis heartbeat `meta_sync:last_run_at`
- **Outputs:** `organization_meta_leads` rows in org-scoped DB;
  `notify_data_written()` cache invalidation
- **Consumed by:** Power dialer; CRM lead pipeline
- **Failure impact:** New Meta leads stop arriving; sales misses them.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*), MAX(created_time) FROM
  organization_meta_leads` → `(5319, 2026-05-12 17:00:46)`. Latest
  lead ingested within the last minute. Local logs show "synced=0,
  duplicates=634" steady state every 3 min.
- **Recommendation:** No action.

#### `meta-forms-discovery`
- **Module/function:** `app/workers/meta_forms_discovery_tasks.py:discover_meta_lead_forms`
- **Schedule:** Hourly :17

**What this is and why it exists.** Enumerates all Meta lead-gen forms
on connected Facebook pages and upserts them into `meta_lead_forms` so
the Settings UI form-picker can show them. Operators select which
forms to forward to CTM. Hourly cadence catches newly-created forms
within an hour.

- **Inputs:** Meta Graph API (org-stored OAuth tokens + system fallback)
- **Outputs:** `meta_lead_forms` rows (form_id, form_name, page_id,
  first_seen_at, last_seen_at)
- **Consumed by:** Settings UI form-picker
- **Failure impact:** Newly-created forms invisible in settings for up
  to an hour.
- **Verdict:** WORKING (prod) / dead (local — module missing from local
  image)
- **Evidence:** `SELECT COUNT(*), MAX(last_seen_at) FROM
  meta_lead_forms` → `(149, 2026-05-12 16:17:07)`. On the :17 tick.
- **Recommendation:** Rebuild local celery image to surface the task
  locally.

#### `ctm-form-reactors-sync`
- **Module/function:** `app/workers/ctm_form_reactors_sync_tasks.py:sync_ctm_form_reactors`
- **Schedule:** Daily 3:23 AM UTC

**What this is and why it exists.** CTM (CallTrackingMetrics) is a
call-tracking partner. CTM "FormReactors" are webhook endpoints where
ClearPath forwards Meta lead submissions. This task pulls the latest
FormReactor list from CTM and upserts into `ctm_form_reactors`. If a
reactor's webhook URL changes (e.g. key rotation), the new URL is
cascaded to all linked `meta_lead_forms` rows in a single transaction.

- **Inputs:** CTM API (`list_ctm_form_reactors()`)
- **Outputs:** Upserts `ctm_form_reactors`; cascades URL updates to
  `meta_lead_forms.ctm_receiver_url`
- **Consumed by:** Lead forwarding pipeline (uses the URL on the form
  row to POST submissions to CTM)
- **Failure impact:** Stale webhook URL → form posts fail silently;
  leads never reach CTM.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** `SELECT COUNT(*), MAX(last_synced_at) FROM
  ctm_form_reactors` → `(110, 2026-05-12 13:42:17)`. Note today's sync
  is at 13:42 not the scheduled 3:23 — possibly an out-of-band or
  admin-triggered run; verify next scheduled fire.
- **Recommendation:** Rebuild local image for parity.

---

## 5. Metrics publishers + Pulse + insight digest + learning quality + connection health

#### `publish-queue-depth`
- **Module/function:** `app/workers/queue_depth_tasks.py:publish_queue_depth`
- **Schedule:** ~60s

**What this is and why it exists.** Publishes Celery default-queue
depth from Redis to CloudWatch every minute. Drives the queue-depth
auto-scaling policy for `clearpath-celery` ECS service (Phase 1 scaling
plan). Without it, the celery service can't auto-scale on load.

- **Inputs:** `redis.llen("celery")`
- **Outputs:** CloudWatch metric `ClarionLabs/Celery/QueueDepth`;
  Redis heartbeat `worker_heartbeat:publish-queue-depth`
- **Consumed by:** `clearpath-queue-depth-alarm` → ECS auto-scaling
- **Failure impact:** No queue-based auto-scaling; workers can't react
  to backlog.
- **Verdict:** WORKING
- **Evidence:** Heartbeat key fresh (~1 min ago). Logs show
  `Published QueueDepth=0` continuously.
- **Recommendation:** No action.

#### `publish-db-pool-metrics`
- **Module/function:** `app/workers/db_pool_metrics_tasks.py:publish_db_pool_metrics`
- **Schedule:** ~60s

**What this is and why it exists.** Publishes SQLAlchemy pool
exhaustion % and checked-out count to CloudWatch. Also drains the
dialer analytics write-failure counter from Redis. Drives the
`clearpath-db-pool-exhaustion` alarm and backend step-scaling.

- **Inputs:** `engine.pool.checkedout()`, `pool.size()`, overflow
- **Outputs:** CloudWatch metrics
  `DBPoolExhaustionPct`/`DBPoolCheckedOut`/`DBPoolMaxTotal`
- **Consumed by:** CloudWatch alarms + ECS step-scaling
- **Failure impact:** DB pressure invisible; cannot react to connection
  exhaustion.
- **Verdict:** WORKING
- **Evidence:** Heartbeat present; code clean.
- **Recommendation:** No action.

#### `publish-http-metrics`
- **Module/function:** `app/workers/http_metrics_tasks.py:publish_http_metrics`
- **Schedule:** ~60s

**What this is and why it exists.** Celery worker can't read FastAPI's
Prometheus registry directly (process-local). So this task makes an
HTTP request to `http://127.0.0.1:8000/metrics`, parses the Prometheus
text format, computes p50/p95/p99 percentiles via linear interpolation,
and publishes to CloudWatch.

- **Inputs:** `GET /metrics` (Prometheus text format)
- **Outputs:** CloudWatch metrics
  `ResponseTimeP50`/`ResponseTimeP95`/`ResponseTimeP99`/`ErrorRate`
- **Consumed by:** Dashboards + latency/error SLO alarms
- **Failure impact:** Latency drift invisible; SLA violations undetected.
- **Verdict:** WORKING
- **Evidence:** Heartbeat present; code handles missing /metrics endpoint.
- **Recommendation:** No action.

#### `publish-task-failure-metrics`
- **Module/function:** `app/workers/task_failure_tasks.py:publish_task_failure_metrics`
- **Schedule:** ~60s

**What this is and why it exists.** Two parts: (1) a Celery signal
handler that increments a Redis counter (keyed by hour) on every task
failure; (2) this Beat task drains the current hour's count to
CloudWatch. Provides worker-health visibility.

- **Inputs:** Redis hourly failure counter, Celery `task_failure` signal
- **Outputs:** CloudWatch metric `TaskFailures` (2h Redis TTL)
- **Consumed by:** Worker-health dashboards + alarms
- **Failure impact:** Worker degradation invisible.
- **Verdict:** WORKING
- **Recommendation:** No action.

#### `weekly-insight-digest`
- **Module/function:** `app/workers/insight_digest_tasks.py:generate_weekly_digests`
- **Schedule:** Mon 7 AM UTC (1h after Pulse)

**What this is and why it exists.** Generates and emails a 7-day
cross-platform digest (Google Ads + Meta Ads + CRM leads) to org
admins/owners. Uses Claude to synthesize "3 wins / 3 concerns / 1
recommendation" (max 300 words). Stores in `notifications` as well as
emails. Parallelized across 5 orgs at a time. Skip rules: no ad accounts,
no admins, opt-out flag, cancelled subscription.

- **Inputs:** Active orgs with ad accounts; 7d performance across Google
  Ads, Meta Ads, CRM
- **Outputs:** `notifications` (type='weekly_digest') + email
- **Consumed by:** Admin notification panel + email
- **Failure impact:** Admins lose weekly touchpoint on business health.
- **Verdict:** SUSPECT
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM notifications
  WHERE notification_type='weekly_digest'` → `(0, NULL)`. Could be a
  true no-op (all orgs opt out / no ad accounts) or a silent failure.
- **Code flags:** Skip paths are silent — no telemetry to distinguish
  "no eligible orgs" from "every org failed".
- **Recommendation:** Add a Redis counter or per-execution log so future
  audits can tell "no eligible orgs" from "all failed". Probe next
  Monday at 7:05 AM UTC.

#### `weekly-synth-takeaways` (Pulse)
- **Module/function:** `app/workers/synth_takeaway_tasks.py:generate_synth_takeaways`
- **Schedule:** Mon 6 AM UTC

**What this is and why it exists.** Drives the **Pulse tab**'s "Insights
& Recommended Actions" grid in the analyst. Per (org × report_type ∈
{sf_leads, sf_opps, google_ads, meta_ads} × window ∈ {30d, 7d}), the
task fetches that source's 30-day and 7-day performance, hands it to
Claude with the SYNTH_TAKEAWAYS prompt, and writes structured insights
+ recommended_actions to `synth_report_takeaways`. The endpoint
`/command-center/ads-insights` returns the freshest row per
(org, report_type, window); the frontend renders cards with severity
chips and action items. When working, an analyst opens "Pulse →
Meta Ads" and sees "30d: Spend up 15% vs prior 30 — your top
audience saturated, priority high" as one of several cards.

- **Inputs:** Per-org Salesforce / Google Ads / Meta Ads data; Claude
  Sonnet API
- **Outputs:** `synth_report_takeaways` rows (one per
  org × report_type × window per week)
- **Consumed by:** `/command-center/ads-insights` endpoint → Pulse
  tab UI
- **Failure impact:** Pulse tab shows empty state; analysts lose
  AI-synthesized weekly takeaways for every connected ad source.
- **Verdict:** **FIX — IN PROGRESS** (code refactor good; beat schedule
  wiring incomplete)
- **Evidence (before fix):**
  - `SELECT COUNT(*), MAX(created_at) FROM synth_report_takeaways` →
    `(8, 2026-04-10 18:52:28)`. Last write 32 days ago.
  - Five subsequent Monday-6-AM slots produced zero rows.
- **What the user fixed on this branch:**
  - **Split into two scheduled tasks:** `generate_synth_takeaways_7d`
    (weekly Monday) and `generate_synth_takeaways_30d` (monthly 1st).
    The 30d strategic horizon no longer re-runs weekly — saves Claude
    cost and matches how decision-makers actually re-evaluate
    strategy.
  - **Window-aware dedupe cutoff:** 7d task uses "this week" boundary
    (last Monday 00:00 UTC), 30d task uses "this month" boundary (1st
    of month 00:00 UTC). Replaces the previous one-size week-only
    dedupe that blocked all retries.
  - **Backward-compat shim retained** as `generate_synth_takeaways`
    running both windows in one call — kept for manual triggers
    ("regenerate everything for org X"); docstring marks it as
    not-for-beat-schedule.
  - **Phase 6 anomaly signal fold-in.** New helper
    `app.services.anomaly_signals.format_recent_anomalies` (added in
    this branch) appends a `=== RECENT ANOMALIES ===` section to the
    prompt before calling Claude. Reads `notifications` rows with
    `notification_type='anomaly_detected'` for `(org, report_type)` in
    the trailing `window_days`. Pulls anomaly detection (#57) into the
    takeaways narrative — when #57 starts producing notifications,
    Pulse takeaways automatically pick them up. *Commented intent:
    "Pulse used to surface these in a separate sidebar inbox; that
    surface is gone and Clarion's takeaways are the canonical
    consumer instead."*
  - **Top-level retry removed** from the wrapping function — per-org
    `try/except` inside the loop already catches failures correctly;
    top-level retry would have wastefully re-run everything.
- **Remaining gap (blocks FIXED verdict).** Beat schedule at
  `app/core/task_manager.py:758-762` still points the
  `weekly-synth-takeaways` entry at the combined shim on the old
  weekly Monday 6 AM crontab. As wired right now, beat fires the
  combined task weekly, which runs both windows weekly — meaning the
  30d task still runs every Monday despite the docstring claiming
  monthly cadence. Fix: replace that entry with two:
  ```python
  'weekly-synth-takeaways-7d': {
      'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_7d',
      'schedule': crontab(day_of_week=1, hour=6, minute=0),  # Mon 6 AM
      'options': {'expires': 7200}
  },
  'monthly-synth-takeaways-30d': {
      'task': 'app.workers.synth_takeaway_tasks.generate_synth_takeaways_30d',
      'schedule': crontab(day_of_month=1, hour=6, minute=0),  # 1st 6 AM
      'options': {'expires': 7200}
  },
  ```
- **Code flags (residual, lower priority now that retries fire):**
  - Silent `{}` returns from `_call_clarion` (4 places) — failure
    paths still don't raise, so failed Claude calls within a week
    still record as "skipped". Worth tightening for observability,
    not blocking.
  - Caller maps `False` → "skipped" not "failed" — same.
  - No CloudWatch / Sentry instrumentation specific to this task.
- **Recommendation:**
  1. Replace the beat schedule entry as shown above.
  2. (Optional, follow-up) Reclassify `False` returns as `failed`.
  3. (Optional, follow-up) Add a CloudWatch alarm for "no rows in
     `synth_report_takeaways` in past 9 days" so silent failures get
     surfaced.

#### `evaluate-learning-quality`
- **Module/function:** `app/workers/learning_quality_tasks.py:evaluate_learning_quality`
- **Schedule:** Sun 6:15 AM UTC

**What this is and why it exists.** Weekly ML quality QA. Computes
recommendation acceptance rate (implemented / total decided), impact
score (avg of measured impact), and success rate (successful / measured)
from `recommendation_feedback`. Compares current week to prior week;
if both acceptance and impact decline ≥10% for 2 consecutive weeks,
fires a critical `ml_quality_degradation` notification. Caches latest
result + 12-week history in Redis.

- **Inputs:** `recommendation_feedback` (status, success, impact_score,
  created_at)
- **Outputs:** Redis `ml_quality:latest`, `ml_quality:history`;
  `notifications` (type='ml_quality_degradation') on 2-week decline
- **Consumed by:** ML health dashboard (currently no consumer endpoint
  reads `ml_quality:latest`); admins on degradation alert
- **Failure impact:** ML degradation goes undetected until users
  complain.
- **Verdict:** **DELETE**
- **Evidence:** Depends on `recommendation_feedback` having rows in
  the evaluation window. Probe: `SELECT COUNT(*), MAX(created_at) FROM
  recommendation_feedback` → `(2286, 2026-03-04 17:41:12)`. **Source
  table is 69 days stale.** Task likely returns `evaluable=false` and
  silently skips on every run.
- **Code flags:** Silent skip when `evaluable=false`; no logging of
  the result. No API endpoint currently surfaces `ml_quality:latest`.
- **Recommendation:** **DELETE.** This is QA on the ML-feedback-
  retraining loop that we're not building (see Design note). Pull
  `evaluate-learning-quality` from beat_schedule and remove
  `evaluate_learning_quality` from `learning_quality_tasks.py`. When
  the feedback CAPTURE feature ships, the "trust signal" dashboard
  panel can do this aggregation on demand from the API — no
  background task needed.

#### `check-connection-health`
- **Module/function:** `app/workers/connection_health_tasks.py:check_all_connections`
- **Schedule:** Every 6 hours :15 (00:15, 06:15, 12:15, 18:15 UTC)

**What this is and why it exists.** Per-org per-source freshness check
on Meta Ads, Google Ads, Salesforce, CTM connections. Categories: healthy,
warning (1–2 failures), stale (>48h since sync), failing (3+ failures
or failed sync within 48h). Creates per-org `sync_health` notifications
on first detection (6h dedup).

- **Inputs:** `organization_meta_ads_accounts`,
  `organization_google_ads_accounts`,
  `organization_oauth_connections`, `data_sync_jobs`
- **Outputs:** `notifications` (type='sync_health'); heartbeat
- **Consumed by:** Sync Dashboard; admin notification panel
- **Failure impact:** Sync failures invisible until data goes stale.
- **Verdict:** WORKING
- **Evidence:** Heartbeat ~3h ago (within 6h schedule). Notifications
  flowing.
- **Recommendation:** No action.

#### `notify-failing-connections`
- **Module/function:** `app/workers/connection_health_tasks.py:notify_failing_connections`
- **Schedule:** Daily 9 AM UTC

**What this is and why it exists.** Daily consolidation: for each org
with failing/stale connections, sends ONE summary notification listing
all affected accounts with time-since-last-sync and error snippets.
23h dedup avoids duplicate daily notifications.

- **Inputs:** Same as #43
- **Outputs:** `notifications` (type='sync_health_daily')
- **Consumed by:** Admin daily digest panel
- **Failure impact:** No daily sync recap.
- **Verdict:** WORKING
- **Evidence:** 4,096 `sync_health`/`sync_health_daily` notifications;
  latest 2026-05-12 12:15.
- **Recommendation:** No action.

#### `check-meta-sync-health`
- **Module/function:** `app/workers/meta_sync_health_tasks.py:check_meta_sync_health`
- **Schedule:** Every 15 min

**What this is and why it exists.** Watches the heartbeat
`meta_sync:last_run_at` set by `sync_meta_leads` (#33). If the heartbeat
goes stale for >10 min (default), fires an alert: warning if <30m
stale, critical if >30m. Also computes coverage gap (how far back
the last successful sync covered). If gap > 3 days, alerts admins that
auto-backfill will recover up to 90 days when sync resumes.

- **Inputs:** Redis key `meta_sync:last_run_at`
- **Outputs:** `notifications` (type='meta_sync_health'); heartbeat
- **Consumed by:** Org admin notification panel; ops alerting
- **Failure impact:** Meta leads outage invisible until reports notice
  the gap.
- **Verdict:** WORKING
- **Evidence:** Heartbeat ~2 min ago. 4,096 `meta_sync_health`
  notifications historically. Local log 16:15: "last run 3.0m ago
  (status=success, synced=0)".
- **Recommendation:** No action.

---

## 6. Trial + onboarding + demo + org backfill + meta lead transfer + rep analytics

#### `check-trial-expirations`
- **Module/function:** `app/workers/trial_tasks.py:check_trial_expirations`
- **Schedule:** Daily 8 AM UTC

**What this is and why it exists.** Drives the SaaS trial state
machine: `trialing → grace_period → trial_expired`. Transitions
orgs whose `trial_ends_at` has passed, sets `grace_ends_at` to
`trial_ends_at + 7 days`, then 7 days later transitions
`grace_period → trial_expired`. Emails are sent post-commit (so
rollback can't orphan an email).

- **Inputs:** `organizations` (subscription_status, trial_ends_at,
  grace_ends_at)
- **Outputs:** Updated `subscription_status`; emails to org owners
- **Consumed by:** Access-control layer (RLS locks writes when
  status='trial_expired'); admin emails
- **Failure impact:** Trials never expire; payment leakage.
- **Verdict:** WORKING
- **Evidence:** `SELECT subscription_status, COUNT(*) FROM
  organizations WHERE subscription_status IN
  ('trialing','grace_period','trial_expired') GROUP BY 1` → `trialing:
  8, grace_period: 1, trial_expired: 21`. Healthy distribution. No
  NULL `trial_ends_at` orgs.
- **Recommendation:** No action.

#### `send-trial-reminders`
- **Module/function:** `app/workers/trial_tasks.py:send_trial_reminders`
- **Schedule:** Daily 8:30 AM UTC

**What this is and why it exists.** Sends a heads-up email ~3 days
before trial expiry to give the owner a chance to convert. Targets
2.5–3.5 day window from `now`; window-based dedup (one daily run
covers the day).

- **Inputs:** Orgs in `subscription_status='trialing'` and
  `trial_ends_at` in window
- **Outputs:** Email via `send_trial_expiring_email`
- **Consumed by:** Org owner email
- **Failure impact:** Lower trial-to-paid conversion.
- **Verdict:** WORKING
- **Evidence:** 8 active trialing orgs; the 3-day reminder window will
  fire as appropriate.
- **Recommendation:** No action.

#### `process-onboarding-drip-emails`
- **Module/function:** `app/workers/onboarding_email_tasks.py:process_onboarding_drip_emails`
- **Schedule:** Daily 9 AM UTC

**What this is and why it exists.** Day-1/3/5/7/10 email drip for new
orgs in their first 10 days. Each email is conditional: day-1 skips if
platforms already connected, day-5 skips if no sync jobs yet, day-10
skips internal orgs. Tracks completion in
`organizations.settings.onboarding.emails_sent[day_N]` JSONB.

- **Inputs:** `organizations` (created_at >= 11d ago, subscription_status
  in ['trialing','active'])
- **Outputs:** JSONB mark; emails via email service
- **Consumed by:** Customer success funnel
- **Failure impact:** New orgs don't get guided setup; lower activation.
- **Verdict:** WORKING
- **Evidence:** 3 orgs created in last 11 days have `emails_sent` JSONB
  marks. JSONB mutation uses `flag_modified` correctly for SQLAlchemy.
- **Recommendation:** No action.

#### `reset-demo-data-daily`
- **Module/function:** `app/workers/demo_tasks.py:reset_demo_data_task`
  → `app/services/demo_service.py:reset_demo_data`
- **Schedule:** Daily 3:30 AM UTC

**What this is and why it exists.** Wipes and re-seeds the demo org
("Serenity Springs Recovery", id `00000000-0000-4000-a000-000000000099`).
Reverse-FK-order deletes, then idempotent re-seed (skips if rows exist).
Keeps the demo env fresh for sales presentations and trial sandboxing
so prospects always see realistic 90-day data.

- **Inputs:** Fixed demo org ID; seed data definitions
- **Outputs:** Repopulates: campaigns (1,350 rows), ad groups, Meta
  campaigns/ad sets/ads/insights, CRM leads (500), dialer leads (300),
  calls (200), conversations (5), BEN patients (10)
- **Consumed by:** Sales demo / trial sandbox views
- **Failure impact:** Demo data stale; sales pitches show outdated
  metrics.
- **Verdict:** WORKING
- **Evidence:** Demo org `...099` has 1,350 `campaign_performance` rows
  (= 90d × 15 campaigns). Seed is idempotent.
- **Recommendation:** No action.

#### `retag-sentinel-campaign-performance`
- **Module/function:** `app/workers/org_data_backfill_tasks.py:retag_sentinel_campaign_performance`
  (alias for `retag_sentinel_data`)
- **Schedule:** Every 6 hours :45

**What this is and why it exists.** **Vestigial from a pre-OAuth
testing pattern.** Originally needed when Wellness Haven's Google Ads
data was loaded into a sentinel org
(`00000000-0000-4000-a000-000000000001`) without an OAuth connection,
so tenants could see "their" data. The task copies/upserts those
sentinel-tagged rows to the real tenant org via the
`organization_google_ads_accounts` / `organization_ga4_accounts`
mappings. **OAuth onboarding now works end-to-end**: every tenant's
ad data lands directly under its own `organization_id` from the
moment they connect, so there shouldn't be sentinel-tagged rows to
re-tag. Task is doing six-hourly upserts that no longer match a real
data path.

- **Inputs:** Sentinel-tagged rows in 9 Google Ads time-series tables +
  2 catalog tables + 19 GA4 daily tables;
  `organization_google_ads_accounts`/`ga4_accounts` mappings
- **Outputs:** Upserted rows under tenant org_id in the same tables
  (ON CONFLICT preserves partial-day data)
- **Consumed by:** Was: tenant analytics dashboards (via RLS). Now:
  effectively nobody, since OAuth-onboarded tenants already have their
  data correctly tagged at write time.
- **Failure impact:** None today.
- **Verdict:** **DELETE**
- **Evidence:** 16 active Google Ads mappings; 7 tenant orgs with
  `campaign_performance` rows — but those rows are now arriving via
  the OAuth-driven sync path directly, not via this re-tag. Decision
  (from user, 2026-05-12): "we used to use this back when we were
  testing Wellness Haven... but we no longer use it especially since
  our OAuth system works now."
- **Recommendation:** Pull the beat_schedule entry
  `retag-sentinel-campaign-performance` and remove
  `retag_sentinel_data` from `org_data_backfill_tasks.py`. Keep the
  ad-hoc per-org backfill helpers (`backfill_google_ads_for_org`,
  `backfill_crm_for_org`, `backfill_salesforce_for_org`) in the same
  module — they're useful for one-off backfills when onboarding a
  facility with existing historical data. Only the scheduled
  `retag_sentinel_data` aggregator goes.

#### `transfer-sf-leads-to-tenant-orgs`
- **Module/function:** `app/workers/meta_lead_transfer_tasks.py:sync_all_sf_lead_transfers`
- **Schedule:** Every 15 min

**What this is and why it exists.** Dispatcher pattern: finds orgs with
`settings.sf_lead_transfer.enabled=true` and dispatches per-org
`transfer_sf_leads_to_org` tasks. Each transfer copies Salesforce leads
from ClearPath's internal org to the target tenant org, deduped by
`phone_hash + email_hash`. Watermark in Redis enables incremental sync.

- **Inputs:** Orgs with sf_lead_transfer enabled; ClearPath internal
  org's `organization_salesforce_leads`
- **Outputs:** Tenant org's `organization_salesforce_leads`; Redis
  watermark + last-run stats
- **Consumed by:** Tenant CRM lead pipeline (alongside other lead
  sources)
- **Failure impact:** SF leads don't appear in tenant orgs.
- **Verdict:** WORKING
- **Evidence:** 1 org with SF transfer enabled; 1,481 leads transferred
  in last 24h. Local logs show "dispatched 1 org transfers" each cycle.
- **Recommendation:** No action.

#### `finalize-pending-call-attempts`
- **Module/function:** `app/workers/rep_analytics_tasks.py:finalize_pending_call_attempts`
- **Schedule:** Every 15 min

**What this is and why it exists.** Reconciliation for the dialer.
Some `dialer_call_attempts` rows end up stuck with `outcome=NULL`
because of a dropped webhook, cross-instance race, or a silent
analytics exception. This task queries Twilio REST for the real call
state, maps Twilio status → ClearPath outcome (with AMD-machine-detect
heuristic and "rep bridged but talk < threshold" voicemail
reclassification), then calls `RepAnalyticsService.complete_call_attempt`
to finalize the row.

- **Inputs:** `dialer_call_attempts` (outcome IS NULL, started_at <
  now-10min, >= now-7d); Twilio REST API
- **Outputs:** Updates `dialer_call_attempts.outcome`, `ended_at`
- **Consumed by:** `recalculate_daily_stats` (#53); dialer dashboards
- **Failure impact:** Stuck calls stay unresolved; rep stats incomplete.
- **Verdict:** WORKING
- **Evidence:** `SELECT COUNT(*) FILTER (WHERE outcome IS NULL) FROM
  dialer_call_attempts WHERE started_at > now() - 7d` → `0`. Out of
  6,466 attempts in the last 7d, zero are stuck.
- **Recommendation:** No action.

#### `recalculate-daily-stats`
- **Module/function:** `app/workers/rep_analytics_tasks.py:recalculate_daily_stats_for_date`
- **Schedule:** Daily 2:15 AM UTC

**What this is and why it exists.** Nightly rebuild of `rep_daily_stats`
from raw `dialer_call_attempts` + `rep_session_event` (login/logout/
pause/resume). Per-rep per-day: total calls, answered, transferred,
talk/ring/wait times, answer/completion rates, unique leads, available
time, paused time, login count. UPSERTs via ON CONFLICT so reruns are
safe.

- **Inputs:** `dialer_call_attempts`, `rep_session_event`
- **Outputs:** `rep_daily_stats` rows (one per (rep_id, stat_date))
- **Consumed by:** **Dialer "History" tab in the rep UI** (confirmed
  2026-05-12). Path: `Front_End_UI/clearpath-ui/src/components/dialer/HistoryTab.tsx:152`
  consumes `historyData.daily_stats` (an array of per-day call totals
  + timing + rates) → served by `GET /auto-dialer/admin` route in
  `app/routes/auto_dialer/admin.py:377-388`, which queries
  `RepDailyStatsDB` filtered by `rep_id`, date range, and
  `organization_id`. NOT the CTM dashboard (different feature).
- **Failure impact:** Reps opening their History tab see daily
  breakdowns that stop at 2026-05-04; the last 8 days of activity is
  invisible to them despite the calls themselves being correctly
  recorded in `dialer_call_attempts`.
- **Verdict:** **FIX**
- **Evidence:** `SELECT MAX(stat_date), COUNT(*) FROM rep_daily_stats
  WHERE stat_date > current_date - 14` → `(2026-05-04, 5)`.
  **`stat_date` is 8 days stale** despite 6,466 call attempts in the
  last 7 days. The aggregator is not firing OR is failing silently.
- **Code flags:** None visible; the UPSERT and session-event parsing
  are correct.
- **Recommendation:** Check celery worker logs for 02:15 UTC executions
  of `recalculate_daily_stats_for_date`. Two likely causes: (a) the
  task isn't being beat-scheduled correctly (verify
  `recalculate-daily-stats` is in `task_manager.py` beat_schedule and
  it's calling the right task name), (b) the task IS firing but
  raising silently. Once unblocked, add a "max stat_date is more than
  1 day behind current_date" CloudWatch alarm.

---

## 7. Command Center + anomaly + template scheduler + dialer watchdog + CRM prospect

#### `refresh-state-of-business`
- **Module/function:** `app/workers/state_of_business_tasks.py:refresh_state_of_business_cache`
- **Schedule:** Every 15 min (cache TTL 20 min)

**What this is and why it exists.** Drives the **Command Center hero**
— the most-hit surface in the product. Renders a 5-chip ribbon (Spend,
Meta CPM, Google CPL, Conversions, Active Campaigns) with 7d vs prior-7d
deltas, plus supplemental module chips (B.E.N. VOBs verified, Sync
uptime %, CRM open leads). This task fans out per active org (via
ThreadPoolExecutor), pre-computes the rollups, and stashes them in
Redis with a Postgres fallback in `command_center_snapshots`. The
hero endpoint reads cache; never blocks on live SQL aggregation. Page
loads stay <50ms.

- **Inputs:** 7 tables: `meta_ads_insights_daily`,
  `campaign_performance`, `organization_*_accounts`,
  `crm_enhancement`, `call_level_data`
- **Outputs:** Redis `state_of_business:{org_id}` (20m TTL);
  `command_center_snapshots` upsert
- **Consumed by:** `/command-center/state-of-business` endpoint → hero
  ribbon
- **Failure impact:** Users see stale ribbon (Postgres fallback) until
  cache and snapshot age out together; eventually empty.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** `SELECT COUNT(*), COUNT(DISTINCT organization_id),
  MAX(updated_at) FROM command_center_snapshots` →
  `(40, 40, 2026-05-12 17:00:02)`. All 40 active orgs have a current
  snapshot.
- **Recommendation:** No action.

#### `generate-module-briefs`
- **Module/function:** `app/workers/clarion_brief_tasks.py:generate_module_briefs`
- **Schedule:** Daily 3:30 AM UTC

**What this is and why it exists.** Generates per-(org, module) daily
briefs for the three launcher cards (Meta Ads, Google Ads, CTM
Dashboard). Each brief is short (severity + headline + body, all
Claude-generated) and drives the status dot color (green/amber/red) on
the launcher card plus the inline headline metric (CPM / CPL /
calls-today). v2.3 split this from a single cross-platform brief to
per-module briefs aligned with the new launcher-card UI. LLM spend
~$15/day across 40 orgs × 3 modules.

- **Inputs:** Per-module 7-day rollups + Claude API
- **Outputs:** `clarion_briefs` rows (module ∈
  {meta, googleads, ctm}, expires_at +30h)
- **Consumed by:** `/command-center/module-briefs` → launcher cards
- **Failure impact:** Launcher cards render without status dots or
  inline metrics.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** `SELECT COUNT(*), MAX(generated_at) FROM clarion_briefs`
  → `(128, 2026-05-12 03:31:08)`. 128 ≈ 40 orgs × 3 modules + some
  retries.
- **Recommendation:** No action.

#### `generate-clarion-starters`
- **Module/function:** `app/workers/clarion_starter_tasks.py:generate_clarion_starters`
- **Schedule:** Daily 4 AM UTC (30 min after module briefs)

**What this is and why it exists.** Generates six contextual prompt
chips that appear below the Clarion Console textarea. Each is grounded
in today's brief + state-of-business ribbon to lower friction from "I
have to think of a question" to "click one of these". Tagged with a
source (META / GOOGLE / BRIEF / PIPELINE / OPS) so the UI can badge them.
Falls back to six hard-coded generic prompts if Claude fails or returns
the wrong count.

- **Inputs:** Latest `clarion_briefs` per org; state-of-business Redis
  cache; Claude
- **Outputs:** Full delete + reinsert of `clarion_starters` per org
  (avoids stale rows). 6 rows × N orgs.
- **Consumed by:** `/command-center/state-of-business` starters field
  → Console UI widget
- **Failure impact:** Console shows the 6 fallback prompts; minimal UX
  hit.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** `SELECT COUNT(*), MAX(generated_at) FROM
  clarion_starters` → `(126, 2026-05-12 05:54:30)`. 21 orgs successful
  today; 19 fell back to generic statics (Claude timeout, missing
  brief data, etc.) — that's acceptable.
- **Recommendation:** No action.

#### `detect-anomalies-hourly`
- **Module/function:** `app/workers/anomaly_detection_tasks.py:detect_anomalies`
- **Schedule:** Hourly :15 during business hours (9-17 UTC)

**What this is and why it exists.** Phase 6 proactive anomaly
detection. Per-(org × platform × metric) two-signal gate: z-score
≥ threshold (3.0 low / 2.5 medium / 2.0 high sensitivity) AND
KPI-band-cross per `kpi_baselines.yaml`. Confidence = min(|z|/3.0,
1.0) × band_weight. Writes one `notifications` row per (org × user ×
metric × date), deduped 24h by SHA256 key. Per-user `quiet_hours`
suppress delivery outside working hours. Metrics covered: Meta CPM,
CTR, frequency; Google CPL, search CTR.

- **Inputs:** 15-day rolling daily aggregates from
  `meta_ads_insights_daily` and `campaign_performance`;
  `kpi_baselines.yaml`
- **Outputs:** `notifications` (type='anomaly_detected')
- **Consumed by:** Notification center; optional user email
- **Failure impact:** Users miss proactive anomaly alerts; response to
  performance drops is delayed.
- **Verdict:** **BROKEN**
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM notifications
  WHERE notification_type='anomaly_detected'` → `(0, NULL)`. Zero
  notifications ever. Module exists and is well-structured; production
  isn't producing any output.
- **Code flags:** Two-signal AND may be too strict — needs both
  z-score AND band-cross. If the KPI baselines file isn't loaded
  correctly or the band thresholds are extreme, the AND filter could
  reject every candidate.
- **Recommendation:** Manually invoke with verbose logging. Per-org,
  trace whether (a) the task iterates active orgs, (b) z-scores
  compute, (c) any z exceeds threshold, (d) the band-cross check
  fires, (e) DB insert works. Likely the two-signal AND is too
  conservative; weakening it (OR instead of AND, or `confidence > 0`
  passes) should produce data.
  **Note:** previous audit pass speculated a "circular import" caused
  the worker to fail bootstrap. Verified false — the module exists
  and is well-formed; the local worker just doesn't load it (image
  drift). Production bootstrap is healthy.

#### `tick-template-schedules-every-minute`
- **Module/function:** `app/workers/template_scheduler_tasks.py:tick_template_schedules`
- **Schedule:** Every minute

**What this is and why it exists.** Phase 7 workflow multipliers
poller. Reads `template_schedules` where `enabled=true AND
next_run_at <= now()`. Per-row: applies per-user quiet_hours + TZ
checks, enqueues `run_template`, advances `next_run_at` by cadence
(daily/weekly/monthly/custom cron). SKIP LOCKED prevents
double-enqueuing during rolling deploys. Batch 500 rows per tick;
each tick stays under 50s soft limit.

- **Inputs:** `template_schedules` (enabled, due)
- **Outputs:** Enqueues `run_template`; updates `template_schedules.next_run_at`
- **Consumed by:** Dashboard widget "Scheduled Reports" + notification
  center (via `template_runs`)
- **Failure impact:** Scheduled workflows don't fire. Depends on feature
  adoption (currently zero).
- **Verdict:** **FINISH** (keep running; feature on roadmap)
- **Evidence:** `SELECT COUNT(*) FILTER (WHERE enabled=true), COUNT(*)
  FROM template_schedules` → `(0, 0)`. Zero schedules in the table.
  No customers have created templates yet.
- **Recommendation:** Keep running. Cost is trivial (one indexed
  SELECT against an empty table every 60 seconds). Feature is built
  end-to-end on the backend; ready to fire when the
  template-creation UI lands.

#### `dialer-watchdog-kill-stuck-calls`
- **Module/function:** `app/workers/dialer_watchdog_tasks.py:kill_stuck_calls`
- **Schedule:** ~15s (jittered)

**What this is and why it exists.** Safety net for the dialer. When a
rep's browser tab stalls while a call is in `awaiting_decision=True`
state, the in-flight Twilio leg keeps ringing or voicemailing in the
dead tab. The dialer's own CLIENT_STALL recovery fires at 75s — but
the watchdog fires every 15s instead, dropping the bad call within
~30-45s of the tab dying. Guard rails prevent killing live calls:
checks `rep_picked_up_at` and `rep_connected` flags before issuing
the Twilio hangup. 90s heartbeat threshold sits above Chrome's
backgrounded-tab setInterval throttle floor (~60s), so a brief tab
switch doesn't trigger a kill.

- **Inputs:** Redis (rep state, heartbeats, active call SIDs)
- **Outputs:** Twilio API call to hang up the bad SID; clears Redis
  state (`awaiting_decision`/`rep_available`)
- **Consumed by:** The dialer app (Redis state is the only consumer)
- **Failure impact:** Stuck calls hang around for the full 75s before
  the dialer's own recovery fires; rep frustration; lead damage.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** Redis-only operation; no DB rows to probe. Code logic
  sound; no incident reports from production indicate this is failing.
- **Recommendation:** No action.

#### `crm-prospect-sync-all-orgs`
- **Module/function:** `app/workers/crm_prospect_sync_tasks.py:crm_prospect_sync_all_orgs`
- **Schedule:** Daily 4:15 AM UTC

**What this is and why it exists.** Universal inbound-call intake.
Loops every active org and runs `sync_calls_to_crm(org_id)` which
converts Google Ads call records (`call_level_data`) into CRM prospects
(`crm_enhancement` with `status='prospect'`). Sales reps see inbound
ad-driven calls in their CRM pipeline. Per-org error isolation — one
org failing doesn't block others.

- **Inputs:** Active `organizations`; per-org `call_level_data`
- **Outputs:** `crm_enhancement` rows with `status='prospect'`
- **Consumed by:** CRM lead pipeline view; dialer prospect list
- **Failure impact:** Inbound ad-driven calls never become CRM
  prospects; reps lose visibility.
- **Verdict:** WORKING (prod) / dead (local)
- **Evidence:** `SELECT COUNT(*), MAX(created_at) FROM crm_enhancement
  WHERE status='prospect' AND created_at > now() - 7d` →
  `(2256, 2026-05-12 17:00:50)`. 2,256 prospects created in last
  7 days; latest a few minutes ago.
- **Recommendation:** No action.

---

## Recommended follow-up tickets

1. **Critical: Finish `weekly-synth-takeaways` (#41) beat schedule
   wiring.** Code refactor on this branch is good. Replace the
   `weekly-synth-takeaways` entry in `task_manager.py:758` with two
   entries pointing at `generate_synth_takeaways_7d` (Mon 6 AM) and
   `generate_synth_takeaways_30d` (1st of month 6 AM).
2. **Critical: `optimize-search-terms-weekly` (#11).** One-line fix —
   pass `db=marketing_db` to `MarketingFeatureEngineer(...)` and add
   logging around the swallowed exception at line 236. Unblocks the
   data flow into the future search-term recommendations panel.
3. **Critical: `embed-new-call-notes-daily` (#32).** 478k notes
   unembedded. Verify `OPENAI_API_KEY` env, that the task is in prod
   worker's `INCLUDE_MODULES`, and that `EmbeddingService` works
   against `crm_enhancement`. Manually invoke with a single-row probe
   to surface the actual error. Backfill existing rows with the
   one-time embedder once unblocked.
4. **Critical: Anomaly detection (#57).** Zero `anomaly_detected`
   notifications ever. Two-signal AND gate likely too strict; weaken
   to OR or to confidence-only and observe whether notifications
   start flowing. Once they do, Pulse takeaways pick them up
   automatically (via `format_recent_anomalies` added by the #41
   Pulse refactor).
5. **Critical: `retrain-ml-models` (#5) + Meta fatigue (#30 subitem).**
   Three supervised models silently produce no versions. The audit's
   earlier "shared bug with #11" theory was wrong — see "Model
   training fix plan" at the top of this doc for the correct
   diagnosis. Sequence: (a) diagnose empty training DataFrame for
   call/lead prediction (probe `call_level_data` recency, check the
   `min_impressions` filter); (b) add `UnifiedModelVersionManager.
   register_version()` wire-up to `retrain_ml_models` mirroring the
   `meta_ml_tasks` pattern; (c) instrument `MetaFatigueFeatureEngineer.
   create_training_dataset` to find the row-discarding filter
   dropping all data.
6. **High: `recalculate-daily-stats` (#53).** `rep_daily_stats` 8
   days stale despite 6,466 recent call attempts. **Live consumer
   confirmed:** dialer History tab. Check 02:15 UTC logs.
7. **High: Delete dead tasks (11 tasks).** Mechanical cleanup per
   the DELETE bucket. Pull these beat_schedule entries:
   `check-campaign-alerts-every-15-min` (#1),
   `send-weekly-digests` (#2),
   `learn-from-feedback` (#6),
   `retrain-with-feedback` (#8),
   `analyze-recommendation-success` (#10),
   `analyze-search-term-trends` (#12),
   `analyze-search-term-success` (#15),
   `activity-daily-report` (#23),
   `meta-daily-anomaly-check` (#31),
   `evaluate-learning-quality` (#42),
   `retag-sentinel-campaign-performance` (#50).
   Remove the task functions too. Keep adjacent helpers
   (`CampaignAlert` model, per-org backfill helpers,
   `MetaAnomalyDetector` class, `recommendation_feedback_api.py`
   routes, `ml_change_learnings` and `search_term_learnings` tables
   — these stay because `proven_patterns.py` reads them at runtime,
   and #9 + #14 keep populating them).
8. **Medium: Deactivate copy-learning tasks (#18, #19).** Remove
   their beat_schedule entries; keep the task functions + service
   code in place for future revival when ad-copy-generation feature
   ships.
9. **Medium: Build "AI recommendations + feedback capture" feature
   (FINISH list).** Surfaces Clarion-generated recs for Google Ads
   / Meta Ads / Salesforce / CTM with thumbs-up/down + implement
   actions. See "Design note" above for the capture-not-retrain
   rationale. Brings #3, #4, #7 back to life. Probably a multi-ticket
   epic — start with the simplest end-to-end: one rec type, one
   surface, capture decisions, surface trust signal ("73% success
   rate") on a dashboard.
10. **Medium: `ben-auto-reverify-census` (#20) zero `auto_reverified`
    history rows.** Investigate why the daily 8 AM task isn't writing
    to `ben_check_history`.
11. **Medium: Add observability for silent-failure-prone tasks.**
    Specifically a CloudWatch "no rows in `synth_report_takeaways` in
    past 9 days" alarm; analogous alarms for
    `crm_enhancement.call_note_embedding`,
    `search_term_keyword_recommendations`, `ml_model_versions`,
    `notifications WHERE notification_type='anomaly_detected'`. Bake
    in the same staleness-alarm pattern more broadly.
12. **Medium: Rebuild local `clearpath-celery` worker image.** Add
    the 13 missing task modules so local dev mirrors prod. Avoids
    the "Pulse looks broken locally" red herring that complicated
    this audit.
13. **Low: `weekly-insight-digest` (#40) observability.** Add a
    Redis counter or per-execution log so future audits can
    distinguish "no eligible orgs" from "all attempts failed".
14. **Low: `activity-cleanup-security-events` (#25) batching.**
    Currently single-statement DELETE; add 10k-batch parity with
    #24 before `security_events` grows large.
