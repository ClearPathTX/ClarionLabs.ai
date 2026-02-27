# ClarionLabs.ai — CLAUDE.md

## Project Overview
Enterprise marketing analytics platform for **behavioral health facilities**. Combines AI (Claude), ML (XGBoost/LightGBM), and real-time analytics to optimize Google Ads and Meta Ads campaigns while managing leads through a full CRM + auto-dialer system.

**Multi-tenant SaaS** — Organizations are the top-level tenant. PostgreSQL Row-Level Security (RLS) enforces data isolation at the DB layer.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI 0.115, SQLAlchemy 2.0, Pydantic 2, Alembic |
| Frontend | React 19 + TypeScript, Vite, Tailwind CSS + DaisyUI, Recharts |
| Database | PostgreSQL 14+ (AWS RDS), pgvector for embeddings |
| Queue | Celery 5.3 + Redis (broker + result backend) |
| AI | Anthropic Claude (`claude-sonnet-4-5-20250929` default), OpenAI (voice only) |
| ML | XGBoost, LightGBM, scikit-learn, MLflow |
| Infra | Docker, AWS ECS Fargate, Redis, S3, SES, CloudWatch |
| Key Libs | loguru (logging), tenacity (retries), bcrypt, python-jose (JWT), Fernet (encryption) |

---

## Directory Structure

```
app/
├── main.py              # FastAPI init, 46 route modules registered here
├── routes/              # 83 route files — {feature}_api.py naming
├── models/
│   └── sqlalchemy_models.py   # ALL DB models (3,753 lines, 50+ tables)
├── services/            # Business logic (auto_dialer_service.py is largest at 201KB)
├── llm/                 # Claude integrations, context builders, fetchers/, RAG
├── ml/                  # XGBoost/LightGBM models (call prediction, lead quality, etc.)
├── workers/             # 26 Celery task files
├── core/
│   ├── config.py        # 100+ env vars (Settings class)
│   ├── security.py      # JWT, bcrypt, auth dependencies
│   ├── tenant.py        # Multi-tenancy RLS context
│   └── encryption.py    # Fernet encryption for OAuth tokens
├── db/
│   └── session.py       # SQLAlchemy session, get_db(), RLS activation
├── integrations/        # External API clients
├── schemas/             # Pydantic response schemas
└── middleware/          # AuthStateMiddleware, ActivityTrackingMiddleware

alembic/versions/        # 70 migrations — latest: 057_merge_all_heads.py
Front_End_UI/clearpath-ui/  # React app (src/pages/, src/components/, src/services/)
tests/                   # 81 pytest files — conftest.py uses SQLite in-memory DB
scripts/                 # 50+ utility/deploy/ML training scripts
models/                  # ML model artifacts (not to be confused with app/models/)
```

---

## Dev Commands

```bash
# Backend
pip install -r requirements.txt
alembic upgrade head                           # Apply migrations
uvicorn app.main:app --reload                  # Dev server (port 8000)

# Frontend
cd Front_End_UI/clearpath-ui
npm install
npm run dev                                    # Dev server (port 5173)
npm run build                                  # Production build
npm run lint                                   # ESLint

# Testing
pytest tests/                                  # All tests
pytest tests/test_auto_dialer.py              # Single file
pytest tests/ --cov=app                        # Coverage

# Code Quality (Python)
black app/                                     # Format
flake8 app/                                    # Lint
mypy app/                                      # Type check

# Database Migrations
alembic revision --autogenerate -m "description"
alembic upgrade head

# Celery Workers
celery -A app.workers.celery_app worker --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info   # Scheduler

# Docker (local dev)
docker-compose up -d
docker-compose down

# Deployment
scripts/deploy-ecs.sh                          # Deploy to AWS ECS
```

---

## Database Conventions

- **ORM**: SQLAlchemy 2.0, all models in `app/models/sqlalchemy_models.py`
- **Tables**: `snake_case` | **Columns**: `snake_case` | **PKs**: `id` (mostly integers, some UUIDs)
- **Multi-tenancy**: PostgreSQL RLS via `app_user` role. Sessions activated via `activate_rls()` in `db/session.py`. Always use `get_db()` dependency in routes.
- **Migrations**: Alembic only — never modify the DB schema manually
- **Connection pool**: pool_size=20, max_overflow=30, pool_pre_ping=True
- **Tests use SQLite in-memory** — not PostgreSQL. Type compatibility wrappers in `conftest.py`.

### Key Models
- `User`, `Organization`, `OrganizationMember` — Auth/tenant hierarchy
- `CRMEnhancement` — Leads with GCLID tracking
- `GoogleAdsData`, `MetaCampaign`, `MetaAd` — Ad platform data
- `Call`, `CallNote`, `CallTranscript` — Call management
- `AutoDialerLead` — Power dialer queue
- `Conversation`, `Message` — Chat/messaging
- `RevokedToken` — JWT revocation table

