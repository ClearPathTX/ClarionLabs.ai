# ClarionLabs.ai — CLAUDE.md

## Project Overview
Enterprise marketing analytics platform for **behavioral health facilities**. Combines AI (Claude), ML (XGBoost/LightGBM), and real-time analytics to optimize Google Ads and Meta Ads campaigns while managing leads through a full CRM + auto-dialer system.

**Multi-tenant SaaS** — Organizations are the top-level tenant. PostgreSQL Row-Level Security (RLS) enforces data isolation at the DB layer.

---

## Architecture: Three Codebases, One Database

ClarionLabs.ai is ONE of THREE codebases that share the same Postgres database (`clarion_postgres`) and same Redis instance (`clearpath-redis`).

| Codebase | Owns | Celery Workers |
|---|---|---|
| **ClarionLabs.ai** (this repo) | API, frontend, AI Analyst, CRM, Auto Dialer, SMS, LLM | Health checks, queue depth, insight digests, learning quality, call embeddings, Mac Mini polling |
| **CPTS Backend** | Google Ads sync, GA4 sync, Salesforce sync, CTM sync, OAuth for those 4 services | All data sync workers for Google Ads, GA4, Salesforce, CTM |
| **Meta Ads Pipeline** | Meta Ads sync (campaigns, ad sets, ads, creatives, insights) | All Meta Ads sync workers |

### CRITICAL: Do NOT Create Data Sync Workers Here

**NEVER create Celery workers in this repo that sync data from Google Ads, GA4, Salesforce, CTM, or Meta Ads.** Those belong in CPTS Backend or Meta Ads Pipeline. If data appears stale, the fix is in those codebases, not here.

This repo's Celery workers handle: connection health checks, queue depth CloudWatch metrics, insight digest generation, learning quality tasks, call notes embedding, Mac Mini polling, meta leads lightweight sync, and meta sync health monitoring.

See `docs/EXTERNAL_WORKERS.md` for detailed summaries of what external workers do (tables, schedules, queries, credentials).

### Auth Architecture
- ClarionLabs.ai issues JWTs; CPTS validates them with shared `SAAS_JWT_SECRET`
- CPTS owns OAuth for Google Ads, GA4, Salesforce, CTM
- ClarionLabs.ai owns OAuth for Meta Ads

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI 0.115, SQLAlchemy 2.0, Pydantic 2, Alembic |
| Frontend | React 19 + TypeScript, Vite, Tailwind CSS + DaisyUI, Recharts |
| Database | PostgreSQL 14+ (AWS RDS), pgvector for embeddings |
| Queue | Celery 5.3 + Redis (broker + result backend) |
| AI | Anthropic Claude (`claude-sonnet-4-5-20250929` default) |
| ML | XGBoost, LightGBM, scikit-learn |
| Infra | Docker, AWS ECS Fargate, Redis, S3, SES, CloudWatch |

---

## Database & Migrations

- **Single database**: `clarion_postgres` — shared by all three codebases
- **Staging database**: `clarion_postgres_staging` on same RDS instance
- **This repo OWNS the migration chain**: Migrations are created **only in ClarionLabs.ai**. CPTS Backend and Meta Ads Pipeline no longer create or affect migrations — they do not touch `alembic_version` or `alembic/versions/`. Treat this repo as the single source of truth for the schema chain. (Historical fallback: if you ever see `alembic_version` drift to an unexpected revision, fix via ECS task — `UPDATE alembic_version SET version_num = '<our_revision>'`, then `alembic upgrade head` — but this should no longer happen now that ownership is consolidated here.)
- **Always check existing migrations** before creating new ones: `ls alembic/versions/`
- **Always make migrations idempotent**: Use `if table_name not in existing_tables` checks
- **Connection pool**: pool_size=5, max_overflow=10, pool_pre_ping=True
- **ORM**: SQLAlchemy 2.0, ALL models in `app/models/sqlalchemy_models.py` — never create new model files
- **Multi-tenancy**: PostgreSQL RLS via `app_user` role. Use `get_db()` dependency — it handles RLS activation.

### Running Migrations

**Do NOT run migrations locally** — local Python 3.9 can't import the codebase and `.env` password has special chars that break the URI.

```bash
# Production — via ECS one-off task (must override both containers)
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","alembic","upgrade","head"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2

# Local — via Docker
docker exec clearpath-backend python -m alembic upgrade head
```

