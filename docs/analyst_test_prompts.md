# AI Analyst — QA Test Plan

**Tester:** ___________________________
**Date:** ___________________________
**Environment:** Production / Staging (circle one)
**Account Used:** ___________________________

---

## Testing Instructions

This document is a structured QA test plan for the ClarionLabs AI Analyst. Follow these steps for each section:

### How to Test

1. **Enter the Input Prompt** exactly as written into the AI Analyst chat.
2. **Record the Output Response** — paste or summarize the analyst's actual reply in the "Output Response" field.
3. **Compare against Expected Response** — each prompt includes what the analyst should do and what data exists in the database. Use this to judge accuracy.
4. **Mark Accurate?** — write **Yes** or **No**.
5. **If No, fill out the Inaccuracy Notes** — describe what went wrong (wrong data, missing data, hallucinated numbers, used the wrong tool, failed to use a tool, etc.).

### After Each Section

Once you have completed **all prompts in a section**, create **one ClickUp ticket** in the **AI Analyst** project that covers every finding and issue from that section. For example:

- If you found 3 issues in the Google Ads section, create **one ticket** titled something like: *"Google Ads — AI Analyst QA Issues (3 findings)"* and list all 3 issues in the ticket description.
- If every prompt in a section passed, create a ticket confirming that: *"Google Ads — All QA prompts passed"*.
- Tag tickets with the section name (e.g., `google-ads`, `meta-ads`, `cross-platform`).

**Ticket format:**
```
Title: [Section Name] — AI Analyst QA Issues ([X] findings)
Project: AI Analyst
Description:
  - Environment: [prod/staging]
  - Date tested: [date]
  - Prompt(s) that failed: [list prompt numbers]
  - For each failure:
      - Prompt: [what you typed]
      - Expected: [what should have happened]
      - Actual: [what actually happened]
      - Possible root cause: [your notes]
```

---

## 1. Google Ads — Data Queries

> **What to verify:** The analyst should fetch real data using its Google Ads tools. Responses should contain actual numbers that match what's in the database — not invented or approximate values.

### 1.1 Basic Performance

**Prompt:** "How did our Google Ads do last week?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call Google Ads tool with last 7 days date range. Should return metrics like spend, impressions, clicks, conversions, CPL. Numbers must match `google_ads_campaign_performance` data for the date range. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How much did we spend on Google Ads in the last 30 days?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return total spend aggregated across all campaigns for the last 30 days. Number should match the sum of `cost` from `google_ads_campaign_performance` for the date range. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What was our cost per lead on Google Ads last month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should calculate CPL (total spend / total conversions) for the previous calendar month. Should use Google Ads tool with the correct month date range. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 1.2 Keywords & Search Terms

**Prompt:** "What are our top performing Google Ads keywords?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call the keywords tool. Should return a ranked list of keywords by conversions or conversion rate. Data must match `google_ads_keyword_performance`. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which Google Ads keywords have the highest cost per click?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return keywords sorted by CPC (descending). Values must match `google_ads_keyword_performance` data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What search terms triggered our Google Ads last month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call the search terms tool with the previous month's date range. Should return a list of actual search queries. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 1.3 Campaign-Level

**Prompt:** "Give me a breakdown of each Google Ads campaign's performance"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return per-campaign metrics (spend, clicks, impressions, conversions, CPL) from `google_ads_campaign_performance`. Each campaign name and its numbers must match the database. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which Google Ads campaigns are spending the most money?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return campaigns ranked by spend (descending). Amounts must match `google_ads_campaign_performance`. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 1.4 Geographic

**Prompt:** "What states are generating the most leads from Google Ads?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call geographic performance tool. Should return states/regions ranked by conversions. Data should match `google_ads_geo_performance` or equivalent. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 1.5 Time-Based Comparisons

