# Email Service — Full Audit & Branch Changes

Audit performed on `feat/saas-launch-batch-2` (working tree includes uncommitted
SES bounce-pipeline work).

All outbound mail flows through `EmailService` in `app/services/email_service.py`,
which wraps SMTP (currently `email-smtp.us-east-2.amazonaws.com`). The singleton
`email_service` is the canonical entry point — every send site below ultimately
calls `email_service.send_email(...)` or `email_service.send_bulk_email(...)`.

---

## 1. EmailService surface

### Generic primitives
| Method | Purpose |
|---|---|
| `send_email(to_email, subject, body_html, body_text=None)` | Single recipient. Pre-send suppression check, SES Configuration Set tagging, SMTP STARTTLS, bool return |
| `send_bulk_email(to_emails, subject, body_html, body_text=None)` | Iterates `send_email` per recipient; returns `{"success", "failed", "failed_emails"}` |

### Templated methods (one per scenario)
| Method | Subject template |
|---|---|
| `send_campaign_alert_email` | `Campaign Alert: {name} - {alert_type}` |
| `send_weekly_digest_email` | `Your Weekly Campaign Performance Digest` |
| `send_verification_email` | `Verify Your Email Address` |
| `send_password_reset_email` | `Reset Your ClarionLabs.AI Password` |
| `send_password_changed_email` | `Your ClarionLabs.AI Password Was Changed` |
| `send_account_lockout_email` | `Security Alert: Your ClarionLabs.AI Account Has Been Locked` ⚠️ defined twice |
| `send_trial_expiring_email` | `Your ClarionLabs.AI trial expires in N day(s)` |
| `send_trial_expired_email` | `Your ClarionLabs.AI free trial has expired` |
| `send_invitation_email` | `You've been invited to join {org} on ClarionLabs.AI` |
| `send_welcome_email` | `Welcome to ClarionLabs.AI — Let's Get Started` |
| `send_connect_platforms_email` | `Connect Your First Platform in 2 Minutes` |
| `send_invite_team_email` | `Your Team is Missing Out` |
| `send_first_insights_email` | `Your First Insights Are Ready` |
| `send_power_features_email` | `5 Things Most Users Miss` |
| `send_checkin_email` | `How's It Going? We're Here to Help` |
| `send_deletion_requested_email` | `ClarionLabs.AI — Account Deletion Requested` |
| `send_deletion_cancelled_email` | `ClarionLabs.AI — Account Deletion Cancelled` |
| `send_deletion_reminder_email` | `ClarionLabs.AI — Account Deletion in N Day(s)` |

> **Lint flag:** `send_account_lockout_email` is defined twice in
> `email_service.py` (lines 632 and 1000). Python silently keeps the second
> definition; the first is dead code. Worth deleting in cleanup.

---

## 2. Every email send site in the system

Grouped by trigger category. All call sites listed are the only places in
`app/` that initiate a send (verified via grep on `email_service.`,
`EmailService(`, `smtplib`, and every templated method name).

### 2.1 Authentication & account lifecycle (`app/routes/auth_api.py`)
| Trigger | Line | Method | Notes |
|---|---|---|---|
| Failed-login lockout (initial trip) | 309 | `send_account_lockout_email` | Fire-and-forget; lockout duration grows with repeats |
| Failed-login lockout (subsequent) | 425 | `send_account_lockout_email` | Same template, second call site |
| Forgot-password request | 689 | `send_password_reset_email` | Sent via `BackgroundTasks` from `_send_password_reset_email_bg` |
| Password successfully changed | 702 | `send_password_changed_email` | BackgroundTasks helper |
| GDPR deletion requested | 960 | `send_deletion_requested_email` | Inline; failure logged but not surfaced |
| User cancels own deletion | 1011 | `send_deletion_cancelled_email` | Inline |
| Admin override → cancel deletion | 1068 | `send_deletion_cancelled_email` | Inline; swallows exceptions |

