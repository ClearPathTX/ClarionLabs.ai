# Trial Grace Period — kickoff & current status

**Date:** 2026-05-04
**Branch:** `feat/trial-grace-period` (synced to `main` at `f22700b9`)
**Epic:** ClarionLabs.ai Launch — May 30 / Epic 05 — Signup, Billing & Plans
**Predecessor plan:** `docs/session-notes/2026-04-28-saas-launch-epic-05-plan.md`

This is the picking-up-the-thread session for Branch B of the original Epic 05
plan. Branches A and C have partially landed in the six days since that plan
was written; this branch covers the trial-dunning + grace-period + access-gating
work that's still entirely outstanding.

---

## Progress so far (uncommitted on `feat/trial-grace-period`)

| Sub-task | Status | Files touched |
|---|---|---|
| B.1 — Migration + model column | ✅ Complete | `alembic/versions/161_organization_grace_period.py` (new), `app/models/sqlalchemy_models.py` |
| B.2 — Worker state machine + dunning | ✅ Complete | `app/workers/trial_tasks.py`, `app/workers/celery_app.py`, `app/services/email_service.py` |
| B.3 — Access tier resolver | ✅ Complete | `app/core/access.py` (new), `tests/test_access_tier.py` (new) |
| B.4 — `require_access` FastAPI dependency + write-route audit | ⏳ Next |  |
| B.5 — Frontend `SubscriptionStatusBanner` | ⏳ Pending |  |
| B.6 — Email templates polish (copy review) | ⏳ Stubs in place |  |

Nothing has been committed yet — accumulating B.1–B.6 for a single review-able
commit (or 2–3 logical commits) at the end. Working-tree state mirrors the
"Files to touch" table at the bottom of this doc.

---

## Where the epic stands today

### Branch A — quick wins ✅ DONE
Landed in `bc777e94 feat(saas): epic 05 quick wins — verify-email UX, resend URL fix, password meter` (2026-04-29).

- `SaaSVerifyEmail.tsx:83` auto-redirects authenticated users to `/saas/dashboard` after 1.5s.
- `friendlyErrorCopy()` helper differentiates "invalid" / "expired" / "already verified" from the backend's generic 400.
- `EmailVerificationBanner` resend URL bug fixed (`/auth/resend-verification` 404 → `/saas/resend-verification`).
- `app/workers/onboarding_email_tasks.py:1-15` docstring documents the 1/3/5/7/10 schedule and the day-12/14 handoff to `trial_tasks.py`.
- A.3 (team-management owner validation) is owner-test gated and outside git's reach.

### Branch B — trial grace period ❌ NOT STARTED — **scope of this branch**
Fully outstanding. Confirmed:

- `app/workers/trial_tasks.py:37` still flips `subscription_status='trial_expired'` directly when `trial_ends_at < now`. No grace-period intermediary, no day-13 dunning, no day-4-of-grace warning.
- `Organization.grace_ends_at` column does not exist.
- `app/core/access.py` does not exist.
- No `require_active_access` dependency on any route.
- No frontend grace-period banner mounted.

### Branch C — SES migration 🔁 HALF DONE (the inbound half)
Landed in `cfa7061d feat(email): SES bounce/complaint pipeline + suppression list` (2026-04-30).

- ✅ `POST /webhooks/ses` with SNS signature verification + auto-confirmation + MessageId dedupe
- ✅ `email_delivery_events` + `email_suppressions` tables (migration 155)
- ✅ `is_suppressed` gate inside `EmailService.send_email`
- ✅ `X-SES-CONFIGURATION-SET` header tagging
- ❌ **Outstanding:** drop-in `app/services/ses_email_service.py` SES SEND adapter and `EMAIL_PROVIDER=smtp|ses` factory switch. Outbound mail still uses raw `smtplib`.

This branch does **not** touch Branch C. C.1+C.2 remain a separate follow-up.

---

## Decisions for this branch

These supersede or refine the original plan (decisions 1-4 in `2026-04-28-saas-launch-epic-05-plan.md`):

