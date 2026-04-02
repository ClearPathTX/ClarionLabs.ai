# SynthReport: Remove `power_dialer_leads` Dependency

**Status:** Planned
**Branch:** `fix/synth-report-power-dialer-leads`
**Affected File:** `app/routes/synth_report_api.py`
**Related Tables:** `organization_salesforce_leads`, `power_dialer_leads`, `meta_ads_insights_daily`

---

## Problem

The SynthReport currently depends on `power_dialer_leads` for Meta campaign-level lead attribution in the `/synth-report/campaigns` endpoint. This is architecturally wrong:

- `power_dialer_leads` is an **auto-dialer state machine** — it owns dialer status, rep assignment, call attempts, Messenger integration, and per-facility VOB checkboxes. It is not an analytics source.
- Querying it from SynthReport creates a hidden coupling: any schema change to the dialer table risks breaking the report.
- It causes a **known data quality bug**: Meta campaigns always show `viable_vobs=0` and `pitched=0` because `power_dialer_leads` does not track those funnel stages. The real data exists in `organization_salesforce_leads.stage_status` but is never used for Meta at the campaign level.

### Current SynthReport Table Usage

| Endpoint | Tables Used | Should Use |
|---|---|---|
| `GET /synth-report/kpis` | `campaign_performance`, `meta_ads_insights_daily`, `organization_salesforce_leads` | No change needed ✅ |
| `GET /synth-report/campaigns` | `campaign_performance`, `meta_ads_insights_daily`, `meta_ads_campaigns`, `organization_salesforce_leads`, `crm_enhancement`, **`power_dialer_leads`** | Remove `power_dialer_leads` ❌ |
| `GET /synth-report/weekly` | `campaign_performance`, `meta_ads_insights_daily`, `organization_salesforce_leads` | No change needed ✅ |
| `GET /synth-report/leads` | `organization_salesforce_leads`, `crm_enhancement` | No change needed ✅ |

---

## Root Cause

`organization_salesforce_leads` has `fbclid` for Meta attribution but **no `meta_campaign_id` column**. That gap forced a join to `power_dialer_leads` which does have `campaign_id` (Meta campaign ID) per lead.

---

## Solution

Add `meta_campaign_id` and `meta_campaign_name` directly to `organization_salesforce_leads`. Backfill from `power_dialer_leads` using the existing `salesforce_lead_id` link. Rewrite the Meta campaign aggregation in `/synth-report/campaigns` to use `organization_salesforce_leads` exclusively.

---

## Implementation Plan

### Phase 1 — Migration: Add Columns to `organization_salesforce_leads`

Create `alembic/versions/070_add_meta_campaign_to_org_salesforce_leads.py`:

```python
def upgrade():
    op.add_column('organization_salesforce_leads',
        sa.Column('meta_campaign_id', sa.String(50), nullable=True))
    op.add_column('organization_salesforce_leads',
        sa.Column('meta_campaign_name', sa.String(500), nullable=True))
    op.create_index(
        'ix_org_sf_leads_meta_campaign_id',
        'organization_salesforce_leads',
        ['meta_campaign_id'])

def downgrade():
    op.drop_index('ix_org_sf_leads_meta_campaign_id', 'organization_salesforce_leads')
    op.drop_column('organization_salesforce_leads', 'meta_campaign_name')
    op.drop_column('organization_salesforce_leads', 'meta_campaign_id')
```

---

### Phase 2 — Backfill Existing Data

Run as a one-off ECS task or via `docker exec`.

`power_dialer_leads.salesforce_lead_id` already links to `organization_salesforce_leads.salesforce_id` (populated by the existing Salesforce backfill scripts).

```sql
UPDATE organization_salesforce_leads osl
SET
    meta_campaign_id   = pdl.campaign_id,
    meta_campaign_name = pdl.campaign_name
FROM power_dialer_leads pdl
WHERE osl.organization_id = pdl.organization_id
  AND osl.salesforce_id   = pdl.salesforce_lead_id
  AND pdl.campaign_id IS NOT NULL
  AND osl.meta_campaign_id IS NULL;
```

**Verify backfill coverage before proceeding:**

```sql
-- Count Meta leads in org_salesforce_leads WITH campaign attribution after backfill
SELECT
    COUNT(*) FILTER (WHERE meta_campaign_id IS NOT NULL) AS with_campaign,
    COUNT(*) FILTER (WHERE meta_campaign_id IS NULL)     AS without_campaign,
    COUNT(*)                                              AS total
FROM organization_salesforce_leads
WHERE fbclid IS NOT NULL
   OR lead_source ILIKE '%meta%'
   OR lead_source ILIKE '%facebook%';
```

Leads without a match are organic or pre-date the `salesforce_lead_id` backfill. They will appear under a "Meta — Unknown Campaign" row in the breakdown table (same behavior as today for unmatched leads).

---

### Phase 3 — Forward-Fill (Keep New Leads Current)

When new Meta leads land in `organization_salesforce_leads` (via CPTS Salesforce sync), they won't automatically have `meta_campaign_id`. Two options, in order of preference:

