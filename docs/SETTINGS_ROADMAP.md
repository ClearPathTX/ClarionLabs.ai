# User Settings Roadmap

Living reference for the multi-phase improvement plan to ClarionLabs.ai user settings (`Settings.tsx` + `SaaSUnifiedSettings.tsx`). Each phase is a standalone PR. Update this doc when a phase ships or when scope shifts.

## Why this exists

Audit (April 2026) found that both settings pages expose only a fraction of capability that already exists in the backend, and have several obvious UX gaps relative to peer SaaS products. The roadmap groups the work into four phases ordered by cost and risk: surface existing capability first, then add a real preferences store, then layer in notification controls and account polish.

**Out of scope across all phases (deliberate):** MFA / 2FA / session management / personal API keys (Security bucket — separate initiative); SMS notifications (needs Twilio budget + opt-in compliance); merging the two settings pages.

## Gap inventory

| # | Gap | Backend ready? | Phase |
|---|-----|----------------|-------|
| 1 | No dark-mode toggle in Settings | `ThemeContext` + `ThemeToggle` already wired | 1 |
| 2 | Preferences (date range, auto-refresh, export format) are localStorage-only — don't sync across devices | No `/preferences` endpoint | 2 |
| 3 | No timezone picker | `User.timezone` column exists | 1 |
| 4 | No language/locale | No i18n infra | 2 (stub only) |
| 5 | No density / font-size / reduced-motion controls | None | 2 |
| 6 | Digest is a boolean — no off/daily/weekly choice | `weekly_digest_enabled` only | 3 |
| 7 | No quiet hours | None | 3 |
| 8 | No per-category mute | `Notification.notification_type` + `severity` exist but no filter | 3 |
| 9 | No standalone Notifications Center — only 30s-polled bell dropdown | Routes exist | 3 |
| 10 | No Slack / webhook delivery | None | 3 |
| 11 | No data-export button | `gdpr_service.export_user_data()` exists | 1 |
| 12 | No profile avatar | None (S3 helpers reusable) | 4 |
| 13 | "Resend verification" endpoint exists but no button | `POST /auth/resend-verification-email` | 1 |
| 14 | Account deletion backend works but no persistent banner | `/auth/delete-account` + `/auth/cancel-deletion` + 30-day grace | 1 |
| 15 | SSO connected identities not visible | `User.sso_provider` etc exist | 4 |

## Phase 1 — Surface what's already built (no DB changes)

Wire existing backend capability into both settings pages.

| Item | What | Where |
|---|---|---|
| Dark-mode toggle | Reuse `ThemeToggle` + `useTheme` in a new **Appearance** subsection inside Preferences tab on both pages | Frontend only |
| Data export | New `GET /auth/export-data` calling existing `gdpr_service.export_user_data` returning `StreamingResponse`; **Export my data** button in Account tab | `auth_api.py`, both settings pages |
| Resend verification banner | Inline banner in Account tab when `email_verified=false`, calls existing rate-limited endpoint | Both settings pages |
| Pending-deletion banner | Persistent header-level banner when `deletion_status='pending'`, calls existing cancel endpoint | App shell |
| Timezone picker | Extract `TIMEZONES` constant to `src/constants/`; extend `PATCH /auth/me` to accept `timezone`; `<select>` in Account tab | `auth_api.py`, `src/constants/timezones.ts`, both pages |

**Risk:** very low — no schema changes, no new dependencies, no cross-codebase impact.

## Phase 2 — Add a real preferences store

One backend addition unlocks several UX wins by replacing client-only localStorage state with a sync-across-devices store.

**New table** `UserPreferences` (follows `UserEmailPreference` pattern in `app/models/sqlalchemy_models.py`):

```
UserPreferences
  user_id (FK, unique)
  locale                       str   default "en-US"
  theme                        str   default "system"   ('light'|'dark'|'system')
  density                      str   default "comfortable"  ('comfortable'|'compact')
  reduced_motion               bool  default false
  default_date_range           str   default "30"
  auto_refresh                 bool  default false
  export_format                str   default "csv"
  digest_frequency             str   default "weekly"   ('off'|'daily'|'weekly')   # consumed in Phase 3
  quiet_hours                  JSONB nullable           # {start, end, timezone}     # consumed in Phase 3
  muted_notification_types     JSONB default []                                       # consumed in Phase 3
  updated_at
```