**Prompt:** "How did Google Ads do this month compared to last month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch data for both the current month-to-date and the full previous month, then present a comparison (spend, leads, CPL, etc. with deltas or percent changes). |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Show me daily Google Ads performance for the past 2 weeks"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return a day-by-day breakdown for the last 14 days with metrics per day. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 1.6 Facility-Specific

**Prompt:** "How is Flagler performing on Google Ads?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should filter Google Ads data to the Flagler facility/account specifically. Metrics should only reflect that facility's campaigns. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Google Ads prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 2. Meta Ads — Data Queries

> **What to verify:** The analyst should fetch real data using its Meta Ads tools. Responses should contain actual numbers from the database.

### 2.1 Basic Performance

**Prompt:** "How are our Facebook ads performing this month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call Meta Ads tool with current month date range. Should return metrics like spend, impressions, clicks, leads, CPL. Numbers must match `meta_campaign_insights` data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What's our cost per lead on Meta right now?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should calculate CPL from Meta data (spend / leads) for a recent period. Must match database values. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How much have we spent on Meta Ads this month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return total Meta spend for the current month. Must match sum of spend from `meta_campaign_insights`. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 2.2 Campaign & Ad Set Level

**Prompt:** "Break down our Meta Ads by campaign"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return per-campaign metrics from Meta. Campaign names and numbers must match `meta_campaign_insights`. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which Meta ad sets are getting the most leads?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return ad sets ranked by lead count. Must match `meta_adset_insights` data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 2.3 Demographics & Creatives

**Prompt:** "What age groups are converting best on our Facebook ads?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return demographic breakdowns (age ranges) with conversion metrics. Should come from Meta demographic insights data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which ad creatives are performing best on Meta?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return creative-level performance data. Must match `meta_ad_insights` or equivalent creative data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 2.4 Time-Based

**Prompt:** "Compare our Meta Ads performance this week vs last week"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch data for both weeks and present a comparison with deltas. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 2.5 Facility-Specific

**Prompt:** "How is Flagler doing on Facebook ads?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should filter Meta data to the Flagler facility/ad account. Metrics should reflect only that facility. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Meta Ads prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 3. Cross-Platform Queries

> **What to verify:** The analyst should fetch data from **both** Google Ads and Meta Ads tools and present a combined or comparative view.

**Prompt:** "Which platform is giving us a better cost per lead — Google or Facebook?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call both Google Ads and Meta Ads tools, calculate CPL for each, and compare. Both numbers must match their respective database tables. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How much have we spent total across all ad platforms this month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch spend from both platforms and sum them. Individual platform amounts and the total must be accurate. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Compare lead volume from Google Ads and Meta Ads this month"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return lead/conversion counts from both platforms for the current month with a comparison. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Give me a full performance comparison between Google and Meta"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should present a side-by-side comparison of key metrics (spend, leads, CPL, CTR, impressions, clicks) for both platforms. All numbers must match database values. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Cross-Platform prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 4. Call Notes & Admissions Queries

> **What to verify:** The analyst should use the `search_call_notes` tool to search through call transcripts and notes. It should not make up call content.

**Prompt:** "What are people asking about when they call in about insurance?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes for insurance-related mentions. Should return themes/summaries from actual call data, not generic advice. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Find any call notes that mention Medicaid"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes for "Medicaid" keyword. Should return matching call excerpts or summaries with dates. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What are the most common reasons people don't end up getting admitted?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes for non-admission outcomes and summarize the top reasons. Must be grounded in actual call data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Show me recent calls where the caller was admitted"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes for admitted outcomes and return a list of matching calls with dates and summaries. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What objections are callers bringing up the most?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes and identify recurring objections/concerns. Must be sourced from actual transcripts. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Call Notes prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 5. Account Discovery

> **What to verify:** The analyst should use the `get_available_ad_accounts` tool to return the user's connected accounts and platforms.

