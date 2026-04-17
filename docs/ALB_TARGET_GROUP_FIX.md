# ALB Target Group Isolation Fix

**Date:** 2026-03-27
**Branch:** feat/sso-saml-authentication-86e00fxe7
**Ticket:** ClickUp — Staging routing to production backend

---

## Problem

The staging environment (`api-staging.clarionlabs.ai`) was routing API requests to production backends, causing staging operations to execute against the production database (`clarion_postgres`).

Discovered on 2026-03-26 during SSO/SAML feature staging testing. A user created via `staging.clarionlabs.ai/saas/register` appeared in the production database.

### Root Cause

The production ECS service (`clearpath-backend`) was registered to **two** target groups:

- `clearpath-prod-tg/d9251a33a3293b2a` — used by the production ALB
- `clearpath-backend-tg/07b076e45f5aa828` — used by the staging ALB

The staging ECS service (`clearpath-backend-staging`) was registered to **one** target group:

- `clearpath-backend-tg/07b076e45f5aa828` — shared with production

This meant `clearpath-backend-tg` contained 4 production tasks + 1 staging task. When the staging ALB forwarded traffic to this target group, ~80% of requests hit production backends connected to `clarion_postgres` (prod DB) instead of `clarion_postgres_staging`.

### Impact

- **Data integrity:** Staging test data written to production database
- **Security:** Staging users/orgs created in production with test credentials
- **Testing:** Impossible to validate staging deployments — requests randomly hit either environment, causing intermittent 500s, 401s, and CORS errors

---

## Architecture (Before Fix)

```
api.clarionlabs.ai
  └─ ClarionLabs-lb-ssl-certificate (Production ALB)
       └─ HTTPS :443 default → clearpath-prod-tg
            └─ 3 production tasks (correct)

api-staging.clarionlabs.ai
  └─ clearpath-alb (Staging ALB)
       └─ HTTPS :443 default → clearpath-backend-tg (SHARED)
            ├─ 4 production tasks ← WRONG
            └─ 1 staging task
```

**Key finding:** Production and staging use separate ALBs. Production was never at risk of receiving staging traffic. The issue was one-directional — only staging was affected.

---

## Architecture (After Fix)

```
api.clarionlabs.ai
  └─ ClarionLabs-lb-ssl-certificate (Production ALB)
       └─ HTTPS :443 default → clearpath-prod-tg
            └─ 3 production tasks

api-staging.clarionlabs.ai
  └─ clearpath-alb (Staging ALB)
       └─ HTTPS :443 default → clearpath-staging-tg (NEW, DEDICATED)
            └─ 1 staging task
```

---

## Changes Made

### 1. Created dedicated staging target group

```
Name:            clearpath-staging-tg
ARN:             arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-staging-tg/5ca246d4d9689514
Protocol:        HTTP
Port:            80
Target Type:     ip
VPC:             vpc-0f8a106444adaf243
Health Check:    GET /health (HTTP, 30s interval, 2 healthy / 3 unhealthy threshold)
```

### 2. Recreated staging ECS service

ECS does not allow modifying target group assignments on an existing service. The staging service was deleted and recreated with the new target group.

```
Service:         clearpath-backend-staging
Cluster:         clearpath-prod
Task Definition: clearpath-backend-staging:14
Desired Count:   1
Launch Type:     FARGATE
Load Balancer:   clearpath-staging-tg (container: nginx, port: 80)
Subnets:         subnet-089b98fccbc590247, subnet-08d4c54a342129324
Security Group:  sg-093af133e442f1a78
Execute Command: Enabled
```

### 3. Updated staging ALB listener

The HTTPS listener on `clearpath-alb` was modified to forward to the new target group.

```
Listener:        arn:aws:elasticloadbalancing:us-east-2:101248947959:listener/app/clearpath-alb/e53b02dac92a6053/cb1ae2186e531646
Before:          default → clearpath-backend-tg/07b076e45f5aa828
After:           default → clearpath-staging-tg/5ca246d4d9689514
```

### 4. No production changes

The production ALB (`ClarionLabs-lb-ssl-certificate`), its listener, `clearpath-prod-tg`, and the production ECS service (`clearpath-backend`) were not modified.

Note: The production ECS service still has `clearpath-backend-tg` in its load balancer configuration. This is a no-op — that target group is no longer referenced by any ALB listener, so no traffic reaches it. Removing it would require recreating the production service, which carries unnecessary risk.

---

## Verification

After the fix, the following was confirmed:

- `clearpath-staging-tg` — 1 healthy target (staging task IP only)
- `clearpath-prod-tg` — 3 healthy targets (production task IPs only)
- Staging ALB HTTPS listener → `clearpath-staging-tg`
- Production ALB HTTPS listener → `clearpath-prod-tg` (unchanged)
- Production service: 3/3 running, ACTIVE (unchanged)
- Staging service: 1/1 running, ACTIVE

---

## Post-Fix: Placeholder Rule for clearpath-backend-tg

After switching the staging ALB listener to `clearpath-staging-tg`, `clearpath-backend-tg` lost its load balancer association. This broke production deploys because the production ECS service is still registered to `clearpath-backend-tg`, and ECS requires all target groups to have an associated ALB on service updates.

**Temporary fix applied:** A placeholder listener rule (priority 99) was added to the staging ALB:
- Host condition: `clearpath-backend-tg-placeholder.internal` (never matches real traffic)
- Action: forward to `clearpath-backend-tg`
- Rule ARN: `arn:aws:elasticloadbalancing:us-east-2:101248947959:listener-rule/app/clearpath-alb/e53b02dac92a6053/cb1ae2186e531646/1e9c96de8d73cd3b`

This re-establishes the ALB association so ECS is satisfied, without routing any real traffic.

## Remaining Cleanup (Requires Maintenance Window)

- **Recreate production ECS service** with only `clearpath-prod-tg` (remove `clearpath-backend-tg` registration). ECS does not allow modifying load balancer config on an existing service — the service must be deleted and recreated. Requires careful orchestration to minimize downtime.
- **Delete placeholder listener rule** once production service no longer references `clearpath-backend-tg`.
- **Delete `clearpath-backend-tg`** once no service references it.
- **Audit production database:** Check for test data written during the period staging was routing to production (before 2026-03-27). Search for users/orgs created with test emails (e.g., `STAGING@STAGINGDATABASE.COM`).

---

## Target Group Reference

| Target Group | ARN Suffix | Used By | Contains |
|---|---|---|---|
| `clearpath-prod-tg` | `d9251a33a3293b2a` | Production ALB (HTTPS default) | Production tasks only |
| `clearpath-staging-tg` | `5ca246d4d9689514` | Staging ALB (HTTPS default) | Staging tasks only |
| `clearpath-backend-tg` | `07b076e45f5aa828` | **None** (orphaned) | Production tasks (auto-registered by ECS, no traffic) |