### 2.2 SaaS registration (`app/routes/saas_api.py`)
| Trigger | Line | Method | Notes |
|---|---|---|---|
| Org/user registration → verify email | 323 | `send_verification_email` | BackgroundTasks helper `_send_verification_email_bg` |
| Org/user registration → welcome | 338 | `send_welcome_email` | Helper also stamps `org.settings.onboarding.emails_sent.day_0` |
| Resend verification banner | 792 | `send_verification_email` | Inline; rate-limited 3/hr/user via Redis |

### 2.3 Team invitations (`app/routes/saas_invitation_api.py`)
| Trigger | Line | Method | Notes |
|---|---|---|---|
| Admin invites a teammate | 94 | `send_invitation_email` | Token signed accept URL; failure logged with masked email |

### 2.4 Support pipeline (`app/routes/saas_support_api.py`)
| Trigger | Line | Method | Notes |
|---|---|---|---|
| In-app "Support" form submit | 90 | `send_email` | `to_email="support@clarionlabs.ai"`; raises 500 on failure |
| In-app "Feature request" submit | 146 | `send_email` | Same hardcoded support inbox |

### 2.5 CRM — outbound to leads/contacts
| Source | Line | Method | Notes |
|---|---|---|---|
| `routes/crm/leads.py` — bulk lead email blast | 611 | `send_bulk_email` | Skips `do_not_contact` stage; appends unsubscribe footer |
| `routes/crm/leads.py` — single lead email | 1567 | `send_email` | ⚠️ Instantiates a **fresh** `EmailService()` instead of using the singleton — works, but inconsistent |
| `routes/crm/contacts.py` — bulk contact email blast | 798 | `send_bulk_email` | Same skip + footer pattern |

### 2.6 CRM internal notifications
| Source | Line | Method | Notes |
|---|---|---|---|
| `services/crm_notification_service.py` — per-event email | 111 | `send_email` | Gated on user CRM email preference for that event type |
| `services/crm_workflow_engine.py` — workflow rule "email blast" action | 273 | `send_bulk_email` | Resolves recipients by org role + explicit address list, dedupes |

### 2.7 Lead-reply notifications (Mac Mini SMS pipeline)
| Source | Line | Method | Notes |
|---|---|---|---|
| `workers/mac_mini_polling_tasks.py` | 295 | `send_email` | When poller detects new SMS reply, pages each watching org user |
| `routes/device_api.py` | 183 | `send_email` | Same notification triggered when device pushes a reply via API |

### 2.8 Recurring background jobs
| Source | Line | Method | Schedule |
|---|---|---|---|
| `workers/trial_tasks.py` — trial expired | 52 | `send_trial_expired_email` | Daily; flips org to `trial_expired` |
| `workers/trial_tasks.py` — trial expiring reminders | 114 | `send_trial_expiring_email` | Daily; sends at ~3d and ~1d remaining |
| `workers/onboarding_email_tasks.py` — drip days 1/3/5/7/10 | 140 | `send_connect_platforms_email` / `send_invite_team_email` / `send_first_insights_email` / `send_power_features_email` / `send_checkin_email` | Daily 9 AM UTC; method dispatched via `getattr` from `DRIP_SCHEDULE` |
| `workers/gdpr_tasks.py` — pending-deletion reminder | 50 | `send_deletion_reminder_email` | Daily; targets users within reminder window of `deletion_scheduled_for` |
| `workers/insight_digest_tasks.py` — weekly digest per org admin | 550 | `send_weekly_digest_email` | Weekly; iterates per-org admin rows |
| `workers/data_validation_tasks.py` — data-quality duplicates alert | 143 | `send_email` | Fires to fixed `_ALERT_RECIPIENT` when duplicates detected |
| `core/task_manager.py` — campaign alert thresholds | 339 | `send_campaign_alert_email` | Driven by per-user `UserEmailPreference.campaign_alerts_enabled` |
| `core/task_manager.py` — legacy weekly digest path | 442 | `send_weekly_digest_email` | `UserEmailPreference.weekly_digest_enabled`; coexists with the per-org path above |