---

## Deployment

### Branch & Release Discipline (READ FIRST)

The most common deploy incidents on this team come from **deploying the wrong branch** or **merging a stale branch**. These rules are mandatory.

#### Deploy ONLY from `main`

- **A deployment may only be run from `main`.** Never deploy from a feature branch — `deploy-ecs.sh` builds whatever is in your working tree, so deploying off a branch ships un-reviewed, un-merged code to prod.
- "On `main`" means all three of these, not just the branch name:
  - `git branch --show-current` → `main`
  - `git status` → clean (no uncommitted changes)
  - `git pull` done → local `main` is current with `origin/main` (a stale local `main` is the same bug as deploying a branch)
- **Agent behavior:** if asked to deploy when NOT on a clean, current `main`, do **not** run the deploy. Warn clearly, state exactly why, and give the corrective steps below. Only proceed after the user explicitly confirms. (Applies to staging and production.)

If you're not on a clean, current `main`, the fix is to **merge your work in properly first**:

```bash
git checkout main
git pull origin main          # get current main
git checkout <your-branch>
git merge main                # update branch FROM main, resolve conflicts locally
# ...resolve conflicts, re-run migration-chain check (below), test...
git push                      # push the updated branch
# open a PR → review → merge into main
git checkout main && git pull origin main   # now you're current; THEN deploy
```

#### Merging a branch: pre-PR checklist

Before opening a PR to `main`:

1. **Update your branch from `main` first** — `git merge main` into your feature branch (merge, not rebase, for any branch that's been pushed/shared; rebase is fine only for a purely-local unshared branch). Resolve conflicts **locally**, not in the PR.
2. **Check the migration chain / alembic versions.** `main` may have gained migrations your branch never saw. After merging `main` in:
   - List revisions: `ls alembic/versions/` and confirm there's a **single linear head** — no two revisions sharing the same `down_revision` (that's a branched/forked chain and `alembic upgrade head` will fail or skip).
   - If `main` added a migration after your branch diverged, **re-parent your migration's `down_revision`** to chain off main's new head — don't leave it pointing at the old one.
   - Verify: `docker exec clearpath-backend python -m alembic heads` should show exactly one head; `alembic history` should show your revision chaining off main's latest.
3. **Run the test + tsc + build gate** (see the verification gates elsewhere in this file) on the merged result, not on your pre-merge branch.
4. Open the PR, get review, merge. **Delete the branch after merge** so nobody deploys from a stale copy later.
5. No force-pushing or rebasing shared/pushed branches.

#### Release order when a merge adds migrations

Migrations are **baked into the Docker image** (`alembic/versions/` ships with `app/`). The ECS one-off migration task runs against **whatever image the task definition points at** — so you **cannot** run a new migration before the new image is built and pushed (the old running image doesn't contain your revision; you'd get "Can't locate revision").

Correct sequence (additive/idempotent migrations — the default per our migration convention):

1. **Build & push the new image** — `deploy-ecs.sh` builds, pushes to ECR, and updates the task definition.
2. **Run `alembic upgrade head`** via the ECS one-off task (see Running Migrations below) — it now uses the new task-def revision, so your new migration is present.
3. **Let the rolled service finish** — it serves against the migrated schema. (Use `--skip-build` on the deploy call if you already built in step 1.)

Because our migrations are additive + idempotent, a new column existing before code uses it is harmless, and re-running is safe. **Exception:** destructive/renaming changes (dropping a column the old code still reads) need the expand/contract two-deploy dance — flag these explicitly; don't run them as a normal release.

### AWS SSO Authentication

Authenticate before any AWS operations:
```bash
aws sso login --profile AdministratorAccess-101248947959
```
All AWS CLI commands need `AWS_PROFILE=AdministratorAccess-101248947959`.

### Deploy Script

Use `scripts/deploy-ecs.sh` for ALL deployments:
```bash
# Deploy everything to production
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production

# Deploy everything to staging
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env staging

# Deploy only backend
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service backend

# Deploy only celery
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service celery

# Skip build, just force new ECS deployment
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --skip-build

# Wait for services to stabilize after deploy
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --wait
```

### Infrastructure Details