**Option A (preferred long-term):** Ask CPTS Backend to populate `meta_campaign_id` and `meta_campaign_name` during the Salesforce lead sync, sourcing from the Meta lead payload already available at sync time.

**Option B (short-term, this repo):** Add a lightweight Celery task that runs nightly and joins `power_dialer_leads` → `organization_salesforce_leads` to fill any newly linked rows:

```python
# app/workers/org_data_backfill_tasks.py  (add alongside existing backfill tasks)
@celery_app.task
def backfill_meta_campaign_on_sf_leads():
    """Nightly: copy meta_campaign_id from power_dialer_leads to org_salesforce_leads."""
    ...
```

Ship Option B first. Deprecate it when CPTS is updated (Option A).

---

### Phase 4 — Rewrite `/synth-report/campaigns` (Meta Section)

**File:** `app/routes/synth_report_api.py`

**Before (current):**
```python
# Queries power_dialer_leads, groups by campaign_id
# Returns viable_vobs=0, pitched=0 (hardcoded — not available in power_dialer_leads)
meta_leads_by_campaign = (
    db.query(
        PowerDialerLead.campaign_id,
        func.count(PowerDialerLead.id).label("leads"),
        func.count(case(...vob_verified...)).label("vobs"),
        func.count(case(...admitted...)).label("admissions"),
    )
    .filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.created_at.between(start, end),
    )
    .group_by(PowerDialerLead.campaign_id)
    .all()
)
```

**After:**
```python
# Queries organization_salesforce_leads, groups by meta_campaign_id
# Returns real viable_vobs and pitched from stage_status — bug fixed as side effect
meta_leads_by_campaign = (
    db.query(
        OrganizationSalesforceLead.meta_campaign_id,
        OrganizationSalesforceLead.meta_campaign_name,
        func.count(OrganizationSalesforceLead.id).label("leads"),
        func.count(case(_m_vob_expr(), else_=None)).label("vobs"),
        func.count(case(_m_viable_vob_expr(), else_=None)).label("viable_vobs"),
        func.count(case(_m_pitched_expr(), else_=None)).label("pitched"),
        func.count(case(_m_admit_expr(), else_=None)).label("admissions"),
    )
    .filter(
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.is_deleted == False,
        OrganizationSalesforceLead.created_date.between(start, end + timedelta(days=1)),
        _is_meta_lead(),
    )
    .group_by(
        OrganizationSalesforceLead.meta_campaign_id,
        OrganizationSalesforceLead.meta_campaign_name,
    )
    .all()
)
```

The funnel case expressions (`_m_vob_expr`, `_m_viable_vob_expr`, `_m_pitched_expr`, `_m_admit_expr`) already exist in the file from the KPIs endpoint — reuse them.

Also remove the `PowerDialerLead` import from `synth_report_api.py`.

---

### Phase 5 — Update SQLAlchemy Model

Add the two new columns to `OrganizationSalesforceLead` in `app/models/sqlalchemy_models.py`:

```python
meta_campaign_id   = Column(String(50),  nullable=True, index=True)
meta_campaign_name = Column(String(500), nullable=True)
```

---

### Phase 6 — Test & Deploy

1. Run migration on staging: `alembic upgrade head`
2. Run backfill SQL on staging
3. Verify campaign breakdown numbers match pre-change baseline for WH (2026-02-23 → 2026-03-02)
4. Run the 50-test suite: `pytest tests/`
5. Deploy to production via `./scripts/deploy-ecs.sh --env production --service backend`
6. Run backfill SQL on production
7. Monitor `/synth-report/campaigns` for one full day

---

## What This Fixes

| Issue | Before | After |
|---|---|---|
| Meta `viable_vobs` | Always `0` (hardcoded) | Real values from `stage_status` |
| Meta `pitched` | Always `0` (hardcoded) | Real values from `stage_status` |
| SynthReport ↔ dialer coupling | ❌ Coupled | ✅ Decoupled |
| Tables queried in `/synth-report/campaigns` | 6 | 5 |
| Adding a new SaaS org | Requires `power_dialer_leads` data to exist | Works from Salesforce sync alone |

---

## What Does NOT Change

- `power_dialer_leads` table itself — untouched, still used by auto-dialer, Messenger, BEN, rep assignment, and all other features
- `crm_enhancement` — still used in SynthReport for Google campaign attribution (intentional)
- `/synth-report/kpis`, `/synth-report/weekly`, `/synth-report/leads` endpoints — no changes
- All other routes that read `power_dialer_leads` — untouched

---

## Files Changed

| File | Change |
|---|---|
| `alembic/versions/070_add_meta_campaign_to_org_salesforce_leads.py` | New migration |
| `app/models/sqlalchemy_models.py` | Add 2 columns to `OrganizationSalesforceLead` |
| `app/routes/synth_report_api.py` | Rewrite Meta campaign section, remove `PowerDialerLead` import |
| `app/workers/org_data_backfill_tasks.py` | Add nightly forward-fill Celery task (Option B) |

---

*Created: 2026-03-23*