### 2.9 BEN coverage alerts ⚠️ broken
| Source | Line | Method | Notes |
|---|---|---|---|
| `workers/ben_eligibility_tasks.py` | 259 | `send_email` (free function) | **Never sends.** Imports `send_email` as a free function from `app.services.email_service` — that module exports no such symbol. The `try: from ... import send_email except ImportError` swallows the failure and the task returns `{"sent": 0, "logged": N}`. Coverage-lapse alerts are silently dropped. Should be migrated to `email_service.send_email(...)`. |

### 2.10 Send-site count summary
- Auth/account: 7
- SaaS registration: 3
- Invitations: 1
- Support pipeline: 2
- CRM outbound: 3
- CRM internal: 2
- Lead-reply: 2
- Background jobs (working): 8
- Background jobs (broken): 1

**Total: 28 distinct call sites** funneling through one SMTP transport.

---

## 3. Branch changes — email service scope only

The `feat/saas-launch-batch-2` branch contains a large unrelated dashboard
redesign as well as the SES bounce/complaint pipeline. **This section covers
only the email-service-related changes.**

### 3.1 What it adds (functional summary)

A SES → SNS → webhook → suppression-list feedback loop:

1. SES is configured (AWS-side, separate runbook) to publish every Bounce and
   Complaint event to an SNS topic.
2. SNS HTTPS-POSTs each event to `POST /webhooks/ses`.
3. The webhook verifies the SNS signature against AWS's signing certificate,
   dedupes on `MessageId`, records the event in `email_delivery_events`, and
   for permanent bounces + all complaints adds the recipient to
   `email_suppressions`.
4. `EmailService.send_email` consults the suppression list before every
   outbound message and short-circuits if the address is suppressed.
5. Outbound mail is tagged with `X-SES-CONFIGURATION-SET` so SES knows which
   Configuration Set's event destinations apply.

Net result: bounces/complaints stop accumulating against sender reputation,
and every non-delivery is auditable.

### 3.2 Modified files

| File | Change |
|---|---|
| `app/core/config.py` | Adds `AWS_REGION`, `AWS_SES_BOUNCE_TOPIC_ARN`, `AWS_SES_CONFIGURATION_SET`, `AWS_SES_SIGNATURE_VERIFY_ENABLED` to the `Settings` class |
| `app/main.py` | Imports `ses_webhook_api` and registers `app.include_router(ses_webhook_api.router)` |
| `app/middleware/csrf_protection.py` | Adds `/webhooks/ses` to `_EXEMPT_PATH_PREFIXES` so SNS server-to-server POSTs aren't blocked |
| `app/models/sqlalchemy_models.py` | Adds `EmailDeliveryEvent` and `EmailSuppression` ORM models (both global, no `organization_id`) |
| `app/services/email_service.py` | Adds pre-send `is_suppressed(to_email)` gate that returns `False` (skip) for suppressed recipients; sets `X-SES-CONFIGURATION-SET` header when `AWS_SES_CONFIGURATION_SET` is set |
| `requirements.txt` | Adds `cryptography>=41,<46` (X.509 + RSA for SNS signature verification) |
| `.gitignore` | Adds `analysis.md` |

### 3.3 New files

| File | Purpose |
|---|---|
| `alembic/versions/151_email_bounce_handling.py` | Idempotent migration creating `email_delivery_events` (unique idx on `sns_message_id`) and `email_suppressions` (unique idx on `email`) |
| `app/routes/ses_webhook_api.py` | `POST /webhooks/ses` — handles `SubscriptionConfirmation` (auto-confirms by GETing `SubscribeURL`), `UnsubscribeConfirmation`, and `Notification`. Idempotent on `MessageId`. Suppression policy: permanent bounces + all complaints |
| `app/services/email_suppression.py` | `is_suppressed(email)` (fail-open on DB error so transient hiccups never block sends) + `add_suppression(db, email, reason, source_event_id)` (race-safe via `IntegrityError` catch) |
| `app/services/sns_signature.py` | Pure SNS signature verifier per AWS spec — AWS host regex guard, SHA1/SHA256 dispatch on `SignatureVersion`, 1h-TTL cert cache |
| `docs/SES_BOUNCE_SETUP.md` | AWS-side runbook for the SNS topic, access policy, subscription, Configuration Set, env vars, migration, and smoke test |
| `tests/test_sns_signature.py` | Coverage for the signature verifier |
| `tests/test_email_suppression.py` | Coverage for `is_suppressed` / `add_suppression` |
| `tests/test_ses_webhook.py` | Coverage for the webhook route (signature gate, dedupe, suppression policy) |