- **ECS Fargate** on `clearpath-prod` cluster — NOT EC2
- **Non-root containers** — cannot `apt-get install` in running containers
- **nginx sidecar**: `nginx/nginx-ecs.conf` for ECS (API-only, backend at 127.0.0.1:8000). `nginx/nginx.conf` for local docker-compose (has frontend upstream). Do NOT confuse them.
- **5 task definitions** share the same Secrets Manager secret (`clearpath/prod/env`): ClarionLabs backend, celery worker, celery beat + Meta Pipeline worker, beat. When adding env vars, update ALL FIVE + Secrets Manager.
- **Frontend**: React SPA deployed to S3 + CloudFront (NOT ECS). Prod: `clearpath-frontend-prod` → CloudFront `E1LWSDOK3PHD72`. Staging: `clarionlabs-frontend-staging` → CloudFront `E2UMW7QS1UDH23`.
- **Redis isolation**: ClarionLabs prod=DB 0, staging=DB 1, Meta Pipeline=DB 2
- **One-off ECS tasks**: Subnets `subnet-089b98fccbc590247`, `subnet-08d4c54a342129324`. SG `sg-093af133e442f1a78`.

---

## Code Conventions

### Route Structure
- **Flat route files**: `app/routes/some_api.py` — imported in `main.py`
- **Modular route packages**: `app/routes/auto_dialer/`, `app/routes/crm/` — export routers via `__init__.py`, imported separately in `main.py`

### Standards
- **Logging**: Always `from loguru import logger` — never `print()`
- **Async**: Route handlers are `async def`. Services may be sync or async.
- **Services**: Business logic in `app/services/` — keep routes thin
- **LLM calls**: Use patterns in `app/llm/` — don't make raw Anthropic calls in routes
- **Error handling**: Raise `HTTPException` with appropriate status codes in routes
- **Env vars**: All config from `app/core/config.py` Settings class — never hardcode

### Common Gotchas
- **FastAPI empty path bug**: `@router.post("")` causes `FastAPIError`. Always use `@router.post("/")`.
- **IAM task role for S3**: `s3_meta_media.py` uses default credential chain (IAM task role in ECS, env vars locally). Do NOT add explicit AWS keys.
- **Docker needs `area_code_to_state_mapping.py` in root**: Copied from `scripts/` for the Docker build.
- **Linter may revert changes**: The project has a formatter that can revert edits. Always verify after rebuild.
- **RLS must be activated** before querying org-scoped tables — `get_db()` handles this automatically. Don't bypass it.
- **Celery and FastAPI share models** — use separate sessions in Celery tasks, not the request-scoped one.

---

## Removed Code — Do NOT Restore

These were intentionally deleted:
- `025_add_organization_model` migration (multi-tenancy attempt)
- `SaaSOrganization`, `SaaSOrganizationMember`, `OrganizationRole` from `saas_models.py`
- `saas_organization_api` from `main.py`
- Flat route files renamed to `.old`: `crm_api`, `prospector_api`, `website_builder_api`, `ben_api`, `auto_dialer_api`

---

## Testing

- Tests in `tests/` at project root, named `test_<feature>.py`
- **SQLite in-memory** for tests — not Postgres. Type wrappers handle incompatibilities.
- Test fixtures (users, orgs, tokens) in `tests/conftest.py`
- Two organizations with separate admin users created per test session for tenant isolation
- Use `pytest` with `unittest.mock.patch` and `MagicMock` for mocking
- Mock external services (Claude API, DB sessions, Redis) — never call real APIs in tests
- For Celery tasks: mock `SessionLocal`, internal helpers, and external clients
- For LLM/insight tests: mock `claude_service.generate_insight()` and data fetcher methods
- For FastAPI routes: use `TestClient` from `starlette.testclient`
- Don't import `app.core.config` settings that require real env vars without mocking

```bash
pytest tests/                          # All tests
pytest tests/test_auto_dialer.py       # Single file
pytest tests/ --cov=app                # With coverage
```

---

## Key Files

| File | Why It Matters |
|---|---|
| `app/main.py` | All route registration, startup hooks |
| `app/models/sqlalchemy_models.py` | Every DB table — read before any DB work |
| `app/db/session.py` | `get_db()` dependency, RLS activation, pool config |
| `app/core/config.py` | All env vars and settings |
| `app/core/security.py` | Auth dependencies — import from here |
| `app/workers/celery_app.py` | Celery config, beat schedule, task discovery |
| `tests/conftest.py` | All shared test fixtures |
| `scripts/deploy-ecs.sh` | Deploy to ECS — always use this |