1. **Migration sequence number: 161.** Current chain head is `160_meta_form_created_time` — a merge revision rolling up `157_pdl_ctm_status` and `159_add_import_mapping_templates`. New migration `161_organization_grace_period` chains off `160`.

2. **Banner placement: fold into existing `topBanners` slot.** Original plan called for a global mount in `App.tsx`. Since the plan was written, `MissionControl` exposes a `topBanners` slot that already renders `TrialBanner` and `OnboardingChecklist`. Mount the new `SubscriptionStatusBanner` there for chrome consistency. Other SaaS pages (settings, analyst, meta, help, usage, etc.) are reachable in `read_only`/`banner_only` access tiers and rely on the banner's pinned visibility — so we still need a fallback render path on routes that don't go through `MissionControl`. Approach: introduce a `<SaaSGlobalBanners>` component that wraps the banner stack, mount it via `topBanners` for MissionControl-shell routes and via a top-of-page render in non-shell SaaS pages.

3. **Trial grace period: 7 days post-trial-end.** Tiered access (per original plan):
   - Days 1–3 of grace: `banner_only` — full read+write, persistent warning banner.
   - Days 4–7 of grace: `read_only` — write endpoints return 402, banner upgraded to "final warning" copy.
   - After day 7: `locked` — full lockout except billing + auth routes.

4. **Existing trial copy stays in `trial_tasks.py`.** Day-3 reminder stays. Day-1 reminder folds into the new day-13 dunning. Three new emails to add: `send_trial_ending_tomorrow`, `send_grace_started`, `send_grace_final_warning`.

5. **No backfill for existing rows.** All current `trialing` orgs are pre-grace-period — they'll transition through the new state machine naturally as their trials expire.

---

## Implementation plan for this branch

### B.1 — Migration + model column ✅

**`alembic/versions/161_organization_grace_period.py` (new)**

```python
revision = '161_organization_grace_period'
down_revision = '160_meta_form_created_time'
```

- `upgrade()` adds `organizations.grace_ends_at` (`DateTime`, nullable). Idempotent
  inspector check (matches the project pattern in `157_pdl_ctm_status.py`).
- `downgrade()` drops the column.
- No backfill — existing `trialing` rows are pre-grace-period and will populate
  naturally when the worker transitions them.
- `subscription_status` stays a free-form `String(50)`. Adding `'grace_period'`
  is documentation-only because no DB-level check constraint exists; the column
  comment in the model captures the new state.

**Migration chain integrity** (verified): `160_meta_form_created_time` is a
merge revision with `down_revision = ('157_pdl_ctm_status', '159_add_import_mapping_templates')`.
Nothing else claims `160` as its `down_revision`. New revision string is unique.

**`app/models/sqlalchemy_models.py` (modified at `Organization`, line ~3776)**

- Added `grace_ends_at = Column(DateTime, nullable=True)` between
  `trial_ends_at` and `subscription_current_period_end`.
- Updated `subscription_status` comment to document the full ladder:
  `active, trialing, grace_period, trial_expired, canceled, past_due`.
- Added a multi-line comment block above the trial columns referencing
  `app/workers/trial_tasks.py` (state machine) and `app/core/access.py`
  (tier resolver).

**To apply (when this branch deploys):**

```bash
docker exec clearpath-backend python -m alembic upgrade head
```

Or production (per CLAUDE.md):

```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","alembic","upgrade","head"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```

---

### B.2 — Worker state machine + dunning emails ✅

**`app/workers/trial_tasks.py` (full rewrite)**

Three Celery tasks, all `bind=True, max_retries=2`:

1. **`check_trial_expirations`** (daily 8:00 AM UTC) — two-phase state machine:
   - **Phase 1:** every `trialing` org with `trial_ends_at < now` flips to
     `grace_period`, sets `grace_ends_at = trial_ends_at + 7 days`, sends
     `email_service.send_grace_started_email(...)` inline.
   - **Phase 2:** every `grace_period` org with `grace_ends_at < now` flips to
     `trial_expired`, sends the existing `send_trial_expired_email(...)`.
   - Each phase is independent — an org can only transition through one phase
     per tick because `grace_ends_at` is set 7 days in the future.
   - Returns `{moved_to_grace, moved_to_expired}` (was: `{expired_count}`).

