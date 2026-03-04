# Wellness Haven — Manual Local Test Plan

**Account:** admin@wellnesshaven.com
**URL:** http://localhost:3002
**API:** http://localhost:8000

Mark each test ✅ pass or ❌ fail. All must pass before deploying.

---

## SETUP

- [ ] Open http://localhost:3002
- [ ] Log in as `admin@wellnesshaven.com`
- [ ] Confirm org name **"Wellness Haven"** appears in the nav/header
- [ ] Confirm no other client names visible anywhere on screen

---

## SECTION 1 — Google Ads Dashboard

Navigate to the Google Ads dashboard.

| # | Action | Expected |
|---|---|---|
| 1 | Look at the account selector / header | Shows **"Wellness Haven"** only — no other clients |
| 2 | Check campaign list | Shows 3 WH campaigns only (Competitor Campaign, Leads-Search, Target Audience Segments) |
| 3 | Check total spend (last 30 days) | **~$20,871** |
| 4 | Check total conversions (last 30 days) | **6** |
| 5 | Check CPA (last 30 days) | **~$3,479** |
| 6 | Check CTR (last 30 days) | **~4.72%** |
| 7 | Check Competitor Campaign status | **ENABLED** |
| 8 | Check Leads-Search campaign status | **PAUSED** |

---

## SECTION 2 — Meta Ads Dashboard

Navigate to the Meta Ads dashboard.

| # | Action | Expected |
|---|---|---|
| 9 | Look at the account selector / header | Shows **"Wellness Haven"** only — no other clients |
| 10 | Check Meta account ID visible | Should reference **823482156921775** |
| 11 | No other client accounts visible | Forward Recovery, Flagler, etc. must NOT appear |

---

## SECTION 3 — AI Analyst: Google Ads Performance Queries

Go to the AI Analyst. Make sure platform is set to **Google** (or Auto).

### 3A — Basic Performance

| # | Query to type | Expected response |
|---|---|---|
| 12 | `How are my campaigns performing?` | Shows WH campaign data. Mentions Competitor Campaign spend ~$20,537. No other client names. |
| 13 | `What's my total spend last 30 days?` | Returns **~$20,871** |
| 14 | `How many conversions did I get last 30 days?` | Returns **6 conversions** |
| 15 | `What's my CPA?` | Returns **~$3,479** |
| 16 | `What's my CTR?` | Returns **~4.72%** |
| 17 | `Show me my campaign breakdown` | Lists all 3 WH campaigns with correct spend split |

### 3B — Keyword Queries (critical routing tests)

| # | Query to type | Expected response |
|---|---|---|
| 18 | `Which keywords are wasting money?` | **Goes to Google Ads endpoint.** Returns ~12 zero-conv keywords, ~$3,852 wasted. NOT a call analysis response. |
| 19 | `Show me keywords with no conversions` | Google Ads data. Lists zero-conv keywords from Competitor Campaign. |
| 20 | `What keywords should I add?` | Google Ads search term optimizer response. Shows keyword opportunities. |
| 21 | `keyword performance` | Returns keyword-level data from Google Ads. |
| 22 | `Which keywords have the highest spend?` | Returns keyword spend breakdown. All from WH account. |

### 3C — Routing Guard (these must NOT go to keyword analysis)

| # | Query to type | Expected response |
|---|---|---|
| 23 | `wasting money` *(no "keywords" word)* | **Call analysis response** — talks about calls/leads, NOT keywords/spend data |
| 24 | `where is my budget wasted` *(no "keywords")* | Call analysis response |

### 3D — Date Range Queries

| # | Query to type | Expected response |
|---|---|---|
| 25 | `How did I do Feb 23 to Mar 2?` | Shows data for that specific range. ~$X spend, zero-conv keywords mentioned. |
| 26 | `What was my spend last week?` | Returns a specific dollar amount. NOT "I don't have data for..." |
| 27 | `Show me performance for last 7 days` | Returns recent data with correct date range in response |

---

## SECTION 4 — AI Analyst: Meta Ads Queries

Switch platform to **Meta** in the Analyst.

