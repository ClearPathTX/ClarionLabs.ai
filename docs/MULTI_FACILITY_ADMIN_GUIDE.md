# Multi-Facility Admin Guide

This guide is for admins onboarding a multi-facility organization onto
Clarion. If you run a single location, you can skip this doc — Clarion
defaults to a single-facility setup and nothing here changes how the
product behaves for you.

The audience is sales, customer success, and operations. Engineering
references are confined to the Operator's Reference appendix at the
bottom.

---

## 1. Concepts

**Organization** — the top-level tenant. Every Clarion account is an
organization. Users, ad-account connections, leads, and billing all
belong to an organization.

**Facility** — a location inside an organization. Single-location
operators have exactly one facility (auto-created on signup). Multi-
location operators (parent groups like Quadrant or Flyland) carve their
organization into multiple facilities, one per treatment center.

**Why both layers?** A parent operator typically owns shared services
(billing, salesforce mapping, integrations) at the org level, but wants
per-location reporting, per-location user provisioning, and per-location
ad-account assignment at the facility level.

**Org-admin vs. facility-admin** — there are two role tiers:

- **Org admin** (Owner, Admin) — full cross-facility access. Can see
  every facility's data, manage org-level settings (billing, BAA, SSO),
  and switch between facilities at will.
- **Per-facility role** (Viewer, Editor, Admin) — scoped to one
  facility. A facility admin can manage that facility's users and ad
  accounts but cannot see other facilities or org-level settings.

A user can hold different roles at different facilities (e.g. Editor at
Laguna, Viewer at Solana Beach). Org admins do not need per-facility
role assignments — they have implicit admin on every facility.

---

## 2. Setup Workflow

All facility administration lives at **Settings → Facilities**.

### 2.1 Create facilities

1. Settings → Facilities → **+ New facility**
2. Enter a name (e.g. "Laguna Recovery"). A URL-safe slug is auto-
   generated; you can edit it before save.
3. Mark the first facility as **default**. The default facility is what
   single-facility-style code paths fall back to when no facility is
   selected (e.g. webhook-ingested leads with no facility hint).
4. Repeat for every additional location.

> **Tip:** the order you create facilities in doesn't matter, but
> picking a default early makes the rest of setup smoother.

### 2.2 Invite users per facility

1. Settings → Facilities → click the facility → **Assignments** tab
2. Click **Add member**, pick the user, pick their role (Viewer / Editor
   / Admin).
3. Repeat for every user that should see this facility.

Org-level admins do NOT need per-facility assignments — they have
implicit admin on every facility.

### 2.3 Switch facilities

The facility switcher lives in the top nav (top right of every page).
A multi-facility user sees a dropdown with every facility they have
access to, plus the "All facilities" option if they're an org admin.
Single-facility users see no switcher.

---

## 3. Account Assignment

Once facilities exist, the next step is mapping ad accounts and tracking
numbers to specific facilities so reports are accurate.

### 3.1 Google / Meta ad accounts

1. Settings → Facilities → click the facility → **Accounts** tab
2. **Google** and **Meta** tabs each show the org's connected ad
   accounts.
3. Drag an account to the facility it belongs to, or use the **Assign**
   menu.

After assignment, every campaign / spend / lead from that account is
attributed to its facility in dashboards, the analyst, and benchmark
views.

### 3.2 Shared ad accounts (advanced)

When one ad account serves two facilities — partitioned by campaign —
use **campaign-level overrides**:

1. Assign the account to its primary facility (e.g. Laguna).
2. Settings → Facilities → **Campaign overrides** tab
3. **+ New override** → pick the campaign, pick the target facility
   (e.g. Solana Beach).
4. From now on, that specific campaign is attributed to Solana Beach,
   while everything else in the account stays with Laguna.

Override changes take effect on the next data sync (usually within an
hour). No backfill needed — Clarion derives facility ownership at read
time.

### 3.3 CTM tracking numbers

Each tracking number can be assigned to a facility:

1. Settings → Facilities → **Tracking numbers** tab
2. Drag the number to the facility, or use the **Assign** menu.

Numbers that aren't assigned to any facility appear in every facility's
view (i.e. "all-facilities" mode). If a customer reports a call routing
to the wrong dashboard, check the assignment here first.

### 3.4 Salesforce lead sources

When a single SF `lead_source` value should route to one facility, add
a row to **Lead-source overrides**:

1. Settings → Facilities → **Lead-source overrides** tab
2. **+ New override** → enter the SF source string (e.g. "Google -
   Brand") → pick the target facility.

When two facilities share a source value (one source string serving
both locations partitioned by a secondary field like `utm_campaign`),
add the optional **Filter field** + **Filter value** to disambiguate.

---

## 4. Pricing & Limits

Per-facility pricing landed in Epic 12 Phase 6. Each tier includes a
free facility allotment; facilities above the allotment are billed
monthly at a flat per-facility rate.

| Tier | Free facilities | Per extra facility / mo |
|---|---|---|
| Pro | 1 | $250 |
| Business | 3 | $250 |
| Operator | 10 | $250 |
| Enterprise | Unlimited | Custom contract |

**What happens at the cap.** Creating a facility above the tier
allotment returns an "upgrade required" modal. Customers can either
upgrade tier (more headroom + bundled features) or pay the per-extra-
facility overage on their current tier.

**Billing page.** Settings → Billing shows three usage tiles (VOB
checks, Analyst tokens, Facilities) plus an itemized monthly cost
breakdown when extra-facility charges apply:

```
$3,500 (Business) + 2 extra facilities ($500) = $4,000/mo
```

**Sales override.** Enterprise grandfather deals use the
`facility_cap_override` field. Sales sets a per-org cap (or unlimited)
through the platform-admin endpoint, and the org's overage charges are
waived. The override is audit-logged with the operator and reason.

---

## 5. Analytics & Benchmarking

Multi-facility organizations get cross-facility analytics out of the
box.

### 5.1 Benchmark dashboard

`Analytics → Benchmark` (or `/saas/benchmark`)

A sortable table of every facility's KPIs side by side:
- Spend
- Leads
- Cost per Lead (CPL)
- Admit rate
- Conversion rate

Each metric is ranked across facilities and flagged with a percentile.
An **Alerts** panel surfaces facilities that are 2+ standard deviations
from the org's mean — a fast way to spot a facility going off the rails.

### 5.2 Per-facility goals

Settings → Facilities → click the facility → **Goals** section. Set a
target value for any metric (CPL, admit rate, etc.). Goals show up as
reference lines on the dashboard and feed the AI analyst's "are we on
target?" answers.

Goals are versioned — updating a target closes the previous goal row
and creates a new one, so historical reporting against past targets
still works.

### 5.3 Analyst "compare_facilities" tool

When you ask Clarion a multi-facility question ("Which facility had the
highest CPL last week?"), it uses the `compare_facilities` tool to
fetch ranked data for the time window you mention. The tool requires
admin role and at least two facilities — single-facility orgs and non-
admin users get a graceful refusal.

### 5.4 Daily variance alerts

A nightly Celery task scans for facilities whose weekly metrics are
unusual relative to the org's other facilities (peer-z |z| > 2). When
it finds something, it emits a Pulse notification to the org's admins
and any user assigned to the affected facility.

The alerts share the same notification surface as anomaly detection,
so they appear in Pulse, briefs, and the dashboard alert tray.

---

## 6. Troubleshooting

**"A lead arrived without a facility — what happens?"**
The lead is assigned to the org's **default facility** automatically.
This is usually fine for webhook-ingested or imported leads. To re-
assign, open the lead and use the Facility picker.

**"My CTM call isn't showing up in the right facility's dashboard."**
Check Settings → Facilities → Tracking numbers. The number should be
assigned to the facility you expect. If the number is correctly
assigned but calls still appear elsewhere, ask CS to run the audit
script (see appendix).

**"My user can't see facility data."**
- Org admin? They should see everything — check Settings → Team that
  their role is Owner or Admin.
- Per-facility user? Check Settings → Facilities → the facility →
  Assignments. They need a row here.

**"The Billing page shows my facility count is wrong."**
The count includes active (non-archived) facilities only. If you
recently archived a facility but the count still includes it, refresh
the page — the count is computed at request time.

**"We hit the facility cap — what's the upgrade path?"**
The 402 modal links directly to the Pricing page with the recommended
next tier highlighted. Alternatively, paying the per-facility overage
on the current tier ($250/mo per extra facility) is a no-paperwork
option. For Enterprise grandfathering, contact sales.

---

## Operator's Reference (engineering)

For internal use by CS / engineering during pilot rollout. Not customer-
facing.

**Audit script** — when the internal org's facility mapping needs a
sanity check (or any new multi-facility customer's does), run:

```bash
# Report only — no DB writes
python scripts/audit_internal_facility_mapping.py --report

# Apply proposals from the report after operator review
python scripts/audit_internal_facility_mapping.py --apply \\
    --report-file=/tmp/audit-internal-facility-<ts>.json
```

Output JSON lists CTM tracking numbers + lead-source rows that lack
`facility_id`, with fuzzy-matched proposals based on
`FACILITY_REGISTRY_DATA`.

**Backend gate points** for tier enforcement:

| Endpoint | Behavior |
|---|---|
| `POST /saas/facilities/` | 402 if at cap; detail body carries `tier`, `cap`, `current`, `upgrade_path`, `per_extra_facility_cents` |
| `GET /saas/billing/subscription` | Returns `facility_usage`, `tier_extra_monthly_cents`, `facility_cap`, `facility_cap_override_active` |
| `POST /admin/orgs/{org_id}/facility-cap-override` | Platform-admin only; audit-logged. `{"cap": int | null, "reason": str}` |

**Telemetry** — when a 402 fires from `POST /saas/facilities/`, the
response detail carries `error: "facility_cap_exceeded"`. The frontend
upgrade modal reads it directly; downstream we'll wire a Posthog event
(deferred to Phase 8).

**Source of truth files** for the catalog:

- [app/core/tiers.py](../app/core/tiers.py) — `facilities_included`,
  `per_extra_facility_cents` per tier
- [app/services/facility_tier_service.py](../app/services/facility_tier_service.py) —
  `get_facility_cap`, `get_facility_pricing_snapshot`,
  `check_can_add_facility`
