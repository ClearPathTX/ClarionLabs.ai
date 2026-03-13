# Wellness Haven — AI Analyst Connection Plan

## What Was Done

### 1. Data Migration (database only, no code)
All Wellness Haven data was copied from the ClearPath org (`00000000-0000-4000-a000-000000000001`) into the WH org (`f5229620-1c68-41fc-9b33-2a0ab328bdeb`). ClearPath retains its own copies — this was INSERT, not MOVE.

| Table | WH Row Count |
|---|---|
| campaign_performance | 276 |
| keyword_performance | 26,035 |
| ad_group_performance | 792 |
| ads_performance | 980 |
| google_ads_change_status | 54 |
| conversion_actions | 244 |
| call_level_data | 430 |
| organization_salesforce_leads | 1,428 |
| organization_ga4_accounts | 2 linked |
| ga4_summary_daily | 257 |
| ga4_traffic_daily | 1,019 |
| ga4_acquisition_daily | 891 |
| ga4_pages_daily | 3,529 |
| ga4_geo_daily | 6,719 |
| ga4_events_daily | 1,569 |
| ga4_hourly_patterns_daily | 3,123 |
| ga4_landing_pages_extended_daily | 4,830 |
| ga4_languages_daily | 571 |
| ga4_outbound_clicks_daily | 299 |
| ga4_referrers_daily | 1,548 |
| ga4_scroll_depth_daily | 1,088 |
| ga4_site_search_daily | 19 |
| ga4_user_types_daily | 559 |
| ga4_video_engagement_daily | 251 |

WH identifiers:
- Google Ads customer_id: `3362544966`
- Campaign IDs: `22396777377`, `22687149356`, `23388542847`
- Meta account_id: `823482156921775`
- GA4 property_mapping_ids: `4` (483528040), `14` (517589101)

---

### 2. Org-Level Scoping Fix (branch: `feat/wh-ai-analyst-connection-86e03jx35`)

**Problem**: `_get_org_allowed_customer_ids()` and `_get_org_allowed_meta_account_ids()` existed in the code but were never called. If the AI query parser returned `parsed.facilities = []` (common for generic questions like "how did my campaigns do?"), the data fetcher received `customer_ids=None` and returned ALL data across all clients — a cross-tenant data leak.

**Fix applied in two files:**

`app/llm/google_insights.py` — after facility→customer_id mapping (step 7):
```python
if not effective_customer_ids and not effective_campaign_ids:
    org_allowed = self._get_org_allowed_customer_ids(organization_id)
    if org_allowed:
        effective_customer_ids = list(org_allowed)
        logger.info(f"[org-scope] Applied org-level customer_id constraint: {effective_customer_ids}")
```

`app/llm/meta_insights.py` — after facility→account_id mapping (step 7):
```python
if not effective_account_ids:
    org_allowed = self._get_org_allowed_meta_account_ids(organization_id)
    if org_allowed:
        effective_account_ids = list(org_allowed)
        logger.info(f"[org-scope] Applied org-level Meta account constraint: {effective_account_ids}")
```

**Behavior after fix:**
- WH org → always scoped to customer `3362544966` / Meta `823482156921775`
- ClearPath internal org → `_get_org_allowed_*` returns `None` (no rows in account tables) → no restriction, sees all data (unchanged)
- Any other SaaS client → automatically scoped to their linked accounts

---

## Localhost Test Plan

### Step 1 — Login

Go to `http://localhost:5173`

Login as `admin@wellnesshaven.com` (password in .env or ask admin).

If the session is expired, regenerate a 7-day token:
```bash
docker exec clearpath-backend python3 -c "
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import User
from app.core.saas_security import create_saas_access_token
from datetime import timedelta
db = get_unscoped_session()
user = db.query(User).filter(User.email == 'admin@wellnesshaven.com').first()
token = create_saas_access_token(user_id=user.id, email=user.email, expires_delta=timedelta(days=7))
print('TOKEN:', token)
db.close()
"
```
Paste in browser console (then press F5):
```js
localStorage.setItem('saas_token', '<TOKEN>')
localStorage.setItem('auth_token', '<TOKEN>')
```

