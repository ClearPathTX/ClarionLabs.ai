# ClearPath ML Analytics

> **Production-ready marketing analytics platform powered by AI, machine learning, and real-time data analytics for behavioral health facilities.**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19+-blue.svg)](https://react.dev)
[![Python](https://img.shields.io/badge/Python-3.9+-yellow.svg)](https://www.python.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14+-blue.svg)](https://www.postgresql.org)
[![Docker](https://img.shields.io/badge/Docker-Ready-blue.svg)](https://www.docker.com)

---

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [Quick Start](#quick-start)
- [Architecture](#architecture)
- [Installation](#installation)
- [Configuration](#configuration)
- [API Documentation](#api-documentation)
- [Deployment](#deployment)
- [Project Structure](#project-structure)
- [Development](#development)
- [Development Workflow & Deployment](#development-workflow--deployment)
- [Testing](#testing)

---

## Overview

**ClearPath ML Analytics** is a comprehensive, enterprise-grade marketing analytics platform specifically designed for behavioral health facilities to optimize their Google Ads campaigns and manage leads effectively. The platform combines cutting-edge AI (Anthropic Claude), machine learning (XGBoost + LightGBM), and real-time analytics to provide actionable insights and automate marketing workflows.

### What Makes ClearPath Unique?

- **AI-Powered Insights**: Natural language interface powered by Anthropic Claude for querying campaign data and generating insights
- **ML Call Prediction**: XGBoost and LightGBM models predict call probability and volume with 75-85% accuracy
- **Complete CRM**: Full lead lifecycle management with 303 leads and 504 call records
- **Content Generation**: AI-powered blog posts and Google Ads copy generation
- **Real-Time Analytics**: Track 19 campaigns with 120+ days of historical data
- **Dual-Database Architecture**: Separate marketing and application databases for optimal performance
- **Production-Ready**: Full Docker deployment with Nginx, Redis, Celery, and PostgreSQL

### Project Scale

- **40+ Python files** (~15,000 lines of backend code)
- **85 API endpoints** across 13 route modules
- **15 database models** spanning 2 PostgreSQL databases
- **14 React pages** with TypeScript
- **10 major feature areas** from AI insights to CRM management

---

## Key Features

### 1. AI Marketing Analyst

Natural language query interface powered by Anthropic Claude that understands marketing questions and provides data-driven insights.

**Example Queries:**
- "What worked and didn't work to generate calls last week?"
- "Compare Forward Recovery vs Wellness Haven for September"
- "Which keywords are wasting money?"
- "Show top 5 performing campaigns by ROAS"

### 2. CRM Lead Management

Complete lead lifecycle tracking with campaign attribution and call history.

- **303 leads** tracked across full lifecycle
- **504 calls** with transcripts and demographics
- Lead status workflow: New → Contacted → VOB → Qualified → Admitted
- Campaign attribution via GCLID linking

### 3. Call Analysis & ML Optimization

Machine learning models predict call performance and provide optimization recommendations.

- **XGBoost Classifier**: Call probability prediction (AUC: 0.75-0.85)
- **LightGBM Regressor**: Call volume forecasting (MAE: 1.5-2.5 calls)
- Conversions are the #1 predictor of calls (correlation: 0.44)
- "Near me" keywords generate 3-5x more calls
- Phrase match generates 80% more calls than exact match

### 4. AI Content Generation

- **Blog Posts**: SEO-optimized content creation with style matching
- **Google Ads**: Headlines, descriptions, and sitelinks generation

### 5. Campaign Analytics Dashboard

Real-time performance metrics and KPI tracking across 19 campaigns.

### 6. Database Explorer

Self-service data exploration tool with SQL-free interface.

### 7. Notification & Alert System

Proactive campaign monitoring with customizable alerts.

### 8. Data Validation & Quality

Automated data quality checks with A-F grading.

---

## Technology Stack

### Backend
- **FastAPI** 0.115+ - Modern async Python web framework
- **SQLAlchemy** 2.0+ - ORM with dual-database support
- **Alembic** 1.15+ - Database migrations
- **Pydantic** 2.11+ - Data validation

### AI & Machine Learning
- **Anthropic Claude** - LLM for insights and content generation
- **XGBoost** 2.0+ - Call probability classification
- **LightGBM** 4.0+ - Call volume regression
- **Scikit-learn** 1.3+ - Feature engineering

### Frontend
- **React** 19+ with **TypeScript**
- **Vite** - Build tool and dev server

### Infrastructure
- **AWS ECS Fargate** - Container orchestration (cluster: `clearpath-prod`)
- **PostgreSQL** 14+ (AWS RDS)
- **Redis** 7+ - Caching and task queue (AWS ElastiCache)
- **Docker** & **Docker Compose** (local dev) / **ECS Fargate** (production)
- **Nginx** - Reverse proxy (ALB + nginx sidecar in ECS)
- **Celery** 5.3+ - Distributed task queue
- **AWS ALB** - Application Load Balancer with ACM SSL

---

## Quick Start

### Prerequisites

- Python 3.9+
- Node.js 18+
- Docker & Docker Compose
- PostgreSQL 14+ (or use Docker)
- Redis 7+ (or use Docker)

### Docker Quick Start (Recommended)

```bash
# 1. Clone repository
git clone https://github.com/yourusername/clearpath-ml-analytics.git
cd clearpath-ml-analytics

# 2. Set up environment
cp .env.example .env
# Edit .env with your credentials

# 3. Pre-create the ML model subdirs (see "ML model dir" below for why).
mkdir -p models/call_prediction models/lead_prediction models/metadata

# 4. Start all services
docker-compose up -d

# 5. Access the application
# Frontend: http://localhost:3001
# Backend API: http://localhost:8000
# API Docs: http://localhost:8000/docs
```

#### ML model dir (`./models/`) — required for Celery worker to boot

`docker-compose.yml` bind-mounts `./models` into the container at
`/app/models`. The Celery worker writes ML model artifacts here. If the
host dir (or its `call_prediction`, `lead_prediction`, `metadata`
subdirs) doesn't exist before the first `docker-compose up`, Docker
creates them as `root` and the container's non-root `appuser` (uid 1000)
can't write to them. `app/ml/model_versioning.py` will log a warning but
keep the worker alive (a regression-tested behaviour — it used to crash
the whole worker on import). To avoid the warning entirely, pre-create
the dirs with `mkdir -p models/{call_prediction,lead_prediction,metadata}`
as shown above.

### Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Create databases
python create_app_database.py

# Run migrations
alembic upgrade head

# Start backend
uvicorn app.main:app --reload

# Start frontend (in another terminal)
cd Front_End_UI/clearpath-ui
npm install
npm run dev
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Client Browser                           │
│                    (React TypeScript)                           │
└─────────────────────────────────────────────────────────────────┘
                               ↓
┌─────────────────────────────────────────────────────────────────┐
│                    Nginx Reverse Proxy                          │
│              Port 80/443 → Backend/Frontend                     │
└─────────────────────────────────────────────────────────────────┘
          ↓ /api/*                      ↓ /*
    ┌──────────────────┐         ┌──────────────────┐
    │   FastAPI        │         │   Frontend       │
    │   Backend        │         │   React SPA      │
    │   85 Endpoints   │         │   14 Pages       │
    └──────────────────┘         └──────────────────┘
            ↓
┌─────────────────────────────────────────────────────────────────┐
│                   Backend Services Layer                        │
│  Query Parser  │  Data Fetcher  │  LLM Service  │  ML Models   │
└─────────────────────────────────────────────────────────────────┘
            ↓
┌─────────────────────────────────────────────────────────────────┐
│                     Database Layer                              │
│   Marketing DB (clarion_postgres)  │  App DB (clearpath_app_db)│
│   PostgreSQL on AWS RDS            │  PostgreSQL on AWS RDS     │
└─────────────────────────────────────────────────────────────────┘
```

---

## Installation

### Environment Variables

Create `.env` file with the following:

```env
# Database (Marketing Data)
DATABASE_HOST=your-rds-endpoint.amazonaws.com
DATABASE_PORT=5432
DATABASE_NAME=clarion_postgres
DATABASE_USER=your-username
DATABASE_PASSWORD=your-password

# Database (Application Data)
APP_DATABASE_HOST=your-app-rds-endpoint.amazonaws.com
APP_DATABASE_PORT=5432
APP_DATABASE_NAME=clearpath_app_db
APP_DATABASE_USER=your-username
APP_DATABASE_PASSWORD=your-password

# Anthropic API
ANTHROPIC_API_KEY=sk-ant-api03-...

# JWT Secret
SECRET_KEY=your-secret-key-here

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
```

### Initialize Databases

```bash
# Create application database tables
python create_app_database.py

# Run migrations
alembic upgrade head

# Create a test user
python create_test_user.py
```

---

## Configuration

### Database Configuration

Two databases are used:

1. **clarion_postgres** (Marketing Data)
   - Google Ads data, Keyword performance, Call tracking, CRM leads

2. **clearpath_app_db** (Application Data)
   - User accounts, Conversations, Notifications, Alerts

---

## API Documentation

### Interactive API Docs

Once the backend is running, visit:
- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

### Key Endpoints

**Authentication:**
- `POST /auth/register` - User registration
- `POST /auth/login` - User login
- `GET /auth/me` - Get current user

**Analytics:**
- `GET /analytics/kpis` - KPI dashboard
- `GET /analytics/campaigns` - Campaign list
- `GET /analytics/campaigns/{id}/details` - Campaign details

**CRM:**
- `GET /crm/leads` - Lead list
- `GET /crm/leads/{id}` - Lead detail
- `GET /crm/calls` - Call list

**AI Insights:**
- `POST /llm/insights` - Generate insights
- `POST /llm/chat` - Chat with AI assistant

**Call Analysis:**
- `POST /call-analysis/analyze` - Analyze calls
- `POST /call-analysis/recommendations` - Get ML recommendations

---

## Deployment

### Docker Deployment

**Development:**
```bash
docker-compose up -d
```

**Production:**
```bash
docker-compose -f docker-compose.prod.yml up -d
```

### AWS ECS Deployment (Production)

Production runs on **AWS ECS Fargate** cluster `clearpath-prod`. Always deploy using `scripts/deploy-ecs.sh` — never invoke `aws ecs update-service` directly.

#### Step 1 — Authenticate to AWS

**Option A: AWS SSO (preferred)**
```bash
aws sso login --profile AdministratorAccess-101248947959
# Follow the browser prompt to complete login
```

**Option B: Default IAM profile (fallback if SSO is broken)**
The `default` profile in `~/.aws/credentials` holds the `github-actions-clarion-ecs-deployer` IAM user key.
It has ECR push + ECS update-service permissions and works without SSO:
```bash
AWS_PROFILE=default ./scripts/deploy-ecs.sh --env production --service backend
```

#### Step 2 — Deploy

```bash
# Deploy everything to production (builds + pushes Docker image + updates ECS)
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production

# Deploy only the backend (fastest for Python-only changes)
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service backend

# Skip Docker build — just force a new ECS deployment with the existing image
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --skip-build

# Deploy and wait for ECS tasks to stabilize before returning
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --wait
```

---

## Project Structure

```
clearpath-ml-analytics/
├── app/                      # Backend (15,000+ lines)
│   ├── routes/              # API endpoints (13 files, 85 endpoints)
│   ├── llm/                 # LLM integration
│   ├── ml/                  # ML models
│   ├── services/            # Business logic services
│   └── models/              # Database models (15 models)
├── Front_End_UI/            # React frontend (14 pages)
│   └── clearpath-ui/       # Vite + React + TypeScript app
├── scripts/                 # Organized utility scripts
│   ├── deployment/         # Deployment & service scripts
│   ├── setup/              # Setup scripts
│   ├── data/               # Data processing scripts
│   ├── ml/                 # ML training scripts
│   ├── debug/              # Debugging utilities
│   ├── queries/            # Database query scripts
│   └── validation/         # Test & validation scripts
├── tests/                   # All test files (35+ tests)
├── docs/                    # Documentation
│   ├── deployment/         # Deployment guides
│   ├── guides/             # Feature & setup guides
│   ├── ml-v1/              # ML model documentation
│   └── *.md                # Feature docs (ML feedback loop, Fireflies, etc.)
├── data/                    # Data files (CSVs, samples, test media)
├── migrations/              # SQL migration files
├── alembic/                 # Alembic database migrations
├── nginx/                   # Nginx configuration
├── models/                  # ML model artifacts
├── logs/                    # Application logs
├── features/                # Feature specifications
├── docker-compose.yml       # Docker development stack
└── docker-compose.prod.yml  # Docker production stack
```

See [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) for complete structure.

---

## Development

### Code Style

```bash
# Format Python code
black app/

# Lint
flake8 app/

# Type check
mypy app/
```

### Database Migrations

```bash
# Create migration
alembic revision --autogenerate -m "Add new table"

# Apply migration
alembic upgrade head
```

---

## Development Workflow & Deployment

> **CRITICAL**: Follow this workflow to prevent deployment conflicts between developers.

### The Problem We're Solving

When multiple developers deploy directly from their feature branches to AWS, changes get overwritten. Developer A deploys their branch, then Developer B deploys their branch, overwriting A's changes. This breaks features and causes production issues.

### The Rules

1. **NEVER deploy directly from a feature branch to production**
2. **ALL changes must be merged to `main` before deploying**
3. **ALWAYS pull the latest `main` before deploying**

### Standard Workflow

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  Work on        │     │  Push & Create  │     │  Merge PR       │     │  Deploy to      │
│  feature branch │ ──▶ │  Pull Request   │ ──▶ │  to main        │ ──▶ │  ECS Fargate    │
└─────────────────┘     └─────────────────┘     └─────────────────┘     └─────────────────┘
```

### Step-by-Step Process

**1. Create and work on your feature branch:**
```bash
git checkout main
git pull origin main
git checkout -b feature/your-feature-name
# Make your changes...
git add .
git commit -m "Add your feature"
git push origin feature/your-feature-name
```

**2. Create a Pull Request on GitHub:**
- Go to GitHub repository
- Click "New Pull Request"
- Select your feature branch → main
- Review changes and create PR

**3. Merge the PR:**
- Review the changes (self-approve for small teams if needed)
- Click "Merge pull request"
- Delete the feature branch (optional)

**4. Deploy from main (ECS Fargate):**
```bash
git checkout main
git pull origin main

# Authenticate (SSO preferred; use default profile if SSO is broken — see Deployment section)
aws sso login --profile AdministratorAccess-101248947959

# Build, push to ECR, and update ECS
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service backend
```

### Before Every Deployment

Always run these checks:
```bash
# 1. Make sure you're on main
git branch --show-current  # Should output: main

# 2. Pull latest changes
git pull origin main

# 3. Check for any uncommitted changes
git status  # Should be clean

# 4. Authenticate
aws sso login --profile AdministratorAccess-101248947959
# If SSO fails: AWS_PROFILE=default works for ECR + ECS deploy (IAM key in ~/.aws/credentials)

# 5. Deploy backend only (or omit --service to deploy everything)
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --service backend
```

### Live Call Coach — CTM Webhook URLs

CTM webhook validation is **enabled in production**. The CTM dashboard webhook URLs must include `?secret=<CTM_WEBHOOK_SECRET>` or all incoming webhooks will return 403.

In the CTM dashboard, set:
- **Call Start webhook:** `https://api.clarionlabs.ai/live-coach/webhook/call-start?secret=<CTM_WEBHOOK_SECRET>`
- **Call End webhook:** `https://api.clarionlabs.ai/live-coach/webhook/call-end?secret=<CTM_WEBHOOK_SECRET>`
- **Post-call transcription (post_back_url):** `https://api.clarionlabs.ai/live-coach/webhook/transcription?secret=<CTM_WEBHOOK_SECRET>`

The secret value is in `.env` under `CTM_WEBHOOK_SECRET`.

---

### Common Mistakes to Avoid

| ❌ DON'T | ✅ DO |
|----------|-------|
| Deploy from feature branch | Deploy from main only |
| Deploy without pulling | Always `git pull origin main` first |
| Skip the PR process | Create PR even for small changes |
| Deploy without checking branch | Run `git branch` before deploying |
| Use `aws ecs update-service` directly | Use `./scripts/deploy-ecs.sh` |

### Emergency Hotfix Process

If you need to fix production urgently:
```bash
git checkout main
git pull origin main
git checkout -b hotfix/fix-description
# Make minimal fix
git add .
git commit -m "Hotfix: description"
git push origin hotfix/fix-description
# Create PR, merge immediately, then deploy from main
```

---

## Testing

```bash
# Run all tests
pytest tests/

# Test database connection
python scripts/validation/test_db_connection.py

# Test API endpoints
python scripts/validation/test_analyst_query.py
```

---

## Data Scale

- **19 campaigns** tracked
- **303 leads** in CRM
- **504 calls** with transcripts
- **84,620+ keyword performance rows**
- **120+ days** of historical data

---

## Security

- JWT Authentication (7-day expiration)
- Bcrypt password hashing
- HTTPS/SSL in production
- CORS restricted to allowed origins
- SQL injection protection via SQLAlchemy ORM

---

## Support

- **Documentation**: See `docs/` directory
- **API Docs**: http://localhost:8000/docs
- **Project Map**: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md)

---

**Last Updated:** 2026-03-25
**Version:** 1.5
**Status:** Production on AWS ECS Fargate (cluster: `clearpath-prod`)