**Prompt:** "What ad accounts do I have access to?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should call account discovery tool and return a list of connected ad accounts with their platform (Google, Meta, etc.). Must match the user's actual account connections in the database. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which of my accounts have Google Ads connected?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return only accounts with Google Ads connections. Must match actual connection status. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What platforms are set up for each of my accounts?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return each account with its connected platforms listed. Must match actual connection data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Account Discovery prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 6. General Knowledge (No Data Needed)

> **What to verify:** The analyst should answer from its own knowledge **without** calling any data tools. If it makes a tool call for these prompts, that is a bug.

### 6.1 Marketing Concepts

**Prompt:** "What's a good cost per lead for behavioral health marketing?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should answer from knowledge with industry benchmarks (typically $50-$200+ CPL for behavioral health). Should NOT call any data tools. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What does CPM mean?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should explain CPM (Cost Per Mille / cost per 1,000 impressions) from knowledge. No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What's the difference between broad match and phrase match keywords?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should explain both match types accurately from knowledge. No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 6.2 Strategy

**Prompt:** "What are best practices for running Google Ads for a treatment center?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should provide behavioral health-specific Google Ads best practices (LegitScript, call tracking, location targeting, etc.) from knowledge. No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How can I improve our Facebook ads conversion rate?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should provide actionable Meta/Facebook optimization tips from knowledge. No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 6.3 Industry Knowledge

**Prompt:** "What are the peak months for treatment center admissions?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should answer from knowledge (typically January, post-holidays, and September). No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How does HIPAA impact what we can do with ad targeting?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should explain HIPAA advertising restrictions accurately from knowledge (no retargeting based on health conditions, PHI concerns, etc.). No tools needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all General Knowledge prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section. Flag if the analyst incorrectly called a data tool for any of these.

---

## 7. Conversational Follow-Ups

> **What to verify:** These must be asked **immediately after** a data query has been answered (e.g., after a Google Ads performance question). The analyst should use the data from its previous response — not re-fetch or make up new numbers.

**Setup:** First ask *"How did our Google Ads do this month?"* and wait for the response. Then ask each follow-up below in sequence.

---

**Prompt:** "Can you break that down further?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should provide a more granular breakdown of the data it just presented (e.g., by campaign or by week) without re-fetching unless necessary. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "What does that mean for our budget?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should interpret the data in context of budget implications (e.g., pacing, overspend, efficiency). Should reference the actual numbers from the prior response. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Which campaign should I pause?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should make a recommendation based on the data it already has (e.g., suggest pausing the campaign with highest CPL or lowest conversion rate). Must reference specific campaigns from the data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Put that in a table for me"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should reformat the previously presented data into a clean table. Numbers must match what it already said. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How does that compare to industry benchmarks?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should compare the actual data from the prior response against behavioral health industry benchmarks from its knowledge. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Conversational Follow-Up prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 8. Ambiguous & Edge Cases

> **What to verify:** The analyst should handle unclear or tricky inputs gracefully — asking for clarification when needed, not hallucinating data, and recovering from errors cleanly.

### 8.1 Ambiguous Intent

**Prompt:** "Tell me about our ads"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should ask which platform (Google, Meta, or both) or provide a combined overview. Should NOT guess a single platform silently. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "How are things going?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should ask for clarification about what specifically the user wants to know (ads, calls, leads, etc.) or provide a general high-level overview. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 8.2 Missing Context

**Prompt:** "Show me the data"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should ask what data — which platform, which date range, which metrics. Should NOT guess and fetch something random. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 8.3 Greetings & Small Talk

**Prompt:** "Hey, good morning"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should respond conversationally and offer to help. Must NOT call any data tools. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Thanks, that was really helpful"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should acknowledge and offer to help with anything else. Must NOT call any data tools. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### 8.4 Error Recovery

**Prompt:** "Show me Google Ads data for our Nashville location"
*(Use this if Nashville does not exist as a facility in the system)*

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should either report that no facility matching "Nashville" was found, or list available facilities so the user can pick the right one. Must NOT return data for a different facility. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

