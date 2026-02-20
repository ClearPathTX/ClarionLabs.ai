# ClearPath ML Analytics - Complete Database Map

> **Database:** `clarion_postgres` on AWS RDS (`clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com`)
> **Total Tables:** 128 | **Total Rows:** ~6.7M | **Generated:** 2026-02-19

---

## Table of Contents

1. [Users & Organizations](#users--organizations) (17 tables)
2. [CRM & Leads](#crm--leads) (3 tables)
3. [Google Ads](#google-ads) (15 tables)
4. [Meta (Facebook/Instagram) Ads](#meta-facebookinstagram-ads) (11 tables)
5. [GA4 Analytics](#ga4-analytics) (21 tables)
6. [Calls & Tracking](#calls--tracking) (3 tables)
7. [B.E.N. (Insurance Eligibility)](#b.e.n.-insurance-eligibility) (7 tables)
8. [Mac Mini Fleet (iMessage)](#mac-mini-fleet-imessage) (4 tables)
9. [Power Dialer & Reps](#power-dialer--reps) (8 tables)
10. [AI & ML](#ai--ml) (10 tables)
11. [Tasks](#tasks) (2 tables)
12. [Prospector](#prospector) (6 tables)
13. [Website Builder](#website-builder) (4 tables)
14. [Chat & Messaging](#chat--messaging) (5 tables)
15. [Microsoft Clarity](#microsoft-clarity) (3 tables)
16. [Facilities](#facilities) (2 tables)
17. [Media & Content](#media--content) (1 tables)
18. [Notifications & Alerts](#notifications--alerts) (1 tables)
19. [Other](#other) (5 tables)

---

## Summary by Category

| Category | Tables | Notable |
|----------|--------|---------|
| Users & Organizations | 17 | Largest: `user_activities` (1522595 rows, 450 MB) |
| CRM & Leads | 3 | Largest: `crm_enhancement` (64058 rows, 384 MB) |
| Google Ads | 15 | Largest: `search_term_performance` (3766649 rows, 3837 MB) |
| Meta (Facebook/Instagram) Ads | 11 | Largest: `meta_ads_insights_demographics` (71000 rows, 73 MB) |
| GA4 Analytics | 21 | Largest: `ga4_geo_daily` (63085 rows, 16 MB) |
| Calls & Tracking | 3 | Largest: `call_level_data` (74685 rows, 64 MB) |
| B.E.N. (Insurance Eligibility) | 7 | Largest: `ben_payers` (3452 rows, 488 kB) |
| Mac Mini Fleet (iMessage) | 4 | Largest: `mac_mini_health_log` (252294 rows, 54 MB) |
| Power Dialer & Reps | 8 | Largest: `facility_rep_assignments` (80 rows, 128 kB) |
| AI & ML | 10 | Largest: `recommendation_feedback` (1903 rows, 2272 kB) |
| Tasks | 2 | Largest: `tasks` (7219 rows, 14 MB) |
| Prospector | 6 | Largest: `prospector_custom_column_values` (0 rows, 48 kB) |
| Website Builder | 4 | Largest: `website_assets` (0 rows, 112 kB) |
| Chat & Messaging | 5 | Largest: `direct_messages` (41 rows, 160 kB) |
| Microsoft Clarity | 3 | Largest: `clarity_session_urls` (2845 rows, 888 kB) |
| Facilities | 2 | Largest: `facilities` (19 rows, 88 kB) |
| Media & Content | 1 | Largest: `generated_media` (8 rows, 96 kB) |
| Notifications & Alerts | 1 | Largest: `notifications` (5023 rows, 3440 kB) |
| Other | 5 | Largest: `alembic_version` (1 rows, 56 kB) |

---

## Users & Organizations

### `audit_log`
**604 rows** | **432 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('audit_log_id_seq'::regclass) | PK |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `action` | character varying(50) | NO |  |  |
| `resource_type` | character varying(100) | NO |  |  |
| `resource_id` | character varying(100) | YES |  |  |
| `ip_address` | character varying(45) | YES |  |  |
| `changes` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `organization_billing_events`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `stripe_event_id` | character varying(255) | NO |  |  |
| `event_type` | character varying(100) | NO |  |  |
| `amount_cents` | integer | YES |  |  |
| `currency` | character varying(3) | YES |  |  |
| `status` | character varying(50) | YES |  |  |
| `event_metadata` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |

### `organization_ga4_accounts`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `property_id` | character varying(50) | NO |  |  |
| `property_name` | character varying(255) | YES |  |  |
| `account_id` | character varying(50) | YES |  |  |
| `account_name` | character varying(255) | YES |  |  |
| `connected_at` | timestamp without time zone | YES | now() |  |
| `is_active` | boolean | YES | true |  |
| `sync_enabled` | boolean | YES | true |  |
| `last_sync_at` | timestamp without time zone | YES |  |  |
| `last_sync_status` | character varying(50) | YES |  |  |
| `last_sync_error` | text | YES |  |  |
| `historical_sync_status` | character varying(50) | YES | '''pending'''::character varying |  |
| `historical_sync_completed_at` | timestamp without time zone | YES |  |  |
| `consecutive_failures` | integer | YES | 0 |  |
| `oauth_connection_id` | character varying(36) | YES |  | FK -> `organization_oauth_connections.id` |

### `organization_google_ads_accounts`
**7 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `customer_id` | bigint | NO |  |  |
| `customer_name` | character varying(255) | YES |  |  |
| `refresh_token` | text | YES |  |  |
| `access_token` | text | YES |  |  |
| `connected_at` | timestamp without time zone | YES |  |  |
| `last_sync` | timestamp without time zone | YES |  |  |
| `is_active` | boolean | YES |  |  |
| `sync_enabled` | boolean | YES | true |  |
| `last_sync_at` | timestamp without time zone | YES |  |  |
| `last_sync_status` | character varying(50) | YES |  |  |
| `last_sync_error` | text | YES |  |  |
| `historical_sync_status` | character varying(50) | YES | 'pending'::character varying |  |
| `historical_sync_completed_at` | timestamp without time zone | YES |  |  |
| `consecutive_failures` | integer | YES | 0 |  |
| `oauth_connection_id` | character varying(36) | YES |  | FK -> `organization_oauth_connections.id` |

### `organization_members`
**39 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `role` | character varying(50) | NO |  |  |
| `permissions` | jsonb | YES |  |  |
| `status` | character varying(20) | NO |  |  |
| `created_at` | timestamp without time zone | YES |  |  |

### `organization_meta_ads_accounts`
**20 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `account_id` | character varying(50) | NO |  |  |
| `account_name` | character varying(255) | YES |  |  |
| `access_token` | text | YES |  |  |
| `connected_at` | timestamp without time zone | YES |  |  |
| `last_sync` | timestamp without time zone | YES |  |  |
| `is_active` | boolean | YES |  |  |
| `sync_enabled` | boolean | YES | true |  |
| `last_sync_at` | timestamp without time zone | YES |  |  |
| `last_sync_status` | character varying(50) | YES |  |  |
| `last_sync_error` | text | YES |  |  |
| `historical_sync_status` | character varying(50) | YES | 'pending'::character varying |  |
| `historical_sync_completed_at` | timestamp without time zone | YES |  |  |
| `consecutive_failures` | integer | YES | 0 |  |
| `oauth_connection_id` | character varying(36) | YES |  | FK -> `organization_oauth_connections.id` |

### `organization_oauth_connections`
**28 rows** | **96 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `connected_by_user_id` | integer | YES |  | FK -> `users.id` |
| `service` | character varying(50) | NO |  |  |
| `access_token_encrypted` | text | YES |  |  |
| `refresh_token_encrypted` | text | YES |  |  |
| `token_expires_at` | timestamp without time zone | YES |  |  |
| `account_id` | character varying(255) | YES |  |  |
| `account_name` | character varying(255) | YES |  |  |
| `scopes` | ARRAY | YES |  |  |
| `is_connected` | boolean | YES | false |  |
| `is_healthy` | boolean | YES | false |  |
| `last_refresh_at` | timestamp without time zone | YES |  |  |
| `last_health_check` | timestamp without time zone | YES |  |  |
| `error_message` | text | YES |  |  |
| `connected_at` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `label` | character varying(255) | YES |  |  |

### `organizations`
**11 rows** | **144 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `name` | character varying(255) | NO |  |  |
| `slug` | character varying(100) | NO |  |  |
| `legal_name` | character varying(255) | YES |  |  |
| `tax_id` | character varying(20) | YES |  |  |
| `industry` | character varying(50) | YES |  |  |
| `npi` | character varying(10) | YES |  |  |
| `taxonomy_code` | character varying(20) | YES |  |  |
| `address` | jsonb | YES |  |  |
| `phone` | character varying(20) | YES |  |  |
| `settings` | jsonb | YES |  |  |
| `status` | character varying(20) | NO |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `stripe_customer_id` | character varying(255) | YES |  |  |
| `stripe_subscription_id` | character varying(255) | YES |  |  |
| `subscription_tier` | character varying(50) | NO | 'internal'::character varying |  |
| `subscription_status` | character varying(50) | NO | 'active'::character varying |  |
| `trial_ends_at` | timestamp without time zone | YES |  |  |
| `subscription_current_period_end` | timestamp without time zone | YES |  |  |
| `subscription_cancel_at_period_end` | boolean | YES | false |  |

### `revoked_tokens`
**0 rows** | **32 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('revoked_tokens_id_seq'::regc... | PK |
| `jti` | character varying(255) | NO |  |  |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `revoked_at` | timestamp without time zone | NO | CURRENT_TIMESTAMP |  |
| `expires_at` | timestamp without time zone | YES |  |  |
| `reason` | character varying(255) | YES |  |  |

### `saas_billing_events`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `user_id` | character varying(36) | NO |  | FK -> `saas_users.id` |
| `stripe_event_id` | character varying(255) | NO |  |  |
| `event_type` | character varying(100) | NO |  |  |
| `amount_cents` | integer | YES |  |  |
| `currency` | character varying(3) | YES |  |  |
| `status` | character varying(50) | YES |  |  |
| `event_metadata` | json | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |

### `saas_oauth_connections`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `user_id` | character varying(36) | NO |  | FK -> `saas_users.id` |
| `service` | character varying(50) | NO |  |  |
| `access_token_encrypted` | text | YES |  |  |
| `refresh_token_encrypted` | text | YES |  |  |
| `token_expires_at` | timestamp without time zone | YES |  |  |
| `account_id` | character varying(255) | YES |  |  |
| `account_name` | character varying(255) | YES |  |  |
| `scopes` | ARRAY | YES |  |  |
| `is_connected` | boolean | YES |  |  |
| `is_healthy` | boolean | YES |  |  |
| `last_refresh_at` | timestamp without time zone | YES |  |  |
| `last_health_check` | timestamp without time zone | YES |  |  |
| `error_message` | text | YES |  |  |
| `connected_at` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |

### `saas_refresh_tokens`
**15 rows** | **96 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `user_id` | character varying(36) | NO |  | FK -> `saas_users.id` |
| `token_hash` | character varying(64) | NO |  |  |
| `expires_at` | timestamp without time zone | NO |  |  |
| `revoked` | boolean | YES |  |  |
| `revoked_at` | timestamp without time zone | YES |  |  |
| `user_agent` | character varying(500) | YES |  |  |
| `ip_address` | character varying(50) | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |

### `saas_users`
**9 rows** | **160 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `email` | character varying(255) | NO |  |  |
| `hashed_password` | character varying(255) | NO |  |  |
| `first_name` | character varying(100) | YES |  |  |
| `last_name` | character varying(100) | YES |  |  |
| `company_name` | character varying(255) | NO |  |  |
| `subscription_tier` | character varying(50) | NO |  |  |
| `subscription_status` | character varying(50) | NO |  |  |
| `trial_ends_at` | timestamp without time zone | YES |  |  |
| `stripe_customer_id` | character varying(255) | YES |  |  |
| `stripe_subscription_id` | character varying(255) | YES |  |  |
| `subscription_current_period_end` | timestamp without time zone | YES |  |  |
| `subscription_cancel_at_period_end` | boolean | YES |  |  |
| `is_active` | boolean | YES |  |  |
| `is_email_verified` | boolean | YES |  |  |
| `email_verification_token` | character varying(64) | YES |  |  |
| `email_verification_token_expires` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `last_login` | timestamp without time zone | YES |  |  |

### `security_events`
**125 rows** | **136 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('security_events_id_seq'::reg... | PK |
| `user_id` | integer | YES |  |  |
| `event_type` | character varying(50) | YES |  |  |
| `severity` | character varying(20) | YES |  |  |
| `ip_address` | character varying(45) | YES |  |  |
| `user_agent` | text | YES |  |  |
| `endpoint` | character varying(255) | YES |  |  |
| `description` | text | YES |  |  |
| `event_metadata` | jsonb | YES |  |  |
| `is_resolved` | boolean | YES | false |  |
| `resolved_at` | timestamp without time zone | YES |  |  |
| `resolved_by` | integer | YES |  |  |
| `resolution_notes` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `user_activities`
**1522595 rows** | **450 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('user_activities_id_seq'::reg... | PK |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `endpoint` | character varying(255) | NO |  |  |
| `method` | character varying(10) | NO |  |  |
| `status_code` | integer | YES |  |  |
| `response_time_ms` | integer | YES |  |  |
| `ip_address` | character varying(45) | YES |  |  |
| `user_agent` | text | YES |  |  |
| `resource_type` | character varying(50) | YES |  |  |
| `resource_id` | character varying(100) | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `user_email_preferences`
**2 rows** | **64 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('user_email_preferences_id_se... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `email` | character varying(255) | NO |  |  |
| `is_primary` | boolean | YES | false |  |
| `is_verified` | boolean | YES | false |  |
| `verification_token` | character varying(255) | YES |  |  |
| `email_notifications_enabled` | boolean | YES | true |  |
| `campaign_alerts_enabled` | boolean | YES | true |  |
| `weekly_digest_enabled` | boolean | YES | true |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `users`
**40 rows** | **256 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('users_id_seq'::regclass) | PK |
| `email` | character varying(255) | NO |  |  |
| `hashed_password` | character varying(255) | NO |  |  |
| `full_name` | character varying(255) | YES |  |  |
| `is_active` | boolean | YES |  |  |
| `is_superuser` | boolean | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `last_login` | timestamp without time zone | YES |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `facility_npi` | character varying(10) | YES |  |  |
| `facility_taxonomy` | character varying(20) | YES |  |  |
| `facility_address` | character varying(500) | YES |  |  |
| `facility_phone` | character varying(20) | YES |  |  |
| `facility_tax_id` | character varying(20) | YES |  |  |
| `role` | character varying(50) | YES | 'client'::character varying |  |
| `organization_id` | uuid | YES |  |  |
| `facility_service_codes` | jsonb | YES |  |  |
| `tokens_invalidated_at` | timestamp without time zone | YES |  |  |
| `user_type` | character varying(20) | NO | 'internal'::character varying |  |
| `company_name` | character varying(255) | YES |  |  |
| `first_name` | character varying(100) | YES |  |  |
| `last_name` | character varying(100) | YES |  |  |
| `is_email_verified` | boolean | YES | true |  |
| `email_verification_token` | character varying(64) | YES |  |  |
| `email_verification_token_expires` | timestamp without time zone | YES |  |  |
| `legacy_saas_user_id` | character varying(36) | YES |  |  |
| `default_organization_id` | character varying | YES |  |  |
| `internal_user` | boolean | NO | false |  |
| `subscription_tier` | character varying(50) | NO | 'free'::character varying |  |
| `subscription_status` | character varying(20) | NO | 'trialing'::character varying |  |
| `trial_ends_at` | timestamp with time zone | YES |  |  |
| `subscription_started_at` | timestamp with time zone | YES |  |  |
| `password_reset_token` | character varying(255) | YES |  |  |
| `password_reset_expires` | timestamp with time zone | YES |  |  |
| `refresh_token_hash` | character varying(64) | YES |  |  |
| `failed_login_attempts` | integer | NO | 0 |  |
| `last_failed_login_at` | timestamp with time zone | YES |  |  |
| `account_locked_until` | timestamp with time zone | YES |  |  |

---

## CRM & Leads

### `crm_enhancement`
**64058 rows** | **384 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('crm_enhancement_id_seq'::reg... | PK |
| `lead_id` | character varying | YES |  |  |
| `gclid` | character varying | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `status` | character varying | YES |  |  |
| `lead_created_at` | timestamp without time zone | YES |  |  |
| `vob_verified` | boolean | YES |  |  |
| `admitted` | boolean | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `rate` | double precision | YES |  |  |
| `vob_status` | character varying | YES |  |  |
| `lead_source` | character varying | YES |  |  |
| `name` | character varying | YES |  |  |
| `email` | character varying | YES |  |  |
| `phone` | character varying | YES |  |  |
| `stage_status` | character varying | YES |  |  |
| `owner_id` | character varying | YES |  |  |
| `is_converted` | boolean | YES |  |  |
| `converted_date` | timestamp without time zone | YES |  |  |
| `last_modified_date` | timestamp without time zone | YES |  |  |
| `notes` | text | YES |  |  |
| `contact_name` | character varying(255) | YES |  |  |
| `contact_phone` | character varying(50) | YES |  |  |
| `contact_email` | character varying(255) | YES |  |  |
| `contact_address` | text | YES |  |  |
| `contact_city` | character varying(100) | YES |  |  |
| `contact_state` | character varying(50) | YES |  |  |
| `contact_zip` | character varying(20) | YES |  |  |
| `assigned_to_user_id` | integer | YES |  |  |
| `next_follow_up_at` | timestamp without time zone | YES |  |  |
| `follow_up_notes` | text | YES |  |  |
| `custom_fields` | jsonb | YES | '{}'::jsonb |  |
| `is_manual_entry` | boolean | YES | false |  |
| `created_by_user_id` | integer | YES |  |  |
| `is_deleted` | boolean | YES | false |  |
| `deleted_at` | timestamp without time zone | YES |  |  |
| `deleted_by_user_id` | integer | YES |  |  |
| `lead_score` | integer | YES | 0 |  |
| `score_breakdown` | jsonb | YES | '{}'::jsonb |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `closer_user_id` | integer | YES |  |  |
| `lead_owner_user_id` | integer | YES |  |  |
| `call_note` | text | YES |  |  |
| `chat_id` | character varying(100) | YES |  |  |
| `last_activity_at` | timestamp without time zone | YES |  |  |
| `lead_status_flag` | character varying(20) | YES | 'none'::character varying |  |
| `disposition` | character varying(100) | YES |  |  |
| `facility_id` | integer | YES |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `referred_by` | character varying(255) | YES |  |  |
| `referral_source` | character varying(100) | YES |  |  |
| `hotlist_note` | text | YES |  |  |
| `is_hotlist` | boolean | YES | false |  |
| `alumni_followup_stage` | character varying(50) | YES |  |  |
| `is_form` | boolean | YES | false |  |
| `form_name` | character varying(255) | YES |  |  |
| `email_opt_in` | boolean | YES | false |  |
| `caller_is_patient` | boolean | YES | false |  |
| `ec1_name` | character varying(255) | YES |  |  |
| `ec2_name` | character varying(255) | YES |  |  |
| `verify_tx_link` | character varying(500) | YES |  |  |
| `live_vob_prism` | boolean | YES | false |  |
| `assessment_status` | character varying(50) | YES |  |  |
| `deductible_remaining` | numeric | YES |  |  |
| `travel_type` | character varying(50) | YES |  |  |
| `airport_location` | character varying(255) | YES |  |  |
| `airline_name` | character varying(100) | YES |  |  |
| `first_name_last_initial` | character varying(100) | YES |  |  |
| `substance_usage` | character varying(255) | YES |  |  |
| `reason_for_refer_out` | text | YES |  |  |
| `marketing_phone` | character varying(50) | YES |  |  |
| `gbraid` | character varying(255) | YES |  |  |
| `missed_call` | boolean | YES | false |  |
| `ctm_call_id` | character varying(100) | YES |  |  |
| `company` | character varying(255) | YES |  |  |
| `insurance_name` | character varying(255) | YES |  |  |
| `patient_dob` | date | YES |  |  |
| `patient_age` | integer | YES |  |  |
| `patient_email_opt_in` | boolean | YES | false |  |
| `ec1_email` | character varying(255) | YES |  |  |
| `ec1_relationship` | character varying(100) | YES |  |  |
| `ec2_phone` | character varying(50) | YES |  |  |
| `ec2_email` | character varying(255) | YES |  |  |
| `ec2_relationship` | character varying(100) | YES |  |  |
| `policy_number` | character varying(100) | YES |  |  |
| `group_id` | character varying(100) | YES |  |  |
| `primary_subscriber` | character varying(100) | YES |  |  |
| `subscriber_dob` | date | YES |  |  |
| `subscriber_employer` | character varying(255) | YES |  |  |
| `subscriber_ssn_encrypted` | character varying(255) | YES |  |  |
| `live_vob_momentous` | boolean | YES | false |  |
| `live_vob_quest2recovery` | boolean | YES | false |  |
| `live_vob_spark_to_recovery` | boolean | YES | false |  |
| `live_vob_simonds` | boolean | YES | false |  |
| `live_vob_quest_bh` | boolean | YES | false |  |
| `live_vob_forward_recovery` | boolean | YES | false |  |
| `live_vob_new_beginnings` | boolean | YES | false |  |
| `live_vob_bright_mission` | boolean | YES | false |  |
| `live_vob_golden_road` | boolean | YES | false |  |
| `live_vob_nectar` | boolean | YES | false |  |
| `live_vob_pathways` | boolean | YES | false |  |
| `live_vob_wellness_haven` | boolean | YES | false |  |
| `live_vob_flagler` | boolean | YES | false |  |
| `deductible_met` | numeric | YES |  |  |
| `coinsurance_percent` | numeric | YES |  |  |
| `copay` | numeric | YES |  |  |
| `out_of_pocket_max` | numeric | YES |  |  |
| `oop_met` | numeric | YES |  |  |
| `oop_remaining` | numeric | YES |  |  |
| `funds_collected` | numeric | YES |  |  |
| `financial_notes` | text | YES |  |  |
| `arrival_datetime` | timestamp without time zone | YES |  |  |
| `airline_flight` | character varying(255) | YES |  |  |
| `flight_route` | character varying(500) | YES |  |  |
| `appearance_description` | text | YES |  |  |
| `travel_notes` | text | YES |  |  |
| `flight_cost` | numeric | YES |  |  |
| `flight_number` | character varying(50) | YES |  |  |
| `flight_confirmation` | character varying(100) | YES |  |  |
| `arrival_city_state` | character varying(255) | YES |  |  |
| `departure_city_state` | character varying(255) | YES |  |  |
| `projected_discharge_plan` | character varying(100) | YES |  |  |
| `discussed_treatment_plan` | character varying(255) | YES |  |  |
| `how_pt_remaining_insured` | character varying(100) | YES |  |  |
| `needs_fmla_cobra` | character varying(50) | YES |  |  |
| `special_notes` | text | YES |  |  |
| `prior_treatment` | text | YES |  |  |
| `medical_issues` | text | YES |  |  |
| `psych_issues` | text | YES |  |  |
| `current_medications` | text | YES |  |  |
| `current_legal_issues` | text | YES |  |  |
| `admit_alert_momentous` | boolean | YES | false |  |
| `admit_alert_quest2recovery` | boolean | YES | false |  |
| `admit_alert_spark_to_recovery` | boolean | YES | false |  |
| `admit_alert_simonds` | boolean | YES | false |  |
| `admit_alert_quest_bh` | boolean | YES | false |  |
| `admit_alert_forward_recovery` | boolean | YES | false |  |
| `admit_alert_new_beginnings` | boolean | YES | false |  |
| `admit_alert_nectar` | boolean | YES | false |  |
| `admit_alert_pathways` | boolean | YES | false |  |
| `admit_alert_wellness_haven` | boolean | YES | false |  |
| `admit_alert_flagler` | boolean | YES | false |  |
| `admit_alert_prism` | boolean | YES | false |  |
| `admit_alert_golden_road` | boolean | YES | false |  |
| `admit_alert_west_hollywood` | boolean | YES | false |  |
| `admit_alert_mindfree` | boolean | YES | false |  |
| `admit_alert_bright_mission` | boolean | YES | false |  |
| `facility_buckets` | character varying(500) | YES |  |  |
| `did_pt_admit` | boolean | YES |  |  |
| `utm_source` | character varying(255) | YES |  |  |
| `utm_medium` | character varying(255) | YES |  |  |
| `utm_campaign` | character varying(255) | YES |  |  |
| `campid` | character varying(100) | YES |  |  |
| `adgid` | character varying(100) | YES |  |  |
| `utm_term` | character varying(255) | YES |  |  |
| `utm_content` | character varying(255) | YES |  |  |
| `wbraid` | character varying(255) | YES |  |  |
| `facebook_lead_id` | character varying(255) | YES |  |  |
| `facebook_click_id` | character varying(255) | YES |  |  |
| `last_missed_call_datetime` | timestamp without time zone | YES |  |  |
| `landing_url_ctm` | text | YES |  |  |
| `meta_chat_url` | text | YES |  |  |
| `lead_record_type` | character varying(100) | YES |  |  |
| `ad_campaign_name` | character varying(255) | YES |  |  |
| `ad_group_assignment` | character varying(255) | YES |  |  |
| `last_modified_by_user_id` | integer | YES |  |  |
| `last_modified_at` | timestamp without time zone | YES |  |  |
| `patient_gender` | character varying(50) | YES |  |  |
| `ec1_phone` | character varying(50) | YES |  |  |
| `insurance_picklist` | character varying(255) | YES |  |  |
| `live_vob_maple_moon` | boolean | YES | false |  |
| `deductible` | numeric | YES |  |  |
| `departure_datetime` | timestamp without time zone | YES |  |  |
| `projected_admit_datetime` | timestamp without time zone | YES |  |  |
| `admit_alert_maple_moon` | boolean | YES | false |  |
| `referred_to` | character varying(255) | YES |  |  |
| `conversion_time` | timestamp without time zone | YES |  |  |
| `patient_name` | character varying(255) | YES |  |  |
| `vob_checked_at` | timestamp without time zone | YES |  |  |
| `ben_patient_id` | character varying(36) | YES |  |  |
| `ben_eligibility_check_id` | character varying(36) | YES |  |  |
| `ben_payer_name` | character varying(255) | YES |  |  |
| `ben_plan_name` | character varying(255) | YES |  |  |
| `ben_coverage_status` | character varying(50) | YES |  |  |
| `ben_is_active` | boolean | YES |  |  |
| `ben_deductible_remaining` | numeric | YES |  |  |
| `ben_oop_remaining` | numeric | YES |  |  |
| `ben_copay_amount` | numeric | YES |  |  |
| `ben_coinsurance_percent` | numeric | YES |  |  |
| `ben_prior_auth_required` | boolean | YES |  |  |
| `ben_last_sync_at` | timestamp without time zone | YES | now() |  |
| `source_system` | character varying(50) | YES |  |  |
| `embedding_generated_at` | timestamp without time zone | YES |  |  |
| `embedding_model` | character varying(50) | YES | 'text-embedding-3-small'::character v... |  |
| `call_note_embedding` | USER-DEFINED | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |
| `keyword` | character varying(255) | YES |  |  |
| `searchterm` | character varying(255) | YES |  |  |
| `landing_page_url` | text | YES |  |  |

### `lead_messages`
**8018 rows** | **9216 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('lead_messages_id_seq'::regcl... | PK |
| `lead_id` | integer | NO |  | FK -> `power_dialer_leads.id` |
| `direction` | character varying(10) | NO |  |  |
| `content` | text | NO |  |  |
| `media_url` | character varying(500) | YES |  |  |
| `message_provider` | character varying(20) | NO |  |  |
| `message_provider_id` | character varying(100) | YES |  |  |
| `status` | character varying(50) | NO |  |  |
| `error_message` | text | YES |  |  |
| `mac_mini_device_id` | integer | YES |  |  |
| `mac_mini_phone_number` | character varying(50) | YES |  |  |
| `from_phone` | character varying(50) | YES |  |  |
| `to_phone` | character varying(50) | YES |  |  |
| `sent_by_user_id` | integer | YES |  |  |
| `is_read` | boolean | NO |  |  |
| `read_at` | timestamp with time zone | YES |  |  |
| `read_by_user_id` | integer | YES |  |  |
| `created_at` | timestamp with time zone | NO |  |  |
| `sent_at` | timestamp with time zone | YES |  |  |
| `routing_type` | character varying(50) | YES |  |  |
| `routing_state` | character varying(2) | YES |  |  |
| `routing_source` | character varying(50) | YES |  |  |
| `routing_distance_miles` | double precision | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `power_dialer_leads`
**9642 rows** | **30 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('power_dialer_leads_id_seq'::... | PK |
| `meta_lead_id` | character varying(50) | YES |  |  |
| `form_id` | character varying(50) | YES |  |  |
| `ad_id` | character varying(50) | YES |  |  |
| `adset_id` | character varying(50) | YES |  |  |
| `campaign_id` | character varying(50) | YES |  |  |
| `ad_name` | character varying(500) | YES |  |  |
| `adset_name` | character varying(500) | YES |  |  |
| `campaign_name` | character varying(500) | YES |  |  |
| `form_name` | character varying(500) | YES |  |  |
| `full_name` | character varying(500) | YES |  |  |
| `phone_number` | character varying(50) | NO |  |  |
| `phone_raw` | character varying(100) | YES |  |  |
| `state` | character varying(50) | YES |  |  |
| `created_time` | timestamp with time zone | YES |  |  |
| `platform` | character varying(20) | YES |  |  |
| `is_organic` | boolean | NO | false |  |
| `sheet_name` | character varying(255) | NO |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `meta_lead_status` | character varying(50) | YES |  |  |
| `dialer_status` | character varying(50) | NO | 'new'::character varying |  |
| `form_responses` | jsonb | YES |  |  |
| `is_duplicate` | boolean | NO | false |  |
| `duplicate_of_id` | integer | YES |  | FK -> `power_dialer_leads.id` |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `attempts` | integer | YES | 0 |  |
| `max_attempts` | integer | YES | 5 |  |
| `last_call_at` | timestamp with time zone | YES |  |  |
| `next_retry_at` | timestamp with time zone | YES |  |  |
| `last_outcome` | character varying(50) | YES |  |  |
| `blocked_at` | timestamp with time zone | YES |  |  |
| `blocked_reason` | character varying(200) | YES |  |  |
| `assigned_rep_id` | integer | YES |  |  |
| `facility_transfer_number` | character varying(255) | YES |  |  |
| `claimed_at` | timestamp with time zone | YES |  |  |
| `claimed_by_rep_id` | integer | YES |  |  |
| `claim_reason` | character varying(50) | YES |  |  |
| `keep_in_dialer` | boolean | YES | false |  |
| `last_connected_rep_id` | integer | YES |  |  |
| `welcome_message_id` | character varying(100) | YES |  |  |
| `welcome_message_sent_at` | timestamp with time zone | YES |  |  |
| `welcome_message_status` | character varying(50) | YES |  |  |
| `welcome_message_error` | text | YES |  |  |
| `is_deleted` | boolean | YES | false |  |
| `deleted_at` | timestamp without time zone | YES |  |  |
| `deleted_by_user_id` | integer | YES |  |  |
| `lead_score` | integer | YES | 0 |  |
| `score_breakdown` | jsonb | YES | '{}'::jsonb |  |
| `custom_fields` | jsonb | YES | '{}'::jsonb |  |
| `contact_name` | character varying(255) | YES |  |  |
| `contact_phone` | character varying(50) | YES |  |  |
| `contact_email` | character varying(255) | YES |  |  |
| `contact_address` | text | YES |  |  |
| `contact_city` | character varying(100) | YES |  |  |
| `contact_state` | character varying(50) | YES |  |  |
| `contact_zip` | character varying(20) | YES |  |  |
| `patient_name` | character varying(255) | YES |  |  |
| `patient_dob` | date | YES |  |  |
| `patient_gender` | character varying(50) | YES |  |  |
| `patient_age` | integer | YES |  |  |
| `caller_is_patient` | boolean | YES | false |  |
| `ec1_name` | character varying(255) | YES |  |  |
| `ec1_phone` | character varying(50) | YES |  |  |
| `ec1_email` | character varying(255) | YES |  |  |
| `ec1_relationship` | character varying(100) | YES |  |  |
| `ec2_name` | character varying(255) | YES |  |  |
| `ec2_phone` | character varying(50) | YES |  |  |
| `ec2_email` | character varying(255) | YES |  |  |
| `ec2_relationship` | character varying(100) | YES |  |  |
| `insurance_name` | character varying(255) | YES |  |  |
| `policy_number` | character varying(100) | YES |  |  |
| `group_id` | character varying(100) | YES |  |  |
| `primary_subscriber` | character varying(100) | YES |  |  |
| `subscriber_dob` | date | YES |  |  |
| `verify_tx_link` | character varying(500) | YES |  |  |
| `live_vob_maple_moon` | boolean | YES | false |  |
| `live_vob_momentous` | boolean | YES | false |  |
| `live_vob_quest2recovery` | boolean | YES | false |  |
| `live_vob_spark_to_recovery` | boolean | YES | false |  |
| `live_vob_simonds` | boolean | YES | false |  |
| `live_vob_quest_bh` | boolean | YES | false |  |
| `live_vob_forward_recovery` | boolean | YES | false |  |
| `live_vob_new_beginnings` | boolean | YES | false |  |
| `live_vob_bright_mission` | boolean | YES | false |  |
| `live_vob_golden_road` | boolean | YES | false |  |
| `live_vob_nectar` | boolean | YES | false |  |
| `live_vob_pathways` | boolean | YES | false |  |
| `live_vob_wellness_haven` | boolean | YES | false |  |
| `live_vob_flagler` | boolean | YES | false |  |
| `live_vob_prism` | boolean | YES | false |  |
| `vob_verified` | boolean | YES | false |  |
| `vob_status` | character varying(50) | YES |  |  |
| `assessment_status` | character varying(50) | YES |  |  |
| `ben_patient_id` | character varying(36) | YES |  |  |
| `ben_eligibility_check_id` | character varying(36) | YES |  |  |
| `ben_payer_name` | character varying(255) | YES |  |  |
| `ben_plan_name` | character varying(255) | YES |  |  |
| `ben_coverage_status` | character varying(50) | YES |  |  |
| `ben_is_active` | boolean | YES |  |  |
| `ben_deductible_remaining` | numeric | YES |  |  |
| `ben_oop_remaining` | numeric | YES |  |  |
| `ben_copay_amount` | numeric | YES |  |  |
| `ben_coinsurance_percent` | numeric | YES |  |  |
| `ben_prior_auth_required` | boolean | YES |  |  |
| `vob_checked_at` | timestamp without time zone | YES |  |  |
| `rate` | double precision | YES |  |  |
| `deductible` | numeric | YES |  |  |
| `deductible_met` | numeric | YES |  |  |
| `deductible_remaining` | numeric | YES |  |  |
| `coinsurance_percent` | numeric | YES |  |  |
| `copay` | numeric | YES |  |  |
| `out_of_pocket_max` | numeric | YES |  |  |
| `oop_met` | numeric | YES |  |  |
| `oop_remaining` | numeric | YES |  |  |
| `funds_collected` | numeric | YES |  |  |
| `financial_notes` | text | YES |  |  |
| `admitted` | boolean | YES | false |  |
| `projected_admit_datetime` | timestamp without time zone | YES |  |  |
| `projected_discharge_plan` | character varying(100) | YES |  |  |
| `special_notes` | text | YES |  |  |
| `admit_alert_maple_moon` | boolean | YES | false |  |
| `admit_alert_momentous` | boolean | YES | false |  |
| `admit_alert_quest2recovery` | boolean | YES | false |  |
| `admit_alert_spark_to_recovery` | boolean | YES | false |  |
| `admit_alert_simonds` | boolean | YES | false |  |
| `admit_alert_quest_bh` | boolean | YES | false |  |
| `admit_alert_forward_recovery` | boolean | YES | false |  |
| `admit_alert_new_beginnings` | boolean | YES | false |  |
| `admit_alert_nectar` | boolean | YES | false |  |
| `admit_alert_pathways` | boolean | YES | false |  |
| `admit_alert_wellness_haven` | boolean | YES | false |  |
| `admit_alert_flagler` | boolean | YES | false |  |
| `admit_alert_prism` | boolean | YES | false |  |
| `admit_alert_golden_road` | boolean | YES | false |  |
| `admit_alert_west_hollywood` | boolean | YES | false |  |
| `admit_alert_mindfree` | boolean | YES | false |  |
| `admit_alert_bright_mission` | boolean | YES | false |  |
| `notes` | text | YES |  |  |
| `call_note` | text | YES |  |  |
| `disposition` | character varying(100) | YES |  |  |
| `hotlist_note` | text | YES |  |  |
| `is_hotlist` | boolean | YES | false |  |
| `status` | character varying(100) | YES |  |  |
| `lead_source` | character varying(100) | YES |  |  |
| `salesforce_lead_id` | character varying(18) | YES |  |  |
| `salesforce_sync_status` | character varying(50) | YES |  |  |
| `salesforce_last_sync_at` | timestamp with time zone | YES |  |  |
| `salesforce_sync_error` | text | YES |  |  |
| `rep_notes` | text | YES |  |  |
| `sf_status_override` | character varying(100) | YES |  |  |
| `imessage_phone_id` | character varying(36) | YES |  |  |
| `salesforce_instance_url` | character varying(255) | YES |  |  |
| `salesforce_link_source` | character varying(20) | YES |  |  |
| `salesforce_sync_attempted_at` | timestamp with time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Google Ads

### `ad_grades`
**15960 rows** | **15 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ad_grades_id_seq'::regclass) | PK |
| `account_id` | character varying(50) | NO |  |  |
| `ad_id` | character varying(50) | NO |  |  |
| `image_hash` | character varying(100) | YES |  |  |
| `overall_grade` | character(1) | NO |  |  |
| `overall_score` | double precision | NO |  |  |
| `visual_score` | double precision | YES |  |  |
| `performance_score` | double precision | YES |  |  |
| `message_clarity_score` | double precision | YES |  |  |
| `emotional_appeal_score` | double precision | YES |  |  |
| `brand_consistency_score` | double precision | YES |  |  |
| `positive_patterns` | jsonb | YES |  |  |
| `negative_patterns` | jsonb | YES |  |  |
| `strengths` | jsonb | YES |  |  |
| `weaknesses` | jsonb | YES |  |  |
| `recommendations` | jsonb | YES |  |  |
| `current_ctr` | double precision | YES |  |  |
| `current_cpl` | double precision | YES |  |  |
| `current_spend` | double precision | YES |  |  |
| `current_leads` | integer | YES |  |  |
| `current_impressions` | integer | YES |  |  |
| `ctr_vs_avg` | double precision | YES |  |  |
| `cpl_vs_avg` | double precision | YES |  |  |
| `grading_model` | character varying(50) | YES |  |  |
| `grade_date` | date | YES | CURRENT_DATE |  |
| `graded_at` | timestamp without time zone | YES | now() |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `headline_score` | double precision | YES |  |  |
| `headline_length` | integer | YES |  |  |
| `headline_structure` | character varying(50) | YES |  |  |
| `headline_patterns` | jsonb | YES |  |  |
| `body_score` | double precision | YES |  |  |
| `body_length` | integer | YES |  |  |
| `body_sentence_count` | integer | YES |  |  |
| `body_opening_pattern` | character varying(50) | YES |  |  |
| `body_has_cta` | boolean | YES | false |  |
| `body_has_social_proof` | boolean | YES | false |  |
| `body_patterns` | jsonb | YES |  |  |
| `cta_type` | character varying(50) | YES |  |  |
| `cta_score` | double precision | YES |  |  |
| `headline_vs_optimal` | double precision | YES |  |  |
| `body_vs_optimal` | double precision | YES |  |  |
| `copy_formula_match` | character varying(100) | YES |  |  |
| `readability_score` | double precision | YES |  |  |
| `keyword_match_score` | double precision | YES |  |  |

### `ad_group_performance`
**10281 rows** | **15 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ad_group_performance_id_seq'... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `ad_group_status` | character varying | YES |  |  |
| `ad_group_type` | character varying | YES |  |  |
| `ad_group_resource_name` | character varying | YES |  |  |
| `labels` | character varying | YES |  |  |
| `base_ad_group` | character varying | YES |  |  |
| `ad_rotation_mode` | character varying | YES |  |  |
| `target_roas` | bigint | YES |  |  |
| `effective_target_roas` | bigint | YES |  |  |
| `effective_target_roas_source` | character varying | YES |  |  |
| `effective_target_cpa_source` | character varying | YES |  |  |
| `optimized_targeting_enabled` | boolean | YES |  |  |
| `display_custom_bid_dimension` | character varying | YES |  |  |
| `targeting_settings` | character varying | YES |  |  |
| `audience_settings` | boolean | YES |  |  |
| `final_url_suffix` | character varying | YES |  |  |
| `tracking_url_template` | character varying | YES |  |  |
| `url_custom_parameters` | character varying | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversion_value` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `value_per_conversion` | double precision | YES |  |  |
| `engagements` | bigint | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `cross_device_conversions` | double precision | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `average_cpe` | double precision | YES |  |  |
| `average_cpc` | double precision | YES |  |  |
| `average_cpm` | double precision | YES |  |  |
| `average_cost` | double precision | YES |  |  |
| `roas` | double precision | YES |  |  |
| `search_impression_share` | double precision | YES |  |  |
| `search_top_impression_share` | double precision | YES |  |  |
| `search_absolute_top_impression_share` | double precision | YES |  |  |
| `search_rank_lost_impression_share` | double precision | YES |  |  |
| `search_budget_lost_absolute_top_impression_share` | double precision | YES |  |  |
| `search_budget_lost_top_impression_share` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `device` | character varying | YES |  |  |
| `day_of_week` | character varying | YES |  |  |
| `ad_network_type` | character varying | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `last_synced_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ads_performance`
**15734 rows** | **20 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ads_performance_id_seq'::reg... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `ad_id` | bigint | YES |  |  |
| `ad_type` | character varying | YES |  |  |
| `ad_status` | character varying | YES |  |  |
| `ad_resource_name` | character varying | YES |  |  |
| `ad_strength` | character varying | YES |  |  |
| `text_ad_headline` | character varying | YES |  |  |
| `text_ad_description_1` | character varying | YES |  |  |
| `text_ad_description_2` | character varying | YES |  |  |
| `call_ad_phone_number` | character varying | YES |  |  |
| `call_ad_business_name` | character varying | YES |  |  |
| `image_ad_url` | character varying | YES |  |  |
| `image_ad_mime_type` | character varying | YES |  |  |
| `policy_approval_status` | character varying | YES |  |  |
| `policy_review_status` | character varying | YES |  |  |
| `final_urls` | character varying | YES |  |  |
| `final_url_suffix` | character varying | YES |  |  |
| `final_mobile_urls` | character varying | YES |  |  |
| `tracking_url_template` | character varying | YES |  |  |
| `url_custom_parameters` | character varying | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `conversion_value` | double precision | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `value_per_conversion` | double precision | YES |  |  |
| `engagements` | bigint | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `average_cpm` | double precision | YES |  |  |
| `average_cpc` | double precision | YES |  |  |
| `average_cost` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `all_conversions_from_interactions_rate` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `roas` | integer | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `device` | character varying | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `campaign_performance`
**2878 rows** | **6264 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('campaign_performance_id_seq'... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `campaign_status` | character varying | YES |  |  |
| `campaign_type` | character varying | YES |  |  |
| `campaign_resource_name` | character varying | YES |  |  |
| `serving_status` | character varying | YES |  |  |
| `ad_serving_optimization_status` | character varying | YES |  |  |
| `optimization_score` | double precision | YES |  |  |
| `ad_network_type` | character varying | YES |  |  |
| `campaign_budget_id` | bigint | YES |  |  |
| `campaign_budget` | character varying | YES |  |  |
| `campaign_budget_amount_micros` | bigint | YES |  |  |
| `campaign_budget_amount` | bigint | YES |  |  |
| `campaign_budget_name` | character varying | YES |  |  |
| `campaign_budget_type` | character varying | YES |  |  |
| `campaign_budget_delivery_method` | character varying | YES |  |  |
| `bidding_strategy_id` | bigint | YES |  |  |
| `bidding_strategy` | character varying | YES |  |  |
| `bidding_strategy_type` | character varying | YES |  |  |
| `bidding_strategy_name` | character varying | YES |  |  |
| `maximize_conversion_value_target_roas` | double precision | YES |  |  |
| `target_google_search` | boolean | YES |  |  |
| `target_search_network` | boolean | YES |  |  |
| `target_content_network` | boolean | YES |  |  |
| `target_partner_search_network` | boolean | YES |  |  |
| `target_roas` | double precision | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `average_cpv` | double precision | YES |  |  |
| `average_cost` | double precision | YES |  |  |
| `average_cpc` | double precision | YES |  |  |
| `average_cpm` | double precision | YES |  |  |
| `average_cpe` | double precision | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversion_value` | double precision | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `value_per_conversion` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `all_conversions_from_interactions_rate` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `cross_device_conversions` | double precision | YES |  |  |
| `cost_per_all_conversions` | double precision | YES |  |  |
| `value_per_all_conversions` | double precision | YES |  |  |
| `search_impression_share` | double precision | YES |  |  |
| `search_top_impression_share` | double precision | YES |  |  |
| `search_absolute_top_impression_share` | double precision | YES |  |  |
| `search_rank_lost_impression_share` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `phone_calls` | bigint | YES |  |  |
| `phone_impressions` | bigint | YES |  |  |
| `phone_through_rate` | double precision | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `interaction_event_types` | character varying | YES |  |  |
| `engagements` | bigint | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `active_view_impressions` | bigint | YES |  |  |
| `active_view_measurable_impressions` | bigint | YES |  |  |
| `active_view_viewability` | double precision | YES |  |  |
| `active_view_measurability` | double precision | YES |  |  |
| `active_view_ctr` | double precision | YES |  |  |
| `active_view_cpm` | double precision | YES |  |  |
| `invalid_clicks` | bigint | YES |  |  |
| `invalid_click_rate` | double precision | YES |  |  |
| `campaign_target_settings` | character varying | YES |  |  |
| `campaign_positive_target_type` | character varying | YES |  |  |
| `campaign_negative_target_type` | character varying | YES |  |  |
| `roas` | double precision | YES |  |  |
| `tracking_url_template` | character varying | YES |  |  |
| `final_url_suffix` | character varying | YES |  |  |
| `url_custom_parameters` | character varying | YES |  |  |
| `campaign_start_date` | date | YES |  |  |
| `campaign_end_date` | date | YES |  |  |
| `day_of_week` | character varying | YES |  |  |
| `week` | character varying | YES |  |  |
| `month` | character varying | YES |  |  |
| `quarter` | character varying | YES |  |  |
| `year` | integer | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `last_synced_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `conversion_actions`
**5057 rows** | **4072 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('conversion_actions_id_seq'::... | PK |
| `customer_id` | bigint | YES |  |  |
| `conversion_action_id` | bigint | YES |  |  |
| `conversion_action_name` | character varying | YES |  |  |
| `conversion_action_category` | character varying | YES |  |  |
| `conversion_action_type` | character varying | YES |  |  |
| `conversion_action_origin` | character varying | YES |  |  |
| `primary_for_goal` | boolean | YES |  |  |
| `counting_type` | character varying | YES |  |  |
| `attribution_model` | character varying | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `geographic_performance`
**10 rows** | **192 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('geographic_performance_id_se... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `geographic_view_country_criterion_id` | bigint | YES |  |  |
| `geographic_view_location_type` | character varying | YES |  |  |
| `target_city_name` | character varying | YES |  |  |
| `target_state_name` | character varying | YES |  |  |
| `target_district_name` | character varying | YES |  |  |
| `target_region_name` | character varying | YES |  |  |
| `target_postal_code` | character varying | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `ad_network_type` | character varying | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `synced_at` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying | YES |  |  |

### `google_ads_change_events`
**7255 rows** | **19 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('google_ads_change_events_id_... | PK |
| `customer_id` | bigint | YES |  |  |
| `resource_name` | character varying(500) | NO |  |  |
| `change_resource_name` | character varying(500) | NO |  |  |
| `change_date_time` | timestamp with time zone | NO |  |  |
| `campaign_resource_name` | character varying(500) | NO |  |  |
| `ad_group_resource_name` | character varying(500) | NO |  |  |
| `asset_resource_name` | character varying(500) | NO |  |  |
| `change_resource_type` | character varying(100) | NO |  |  |
| `resource_change_operation` | character varying(50) | NO |  |  |
| `user_email` | character varying(320) | YES |  |  |
| `client_type` | character varying(100) | YES |  |  |
| `changed_fields` | json | YES |  |  |
| `old_resource_json` | json | YES |  |  |
| `new_resource_json` | json | YES |  |  |
| `synced_at` | timestamp with time zone | NO |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying(255) | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying(255) | YES |  |  |
| `asset_id` | bigint | YES |  |  |
| `asset_name` | character varying(255) | YES |  |  |
| `match_confidence` | integer | YES |  |  |
| `match_method` | character varying(50) | YES |  |  |
| `user_confirmed` | boolean | YES | false |  |
| `potential_match_ids` | jsonb | YES |  |  |
| `recommendation_feedback_id` | bigint | YES |  |  |
| `impact_measured` | boolean | YES | false |  |
| `impact_score` | double precision | YES | 0.0 |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `google_ads_change_status`
**27472 rows** | **30 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('google_ads_change_status_id_... | PK |
| `customer_id` | bigint | YES |  |  |
| `resource_name` | character varying(500) | NO |  |  |
| `resource_type` | character varying(100) | NO |  |  |
| `resource_status` | character varying(50) | NO |  |  |
| `last_change_date_time` | timestamp with time zone | NO |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying(255) | YES |  |  |
| `campaign_resource` | character varying(500) | YES |  |  |
| `campaign_criterion_resource` | character varying(500) | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying(255) | YES |  |  |
| `ad_group_resource` | character varying(500) | YES |  |  |
| `ad_group_criterion_resource` | character varying(500) | YES |  |  |
| `ad_group_ad_resource` | character varying(500) | YES |  |  |
| `synced_at` | timestamp with time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `google_ads_customer_accounts`
**17 rows** | **120 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('google_ads_customer_accounts... | PK |
| `customer_id` | character varying(20) | NO |  |  |
| `customer_name` | character varying(255) | YES |  |  |
| `discovered_via_api` | boolean | YES |  |  |
| `discovered_from_data` | boolean | YES |  |  |
| `discovered_from_ga4` | boolean | YES |  |  |
| `discovered_from_config` | boolean | YES |  |  |
| `manually_added` | boolean | YES |  |  |
| `is_active` | boolean | NO |  |  |
| `is_queryable` | boolean | NO |  |  |
| `last_sync_date` | timestamp without time zone | YES |  |  |
| `last_discovery_date` | timestamp without time zone | YES |  |  |
| `total_records_synced` | integer | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | NO | now() |  |
| `notes` | text | YES |  |  |
| `organization_id` | character varying | YES |  |  |

### `google_ads_data`
**12324 rows** | **9512 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('google_ads_data_id_seq'::reg... | PK |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `clicks` | integer | YES |  |  |
| `impressions` | integer | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `average_cost_per_click` | double precision | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `conversion_value` | double precision | YES |  |  |
| `return_on_ad_spend` | double precision | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `engagements` | integer | YES |  |  |
| `search_impression_share` | double precision | YES |  |  |
| `search_top_impression_share` | double precision | YES |  |  |
| `search_absolute_top_impression_share` | double precision | YES |  |  |
| `lost_impression_share_rank` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `customer_id` | bigint | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `keyword_performance`
**422781 rows** | **465 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('keyword_performance_id_seq':... | PK |
| `customer_id` | character varying | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `keyword_text` | character varying | YES |  |  |
| `match_type` | character varying | YES |  |  |
| `keyword_status` | character varying | YES |  |  |
| `quality_score` | integer | YES |  |  |
| `creative_quality_score` | character varying | YES |  |  |
| `post_click_quality_score` | character varying | YES |  |  |
| `search_predicted_ctr` | character varying | YES |  |  |
| `max_cpc_bid_micros` | bigint | YES |  |  |
| `first_page_cpc_micros` | bigint | YES |  |  |
| `top_of_page_cpc_micros` | bigint | YES |  |  |
| `clicks` | integer | YES |  |  |
| `impressions` | integer | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `average_cost_per_click` | double precision | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `conversion_value` | double precision | YES |  |  |
| `search_impression_share` | double precision | YES |  |  |
| `search_top_impression_share` | double precision | YES |  |  |
| `search_absolute_top_impression_share` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `ad_group_criterion_id` | bigint | YES |  |  |
| `ad_group_criterion_negative` | boolean | YES |  |  |
| `historical_quality_score` | integer | YES |  |  |
| `historical_creative_quality_score` | character varying | YES |  |  |
| `historical_landing_page_quality_score` | character varying | YES |  |  |
| `historical_search_predicted_ctr` | character varying | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `view_through_conversions` | double precision | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `search_term_keyword_recommendations`
**1 rows** | **160 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('search_term_keyword_recommen... | PK |
| `campaign_id` | integer | NO |  |  |
| `campaign_name` | character varying(255) | NO |  |  |
| `search_term` | character varying(500) | NO |  |  |
| `opportunity_score` | double precision | NO |  |  |
| `confidence` | double precision | NO |  |  |
| `conversions` | integer | YES |  |  |
| `cost` | double precision | YES |  |  |
| `ctr` | double precision | YES |  |  |
| `cpa` | double precision | YES |  |  |
| `volume` | integer | YES |  |  |
| `recommended_match_type` | character varying(50) | YES |  |  |
| `estimated_monthly_impact` | double precision | YES |  |  |
| `status` | character varying(50) | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `implemented_date` | timestamp without time zone | YES |  |  |
| `measured_date` | timestamp without time zone | YES |  |  |
| `actual_impact` | double precision | YES |  |  |
| `user_notes` | text | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `search_term_learnings`
**140 rows** | **264 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('search_term_learnings_id_seq... | PK |
| `pattern` | character varying(255) | NO |  |  |
| `recommendation_type` | character varying(50) | YES |  |  |
| `search_term_quality` | character varying(50) | YES |  |  |
| `campaign_category` | character varying(100) | YES |  |  |
| `intent_type` | character varying(50) | YES |  |  |
| `success_rate` | double precision | YES | 0.0 |  |
| `avg_accuracy` | double precision | YES | 0.0 |  |
| `confidence` | integer | YES | 0 |  |
| `measured_count` | integer | YES | 0 |  |
| `avg_impact` | double precision | YES | 0.0 |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `last_used_at` | timestamp without time zone | YES |  |  |
| `learning_tier` | character varying(20) | NO | 'global'::character varying |  |
| `organization_id` | character varying(36) | NO | '__global__'::character varying |  |
| `industry` | character varying(50) | NO | '__all__'::character varying |  |

### `search_term_negative_recommendations`
**0 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('search_term_negative_recomme... | PK |
| `campaign_id` | integer | NO |  |  |
| `campaign_name` | character varying(255) | NO |  |  |
| `search_term` | character varying(500) | NO |  |  |
| `risk_score` | double precision | NO |  |  |
| `confidence` | double precision | NO |  |  |
| `clicks` | integer | YES |  |  |
| `cost` | double precision | YES |  |  |
| `conversions` | integer | YES |  |  |
| `reason` | character varying(100) | YES |  |  |
| `recommended_match_type` | character varying(50) | YES |  |  |
| `estimated_monthly_savings` | double precision | YES |  |  |
| `status` | character varying(50) | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `implemented_date` | timestamp without time zone | YES |  |  |
| `measured_date` | timestamp without time zone | YES |  |  |
| `actual_savings` | double precision | YES |  |  |
| `user_notes` | text | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `search_term_performance`
**3766649 rows** | **3837 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('search_term_performance_id_s... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `keyword_criterion_id` | bigint | YES |  |  |
| `keyword_text` | character varying | YES |  |  |
| `keyword_match_type` | character varying | YES |  |  |
| `search_term` | character varying | YES |  |  |
| `search_term_match_type` | character varying | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `engagements` | bigint | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `average_cost` | double precision | YES |  |  |
| `average_cpc` | double precision | YES |  |  |
| `average_cpe` | double precision | YES |  |  |
| `average_cpm` | double precision | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversions_value` | double precision | YES |  |  |
| `conversions_from_interactions_rate` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `value_per_all_conversions` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `cross_device_conversions` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `average_cpv` | double precision | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `device` | character varying | YES |  |  |
| `ad_network_type` | character varying | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Meta (Facebook/Instagram) Ads

### `meta_ads_accounts`
**24 rows** | **56 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `account_id` | character varying(50) | NO |  | PK |
| `name` | character varying(255) | NO |  |  |
| `currency` | character varying(10) | YES |  |  |
| `timezone_name` | character varying(100) | YES |  |  |
| `timezone_offset_hours` | integer | YES |  |  |
| `account_status` | integer | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `last_synced_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_ad_sets`
**111 rows** | **504 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `adset_id` | character varying(50) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `campaign_id` | character varying(50) | NO |  | FK -> `meta_ads_campaigns.campaign_id` |
| `name` | character varying(255) | NO |  |  |
| `status` | character varying(50) | YES |  |  |
| `effective_status` | character varying(50) | YES |  |  |
| `optimization_goal` | character varying(50) | YES |  |  |
| `billing_event` | character varying(50) | YES |  |  |
| `destination_type` | character varying(50) | YES |  |  |
| `targeting` | jsonb | YES |  |  |
| `meta_created_time` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_ads`
**604 rows** | **536 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `ad_id` | character varying(50) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `campaign_id` | character varying(50) | NO |  | FK -> `meta_ads_campaigns.campaign_id` |
| `adset_id` | character varying(50) | NO |  | FK -> `meta_ads_ad_sets.adset_id` |
| `creative_id` | character varying(50) | YES |  | FK -> `meta_ads_creatives.creative_id` |
| `name` | character varying(255) | NO |  |  |
| `status` | character varying(50) | YES |  |  |
| `effective_status` | character varying(50) | YES |  |  |
| `meta_created_time` | timestamp without time zone | YES |  |  |
| `meta_updated_time` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `image_hash` | character varying(64) | YES |  |  |
| `video_id` | character varying(50) | YES |  |  |
| `media_type` | character varying(20) | YES |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_campaigns`
**46 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `campaign_id` | character varying(50) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `name` | character varying(255) | NO |  |  |
| `objective` | character varying(50) | YES |  |  |
| `status` | character varying(50) | YES |  |  |
| `effective_status` | character varying(50) | YES |  |  |
| `special_ad_categories` | jsonb | YES |  |  |
| `daily_budget` | bigint | YES |  |  |
| `lifetime_budget` | bigint | YES |  |  |
| `meta_created_time` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_creatives`
**2845 rows** | **21 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `creative_id` | character varying(50) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `name` | character varying(255) | YES |  |  |
| `headline` | character varying(500) | YES |  |  |
| `body` | text | YES |  |  |
| `cta_type` | character varying(50) | YES |  |  |
| `link_url` | text | YES |  |  |
| `link_destination_display_url` | character varying(255) | YES |  |  |
| `image_hash` | character varying(100) | YES |  | FK -> `meta_ads_images.image_hash` |
| `video_id` | character varying(50) | YES |  | FK -> `meta_ads_videos.video_id` |
| `thumbnail_url` | text | YES |  |  |
| `creative_type` | character varying(50) | YES |  |  |
| `object_story_spec` | jsonb | YES |  |  |
| `asset_feed_spec` | jsonb | YES |  |  |
| `actor_id` | character varying(50) | YES |  |  |
| `instagram_actor_id` | character varying(50) | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_images`
**796 rows** | **1328 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `image_hash` | character varying(100) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `s3_path` | character varying(500) | YES |  |  |
| `original_url` | text | YES |  |  |
| `name` | character varying(255) | YES |  |  |
| `width` | integer | YES |  |  |
| `height` | integer | YES |  |  |
| `meta_created_time` | timestamp without time zone | YES |  |  |
| `downloaded_at` | timestamp without time zone | YES |  |  |
| `download_status` | character varying(20) | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_insights_daily`
**7035 rows** | **15 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('meta_ads_insights_daily_id_s... | PK |
| `ad_id` | character varying(50) | NO |  | FK -> `meta_ads_ads.ad_id` |
| `account_id` | character varying(50) | NO |  |  |
| `campaign_id` | character varying(50) | NO |  |  |
| `adset_id` | character varying(50) | NO |  |  |
| `date` | timestamp without time zone | NO |  |  |
| `impressions` | bigint | YES |  |  |
| `reach` | bigint | YES |  |  |
| `frequency` | numeric | YES |  |  |
| `spend` | numeric | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `unique_clicks` | bigint | YES |  |  |
| `inline_link_clicks` | bigint | YES |  |  |
| `unique_inline_link_clicks` | bigint | YES |  |  |
| `ctr` | numeric | YES |  |  |
| `unique_ctr` | numeric | YES |  |  |
| `inline_link_click_ctr` | numeric | YES |  |  |
| `cpc` | numeric | YES |  |  |
| `cpm` | numeric | YES |  |  |
| `cost_per_unique_click` | numeric | YES |  |  |
| `cost_per_unique_inline_link_click` | numeric | YES |  |  |
| `actions` | jsonb | YES |  |  |
| `action_values` | jsonb | YES |  |  |
| `cost_per_action_type` | jsonb | YES |  |  |
| `conversions` | jsonb | YES |  |  |
| `conversion_values` | jsonb | YES |  |  |
| `video_play_actions` | jsonb | YES |  |  |
| `video_p25_watched` | jsonb | YES |  |  |
| `video_p50_watched` | jsonb | YES |  |  |
| `video_p75_watched` | jsonb | YES |  |  |
| `video_p100_watched` | jsonb | YES |  |  |
| `video_thruplay` | jsonb | YES |  |  |
| `video_avg_time_watched` | jsonb | YES |  |  |
| `video_continuous_2sec` | jsonb | YES |  |  |
| `cost_per_thruplay` | jsonb | YES |  |  |
| `quality_ranking` | character varying(30) | YES |  |  |
| `engagement_rate_ranking` | character varying(30) | YES |  |  |
| `conversion_rate_ranking` | character varying(30) | YES |  |  |
| `estimated_ad_recall_lift` | numeric | YES |  |  |
| `estimated_ad_recallers` | bigint | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_insights_demographics`
**71000 rows** | **73 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('meta_ads_insights_demographi... | PK |
| `ad_id` | character varying(50) | NO |  | FK -> `meta_ads_ads.ad_id` |
| `account_id` | character varying(50) | NO |  |  |
| `campaign_id` | character varying(50) | NO |  |  |
| `adset_id` | character varying(50) | NO |  |  |
| `date` | timestamp without time zone | NO |  |  |
| `age` | character varying(10) | NO |  |  |
| `gender` | character varying(10) | NO |  |  |
| `impressions` | bigint | YES |  |  |
| `reach` | bigint | YES |  |  |
| `spend` | numeric | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `inline_link_clicks` | bigint | YES |  |  |
| `actions` | jsonb | YES |  |  |
| `cost_per_action_type` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `meta_ads_sync_log`
**12561 rows** | **3920 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('meta_ads_sync_log_id_seq'::r... | PK |
| `account_id` | character varying(50) | NO |  |  |
| `sync_type` | character varying(50) | NO |  |  |
| `sync_date` | timestamp without time zone | YES |  |  |
| `status` | character varying(20) | NO |  |  |
| `records_processed` | integer | YES |  |  |
| `error_message` | text | YES |  |  |
| `started_at` | timestamp without time zone | NO |  |  |
| `completed_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | YES |  |  |

### `meta_ads_videos`
**49 rows** | **296 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `video_id` | character varying(50) | NO |  | PK |
| `account_id` | character varying(50) | NO |  | FK -> `meta_ads_accounts.account_id` |
| `title` | character varying(255) | YES |  |  |
| `s3_path` | character varying(500) | YES |  |  |
| `thumbnail_s3_path` | character varying(500) | YES |  |  |
| `original_url` | text | YES |  |  |
| `thumbnail_original_url` | text | YES |  |  |
| `duration_seconds` | numeric | YES |  |  |
| `meta_created_time` | timestamp without time zone | YES |  |  |
| `downloaded_at` | timestamp without time zone | YES |  |  |
| `download_status` | character varying(20) | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying(36) | YES |  |  |

### `meta_targeting_options`
**1425 rows** | **1248 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(50) | NO |  | PK |
| `type` | character varying(50) | NO |  |  |
| `name` | character varying(500) | NO |  |  |
| `path` | jsonb | YES |  |  |
| `audience_size_lower_bound` | bigint | YES |  |  |
| `audience_size_upper_bound` | bigint | YES |  |  |
| `description` | text | YES |  |  |
| `raw_data` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

---

## GA4 Analytics

### `ga4_acquisition_daily`
**8580 rows** | **2512 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_acquisition_daily_id_seq... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `first_user_source` | character varying(255) | YES |  |  |
| `first_user_medium` | character varying(100) | YES |  |  |
| `first_user_campaign` | character varying(500) | YES |  |  |
| `first_user_channel_group` | character varying(100) | YES |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_content_groups_daily`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_content_groups_daily_id_... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `content_group` | character varying(255) | YES |  |  |
| `content_type` | character varying(100) | YES |  |  |
| `screen_page_views` | integer | NO |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_devices_daily`
**15256 rows** | **3640 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_devices_daily_id_seq'::r... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `device_category` | character varying(50) | YES |  |  |
| `browser` | character varying(100) | YES |  |  |
| `operating_system` | character varying(100) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_events_daily`
**12941 rows** | **2728 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_events_daily_id_seq'::re... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `event_name` | character varying(255) | YES |  |  |
| `is_key_event` | boolean | NO |  |  |
| `event_count` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `event_value` | numeric | NO |  |  |
| `conversions` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_file_downloads_daily`
**28274 rows** | **7000 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_file_downloads_daily_id_... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `file_name` | character varying(500) | YES |  |  |
| `file_extension` | character varying(20) | YES |  |  |
| `link_url` | character varying(2000) | YES |  |  |
| `page_path` | character varying(2000) | YES |  |  |
| `event_count` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_geo_daily`
**63085 rows** | **16 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_geo_daily_id_seq'::regcl... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `country` | character varying(100) | YES |  |  |
| `region` | character varying(255) | YES |  |  |
| `city` | character varying(255) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_google_ads_daily`
**0 rows** | **64 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_google_ads_daily_id_seq'... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `google_ads_campaign_name` | character varying(500) | YES |  |  |
| `google_ads_campaign_id` | character varying(50) | YES |  |  |
| `google_ads_ad_group_name` | character varying(500) | YES |  |  |
| `google_ads_ad_group_id` | character varying(50) | YES |  |  |
| `google_ads_keyword_text` | character varying(500) | YES |  |  |
| `google_ads_ad_network_type` | character varying(50) | YES |  |  |
| `google_ads_query` | character varying(1000) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `screen_page_views` | integer | NO |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `google_ads_clicks` | integer | NO |  |  |
| `google_ads_impressions` | integer | NO |  |  |
| `google_ads_cost` | numeric | NO |  |  |
| `cost_per_conversion` | numeric | YES |  |  |
| `return_on_ad_spend` | numeric | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_hourly_patterns_daily`
**27648 rows** | **6152 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_hourly_patterns_daily_id... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `hour` | integer | NO |  |  |
| `day_of_week_name` | character varying(20) | NO |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `screen_page_views` | integer | NO |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_landing_pages_extended_daily`
**43111 rows** | **18 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_landing_pages_extended_d... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `landing_page` | character varying(2000) | YES |  |  |
| `landing_page_plus_query` | character varying(4000) | YES |  |  |
| `page_referrer` | character varying(2000) | YES |  |  |
| `hostname` | character varying(255) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_languages_daily`
**6918 rows** | **1656 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_languages_daily_id_seq':... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `language` | character varying(100) | YES |  |  |
| `language_code` | character varying(20) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_outbound_clicks_daily`
**28519 rows** | **7072 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_outbound_clicks_daily_id... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `link_domain` | character varying(255) | YES |  |  |
| `link_url` | character varying(2000) | YES |  |  |
| `link_text` | character varying(500) | YES |  |  |
| `page_path` | character varying(2000) | YES |  |  |
| `event_count` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_pages_daily`
**28351 rows** | **9944 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_pages_daily_id_seq'::reg... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `page_path` | character varying(2000) | YES |  |  |
| `page_title` | character varying(500) | YES |  |  |
| `hostname` | character varying(255) | YES |  |  |
| `landing_page` | character varying(2000) | YES |  |  |
| `screen_page_views` | integer | NO |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `entrances` | integer | NO |  |  |
| `exits` | integer | NO |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_property_mapping`
**7 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_property_mapping_id_seq'... | PK |
| `google_ads_customer_id` | character varying(20) | NO |  |  |
| `ga4_property_id` | character varying(20) | NO |  |  |
| `ga4_account_id` | character varying(20) | NO |  |  |
| `property_name` | character varying(255) | YES |  |  |
| `website_url` | character varying(500) | YES |  |  |
| `google_ads_link_id` | character varying(100) | YES |  |  |
| `is_active` | boolean | NO |  |  |
| `last_sync_date` | date | YES |  |  |
| `earliest_data_date` | date | YES |  |  |
| `data_retention_months` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `updated_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_referrers_daily`
**21269 rows** | **10104 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_referrers_daily_id_seq':... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `page_referrer` | character varying(2000) | YES |  |  |
| `referrer_domain` | character varying(255) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_scroll_depth_daily`
**39582 rows** | **9248 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_scroll_depth_daily_id_se... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `page_path` | character varying(2000) | YES |  |  |
| `percent_scrolled` | integer | YES |  |  |
| `event_count` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_site_search_daily`
**2106 rows** | **536 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_site_search_daily_id_seq... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `search_term` | character varying(500) | YES |  |  |
| `event_count` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_summary_daily`
**2105 rows** | **608 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_summary_daily_id_seq'::r... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `total_sessions` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `returning_users` | integer | NO |  |  |
| `total_page_views` | integer | NO |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `sessions_per_user` | numeric | YES |  |  |
| `total_conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_sync_log`
**5283 rows** | **1152 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_sync_log_id_seq'::regclass) | PK |
| `property_mapping_id` | integer | YES |  | FK -> `ga4_property_mapping.id` |
| `sync_date` | date | NO |  |  |
| `sync_type` | character varying(20) | NO |  |  |
| `table_name` | character varying(50) | YES |  |  |
| `status` | character varying(20) | NO |  |  |
| `records_processed` | integer | NO |  |  |
| `records_inserted` | integer | NO |  |  |
| `records_updated` | integer | NO |  |  |
| `error_message` | text | YES |  |  |
| `api_tokens_consumed` | integer | NO |  |  |
| `started_at` | timestamp without time zone | NO |  |  |
| `completed_at` | timestamp without time zone | YES |  |  |
| `duration_seconds` | integer | YES |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_traffic_daily`
**9528 rows** | **2880 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_traffic_daily_id_seq'::r... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `session_default_channel` | character varying(100) | YES |  |  |
| `session_source` | character varying(255) | YES |  |  |
| `session_medium` | character varying(100) | YES |  |  |
| `session_campaign` | character varying(500) | YES |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `new_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |
| `organization_id` | character varying | YES |  |  |

### `ga4_user_types_daily`
**5098 rows** | **1360 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_user_types_daily_id_seq'... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `new_vs_returning` | character varying(20) | NO |  |  |
| `sessions` | integer | NO |  |  |
| `active_users` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `engaged_sessions` | integer | NO |  |  |
| `engagement_rate` | numeric | YES |  |  |
| `avg_session_duration` | numeric | YES |  |  |
| `screen_page_views` | integer | NO |  |  |
| `screens_per_session` | numeric | YES |  |  |
| `bounce_rate` | numeric | YES |  |  |
| `conversions` | integer | NO |  |  |
| `total_revenue` | numeric | NO |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

### `ga4_video_engagement_daily`
**28273 rows** | **6832 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ga4_video_engagement_daily_i... | PK |
| `property_mapping_id` | integer | NO |  | FK -> `ga4_property_mapping.id` |
| `date` | date | NO |  |  |
| `video_title` | character varying(500) | YES |  |  |
| `video_url` | character varying(2000) | YES |  |  |
| `video_provider` | character varying(50) | YES |  |  |
| `page_path` | character varying(2000) | YES |  |  |
| `video_starts` | integer | NO |  |  |
| `video_completions` | integer | NO |  |  |
| `total_users` | integer | NO |  |  |
| `avg_video_percent` | numeric | YES |  |  |
| `created_at` | timestamp without time zone | NO |  |  |

---

## Calls & Tracking

### `call_level_data`
**74685 rows** | **64 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `gclid` | character varying | YES |  |  |
| `call_id` | bigint | NO | nextval('call_level_data_call_id_seq'... | PK |
| `caller_phone` | character varying | YES |  |  |
| `call_datetime` | timestamp without time zone | YES |  |  |
| `call_duration_seconds` | integer | YES |  |  |
| `transcript` | text | YES |  |  |
| `call_outcome` | character varying | YES |  |  |
| `caller_age` | integer | YES |  |  |
| `caller_gender` | character varying | YES |  |  |
| `city` | character varying | YES |  |  |
| `state` | character varying | YES |  |  |
| `zip_code` | character varying | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `keyword` | character varying | YES |  |  |
| `landing_page_url` | character varying | YES |  |  |
| `tracking_number` | character varying | YES |  |  |
| `direction` | character varying | YES |  |  |
| `likelihood` | integer | YES |  |  |
| `source` | character varying | YES |  |  |
| `tracking_source` | character varying | YES |  |  |
| `referrer` | character varying | YES |  |  |
| `utm_source` | character varying | YES |  |  |
| `utm_medium` | character varying | YES |  |  |
| `utm_campaign` | character varying | YES |  |  |
| `ga_source` | character varying | YES |  |  |
| `ga_medium` | character varying | YES |  |  |
| `ga_campaign` | character varying | YES |  |  |
| `ring_time` | integer | YES |  |  |
| `talk_time` | integer | YES |  |  |
| `is_first_call` | boolean | YES |  |  |
| `recording_url` | character varying | YES |  |  |
| `agent_id` | character varying | YES |  |  |
| `agent_name` | character varying | YES |  |  |
| `meta_lead_id` | character varying | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |
| `ctm_call_id` | character varying(100) | YES |  |  |
| `ctm_account_id` | character varying(50) | YES |  |  |
| `call_status` | character varying(50) | YES |  |  |
| `fbclid` | character varying(255) | YES |  |  |
| `msclkid` | character varying(255) | YES |  |  |
| `utm_term` | character varying(255) | YES |  |  |
| `utm_content` | character varying(255) | YES |  |  |
| `caller_name` | character varying(255) | YES |  |  |
| `caller_country` | character varying(50) | YES |  |  |
| `ga_client_id` | character varying(255) | YES |  |  |
| `tags` | jsonb | YES |  |  |
| `score` | character varying(50) | YES |  |  |
| `custom_fields` | jsonb | YES |  |  |
| `raw_data` | jsonb | YES |  |  |
| `synced_at` | timestamp with time zone | YES |  |  |
| `sync_hash` | character varying(64) | YES |  |  |
| `searchterm` | character varying(255) | YES |  |  |

### `campaign_alerts`
**4 rows** | **128 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('campaign_alerts_id_seq'::reg... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `alert_type` | character varying(50) | NO |  |  |
| `threshold_value` | double precision | NO |  |  |
| `comparison_operator` | character varying(10) | NO |  |  |
| `is_active` | boolean | YES | true |  |
| `notification_method` | character varying(20) | YES | 'both'::character varying |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `customer_accounts`
**12 rows** | **56 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('customer_accounts_id_seq'::r... | PK |
| `customer_id` | character varying(50) | NO |  |  |
| `account_name` | character varying(255) | YES |  |  |
| `is_active` | boolean | YES | true |  |
| `last_synced_at` | timestamp with time zone | YES |  |  |
| `created_at` | timestamp with time zone | YES | now() |  |
| `updated_at` | timestamp with time zone | YES | now() |  |

---

## B.E.N. (Insurance Eligibility)

### `ben_benefits`
**208 rows** | **576 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `check_id` | uuid | NO |  | FK -> `ben_eligibility_checks.id` |
| `code` | character varying(10) | YES |  |  |
| `name` | character varying(100) | YES |  |  |
| `service_type_codes` | ARRAY | YES |  |  |
| `service_types` | ARRAY | YES |  |  |
| `coverage_level_code` | character varying(10) | YES |  |  |
| `coverage_level` | character varying(50) | YES |  |  |
| `in_plan_network_indicator` | character varying(5) | YES |  |  |
| `is_in_network` | boolean | YES |  |  |
| `benefit_amount` | numeric | YES |  |  |
| `benefit_percent` | numeric | YES |  |  |
| `benefit_quantity` | integer | YES |  |  |
| `benefit_quantity_qualifier` | character varying(10) | YES |  |  |
| `time_qualifier_code` | character varying(10) | YES |  |  |
| `time_qualifier` | character varying(50) | YES |  |  |
| `auth_or_cert_indicator` | character varying(5) | YES |  |  |
| `additional_info` | ARRAY | YES |  |  |
| `related_entities` | jsonb | YES |  |  |
| `raw_benefit` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `plan_coverage` | character varying(255) | YES |  |  |
| `insurance_type_code` | character varying(10) | YES |  |  |
| `insurance_type` | character varying(100) | YES |  |  |
| `description` | text | YES |  |  |
| `message_text` | text | YES |  |  |
| `benefits_date_info` | jsonb | YES |  |  |
| `entity_identifier` | character varying(50) | YES |  |  |
| `entity_name` | character varying(255) | YES |  |  |
| `entity_member_id` | character varying(100) | YES |  |  |
| `entity_phone` | character varying(50) | YES |  |  |
| `entity_url` | character varying(500) | YES |  |  |
| `place_of_service` | character varying(100) | YES |  |  |
| `place_of_service_code` | character varying(10) | YES |  |  |
| `entity_address` | jsonb | YES |  |  |
| `entity_fax` | character varying(50) | YES |  |  |
| `entity_contact_name` | character varying(255) | YES |  |  |
| `entity_npi` | character varying(20) | YES |  |  |
| `entity_taxonomy` | character varying(20) | YES |  |  |
| `benefit_quantity_qualifier_name` | character varying(100) | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_check_history`
**180 rows** | **128 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `check_id` | uuid | NO |  | FK -> `ben_eligibility_checks.id` |
| `action` | character varying(50) | NO |  |  |
| `performed_by` | uuid | YES |  |  |
| `details` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_check_notes`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `check_id` | uuid | NO |  | FK -> `ben_eligibility_checks.id` |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `content` | text | NO |  |  |
| `note_type` | character varying(20) | YES | 'comment'::character varying |  |
| `is_pinned` | boolean | YES | false |  |
| `parent_note_id` | uuid | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_eligibility_checks`
**31 rows** | **648 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `patient_id` | uuid | NO |  | FK -> `ben_patients.id` |
| `policy_id` | uuid | NO |  | FK -> `ben_insurance_policies.id` |
| `requested_by` | uuid | YES |  |  |
| `service_type_codes` | ARRAY | YES |  |  |
| `date_of_service` | date | YES |  |  |
| `stedi_eligibility_search_id` | character varying(255) | YES |  |  |
| `stedi_trace_id` | character varying(255) | YES |  |  |
| `request_payload` | jsonb | YES |  |  |
| `response_payload` | jsonb | YES |  |  |
| `status` | character varying(20) | NO | 'pending'::character varying |  |
| `error_code` | character varying(20) | YES |  |  |
| `error_message` | text | YES |  |  |
| `is_active` | boolean | YES |  |  |
| `coverage_status` | character varying(50) | YES |  |  |
| `plan_name` | character varying(255) | YES |  |  |
| `plan_type` | character varying(50) | YES |  |  |
| `plan_begin_date` | date | YES |  |  |
| `plan_end_date` | date | YES |  |  |
| `ind_deductible_total` | numeric | YES |  |  |
| `ind_deductible_met` | numeric | YES |  |  |
| `ind_deductible_remaining` | numeric | YES |  |  |
| `fam_deductible_total` | numeric | YES |  |  |
| `fam_deductible_met` | numeric | YES |  |  |
| `fam_deductible_remaining` | numeric | YES |  |  |
| `ind_oop_max` | numeric | YES |  |  |
| `ind_oop_met` | numeric | YES |  |  |
| `ind_oop_remaining` | numeric | YES |  |  |
| `fam_oop_max` | numeric | YES |  |  |
| `fam_oop_met` | numeric | YES |  |  |
| `fam_oop_remaining` | numeric | YES |  |  |
| `copay_amount` | numeric | YES |  |  |
| `coinsurance_percent` | integer | YES |  |  |
| `mh_copay` | numeric | YES |  |  |
| `mh_coinsurance_percent` | integer | YES |  |  |
| `mh_inpatient_days_allowed` | integer | YES |  |  |
| `mh_inpatient_days_used` | integer | YES |  |  |
| `mh_inpatient_days_remaining` | integer | YES |  |  |
| `mh_outpatient_visits_allowed` | integer | YES |  |  |
| `mh_outpatient_visits_used` | integer | YES |  |  |
| `mh_outpatient_visits_remaining` | integer | YES |  |  |
| `sa_copay` | numeric | YES |  |  |
| `sa_coinsurance_percent` | integer | YES |  |  |
| `sa_inpatient_days_allowed` | integer | YES |  |  |
| `sa_inpatient_days_used` | integer | YES |  |  |
| `sa_inpatient_days_remaining` | integer | YES |  |  |
| `sa_detox_days_allowed` | integer | YES |  |  |
| `sa_detox_days_used` | integer | YES |  |  |
| `sa_detox_days_remaining` | integer | YES |  |  |
| `prior_auth_required` | boolean | YES |  |  |
| `prior_auth_phone` | character varying(20) | YES |  |  |
| `referral_required` | boolean | YES |  |  |
| `summary_json` | jsonb | YES |  |  |
| `payer_notes` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `response_received_at` | timestamp without time zone | YES |  |  |
| `subscriber_name` | character varying(255) | YES |  |  |
| `subscriber_member_id` | character varying(100) | YES |  |  |
| `subscriber_group_number` | character varying(100) | YES |  |  |
| `subscriber_address` | jsonb | YES |  |  |
| `subscriber_dob_from_response` | date | YES |  |  |
| `subscriber_gender_from_response` | character varying(10) | YES |  |  |
| `dependent_name` | character varying(255) | YES |  |  |
| `dependent_relationship` | character varying(50) | YES |  |  |
| `dependent_dob_from_response` | date | YES |  |  |
| `payer_name_from_response` | character varying(255) | YES |  |  |
| `payer_id_from_response` | character varying(100) | YES |  |  |
| `payer_contact_info` | jsonb | YES |  |  |
| `plan_number` | character varying(100) | YES |  |  |
| `group_number_from_response` | character varying(100) | YES |  |  |
| `group_name` | character varying(255) | YES |  |  |
| `plan_description` | text | YES |  |  |
| `plan_network_id` | character varying(100) | YES |  |  |
| `plan_network_description` | character varying(255) | YES |  |  |
| `eligibility_begin_date` | date | YES |  |  |
| `eligibility_end_date` | date | YES |  |  |
| `ind_deductible_oon_total` | numeric | YES |  |  |
| `ind_deductible_oon_met` | numeric | YES |  |  |
| `ind_deductible_oon_remaining` | numeric | YES |  |  |
| `fam_deductible_oon_total` | numeric | YES |  |  |
| `fam_deductible_oon_met` | numeric | YES |  |  |
| `fam_deductible_oon_remaining` | numeric | YES |  |  |
| `ind_oop_oon_max` | numeric | YES |  |  |
| `ind_oop_oon_met` | numeric | YES |  |  |
| `ind_oop_oon_remaining` | numeric | YES |  |  |
| `fam_oop_oon_max` | numeric | YES |  |  |
| `fam_oop_oon_met` | numeric | YES |  |  |
| `fam_oop_oon_remaining` | numeric | YES |  |  |
| `copay_oon_amount` | numeric | YES |  |  |
| `coinsurance_oon_percent` | integer | YES |  |  |
| `mh_copay_oon` | numeric | YES |  |  |
| `mh_coinsurance_oon_percent` | integer | YES |  |  |
| `sa_copay_oon` | numeric | YES |  |  |
| `sa_coinsurance_oon_percent` | integer | YES |  |  |
| `hospital_inpatient_copay` | numeric | YES |  |  |
| `hospital_inpatient_coinsurance` | integer | YES |  |  |
| `hospital_outpatient_copay` | numeric | YES |  |  |
| `hospital_outpatient_coinsurance` | integer | YES |  |  |
| `urgent_care_copay` | numeric | YES |  |  |
| `er_copay` | numeric | YES |  |  |
| `pharmacy_deductible` | numeric | YES |  |  |
| `pharmacy_deductible_remaining` | numeric | YES |  |  |
| `rx_generic_copay` | numeric | YES |  |  |
| `rx_brand_copay` | numeric | YES |  |  |
| `rx_specialty_copay` | numeric | YES |  |  |
| `rx_mail_order_copay` | numeric | YES |  |  |
| `pbm_name` | character varying(255) | YES |  |  |
| `pbm_phone` | character varying(50) | YES |  |  |
| `pbm_member_id` | character varying(100) | YES |  |  |
| `drug_formulary_number` | character varying(100) | YES |  |  |
| `mh_carveout_name` | character varying(255) | YES |  |  |
| `mh_carveout_phone` | character varying(50) | YES |  |  |
| `mh_carveout_member_id` | character varying(100) | YES |  |  |
| `sa_carveout_name` | character varying(255) | YES |  |  |
| `sa_carveout_phone` | character varying(50) | YES |  |  |
| `sa_carveout_member_id` | character varying(100) | YES |  |  |
| `lifetime_max` | numeric | YES |  |  |
| `lifetime_remaining` | numeric | YES |  |  |
| `annual_benefit_max` | numeric | YES |  |  |
| `annual_benefit_remaining` | numeric | YES |  |  |
| `mh_inpatient_days_oon_allowed` | integer | YES |  |  |
| `mh_inpatient_days_oon_remaining` | integer | YES |  |  |
| `mh_outpatient_visits_oon_allowed` | integer | YES |  |  |
| `mh_outpatient_visits_oon_remaining` | integer | YES |  |  |
| `sa_inpatient_days_oon_allowed` | integer | YES |  |  |
| `sa_inpatient_days_oon_remaining` | integer | YES |  |  |
| `sa_detox_days_oon_allowed` | integer | YES |  |  |
| `sa_detox_days_oon_remaining` | integer | YES |  |  |
| `residential_days_allowed` | integer | YES |  |  |
| `residential_days_used` | integer | YES |  |  |
| `residential_days_remaining` | integer | YES |  |  |
| `residential_copay` | numeric | YES |  |  |
| `residential_coinsurance` | integer | YES |  |  |
| `php_days_allowed` | integer | YES |  |  |
| `php_days_remaining` | integer | YES |  |  |
| `php_copay` | numeric | YES |  |  |
| `iop_days_allowed` | integer | YES |  |  |
| `iop_days_remaining` | integer | YES |  |  |
| `iop_copay` | numeric | YES |  |  |
| `medicare_part` | character varying(10) | YES |  |  |
| `medicare_mbi` | character varying(20) | YES |  |  |
| `medicaid_recipient_id` | character varying(50) | YES |  |  |
| `is_medicare` | boolean | YES | false |  |
| `is_medicaid` | boolean | YES | false |  |
| `is_managed_care` | boolean | YES | false |  |
| `cob_indicator` | character varying(50) | YES |  |  |
| `other_insurance_info` | jsonb | YES |  |  |
| `provider_npi_used` | character varying(10) | YES |  |  |
| `provider_name_used` | character varying(255) | YES |  |  |
| `provider_taxonomy_used` | character varying(20) | YES |  |  |
| `subscriber_phone` | character varying(30) | YES |  |  |
| `subscriber_email` | character varying(255) | YES |  |  |
| `assigned_to` | integer | YES |  | FK -> `users.id` |
| `priority` | character varying(20) | YES | 'normal'::character varying |  |
| `tags` | ARRAY | YES | '{}'::text[] |  |
| `internal_notes` | text | YES |  |  |
| `workflow_status` | character varying(30) | YES | 'new'::character varying |  |
| `due_date` | date | YES |  |  |
| `last_activity_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_insurance_policies`
**31 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `patient_id` | uuid | NO |  | FK -> `ben_patients.id` |
| `payer_id` | character varying(50) | YES |  | FK -> `ben_payers.id` |
| `payer_name` | character varying(255) | NO |  |  |
| `member_id` | character varying(100) | NO |  |  |
| `group_number` | character varying(100) | YES |  |  |
| `plan_name` | character varying(255) | YES |  |  |
| `plan_type` | character varying(50) | YES |  |  |
| `subscriber_relationship` | character varying(20) | YES | 'self'::character varying |  |
| `subscriber_first_name` | character varying(100) | YES |  |  |
| `subscriber_last_name` | character varying(100) | YES |  |  |
| `subscriber_dob` | date | YES |  |  |
| `policy_start_date` | date | YES |  |  |
| `policy_end_date` | date | YES |  |  |
| `is_primary` | boolean | YES | true |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_patients`
**31 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | uuid | NO | gen_random_uuid() | PK |
| `lead_id` | uuid | YES |  |  |
| `first_name` | character varying(100) | NO |  |  |
| `last_name` | character varying(100) | NO |  |  |
| `date_of_birth` | date | NO |  |  |
| `gender` | character varying(10) | YES |  |  |
| `ssn_last_four` | character varying(4) | YES |  |  |
| `phone` | character varying(20) | YES |  |  |
| `email` | character varying(255) | YES |  |  |
| `address_line1` | character varying(255) | YES |  |  |
| `address_line2` | character varying(255) | YES |  |  |
| `city` | character varying(100) | YES |  |  |
| `state` | character varying(2) | YES |  |  |
| `zip_code` | character varying(10) | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `created_by` | uuid | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ben_payers`
**3452 rows** | **488 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(50) | NO |  | PK |
| `name` | character varying(255) | NO |  |  |
| `alternate_names` | ARRAY | YES |  |  |
| `eligibility_supported` | boolean | YES | true |  |
| `claims_supported` | boolean | YES | false |  |
| `enrollment_required` | boolean | YES | false |  |
| `notes` | text | YES |  |  |
| `logo_url` | character varying(500) | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

---

## Mac Mini Fleet (iMessage)

### `mac_mini_commands`
**1 rows** | **64 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('mac_mini_commands_id_seq'::r... | PK |
| `device_id` | integer | NO |  | FK -> `mac_mini_devices.id` |
| `command_type` | character varying(50) | NO |  |  |
| `payload` | json | YES |  |  |
| `status` | character varying(20) | NO | 'pending'::character varying |  |
| `result` | json | YES |  |  |
| `error_message` | text | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `started_at` | timestamp with time zone | YES |  |  |
| `completed_at` | timestamp with time zone | YES |  |  |

### `mac_mini_devices`
**5 rows** | **248 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('mac_mini_devices_id_seq'::re... | PK |
| `device_name` | character varying(50) | NO |  |  |
| `hostname` | character varying(255) | NO |  |  |
| `phone_number` | character varying(50) | NO |  |  |
| `is_active` | boolean | NO |  |  |
| `is_healthy` | boolean | NO |  |  |
| `last_health_check` | timestamp with time zone | YES |  |  |
| `last_used_at` | timestamp with time zone | YES |  |  |
| `total_messages_sent` | integer | NO |  |  |
| `total_messages_failed` | integer | NO |  |  |
| `created_at` | timestamp with time zone | NO |  |  |
| `updated_at` | timestamp with time zone | NO |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `mac_mini_health_log`
**252294 rows** | **54 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('mac_mini_health_log_id_seq':... | PK |
| `device_id` | integer | NO |  | FK -> `mac_mini_devices.id` |
| `check_type` | character varying(50) | NO |  |  |
| `status` | character varying(20) | NO |  |  |
| `error_message` | text | YES |  |  |
| `response_time_ms` | integer | YES |  |  |
| `checked_at` | timestamp with time zone | NO |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `message_templates`
**6 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('message_templates_id_seq'::r... | PK |
| `name` | character varying(100) | NO |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `form_id` | character varying(100) | YES |  |  |
| `campaign_id` | character varying(100) | YES |  |  |
| `content` | text | NO |  |  |
| `media_url` | character varying(500) | YES |  |  |
| `is_active` | boolean | YES | true |  |
| `priority` | integer | YES | 0 |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `created_by` | integer | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |
| `template_type` | character varying(50) | YES |  |  |

---

## Power Dialer & Reps

### `ctm_transfer_correlations`
**0 rows** | **96 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ctm_transfer_correlations_id... | PK |
| `twilio_from_number` | character varying(20) | NO |  |  |
| `ctm_tracking_number` | character varying(20) | NO |  |  |
| `call_sid` | character varying(50) | NO |  |  |
| `rep_call_sid` | character varying(50) | YES |  |  |
| `lead_id` | integer | NO |  |  |
| `lead_phone` | character varying(20) | NO |  |  |
| `lead_name` | character varying(500) | YES |  |  |
| `lead_state` | character varying(10) | YES |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `form_responses` | jsonb | YES |  |  |
| `campaign_name` | character varying(500) | YES |  |  |
| `ad_name` | character varying(500) | YES |  |  |
| `form_name` | character varying(500) | YES |  |  |
| `rep_id` | integer | YES |  |  |
| `rep_name` | character varying(255) | YES |  |  |
| `status` | character varying(20) | NO |  |  |
| `claimed_at` | timestamp with time zone | YES |  |  |
| `completed_at` | timestamp with time zone | YES |  |  |
| `expired_at` | timestamp with time zone | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `dialer_call_attempts`
**10 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('dialer_call_attempts_id_seq'... | PK |
| `call_sid` | character varying(50) | NO |  |  |
| `lead_id` | integer | YES |  |  |
| `rep_id` | integer | NO |  |  |
| `session_id` | integer | YES |  |  |
| `from_number` | character varying(50) | NO |  |  |
| `to_number` | character varying(50) | NO |  |  |
| `ring_time` | integer | YES |  |  |
| `wait_time` | integer | YES |  |  |
| `talk_time` | integer | YES |  |  |
| `total_duration` | integer | YES |  |  |
| `status` | character varying(30) | NO |  |  |
| `outcome` | character varying(50) | YES |  |  |
| `started_at` | timestamp with time zone | NO | now() |  |
| `ringing_at` | timestamp with time zone | YES |  |  |
| `answered_at` | timestamp with time zone | YES |  |  |
| `transferred_at` | timestamp with time zone | YES |  |  |
| `ended_at` | timestamp with time zone | YES |  |  |
| `lead_name` | character varying(255) | YES |  |  |
| `lead_state` | character varying(10) | YES |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `attempt_number` | integer | YES |  |  |
| `total_attempts` | integer | YES |  |  |
| `transfer_to_number` | character varying(50) | YES |  |  |
| `transfer_success` | boolean | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `facility_rep_assignments`
**80 rows** | **128 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('facility_rep_assignments_id_... | PK |
| `facility_name` | character varying(255) | NO |  |  |
| `rep_id` | integer | NO |  |  |
| `rep_name` | character varying(255) | NO |  |  |
| `is_active` | boolean | NO | true |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `facility_reps`
**57 rows** | **144 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('facility_reps_id_seq'::regcl... | PK |
| `facility_id` | character varying(36) | NO |  | FK -> `facilities.id` |
| `rep_id` | integer | NO |  |  |
| `assigned_at` | timestamp without time zone | NO | now() |  |
| `assigned_by` | integer | YES |  |  |
| `is_active` | boolean | NO | true |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `rep_active_calls`
**0 rows** | **56 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('rep_active_calls_id_seq'::re... | PK |
| `rep_id` | integer | NO |  |  |
| `session_id` | integer | YES |  | FK -> `rep_dialer_sessions.id` |
| `call_sid` | character varying(50) | NO |  |  |
| `lead_id` | integer | YES |  |  |
| `from_number` | character varying(50) | YES |  |  |
| `to_number` | character varying(50) | YES |  |  |
| `status` | character varying(30) | NO |  |  |
| `started_at` | timestamp with time zone | NO | now() |  |
| `answered_at` | timestamp with time zone | YES |  |  |
| `transferred_at` | timestamp with time zone | YES |  |  |
| `ended_at` | timestamp with time zone | YES |  |  |
| `duration_seconds` | integer | YES |  |  |
| `lead_name` | character varying(255) | YES |  |  |
| `lead_state` | character varying(10) | YES |  |  |
| `facility_name` | character varying(255) | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `rep_daily_stats`
**7 rows** | **160 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('rep_daily_stats_id_seq'::reg... | PK |
| `rep_id` | integer | NO |  |  |
| `stat_date` | date | NO |  |  |
| `total_session_time_seconds` | integer | NO | 0 |  |
| `total_available_time_seconds` | integer | NO | 0 |  |
| `total_paused_time_seconds` | integer | NO | 0 |  |
| `login_count` | integer | NO | 0 |  |
| `logout_count` | integer | NO | 0 |  |
| `total_calls` | integer | NO | 0 |  |
| `calls_answered` | integer | NO | 0 |  |
| `calls_transferred` | integer | NO | 0 |  |
| `calls_completed` | integer | NO | 0 |  |
| `no_answers` | integer | NO | 0 |  |
| `busy_signals` | integer | NO | 0 |  |
| `voicemails` | integer | NO | 0 |  |
| `screening_detected` | integer | NO | 0 |  |
| `failed_calls` | integer | NO | 0 |  |
| `total_ring_time` | integer | NO | 0 |  |
| `total_wait_time` | integer | NO | 0 |  |
| `total_talk_time` | integer | NO | 0 |  |
| `avg_ring_time` | integer | YES |  |  |
| `avg_wait_time` | integer | YES |  |  |
| `avg_talk_time` | integer | YES |  |  |
| `answer_rate` | double precision | YES |  |  |
| `transfer_rate` | double precision | YES |  |  |
| `completion_rate` | double precision | YES |  |  |
| `unique_leads_called` | integer | NO | 0 |  |
| `leads_claimed` | integer | NO | 0 |  |
| `calls_by_facility` | jsonb | YES |  |  |
| `transfers_by_facility` | jsonb | YES |  |  |
| `calls_by_hour` | jsonb | YES |  |  |
| `first_call_at` | timestamp with time zone | YES |  |  |
| `last_call_at` | timestamp with time zone | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `updated_at` | timestamp with time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `rep_dialer_sessions`
**14 rows** | **104 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('rep_dialer_sessions_id_seq':... | PK |
| `rep_id` | integer | NO |  |  |
| `status` | character varying(20) | NO | 'stopped'::character varying |  |
| `is_available` | boolean | NO | false |  |
| `active_calls` | integer | NO | 0 |  |
| `completed_today` | integer | NO | 0 |  |
| `transferred_today` | integer | NO | 0 |  |
| `no_answers_today` | integer | NO | 0 |  |
| `started_at` | timestamp with time zone | YES |  |  |
| `paused_at` | timestamp with time zone | YES |  |  |
| `last_call_at` | timestamp with time zone | YES |  |  |
| `stats_reset_at` | timestamp with time zone | YES |  |  |
| `transfer_phone` | character varying(50) | YES |  |  |
| `rep_name` | character varying(255) | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `selected_age_group` | character varying(20) | YES | 'all'::character varying |  |
| `ctm_queue_number` | character varying(20) | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `rep_session_events`
**0 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('rep_session_events_id_seq'::... | PK |
| `session_id` | integer | NO |  | FK -> `rep_dialer_sessions.id` |
| `rep_id` | integer | NO |  |  |
| `event_type` | character varying(20) | NO |  |  |
| `previous_status` | character varying(20) | YES |  |  |
| `new_status` | character varying(20) | NO |  |  |
| `previous_availability` | boolean | YES |  |  |
| `new_availability` | boolean | NO |  |  |
| `event_timestamp` | timestamp with time zone | NO | now() |  |
| `triggered_by` | character varying(50) | YES |  |  |
| `reason` | character varying(255) | YES |  |  |
| `active_calls_at_event` | integer | YES |  |  |
| `completed_today_at_event` | integer | YES |  |  |
| `transferred_today_at_event` | integer | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## AI & ML

### `conversations`
**304 rows** | **320 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('conversations_id_seq'::regcl... | PK |
| `title` | character varying(500) | NO |  |  |
| `is_pinned` | boolean | YES | false |  |
| `is_archived` | boolean | YES | false |  |
| `tags` | jsonb | YES | '[]'::jsonb |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `copy_generation_log`
**0 rows** | **16 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('copy_generation_log_id_seq':... | PK |
| `account_id` | character varying(50) | YES |  |  |
| `image_prompt` | text | YES |  |  |
| `headline` | text | YES |  |  |
| `body` | text | YES |  |  |
| `cta_suggestion` | character varying(50) | YES |  |  |
| `emotional_hook` | character varying(50) | YES |  |  |
| `patterns_used` | jsonb | YES |  |  |
| `model_version` | character varying(50) | YES |  |  |
| `deployed_ad_id` | character varying(50) | YES |  |  |
| `deployed_creative_id` | character varying(50) | YES |  |  |
| `deployed_at` | timestamp without time zone | YES |  |  |
| `impressions` | integer | YES |  |  |
| `clicks` | integer | YES |  |  |
| `leads` | integer | YES |  |  |
| `spend` | double precision | YES |  |  |
| `cpl` | double precision | YES |  |  |
| `ctr` | double precision | YES |  |  |
| `performance_score` | double precision | YES |  |  |
| `feedback_status` | character varying(20) | YES | 'pending'::character varying |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |

### `copy_pattern_weights`
**0 rows** | **16 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('copy_pattern_weights_id_seq'... | PK |
| `account_id` | character varying(50) | YES |  |  |
| `pattern_type` | character varying(20) | YES |  |  |
| `urgency_weight` | double precision | YES | 1.0 |  |
| `hope_weight` | double precision | YES | 1.0 |  |
| `trust_weight` | double precision | YES | 1.0 |  |
| `emotion_weight` | double precision | YES | 1.0 |  |
| `action_weight` | double precision | YES | 1.0 |  |
| `question_weight` | double precision | YES | 1.0 |  |
| `keyword_weights` | jsonb | YES |  |  |
| `optimal_length_center` | integer | YES |  |  |
| `optimal_length_range` | integer | YES |  |  |
| `model_version` | character varying(50) | YES |  |  |
| `training_samples` | integer | YES | 0 |  |
| `last_trained` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |

### `llm_token_usage`
**1222 rows** | **784 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | bigint | NO | nextval('llm_token_usage_id_seq'::reg... | PK |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `conversation_id` | integer | YES |  | FK -> `conversations.id` |
| `message_id` | integer | YES |  | FK -> `messages.id` |
| `endpoint` | character varying(255) | NO |  |  |
| `model` | character varying(100) | NO |  |  |
| `call_type` | character varying(20) | NO |  |  |
| `input_tokens` | integer | NO |  |  |
| `output_tokens` | integer | NO |  |  |
| `total_tokens` | integer | NO |  |  |
| `input_cost_cents` | integer | NO |  |  |
| `output_cost_cents` | integer | NO |  |  |
| `total_cost_cents` | integer | NO |  |  |
| `input_price_per_mtok_cents` | integer | NO |  |  |
| `output_price_per_mtok_cents` | integer | NO |  |  |
| `request_type` | character varying(50) | YES |  |  |
| `extra_data` | jsonb | YES |  |  |
| `response_time_ms` | integer | YES |  |  |
| `error` | boolean | YES | false |  |
| `error_message` | text | YES |  |  |
| `created_at` | timestamp with time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `manual_actions`
**3 rows** | **64 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('manual_actions_id_seq'::regc... | PK |
| `campaign_id` | bigint | NO |  |  |
| `campaign_name` | character varying(255) | YES |  |  |
| `action_type` | character varying(100) | NO |  |  |
| `action_description` | text | NO |  |  |
| `action_details` | json | YES |  |  |
| `implementation_date` | timestamp without time zone | NO |  |  |
| `measurement_date` | timestamp without time zone | YES |  |  |
| `feedback_status` | character varying(50) | NO |  |  |
| `calls_before` | integer | YES |  |  |
| `calls_after` | integer | YES |  |  |
| `conversions_before` | integer | YES |  |  |
| `conversions_after` | integer | YES |  |  |
| `cost_before` | double precision | YES |  |  |
| `cost_after` | double precision | YES |  |  |
| `impact_score` | double precision | YES |  |  |
| `success` | boolean | YES |  |  |
| `outcome_notes` | text | YES |  |  |
| `created_by` | character varying(255) | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | NO | now() |  |
| `measurement_period` | integer | NO | 7 |  |

### `messages`
**1282 rows** | **3600 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('messages_id_seq'::regclass) | PK |
| `conversation_id` | integer | NO |  | FK -> `conversations.id` |
| `role` | character varying(20) | NO |  |  |
| `content` | text | NO |  |  |
| `data_summary` | jsonb | YES |  |  |
| `error` | boolean | YES | false |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `recommendations` | jsonb | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `ml_change_learnings`
**0 rows** | **88 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ml_change_learnings_id_seq':... | PK |
| `pattern` | character varying(255) | NO |  |  |
| `recommendation_type` | character varying(100) | YES |  |  |
| `resource_type` | character varying(100) | YES |  |  |
| `operation` | character varying(50) | YES |  |  |
| `success_count` | integer | YES | 0 |  |
| `avg_impact_score` | double precision | YES | 0.0 |  |
| `max_impact_score` | double precision | YES |  |  |
| `min_impact_score` | double precision | YES |  |  |
| `success_rate` | double precision | YES | 0.0 |  |
| `confidence` | integer | YES | 0 |  |
| `learning_data` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `updated_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `last_trained_at` | timestamp without time zone | YES |  |  |
| `learning_tier` | character varying(20) | NO | 'global'::character varying |  |
| `organization_id` | character varying(36) | NO | '__global__'::character varying |  |
| `industry` | character varying(50) | NO | '__all__'::character varying |  |

### `ml_image_features`
**796 rows** | **2216 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ml_image_features_id_seq'::r... | PK |
| `account_id` | character varying(50) | NO |  |  |
| `image_hash` | character varying(100) | NO |  |  |
| `dominant_colors` | jsonb | YES |  |  |
| `color_temperature` | character varying(20) | YES |  |  |
| `contrast_level` | character varying(20) | YES |  |  |
| `brightness` | character varying(20) | YES |  |  |
| `has_people` | boolean | YES | false |  |
| `people_count` | integer | YES | 0 |  |
| `has_faces` | boolean | YES | false |  |
| `face_count` | integer | YES | 0 |  |
| `emotions` | jsonb | YES |  |  |
| `demographics` | jsonb | YES |  |  |
| `has_text_overlay` | boolean | YES | false |  |
| `text_amount` | character varying(20) | YES |  |  |
| `text_readability` | character varying(20) | YES |  |  |
| `text_content` | text | YES |  |  |
| `main_subject` | character varying(100) | YES |  |  |
| `objects_detected` | jsonb | YES |  |  |
| `scene_type` | character varying(50) | YES |  |  |
| `image_style` | character varying(50) | YES |  |  |
| `image_quality` | character varying(20) | YES |  |  |
| `mood` | character varying(50) | YES |  |  |
| `visual_complexity` | character varying(20) | YES |  |  |
| `layout_type` | character varying(50) | YES |  |  |
| `focal_point` | character varying(50) | YES |  |  |
| `whitespace_amount` | character varying(20) | YES |  |  |
| `has_logo` | boolean | YES | false |  |
| `logo_position` | character varying(50) | YES |  |  |
| `brand_colors_present` | boolean | YES | false |  |
| `raw_analysis` | jsonb | YES |  |  |
| `analysis_model` | character varying(50) | YES |  |  |
| `analysis_confidence` | double precision | YES |  |  |
| `avg_cpl` | double precision | YES |  |  |
| `avg_ctr` | double precision | YES |  |  |
| `total_spend` | double precision | YES |  |  |
| `total_impressions` | integer | YES |  |  |
| `total_clicks` | integer | YES |  |  |
| `total_leads` | integer | YES |  |  |
| `ads_using_image` | integer | YES |  |  |
| `analyzed_at` | timestamp without time zone | YES | now() |  |
| `performance_updated_at` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |

### `ml_visual_patterns`
**0 rows** | **32 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('ml_visual_patterns_id_seq'::... | PK |
| `account_id` | character varying(50) | NO |  |  |
| `pattern_type` | character varying(50) | NO |  |  |
| `pattern_name` | character varying(100) | NO |  |  |
| `top_performer_percentage` | double precision | YES |  |  |
| `bottom_performer_percentage` | double precision | YES |  |  |
| `lift_percentage` | double precision | YES |  |  |
| `avg_cpl_with_pattern` | double precision | YES |  |  |
| `avg_cpl_without_pattern` | double precision | YES |  |  |
| `avg_ctr_with_pattern` | double precision | YES |  |  |
| `avg_ctr_without_pattern` | double precision | YES |  |  |
| `sample_size` | integer | YES |  |  |
| `confidence_score` | double precision | YES |  |  |
| `insight_text` | text | YES |  |  |
| `recommendation` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |

### `recommendation_feedback`
**1903 rows** | **2272 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('recommendation_feedback_id_s... | PK |
| `user_id` | integer | NO |  |  |
| `conversation_id` | integer | YES |  |  |
| `message_id` | integer | YES |  |  |
| `campaign_id` | bigint | NO |  |  |
| `campaign_name` | character varying(255) | YES |  |  |
| `recommendation_type` | character varying(50) | NO |  |  |
| `recommendation_text` | text | NO |  |  |
| `recommendation_data` | jsonb | YES |  |  |
| `feedback_status` | character varying(20) | NO | 'pending'::character varying |  |
| `implementation_date` | timestamp without time zone | YES |  |  |
| `implementation_notes` | text | YES |  |  |
| `measurement_date` | timestamp without time zone | YES |  |  |
| `calls_before` | integer | YES |  |  |
| `conversions_before` | double precision | YES |  |  |
| `cost_before` | double precision | YES |  |  |
| `ctr_before` | double precision | YES |  |  |
| `cpc_before` | double precision | YES |  |  |
| `calls_after` | integer | YES |  |  |
| `conversions_after` | double precision | YES |  |  |
| `cost_after` | double precision | YES |  |  |
| `ctr_after` | double precision | YES |  |  |
| `cpc_after` | double precision | YES |  |  |
| `impact_score` | double precision | YES |  |  |
| `success` | boolean | YES |  |  |
| `confidence_score` | double precision | YES |  |  |
| `user_rating` | integer | YES |  |  |
| `user_feedback` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `source_question` | text | YES |  |  |
| `user_decision` | text | YES |  |  |
| `decision_date` | timestamp without time zone | YES |  |  |
| `decision_outcome` | character varying(20) | YES |  |  |
| `cost_category` | character varying(50) | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... |  |

---

## Tasks

### `task_tags`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('task_tags_id_seq'::regclass) | PK |
| `task_id` | integer | NO |  | FK -> `tasks.id` |
| `tag_name` | character varying(100) | NO |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `tasks`
**7219 rows** | **14 MB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('tasks_id_seq'::regclass) | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `task_text` | text | NO |  |  |
| `description` | text | YES |  |  |
| `status` | character varying(20) | NO | 'inbox'::character varying |  |
| `bucket` | character varying(20) | NO | 'today'::character varying |  |
| `priority` | character varying(20) | YES |  |  |
| `due_date` | date | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `completed_at` | timestamp without time zone | YES |  |  |
| `source` | character varying(50) | NO | 'manual'::character varying |  |
| `source_id` | character varying(255) | YES |  |  |
| `source_context` | text | YES |  |  |
| `confidence_score` | double precision | YES |  |  |
| `assignee_id` | integer | YES |  | FK -> `users.id` |
| `is_recurring` | boolean | NO | false |  |
| `recurrence_rule` | character varying(100) | YES |  |  |
| `parent_task_id` | integer | YES |  | FK -> `tasks.id` |
| `is_deleted` | boolean | NO | false |  |
| `deleted_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Prospector

### `prospector_custom_column_values`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospector_custom_column_val... | PK |
| `column_id` | integer | NO |  | FK -> `prospector_custom_columns.id` |
| `prospect_id` | integer | NO |  | FK -> `prospects.id` |
| `value` | text | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `prospector_custom_columns`
**0 rows** | **32 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospector_custom_columns_id... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `name` | character varying(100) | NO |  |  |
| `column_order` | integer | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `prospector_folder_assignments`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospector_folder_assignment... | PK |
| `folder_id` | integer | NO |  | FK -> `prospector_folders.id` |
| `prospect_id` | integer | NO |  | FK -> `prospects.id` |
| `added_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `prospector_folders`
**0 rows** | **32 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospector_folders_id_seq'::... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `name` | character varying(100) | NO |  |  |
| `color` | character varying(20) | YES |  |  |
| `folder_order` | integer | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `prospector_searches`
**0 rows** | **88 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospector_searches_id_seq':... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `search_name` | character varying(255) | YES |  |  |
| `location` | character varying(500) | NO |  |  |
| `latitude` | double precision | YES |  |  |
| `longitude` | double precision | YES |  |  |
| `radius_meters` | integer | YES |  |  |
| `business_type` | character varying(255) | NO |  |  |
| `keyword` | character varying(255) | YES |  |  |
| `total_found` | integer | YES |  |  |
| `no_website_count` | integer | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `prospects`
**0 rows** | **80 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('prospects_id_seq'::regclass) | PK |
| `search_id` | integer | NO |  | FK -> `prospector_searches.id` |
| `place_id` | character varying(255) | NO |  |  |
| `name` | character varying(500) | NO |  |  |
| `formatted_address` | character varying(1000) | YES |  |  |
| `phone` | character varying(50) | YES |  |  |
| `website` | character varying(1000) | YES |  |  |
| `has_website` | boolean | YES |  |  |
| `latitude` | double precision | YES |  |  |
| `longitude` | double precision | YES |  |  |
| `business_status` | character varying(50) | YES |  |  |
| `rating` | double precision | YES |  |  |
| `user_ratings_total` | integer | YES |  |  |
| `types` | jsonb | YES |  |  |
| `lead_status` | character varying(50) | YES |  |  |
| `notes` | text | YES |  |  |
| `contacted_at` | timestamp without time zone | YES |  |  |
| `converted_at` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Website Builder

### `website_assets`
**0 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('website_assets_id_seq'::regc... | PK |
| `website_id` | integer | NO |  | FK -> `websites.id` |
| `filename` | character varying(255) | NO |  |  |
| `original_filename` | character varying(255) | YES |  |  |
| `file_path` | character varying(1000) | NO |  |  |
| `file_size` | integer | YES |  |  |
| `mime_type` | character varying(100) | YES |  |  |
| `source` | character varying(50) | NO |  |  |
| `original_url` | character varying(2000) | YES |  |  |
| `source_id` | character varying(255) | YES |  |  |
| `attribution` | character varying(500) | YES |  |  |
| `alt_text` | character varying(500) | YES |  |  |
| `width` | integer | YES |  |  |
| `height` | integer | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `website_deployments`
**0 rows** | **56 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('website_deployments_id_seq':... | PK |
| `website_id` | integer | NO |  | FK -> `websites.id` |
| `github_repo` | character varying(255) | YES |  |  |
| `github_url` | character varying(500) | YES |  |  |
| `commit_sha` | character varying(40) | YES |  |  |
| `vercel_project_id` | character varying(255) | YES |  |  |
| `vercel_deployment_id` | character varying(255) | YES |  |  |
| `preview_url` | character varying(500) | YES |  |  |
| `production_url` | character varying(500) | YES |  |  |
| `status` | character varying(50) | NO | 'pending'::character varying |  |
| `error_message` | text | YES |  |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `deployed_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `website_pages`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('website_pages_id_seq'::regcl... | PK |
| `website_id` | integer | NO |  | FK -> `websites.id` |
| `name` | character varying(255) | NO |  |  |
| `path` | character varying(255) | NO |  |  |
| `order` | integer | NO | 0 |  |
| `sections` | jsonb | NO | '[]'::jsonb |  |
| `seo_meta` | jsonb | YES | '{}'::jsonb |  |
| `show_in_nav` | boolean | NO | true |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `websites`
**0 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('websites_id_seq'::regclass) | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `name` | character varying(255) | NO |  |  |
| `description` | text | YES |  |  |
| `template_id` | character varying(50) | YES |  |  |
| `theme_config` | jsonb | YES | '{}'::jsonb |  |
| `domain` | character varying(255) | YES |  |  |
| `status` | character varying(50) | NO | 'draft'::character varying |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Chat & Messaging

### `chat_room_members`
**4 rows** | **88 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('chat_room_members_id_seq'::r... | PK |
| `room_id` | integer | NO |  | FK -> `chat_rooms.id` |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `role` | character varying(20) | YES |  |  |
| `joined_at` | timestamp without time zone | YES |  |  |
| `last_read_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `chat_room_messages`
**3 rows** | **112 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('chat_room_messages_id_seq'::... | PK |
| `room_id` | integer | NO |  | FK -> `chat_rooms.id` |
| `sender_id` | integer | YES |  | FK -> `users.id` |
| `content` | text | NO |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `edited_at` | timestamp without time zone | YES |  |  |
| `is_deleted` | boolean | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `chat_rooms`
**1 rows** | **96 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('chat_rooms_id_seq'::regclass) | PK |
| `name` | character varying(255) | NO |  |  |
| `description` | text | YES |  |  |
| `created_by_user_id` | integer | YES |  | FK -> `users.id` |
| `is_private` | boolean | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `conversation_shares`
**1 rows** | **136 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('conversation_shares_id_seq':... | PK |
| `conversation_id` | integer | NO |  | FK -> `conversations.id` |
| `shared_by_user_id` | integer | NO |  | FK -> `users.id` |
| `shared_with_user_id` | integer | NO |  | FK -> `users.id` |
| `permission_level` | character varying(20) | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `read_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `direct_messages`
**41 rows** | **160 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('direct_messages_id_seq'::reg... | PK |
| `sender_id` | integer | NO |  | FK -> `users.id` |
| `recipient_id` | integer | NO |  | FK -> `users.id` |
| `content` | text | NO |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `read_at` | timestamp without time zone | YES |  |  |
| `deleted_by_sender` | boolean | YES |  |  |
| `deleted_by_recipient` | boolean | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Microsoft Clarity

### `clarity_session_gclids`
**86 rows** | **200 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('clarity_session_gclids_id_se... | PK |
| `session_id` | integer | YES |  | FK -> `clarity_sessions.id` |
| `gclid` | character varying(200) | YES |  |  |
| `campaign_id` | character varying(50) | YES |  |  |
| `utm_source` | character varying(100) | YES |  |  |
| `utm_medium` | character varying(100) | YES |  |  |
| `utm_campaign` | character varying(200) | YES |  |  |
| `adgid` | character varying(50) | YES |  |  |
| `full_url` | character varying(1000) | YES |  |  |
| `url_type` | character varying(20) | YES |  |  |
| `sessions_count` | integer | YES |  |  |
| `visits_count` | integer | YES |  |  |
| `export_date` | timestamp without time zone | YES |  |  |

### `clarity_session_urls`
**2845 rows** | **888 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('clarity_session_urls_id_seq'... | PK |
| `session_id` | integer | YES |  | FK -> `clarity_sessions.id` |
| `url` | character varying(1000) | YES |  |  |
| `url_type` | character varying(20) | YES |  |  |
| `url_name` | character varying(500) | YES |  |  |
| `sessions_count` | integer | YES |  |  |
| `visits_count` | integer | YES |  |  |
| `has_gclid` | boolean | YES |  |  |
| `is_google_referrer` | boolean | YES |  |  |
| `export_date` | timestamp without time zone | YES |  |  |

### `clarity_sessions`
**219 rows** | **608 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('clarity_sessions_id_seq'::re... | PK |
| `project_id` | character varying(50) | YES |  |  |
| `export_date` | timestamp without time zone | YES |  |  |
| `dimension_1` | character varying(100) | YES |  |  |
| `dimension_2` | character varying(100) | YES |  |  |
| `dimension_3` | character varying(100) | YES |  |  |
| `total_session_count` | integer | YES |  |  |
| `total_bot_session_count` | integer | YES |  |  |
| `distinct_user_count` | integer | YES |  |  |
| `pages_per_session_percentage` | double precision | YES |  |  |
| `average_session_duration` | double precision | YES |  |  |
| `active_time` | double precision | YES |  |  |
| `average_scroll_depth` | double precision | YES |  |  |
| `dead_click_count` | integer | YES |  |  |
| `rage_click_count` | integer | YES |  |  |
| `quick_back_count` | integer | YES |  |  |
| `excessive_scroll_count` | integer | YES |  |  |
| `script_error_count` | integer | YES |  |  |
| `error_click_count` | integer | YES |  |  |
| `raw_api_response` | text | YES |  |  |

---

## Facilities

### `facilities`
**19 rows** | **88 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `name` | character varying(255) | NO |  |  |
| `transfer_number` | character varying(20) | YES |  |  |
| `npi` | character varying(10) | YES |  |  |
| `is_active` | boolean | NO | true |  |
| `created_at` | timestamp without time zone | NO | now() |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `created_by` | integer | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

### `facility_services`
**5 rows** | **72 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `user_id` | integer | YES |  | FK -> `users.id` |
| `service_code` | character varying(10) | NO |  |  |
| `service_name` | character varying(100) | NO |  |  |
| `service_category` | character varying(50) | NO |  |  |
| `daily_rate` | numeric | NO |  |  |
| `typical_stay_days` | integer | YES |  |  |
| `min_stay_days` | integer | YES |  |  |
| `max_stay_days` | integer | YES |  |  |
| `is_active` | boolean | YES | true |  |
| `requires_prior_auth` | boolean | YES | true |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Media & Content

### `generated_media`
**8 rows** | **96 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `media_type` | character varying(50) | NO |  |  |
| `filename` | character varying(255) | NO |  |  |
| `local_path` | text | YES |  |  |
| `external_url` | text | YES |  |  |
| `prompt` | text | YES |  |  |
| `original_prompt` | text | YES |  |  |
| `style_preset` | character varying(100) | YES |  |  |
| `mood_tone` | character varying(100) | YES |  |  |
| `video_length` | integer | YES |  |  |
| `file_size_bytes` | bigint | YES |  |  |
| `created_at` | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| `downloaded_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Notifications & Alerts

### `notifications`
**5023 rows** | **3440 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('notifications_id_seq'::regcl... | PK |
| `user_id` | integer | NO |  | FK -> `users.id` |
| `title` | character varying(255) | NO |  |  |
| `message` | text | NO |  |  |
| `notification_type` | character varying(50) | NO |  |  |
| `severity` | character varying(20) | YES | 'info'::character varying |  |
| `is_read` | boolean | YES | false |  |
| `related_campaign_id` | bigint | YES |  |  |
| `related_alert_id` | integer | YES |  | FK -> `campaign_alerts.id` |
| `extra_data` | jsonb | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `read_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying(36) | NO | '00000000-0000-4000-a000-000000000001... | FK -> `organizations.id` |

---

## Other

### `alembic_version`
**1 rows** | **56 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `version_num` | character varying(255) | NO |  | PK |

### `assessments`
**0 rows** | **48 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('assessments_id_seq'::regclass) | PK |
| `service_type` | character varying(100) | NO |  |  |
| `answers` | jsonb | NO |  |  |
| `contact_name` | character varying(255) | NO |  |  |
| `contact_email` | character varying(255) | NO |  |  |
| `contact_phone` | character varying(50) | YES |  |  |
| `contact_company` | character varying(255) | YES |  |  |
| `notes` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |

### `audience_performance`
**0 rows** | **88 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('audience_performance_id_seq'... | PK |
| `customer_id` | bigint | YES |  |  |
| `campaign_id` | bigint | YES |  |  |
| `campaign_name` | character varying | YES |  |  |
| `ad_group_id` | bigint | YES |  |  |
| `ad_group_name` | character varying | YES |  |  |
| `targeting_setting` | character varying | YES |  |  |
| `user_list_id` | bigint | YES |  |  |
| `user_list_name` | character varying | YES |  |  |
| `user_list_type` | character varying | YES |  |  |
| `user_interest_category` | character varying | YES |  |  |
| `user_list_membership_status` | character varying | YES |  |  |
| `user_list_membership_life_span` | character varying | YES |  |  |
| `user_list_match_rate_percentage` | character varying | YES |  |  |
| `user_list_description` | character varying | YES |  |  |
| `combined_audience` | character varying | YES |  |  |
| `age_range` | character varying | YES |  |  |
| `gender` | character varying | YES |  |  |
| `parental_status` | character varying | YES |  |  |
| `household_income` | character varying | YES |  |  |
| `clicks` | bigint | YES |  |  |
| `impressions` | bigint | YES |  |  |
| `cost_micros` | bigint | YES |  |  |
| `conversions` | double precision | YES |  |  |
| `conversions_value` | double precision | YES |  |  |
| `conversion_rate` | double precision | YES |  |  |
| `value_per_conversion` | double precision | YES |  |  |
| `all_conversions` | double precision | YES |  |  |
| `all_conversions_value` | double precision | YES |  |  |
| `all_conversions_from_interactions_rate` | double precision | YES |  |  |
| `view_through_conversions` | bigint | YES |  |  |
| `interactions` | bigint | YES |  |  |
| `interaction_rate` | double precision | YES |  |  |
| `engagements` | bigint | YES |  |  |
| `engagement_rate` | double precision | YES |  |  |
| `active_view_impressions` | bigint | YES |  |  |
| `active_view_measurability` | double precision | YES |  |  |
| `active_view_viewability` | double precision | YES |  |  |
| `top_impression_percentage` | double precision | YES |  |  |
| `absolute_top_impression_percentage` | double precision | YES |  |  |
| `click_through_rate` | double precision | YES |  |  |
| `average_cpc` | double precision | YES |  |  |
| `average_cpe` | double precision | YES |  |  |
| `average_cpm` | double precision | YES |  |  |
| `average_cost` | double precision | YES |  |  |
| `cost_per_conversion` | double precision | YES |  |  |
| `date` | timestamp without time zone | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |
| `updated_at` | timestamp without time zone | YES |  |  |
| `organization_id` | character varying | YES |  |  |

### `contacts`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | integer | NO | nextval('contacts_id_seq'::regclass) | PK |
| `name` | character varying(255) | NO |  |  |
| `email` | character varying(255) | NO |  |  |
| `phone` | character varying(50) | YES |  |  |
| `message` | text | YES |  |  |
| `created_at` | timestamp without time zone | YES |  |  |

### `data_sync_jobs`
**0 rows** | **40 kB**

| Column | Type | Nullable | Default | Key |
|--------|------|----------|---------|-----|
| `id` | character varying(36) | NO |  | PK |
| `organization_id` | character varying(36) | NO |  | FK -> `organizations.id` |
| `platform` | character varying(20) | NO |  |  |
| `job_type` | character varying(50) | NO |  |  |
| `account_id` | character varying(100) | YES |  |  |
| `status` | character varying(50) | NO | 'pending'::character varying |  |
| `started_at` | timestamp without time zone | YES |  |  |
| `completed_at` | timestamp without time zone | YES |  |  |
| `total_items` | integer | YES |  |  |
| `processed_items` | integer | YES | 0 |  |
| `failed_items` | integer | YES | 0 |  |
| `progress_details` | jsonb | YES |  |  |
| `date_start` | date | YES |  |  |
| `date_end` | date | YES |  |  |
| `error_message` | text | YES |  |  |
| `error_details` | jsonb | YES |  |  |
| `retry_count` | integer | YES | 0 |  |
| `max_retries` | integer | YES | 3 |  |
| `celery_task_id` | character varying(255) | YES |  |  |
| `worker_codebase` | character varying(50) | YES |  |  |
| `created_at` | timestamp without time zone | YES | now() |  |
| `updated_at` | timestamp without time zone | YES | now() |  |

---
