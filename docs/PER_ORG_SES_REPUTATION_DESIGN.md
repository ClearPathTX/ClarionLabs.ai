# Per-Org SES Reputation Design

> **Status:** design note, no code.
> **Scope:** R3 from the email-system risk triage (2026-05-20).
> **Question this answers:** how do we keep one tenant's email abuse from
> degrading deliverability for everyone else?

## The problem

Today ClarionLabs.ai uses **one AWS SES account** for all outbound mail
across all tenants. SES reputation (bounce rate, complaint rate, sending
quota, sandbox/production status) is shared. Three failure modes:

1. **Noisy neighbor.** One tenant aggressively imports a stale CSV and
   gets a 30% hard-bounce rate. SES throttles or sandboxes the whole
   sending identity. *Everyone* stops getting password resets.
2. **Reputation poisoning.** One tenant's marketing emails trip a spam
   filter at a major ISP (Gmail, Outlook). The IP/domain reputation drops.
   All tenants now land in spam.
3. **Quota contention.** SES has a per-second send rate (default 14/s
   in us-east-2) and a daily quota. A tenant running a bulk blast can
   starve transactional sends from other tenants of capacity.

The new `OutboundEmailLog` + rate-limit + suppression work makes the
*detection* and *recovery* faster, but doesn't remove the shared blast
radius.

## Options considered

### Option 1 — Per-org dedicated SES identity (chosen direction)

Each tenant goes through a one-time onboarding step:
1. Tenant supplies a sending domain (e.g. `mail.tenant-x.com`).
2. We create an SES verified domain identity in our account.
3. Tenant adds DKIM CNAME records + a `Return-Path` MX record to their DNS.
4. SES auto-verifies; our worker flips
   `organization_email_settings.verification_status` to `verified`.
5. From that point, `EmailService.send_email(..., organization_id=org_id)`
   uses the tenant's `From` (already wired — see R4 groundwork).

**Pros**
- Reputation is per-domain. A bounce-storm on `mail.tenant-x.com` doesn't
  affect `mail.tenant-y.com`'s deliverability.
- Tenants see their own domain in the From line (whitelabel UX).
- Implementation cost is moderate: an admin UI, a verification worker,
  DKIM DNS docs. The `OrganizationEmailSettings` table from R4 is
  already there.

**Cons**
- Tenants must do DNS work. Not all tenants will. Need a graceful
  fallback for "still using the platform domain."
- One SES account still has a global daily quota — we'd need to request
  increases as we add tenants.
- Bounce/complaint feedback loops are still per-account, so we'd need
  to *route* incoming SNS events to the right tenant by parsing the
  recipient's `From` header.

### Option 2 — Per-org AWS sub-account with SES + STS cross-account role

Spin a fresh AWS account per tenant; SES lives in there; we assume a role
to send.

**Pros**
- Maximum isolation. Bounce/complaint events, sending quota, billing,
  identity verification — all per-tenant.
- Easier to off-board a tenant (just delete the sub-account).

**Cons**
- Operationally complex. Org-level AWS account vending is a
  multi-week project (Control Tower or equivalent).
- More expensive per-tenant overhead.
- Overkill until we have >100 tenants or a regulated-PHI customer
  that demands it.

### Option 3 — Per-tenant dedicated SES IP

Buy dedicated SES IPs ($24.95/mo each) and assign per-tenant.

**Pros**
- IP reputation per tenant. Easier than domain-level for very high
  volume tenants.

**Cons**
- Each IP needs warming (gradual ramp). Bad for new tenants.
- Cost: ~$25/mo per tenant minimum. Doesn't scale to dozens.
- Doesn't solve the SES account-level quota or SNS topic routing.

## Recommendation

**Option 1 (per-org domain identity)** is the pragmatic next step. It
captures most of the isolation benefit, the data layer is already in
place, and it doesn't require AWS account vending.

## Sequenced rollout

| Step | What | Effort | Blocker |
|---|---|---|---|
| 1 | Already done: `OrganizationEmailSettings` table + `get_org_sender` lookup with verified-only gate (R4 groundwork) | — | — |
| 2 | Admin UI: per-org form to enter desired sending domain | 1–2 days | UX |
| 3 | Worker: call SES `VerifyDomainIdentity` + `VerifyDomainDkim`; surface required DNS records to admin UI | 1 day | — |
| 4 | Worker: poll SES `GetIdentityVerificationAttributes` hourly; flip `verification_status` to `verified` when SES confirms | 0.5 day | — |
| 5 | Tenant-facing docs explaining DKIM + Return-Path DNS requirements | 0.5 day | — |
| 6 | SNS bounce-handler: route incoming events to the right org by matching `recipient_email` to the org whose `from_email` domain matches the bounced address's `Return-Path` | 1 day | step 4 |
| 7 | Per-org bounce-rate alarm: CloudWatch metric filtered by org, fires when bounce rate >5% over 24h | 1 day | step 6 |
| 8 | Soft-suspend an org's sending when its bounce rate exceeds a threshold; flag in admin UI | 1 day | step 7 |

**Total**: ~6 dev-days plus DNS coordination per onboarded tenant.

## Out of scope here (separate workstreams)

- Per-tenant TLS certificates for return-path domains.
- Tenant data-residency requirements (would push toward Option 2).
- BAA / HIPAA-specific isolation guarantees (some customers will require
  dedicated SES account regardless of bounce metrics).

## Why none of this is being built today

- We don't yet have a second tenant operating at the volume needed to
  poison reputation for everyone.
- The data layer (`OrganizationEmailSettings`) is in place, so we can
  ship steps 2–8 incrementally without retro-fitting.
- The current R0–R12 fixes (suppression, rate limit, audit log, retry)
  *detect* and *contain* most of the failure modes without the full
  isolation buildout.