**New routes** (`app/routes/user_preferences_api.py`):
- `GET /preferences` — returns prefs (creates row with defaults if missing)
- `PATCH /preferences` — partial update

**Frontend:**
- New hook `src/hooks/usePreferences.ts` (React Query)
- Migrate `ThemeContext` to read from backend when authed, fall back to localStorage pre-auth
- Replace localStorage calls in `SaaSUnifiedSettings.tsx` Preferences tab
- New controls: density toggle, reduced-motion toggle, locale picker (English-only stub)
- Migration is idempotent per CLAUDE.md (`if table_name not in existing_tables`); check `ls alembic/versions/` first

**Risk:** medium — Alembic migration on shared DB; coordinate with CPTS migration cadence per CLAUDE.md (CPTS can overwrite `alembic_version`).

## Phase 3 — Notifications: frequency, quiet hours, center, webhooks

Builds on Phase 2's `UserPreferences` columns plus optional new tables.

**3.1 Notifications Center page**
- New `/notifications` route, paginated list, filter by severity/type/read, bulk actions
- Reuses existing `notificationApi` already called from `NotificationBell.tsx`
- Add "See all" link at bottom of bell dropdown

**3.2 Digest frequency + quiet hours enforcement**
- Update Celery insight-digest task (`app/workers/celery_app.py` beat schedule) to read `UserPreferences.digest_frequency` per user
- `NotificationBell.tsx` and Notifications Center suppress in-app toasts during quiet-hours window (client-side check; server stores preference)

**3.3 Slack / webhook delivery (optional sub-phase)**
- New `OrganizationNotificationWebhook` model: `organization_id`, `destination` (`slack`), `webhook_url` (encrypted), `event_filter` (JSONB), `is_active`
- New admin-only panel under Organization tab in `SaaSUnifiedSettings.tsx`
- New `app/services/delivery_service.py` fans out to email + in-app + subscribed webhooks
- SMS deferred (separate Twilio opt-in compliance work)

**Risk:** medium-high if 3.3 included — new encrypted-secret storage; otherwise medium.

## Phase 4 — Account polish (avatars, SSO unlink, deletion UX)

**4.1 Avatar upload**
- Add `avatar_url` column on `User`
- New `POST /auth/me/avatar` accepting multipart, store in S3 — reuse IAM-task-role pattern from `s3_meta_media.py` per CLAUDE.md (no explicit AWS keys)
- UI in Account tab: file input + preview

**4.2 Connected identities**
- Read-only panel in Account tab when `user.sso_provider` is set: provider name, `sso_linked_at`, **Unlink** button
- New `DELETE /auth/me/sso` clears the three SSO columns
- Guardrail: refuse unlink if user has no password set — force a password reset first

**4.3 Account deletion UX polish**
- Wrap `/auth/delete-account` in a destructive confirmation dialog with typed confirmation ("delete my account") + prominent 30-day grace messaging
- Re-uses Phase 1 banner

**Risk:** medium — file uploads and S3 IAM scope require care; SSO unlink needs a re-auth guard.

## Convergence note (both pages)

Both settings pages share Account, Preferences, and User Groups tabs. Build new sections as self-contained components under `src/components/settings/` and import them into both pages. Don't merge the two pages in this roadmap — internal `Settings.tsx` is being trimmed independently (see commit `b13937c` removing Facility tab) and may consolidate later.

## Verification per phase

Each phase should ship with:
- Unit/integration tests under `tests/test_<feature>.py` mocking `SessionLocal`, `EmailService`, S3 client per `tests/conftest.py` patterns
- Manual frontend QA per CLAUDE.md (run dev server, exercise feature in browser — type checks alone are not enough)
- Migration safety: run on staging via `docker exec clearpath-backend python -m alembic upgrade head`; confirm idempotency by re-running
- Cross-codebase check: no impact on CPTS Backend / Meta Ads Pipeline (additive-only changes to shared DB)

## Status

| Phase | Status | Branch / PR |
|---|---|---|
| 1 — Surface existing | In progress | `feature/settings-phase1-surface-existing` |
| 2 — Preferences store | Not started | — |
| 3 — Notifications | Not started | — |
| 4 — Account polish | Not started | — |