2. **`send_trial_reminders`** (daily 8:30 AM UTC) — kept the day-3 heads-up
   only. Day-1 logic moved out into the dunning task. Filters by
   `trial_ends_at.between(now+2.5d, now+3.5d)`.

3. **`send_dunning_reminders`** (daily 8:45 AM UTC, **new**) — urgent dunning:
   - Day-13 of trial: `trial_ends_at.between(now+12h, now+36h)` →
     `send_trial_ending_tomorrow_email(...)`.
   - Day-4 of grace: `grace_ends_at.between(now+2.5d, now+3.5d)` →
     `send_grace_final_warning_email(...)`.

**Helpers extracted (DRY):**
- `_resolve_owner(db, org) -> Optional[User]` — find the active owner. Returns
  `None` for pathological orgs with no active owner; the worker still flips
  state but skips the email.
- `_owner_label(owner) -> str` — picks `first_name`, falls back to
  `full_name`, falls back to `"there"`.

**`app/workers/celery_app.py` (modified at line ~419)**

New beat-schedule entry slots between `send-trial-reminders` and the onboarding
drip:

```python
'send-dunning-reminders': {
    'task': 'send_dunning_reminders',
    'schedule': crontab(hour=8, minute=45),  # Daily at 8:45 AM UTC
    'options': {'expires': 3600}
},
```

**`app/services/email_service.py` (3 new methods, ~300 LOC added)**

Each method follows the existing branded-email pattern (`_eyebrow`,
`_heading`, `_paragraph`, `_clarion_button`, `_email_chrome`). All CTAs route
to **`/saas/settings?tab=billing`** — the *correct* URL after the welcome-
checklist redirect fix lands. The two pre-existing methods
(`send_trial_expiring_email`, `send_trial_expired_email`) still link to the
old `/saas/admin?tab=billing` and will be fixed when the welcome-checklist
PR merges to main; not touching them here to avoid scope creep.

| Method | When | Tier transition |
|---|---|---|
| `send_trial_ending_tomorrow_email(to_email, user_name, org_name)` | Day-13 of trial | trialing → still trialing |
| `send_grace_started_email(to_email, user_name, org_name, grace_days)` | Inline on transition | trialing → grace_period |
| `send_grace_final_warning_email(to_email, user_name, org_name, days_remaining)` | Day-4 of grace | grace_period → still grace_period |

Copy is functional but should get a final pass during PR review (B.6).

---

### B.3 — Access tier resolver ✅

**`app/core/access.py` (new)**

Pure-Python module — no FastAPI / SQLAlchemy / celery dependencies, so it can
be imported anywhere (route handlers, the worker, tests). Owns the
`GRACE_PERIOD_DAYS = 7` constant; `trial_tasks.py` imports it from here, not
the other way around. (Initial draft had the worker as the source of truth,
which transitively pulled celery / sentry into the access module — inverted.)

**Public surface:**

```python
AccessLevel = Literal["full", "banner_only", "read_only", "locked"]
GRACE_PERIOD_DAYS       = 7
GRACE_BANNER_ONLY_DAYS  = 3   # banner_only window (days 0-3 of grace)

def get_subscription_access_level(org, now=None) -> AccessLevel
def get_subscription_access_summary(org, now=None) -> AccessSummary  # TypedDict
def can_write(level) -> bool       # full + banner_only
def is_locked(level) -> bool       # locked only
def meets_minimum(level, minimum) -> bool  # for require_access in B.4
```

**Mapping (drives both API gating and frontend banner):**