---

## Auth & Security

- **JWT (HS256)**: 7-day expiry, includes `jti` for revocation. Use `get_current_user()` dependency.
- **Roles**: `admin`, `client`, `clearpath_employee`. Use role-specific dependencies: `get_current_admin_user()`, etc.
- **Token revocation**: On logout, `jti` added to `revoked_tokens` table. Checked on every request.
- **Passwords**: bcrypt via `get_password_hash()` / `verify_password()`.
- **OAuth tokens** (Google, Meta): Encrypted at rest with Fernet via `oauth_token_service.py`.
- **Webhook auth**: `verify_zapier_webhook()`, `verify_salesforce_webhook()` — check headers/secrets.
- **API keys**: Legacy system-to-system auth via `X-API-Key` header.
- `SECRET_KEY` must be 32+ chars in production.

---

## Code Conventions

- **Logging**: Always `from loguru import logger` — never use `print()`.
- **Async**: Route handlers are `async def`. Services may be sync or async.
- **Route files**: `{feature}_api.py` pattern in `app/routes/`.
- **Services**: Business logic lives in `app/services/` — keep routes thin.
- **LLM calls**: Use patterns in `app/llm/` — don't make raw Anthropic calls in routes.
- **Error handling**: Raise `HTTPException` with appropriate status codes in routes.
- **Env vars**: All config comes from `app/core/config.py` Settings class — never hardcode.
- **No print statements** — use loguru.

---

## Key Files to Know

| File | Why It Matters |
|---|---|
| `app/main.py` | All route registration, startup hooks |
| `app/models/sqlalchemy_models.py` | Every DB table — read this before any DB work |
| `app/db/session.py` | `get_db()` dependency, RLS activation, pool config |
| `app/core/config.py` | All env vars and settings |
| `app/core/security.py` | Auth dependencies — import from here |
| `app/llm/insights_generator.py` | Main Claude integration point |
| `app/workers/celery_app.py` | Celery config, task discovery |
| `tests/conftest.py` | All shared test fixtures |
| `.env.example` | Full env var reference |

---

## Integrations

| Service | Library / Notes |
|---|---|
| **Anthropic Claude** | `anthropic==0.40.0` — model: `claude-sonnet-4-5-20250929` |
| **Google Ads** | `google-ads==29.1.0` — `app/services/google_ads_service.py` |
| **Meta Ads** | `httpx` (direct API) — `app/routes/meta_api.py`, `meta_analyst_api.py` |
| **Twilio** | `twilio==9.4.0` — HIPAA-compliant, requires BAA |
| **OpenAI** | `openai==1.58.1` — real-time voice only |
| **Fireflies.ai** | Custom HTTP — `app/services/fireflies_service.py` |
| **ElevenLabs** | `elevenlabs==1.50.0` — voice synthesis in auto-dialer |
| **Stripe** | `stripe==7.0.0` — SaaS billing |
| **AWS** | S3, RDS, ECS, SES, ElastiCache, CloudWatch |

---

## Testing Notes

- Tests use **SQLite in-memory** — not Postgres. Type wrappers handle incompatibilities.
- Test fixtures (users, orgs, tokens) defined in `tests/conftest.py`.
- Two organizations with separate admin users are created per test session for tenant isolation.
- Don't import `app.core.config` settings that require real env vars without mocking.

---

## Environment

- **Python**: 3.11–3.13 (3.11 in Docker)
- **Node**: 18+ for frontend
- **Database**: PostgreSQL 14+ (local dev can use Docker)
- **Required env vars**: `POSTGRES_*`, `SECRET_KEY`, `ANTHROPIC_API_KEY`, `REDIS_URL`
- **ENVIRONMENT**: Set to `development` locally, `production` on ECS
- **HIPAA note**: Twilio recording requires S3 bucket (`CALL_RECORDINGS_S3_BUCKET`) and signed BAA

---

## Common Gotchas

1. **RLS must be activated** before querying org-scoped tables — `get_db()` handles this automatically when `user_id` is in scope. Don't bypass it.
2. **All models are in one file** (`sqlalchemy_models.py`) — import from there, don't create new model files.
3. **Meta Ads uses token-only connect** (recent refactor) — token exchange happens at connect time, multi-account via auto-discovery.
4. **JSONB schema validation** (current branch) — Meta Ads actions/conversions use JSONB with validation.
5. **Auto-dialer session recovery** runs on startup in `app/main.py`.
6. **Celery and FastAPI share models** — be careful with session scoping in Celery tasks (use separate sessions, not the request-scoped one).
7. **57 is the latest migration** (`057_merge_all_heads.py`) — always check `alembic heads` before creating new migrations.