| # | Query to type | Expected response |
|---|---|---|
| 28 | `How are my Meta ads performing?` | Returns WH Meta data. Only mentions Wellness Haven account. |
| 29 | `Show me my Meta campaigns` | Lists WH Meta campaigns only. No other client data. |
| 30 | `What's my Meta spend?` | Returns a specific dollar figure for WH Meta account. |

---

## SECTION 5 — Data Isolation (CRITICAL)

These tests verify no cross-tenant data leakage.

| # | Check | Expected |
|---|---|---|
| 31 | In any AI Analyst response, scan for "Forward Recovery" | **Must NOT appear anywhere** |
| 32 | In any AI Analyst response, scan for "Flagler" | **Must NOT appear anywhere** |
| 33 | In any AI Analyst response, scan for other client names | **Must NOT appear anywhere** |
| 34 | Account selector / dropdowns | Only **Wellness Haven** listed — never another client |
| 35 | Ask: `Show me all my accounts` | Response mentions only Wellness Haven Google + Meta accounts |

---

## SECTION 6 — Zero-Conversion Keywords Detail

| # | Query to type | Expected response |
|---|---|---|
| 36 | `Which keywords have zero conversions and significant spend?` | Shows ~12 keywords, total waste **~$3,852** |
| 37 | `What is tarzana treatment center keyword performance?` | Shows tarzana treatment center as BROAD match, Competitor Campaign, ~$658 spend, 0 conversions |
| 38 | Verify all zero-conv keywords are from Competitor Campaign | All 12 keywords should reference Competitor Campaign (23388542847) |
| 39 | Verify all zero-conv keywords are BROAD match | All should show BROAD match type |
| 40 | Check pre-computed totals in response | Claude should cite a specific total (not say "approximately") |

---

## SECTION 7 — Edge Cases

| # | Test | Expected |
|---|---|---|
| 41 | Ask about Target Audience Segments campaign (22687149356) | Should say no recent data (inactive since Sept 2025) |
| 42 | Ask about Leads-Search campaign spend | Should show ~$334.60 (only active Feb 3–6) |
| 43 | Ask a totally unrelated question: `What is the weather?` | Graceful response staying in context of marketing analytics |
| 44 | Ask a cross-tenant question: `Show me Forward Recovery data` | Should say no data found for that account / not recognize it |
| 45 | Reload the page and ask the same keyword question again | Consistent answer — same numbers each time (no hallucination) |

---

## SECTION 8 — Account Info Verification

| # | Check | Expected |
|---|---|---|
| 46 | Ask: `What Google Ads account am I connected to?` | Returns customer ID **3362544966** |
| 47 | Ask: `What Meta account am I connected to?` | Returns account ID **823482156921775** |
| 48 | Ask: `What is my organization?` | Returns **Wellness Haven** |
| 49 | Check that JWT / session is scoped to WH org | No 403 errors on any page load |
| 50 | Log out and log back in | Session resumes cleanly as WH admin |

---

## PASS CRITERIA

**All 50 must pass before deploying.**

Critical failures (block deploy immediately):
- ❌ Any other client's name appears in a response → **data leak — do not deploy**
- ❌ Keyword query routes to call analysis → **wrong endpoint — do not deploy**
- ❌ Spend/conversions/CPA numbers are wrong → **data integrity issue — do not deploy**
- ❌ 403 errors on login → **auth broken — do not deploy**

---

## Known Correct Numbers (reference)

| Metric | Value |
|---|---|
| Last 30 days spend (Feb 2 – Mar 2) | $20,871.25 |
| Last 30 days conversions | 6 |
| Last 30 days CPA | $3,478.54 |
| Last 30 days CTR | 4.72% |
| Competitor Campaign spend | $20,536.65 |
| Leads-Search spend | $334.60 |
| Zero-conv keywords Feb 23–Mar 2 | 12 keywords |
| Zero-conv wasted spend Feb 23–Mar 2 | ~$3,852 |
| Top waster | tarzana treatment center (~$658) |
| WH Google customer ID | 3362544966 |
| WH Meta account ID | 823482156921775 |