| Status | Condition | Tier |
|---|---|---|
| `active` | — | `full` |
| `trialing` | — | `full` |
| `grace_period` | `(now - trial_ends_at).days <= 3` | `banner_only` |
| `grace_period` | `(now - trial_ends_at).days > 3` | `read_only` |
| `grace_period` | `trial_ends_at` is `NULL` (pathological) | `read_only` (conservative) |
| `trial_expired` | — | `locked` |
| `canceled` / `past_due` | — | `locked` |
| Anything else / `None` | — | `locked` (defense in depth — unfamiliar Stripe states fail closed, loud) |

`get_subscription_access_summary` returns `{level, days_until_next_deadline, next_deadline_at}`.
For `trialing` orgs the deadline is `trial_ends_at`; for `grace_period` it's
`grace_ends_at`. Negative deltas clamp to 0 so a UI rendered between expiry
and the worker's next tick doesn't show "−1 days". Active and locked tiers
return `None` for both fields.

`meets_minimum(level, minimum)` lets `require_access` in B.4 express
endpoints declaratively (e.g. `require_access("banner_only")` for write
endpoints — accepts `full` and `banner_only`, blocks `read_only` and
`locked`).

**`tests/test_access_tier.py` (new) — 29 tests, all passing**

Pure unit tests using a `SimpleNamespace` duck-typed Org stub (no DB / no
FastAPI client). Coverage:

- Every status → tier mapping
- The grace boundary (exactly at `GRACE_BANNER_ONLY_DAYS` = `banner_only`,
  one day past = `read_only`)
- Pathological NULL `trial_ends_at` while in grace
- Case-insensitive status matching
- Summary helper for trialing/grace/active/locked + the negative-delta clamp
- Parametrized coverage of `can_write`, `is_locked`, `meets_minimum`

Run with:

```bash
# Standalone harness (project conftest pulls heavy deps not installed locally)
python -c "
import sys, inspect
sys.path.insert(0, '.')
from tests import test_access_tier as t
for name, fn in inspect.getmembers(t, inspect.isfunction):
    if name.startswith('test_') and not inspect.signature(fn).parameters:
        fn()
print('OK')
"

# Or in Docker / CI:
pytest tests/test_access_tier.py -v
```

---

### B.4 — `require_access` FastAPI dependency + route audit ⏳ NEXT

Plan for the next session.

**New dependency** in `app/core/security.py` (or sibling module):

```python
def require_access(min_level: AccessLevel) -> Callable:
    """Returns a dependency that 402s when the org's tier is below min_level.

    Reads tenant context, resolves the org's current tier via
    `get_subscription_access_level`, compares with `meets_minimum`. On
    failure, raises HTTPException(402) with a body that includes the
    current tier and the upgrade URL so the frontend can show the right
    paywall.
    """
```

**Route audit** — apply the dependency to every write endpoint on the SaaS
router. Approach: opt-in per-route, not global, because:
- Write endpoints are a smaller surface than reads → easier to audit.
- A missed exemption on a global filter would lock users out of their own
  settings page.

**Always-exempt endpoints** (no `require_access` decorator):
- `/saas/billing/*` — paying is the way out of `locked`, must remain reachable.
- `/auth/*`, `/saas/login`, `/saas/register`, `/saas/logout`, `/saas/refresh`.
- `/saas/me` and `/saas/profile` reads — frontend needs them to render the
  lockout banner.
- Webhooks (`/webhooks/*`) — provider integrations, not user-driven.

**Audit pass plan:**
1. `grep -nE '@router\.(post|put|patch|delete)' app/routes/saas_*.py` for the
   raw inventory (~ 50 sites estimated).
2. Bucket by feature area — settings, team, invitations, BAA, billing,
   onboarding, OAuth, etc.
3. Apply `require_access("banner_only")` to writes that should pause in
   `read_only`. Skip the always-exempt list above.
4. Lightweight integration test: hit a representative write endpoint with a
   stub-ed org in `read_only` and assert 402 + body shape.

---

### B.4 — Access gating dependency

New FastAPI dependency in `app/core/security.py` (or sibling module):

```python
def require_access(min_level: Literal['banner_only','read_only','full']) -> Callable: ...
```

