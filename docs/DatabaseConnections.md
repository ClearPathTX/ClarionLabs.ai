# ClearPath ML Analytics - Database Connections & Correlations

> **128 tables** across **19 categories** | All on `clarion_postgres` (AWS RDS)
> **Generated:** 2026-02-19

---

## Table of Contents

1. [Global Multi-Tenancy Hub](#1-global-multi-tenancy-hub)
2. [Users & Identity Graph](#2-users--identity-graph)
3. [Lead Lifecycle Pipeline](#3-lead-lifecycle-pipeline)
4. [Google Ads Data Hierarchy](#4-google-ads-data-hierarchy)
5. [Meta Ads Data Hierarchy](#5-meta-ads-data-hierarchy)
6. [GA4 Analytics Tree](#6-ga4-analytics-tree)
7. [B.E.N. Insurance Eligibility Chain](#7-ben-insurance-eligibility-chain)
8. [Mac Mini Fleet & iMessage](#8-mac-mini-fleet--imessage)
9. [Power Dialer & Rep System](#9-power-dialer--rep-system)
10. [AI Analyst & ML Feedback Loop](#10-ai-analyst--ml-feedback-loop)
11. [Website Builder](#11-website-builder)
12. [Chat & Internal Messaging](#12-chat--internal-messaging)
13. [Tasks & Productivity](#13-tasks--productivity)
14. [Prospector (Lead Gen)](#14-prospector-lead-gen)
15. [Microsoft Clarity UX Analytics](#15-microsoft-clarity-ux-analytics)
16. [Notifications & Alerts](#16-notifications--alerts)
17. [Cross-Domain Correlations (The Important Ones)](#17-cross-domain-correlations)
18. [Admits → Ad Platform Attribution (Join Paths)](#18-admits--ad-platform-attribution-join-paths)
19. [Full Entity Relationship Summary](#19-full-entity-relationship-summary)

---

## 1. Global Multi-Tenancy Hub

Every data table (except a few legacy/standalone ones) connects to `organizations` via `organization_id`. This is the **single most important FK** in the entire database, enabling Row-Level Security (RLS) for multi-tenant SaaS.

```
                        ┌──────────────────────┐
                        │    organizations     │
                        │    (11 orgs)         │
                        │    PK: id (uuid)     │
                        └──────────┬───────────┘
                                   │
               organization_id FK on ~120 tables
                                   │
        ┌──────────┬───────────┬───┴───┬──────────┬──────────┐
        │          │           │       │          │          │
     Users    Google Ads   Meta Ads  CRM     B.E.N.    Tasks
     ...etc      ...etc     ...etc   ...etc   ...etc   ...etc
```

**Tables WITHOUT organization_id** (standalone/legacy):
- `alembic_version` (migration tracking)
- `contacts` (public form submissions)
- `assessments` (public assessments)
- `ben_payers` (global payer directory - shared across all orgs)
- `meta_targeting_options` (global Meta targeting catalog)
- `copy_generation_log` / `copy_pattern_weights` (global ML models)
- `clarity_sessions` / `clarity_session_gclids` / `clarity_session_urls` (legacy import)
- `customer_accounts` (legacy Google Ads accounts)
- `saas_users` / `saas_billing_events` / `saas_oauth_connections` / `saas_refresh_tokens` (deprecated SaaS user system)

---

## 2. Users & Identity Graph

Two user systems exist (legacy + current). The current system centers on `users`.

```
                              ┌──────────────────────┐
                              │       users          │
                              │  (40 rows)           │
                              │  PK: id (int)        │
                              │  organization_id     │
                              └──────────┬───────────┘
                                         │
         ┌───────────────┬───────────────┼───────────────┬───────────────┐
         │               │               │               │               │
  ┌──────┴──────┐ ┌──────┴──────┐ ┌──────┴──────┐ ┌──────┴──────┐ ┌─────┴──────┐
  │organization │ │   audit_    │ │   user_     │ │  security_  │ │  revoked_  │
  │  _members   │ │    log      │ │ activities  │ │   events    │ │   tokens   │
  │ (39 rows)   │ │ (604 rows)  │ │ (1.5M rows) │ │ (125 rows)  │ │  (0 rows)  │
  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └────────────┘

  users.id is referenced by:
    - organization_members.user_id
    - audit_log.user_id
    - user_activities.user_id
    - user_email_preferences.user_id
    - conversations.user_id
    - tasks.user_id / tasks.assignee_id
    - campaign_alerts.user_id
    - notifications.user_id
    - llm_token_usage.user_id
    - recommendation_feedback.user_id
    - ben_check_notes.user_id
    - ben_eligibility_checks.assigned_to
    - facility_services.user_id
    - websites.user_id
    - prospector_searches.user_id
    - prospector_folders.user_id
    - prospector_custom_columns.user_id
    - chat_rooms.created_by_user_id
    - chat_room_members.user_id
    - chat_room_messages.sender_id
    - conversation_shares.shared_by_user_id / shared_with_user_id
    - direct_messages.sender_id / recipient_id
    - organization_oauth_connections.connected_by_user_id
    - revoked_tokens.user_id
```

**Legacy SaaS Users** (deprecated, being migrated):
```
  saas_users ──┬── saas_billing_events
               ├── saas_oauth_connections
               └── saas_refresh_tokens
```

**Organizations → Account Connections:**
```
  organizations ──┬── organization_google_ads_accounts ──── oauth_connection_id → organization_oauth_connections
                  ├── organization_meta_ads_accounts   ──── oauth_connection_id → organization_oauth_connections
                  ├── organization_ga4_accounts         ──── oauth_connection_id → organization_oauth_connections
                  └── organization_oauth_connections    (central OAuth store for all services)
```

---

## 3. Lead Lifecycle Pipeline

This is the **core business flow** - leads come in from Meta Ads / forms / calls, get worked by reps, receive messages, and flow into CRM.

```
                    LEAD INGESTION
                         │
          ┌──────────────┼──────────────┐
          │              │              │
    Meta Lead Ads    Zapier/Sheets   CTM Calls
          │              │              │
          └──────────────┼──────────────┘
                         ▼
              ┌─────────────────────┐
              │  power_dialer_leads │  ◄── Main lead table (9,642 rows)
              │  PK: id (int)       │
              └──────────┬──────────┘
                         │
        ┌────────────────┼────────────────┬────────────────┐
        │                │                │                │
        ▼                ▼                ▼                ▼
  ┌───────────┐   ┌───────────┐   ┌───────────┐   ┌───────────────┐
  │  lead_    │   │  dialer_  │   │ ctm_      │   │ crm_          │
  │ messages  │   │  call_    │   │ transfer_ │   │ enhancement   │
  │ (8K rows) │   │ attempts  │   │ correlate │   │ (64K rows)    │
  │ FK: lead_id   │ (10 rows) │   │ (0 rows)  │   │ (parallel CRM)│
  └───────────┘   └───────────┘   └───────────┘   └───────────────┘

  Key cross-references on power_dialer_leads:
    - duplicate_of_id     → self-referential (FK → power_dialer_leads.id)
    - salesforce_lead_id  → Salesforce (external system)
    - imessage_phone_id   → links to Mac Mini device routing
    - ben_patient_id      → ben_patients.id (insurance checks)
    - ben_eligibility_check_id → ben_eligibility_checks.id
    - meta_lead_id        → Meta's lead ID (external)
    - campaign_id/ad_id/adset_id → Meta Ads attribution

  Key cross-references on crm_enhancement:
    - gclid               → Google Ads click attribution
    - campaign_id/ad_group_id → Google Ads hierarchy
    - facebook_lead_id    → Meta Lead Ads
    - facebook_click_id   → Meta click attribution
    - ben_patient_id      → ben_patients.id
    - ben_eligibility_check_id → ben_eligibility_checks.id
    - chat_id             → links to messaging context
    - ctm_call_id         → call_level_data linkage
    - call_note_embedding → pgvector embedding for semantic search
    - keyword/searchterm  → Google Ads search term attribution
    - landing_page_url    → GA4 / Clarity correlation
    - utm_source/medium/campaign → UTM tracking across platforms
```

**Lead Message Routing:**
```
  lead_messages
    ├── lead_id            → power_dialer_leads.id
    ├── mac_mini_device_id → mac_mini_devices.id (which physical device sent it)
    ├── mac_mini_phone_number → the iMessage phone used
    ├── sent_by_user_id    → users.id (which rep sent it)
    ├── routing_type       → geographic / random / direct
    └── routing_state      → 2-letter state code for geo-routing
```

---

## 4. Google Ads Data Hierarchy

Google Ads data flows in a strict hierarchy. Tables share `customer_id` and `campaign_id` as implicit join keys (not always FKs).

```
  google_ads_customer_accounts (17 accounts)
    │
    │  customer_id (join key, not always FK)
    │
    ├── campaign_performance ──── campaign_id
    │     │
    │     ├── ad_group_performance ──── ad_group_id
    │     │     │
    │     │     ├── ads_performance ──── ad_id
    │     │     │
    │     │     ├── keyword_performance ──── keyword_text, match_type
    │     │     │
    │     │     └── search_term_performance ──── search_term (3.7M rows, largest table)
    │     │
    │     └── conversion_actions ──── conversion_action_id
    │
    ├── geographic_performance ──── campaign_id, ad_group_id
    │
    ├── ad_group_performance ──── campaign_id (simplified daily aggregates)
    │
    ├── google_ads_change_events ──── tracks all account changes
    │     └── recommendation_feedback_id → recommendation_feedback.id (ML FEEDBACK LOOP)
    │
    └── google_ads_change_status ──── tracks resource status changes

  ML/Learning tables that reference Google Ads:
    - search_term_keyword_recommendations (campaign_id → campaigns)
    - search_term_negative_recommendations (campaign_id → campaigns)
    - search_term_learnings (patterns learned from search term analysis)
    - ad_grades (ad_id, image_hash → correlates with Meta image analysis)
```

**Implicit Join Keys (not FK-enforced but critical for queries):**
- `customer_id` joins all Google Ads tables
- `campaign_id` joins campaign → ad_group → keyword → search_term levels
- `ad_group_id` joins ad_group → keyword → search_term levels
- `gclid` on `crm_enhancement` and `call_level_data` connects clicks to leads/calls

---

## 5. Meta Ads Data Hierarchy

Meta Ads has a clean, FK-enforced hierarchy:

```
  meta_ads_accounts (24 accounts)
    │ PK: account_id
    │
    ├── meta_ads_campaigns ──── FK: account_id → meta_ads_accounts
    │     │ PK: campaign_id
    │     │
    │     ├── meta_ads_ad_sets ──── FK: campaign_id → meta_ads_campaigns
    │     │     │ PK: adset_id     FK: account_id  → meta_ads_accounts
    │     │     │
    │     │     └── meta_ads_ads ──── FK: adset_id    → meta_ads_ad_sets
    │     │           │ PK: ad_id     FK: campaign_id → meta_ads_campaigns
    │     │           │               FK: account_id  → meta_ads_accounts
    │     │           │               FK: creative_id → meta_ads_creatives
    │     │           │
    │     │           ├── meta_ads_insights_daily ──── FK: ad_id (daily performance)
    │     │           │
    │     │           └── meta_ads_insights_demographics ──── FK: ad_id (age/gender breakdowns)
    │     │
    │     └── (campaign-level aggregations via ad_id joins)
    │
    ├── meta_ads_creatives ──── FK: account_id → meta_ads_accounts
    │     │ PK: creative_id
    │     │ FK: image_hash → meta_ads_images
    │     │ FK: video_id   → meta_ads_videos
    │     │
    │     ├── meta_ads_images ──── FK: account_id → meta_ads_accounts
    │     │     PK: image_hash
    │     │     s3_path → S3 bucket (clarion-meta-ads-media)
    │     │
    │     └── meta_ads_videos ──── FK: account_id → meta_ads_accounts
    │           PK: video_id
    │           s3_path / thumbnail_s3_path → S3 bucket
    │
    ├── meta_ads_sync_log (tracks sync health per account)
    │
    └── meta_targeting_options (global targeting catalog, no org_id)

  Cross-references INTO Meta from other domains:
    - power_dialer_leads.meta_lead_id        → Facebook lead ID
    - power_dialer_leads.campaign_id         → meta_ads_campaigns.campaign_id
    - crm_enhancement.facebook_lead_id       → Facebook lead ID
    - crm_enhancement.facebook_click_id      → Facebook click ID
    - call_level_data.meta_lead_id           → Facebook lead ID
    - call_level_data.fbclid                 → Facebook click ID
    - ml_image_features.image_hash           → meta_ads_images.image_hash (AI analysis)
    - ad_grades.image_hash                   → meta_ads_images.image_hash (ad grading)
```

---

## 6. GA4 Analytics Tree

All 21 GA4 tables fan out from a single mapping table that links GA4 properties to Google Ads accounts.

```
  ga4_property_mapping (7 properties)
    │ PK: id
    │ google_ads_customer_id ←── LINKS GA4 TO GOOGLE ADS
    │ ga4_property_id
    │
    ├── ga4_summary_daily           (top-level daily metrics)
    ├── ga4_traffic_daily           (by channel/source/medium/campaign)
    ├── ga4_acquisition_daily       (by first-user source/campaign)
    ├── ga4_pages_daily             (by page path/title)
    ├── ga4_landing_pages_extended  (by landing page + referrer)
    ├── ga4_geo_daily               (by country/region/city)
    ├── ga4_devices_daily           (by device/browser/OS)
    ├── ga4_events_daily            (by event name)
    ├── ga4_user_types_daily        (new vs returning)
    ├── ga4_hourly_patterns_daily   (by hour + day of week)
    ├── ga4_referrers_daily         (by referrer domain)
    ├── ga4_languages_daily         (by language)
    ├── ga4_scroll_depth_daily      (by page + scroll %)
    ├── ga4_video_engagement_daily  (by video title/URL)
    ├── ga4_outbound_clicks_daily   (by link domain/URL)
    ├── ga4_file_downloads_daily    (by file name/extension)
    ├── ga4_site_search_daily       (by search term)
    ├── ga4_content_groups_daily    (by content group)
    ├── ga4_google_ads_daily        (GA4 view of Google Ads - campaign/keyword level)
    └── ga4_sync_log                (sync health tracking)

  All daily tables: FK property_mapping_id → ga4_property_mapping.id
```

**Key Cross-Domain Link:**
`ga4_property_mapping.google_ads_customer_id` → `google_ads_customer_accounts.customer_id`
This is how GA4 website behavior data connects to Google Ads spend data.

---

## 7. B.E.N. Insurance Eligibility Chain

Clean chain: Patient → Policy → Check → Benefits, plus history and notes.

```
  ben_payers (3,452 payers - GLOBAL, no org_id)
    │ PK: id (Stedi payer ID)
    │
    └── ben_insurance_policies ──── FK: payer_id → ben_payers.id
          │ PK: id (uuid)            FK: patient_id → ben_patients.id
          │
          └── ben_eligibility_checks ──── FK: policy_id → ben_insurance_policies.id
                │ PK: id (uuid)            FK: patient_id → ben_patients.id
                │                          FK: assigned_to → users.id
                │
                ├── ben_benefits ──── FK: check_id → ben_eligibility_checks.id
                │     (208 rows - parsed benefit details)
                │
                ├── ben_check_history ──── FK: check_id → ben_eligibility_checks.id
                │     (180 rows - action log)
                │
                └── ben_check_notes ──── FK: check_id → ben_eligibility_checks.id
                      (0 rows)             FK: user_id → users.id

  ben_patients (31 patients)
    │ PK: id (uuid)
    │ lead_id (uuid) ←── intended to link to a lead, but not FK-enforced
    │
    └── Referenced by:
          - crm_enhancement.ben_patient_id
          - power_dialer_leads.ben_patient_id
```

**Cross-Domain Links from B.E.N.:**
- `crm_enhancement.ben_patient_id` / `ben_eligibility_check_id` / `ben_payer_name` / `ben_coverage_status` → B.E.N. data denormalized onto CRM leads
- `power_dialer_leads.ben_patient_id` / `ben_eligibility_check_id` → same for dialer leads
- Both tables carry denormalized insurance fields: `ben_deductible_remaining`, `ben_oop_remaining`, `ben_copay_amount`, `ben_coinsurance_percent`, `ben_prior_auth_required`

---

## 8. Mac Mini Fleet & iMessage

5 physical Mac Mini devices for geographically-routed iMessage sending.

```
  mac_mini_devices (5 devices)
    │ PK: id (int)
    │ phone_number, hostname, is_active, is_healthy
    │
    ├── mac_mini_health_log (252K rows) ──── FK: device_id → mac_mini_devices.id
    │     (health check results every 30 seconds)
    │
    ├── mac_mini_commands (1 row) ──── FK: device_id → mac_mini_devices.id
    │     (remote command queue)
    │
    └── message_templates (6 templates)
          (welcome/follow-up message templates, no device FK)
          template_type: welcome, day2_followup, etc.

  Cross-Domain Links:
    - lead_messages.mac_mini_device_id → mac_mini_devices.id
    - lead_messages.mac_mini_phone_number → the phone used
    - power_dialer_leads.imessage_phone_id → device routing assignment
```

---

## 9. Power Dialer & Rep System

Reps use the power dialer to call leads, with session tracking and daily stats.

```
  rep_dialer_sessions (14 sessions)
    │ PK: id (int)
    │ rep_id → users.id (implicit, not FK)
    │
    ├── rep_active_calls ──── FK: session_id → rep_dialer_sessions.id
    │     (currently active calls)
    │
    ├── rep_session_events ──── FK: session_id → rep_dialer_sessions.id
    │     (login/logout/pause events)
    │
    └── dialer_call_attempts (10 rows)
          (call_sid, lead_id, rep_id, outcome tracking)

  rep_daily_stats (7 rows)
    (daily aggregated stats per rep - calls, answers, transfers, talk time)

  facilities (19 facilities)
    │ PK: id (varchar/uuid)
    │
    ├── facility_reps ──── FK: facility_id → facilities.id
    │     (which reps are assigned to which facilities)
    │
    ├── facility_rep_assignments (80 rows)
    │     (legacy assignment table - facility_name + rep_id)
    │
    └── facility_services ──── FK: user_id → users.id
          (service codes, daily rates, stay durations)

  ctm_transfer_correlations
    (links Twilio outbound calls to CTM tracking numbers for rep→facility transfers)
    - lead_id → power_dialer_leads.id (implicit)
    - rep_id → reps (implicit)
```

---

## 10. AI Analyst & ML Feedback Loop

The AI system connects conversations to data analysis to recommendations to tracked outcomes.

```
  conversations (304 conversations)
    │ PK: id (int)
    │ FK: user_id → users.id
    │
    ├── messages (1,282 messages) ──── FK: conversation_id → conversations.id
    │     │ (role: user/assistant, content, recommendations jsonb)
    │     │
    │     └── llm_token_usage ──── FK: message_id → messages.id
    │           │                   FK: conversation_id → conversations.id
    │           │                   FK: user_id → users.id
    │           │                   (tracks input/output tokens + costs)
    │           │
    │           └── (1,222 rows tracking ~$X in API costs)
    │
    ├── conversation_shares ──── FK: conversation_id → conversations.id
    │     FK: shared_by_user_id / shared_with_user_id → users.id
    │
    └── recommendation_feedback (1,903 rows)
          │ (tracks whether AI recommendations were implemented + their impact)
          │ campaign_id → Google Ads campaigns
          │ conversation_id → conversations
          │ message_id → messages
          │
          └── google_ads_change_events.recommendation_feedback_id
                → recommendation_feedback.id
                (CLOSES THE LOOP: AI recommends → user implements →
                 Google Ads change detected → impact measured)

  ML Models & Learnings:
    - search_term_learnings (140 patterns - global + per-org)
    - ml_change_learnings (change impact patterns)
    - ml_image_features (796 images analyzed) → meta_ads_images.image_hash
    - ml_visual_patterns (visual performance patterns)
    - ad_grades (15,960 ad grades) → ad_id / image_hash
    - copy_generation_log (AI-generated ad copy tracking)
    - copy_pattern_weights (learned copy patterns)
    - manual_actions (3 manually-tracked actions with before/after metrics)
```

---

## 11. Website Builder

```
  websites (0 rows)
    │ PK: id (int)
    │ FK: user_id → users.id
    │
    ├── website_pages ──── FK: website_id → websites.id
    │     (sections jsonb, SEO meta)
    │
    ├── website_assets ──── FK: website_id → websites.id
    │     (images, files with source attribution)
    │
    └── website_deployments ──── FK: website_id → websites.id
          (GitHub repo + Vercel deployment tracking)
```

---

## 12. Chat & Internal Messaging

```
  chat_rooms (1 room)
    │ PK: id (int)
    │ FK: created_by_user_id → users.id
    │
    ├── chat_room_members ──── FK: room_id → chat_rooms.id
    │     FK: user_id → users.id
    │
    └── chat_room_messages ──── FK: room_id → chat_rooms.id
          FK: sender_id → users.id

  direct_messages (41 messages)
    FK: sender_id → users.id
    FK: recipient_id → users.id
```

---

## 13. Tasks & Productivity

```
  tasks (7,219 tasks)
    │ PK: id (int)
    │ FK: user_id → users.id (creator)
    │ FK: assignee_id → users.id (assigned to)
    │ FK: parent_task_id → tasks.id (subtasks, self-referential)
    │ source: manual | fireflies | ai_analyst
    │
    └── task_tags ──── FK: task_id → tasks.id
          (0 rows)
```

---

## 14. Prospector (Lead Gen)

```
  prospector_searches (0 rows)
    │ PK: id (int)
    │ FK: user_id → users.id
    │ (Google Places API search parameters)
    │
    └── prospects ──── FK: search_id → prospector_searches.id
          │ PK: id (int)
          │ place_id (Google Places ID)
          │
          ├── prospector_folder_assignments ──── FK: prospect_id → prospects.id
          │     FK: folder_id → prospector_folders.id
          │
          └── prospector_custom_column_values ──── FK: prospect_id → prospects.id
                FK: column_id → prospector_custom_columns.id

  prospector_folders ──── FK: user_id → users.id
  prospector_custom_columns ──── FK: user_id → users.id
```

---

## 15. Microsoft Clarity UX Analytics

```
  clarity_sessions (219 sessions)
    │ PK: id (int)
    │ (session analytics: rage clicks, dead clicks, scroll depth, etc.)
    │
    ├── clarity_session_urls ──── FK: session_id → clarity_sessions.id
    │     (pages visited per session)
    │
    └── clarity_session_gclids ──── FK: session_id → clarity_sessions.id
          gclid → JOINS TO Google Ads click data
          campaign_id, utm_source/medium/campaign → ad attribution
```

---

## 16. Notifications & Alerts

```
  campaign_alerts (4 alerts)
    │ PK: id (int)
    │ FK: user_id → users.id
    │ campaign_id → Google Ads campaigns (implicit)
    │
    └── notifications (5,023 notifications) ──── FK: related_alert_id → campaign_alerts.id
          FK: user_id → users.id
          related_campaign_id → Google Ads campaigns (implicit)
```

---

## 17. Cross-Domain Correlations

These are the **highest-value joins** that connect data across different systems. This is where the real analytical power lives.

### A. Lead → Ad Attribution (Google Ads)

| CRM/Lead Field | Joins To | Purpose |
|----------------|----------|---------|
| `crm_enhancement.gclid` | Google Ads click ID | Attribute CRM lead to specific Google click |
| `crm_enhancement.campaign_id` | `campaign_performance.campaign_id` | Which campaign generated this lead |
| `crm_enhancement.ad_group_id` | `ad_group_performance.ad_group_id` | Which ad group generated this lead |
| `crm_enhancement.keyword` | `keyword_performance.keyword_text` | Which keyword triggered the lead |
| `crm_enhancement.searchterm` | `search_term_performance.search_term` | Actual search query that led to lead |
| `crm_enhancement.landing_page_url` | `ga4_pages_daily.page_path` | Which page converted the lead |
| `crm_enhancement.utm_*` | GA4 traffic/acquisition tables | Full UTM attribution chain |
| `call_level_data.gclid` | Google Ads click ID | Attribute phone call to Google click |
| `call_level_data.campaign_id` | `campaign_performance.campaign_id` | Which campaign drove the call |
| `clarity_session_gclids.gclid` | Google Ads click ID | UX session behavior for a Google click |

### B. Lead → Ad Attribution (Meta Ads)

| CRM/Lead Field | Joins To | Purpose |
|----------------|----------|---------|
| `power_dialer_leads.meta_lead_id` | Facebook Lead ID | Link dialer lead to Meta lead form submission |
| `power_dialer_leads.campaign_id` | `meta_ads_campaigns.campaign_id` | Which Meta campaign generated this lead |
| `power_dialer_leads.ad_id` | `meta_ads_ads.ad_id` | Which specific ad generated this lead |
| `power_dialer_leads.adset_id` | `meta_ads_ad_sets.adset_id` | Which ad set generated this lead |
| `power_dialer_leads.form_id` | Meta form ID | Which lead form was filled out |
| `crm_enhancement.facebook_lead_id` | Facebook Lead ID | CRM lead from Meta |
| `crm_enhancement.facebook_click_id` | `call_level_data.fbclid` | Correlate CRM lead with call from Meta click |
| `call_level_data.meta_lead_id` | Facebook Lead ID | Phone call from a Meta lead |
| `call_level_data.fbclid` | Facebook Click ID | Phone call from a Meta click |

### C. Lead → Insurance Eligibility (B.E.N.)

| Lead Field | Joins To | Purpose |
|------------|----------|---------|
| `crm_enhancement.ben_patient_id` | `ben_patients.id` | Link lead to patient record |
| `crm_enhancement.ben_eligibility_check_id` | `ben_eligibility_checks.id` | Link lead to eligibility check |
| `power_dialer_leads.ben_patient_id` | `ben_patients.id` | Same for dialer leads |
| `power_dialer_leads.ben_eligibility_check_id` | `ben_eligibility_checks.id` | Same for dialer leads |

### D. Lead → Messaging (Mac Mini iMessage)

| Field | Joins To | Purpose |
|-------|----------|---------|
| `lead_messages.lead_id` | `power_dialer_leads.id` | All messages for a lead |
| `lead_messages.mac_mini_device_id` | `mac_mini_devices.id` | Which device sent the message |
| `lead_messages.sent_by_user_id` | `users.id` | Which rep sent the message |
| `power_dialer_leads.imessage_phone_id` | Device routing | Which device is assigned to this lead |
| `message_templates.facility_name` | Facility matching | Template selection by facility |
| `message_templates.form_id` / `campaign_id` | Meta form/campaign | Template selection by ad source |

### E. AI Recommendations → Google Ads Changes (ML Feedback Loop)

```
  User asks AI a question
       │
       ▼
  conversations → messages (AI response with recommendations)
       │
       ▼
  recommendation_feedback (tracks: was it implemented? what happened?)
       │
       ▼
  google_ads_change_events.recommendation_feedback_id
  (detected the actual change in Google Ads account)
       │
       ▼
  Measure impact: calls_before vs calls_after, cost_before vs cost_after
       │
       ▼
  search_term_learnings / ml_change_learnings
  (patterns learned for future recommendations)
```

### F. Google Ads ↔ GA4 (Website Behavior for Paid Traffic)

| GA4 Field | Joins To | Purpose |
|-----------|----------|---------|
| `ga4_property_mapping.google_ads_customer_id` | `google_ads_customer_accounts.customer_id` | Links GA4 property to Google Ads account |
| `ga4_google_ads_daily.google_ads_campaign_id` | `campaign_performance.campaign_id` | GA4 view of Google Ads campaign performance |
| `ga4_traffic_daily.session_source/medium` | UTM parameters | Identify paid traffic in GA4 |
| `ga4_landing_pages_extended.landing_page` | `crm_enhancement.landing_page_url` | Which landing pages convert to leads |

### G. Meta Ads → Image/Video AI Analysis

| ML Field | Joins To | Purpose |
|----------|----------|---------|
| `ml_image_features.image_hash` | `meta_ads_images.image_hash` | AI visual analysis of ad images |
| `ad_grades.image_hash` | `meta_ads_images.image_hash` | Ad grading tied to specific images |
| `ad_grades.ad_id` | `meta_ads_ads.ad_id` | Grade linked to specific ad |
| `ml_visual_patterns.account_id` | `meta_ads_accounts.account_id` | Visual patterns per account |
| `copy_generation_log.account_id` | `meta_ads_accounts.account_id` | AI copy generation per account |

### H. Calls → Everything

`call_level_data` is a major junction table connecting calls to multiple domains:

| Call Field | Connects To | Domain |
|------------|-------------|--------|
| `gclid` | Google Ads click | Google Ads |
| `fbclid` | Facebook click | Meta Ads |
| `meta_lead_id` | Facebook lead | Meta Ads |
| `campaign_id` / `ad_group_id` | Google Ads hierarchy | Google Ads |
| `utm_source/medium/campaign` | GA4 traffic data | GA4 |
| `caller_phone` | `power_dialer_leads.phone_number` | CRM |
| `ctm_call_id` | CTM system / `crm_enhancement.ctm_call_id` | CRM |
| `tracking_number` | CTM tracking numbers | Call Tracking |
| `keyword` / `searchterm` | Search term data | Google Ads |
| `landing_page_url` | GA4 pages / Clarity URLs | Website Analytics |

---

## 18. Admits → Ad Platform Attribution (Join Paths)

Admissions (`admitted = true`) are the highest-value conversion event in the system. Both `crm_enhancement` (Google Ads leads) and `power_dialer_leads` (Meta Ads leads) carry the `admitted` boolean AND ad attribution fields **on the same row**, making direct joins possible.

### How `admitted` Gets Set

| Method | Table | Code Location |
|--------|-------|---------------|
| Manual CRM update (single lead) | Both tables | `app/routes/crm/leads.py:635` |
| Bulk CRM update | Both tables | `app/routes/crm/leads.py:400-401` |
| Salesforce webhook (status = "Admitted") | `power_dialer_leads` | `app/routes/salesforce_webhook_api.py:19` |

There is **no automated conversion event fired back** to Google Ads or Meta when `admitted` is set. Attribution is internal only.

### Google Ads — Direct Joins from `crm_enhancement`

`crm_enhancement.campaign_id` is **BigInteger**, matching Google Ads tables exactly. No type casting needed.

```
crm_enhancement (admitted = true)
    │
    ├── campaign_id (BigInteger) ════════► campaign_performance.campaign_id
    │                            ════════► ad_group_performance.campaign_id
    │
    ├── ad_group_id (BigInteger) ════════► ad_group_performance.ad_group_id
    │                            ════════► ads_performance.ad_group_id
    │
    ├── keyword (String) ════════════════► keyword_performance.keyword_text
    │   (already on the same row, no join needed for keyword-level admit analysis)
    │
    ├── searchterm (String) ═════════════► search_term_performance.search_term
    │   (already on the same row, no join needed for search-term-level admit analysis)
    │
    ├── gclid (String) ═════════════════► call_level_data.gclid
    │   (correlate the admit back to the original phone call)
    │
    ├── landing_page_url (Text) ════════► ga4_pages_daily.page_path
    │                           ════════► ga4_landing_pages_extended.landing_page
    │
    └── utm_source / utm_medium / utm_campaign
        (join to GA4 traffic/acquisition tables for website behavior data)
```

**Example: Cost Per Admit by Google Ads Campaign**
```sql
SELECT
    ce.campaign_name,
    COUNT(*) AS total_leads,
    COUNT(CASE WHEN ce.admitted = true THEN 1 END) AS admits,
    ROUND(100.0 * COUNT(CASE WHEN ce.admitted = true THEN 1 END) / NULLIF(COUNT(*), 0), 1) AS admit_rate_pct,
    SUM(cp.cost_micros) / 1000000.0 AS total_spend,
    ROUND(SUM(cp.cost_micros) / 1000000.0 / NULLIF(COUNT(CASE WHEN ce.admitted = true THEN 1 END), 0), 2) AS cost_per_admit
FROM crm_enhancement ce
JOIN campaign_performance cp
    ON ce.campaign_id = cp.campaign_id
    AND ce.organization_id = cp.organization_id
    AND cp.date BETWEEN ce.lead_created_at - interval '1 day' AND ce.lead_created_at + interval '1 day'
WHERE ce.organization_id = '<org_id>'
    AND ce.is_deleted = false
GROUP BY ce.campaign_name
ORDER BY admits DESC;
```

**Example: Admit Rate by Keyword (no join needed)**
```sql
SELECT
    ce.keyword,
    COUNT(*) AS total_leads,
    COUNT(CASE WHEN ce.admitted = true THEN 1 END) AS admits,
    ROUND(100.0 * COUNT(CASE WHEN ce.admitted = true THEN 1 END) / NULLIF(COUNT(*), 0), 1) AS admit_rate_pct
FROM crm_enhancement ce
WHERE ce.keyword IS NOT NULL
    AND ce.organization_id = '<org_id>'
    AND ce.is_deleted = false
GROUP BY ce.keyword
ORDER BY admits DESC;
```

**Example: Admit Rate by Search Term (no join needed)**
```sql
SELECT
    ce.searchterm,
    COUNT(*) AS total_leads,
    COUNT(CASE WHEN ce.admitted = true THEN 1 END) AS admits,
    ROUND(100.0 * COUNT(CASE WHEN ce.admitted = true THEN 1 END) / NULLIF(COUNT(*), 0), 1) AS admit_rate_pct
FROM crm_enhancement ce
WHERE ce.searchterm IS NOT NULL
    AND ce.organization_id = '<org_id>'
    AND ce.is_deleted = false
GROUP BY ce.searchterm
ORDER BY admits DESC;
```

### Meta Ads — Direct Joins from `power_dialer_leads`

`power_dialer_leads.campaign_id` is **String(50)**, matching Meta Ads tables exactly. This is the primary table for Meta lead attribution.

```
power_dialer_leads (admitted = true)
    │
    ├── campaign_id (String) ════════════► meta_ads_campaigns.campaign_id
    │
    ├── ad_id (String) ══════════════════► meta_ads_ads.ad_id
    │                   ══════════════════► meta_ads_insights_daily.ad_id (spend/clicks)
    │                   ══════════════════► meta_ads_insights_demographics.ad_id (age/gender)
    │
    ├── adset_id (String) ═══════════════► meta_ads_ad_sets.adset_id (targeting info)
    │
    ├── form_id (String) ════════════════► Meta form identifier
    │
    └── meta_lead_id (String) ═══════════► Facebook Lead ID (external system)
                               ═══════════► crm_enhancement.facebook_lead_id (cross-table link)
```

**Example: Cost Per Admit by Meta Campaign**
```sql
SELECT
    mc.name AS campaign_name,
    COUNT(DISTINCT pdl.id) AS total_leads,
    COUNT(DISTINCT CASE WHEN pdl.admitted = true THEN pdl.id END) AS admits,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN pdl.admitted = true THEN pdl.id END) / NULLIF(COUNT(DISTINCT pdl.id), 0), 1) AS admit_rate_pct,
    SUM(mid.spend) AS total_spend,
    ROUND(SUM(mid.spend) / NULLIF(COUNT(DISTINCT CASE WHEN pdl.admitted = true THEN pdl.id END), 0), 2) AS cost_per_admit
FROM power_dialer_leads pdl
JOIN meta_ads_campaigns mc
    ON pdl.campaign_id = mc.campaign_id
    AND pdl.organization_id = mc.organization_id
LEFT JOIN meta_ads_ads ma
    ON pdl.ad_id = ma.ad_id
LEFT JOIN meta_ads_insights_daily mid
    ON ma.ad_id = mid.ad_id
    AND mid.date::date BETWEEN pdl.created_at::date - interval '1 day' AND pdl.created_at::date + interval '1 day'
WHERE pdl.organization_id = '<org_id>'
    AND pdl.meta_lead_id IS NOT NULL
    AND pdl.is_deleted = false
GROUP BY mc.name
ORDER BY admits DESC;
```

**Example: Admits by Meta Ad (creative-level attribution)**
```sql
SELECT
    pdl.ad_name,
    pdl.campaign_name,
    COUNT(*) AS total_leads,
    COUNT(CASE WHEN pdl.admitted = true THEN 1 END) AS admits,
    ROUND(100.0 * COUNT(CASE WHEN pdl.admitted = true THEN 1 END) / NULLIF(COUNT(*), 0), 1) AS admit_rate_pct
FROM power_dialer_leads pdl
WHERE pdl.meta_lead_id IS NOT NULL
    AND pdl.organization_id = '<org_id>'
    AND pdl.is_deleted = false
GROUP BY pdl.ad_name, pdl.campaign_name
ORDER BY admits DESC;
```

**Example: Admits by Meta Demographics (age + gender)**
```sql
SELECT
    mid.age,
    mid.gender,
    SUM(mid.spend) AS total_spend,
    COUNT(DISTINCT CASE WHEN pdl.admitted = true THEN pdl.id END) AS admits
FROM power_dialer_leads pdl
JOIN meta_ads_insights_demographics mid
    ON pdl.ad_id = mid.ad_id
WHERE pdl.organization_id = '<org_id>'
    AND pdl.meta_lead_id IS NOT NULL
GROUP BY mid.age, mid.gender
ORDER BY admits DESC;
```

### Cross-Platform: `crm_enhancement` → Meta (Indirect Path)

`crm_enhancement.campaign_id` is BigInteger (Google Ads format), so it does **NOT** directly join to Meta String IDs. To connect a `crm_enhancement` admit to Meta data, go through `power_dialer_leads`:

```
crm_enhancement.facebook_lead_id (String)
        │
        │  match on facebook_lead_id = meta_lead_id
        ▼
power_dialer_leads.meta_lead_id (String)
        │
        ├── .campaign_id → meta_ads_campaigns.campaign_id
        ├── .ad_id       → meta_ads_ads.ad_id
        └── .adset_id    → meta_ads_ad_sets.adset_id
```

```sql
-- CRM Enhancement admits attributed to Meta campaigns (indirect)
SELECT
    mc.name AS meta_campaign,
    COUNT(CASE WHEN ce.admitted = true THEN 1 END) AS admits
FROM crm_enhancement ce
JOIN power_dialer_leads pdl
    ON ce.facebook_lead_id = pdl.meta_lead_id
    AND ce.organization_id = pdl.organization_id
JOIN meta_ads_campaigns mc
    ON pdl.campaign_id = mc.campaign_id
WHERE ce.organization_id = '<org_id>'
    AND ce.facebook_lead_id IS NOT NULL
GROUP BY mc.name
ORDER BY admits DESC;
```

### Join Compatibility Matrix

| Source Table | Target Table | Join Column(s) | Type Match | Works? |
|---|---|---|---|---|
| `crm_enhancement` | `campaign_performance` | `campaign_id` | BigInteger = BigInteger | **Yes** |
| `crm_enhancement` | `ad_group_performance` | `campaign_id` | BigInteger = BigInteger | **Yes** |
| `crm_enhancement` | `ad_group_performance` | `ad_group_id` | BigInteger = BigInteger | **Yes** |
| `crm_enhancement` | `keyword_performance` | `keyword` = `keyword_text` | String = String | **Yes** |
| `crm_enhancement` | `search_term_performance` | `searchterm` = `search_term` | String = String | **Yes** |
| `crm_enhancement` | `call_level_data` | `gclid` | String = String | **Yes** |
| `crm_enhancement` | `call_level_data` | `ctm_call_id` = `ctm_call_id` | String = String | **Yes** |
| `crm_enhancement` | `meta_ads_campaigns` | `campaign_id` | BigInteger ≠ String(50) | **No** (type mismatch) |
| `crm_enhancement` | `power_dialer_leads` | `facebook_lead_id` = `meta_lead_id` | String = String | **Yes** (indirect to Meta) |
| `power_dialer_leads` | `meta_ads_campaigns` | `campaign_id` | String(50) = String(50) | **Yes** |
| `power_dialer_leads` | `meta_ads_ads` | `ad_id` | String(50) = String(50) | **Yes** |
| `power_dialer_leads` | `meta_ads_ad_sets` | `adset_id` | String(50) = String(50) | **Yes** |
| `power_dialer_leads` | `meta_ads_insights_daily` | via `ad_id` | String(50) = String(50) | **Yes** |
| `power_dialer_leads` | `meta_ads_insights_demographics` | via `ad_id` | String(50) = String(50) | **Yes** |
| `power_dialer_leads` | Google Ads tables | No gclid/Google campaign_id | N/A | **No path** |

### Current Code Gap

The codebase currently queries admits and ad metrics **separately**, then combines at the application layer:

| File | What It Does | Gap |
|---|---|---|
| `app/routes/analytics_api.py:430-446` | Counts admits from `crm_enhancement`, queries Google Ads spend separately | No JOIN — cannot compute cost-per-admit at query level |
| `app/routes/meta_api.py:455-475` | Counts admits from `power_dialer_leads`, queries Meta insights separately | No JOIN — funnel is stitched at app layer |
| `app/routes/crm/analytics.py:162-163` | Counts admits and computes admit rate | No ad spend data included |
| `app/llm/data_fetcher.py:1100-1116` | AI Analyst groups admits by campaign | No ad spend/clicks joined in |
| `app/llm/rag_service.py:79-81` | RAG filters by admit status for semantic search | No ad attribution in search results |

The join keys exist and types match — the code just hasn't been wired up to use them yet. Adding these joins would enable cost-per-admit, admit-rate-by-keyword, and admit-rate-by-Meta-campaign directly in the analytics endpoints and AI Analyst.

---

## 19. Full Entity Relationship Summary

### FK Count by Table (tables with most connections)

| Table | Inbound FKs | Outbound FKs | Total Connections |
|-------|-------------|--------------|-------------------|
| `organizations` | ~120 | 0 | ~120 |
| `users` | ~25 | 1 (org_id) | ~26 |
| `power_dialer_leads` | 1 (lead_messages) | 2 (duplicate_of, org) | 3 + many implicit |
| `conversations` | 3 (messages, shares, token_usage) | 2 (user, org) | 5 |
| `ben_eligibility_checks` | 3 (benefits, history, notes) | 3 (patient, policy, user) | 6 |
| `ga4_property_mapping` | 20 (all GA4 tables) | 0 | 20 |
| `meta_ads_accounts` | 8 (campaigns, ads, etc.) | 1 (org) | 9 |
| `mac_mini_devices` | 2 (health_log, commands) | 1 (org) | 3 |
| `chat_rooms` | 2 (members, messages) | 2 (user, org) | 4 |
| `websites` | 3 (pages, assets, deploys) | 2 (user, org) | 5 |

### Implicit Join Keys (not FK-enforced but essential)

| Join Key | Used Across | Purpose |
|----------|-------------|---------|
| `customer_id` | All Google Ads tables | Links data to Google Ads account |
| `campaign_id` (bigint) | Google Ads + CRM + Calls | Campaign-level attribution |
| `ad_group_id` (bigint) | Google Ads + CRM | Ad group attribution |
| `gclid` | CRM + Calls + Clarity | Google click attribution |
| `fbclid` / `meta_lead_id` | CRM + Calls + Dialer | Meta click/lead attribution |
| `phone_number` / `caller_phone` | Leads + Calls + Messages | Phone-based identity matching |
| `image_hash` | Meta images + ML features + Ad grades | Image-level analysis |
| `account_id` (Meta) | All Meta Ads tables | Meta account scoping |
| `utm_source/medium/campaign` | CRM + Calls + GA4 | UTM-based attribution |
| `landing_page_url` | CRM + Calls + GA4 + Clarity | Landing page performance |
| `rep_id` | Sessions + Calls + Stats + Assignments | Rep activity tracking |
| `facility_name` | Leads + Reps + Templates + Transfers | Facility scoping |

---

## Visual: The Big Picture

```
                                    ┌─────────────────────┐
                                    │   ORGANIZATIONS     │
                                    │   (Multi-Tenant)    │
                                    └──────────┬──────────┘
                                               │
                    ┌──────────────────────────┬┴┬──────────────────────────┐
                    │                          │ │                          │
              ┌─────┴─────┐              ┌─────┴─┴───┐              ┌──────┴──────┐
              │   USERS   │              │   OAUTH   │              │  DATA SYNC  │
              │  Identity │              │Connections│              │    Jobs     │
              └─────┬─────┘              └───────────┘              └─────────────┘
                    │
    ┌───────┬───────┼───────┬───────┬───────┐
    │       │       │       │       │       │
    ▼       ▼       ▼       ▼       ▼       ▼
 ┌──────┐┌──────┐┌──────┐┌──────┐┌──────┐┌──────┐
 │Tasks ││Chat  ││Notif ││Web   ││Prosp ││AI    │
 │      ││& DMs ││ications││Builder││ector ││Analyst│
 └──────┘└──────┘└──┬───┘└──────┘└──────┘└──┬───┘
                     │                        │
                     │              ┌─────────┴─────────┐
                     │              │  conversations     │
                     │              │  → messages        │
                     │              │  → token_usage     │
                     │              │  → rec_feedback ───┼──────────────────┐
                     │              └───────────────────┘                   │
                     │                                                     │
    ┌────────────────┴────────────────┐                                    │
    │         CAMPAIGN ALERTS         │                                    │
    │     notifications → alerts      │                                    │
    └─────────────┬───────────────────┘                                    │
                  │ related_campaign_id                                    │
                  │                                      recommendation_  │
    ┌─────────────┴──────────────────────────────┐       feedback_id      │
    │              GOOGLE ADS                     │◄──────────────────────┘
    │  customer_accounts                          │
    │  → campaign_performance                     │
    │  → ad_group_performance                     │   ┌──────────────────────┐
    │  → ads_performance                          │   │      META ADS        │
    │  → keyword_performance                      │   │  accounts            │
    │  → search_term_performance (3.7M rows)      │   │  → campaigns         │
    │  → change_events / change_status            │   │  → ad_sets → ads     │
    │  → search_term_learnings                    │   │  → creatives         │
    └──────────┬──────────────────────────────────┘   │  → images / videos   │
               │ gclid                                │  → insights_daily    │
               │ campaign_id                          │  → demographics      │
               │ keyword/searchterm                   └──────────┬───────────┘
               │                                                  │ meta_lead_id
               │                                                  │ campaign_id
    ┌──────────┴──────────────────────────────────────────────────┴────────┐
    │                        CRM / LEAD PIPELINE                           │
    │                                                                      │
    │   power_dialer_leads (9.6K) ◄──► crm_enhancement (64K)             │
    │         │                              │                             │
    │         ├── lead_messages (8K)         ├── gclid → Google Ads       │
    │         ├── dialer_call_attempts       ├── facebook_lead_id → Meta  │
    │         ├── ben_patient_id → B.E.N.   ├── ben_patient_id → B.E.N.  │
    │         ├── salesforce_lead_id → SF   ├── ctm_call_id → Calls      │
    │         └── imessage_phone_id         └── call_note_embedding       │
    │                     │                                                │
    └─────────────────────┼────────────────────────────────────────────────┘
                          │
              ┌───────────┴───────────┐
              │    MAC MINI FLEET     │    ┌───────────────────────┐
              │  devices (5)          │    │    CALL TRACKING      │
              │  → health_log (252K)  │    │  call_level_data (74K)│
              │  → commands           │    │  gclid → Google Ads   │
              │  → message_templates  │    │  fbclid → Meta        │
              └───────────────────────┘    │  campaign_id → Gads   │
                                           │  caller_phone → Leads │
              ┌───────────────────────┐    └───────────────────────┘
              │   B.E.N. INSURANCE    │
              │  patients → policies  │    ┌───────────────────────┐
              │  → checks → benefits  │    │   GA4 ANALYTICS       │
              │  payers (3.4K global) │    │  property_mapping     │
              └───────────────────────┘    │  → 20 daily tables    │
                                           │  google_ads_customer  │
              ┌───────────────────────┐    │  _id → Google Ads     │
              │   POWER DIALER       │    └───────────────────────┘
              │  rep_sessions (14)    │
              │  → active_calls      │    ┌───────────────────────┐
              │  → session_events    │    │   CLARITY (UX)        │
              │  → daily_stats       │    │  sessions → urls      │
              │  facilities (19)     │    │  sessions → gclids    │
              │  → facility_reps     │    │  gclid → Google Ads   │
              └───────────────────────┘    └───────────────────────┘
```

---

**Last Updated:** 2026-02-19
**Source:** Generated from databaseMap.md (128 tables, ~6.7M rows)
