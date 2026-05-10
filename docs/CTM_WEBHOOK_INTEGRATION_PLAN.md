# CTM Webhook Integration — Per-Org Real-Time Lead Capture

## Context

ClarionLabs is building a standalone CRM. Behavioral health facilities use **CallTrackingMetrics (CTM)** as the middleman between their Google Ads/website lead sources and Salesforce — when a call comes into CTM, an existing CTM↔Salesforce integration auto-creates the lead in Salesforce.

We need to replicate that flow for Clarion: when a CTM activity (call, form, SMS) arrives for an org, it should land in that org's CRM tables in real time, attributed to the correct organization.

**What already exists** (discovered during exploration):
- A CTM webhook endpoint already exists: [app/routes/crm/ctm_lead_sync.py](../app/routes/crm/ctm_lead_sync.py) routes to `create_prospect_from_source()` in [app/services/crm_prospect_intake.py](../app/services/crm_prospect_intake.py).
- An OAuth-based CTM connection already runs in CPTS (analytics sync).
- Webhook auth today (`verify_ctm_webhook` in [app/core/security.py:765](../app/core/security.py#L765)) only does a string compare on a single global `?secret=` query param — **not per-org and not signature-verified**.
- A `CTMCredentialsModal` and CTM tile already exist in [SaaSConnections.tsx](../Front_End_UI/clearpath-ui/src/pages/saas/SaaSConnections.tsx) for the OAuth/API-key half.

**What's missing**:
1. Per-org webhook config (signing secret, mapping of CTM `account_id` → `organization_id`, enabled flag).
2. True HMAC-SHA1 + Base64 signature verification (CTM's actual scheme).
3. Tracking-number-to-source/campaign mapping so leads are attributed properly.
4. Lead routing rules so a CTM-sourced lead lands on the right rep/queue.
5. A frontend "CTM Real-Time Lead Capture" section in the existing CTM integration UI.

This plan covers all of that as a per-org onboarding flow that any new Clarion customer goes through during setup.

---

## CTM-Side Setup (per facility / per CTM sub-account)

The CTM admin needs to create a webhook per sub-account (or one Global Automation webhook on Sales Engage/Connect plans).

**Configuration in CTM dashboard** (Settings → Integrations → Webhooks, or Flows → Global Automation → Webhooks):

| Setting | Value |
|---|---|
| URL | `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook` (no `?secret=` — signature replaces it) |
| Method | POST, JSON |
| **Triggers** | Three webhooks per sub-account: **(1) Call Started/Received** for speed-to-lead, **(2) Call Completed** for duration/recording, **(3) Post-Processing Complete** for transcript/PPC attribution. All three keyed on the same `callid` so the receiver upserts. |
| Form/SMS | Add a 4th webhook for **Form Submission** and **SMS/Chat Received** events (CTM treats them as activities under the same engine). |
| Filters | Leave empty for phase 1 (capture everything). Tag-based filters can be added later for "first-time caller" workflows. |
| Custom headers | None needed — CTM's `X-CTM-Signature` + `X-CTM-Time` headers handle auth. |

**Why three webhooks for calls**: CTM does not auto-fire enrichment events. The first webhook gets the lead into CRM in <2s (speed-to-lead matters for behavioral health), the second adds call outcome, the third backfills transcript/PPC data when CTM finishes processing. Each webhook hits the same endpoint; the receiver upserts on `callid`.

**Onboarding doc**: A short markdown guide ([docs/CTM_WEBHOOK_SETUP.md](CTM_WEBHOOK_SETUP.md)) with screenshots is created and the URL is displayed in the frontend so customer admins can self-serve.

---

## Per-Org Onboarding Flow (the user journey)

When a new org signs up:
1. Admin connects CTM via existing OAuth/API-key flow (already works — populates `OrganizationOAuthConnection` with `service='ctm'`, gives us `ctm_account_id` and the API secret key).
2. Admin opens **Settings → Integrations → CTM** and sees two cards: "Analytics Sync" (existing OAuth, untouched) and **new** "Real-time Lead Capture".
3. In the Lead Capture card, admin clicks "Enable" → a per-org webhook signing secret is generated server-side and shown once.
4. Admin copies the webhook URL + signing secret into CTM (instructions inline).
5. Admin clicks "Test webhook" — backend simulates a CTM payload and confirms the round trip.
6. Admin proceeds to **Tracking Number Management** (auto-discovered from CTM's API) and labels each number with source/campaign/facility.
7. Admin proceeds to **Lead Routing Rules** to set how incoming CTM leads are assigned (default round-robin or custom).
8. Done. Real-time leads start flowing.

---

## Backend Changes

### 1. New table: `ctm_webhook_config` (per-org)

Migration in [alembic/versions/](../alembic/versions/) — idempotent (`if 'ctm_webhook_config' not in existing_tables`).

```
ctm_webhook_config
  id (uuid, pk)
  organization_id (fk → organizations, unique)   ← per-org, one row
  ctm_account_id (string, indexed)               ← CTM sub-account ID, the routing key
  signing_secret_encrypted (text)                ← encrypted via app.core.encryption.encrypt_token
  enabled (bool, default false)
  last_webhook_at (timestamp, nullable)
  last_webhook_status (string, nullable: 'ok' | 'signature_failed' | 'org_not_found' | 'error')
  last_error_message (text, nullable)
  webhooks_received_today (int, default 0)
  created_at, updated_at
```

Why a new table instead of reusing `OrganizationOAuthConnection`: webhooks aren't OAuth (no token refresh, no expiry, different auth model) and the OAuth row may exist without webhooks being enabled (and vice versa). Keeping them separate matches the two-cards-one-page UX.

### 2. New table: `ctm_tracking_number_mapping` (per-org, multiple rows)

```
ctm_tracking_number_mapping
  id (uuid, pk)
  organization_id (fk, indexed)
  ctm_tracking_number_id (string)                ← CTM's internal ID
  phone_number (string, normalized E.164)
  source_label (string)                          ← e.g. "Google Ads - Brand"
  campaign_label (string, nullable)
  facility_id (fk → crm_facilities, nullable)    ← for multi-facility orgs
  is_active (bool, default true)
  created_at, updated_at
  unique(organization_id, ctm_tracking_number_id)
```

### 3. New table: `ctm_lead_routing_rule` (per-org, ordered)

```
ctm_lead_routing_rule
  id (uuid, pk)
  organization_id (fk, indexed)
  priority (int)                                 ← lower = evaluated first
  name (string)
  match_type (enum: 'tracking_number', 'source', 'facility', 'time_of_day', 'any')
  match_value (string, nullable)                 ← e.g. tracking_number_id or "Google Ads"
  assignment_type (enum: 'round_robin', 'specific_user', 'queue', 'unassigned')
  assignment_target (string, nullable)           ← user_id or queue name
  is_active (bool)
  created_at, updated_at
```

Default rule seeded on first save: priority 999, match_type='any', assignment_type='round_robin'. This guarantees every lead gets assigned even if no custom rule matches.

### 4. Upgrade `verify_ctm_webhook` in [app/core/security.py](../app/core/security.py)

Replace the single global secret + string compare with **per-org HMAC-SHA1 signature verification**:

- Read `X-CTM-Signature` and `X-CTM-Time` headers (CTM's actual scheme — confirmed from CTM docs, **SHA1 not SHA256**, base64-encoded).
- Read `account_id` from the parsed payload.
- Look up `ctm_webhook_config` row by `ctm_account_id`.
- Compute `base64(hmac_sha1(signing_secret, x_ctm_time + raw_body))`.
- `hmac.compare_digest` against signature header.
- Reject timestamps older than 5 minutes (replay protection).
- On success, return the resolved `organization_id` so the route handler can use it directly.

Move the verifier to a request-body-aware dependency since it needs the raw body to compute the HMAC.

### 5. Update [app/routes/crm/ctm_lead_sync.py](../app/routes/crm/ctm_lead_sync.py)

- Drop the `?org_id=` query param. Org is resolved from `ctm_webhook_config.ctm_account_id` lookup inside the verifier.
- Drop the `?secret=` query param. Replaced by HMAC.
- Add **tracking-number enrichment**: after parsing payload, look up `ctm_tracking_number_mapping` by `tracking_number_id` to populate `source_label`, `campaign_label`, and `facility_id` on the new prospect.
- Add **routing-rule application**: after `create_prospect_from_source`, evaluate `ctm_lead_routing_rule` rows in priority order and set `assigned_to_user_id`.
- Update `ctm_webhook_config.last_webhook_at` / `last_webhook_status` for the connection-status indicator in the UI.
- Keep all existing logic: phone-hash dedup, Redis idempotency on `callid`, disposition map, workflow rule evaluation, audit log.

### 6. New CRUD endpoints in `app/routes/saas/ctm_webhook_settings.py`

All require admin auth + RLS-scoped `get_db()`:

- `GET /saas/ctm/webhook-config` → returns config + status (last received, count today, error)
- `POST /saas/ctm/webhook-config/enable` → generates secret, returns it once (not persisted in plaintext after this response), saves encrypted secret
- `POST /saas/ctm/webhook-config/regenerate-secret` → rotates secret
- `POST /saas/ctm/webhook-config/test` → fires a synthetic signed payload at our own webhook to verify round-trip
- `DELETE /saas/ctm/webhook-config` → disables (keeps row for re-enable)

- `GET/POST/PUT/DELETE /saas/ctm/tracking-numbers` → CRUD for mappings
- `POST /saas/ctm/tracking-numbers/discover` → fetches numbers from CTM API using existing OAuth connection, pre-populates rows the admin can label

- `GET/POST/PUT/DELETE /saas/ctm/routing-rules` → CRUD with priority reordering
- `POST /saas/ctm/routing-rules/test` → given a sample tracking number/source, return which rule matches and the would-be assignee

### 7. New service: `app/services/ctm_routing_service.py`

`apply_routing_rules(db, org_id, lead, ctm_payload) -> Optional[user_id]`

Pure function that walks `ctm_lead_routing_rule` rows for the org by priority, returns the first match's resolved user_id (round-robin state stored in Redis per-org).

---

## Frontend Changes

All under [Front_End_UI/clearpath-ui/src/pages/saas/](../Front_End_UI/clearpath-ui/src/pages/saas/), reusing the design tokens from [src/lib/clarion-tokens.ts](../Front_End_UI/clearpath-ui/src/lib/clarion-tokens.ts) and the section/badge patterns from [SalesforceMappingWizard.tsx](../Front_End_UI/clearpath-ui/src/pages/saas/SalesforceMappingWizard.tsx).

### New page: `src/pages/saas/CTMIntegration.tsx`

Three sections in collapsible `MappingSection`-style cards:

#### Section 1 — Real-Time Lead Capture (the webhook)

**Why needed**: This is the core of the integration. Without it, leads only flow through the once-a-day analytics sync (CPTS-owned), which is fine for reporting but useless for a sales rep who needs to call back within minutes.

UI elements:
- Status badge: "Connected" (green, last-received timestamp), "Configured but no webhooks received yet" (amber), "Not configured" (gray)
- "Webhook URL" — read-only with copy-to-clipboard button
- "Signing Secret" — generated on enable, shown once with copy-to-clipboard, then masked
- "Regenerate Secret" button (with confirm modal — invalidates existing CTM webhook until they update it)
- "Test Webhook" button (fires synthetic payload, shows green check or error inline)
- Inline setup instructions: "Paste these into CTM at Settings → Integrations → Webhooks. Configure 4 triggers: Call Started, Call Completed, Post-Processing, Form Submission."
- "View setup guide" link → opens [docs/CTM_WEBHOOK_SETUP.md](CTM_WEBHOOK_SETUP.md) rendered in a modal

#### Section 2 — Tracking Number Management

**Why needed**: A single org often runs multiple Google Ads campaigns + organic + paid social, each with its own CTM tracking number. When a webhook arrives, we get a tracking number ID — without a mapping table, all leads look like "CTM Inbound Call" with no campaign attribution. This breaks ROAS reporting and makes it impossible to route "Brand search leads" differently from "competitor leads". Mapping also enables per-facility routing for multi-facility orgs (e.g. a chain with 5 locations each having their own DID).

UI elements:
- "Discover from CTM" button — calls `/saas/ctm/tracking-numbers/discover`, populates the table with numbers pulled from CTM via existing OAuth
- Editable table: phone number | source label | campaign label | facility (dropdown, only if org has multiple facilities) | active toggle
- Inline add row for manual entries
- Save-state bar at bottom (matches the SalesforceMappingWizard "unsaved changes" pattern)

#### Section 3 — Lead Routing Rules

**Why needed**: When 50 CTM leads/day land in CRM, "auto-assign to whoever's free" isn't always right. Behavioral health intake teams typically want: (a) high-intent calls (long talk-time, specific tracking numbers) routed to senior intake counselors; (b) Spanish-language tracking numbers to bilingual reps; (c) overnight calls to an after-hours queue; (d) per-facility leads to that facility's intake team. Without explicit rules, every CRM customer ends up writing custom code or manually triaging.

UI elements:
- Drag-to-reorder list of rules (priority is implicit from order)
- Each rule row: match conditions (dropdowns) + assignment target (user picker or "round-robin within group")
- "Add Rule" button
- A pinned default rule at the bottom: "Otherwise → round-robin all active intake reps" (cannot be deleted, can be edited to a different default)
- "Test a Sample Lead" panel: enter a tracking number + time, see which rule matches and who would be assigned — saves a lot of misconfiguration headaches

### Routing in [src/App.tsx](../Front_End_UI/clearpath-ui/src/App.tsx)

Add `/saas/settings?tab=ctm-integration` to the existing `SaaSUnifiedSettings` tab list. Registered alongside the other integration tabs.

### API client: extend [src/services/saasApi.ts](../Front_End_UI/clearpath-ui/src/services/saasApi.ts)

Add typed methods matching the new backend endpoints (`getCTMWebhookConfig`, `enableCTMWebhook`, `regenerateCTMSecret`, `testCTMWebhook`, `getTrackingNumbers`, `discoverTrackingNumbers`, `saveTrackingNumber`, `getRoutingRules`, `saveRoutingRule`, `testRoutingRule`).

---

## Why This Design

- **Augments existing code, doesn't replace it.** The webhook endpoint, prospect intake service, RLS, encryption, and CTM tile in Connections all already exist and work. We're filling the per-org config gap.
- **OAuth and webhooks stay separate under the hood, unified in the UI.** Customers don't care about the distinction; they connect CTM once and pick what they want enabled.
- **Per-org by construction.** Every routing decision (org resolution, secret verification, tracking-number mapping, rule evaluation) is keyed on `organization_id` derived from `ctm_account_id`. RLS enforces it at the DB layer regardless of code mistakes.
- **Reconciliation comes free.** CPTS analytics sync pulls the same calls daily. A simple cron can compare "calls CPTS saw" vs "calls webhook ingested" and backfill any gaps — same pattern as the SF Dialer Reconciliation memory.
- **Speed-to-lead.** Three webhooks per call gets the lead into CRM in seconds for dialing, then enriches it as data populates. CPTS daily sync alone is too slow.

---

## Critical Files to Modify

**Backend**:
- [app/routes/crm/ctm_lead_sync.py](../app/routes/crm/ctm_lead_sync.py) — drop query-param auth, add tracking-number enrichment + routing rule application
- [app/core/security.py:765](../app/core/security.py#L765) — replace `verify_ctm_webhook` with HMAC-SHA1 verifier
- [app/models/sqlalchemy_models.py](../app/models/sqlalchemy_models.py) — add three new models (config, tracking_number_mapping, routing_rule)
- New migration in [alembic/versions/](../alembic/versions/)
- New: `app/routes/saas/ctm_webhook_settings.py` (registered in [app/main.py](../app/main.py))
- New: `app/services/ctm_routing_service.py`

**Reuse (do not modify)**:
- [app/services/crm_prospect_intake.py](../app/services/crm_prospect_intake.py) — `create_prospect_from_source()` already accepts `ctm_call_id` + lead_source; just pass enrichment fields through
- [app/core/encryption.py](../app/core/encryption.py) — `encrypt_token` / `decrypt_token` for the signing secret
- [app/core/pii_encryption.py](../app/core/pii_encryption.py) — `compute_pii_hash` for phone dedup (already used)
- [app/db/session.py](../app/db/session.py) — `get_db()` handles RLS

**Frontend**:
- New: `Front_End_UI/clearpath-ui/src/pages/saas/CTMIntegration.tsx` (3 sections)
- [Front_End_UI/clearpath-ui/src/services/saasApi.ts](../Front_End_UI/clearpath-ui/src/services/saasApi.ts) — new methods
- [Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx](../Front_End_UI/clearpath-ui/src/pages/saas/SaaSUnifiedSettings.tsx) — add tab
- [Front_End_UI/clearpath-ui/src/App.tsx](../Front_End_UI/clearpath-ui/src/App.tsx) — route registration

**Reuse (do not modify)**:
- [SalesforceMappingWizard.tsx](../Front_End_UI/clearpath-ui/src/pages/saas/SalesforceMappingWizard.tsx) — `MappingSection`, status badge, save-state bar patterns
- [SaaSConnections.tsx](../Front_End_UI/clearpath-ui/src/pages/saas/SaaSConnections.tsx) — `timeAgo()`, `SERVICE_META` for CTM branding
- [src/lib/clarion-tokens.ts](../Front_End_UI/clearpath-ui/src/lib/clarion-tokens.ts) — design tokens

**Docs**:
- New: `docs/CTM_WEBHOOK_SETUP.md` — customer-facing setup guide

---

## Verification

### Backend unit tests (in `tests/test_ctm_webhook.py`)
1. `test_hmac_signature_valid` — signed payload accepted; `organization_id` resolved from `ctm_account_id` lookup
2. `test_hmac_signature_invalid` — bad sig → 403
3. `test_replay_attack_rejected` — `X-CTM-Time` >5min old → 403
4. `test_unknown_account_id` — payload from unconfigured account → 403, `last_webhook_status='org_not_found'` recorded
5. `test_tracking_number_enrichment` — incoming call with mapped tracking number sets `source_label` + `facility_id` on lead
6. `test_routing_rule_application` — incoming call matches rule → lead.assigned_to_user_id set correctly
7. `test_idempotency_on_callid` — same `callid` twice → second is skipped (Redis dedup)
8. `test_late_arriving_transcript_upserts` — second webhook with same callid + transcript field updates same row

### End-to-end (local docker-compose)
1. `docker-compose up -d`
2. Run migration: `docker exec clearpath-backend python -m alembic upgrade head`
3. Open frontend at `localhost:5173/saas/settings?tab=ctm-integration` → enable webhook, copy secret
4. Use the **Test Webhook** button — confirm green check
5. From a separate terminal, send a manually-signed curl request mimicking a CTM call payload — confirm a CRMLead row appears with correct `organization_id`, `source_label`, `assigned_to_user_id`
6. Send the same payload twice — confirm dedup
7. Send a follow-up payload with same `callid` + transcript field — confirm the existing lead is updated

### Production smoke (after deploy via `./scripts/deploy-ecs.sh --env staging`)
1. Configure a real CTM sandbox sub-account against the staging URL
2. Place a test call into the tracking number
3. Confirm: webhook received within 5s, lead created, `last_webhook_at` updates in UI, routing rule fires correctly
4. Wait for post-processing webhook → confirm transcript field populates on the same lead