Apply to write routes (`POST` / `PUT` / `PATCH` / `DELETE`) on the SaaS
router. Read routes get `banner_only` or higher implicitly (they only need
the user to be authenticated). **Always exempt:** `/saas/billing/*`, auth
routes (`/auth/*`, `/saas/login`, `/saas/register`, `/saas/logout`,
`/saas/refresh`), and `/saas/me` (so the frontend can detect lockout state
to render the appropriate UI).

Approach: opt-in per-route via the dependency rather than a global router
filter. Write endpoints are a smaller surface than reads, easier to audit,
and a missed exemption on a global filter would lock users out of their
own settings page.

### B.5 — Frontend banner

`Front_End_UI/clearpath-ui/src/components/saas/SubscriptionStatusBanner.tsx`
(new). Reads `subscription_status`, `trial_ends_at`, `grace_ends_at` from
`saasApi.getProfile()` (already polled by `MissionControl`). Renders one
of four states:

- `trialing` and ≤ 3 days remaining: existing `TrialBanner` keeps handling this.
- `grace_period` days 1–3: amber, "Your trial ended on X. Add billing in the
  next 7 days to keep using Clarion." CTA → `saasApi.createPortalSession()`.
- `grace_period` days 4–7: red, "Final warning — N days until access locks.
  Add billing now to avoid interruption."
- `trial_expired`: red, "Access locked. Add billing to restore your account."
  Banner is the only thing visible when access tier is `locked`.

Mount via `topBanners` in `MissionControl` (`SaaSDashboard`) and via a small
`<SaaSGlobalBanners>` shim at the top of non-shell SaaS pages. CTA reuses
`saasApi.createPortalSession()` already in the codebase.

### B.6 — Email templates

Three new methods on `EmailService`:

- `send_trial_ending_tomorrow_email(org)` — day 13 dunning.
- `send_grace_started_email(org)` — sent inline when worker transitions org to grace_period.
- `send_grace_final_warning_email(org)` — day 4 of grace.

Inline f-strings, same pattern as existing trial reminders. Templates need
copy review in the PR.

---

## Open questions

- **Read-only enforcement scope.** "Read-only" means HTTP 402 on writes. But
  some endpoints have side effects on read paths (e.g. anything that lazily
  syncs / bumps a `last_seen_at`). Audit the SaaS router for these before
  applying the dependency, or accept that read paths can mutate
  `last_seen_at`-style metadata.

- **Banner dismissal in `banner_only` tier.** Plan calls for "persistent" —
  not user-dismissable. Confirm with design before shipping; users sometimes
  dismiss-and-forget. If dismissable, store dismissal in localStorage with
  a 24h cooldown so it reappears.

- **Stripe state reconciliation.** When a user pays via the portal,
  Stripe's webhook flips `subscription_status` to `active`. Need to verify
  the existing webhook handler also clears `grace_ends_at` so a future
  trial expiration doesn't see a stale grace-end date.

---

## Files to touch — current vs remaining

### Done (uncommitted on this branch)

| File | Status | Notes |
|---|---|---|
| `alembic/versions/161_organization_grace_period.py` | new | B.1 — chains off `160_meta_form_created_time` |
| `app/models/sqlalchemy_models.py` | modified | B.1 — `grace_ends_at` + comment refresh on `subscription_status` |
| `app/workers/trial_tasks.py` | full rewrite | B.2 — 2-phase state machine + dunning task |
| `app/workers/celery_app.py` | modified | B.2 — `send-dunning-reminders` beat entry |
| `app/services/email_service.py` | modified | B.2 — 3 new send methods |
| `app/core/access.py` | new | B.3 — tier resolver, `GRACE_PERIOD_DAYS`, `meets_minimum` |
| `tests/test_access_tier.py` | new | B.3 — 29 tests, all passing |

### Remaining

