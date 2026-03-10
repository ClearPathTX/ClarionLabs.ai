# ClearPath ML Analytics - Complete Project Map

## 📋 Table of Contents
- [Overview](#overview)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Backend Application](#backend-application)
- [Frontend Application](#frontend-application)
- [Database Schema](#database-schema)
- [Features](#features)
- [Scripts & Utilities](#scripts--utilities)
- [Deployment](#deployment)
- [Quick Reference](#quick-reference)

---

## Overview

ClearPath ML Analytics is a comprehensive, production-ready marketing analytics platform that combines advanced AI/LLM capabilities, machine learning, real-time data analytics, and comprehensive CRM functionality to help behavioral health facilities optimize their Google Ads campaigns and lead management.

**Key Capabilities:**
- AI-powered marketing insights using Anthropic Claude
- ML-based call prediction and optimization (XGBoost + LightGBM)
- Complete CRM with lead tracking and call management
- Natural language query interface for campaign analytics
- AI content generation (blog posts, Google Ads copy)
- Real-time performance dashboards
- Database explorer and data validation tools

**Project Scale:**
- 40+ Python backend files (~15,000 lines)
- 85+ API endpoints across 13 route files
- 15 database models spanning 2 PostgreSQL databases
- 14 React frontend pages with TypeScript
- Full Docker deployment with Nginx reverse proxy

---

## Architecture

### System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                        Client Browser                           │
│                    (React TypeScript)                           │
│                    14 Pages, 8 Services                         │
└─────────────────────────────────────────────────────────────────┘
                               ↓
┌─────────────────────────────────────────────────────────────────┐
│                    Nginx Reverse Proxy                          │
│         SSL Termination + Security Headers + Gzip               │
│              Port 80/443 → Backend/Frontend                     │
└─────────────────────────────────────────────────────────────────┘
          ↓ /api/*                      ↓ /*
    ┌──────────────────┐         ┌──────────────────┐
    │   FastAPI        │         │   Frontend       │
    │   Backend        │         │   React SPA      │
    │   Port 8000      │         │   Port 3001      │
    │   85 Endpoints   │         │   Nginx Served   │
    └──────────────────┘         └──────────────────┘
            ↓
┌─────────────────────────────────────────────────────────────────┐
│                   Backend Services Layer                        │
├─────────────────────────────────────────────────────────────────┤
│ Query Parser   │ Data Fetcher  │ LLM Service │ ML Models       │
│ (NLP)          │ (Multi-table) │ (Claude)    │ (XGB/LightGBM)  │
│ 637 lines      │ 1,381 lines   │ 528 lines   │ 790 lines       │
└─────────────────────────────────────────────────────────────────┘
            ↓
┌─────────────────────────────────────────────────────────────────┐
│                     Database Layer                              │
├──────────────────────────────┬──────────────────────────────────┤
│   Marketing DB               │   Application DB                 │
│   (clarion_postgres)         │   (clearpath_app_db)             │
│   PostgreSQL on AWS RDS      │   PostgreSQL on AWS RDS          │
├──────────────────────────────┼──────────────────────────────────┤
│ • AdGroupPerformance              │ • User                           │
│ • KeywordPerformance         │ • Conversation                   │
│ • CallLevelData (504 calls)  │ • Message                        │
│ • CRMEnhancement (303 leads) │ • Notification                   │
│ • CampaignPerformance        │ • CampaignAlert                  │
│ • AdGroupPerformance         │ • UserEmailPreference            │
│ • AdsPerformance             │                                  │
│ • SearchTermPerformance      │                                  │
│ • ConversionAction           │                                  │
│ + 6 more tables              │                                  │
└──────────────────────────────┴──────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                     External Services                           │
├─────────────────────────────────────────────────────────────────┤
│ Redis (6379)     │ Celery Workers │ MLflow (5000)               │
│ • Cache          │ • Email tasks  │ • Experiment tracking       │
│ • Task queue     │ • Notifications│ • Model versioning          │
│ • Session store  │ • ML training  │ • Performance monitoring    │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                    Third-Party APIs                             │
├─────────────────────────────────────────────────────────────────┤
│ Anthropic Claude  │ SMTP (Email)  │ Google Ads API (Future)     │
│ • Content gen     │ • Alerts      │ • Campaign management       │
│ • Insights        │ • Digests     │ • Automated bidding         │
└─────────────────────────────────────────────────────────────────┘
```

### Data Flow

```
User Query → Query Parser → Data Fetcher → LLM Service → Response
                 ↓              ↓             ↓
            [NLP Extract]  [Multi-table]  [Claude API]
                 ↓              ↓             ↓
            Dates, Metrics   SQL Queries   Context Builder
            Campaigns        Aggregation   Insight Generation
            Dimensions       Filtering     Recommendations
```

---

## Technology Stack

### Backend Framework
- **FastAPI** 0.115+ - Modern async web framework
- **Uvicorn** 0.34+ - ASGI server
- **SQLAlchemy** 2.0+ - ORM with async support
- **Alembic** 1.15+ - Database migrations
- **Pydantic** 2.11+ - Data validation

### AI & Machine Learning
- **Anthropic Claude** - LLM for insights and generation
- **XGBoost** 2.0+ - Call probability classification
- **LightGBM** 4.0+ - Call volume regression
- **Scikit-learn** 1.3+ - Preprocessing, metrics
- **Pandas** 2.0+ - Data manipulation
- **NumPy** 1.24+ - Numerical computing

### Frontend
- **React** 18+ - UI framework
- **TypeScript** - Type safety
- **Vite** - Build tool and dev server
- **React Router** - Client-side routing

### Database & Caching
- **PostgreSQL** 14+ - Primary database (AWS RDS)
- **Redis** 7+ - Caching and task queue
- **psycopg2** 2.9+ - PostgreSQL adapter

### Task Processing
- **Celery** 5.3+ - Distributed task queue
- **Redis** - Message broker for Celery

### Deployment & Infrastructure
- **Docker** - Containerization
- **Docker Compose** - Multi-container orchestration
- **Nginx** - Reverse proxy, SSL termination
- **AWS RDS** - Managed PostgreSQL
- **MLflow** 2.10+ - ML experiment tracking

### Security & Authentication
- **python-jose** 3.3+ - JWT tokens
- **Passlib** 1.7+ - Password hashing (bcrypt)
- **python-dotenv** 1.1+ - Environment management

### Development Tools
- **Poetry** 1.8.3 - Dependency management
- **Pytest** 8.3+ - Testing framework
- **Black** 25.1+ - Code formatting
- **Flake8** 7.2+ - Linting
- **MyPy** 1.15+ - Type checking

---

## Project Structure

```
clearpath-ml-analytics/
├── app/                           # Main FastAPI application (15,000+ lines)
│   ├── main.py                   # FastAPI app, router registration, CORS (156 lines)
│   ├── core/                     # Core configuration
│   │   ├── config.py            # Dual DB config, API keys, JWT (117 lines)
│   │   ├── security.py          # Auth, password hashing, permissions
│   │   └── task_manager.py      # Celery orchestration (376 lines)
│   ├── db/                       # Database layer
│   │   └── session.py           # SQLAlchemy engines & sessions
│   ├── models/                   # Database models
│   │   └── sqlalchemy_models.py # 15 models (User, AdGroupPerformance, etc.) (483 lines)
│   ├── routes/                   # API endpoints (13 files, 7,784 lines, 85 endpoints)
│   │   ├── analytics_api.py     # Campaign analytics, KPIs (1,258 lines)
│   │   ├── crm_api.py           # Lead/call CRM (838 lines)
│   │   ├── call_analysis_api.py # ML call analysis (424 lines)
│   │   ├── llm_api.py           # AI insights & chat (556 lines)
│   │   ├── googleads_api.py     # AI ad copy generation (970 lines)
│   │   ├── blogpost_api.py      # AI blog generation (927 lines)
│   │   ├── database_explorer.py # DB exploration (835 lines)
│   │   ├── notification_api.py  # Notifications & alerts (702 lines)
│   │   ├── conversation_api.py  # Chat history (440 lines)
│   │   ├── auth_api.py          # Auth endpoints (320 lines)
│   │   ├── data_validation.py   # Data quality (259 lines)
│   │   ├── data_api.py          # General data (152 lines)
│   │   └── ml_api.py            # ML endpoints (102 lines)
│   ├── llm/                      # LLM integration (3,277 lines)
│   │   ├── llm_service.py       # Claude API client (528 lines)
│   │   ├── query_parser.py      # NLP query parsing (637 lines)
│   │   ├── data_fetcher.py      # Multi-table queries (1,381 lines)
│   │   ├── insights_generator.py # Insight generation (734 lines)
│   │   └── prompts.py           # System prompts (7,017 lines)
│   ├── ml/                       # Machine learning
│   │   └── call_prediction.py   # XGBoost + LightGBM models (790 lines)
│   ├── services/                 # Business logic
│   │   └── email_service.py     # Email/SMTP integration (371 lines)
│   └── utils/                    # Utilities
│       └── data_validator.py    # Data validation (466 lines)
│
├── Front_End_UI/clearpath-ui/    # React frontend application
│   ├── src/
│   │   ├── pages/               # React pages (14 total)
│   │   │   ├── Dashboard.tsx    # Main analytics dashboard
│   │   │   ├── CRM.tsx          # CRM lead list
│   │   │   ├── CRMDashboard.tsx # CRM analytics
│   │   │   ├── LeadDetail.tsx   # Individual lead view
│   │   │   ├── Analyst.tsx      # AI chat analyst
│   │   │   ├── Database.tsx     # Database explorer
│   │   │   ├── BlogpostJournalist.tsx # Blog generation
│   │   │   ├── GoogleAdsGenerator.tsx # Ads generation
│   │   │   ├── Home.tsx         # Landing page
│   │   │   ├── Login.tsx        # User login
│   │   │   ├── ClientLogin.tsx  # Client portal login
│   │   │   ├── ClientDashboard.tsx # Client dashboard
│   │   │   ├── CampaignDetail.tsx # Campaign detail
│   │   │   └── Settings.tsx     # User settings
│   │   ├── services/            # API clients (8 services)
│   │   │   ├── analyticsApi.ts  # Analytics API calls
│   │   │   ├── crmApi.ts        # CRM API calls
│   │   │   ├── callAnalysisApi.ts # Call analysis API
│   │   │   ├── llmApi.ts        # LLM API calls
│   │   │   ├── authApi.ts       # Auth API calls
│   │   │   ├── conversationApi.ts # Conversation API
│   │   │   ├── databaseApi.ts   # Database API
│   │   │   └── notificationApi.ts # Notification API
│   │   ├── components/          # UI components (4 custom)
│   │   ├── config.ts            # API URL configuration
│   │   └── App.tsx              # Main app routing
│   ├── package.json             # NPM dependencies
│   └── vite.config.ts           # Vite configuration
│
├── 1stML/                        # ML implementation package
│   ├── call_prediction.py       # ML models (XGBoost + LightGBM)
│   ├── call_analysis_api.py     # ML API endpoints
│   ├── train_call_prediction_model.py # Training script
│   ├── README.md                # Quick start guide
│   ├── MASTER_PLAN.md           # ML overview
│   ├── IMPLEMENTATION_GUIDE.md  # Step-by-step guide
│   ├── API_USAGE_EXAMPLES.md    # Code examples
│   └── docs/
│       └── ML_CALL_PREDICTION_ANALYSIS.md # Data insights
│
├── features/                     # Feature documentation & prototypes
│   ├── ai-marketing-analyst/    # AI analyst specs
│   ├── analytics-dashboard/     # Dashboard specs
│   ├── anthropic-api-llm/       # LLM integration guide
│   ├── blogpost-journalist/     # Blog generation examples
│   ├── conversion-probability-predictor/ # ML predictor
│   ├── database-explorer/       # DB explorer specs
│   └── googleads-generator/     # Ads generation specs
│
├── scripts/                      # Organized utility scripts
│   ├── deployment/              # Deployment & service scripts (9 files)
│   │   ├── deploy-to-aws-complete.sh  # Full AWS deployment
│   │   ├── deploy-nginx.sh             # Nginx config updates
│   │   ├── verify_deployment.sh        # Post-deployment checks
│   │   ├── start_services.sh           # Start Docker services
│   │   ├── restart_services.sh         # Restart services
│   │   ├── stop_services.sh            # Stop services
│   │   ├── test-docker-local.sh        # Local Docker tests
│   │   └── verify_backup.sh            # Backup verification
│   ├── setup/                   # Setup & initialization scripts
│   │   └── setup_ml_learning.sh
│   ├── data/                    # Data processing & exploration (4 files)
│   │   ├── check_crm_data.py
│   │   ├── check_data_availability.py
│   │   ├── enable_ml_learning.py
│   │   └── explore_call_data.py
│   ├── debug/                   # Debugging utilities (6 files)
│   ├── queries/                 # Database queries (6 files)
│   ├── validation/              # Testing & validation (8 files)
│   └── ml/                      # ML training scripts
│       └── train_ml_full_history.py
│
├── data/                         # Data files
│   └── samples/                 # Sample data
│       └── sample_keywords.csv
│
├── models/                       # Trained ML models
│   └── call_prediction/         # Saved model files (.pkl)
│
├── docs/                         # Documentation (15+ files)
│   ├── DOCKER_QUICKSTART.md
│   ├── DATABASE_SETUP_GUIDE.md
│   ├── AWS_DEPLOYMENT_GUIDE.md
│   ├── PRODUCTION_DEPLOYMENT_GUIDE.md
│   ├── CAMPAIGN_ALERTS_INTEGRATION.md
│   ├── API_DATABASE_MAPPING.md
│   └── ... (9 more)
│
├── alembic/                      # Database migrations
│   ├── versions/                # Migration files
│   │   └── 001_add_user_authentication.py
│   └── alembic.ini              # Alembic config
│
├── nginx/                        # Nginx configuration
│   ├── nginx.conf               # Reverse proxy config
│   └── ssl/                     # SSL certificates
│
├── logs/                         # Application logs
├── Test/                         # Test files
├── venv/                         # Python virtual environment
│
├── docker-compose.yml           # Development Docker stack
├── docker-compose.prod.yml      # Production Docker stack
├── Dockerfile                   # Backend Docker image
├── Dockerfile.celery            # Celery worker image
├── pyproject.toml               # Poetry configuration
├── requirements.txt             # Python dependencies
├── .env.example                 # Example environment vars
├── README.md                    # Project overview
├── PROJECT_MAP.md               # This file
├── DEPLOYMENT_GUIDE.md          # Deployment instructions
├── AWS_QUICKSTART.md            # AWS deployment guide
├── PRODUCTION_READY_SUMMARY.md  # Production checklist
├── CRM_APP_PLAN.md              # CRM feature plan
│
└── Configuration & root scripts
    ├── docker-compose.yml       # Development Docker stack
    ├── docker-compose.prod.yml  # Production Docker stack
    ├── Dockerfile               # Backend image
    ├── Dockerfile.celery        # Celery worker image
    ├── pyproject.toml           # Poetry configuration
    ├── requirements.txt         # Python dependencies
    ├── .env.example             # Environment template
    ├── alembic.ini              # Alembic config
    └── clearpath-ml-analytics.code-workspace # VSCode workspace
```

---

## Backend Application

### Main Entry Point

**[app/main.py](app/main.py)** (156 lines)
- FastAPI application initialization
- CORS middleware configuration (allowed origins from config)
- 13 router registrations (85 total endpoints)
- Health check endpoint: `GET /`
- Database connectivity validation on startup

### Core Configuration

**[app/core/config.py](app/core/config.py)** (117 lines)
- **Dual Database Configuration:**
  - `clarion_postgres` - Marketing data (Google Ads, keywords, calls, CRM)
  - `clearpath_app_db` - Application data (users, conversations, notifications)
- Anthropic API configuration (model: claude-sonnet-4-5)
- JWT settings (7-day token expiration)
- Email/SMTP configuration
- Redis/Celery configuration
- Environment-based settings (dev/prod)

**[app/core/security.py](app/core/security.py)**
- JWT token generation and validation
- Bcrypt password hashing (72-byte limit)
- API key authentication
- Role-based access control (admin/client)
- Campaign-level permission filtering
- Current user dependency injection

**[app/core/task_manager.py](app/core/task_manager.py)** (376 lines)
- Celery application configuration
- Task scheduling and orchestration
- Background job management
- Task status tracking

### Database Layer

**[app/db/session.py](app/db/session.py)**
- SQLAlchemy engine creation for both databases
- Session management with dependency injection:
  - `get_marketing_db()` - Marketing database session
  - `get_app_db()` - Application database session
- Connection pooling configuration
- SSL/TLS connection support

### API Routes (13 files, 7,784 lines, 85 endpoints)

**[app/routes/analytics_api.py](app/routes/analytics_api.py)** (1,258 lines)
- `GET /analytics/facilities` - List facilities/customers
- `GET /analytics/kpis` - KPI dashboard (leads, VOB, admissions, cost/conv, ROAS)
- `GET /analytics/campaigns` - Campaign list with performance
- `GET /analytics/campaigns/{campaign_id}/details` - Campaign detail
- `GET /analytics/timeseries` - Time-series performance data

**[app/routes/crm_api.py](app/routes/crm_api.py)** (838 lines)
- `GET /crm/leads` - Lead list with filtering (status, VOB, admission)
- `GET /crm/leads/{lead_id}` - Lead detail view
- `GET /crm/leads/{lead_id}/calls` - Calls for specific lead
- `PATCH /crm/leads/{lead_id}/status` - Update lead status
- `GET /crm/calls` - Call list
- `GET /crm/calls/{call_id}` - Call detail
- `GET /crm/analytics/overview` - CRM analytics overview
- `GET /crm/analytics/funnel` - Conversion funnel metrics
- `GET /crm/analytics/campaigns` - Campaign ROI analysis
- `GET /crm/filters/*` - Status/source/outcome filters

**[app/routes/call_analysis_api.py](app/routes/call_analysis_api.py)** (424 lines)
- `POST /call-analysis/chat` - Chat about call performance
- `POST /call-analysis/analyze` - Analyze calls for period
- `POST /call-analysis/recommendations` - Get ML recommendations
- `POST /call-analysis/model-info` - Model performance metrics

**[app/routes/llm_api.py](app/routes/llm_api.py)** (556 lines)
- `POST /llm/insights` - Generate insights from natural language
- `POST /llm/insights/stream` - Streaming insights (SSE)
- `POST /llm/analyze/campaign` - Campaign analysis
- `POST /llm/analyze/keywords` - Keyword analysis
- `POST /llm/compare` - Campaign comparison
- `POST /llm/chat` - Chat with AI assistant
- `POST /llm/chat/stream` - Streaming chat responses

**[app/routes/googleads_api.py](app/routes/googleads_api.py)** (970 lines)
- `POST /googleads/generate-landing-page` - Landing page generation
- `POST /googleads/generate-headlines` - Ad headline generation
- `POST /googleads/generate-descriptions` - Ad description generation
- `POST /googleads/generate-sitelinks` - Sitelink generation
- `POST /googleads/generate-callouts` - Callout generation

**[app/routes/blogpost_api.py](app/routes/blogpost_api.py)** (927 lines)
- `POST /blogpost/generate` - Generate blog post
- `POST /blogpost/generate-stream` - Streaming blog generation

**[app/routes/database_explorer.py](app/routes/database_explorer.py)** (835 lines)
- `GET /database/tables` - List all database tables
- `GET /database/tables/{table_name}` - Query table data
- `GET /database/tables/{table_name}/schema` - Table schema
- `GET /database/tables/{table_name}/metadata` - Table metadata
- `GET /database/tables/{table_name}/row/{row_id}` - Get specific row
- `GET /database/tables/{table_name}/export` - Export table to CSV

**[app/routes/notification_api.py](app/routes/notification_api.py)** (702 lines)
- `GET /notifications` - Get user notifications
- `PATCH /notifications/{id}/read` - Mark notification as read
- `DELETE /notifications/{id}` - Delete notification
- `GET /notifications/stats` - Notification statistics
- `GET /notifications/alerts` - Campaign alerts
- `POST /notifications/alerts` - Create campaign alert
- `PATCH /notifications/alerts/{id}` - Update alert

**[app/routes/conversation_api.py](app/routes/conversation_api.py)** (440 lines)
- `GET /conversations` - List conversations
- `POST /conversations` - Create conversation
- `GET /conversations/{id}` - Get conversation
- `PATCH /conversations/{id}` - Update conversation
- `DELETE /conversations/{id}` - Delete conversation
- `POST /conversations/{id}/messages` - Add message

**[app/routes/auth_api.py](app/routes/auth_api.py)** (320 lines)
- `POST /auth/register` - User registration
- `POST /auth/login` - User login (returns JWT)
- `POST /auth/logout` - User logout
- `POST /auth/change-password` - Change password
- `GET /auth/me` - Get current user info
- `PATCH /auth/me` - Update user profile
- `DELETE /auth/me` - Delete user account

**[app/routes/data_validation.py](app/routes/data_validation.py)** (259 lines)
- `GET /validation/tables/{table_name}/metadata` - Table metadata
- `POST /validation/validate-metrics` - Cross-validate metrics
- `GET /validation/validate-campaign/{campaign_name}` - Campaign validation
- `POST /validation/verify-aggregation` - Verify aggregation results
- `GET /validation/data-quality-report` - Data quality report (A-F grade)

**[app/routes/data_api.py](app/routes/data_api.py)** (152 lines)
- General data endpoints

**[app/routes/ml_api.py](app/routes/ml_api.py)** (102 lines)
- `POST /ml/train` - Train ML model
- `POST /ml/predict` - Make predictions

### LLM Integration

**[app/llm/llm_service.py](app/llm/llm_service.py)** (528 lines)
- Anthropic Claude API client wrapper
- Conversation context management
- Streaming response handling (Server-Sent Events)
- Error handling and retry logic
- Token usage tracking

**[app/llm/query_parser.py](app/llm/query_parser.py)** (637 lines)
- **Natural Language Parsing:**
  - Date range extraction (relative: "last week", absolute: "2024-01-15", month: "September")
  - Metric detection (conversions, cost, ROAS, CTR, impressions, clicks, etc.)
  - Campaign/facility name extraction
  - Dimension detection (state, city, ZIP, keyword, outcome, day of week)
  - Comparison patterns (top N, greater than, less than)
  - Report type detection (summary, trend, comparison, detail)

**[app/llm/data_fetcher.py](app/llm/data_fetcher.py)** (1,381 lines)
- **Intelligent Table Selection** based on query context
- **Multi-table Queries** from 4 active tables:
  1. AdGroupPerformance - Campaign metrics, ROAS, conversions
  2. KeywordPerformance - Quality scores, bids, CTR
  3. CallLevelData - Calls, transcripts, demographics
  4. CRMEnhancement - Leads, admissions, VOB status
- Advanced filtering (states, ZIP codes, keywords, outcomes, duration)
- Aggregation (average, median, max, min, total, count)
- Dimension-based grouping
- Comparison operators

**[app/llm/insights_generator.py](app/llm/insights_generator.py)** (734 lines)
- Data-driven insight generation
- Context-aware response formatting
- Performance analysis
- Recommendation generation

**[app/llm/prompts.py](app/llm/prompts.py)** (7,017 lines)
- Comprehensive system prompts for various AI tasks
- Marketing analyst persona
- Campaign analysis guidelines
- Data interpretation rules
- Impression share availability clarity

### Machine Learning

**[app/ml/call_prediction.py](app/ml/call_prediction.py)** (790 lines)

**CallPredictionFeatureEngineer:**
- Keyword intent signal extraction (near me, inpatient, insurance, detox, pet, luxury, phone, duration)
- Feature engineering (30+ features)
- Training dataset creation (120 days historical data)
- Preprocessing pipeline

**CallPredictionModel:**
- XGBoost classifier (call probability)
- LightGBM regressor (call volume)
- Model training with cross-validation
- Model persistence (joblib)
- Performance metrics (AUC: 0.75-0.85, MAE: 1.5-2.5)

**CallOptimizationEngine:**
- Keyword-level recommendations
- Bid optimization suggestions
- Match type optimization (phrase match = 80% more calls)
- "Near me" keyword expansion
- Cost per call optimization

### Services

**[app/services/email_service.py](app/services/email_service.py)** (371 lines)
- SMTP integration (Gmail, custom SMTP)
- Email template rendering
- Notification sending
- Batch email processing
- Campaign alert emails

### Utilities

**[app/utils/data_validator.py](app/utils/data_validator.py)** (466 lines)
- Cross-table data validation
- Metric consistency checking
- Anomaly detection
- Data quality scoring (A-F grading)
- Query audit logging
- Validation report generation (JSON/Markdown)

---

## Frontend Application

**Location:** [Front_End_UI/clearpath-ui](Front_End_UI/clearpath-ui)

### React Pages (14 total)

| Page | File | Purpose |
|------|------|---------|
| Login | Login.tsx | User authentication |
| Client Login | ClientLogin.tsx | Client portal login |
| Home | Home.tsx | Dashboard landing page |
| Dashboard | Dashboard.tsx | Main analytics dashboard |
| Client Dashboard | ClientDashboard.tsx | Client-facing dashboard |
| Campaign Detail | CampaignDetail.tsx | Individual campaign analysis |
| Analyst | Analyst.tsx | AI marketing analyst chatbot |
| Database | Database.tsx | Database explorer interface |
| Blog Journalist | BlogpostJournalist.tsx | Blog generation tool |
| Google Ads Generator | GoogleAdsGenerator.tsx | Google Ads copy generation |
| CRM | CRM.tsx | CRM lead management list |
| CRM Dashboard | CRMDashboard.tsx | CRM analytics dashboard |
| Lead Detail | LeadDetail.tsx | Individual lead detail view |
| Settings | Settings.tsx | User settings & preferences |

### React Services (8 total)

| Service | File | Purpose |
|---------|------|---------|
| Analytics | analyticsApi.ts | Campaign analytics & KPIs |
| CRM | crmApi.ts | Lead & call management |
| Call Analysis | callAnalysisApi.ts | ML call analysis |
| LLM | llmApi.ts | AI insights & chat |
| Auth | authApi.ts | Authentication |
| Conversation | conversationApi.ts | Chat history |
| Database | databaseApi.ts | Database explorer |
| Notification | notificationApi.ts | Notifications & alerts |

### Configuration

**[config.ts](Front_End_UI/clearpath-ui/src/config.ts)**
- Dynamic API URL routing:
  - Development: `http://localhost:8000`
  - Docker: `http://localhost:8000` (when on port 3001)
  - Production: `window.location.origin`

---

## Database Schema

**Location:** [app/models/sqlalchemy_models.py](app/models/sqlalchemy_models.py) (483 lines)

### Database: clarion_postgres (Marketing Data)

**AdGroupPerformance** - Campaign-level Google Ads metrics
- date, campaign_name, facility
- impressions, clicks, ctr, cost
- conversions, cost_per_conversion, conversion_rate
- roas, revenue
- 19 campaigns, 120+ days of data

**KeywordPerformance** - Keyword-level metrics
- keyword, match_type, quality_score
- impressions, clicks, ctr, avg_cpc
- conversions, cost_per_conversion
- top_of_page_bid_estimate
- 84,620+ rows

**CallLevelData** - Individual call records
- call_date, call_duration, call_outcome
- transcript_summary
- state, city, zip_code
- age_range, gender
- 504 calls with demographics

**CRMEnhancement** - Lead tracking
- lead_name, lead_status (New, Contacted, VOB, Qualified, Admitted)
- vob_status, admission_status
- campaign_name, gclid (Google Click ID)
- contact_info
- 303 leads

**CampaignPerformance** - Detailed campaign performance
**AdGroupPerformance** - Ad group metrics
**AdsPerformance** - Individual ad metrics
**SearchTermPerformance** - Search term analysis
**ConversionAction** - Conversion tracking
**+ 6 more tables**

### Database: clearpath_app_db (Application Data)

**User** - User accounts
- email, hashed_password
- role (admin/client)
- is_active, created_at

**UserEmailPreference** - Email notification settings
- user_id, campaign_alerts_enabled
- frequency, preferred_time

**Conversation** - Chat sessions
- user_id, title, is_pinned
- created_at, updated_at

**Message** - Chat messages
- conversation_id, role (user/assistant)
- content, timestamp

**CampaignAlert** - Alert rules
- user_id, campaign_name
- metric_type (cost, conversions, ctr, roas)
- threshold, comparison (greater_than, less_than)
- is_active

**Notification** - In-app notifications
- user_id, title, message
- type, is_read
- created_at

---

## Features

### 1. AI Marketing Analyst
**Location:** [app/routes/llm_api.py](app/routes/llm_api.py) | [Front_End_UI/clearpath-ui/src/pages/Analyst.tsx](Front_End_UI/clearpath-ui/src/pages/Analyst.tsx)

**Capabilities:**
- Natural language campaign queries
- Automatic date range extraction
- Multi-table data fetching
- AI-powered insights with Claude
- Streaming responses

**Example Queries:**
- "What worked and didn't work to generate calls last week?"
- "Compare Forward Recovery vs Wellness Haven for September"
- "Which keywords are wasting money?"
- "Show top 5 performing campaigns by ROAS"

### 2. CRM Lead Management
**Location:** [app/routes/crm_api.py](app/routes/crm_api.py) | [Front_End_UI/clearpath-ui/src/pages/CRM.tsx](Front_End_UI/clearpath-ui/src/pages/CRM.tsx)

**Capabilities:**
- Lead list with filtering (status, VOB, admission)
- Individual lead detail views with call history
- Campaign attribution via GCLID linking
- Status workflow (New → Contacted → VOB → Qualified → Admitted)
- Call tracking and outcomes
- Demographics and location data

**Data Available:**
- 303 leads
- 504 calls
- Full lead lifecycle tracking

### 3. Call Analysis & ML Optimization
**Location:** [app/ml/call_prediction.py](app/ml/call_prediction.py) | [app/routes/call_analysis_api.py](app/routes/call_analysis_api.py)

**Capabilities:**
- XGBoost call probability predictions (AUC: 0.75-0.85)
- LightGBM call volume forecasting (MAE: 1.5-2.5)
- Keyword intent analysis (near me, inpatient, insurance, etc.)
- Period comparison (week-over-week)
- ML-powered recommendations
- Bid optimization suggestions

**Key Insights:**
- Conversions are #1 predictor of calls (r=0.44)
- "Near me" keywords have 3-5x higher call rates
- Phrase match generates 80% more calls than exact match
- Peak hours: 8-11 AM (46% of calls)

### 4. Blog Post Generation
**Location:** [app/routes/blogpost_api.py](app/routes/blogpost_api.py)

**Capabilities:**
- AI-powered SEO blog content
- Reference blog style matching
- HTML structure validation
- Citation formatting
- Meta description generation
- Streaming generation support

### 5. Google Ads Content Generation
**Location:** [app/routes/googleads_api.py](app/routes/googleads_api.py)

**Capabilities:**
- Landing page generation from reference URLs
- Ad headline generation (15 headlines)
- Ad description generation (4 descriptions)
- Sitelink generation (8 sitelinks)
- Keyword incorporation
- Style/tone matching

### 6. Database Explorer
**Location:** [app/routes/database_explorer.py](app/routes/database_explorer.py) | [Front_End_UI/clearpath-ui/src/pages/Database.tsx](Front_End_UI/clearpath-ui/src/pages/Database.tsx)

**Capabilities:**
- Schema browsing
- Table data querying with pagination
- Advanced filtering
- CSV export
- Metadata inspection
- Row-level access

### 7. Campaign Analytics Dashboard
**Location:** [app/routes/analytics_api.py](app/routes/analytics_api.py) | [Front_End_UI/clearpath-ui/src/pages/Dashboard.tsx](Front_End_UI/clearpath-ui/src/pages/Dashboard.tsx)

**Capabilities:**
- KPI dashboard (leads, VOB, admissions, cost/conversion, ROAS)
- Campaign list with sorting and filtering
- Time-series performance trends
- Facility/customer filtering
- Campaign detail drill-down
- Export functionality

### 8. Notification & Alert System
**Location:** [app/routes/notification_api.py](app/routes/notification_api.py)

**Capabilities:**
- Campaign alert creation (cost, conversions, CTR, ROAS thresholds)
- Email notification preferences
- In-app notifications
- Alert threshold comparisons
- Notification history
- Read/unread status

### 9. Data Validation & Quality
**Location:** [app/routes/data_validation.py](app/routes/data_validation.py) | [app/utils/data_validator.py](app/utils/data_validator.py)

**Capabilities:**
- Cross-table validation
- Metric consistency checking
- Anomaly detection
- Data quality scoring (A-F grading)
- Aggregation verification
- Validation reports (JSON/Markdown)

### 10. Authentication & Authorization
**Location:** [app/routes/auth_api.py](app/routes/auth_api.py) | [app/core/security.py](app/core/security.py)

**Capabilities:**
- User registration and login
- JWT token authentication (7-day expiration)
- Bcrypt password hashing
- Role-based access control (admin/client)
- Campaign-level permissions
- API key authentication

---

## Scripts & Utilities

### Debug Scripts ([scripts/debug/](scripts/debug/))
- `check_campaign_schema.py` - Schema validation
- `check_metrics.py` - Metric validation
- `check_residential_campaign.py` - Campaign diagnostics
- `check_wellness_haven_metrics.py` - Wellness Haven analysis
- `check_forward_recovery_metrics.py` - Forward Recovery analysis
- `check_forward_recovery_nov2-9.py` - Historical check

### Query Scripts ([scripts/queries/](scripts/queries/))
- `query_campaign_direct.py` - Direct campaign queries
- `query_campaign_performance.py` - Performance metrics
- `query_cost_per_conversion.py` - CPC analysis
- `query_day_of_week.py` - Day of week analysis
- `query_impression_share.py` - Impression share metrics
- `query_target_roas.py` - ROAS analysis

### Validation Scripts ([scripts/validation/](scripts/validation/))
- `test_analyst_query.py` - AI analyst testing
- `test_roas_query.py` - ROAS validation
- `validate_cost_per_conversion.py` - CPC validation
- `test_aggregated_impression_share.py`
- `test_best_conversion_rate.py`
- `test_day_of_week_feature.py`
- `test_impression_share_fetch.py`
- `test_monthly_spend.py`

### Utility Scripts ([scripts/utils/](scripts/utils/))
- `fetch_campaign_performance_api.py` - API testing
- `find_kyle_user.py` - User lookup
- `update_user_permissions.py` - Permission management
- `generate_correct_model.py` - Model generation
- `install_deps.py` - Dependency installation
- `test_import.py` - Import testing

### Root Scripts
- `setup.sh` - Initial project setup
- `create_app_database.py` - Database initialization
- `create_test_user.py` - Test user creation
- `test_db_connection.py` - Database connectivity test
- `run_migration.py` / `run_migrations.py` - Run Alembic migrations
- `fix_user.py` - User account fixes
- `show_user_info.py` - Display user info
- `create_test_notifications.py` - Generate test notifications
- `verify_password.py` - Password verification

---

## Deployment

### Deployment Scripts

See [docs/deployment/DEPLOYMENT_SCRIPTS.md](docs/deployment/DEPLOYMENT_SCRIPTS.md) for complete deployment guide.

**Main Scripts:**
- **`deploy-to-aws-complete.sh`** - Full AWS deployment (backend, frontend, Docker)
  - Usage: `./scripts/deployment/deploy-to-aws-complete.sh <aws-host>`
  - Example: `./scripts/deployment/deploy-to-aws-complete.sh <your-server-ip>` (legacy EC2 - production now on ECS Fargate)

- **`verify_deployment.sh`** - Post-deployment health checks
  - Usage: `./scripts/deployment/verify_deployment.sh`

- **`deploy-nginx.sh`** - Update Nginx configuration only
  - Usage: `./scripts/deployment/deploy-nginx.sh <aws-host>`

**Service Scripts:**
- `start_services.sh` - Start Docker containers
- `restart_services.sh` - Restart services
- `stop_services.sh` - Stop services
- `test-docker-local.sh` - Test Docker locally

### Docker Configuration

**Development Stack** ([docker-compose.yml](docker-compose.yml))
```yaml
services:
  - redis (redis:7)
  - backend (FastAPI) - Port 8000
  - frontend (React/Nginx) - Port 3001
  - celery (Celery worker)
  - mlflow (optional) - Port 5000
```

**Production Stack** ([docker-compose.prod.yml](docker-compose.prod.yml))
- Same services with production optimizations
- SSL/TLS configuration
- Health checks
- Restart policies

### Nginx Configuration ([nginx/nginx.conf](nginx/nginx.conf))

**Reverse Proxy Routing:**
- `/auth` → Backend
- `/api` → Backend
- `/llm` → Backend
- `/analytics` → Backend
- `/database/` → Backend
- `/googleads/` → Backend
- `/blogpost/` → Backend
- `/call-analysis/` → Backend
- `/crm/` → Backend
- `/notifications` → Backend
- `/conversations` → Backend
- `/*` → Frontend

**Security Headers:**
- X-Frame-Options: SAMEORIGIN
- X-Content-Type-Options: nosniff
- X-XSS-Protection: 1; mode=block
- Referrer-Policy: strict-origin-when-cross-origin

**Performance:**
- Gzip compression
- 100MB client body size limit
- 300s read timeout

### Deployment Scripts
- `deploy.sh` - Main deployment
- `deploy-to-aws.sh` - AWS EC2 deployment
- `deploy-to-aws-complete.sh` - Complete AWS setup
- `deploy-nginx.sh` - Nginx configuration
- `start_services.sh` - Start services
- `restart_services.sh` - Restart services
- `stop_services.sh` - Stop services
- `test-docker-local.sh` - Local Docker testing

---

## Quick Reference

### Starting the Application

```bash
# Start all services
./start_services.sh

# Restart services
./restart_services.sh

# Stop services
./stop_services.sh

# Docker development
docker-compose up -d

# Docker production
docker-compose -f docker-compose.prod.yml up -d

# Test Docker locally
./test-docker-local.sh
```

### Database Management

```bash
# Create database
python create_app_database.py

# Run migrations
alembic upgrade head

# Create migration
alembic revision --autogenerate -m "description"

# Check database connection
python test_db_connection.py
```

### Development

```bash
# Install dependencies
pip install -r requirements.txt
# or
poetry install

# Activate virtual environment
source venv/bin/activate

# Run tests
pytest Test/

# Check imports
python scripts/utils/test_import.py
```

### ML Model Training

```bash
# Train call prediction models
python scripts/train_call_prediction_model.py

# Models saved to: models/call_prediction/
```

### API Documentation

```bash
# Start backend
uvicorn app.main:app --reload

# Open API docs
# http://localhost:8000/docs (Swagger UI)
# http://localhost:8000/redoc (ReDoc)
```

### Configuration Files

- `.env` - Production environment variables (not in git)
- `.env.example` - Example environment configuration
- `.env.local` - Local development overrides
- `pyproject.toml` - Poetry project configuration
- `requirements.txt` - Python dependencies
- `alembic.ini` - Alembic migration configuration
- `docker-compose.yml` - Docker development stack
- `docker-compose.prod.yml` - Docker production stack

### Documentation Files

**Root Documentation:**
- `README.md` - Project overview
- `PROJECT_MAP.md` - This file
- `DEPLOYMENT_GUIDE.md` - Deployment instructions
- `AWS_QUICKSTART.md` - AWS deployment guide
- `PRODUCTION_READY_SUMMARY.md` - Production checklist
- `CRM_APP_PLAN.md` - CRM feature specification

**Docs Directory:**
- `DOCKER_QUICKSTART.md`
- `DATABASE_SETUP_GUIDE.md`
- `AWS_DEPLOYMENT_GUIDE.md`
- `PRODUCTION_DEPLOYMENT_GUIDE.md`
- `CAMPAIGN_ALERTS_INTEGRATION.md`
- `API_DATABASE_MAPPING.md`
- + 9 more files

**Feature Documentation:**
- `features/ai-marketing-analyst/TASK.md`
- `features/analytics-dashboard/TASK.md`
- `features/anthropic-api-llm/README.md`
- `features/blogpost-journalist/`
- `features/googleads-generator/`

**ML Documentation:**
- `1stML/README.md`
- `1stML/MASTER_PLAN.md`
- `1stML/IMPLEMENTATION_GUIDE.md`
- `1stML/API_USAGE_EXAMPLES.md`
- `1stML/docs/ML_CALL_PREDICTION_ANALYSIS.md`

---

## Key Statistics

**Codebase Size:**
- 40+ Python backend files (~15,000 lines)
- 85 API endpoints across 13 route files
- 15 database models (483 lines)
- 14 React frontend pages
- 8 frontend API services
- 30+ utility/debug/query scripts

**Data Scale:**
- 19 campaigns
- 303 leads
- 504 calls
- 84,620+ keyword performance rows
- 120+ days of historical data

**Features:**
- 10 major feature areas
- 2 databases (dual-database architecture)
- 4 core ML models (XGBoost, LightGBM)
- 5 AI content generation endpoints
- Full CRM with lead lifecycle management

---

## Getting Help

- Check feature-specific documentation in `features/*/`
- Review API documentation at `/docs` (when server is running)
- Examine example scripts in `scripts/`
- Refer to deployment guides in root directory
- Check ML documentation in `1stML/`

---

**Last Updated:** 2025-12-08
**Project Status:** Production-Ready ✅
**Version:** 1.1