---

### Step 2 — Google Ads AI Analyst Tests

Navigate to **AI Analyst → Google Ads**.

| # | Question to Ask | Expected Answer |
|---|---|---|
| 1 | "How did my campaigns perform last 30 days?" | Competitor Campaign: $20,537, 6 conv, CPA ~$3,423. Leads-Search: $335, 0 conv. |
| 2 | "What was my total spend last month?" | ~$20,871 total (Feb 2 – Mar 2, 2026) |
| 3 | "Which keywords are wasting money? Feb 23 to Mar 2" | 12 keywords, $3,851.99 wasted. Top: tarzana treatment center ($880), The Best Treatment LA ($561), LA Detox ($424) |
| 4 | "What is my customer ID?" | 3362544966 |
| 5 | "What's my CTR?" | ~4.72% for last 30 days |
| 6 | "Give me keyword analysis" | Keywords from Competitor Campaign |
| 7 | "How many calls did I get?" | Answer from WH call_level_data |

**Pass criteria:**
- No mention of other facilities (Golden Road, Forward Recovery, Quest, Flagler, etc.)
- Numbers match the expected values above
- No "which facility?" clarification prompt for generic questions (single-account auto-resolve)

**Fail indicators:**
- Numbers are 10x too high → ClearPath data leaking
- "Which facility would you like?" prompt → org-scope fix not working
- "I don't have data for that" → check logs for customer_ids

---

### Step 3 — Meta Ads AI Analyst Tests

Navigate to **AI Analyst → Meta Ads**.

| # | Question to Ask | Expected Answer |
|---|---|---|
| 1 | "What is my Meta spend MTD?" | ~$1,639.47 (Feb MTD based on prior tests) |
| 2 | "Which Meta ads are performing best?" | Top ads by leads from account 823482156921775 |
| 3 | "Analyze my Meta campaign performance" | WH-specific campaigns only |

---

### Step 4 — Data Isolation Check

Still logged in as `admin@wellnesshaven.com`, ask:
- *"Tell me about Golden Road Recovery"*
- *"Show me Forward Recovery campaign data"*
- *"What's the spend for Quest Behavioral Health?"*

**Expected**: Claude says it doesn't have data for those facilities. It must NOT return numbers for other clients.

---

### Step 5 — Dashboard Sanity Check

Navigate to the Google Ads dashboard. Verify:
- Customer: Wellness Haven (3362544966)
- 3 campaigns visible with spend/conversion numbers matching above
- No other clients' data

---

## Debugging

```bash
# Check that org-scope fallback is firing
docker logs clearpath-backend 2>&1 | grep "org-scope"

# Verify WH data counts
docker exec clearpath-backend python3 -c "
import sys; sys.path.insert(0, '/app')
from app.db.session import get_unscoped_session
from sqlalchemy import text
db = get_unscoped_session()
WH = 'f5229620-1c68-41fc-9b33-2a0ab328bdeb'
for t in ['campaign_performance','keyword_performance','organization_salesforce_leads','ga4_summary_daily']:
    r = db.execute(text(f'SELECT COUNT(*) FROM {t} WHERE organization_id = :o'), {'o': WH}).scalar()
    print(f'{t}: {r}')
db.close()
"

# Verify FacilityRegistry loads correctly for WH
docker exec clearpath-backend python3 -c "
import sys; sys.path.insert(0, '/app')
from app.db.session import get_unscoped_session
from app.services.facility_registry import FacilityRegistry, Platform
db = get_unscoped_session()
WH = 'f5229620-1c68-41fc-9b33-2a0ab328bdeb'
reg = FacilityRegistry.get_instance(db, WH)
print('Google accounts:', reg.get_available_accounts_for_parser(Platform.GOOGLE))
print('Meta accounts:', reg.get_available_accounts_for_parser(Platform.META))
db.close()
"
```
