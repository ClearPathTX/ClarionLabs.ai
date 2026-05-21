# Multi-Facility Onboarding Checklist (CS)

Use this checklist during the kickoff call with a new multi-facility
customer. Each item maps to a setup step in
[MULTI_FACILITY_ADMIN_GUIDE.md](MULTI_FACILITY_ADMIN_GUIDE.md).

## Pre-kickoff (asynchronous)

- [ ] Confirm the customer is on a tier that supports multi-facility
  (Business / Operator / Enterprise — or Pro with a facility-cap override
  in place).
- [ ] Send the customer the admin guide ([link](MULTI_FACILITY_ADMIN_GUIDE.md))
  and ask them to fill out the discovery questions below before the call.

## Discovery questions (customer fills in)

1. **How many facilities do you operate?** ____
2. **List each facility's full name and the canonical short name you
   prefer in dashboards** (used as the slug, e.g. "Laguna Recovery" →
   `laguna-recovery`). ____
3. **Which is the default facility** (the one calls / leads with no
   facility hint should route to)? ____
4. **Ad accounts:**
   - For each Google Ads account, which facility does it belong to?
   - For each Meta ad account, which facility does it belong to?
   - Are any accounts SHARED between two facilities (i.e. one account
     runs campaigns for both)? If so, list the campaigns and target
     facility per campaign.
5. **CTM tracking numbers:**
   - Are tracking numbers facility-specific (each number routes to one
     facility), or shared (one number with the IVR routing internally)?
   - If facility-specific: provide the mapping (number → facility).
6. **Salesforce lead sources:**
   - Provide the list of distinct `lead_source` values you use in SF and
     the target facility for each.
   - Any lead sources that need a secondary discriminator (e.g.
     "Google - Brand" routing to two facilities based on `utm_campaign`)?

## During the call

- [ ] Walk through Settings → Facilities together. Create every facility
      on screen.
- [ ] Set the default facility per question 3.
- [ ] Assign ad accounts on screen using question 4. For shared
      accounts, add campaign-level overrides.
- [ ] Assign CTM tracking numbers (question 5).
- [ ] Add lead-source overrides (question 6). For sources without a
      secondary discriminator, just `source_value → facility`; with a
      discriminator, set `filter_field` + `filter_value`.
- [ ] Invite the customer's per-facility users (Settings → Team).
      Confirm each user's role at each facility.
- [ ] Walk through the Benchmark dashboard at `/saas/benchmark` so the
      customer sees their cross-facility comparison view live.

## Post-call (CS follow-up)

- [ ] Open the Billing page and confirm the displayed facility count
      matches the customer's expectation.
- [ ] If the customer expected to be on a custom contract (Enterprise
      grandfather), confirm `facility_cap_override` is set via the
      platform-admin endpoint. The Billing page shows
      "Custom contract" in the Facilities usage tile when an override is
      active.
- [ ] Run the audit script (`scripts/audit_internal_facility_mapping.py
      --report`) targeting THIS customer's org — pass `--org-id=<id>`
      when that flag is added (currently hardcoded to internal). For
      now, manually inspect their CTM / lead-source coverage in the DB.
- [ ] Schedule the 2-week pilot check-in. Add a calendar event for
      14 days out.

## Pilot checkpoints (CS, weekly)

Week 1:
- [ ] Customer logged in at least once and saw their data.
- [ ] No P0 bugs reported (e.g. data attributed to the wrong facility,
      missing dashboards, failed Salesforce sync).
- [ ] Customer has at least one named user per facility.

Week 2:
- [ ] Customer used the Benchmark dashboard at least once.
- [ ] Per-facility goals have been set for at least the primary metric
      (CPL or admit rate).
- [ ] No P0 bugs in the second week.
- [ ] Confirm next-tier upgrade is unblocked (if customer added enough
      facilities to cross the bundle).