| File | Sub-task | Notes |
|---|---|---|
| `app/core/security.py` (or sibling) | B.4 | `require_access(min_level)` dependency |
| `app/routes/saas_*.py` | B.4 | Apply dependency to writes — opt-in, not global |
| `app/routes/saas_billing_api.py` | B.4 | Verify Stripe webhook clears `grace_ends_at` on reactivation |
| `Front_End_UI/clearpath-ui/src/components/saas/SubscriptionStatusBanner.tsx` | B.5 | New banner consuming `/saas/me` + access-summary fields |
| `Front_End_UI/clearpath-ui/src/components/saas/SaaSGlobalBanners.tsx` | B.5 | Wrapper for non-shell SaaS pages |
| `Front_End_UI/clearpath-ui/src/pages/saas/SaaSDashboard.tsx` | B.5 | Wire banner into `topBanners` slot |
| `Front_End_UI/clearpath-ui/src/pages/saas/Saas*.tsx` | B.5 | Non-shell pages mount `SaaSGlobalBanners` |
| `app/services/email_service.py` | B.6 | Copy review pass on the 3 new templates |

**LOC progress:** ~330 done (migration ~30, model ~10, worker ~210, beat ~5,
emails ~140, access ~190, tests ~210), ~270 remaining (dependency ~40,
route audit + integration test ~80, frontend banner ~150).

---

## How to resume in a fresh session

The plan is the contract — start by re-reading this doc top to bottom.
Sub-tasks B.1–B.3 are described in detail above with files + line ranges;
B.4 has its plan inlined under its heading.

**Sanity-check current branch state:**

```bash
git status                   # should show 4 modified + 4 untracked (incl. session notes)
git log --oneline -3         # tip should still be f22700b9 (no commits yet)
python -m py_compile \
  app/core/access.py \
  app/workers/trial_tasks.py \
  app/workers/celery_app.py \
  app/services/email_service.py \
  app/models/sqlalchemy_models.py \
  alembic/versions/161_organization_grace_period.py
# Run the access-tier tests via the standalone harness in B.3 above.
```

**Then start B.4** by inventorying the SaaS write endpoints:

```bash
grep -nE '@router\.(post|put|patch|delete)' app/routes/saas_*.py | wc -l
grep -nE '@router\.(post|put|patch|delete)' app/routes/saas_*.py
```

Bucket by feature area, draft `require_access`, apply per-route, write one
integration test.

---

## What's deferred

- **Branch C (SES SEND adapter + provider switch).** Independent; can land before, after, or alongside Branch B.
- **Stripe multi-tier pricing** — still parked.
- **Self-serve plan upgrade/downgrade UI** — still parked.
- **Suppression-list management UI.** Already-built bounce pipeline auto-suppresses; no manual unblock UI yet.

---

## Migration chain note

Verified on 2026-05-04 — chain head was `160_meta_form_created_time`. New
migration `161_organization_grace_period` chains off `160` and is now in
the working tree. If a parallel feature branch lands its own `161_*` before
this PR merges, rebase and renumber as needed (the alembic-version-overwrite
hazard from CPTS doesn't apply here since this is a single-codebase branch).

## Layering notes

- `app/core/access.py` is intentionally dependency-free (no FastAPI / DB /
  celery imports) so it can be imported by route handlers, the worker,
  tests, and any future job without dragging in heavier subsystems. This
  is why `GRACE_PERIOD_DAYS` lives in `access.py`, not `trial_tasks.py`.

- The 3 new email methods all link to `/saas/settings?tab=billing`. The two
  pre-existing trial emails on `main` still link to `/saas/admin?tab=billing`
  — that route currently redirects (dropping the tab query) and is fixed
  by the welcome-checklist redirect PR on `fix/welcome-checklist-settings-and-tour-cleanup`.
  When that PR merges, the existing emails will also start routing correctly.
  Not patching them here to avoid scope-creep onto an unrelated branch.

- The two-phase state machine in `check_trial_expirations` was split into
  separate queries rather than a single CASE-based update so the inline
  email sends can be ordered with the state flips. Phase 1 sends
  `send_grace_started_email` *before* commit; Phase 2 sends
  `send_trial_expired_email` *before* commit. Email sends are wrapped in
  try/except — a failed email logs and continues; the state flip still
  commits so the state machine stays monotonic.