---

## Dev Commands

```bash
# Backend
uvicorn app.main:app --reload                  # Dev server (port 8000)

# Frontend
cd Front_End_UI/clearpath-ui && npm run dev    # Dev server (port 5173)

# Docker (local dev)
docker-compose up -d
docker-compose down

# Celery Workers
celery -A app.workers.celery_app worker --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info

# Rebuild local clearpath-celery image after pulling new task modules
# (the worker bakes its task list at image build, so adding/renaming a
# task module in app/workers/ without a rebuild produces silent
# "task X is dead!" findings that are actually "the local image just
# doesn't have it." Hit this 13 times during the Epic 11 audit.)
docker-compose build celery celery-beat
docker-compose up -d celery celery-beat
```

---

## Multi-Phase Epic Workflow

Pattern proven across Epic 01 (AI Analyst Polish — Phases 0-4). Use when an
epic has multiple parallelizable phases that share a codebase area, especially
when each phase decomposes into a substrate + parallel feature tracks.

### Branch model

```
main
 └── feature/<epic>-integration   ← all phases land here for staging tests
      ├── feature/<epic>-phase1
      │    ├── (track A — substrate, sequential first)
      │    ├── (track B — feature, parallel)
      │    └── (track C — feature, parallel)
      ├── feature/<epic>-phase2
      └── feature/<epic>-phase3
```

- Each phase gets its own branch off the integration branch's HEAD baseline
- Each track within a phase runs in an **isolated git worktree** so the
  user's main checkout HEAD never moves
- Substrate track lands first; feature tracks run in parallel agents off
  the substrate's commit
- Per-phase merges into integration are usually fast-forward or trivial
  "keep both" conflicts when tracks are properly scoped

### Track decomposition

A typical phase decomposes into 2-3 tracks:

- **Substrate track (A)** — backend lib, schema migration, the typed API
  that other tracks consume. Lands first. Owned by the orchestrator (me),
  not delegated to a sub-agent, because it's the integration contract.
- **Feature track(s) (B, C)** — depend on A's API but are independent of
  each other. Can run in parallel via spawned sub-agents.

