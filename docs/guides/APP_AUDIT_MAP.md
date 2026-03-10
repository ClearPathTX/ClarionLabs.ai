# ClearPath ML Analytics - Application Audit Map

> **Generated**: 2026-01-30
> **Purpose**: Comprehensive system map for systematic code audit
> **Application**: ClarionLabs.ai - Marketing Analytics Platform for Behavioral Health

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Architecture Overview](#2-architecture-overview)
3. [Backend Routes (40 files, 539 endpoints)](#3-backend-routes)
4. [Services Layer (36 services)](#4-services-layer)
5. [Database Models (54+ tables)](#5-database-models)
6. [LLM & ML Integrations](#6-llm--ml-integrations)
7. [Frontend Structure](#7-frontend-structure)
8. [Critical Issues Identified](#8-critical-issues-identified)
9. [Audit Checklist by Section](#9-audit-checklist-by-section)

---

## 1. Executive Summary

### Application Scale

| Metric | Count |
|--------|-------|
| Backend Route Files | 40 |
| API Endpoints | 539 |
| Services | 36 |
| Database Models | 54+ |
| ML Models | 10 |
| Frontend Pages | 30+ |
| Frontend Services | 20 |

### Technology Stack

**Backend**: FastAPI 0.115+, SQLAlchemy 2.0+, Python 3.11+
**Frontend**: React 19+, TypeScript 5.9+, Vite, Tailwind CSS v4
**AI/ML**: Anthropic Claude, XGBoost, LightGBM, OpenAI Real-Time
**Infrastructure**: AWS RDS PostgreSQL, Redis, Docker, Nginx, Celery
**External Services**: Twilio, Meta Ads, Google Ads, Stripe, SendBlue, Stedi, Fireflies

### Key Feature Areas

1. **AI Marketing Analyst** - Claude-powered natural language insights
2. **CRM Lead Management** - Google Ads + Meta Ads lead tracking
3. **Power Dialer** - Automated outbound calling with AI voice
4. **B.E.N.** - Insurance eligibility verification
5. **Website Builder** - No-code site generation
6. **Media Generator** - AI image/video creation
7. **SaaS Platform** - Multi-tenant customer portal

---

## 2. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                     Frontend (React + TypeScript)                    │
│                 localhost:3000 | clarionlabs.ai                      │
└────────────────────────────────┬────────────────────────────────────┘
                                 │
┌────────────────────────────────▼────────────────────────────────────┐
│                    Nginx Reverse Proxy (80/443)                      │
└────────────────────────────────┬────────────────────────────────────┘
                                 │
┌────────────────────────────────▼────────────────────────────────────┐
│                    FastAPI Backend (539 endpoints)                   │
│  ├─ CORSMiddleware                                                   │
│  ├─ AuthStateMiddleware (JWT extraction)                             │
│  ├─ ActivityTrackingMiddleware (usage logging)                       │
│  └─ 40 Route Handlers                                                │
└───────────┬───────────────┬───────────────┬─────────────────────────┘
            │               │               │
    ┌───────▼──────┐  ┌─────▼─────┐  ┌──────▼──────┐
    │  Services    │  │   Redis   │  │  External   │
    │  Layer (36)  │  │   Cache   │  │    APIs     │
    └───────┬──────┘  └───────────┘  └─────────────┘
            │
    ┌───────▼───────────────────────────────────────┐
    │           Dual PostgreSQL Databases            │
    │  clarion_postgres  │  clearpath_app_db        │
    │  (Marketing Data)  │  (Application Data)      │
    └───────────────────────────────────────────────┘
```

---

## 3. Backend Routes

### Route Files by Size (Largest First - Refactoring Candidates)

| # | File | Size | Endpoints | Priority |
|---|------|------|-----------|----------|
| 1 | website_builder_api.py | 124.4 KB | 26 | 🔴 CRITICAL |
| 2 | ben_api.py | 112.1 KB | 42 | 🔴 CRITICAL |
| 3 | prospector_api.py | 91.7 KB | 38 | 🟡 HIGH |
| 4 | crm_api.py | 89.3 KB | 22 | 🟡 HIGH |
| 5 | media_api.py | 81.4 KB | 7 | 🟡 HIGH |
| 6 | auto_dialer_api.py | 80.2 KB | 56 | 🟡 HIGH |
| 7 | meta_api.py | 79.0 KB | 25 | 🟡 HIGH |
| 8 | change_history_api.py | 56.9 KB | 7 | 🟢 MEDIUM |
| 9 | analytics_api.py | 53.3 KB | 5 | 🟢 MEDIUM |

### All Route Files (Alphabetical)

| File | Prefix | Endpoints | Auth? | Purpose |
|------|--------|-----------|-------|---------|
| activity_api.py | `/activity` | 14 | ✅ | User activity monitoring, security events |
| admin_ws_api.py | (websocket) | 2 | ✅ | Real-time admin dashboard |
| ai_analytics_api.py | `/ai` | 4 | ❌ | Claude Vision image analysis |
| analytics_api.py | `/analytics` | 5 | ✅ | Campaign performance dashboard |
| auth_api.py | `/auth` | 22 | Partial | Authentication, user management |
| auto_dialer_api.py | `/auto-dialer` | 56 | ✅ | Power dialer system |
| ben_api.py | `/ben` | 42 | ✅ | Insurance eligibility (B.E.N.) |
| blogpost_api.py | `/blogpost` | 3 | ❌ | AI blog post generation |
| call_analysis_api.py | `/call-analysis` | 5 | ✅ | Campaign analysis, recommendations |
| change_history_api.py | `/change-history` | 7 | ✅ | System change tracking |
| conversation_api.py | `/conversations` | 7 | ✅ | Chat conversation management |
| crm_api.py | `/crm` | 22 | ✅ | Lead management, CRM analytics |
| data_api.py | `/data` | 2 | ❌ | Campaign/keyword data |
| data_validation.py | `/validation` | 5 | ❌ | Data quality validation |
| database_explorer.py | `/database` | 6 | ✅ | Admin database explorer |
| googleads_api.py | `/googleads` | 5 | ❌ | Google Ads copy generation |
| job_status_api.py | `/jobs` | 5 | ❌ | Async job monitoring |
| llm_api.py | `/llm` | 9 | ✅ | LLM insights and chat |
| manual_actions_api.py | `/manual-actions` | 7 | ✅ | Manual action tracking |
| media_api.py | `/media` | 7 | ❌ | AI media generation |
| message_templates_api.py | `/message-templates` | 5 | ❌ | SMS template management |
| messaging_api.py | `/messaging` | 23 | ✅ | Internal team messaging |
| messenger_api.py | `/messenger` | 8 | ❌ | SendBlue lead communications |
| meta_analyst_api.py | `/meta-analyst` | 11 | ✅ | Meta Ads AI analysis |
| meta_api.py | `/meta` | 25 | ✅ | Meta Ads dashboard |
| meta_leads_api.py | `/meta-leads` | 7 | Partial | Meta lead webhook sync |
| meta_ml_api.py | `/meta-ml` | 10 | ✅ | Meta Ads ML predictions |
| ml_api.py | `/ml` | 3 | ✅ | ML model training/prediction |
| notification_api.py | `/notifications` | 16 | ✅ | Email alerts, notifications |
| outbound_calling_api.py | `/outbound-calling` | 31 | ✅ | Twilio + AI voice calls |
| power_dialer_leads_api.py | `/power-dialer-leads` | 9 | Partial | Zapier webhook for leads |
| prospector_api.py | `/prospector` | 38 | ✅ | Business lead prospecting |
| recommendation_feedback_api.py | `/recommendations` | 9 | ✅ | Recommendation tracking |
| saas_api.py | `/saas` | 20 | ✅ | SaaS user auth, OAuth |
| saas_billing_api.py | `/saas/billing` | 6 | ✅ | Stripe subscription billing |
| saas_meta_api.py | `/saas/meta` | 5 | ✅ | SaaS Meta Ads dashboard |
| search_term_optimizer_api.py | `/search-terms` | 7 | ✅ | Keyword optimization |
| tasks_api.py | `/tasks` | 24 | ✅ | Task management, Fireflies |
| visual_patterns_api.py | `/visual-patterns` | 21 | ✅ | Creative pattern discovery |
| website_builder_api.py | `/websites` | 26 | ✅ | Website builder |

### HTTP Method Distribution

| Method | Count | Percentage |
|--------|-------|------------|
| GET | 279 | 51.8% |
| POST | 186 | 34.5% |
| DELETE | 33 | 6.1% |
| PATCH | 20 | 3.7% |
| PUT | 16 | 3.0% |
| WEBSOCKET | 5 | 0.9% |

---

## 4. Services Layer

### Core Business Services

| Service | File | Purpose | External Deps |
|---------|------|---------|---------------|
| auto_dialer_service.py | 4,600+ lines | Automated calling system | Twilio, OpenAI |
| security_service.py | ~500 lines | Login tracking, rate limiting | Redis |
| activity_service.py | ~400 lines | User presence, usage analytics | Redis |
| email_service.py | ~300 lines | SMTP email sending | AWS SES |
| google_sheets_service.py | ~400 lines | Lead import/export | Google API |
| sendblue_service.py | ~300 lines | iMessage/SMS messaging | SendBlue |
| stripe_service.py | ~400 lines | Subscription billing | Stripe |
| google_ads_service.py | ~300 lines | Keyword validation | Google Ads API |
| stedi_service.py | ~500 lines | Insurance eligibility | Stedi EDI |
| fireflies_service.py | ~300 lines | Meeting transcription | Fireflies.ai |
| job_status_service.py | ~200 lines | Async job tracking | Redis |

### AI/ML Services

| Service | Purpose |
|---------|---------|
| llm_service.py | Claude API integration |
| vision_analyzer.py | Claude Vision for images |
| smart_query_parser.py | Claude Haiku for NLP |
| copy_learning_service.py | Ad copy learning |
| copy_feedback_loop_service.py | Feedback optimization |
| prompt_recommendation_service.py | Prompt generation |

### Media Services

| Service | Purpose |
|---------|---------|
| image_compositor.py | Ad image composition |
| video_compositor.py | Video ad creation |
| elevenlabs_media_handler.py | Text-to-speech |
| google_veo_service.py | AI video generation |
| media_storage.py | S3 media storage |
| s3_meta_media.py | Meta Ads media sync |

### Twilio Services

| Service | Purpose |
|---------|---------|
| twilio_openai_service.py | Real-time voice API bridge |
| twilio_media_stream_handler.py | WebSocket audio stream |

---

## 5. Database Models

### Dual Database Architecture

**Database 1: clarion_postgres (Marketing Data)**
- Google Ads metrics
- Meta Ads insights
- CRM leads
- Call tracking
- Power dialer leads

**Database 2: clearpath_app_db (Application Data)**
- Users & authentication
- Conversations & messages
- Notifications & alerts
- SaaS users & billing
- Activity & security logs

### Key Tables by Category

#### User & Authentication
| Table | Database | Purpose |
|-------|----------|---------|
| users | app_db | Internal user accounts |
| saas_users | app_db | SaaS customer accounts |
| saas_oauth_connections | app_db | OAuth tokens (encrypted) |
| saas_refresh_tokens | app_db | JWT refresh tokens |
| user_activities | app_db | Request-level logging |
| security_events | app_db | Security incident log |

#### Lead Management
| Table | Database | Purpose |
|-------|----------|---------|
| crm_enhancement | marketing | Google Ads leads with CRM data |
| power_dialer_leads | marketing | Meta Ads leads for dialing |
| call_level_data | marketing | Call transcripts & outcomes |
| prospects | marketing | Prospected business leads |

#### Advertising Data
| Table | Database | Purpose |
|-------|----------|---------|
| ad_group_performance | marketing | Google Ads campaign metrics |
| keyword_performance | marketing | Keyword-level metrics |
| campaign_performance | marketing | Campaign-level metrics |
| meta_ads_accounts | marketing | Meta ad accounts |
| meta_ads_campaigns | marketing | Meta campaigns |
| meta_ads_adsets | marketing | Meta ad sets |
| meta_ads_creatives | marketing | Meta ad creatives |
| meta_ads_insights_daily | marketing | Daily performance metrics |

#### Communication
| Table | Database | Purpose |
|-------|----------|---------|
| conversations | app_db | AI chat sessions |
| messages | app_db | Chat messages |
| direct_messages | app_db | Team 1-to-1 DMs |
| chat_rooms | app_db | Team group chats |
| chat_room_messages | app_db | Group chat messages |
| message_templates | marketing | SMS templates |
| lead_messages | marketing | SMS to leads |

#### Content & Media
| Table | Database | Purpose |
|-------|----------|---------|
| websites | app_db | Generated websites |
| website_pages | app_db | Website pages |
| website_assets | app_db | Images/assets |
| website_deployments | app_db | Vercel deployments |
| generated_media | app_db | AI-generated content |
| meta_ads_images | marketing | Downloaded Meta images |

---

## 6. LLM & ML Integrations

### LLM Services

| Component | Model | Purpose |
|-----------|-------|---------|
| ClaudeService | claude-3-5-sonnet-20241022 | Main insights & chat |
| SmartQueryParser | claude-haiku | Query understanding (95%+ accuracy) |
| VisionAnalyzer | Claude Vision | Ad image analysis |

### System Prompts

| Prompt | File | Purpose |
|--------|------|---------|
| MARKETING_ANALYST_SYSTEM_PROMPT | prompts.py | Google Ads analysis |
| META_ANALYST_SYSTEM_PROMPT | prompts.py | Meta Ads analysis |
| CROSS_PLATFORM_SYSTEM_PROMPT | prompts.py | Platform comparison |

### ML Models

| Model | Framework | Algorithm | Target |
|-------|-----------|-----------|--------|
| Lead Prediction (Google) | LightGBM | Regression | Leads/conversions |
| Call Prediction | XGBoost + LightGBM | Classification + Regression | Call probability |
| Meta Lead Prediction | LightGBM | Regression | Meta leads |
| Fatigue Detection | Statistics | Trend analysis | Fatigue score (0-100) |
| Creative Prediction | LightGBM | Regression | CTR/Lead probability |
| Demographic Optimizer | Aggregation | Segmentation | Budget allocation |
| Anomaly Detection | Statistics | Zscore/IQR | Anomaly flags |
| Search Term Optimizer | Rules + ML | Pattern matching | Opportunity score |

### ML File Sizes

| File | Size | Purpose |
|------|------|---------|
| meta_lead_prediction.py | 36.0 KB | Meta lead prediction |
| search_term_optimizer.py | 31.3 KB | Keyword optimization |
| call_prediction.py | 30.4 KB | Call probability |
| meta_creative_prediction.py | 28.6 KB | Creative effectiveness |
| meta_fatigue_detection.py | 26.3 KB | Ad fatigue detection |
| lead_prediction.py | 25.9 KB | Google lead prediction |
| meta_demographic_optimizer.py | 25.4 KB | Demographic budgeting |
| meta_anomaly_detection.py | 21.9 KB | Anomaly detection |

---

## 7. Frontend Structure

### Technology Stack
- React 19.1.1
- TypeScript 5.9.3
- Vite 5.4.14
- Tailwind CSS 4.1.16 + DaisyUI 5.5.14
- Recharts 3.3.0
- React Leaflet 5.0.0

### Pages (30+)

| Page | Route | Purpose |
|------|-------|---------|
| Dashboard | /dashboard | Analytics overview |
| CRM | /crm | Lead management |
| MetaDashboard | /meta-dashboard | Meta Ads analytics |
| AutoDialer | /auto-dialer | Power dialer interface |
| Messages | /messages | Team messaging |
| Tasks | /tasks | Task management |
| WebsiteBuilder | /website-builder | Website creation |
| MediaGenerator | /media-generator | AI media creation |
| Analyst | /analyst | AI analyst chat |
| Ben | /ben | Insurance eligibility |
| Prospector | /prospector | Lead prospecting |
| Settings | /settings | User settings |
| ActivityDashboard | /activity | Activity logs (admin) |
| SMSInbox | /sms-inbox | SMS messaging |

### Frontend Services (20)

| Service | Purpose |
|---------|---------|
| authApi.ts | Authentication |
| crmApi.ts | Lead management |
| metaAdsApi.ts | Meta Ads data |
| analyticsApi.ts | KPIs & metrics |
| powerDialerLeadsApi.ts | Dialer leads |
| messagingApi.ts | Team messaging |
| saasApi.ts | SaaS platform |
| tasksApi.ts | Task management |
| notificationApi.ts | Notifications |
| websiteBuilderApi.ts | Website builder |
| mediaApi.ts | Media generation |
| llmApi.ts | LLM chat |
| prospectorApi.ts | Lead prospecting |
| conversationApi.ts | Conversations |
| callAnalysisApi.ts | Call analysis |
| databaseApi.ts | Database explorer |
| messageTemplatesApi.ts | SMS templates |
| metaAnalystApi.ts | Meta analyst |
| saasMetaAdsApi.ts | SaaS Meta data |
| activityApi.ts | Activity logs |

### State Management
- React hooks + local state
- ThemeContext (dark/light mode)
- ToastProvider (notifications)
- No Redux/Zustand

---

## 8. Critical Issues Identified

### 🔴 SECURITY: Missing Authentication (15 routes)

| Route File | Endpoints | Risk |
|------------|-----------|------|
| ai_analytics_api.py | 4 | Exposes AI analysis without auth |
| blogpost_api.py | 3 | AI generation open to abuse |
| data_api.py | 2 | Campaign/keyword data exposed |
| data_validation.py | 5 | Database validation sensitive |
| googleads_api.py | 5 | Google Ads generation |
| job_status_api.py | 5 | Job monitoring |
| media_api.py | 7 | Resource-intensive generation |
| message_templates_api.py | 5 | Message system |
| messenger_api.py | 8 | Messaging system |

### 🔴 CODE QUALITY: Large Files Needing Refactor

| File | Size | Recommendation |
|------|------|----------------|
| website_builder_api.py | 124 KB | Split into page/section/asset modules |
| ben_api.py | 112 KB | Split into payer/patient/eligibility |
| prospector_api.py | 92 KB | Split into search/leads/folders |
| crm_api.py | 89 KB | Split into leads/analytics modules |
| insights_generator.py | 102 KB | Split by platform (Google/Meta) |
| data_fetcher.py | 81 KB | Extract query builders |
| auto_dialer_api.py | 80 KB | Split webhooks/admin/rep |

### 🟡 POTENTIAL ISSUES

1. **Database Coupling**: `sqlalchemy_models` imported in 40/40 route files
2. **Inconsistent Auth**: Mix of JWT and API key authentication
3. **Missing Rate Limiting**: No visible rate limiting on expensive endpoints
4. **Missing Validation**: Some endpoints accept raw parameters
5. **No Caching Layer**: Missing caching on expensive analytics queries
6. **Webhook Security**: External webhooks accept data without verification

### 🟢 GOOD PATTERNS OBSERVED

- Dual database architecture for data isolation
- Connection pooling with pre-ping enabled
- Comprehensive activity logging
- Security event tracking with severity levels
- Good separation of services layer

---

## 9. Audit Checklist by Section

### Phase 1: Security Audit
- [ ] Add authentication to 15 unprotected route files
- [ ] Review webhook signature verification (Twilio, Meta, Zapier)
- [ ] Audit JWT token handling and expiration
- [ ] Review CORS configuration
- [ ] Check for SQL injection vulnerabilities
- [ ] Review password hashing (bcrypt usage)
- [ ] Audit API key storage and rotation
- [ ] Check for sensitive data in logs

### Phase 2: Code Quality
- [ ] Refactor 7 large files (>80KB)
- [ ] Add consistent error handling patterns
- [ ] Review database session management
- [ ] Add input validation schemas
- [ ] Standardize response formats
- [ ] Add comprehensive type hints
- [ ] Review and add missing docstrings

### Phase 3: Performance
- [ ] Add caching layer for analytics queries
- [ ] Review N+1 query patterns
- [ ] Add database indexes where missing
- [ ] Implement rate limiting
- [ ] Review connection pool settings
- [ ] Optimize large JSON responses
- [ ] Add pagination to unbounded queries

### Phase 4: ML/AI Systems
- [ ] Review model versioning strategy
- [ ] Add model performance monitoring
- [ ] Review feedback loop effectiveness
- [ ] Audit prompt injection risks
- [ ] Review API key security (Anthropic, OpenAI)
- [ ] Add cost monitoring for AI calls

### Phase 5: Frontend
- [ ] Review auth token storage (localStorage vs cookies)
- [ ] Add proper error boundaries
- [ ] Review API error handling consistency
- [ ] Audit for XSS vulnerabilities
- [ ] Review sensitive data in console logs
- [ ] Add proper loading states

### Phase 6: Infrastructure
- [ ] Review Docker security configuration
- [ ] Audit environment variable handling
- [ ] Review Redis security settings
- [ ] Check SSL/TLS configuration
- [ ] Review AWS IAM permissions
- [ ] Audit Nginx configuration

---

## Quick Reference: File Locations

### Backend Core
```
app/
├── main.py                    # FastAPI app entry
├── routes/                    # 40 route files
├── services/                  # 36 service files
├── models/                    # SQLAlchemy models
├── llm/                       # LLM integration
├── ml/                        # ML models
├── core/config.py             # Settings
├── db/session.py              # Database config
└── middleware/                # Auth, activity tracking
```

### Frontend Core
```
Front_End_UI/clearpath-ui/src/
├── App.tsx                    # Router config
├── main.tsx                   # Entry point
├── config.ts                  # API config
├── pages/                     # 30+ page components
├── services/                  # 20 API services
├── components/                # UI components
├── context/                   # Theme context
└── types/                     # TypeScript types
```

---

**Document Version**: 1.0
**Next Step**: Enter plan mode to create systematic audit plan