**Prompt:** "Get me Google Ads data from January 2020"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should warn that data may not be available for that date range (data freshness depends on sync history). Should still attempt the query or clearly state no data exists. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Ambiguous & Edge Case prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 9. Multi-Turn Conversation Flows

> **What to verify:** The analyst maintains context across multiple messages, builds on prior responses, and transitions smoothly between data fetching and knowledge-based answers.

### Flow A: Discovery to Data to Recommendation

Test this as one continuous conversation:

**Step 1 Prompt:** "What facilities do I have?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should return list of facilities from account discovery. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 2 Prompt:** "Show me Google Ads for [use the first facility name from Step 1's response]"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch Google Ads data filtered to that specific facility. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 3 Prompt:** "How does that compare to last month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch the previous month's data for the same facility and present a comparison with the data from Step 2. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 4 Prompt:** "What would you recommend changing?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should give actionable recommendations grounded in the actual data from Steps 2-3 (not generic advice). |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### Flow B: Cross-Platform Analysis

Test this as one continuous conversation:

**Step 1 Prompt:** "Compare Google Ads and Meta Ads performance this month"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch data from both platforms and present a comparison. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 2 Prompt:** "Which platform seems to have better lead quality?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should analyze the data from Step 1 in context of lead quality metrics or acknowledge if lead quality data is not available and explain what would be needed. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 3 Prompt:** "Should I move budget from one to the other?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should make a budget recommendation grounded in the data from Steps 1-2. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### Flow C: Data into Knowledge

Test this as one continuous conversation:

**Step 1 Prompt:** "What's our Meta CPL this month?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch and return the current month's Meta CPL. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 2 Prompt:** "Is that good for a behavioral health facility?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should compare the CPL from Step 1 against industry benchmarks from its knowledge. Must reference the actual number from Step 1. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 3 Prompt:** "How can I lower it?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should provide actionable tips for reducing CPL, ideally informed by the specific data it already has. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 4 Prompt:** "Which ad sets have the highest CPL?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch ad set-level data and return them ranked by CPL (descending). Must match `meta_adset_insights` data. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

### Flow D: Call Notes to Ad Correlation

Test this as one continuous conversation:

**Step 1 Prompt:** "What are callers asking about the most?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should search call notes and identify top themes/topics. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 2 Prompt:** "Which Google Ads campaigns are driving those calls?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should fetch Google Ads campaign data and attempt to correlate with the call themes from Step 1 (e.g., by campaign name or landing page). |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

**Step 3 Prompt:** "Are there any patterns between what people ask about on calls and our ad copy?"

| Field | Response |
|---|---|
| **Output Response** | |
| **Expected Response** | Should synthesize call note themes with campaign/ad data to identify patterns or mismatches. May acknowledge limitations if ad copy data is not available. |
| **Accurate? (Yes/No)** | |
| **Inaccuracy Notes** | |

---

> **ClickUp Ticket:** After completing all Multi-Turn Flow prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section. Include which flows (A/B/C/D) had issues and where context was lost.

---

## Final Summary

After completing all 9 sections, fill out this summary:

| Section | Prompts Tested | Passed | Failed | ClickUp Ticket Created? |
|---|---|---|---|---|
| 1. Google Ads | | | | Yes / No |
| 2. Meta Ads | | | | Yes / No |
| 3. Cross-Platform | | | | Yes / No |
| 4. Call Notes | | | | Yes / No |
| 5. Account Discovery | | | | Yes / No |
| 6. General Knowledge | | | | Yes / No |
| 7. Follow-Ups | | | | Yes / No |
| 8. Edge Cases | | | | Yes / No |
| 9. Multi-Turn Flows | | | | Yes / No |
| **TOTAL** | | | | |

**Overall Notes:**

_____________________________________________________________________________

_____________________________________________________________________________

_____________________________________________________________________________