Run a Plan agent before fanning out to validate the decomposition. The
Plan agent catches unrealistic parallelism (e.g. "this isn't really two
tracks, it's one track in a trench coat") before you spend the dispatch
cost.

### Spawning track agents

When dispatching a track agent in a worktree:

- Set `isolation: "worktree"` on the Agent tool call
- The agent's prompt **must** include:
  - Files YOU OWN (write list)
  - Files DO NOT TOUCH (no-write list — wider than feels necessary)
  - The substrate API contract (function signatures the agent codes against)
  - "Operational notes" explaining the worktree base + commit instructions

**Worktree-base bug** (recurring): `isolation: "worktree"` sometimes spawns
the agent off a stale master-ish commit instead of the spawning branch's
HEAD. Verify in the agent's first action with `git log -1 --oneline` and
have it `git reset --hard <expected-commit>` if wrong. Cost two real merge
disasters in Phase 1 and Phase 4.

### Merge order within a phase

Substrate (A) merges into the phase branch first. Then feature tracks
(B, C, ...) merge in. Per-track conflicts are usually small "keep both"
splices on:

- `block_schemas.py` (BlockType enum, payload classes, Block union)
- `block_adapters.py` (different functions in the same file)
- `analyst_api.py` system prompt assembly (use the `_assemble_system_prompt`
  orchestrator pattern so tracks splice via single-line additions)
- `conversation_api.py` Pydantic schemas (additive fields)
- `analyst-v3.css` (per-phase sections, never overlapping selectors)
- TS type files mirroring the Python schemas

### Per-phase verification gate

Before merging a phase into the integration branch, run inside the worktree:

```bash
# Backend — phase tests + regression on prior phases
docker exec -w /app clearpath-backend python -m pytest \
  tests/test_<phase>_*.py tests/test_<prior_phase>_*.py --no-header -q

# Frontend — both checks; npm run build (tsc -b) catches strict
# exhaustiveness issues that npx tsc --noEmit misses
cd Front_End_UI/clearpath-ui && npx tsc --noEmit
cd Front_End_UI/clearpath-ui && npm run build

# Migration chain — verify the new revision chains off the previous head
docker exec -w /app clearpath-backend python -c \
  "import importlib.util; ..."
```

### Migration coordination

- Idempotent migrations only — `ADD COLUMN IF NOT EXISTS`, `CREATE TABLE
  IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`. (This repo owns the chain;
  idempotency still matters for safe re-runs and staging/prod parity.)
- HNSW / CONCURRENTLY index creation runs OUTSIDE the Alembic transaction:
  call `op.execute("COMMIT")` first, then the `CREATE INDEX CONCURRENTLY`.
  Match the `m=16, ef_construction=64` parameters used by migration 028
  for cross-source recall consistency.
- Chain new migrations off the most recent revision in the integration
  branch's history, not off main. Two parallel phases adding migrations
  must coordinate revision numbers — pick non-colliding integers and
  document the chain order.

### Common gotchas (real ones we hit)

- **Conftest fixture gaps**: when a new model has FK to a table not in
  `tests/conftest.py`'s `_TEST_TABLES`, INSERTs fail under SQLite even
  if the FK is nullable. Add the referenced table to `_TEST_TABLES`
  preserving FK ordering. Phase 1 / Phase 3 both hit this on `Project`,
  `PinnedArtifact`, `ProjectMemory`.
- **pgvector under SQLite**: add a `compiles(_PgVector, "sqlite")` shim
  in conftest that returns `"TEXT"`. The same pattern works for TSVECTOR.
- **`tsc --noEmit` vs `tsc -b`**: the latter (used by `npm run build`)
  is stricter. It catches `Record<BlockType, T>` exhaustiveness gaps when
  a new BlockType is added but the map isn't extended. Always run both.
- **Encoding mojibake when manipulating files via PowerShell**: the
  default encoding round-trips UTF-8 em-dashes/bullets through CP-1252,
  producing `â€"` byte sequences. Use Python with explicit
  `encoding='utf-8', newline='\n'` for any file slice/concat work.
- **`docker cp` from a worktree**: the local backend container bind-mounts
  the parent repo's `app/` directory, not the worktree's. Sync with
  `docker cp .claude/worktrees/<name>/app/<file> clearpath-backend:/app/app/<file>`
  before running tests in the container.
- **Pre-existing test failures on parent commits**: 3 tests in
  `tests/test_analyst_api.py::TestAgenticSystemPrompt` plus
  `TestToolIntegration::test_tool_definitions_accessible` and 13 in
  `tests/test_analyst_tools.py` were already failing on `a8e646d` before
  any phase work. Don't let them masquerade as new regressions — verify
  on the parent commit first when something looks broken.
- **Agent scope drift**: agents tend to make defensible-but-wider edits
  than the prompt allows (e.g. adding optional kwargs to functions
  outside the YOU-OWN list). Always read the agent's "things to know"
  report carefully — the surprises hide there.

### Documenting deferred scope

When a phase defers an item to a future phase, **post a comment to the
future phase's ClickUp ticket** before merging the current phase. The
comment should describe the deferred work, the reuse hooks already
wired, and a rough effort estimate. Ticket comments survive the chat
session and travel with the work.

### Pattern B (post-split parent restore)

If multiple phases were initially built commingled on a single branch
and need to be split into separate branches:

1. Snapshot the full pre-split state as a recovery branch
   (`wip/pre-split-snapshot-YYYY-MM-DD`)
2. Build per-phase branches off the same baseline using
   `git checkout <snapshot> -- <files>` for each phase's files
3. For shared multi-phase files, hand-write per-phase versions starting
   from the HEAD baseline plus only that phase's hunks
4. Bring non-phase work back to the parent via Pattern B: `git checkout
   <snapshot> -- .`, then `git restore --source=<head> --staged --worktree
   -- <phase-file>` to wipe each phase file back to baseline, leaving
   only unrelated work as a single commit

---

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- ALWAYS read graphify-out/GRAPH_REPORT.md before reading any source files, running grep/glob searches, or answering codebase questions. The graph is your primary map of the codebase.
- IF graphify-out/wiki/index.md EXISTS, navigate it instead of reading raw files
- For cross-module "how does X relate to Y" questions, prefer `graphify query "<question>"`, `graphify path "<A>" "<B>"`, or `graphify explain "<concept>"` over grep — these traverse the graph's EXTRACTED + INFERRED edges instead of scanning files
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