### 3.4 Settings added (env vars)

| Key | Default | Purpose |
|---|---|---|
| `AWS_REGION` | `us-east-2` | Used by SNS host regex and downstream AWS clients |
| `AWS_SES_BOUNCE_TOPIC_ARN` | unset | SNS topic ARN for documentation/diagnostics; not consumed by code path directly |
| `AWS_SES_CONFIGURATION_SET` | unset | Tag value for the `X-SES-CONFIGURATION-SET` SMTP header. No-op when unset |
| `AWS_SES_SIGNATURE_VERIFY_ENABLED` | `true` | Bypass switch for tests/CI to POST synthetic SNS payloads without forging certs |

### 3.5 Database schema added

**`email_delivery_events`** — audit log of every SNS-delivered event
- `id` (uuid PK)
- `sns_message_id` (unique idx) — dedupe key
- `event_type` — `Bounce` | `Complaint` | `Delivery` | etc.
- `bounce_type`, `bounce_subtype`, `complaint_feedback_type`
- `recipient_email` (indexed, lowercased)
- `original_message_id` — SES message ID of the original outbound
- `payload` (JSONB) — full SES event for forensics
- `created_at`

**`email_suppressions`** — global suppression list
- `id` (uuid PK)
- `email` (unique idx, lowercased)
- `reason` — `hard_bounce` | `complaint` | `manual`
- `source_event_id` — back-reference to the triggering `email_delivery_events` row
- `created_at`

### 3.6 Behavior change at every existing send site

The 28 send sites listed in §2 are unchanged — they still call the same
`email_service` methods. The behavior change is centralized at
`email_service.send_email` (the single chokepoint they all funnel through):

- **Before:** every call SMTP-sent the message
- **After:** every call first checks `is_suppressed(to_email)` and short-circuits
  with a `WARNING Skipping send to {addr}: address is on the suppression list`
  log line, returning `False` to the caller

Callers that handle the `bool` return (e.g. `send_bulk_email` increments its
`failed` counter; lead/contact bulk-blast endpoints already log failures)
degrade gracefully. Callers that ignore the return (most fire-and-forget
backgrounds) simply skip silently — which is the intended behavior.

### 3.7 Operational status

Code is complete and tested locally. **Outstanding work is AWS-side**, per
`docs/SES_BOUNCE_SETUP.md`:

1. Create SNS topic + access policy granting `ses.amazonaws.com` publish
2. Subscribe the HTTPS endpoint with raw delivery **off**
3. Create SES Configuration Set with Hard Bounce + Complaint event destination
4. Add the 4 env vars to `clearpath/staging/env` then `clearpath/prod/env`
   in Secrets Manager and rotate ECS tasks
5. Run migration `155_email_bounce_handling` via ECS one-off task
6. Smoke test on staging via `bounce@simulator.amazonses.com` and
   `complaint@simulator.amazonses.com`

### 3.8 Cleanup items surfaced by this audit (not on this branch)

- `send_account_lockout_email` is duplicated in `email_service.py` (lines 632
  and 1000). Delete the first definition.
- `workers/ben_eligibility_tasks.py:231` imports a nonexistent free function
  `send_email`; coverage-lapse alerts are silently dropped. Migrate to
  `email_service.send_email(...)`.
- `routes/crm/leads.py:1564` instantiates `EmailService()` instead of using
  the `email_service` singleton. Functionally equivalent, but one config-load
  per send is wasteful and inconsistent with every other call site.
