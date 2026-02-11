# Tenant Onboarding Guide

**Created:** 2025-01-13
**Status:** PLANNED
**Related:** [TENANT_ONBOARDING_AUTOMATION.md](TENANT_ONBOARDING_AUTOMATION.md) (technical details)

---

## What This Plan Solves

When a new company signs up for Clarion, they need to connect their advertising accounts (Google Ads, Meta Ads) and have all their historical data pulled into our system. Currently, this is a manual process that took days of work for our own accounts. This plan automates the entire journey from "new customer signs contract" to "customer sees their data in Clarion."

---

## The Current Problem

Today, getting ad data into Clarion requires:

1. **Manual credential setup** - Someone has to get API tokens, store them in environment variables, and deploy
2. **Manual historical data pull** - We ran scripts by hand to pull years of historical data
3. **No automated refresh** - Despite having 25+ Celery tasks, none of them actually sync ad platform data
4. **Single-tenant only** - All credentials are hardcoded for one Google Ads account and one Meta account

This doesn't scale. Every new customer would require engineering time to onboard.

---

## The Solution: Self-Service Onboarding

### How It Will Work for New Tenants

**Step 1: Connect Accounts (5 minutes)**

The tenant logs into Clarion and clicks "Connect Google Ads." They're redirected to Google's authorization page where they grant Clarion read access to their ad data. When they return, we've already stored their encrypted credentials and identified which ad accounts they have access to.

The same flow works for Meta Ads. If a tenant prefers, they can also manually enter API credentials instead of using OAuth (useful for agencies managing client accounts).

**Step 2: Historical Data Sync (Hours to Days, Fully Automatic)**

The moment a connection is established, Clarion automatically queues a job to pull all available historical data:

- **Google Ads**: Up to 3 years of campaign, keyword, ad group, ad, and search term performance data
- **Meta Ads**: Up to 37 months of campaign, ad set, ad, and creative performance data

This happens in the background. The tenant sees a progress indicator showing which data types have been pulled and roughly how much remains. They don't need to wait - they can start using other features immediately.

The sync is "chunked" by month to avoid API timeouts and to allow progress tracking. If something fails partway through (network issue, rate limit), it picks up where it left off rather than starting over.

**Step 3: Daily Refresh (Ongoing, Automatic)**

Once the historical sync completes, the tenant is automatically enrolled in daily data refresh. Every day at 5 AM UTC, Clarion pulls yesterday's data for all active connections across all tenants. If one tenant's sync fails, it doesn't affect anyone else.

---

## What We Need to Build

### Database Changes

We need new tables to track:

- **Ad platform connections** - Which organizations have connected which ad accounts, their OAuth tokens (encrypted), connection status, and sync progress
- **Sync jobs** - A log of every sync attempt, whether historical or daily, with progress tracking and error details

These tables tie into the Organization model from the [database architecture plan](MULTI_TENANT_DATABASE_ARCHITECTURE.md).

### Backend Services

**OAuth Handlers**
- Endpoints that generate authorization URLs and handle callbacks
- Token encryption before database storage
- Credential validation before accepting manual configurations

**Sync Orchestration**
- Service that coordinates the historical sync process
- Breaks large date ranges into manageable chunks
- Tracks progress and handles resumption after failures

**Rate Limiting**
- Google Ads allows ~15,000 operations per day per developer token
- Meta Ads allows ~200 calls per hour per access token
- We need a rate limiter that respects these limits across all tenants sharing the same developer credentials

### Celery Tasks

**Historical Sync Tasks**
- One task type for Google Ads historical sync
- One task type for Meta Ads historical sync
- Both support chunking, progress tracking, and automatic retry

**Daily Sync Tasks**
- Master task that runs at 5 AM and queues individual syncs for each active connection
- Individual sync tasks that pull yesterday's data for one connection
- Error isolation so one failing tenant doesn't block others

**Token Refresh Tasks**
- Runs every 6 hours to refresh expiring OAuth tokens
- Prevents sync failures due to expired credentials

---

## AWS Infrastructure for Celery Workers

### The Challenge

If we manually create and manage Celery workers on EC2 instances, every new tenant potentially means more infrastructure work. We need an approach that scales automatically.

### Recommended Solution: ECS Fargate with Auto-Scaling

**What is ECS Fargate?**

ECS (Elastic Container Service) is AWS's container orchestration service. Fargate is its "serverless" mode - you define what container to run and how much CPU/memory it needs, and AWS handles the rest. No EC2 instances to manage.

**How It Works for Celery**

1. **Containerize the Worker**: Package the Celery worker as a Docker container with all dependencies
2. **Define a Task Definition**: Specify CPU, memory, environment variables, and the container image
3. **Create an ECS Service**: Tell ECS to keep N copies of the worker running
4. **Add Auto-Scaling**: Scale based on the number of messages in the Redis queue

**Auto-Scaling Based on Queue Depth**

CloudWatch can monitor the Redis queue length. When the queue grows (lots of pending sync jobs), ECS spins up more worker containers. When the queue empties, it scales back down. This means:

- During onboarding peaks (multiple new tenants), workers scale up automatically
- During quiet periods, you pay for minimal resources
- No manual intervention required

**Infrastructure as Code**

Using Terraform or AWS CDK, the entire setup can be defined in code:

- ECS cluster and service definitions
- Auto-scaling policies tied to CloudWatch metrics
- IAM roles and security groups
- Task definitions with environment variables

This means deploying changes is a `terraform apply` rather than clicking through the AWS console.

### Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                     AWS INFRASTRUCTURE                          │
└─────────────────────────────────────────────────────────────────┘

  FRONTEND (CloudFront + S3)
       │
       ▼
  API GATEWAY / ALB
       │
       ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  ECS FARGATE CLUSTER                                        │
  │                                                              │
  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
  │  │ API Service  │  │ Celery Beat  │  │ Celery       │       │
  │  │ (FastAPI)    │  │ (Scheduler)  │  │ Workers      │       │
  │  │              │  │              │  │ (Auto-scale) │       │
  │  │ 2 tasks      │  │ 1 task       │  │ 1-10 tasks   │       │
  │  └──────────────┘  └──────────────┘  └──────────────┘       │
  │                                              ▲               │
  │                                              │               │
  │                              CloudWatch Alarm triggers       │
  │                              scale up when queue > 100       │
  └─────────────────────────────────────────────────────────────┘
                    │
                    ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  SUPPORTING SERVICES                                        │
  │                                                              │
  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
  │  │ RDS          │  │ ElastiCache  │  │ Secrets      │       │
  │  │ (PostgreSQL) │  │ (Redis)      │  │ Manager      │       │
  │  │              │  │              │  │              │       │
  │  │ Single DB    │  │ Queue +      │  │ Encryption   │       │
  │  │ with RLS     │  │ Result Store │  │ Keys         │       │
  │  └──────────────┘  └──────────────┘  └──────────────┘       │
  └─────────────────────────────────────────────────────────────┘
```

### Cost Implications

**ECS Fargate Pricing** (estimates, actual varies by region):
- Pay per vCPU-hour and GB-memory-hour
- A small worker (~0.5 vCPU, 1GB RAM) running 24/7 costs ~$15-20/month
- With auto-scaling, you might average 2-3 workers, so ~$30-60/month for workers

**Compared to EC2**:
- An always-on t3.small costs ~$15/month but requires management
- Fargate costs slightly more but eliminates all server management

**The real win**: No manual scaling. Whether you have 1 tenant or 50, the infrastructure adapts automatically.

---

## Monitoring and Alerting

### What to Watch

**Connection Health**
- Number of connections in "active" vs "error" state
- Token expiration warnings (tokens expiring within 7 days)
- Consecutive sync failures per connection

**Sync Performance**
- Historical sync completion rate and duration
- Daily sync success rate
- Average records processed per sync
- Queue depth over time

**Infrastructure Health**
- Worker CPU/memory utilization
- Redis queue length and processing rate
- Database connection pool usage

### Alert Scenarios

| Scenario | Alert Level | Action |
|----------|-------------|--------|
| Token expires in 7 days | Warning | Email tenant to re-authorize |
| 3 consecutive sync failures | Urgent | Notify admins, email tenant |
| Queue depth > 1000 for 30 min | Warning | Check if workers are stuck |
| All workers at 90% CPU | Warning | May need to increase max scale |

---

## The Tenant Experience

### Day 1: Onboarding

1. Tenant creates account and organization
2. Dashboard shows "Connect your ad accounts to get started"
3. Tenant clicks "Connect Google Ads" → redirected to Google → authorizes → returns
4. Tenant sees "Historical data sync in progress: 15% complete"
5. Tenant can explore other features while waiting

### Day 2-3: Historical Sync Completes

1. Tenant receives email: "Your Google Ads data is ready!"
2. Dashboard now shows full analytics with 3 years of history
3. Daily sync is automatically enabled

### Ongoing: Daily Operations

1. Every morning, yesterday's data appears automatically
2. If something breaks, tenant gets notified
3. No action required unless re-authorization is needed (rare)

---

## Implementation Order

This plan depends on the [database architecture plan](MULTI_TENANT_DATABASE_ARCHITECTURE.md) being completed first, specifically:
- Organization model exists
- `organization_id` added to marketing tables
- Credential encryption service in place

Then proceed with:

1. **Connection tables and OAuth flows** - Let tenants connect accounts
2. **Historical sync infrastructure** - Pull existing data
3. **Daily sync infrastructure** - Keep data fresh
4. **ECS/Fargate deployment** - Production-ready infrastructure
5. **Monitoring and alerting** - Operational visibility

---

## Open Questions

1. **Rate limit sharing**: With one Google Ads developer token shared across tenants, how do we fairly distribute the 15,000 daily operations? Priority queue? Per-tenant quotas?

2. **Sync windows**: Should tenants be able to choose their sync time, or is 5 AM UTC fixed?

3. **Data retention**: How long do we keep historical data for churned tenants? Immediate deletion for HIPAA, or grace period?

4. **Manual sync triggers**: Should tenants be able to request an immediate sync, or only rely on the daily schedule?

These can be decided during implementation.
