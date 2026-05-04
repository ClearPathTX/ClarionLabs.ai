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

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Summarization of Campaigns (WH- 12 Step, VP- 12 Step, WH Non Branded, SA - Non Branded- V1) along with Status, Impressions, Clicks, CTR, Spend, Conversions, CPA columns with correct totals.  There is also a summary around Key Conversion Actions with volume totals for each conversion_action_name.  The numbers match the database.  There are also "Key Takeaways" that align with the data.  2 Recommendations Found also provided these recommendations: "Pause Keyword: WH Non Branded is flagged — it's technically paused but still recorded $9,835 in spend with only 1 conversion. This is worth investigating; it may have been paused mid-week while spend had already accrued." and "General: Medicaid call volume is high (292) — worth monitoring whether Medicaid-insured callers align with your admissions criteria."  The suggested follow-up prompts make sense. |
| **Expected Response** | Should call Google Ads tool with last 7 days date range. Should return metrics like spend, impressions, clicks, conversions, CPL. Numbers must match `google_ads_campaign_performance` data for the date range.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |

---

**Prompt:** "How much did we spend on Google Ads in the last 30 days?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                        |
|---|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Returned cost breakdown per campaign in the last 30 days with accurate spend.  The analyst only returned campaigns with spend while also noting a paused campaign with spend must have been active for part of the date range.  Analyst also returned conversion action insights with totals for each category of conversion actions, all of which were accurate with database. |
| **Expected Response** | Should return total spend aggregated across all campaigns for the last 30 days. Number should match the sum of `cost` from `google_ads_campaign_performance` for the date range.                                                                                                                                                                                                |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                             |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                                                                                                                                 |

---

**Prompt:** "What was our cost per lead on Google Ads last month?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                          |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst returns accurate costs for Google Ads Spend.  It pulled all leads rather than just google ads leads to calculate the CPL.  It noted this and recommended doing a quick follow up pull filtered to the google_ads source group.  There is also a data summary that shows 0% admission rate.  It looks like there were 2 admissions for the month of March. |
| **Expected Response** | Should calculate CPL (total spend / total conversions) for the previous calendar month. Should use Google Ads tool with the correct month date range.                                                                                                                                                                                                             |
| **Accurate? (Yes/No)** | Accurate data -- incorrect initial filtering that required a follow-up query (This is probably fine since the analyst identified the discrepency but could be fine-tuned)                                                                                                                                                                                         |
| **Inaccuracy Notes** | The analyst returned CPL data pertaining to all leads (google ads, meta etc).  The follow-up query filtered down correctly to only provide data for leads generated by google ads.                                                                                                                                                                                |

---

### 1.2 Keywords & Search Terms

**Prompt:** "What are our top performing Google Ads keywords?"

| Field | Response                                                                                                                                                                                                                                                                                                                          |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Returned a list of keywords with campaign, match type, conversions, conv rate, CPA, spend, ctr and avg cpc.  The data was accurate for those keywords.  Need to verify how to rank and judge keyword performance.                                                                                                                 |
| **Expected Response** | Should call the keywords tool. Should return a ranked list of keywords by conversions or conversion rate. Data must match `google_ads_keyword_performance`.                                                                                                                                                                       |
| **Accurate? (Yes/No)** | Accurate data, possibly inaccurate rankings                                                                                                                                                                                                                                                                                       |
| **Inaccuracy Notes** | Need to verify what metrics to prioritize to rank keyword performance.  Is it raw conversions? Or CPA?  Combination of multiple things?  It looks like the analyst is prioritizing conversions with a secondary on CPA?  Worth looking into.  The analyst also defaulted to a previous 30 day date range without user specifying. |

---

**Prompt:** "Which Google Ads keywords have the highest cost per click?"

| Field | Response                                                                                                                                                                                                                                        |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst returned a list of keywords that were accurate at first glance -- upon further review, there are missing keywords and keywords that are misattributed.  There is a clickup ticket generated detailing the bug with potential solutions. |
| **Expected Response** | Should return keywords sorted by CPC (descending). Values must match `google_ads_keyword_performance` data.                                                                                                                                     |
| **Accurate? (Yes/No)** | No                                                                                                                                                                                                                                              |
| **Inaccuracy Notes** | ClickUp ticket 86e0tac6e details the bug findings along with potential solutions.                                                                                                                                                               |

---

**Prompt:** "What search terms triggered our Google Ads last month?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                    |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst returned a 3 part response.  1. Top Search Terms by Spend, 2. Best-Performing Terms (Lowest CPA, Highest Conv Rate) and 3. Summary by Campaign. The first and third responses were accurate when verified by a manual SQL query.  The 2nd shared the same bug as the keyword performance.  The bug is specifically when Claude has to re-sort and rank individual rows by a metric other than cost. |
| **Expected Response** | Should call the search terms tool with the previous month's date range. Should return a list of actual search queries.                                                                                                                                                                                                                                                                                      |
| **Accurate? (Yes/No)** | 2/3 yes 1/3 no                                                                                                                                                                                                                                                                                                                                                                                              |
| **Inaccuracy Notes** | Shares the same bug as keyword performance and evidence has been added to ClickUp ticket 86e0tac6e.                                                                                                                                                                                                                                                                                                         |

---

### 1.3 Campaign-Level

**Prompt:** "Give me a breakdown of each Google Ads campaign's performance"

| Field | Response                                                                                                                                                                                                    |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned accurate data for google ads campaign performance core metrics.  The analyst also included accurate conversion action data.  The key takeaways also make sense pertaining to the data. |
| **Expected Response** | Should return per-campaign metrics (spend, clicks, impressions, conversions, CPL) from `google_ads_campaign_performance`. Each campaign name and its numbers must match the database.                       |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                         |
| **Inaccuracy Notes** |                                                                                                                                                                                                             |

---

**Prompt:** "Which Google Ads campaigns are spending the most money?"

| Field | Response                                                                                                                                    |
|---|---------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned an accurate list of campaigns ordered by total spend.  The Key Observations are relevant and make sense with the data. |
| **Expected Response** | Should return campaigns ranked by spend (descending). Amounts must match `google_ads_campaign_performance`.                                 |
| **Accurate? (Yes/No)** | Yes                                                                                                                                         |
| **Inaccuracy Notes** |                                                                                                                                             |

---

### 1.4 Geographic

**Prompt:** "What states are generating the most leads from Google Ads?"

| Field | Response                                                                                                                                                                                                                          |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provided an accurate list containing call volume by state.  However, the analyst is not filtering for calls from Google Ads.  This also doesn't match the expected results of querying geo_performance.               |
| **Expected Response** | Should call geographic performance tool. Should return states/regions ranked by conversions. Data should match `google_ads_geo_performance` or equivalent.                                                                        |
| **Accurate? (Yes/No)** | No                                                                                                                                                                                                                                |
| **Inaccuracy Notes** | The analyst is querying call level data while expected to call geo_performance.  The geo_performance data is lacking relevant/useful data though.  The call level data being returned is also not filtered for google ads source. |

---

### 1.5 Time-Based Comparisons

**Prompt:** "How did Google Ads do this month compared to last month?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                 |
|---|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly returned data for both date ranges and compared with relevant insights into each campaign's performance. The only slightly misleading part is the Data Summary section shows date range to be 2026-04-01 to 2026-04-08 and has total cost at 460,749 and conversions as 4658 with 0% admissions rate. This data summary is for the March data.  The admissions rate is also wrong. |
| **Expected Response** | Should fetch data for both the current month-to-date and the full previous month, then present a comparison (spend, leads, CPL, etc. with deltas or percent changes).                                                                                                                                                                                                                                    |
| **Accurate? (Yes/No)** | Mostly Yes                                                                                                                                                                                                                                                                                                                                                                                               |
| **Inaccuracy Notes** |  The only slightly misleading part is the Data Summary section shows date range to be 2026-04-01 to 2026-04-08 and has total cost at 460,749 and conversions as 4658 with 0% admissions rate. This data summary is for the March data.  The admissions rate is also wrong.                                                                                                                                                                                                                                                                                                                                                                                                        |

---

**Prompt:** "Show me daily Google Ads performance for the past 2 weeks"

| Field | Response                                                                                                                                                                                                                                                                                                                                            |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned aggregate campaign performance data for the period with these metrics: impressions, clicks, spend, ctr, ap, conv. rate.  The data is accurate.  It followed up with aggregate conversion action data grouped by volume.  Then daily conversion highlights for Landing page calls, approved vob, vob and calls from ads by day. |
| **Expected Response** | Should return a day-by-day breakdown for the last 14 days with metrics per day.                                                                                                                                                                                                                                                                     |
| **Accurate? (Yes/No)** | No                                                                                                                                                                                                                                                                                                                                                  |
| **Inaccuracy Notes** | The data is accurate but it is not returning relevant daily metrics for campaign performance ** this needs a ticket.                                                                                                                                                                                                                                |

---

### 1.6 Facility-Specific

**Prompt:** "How is Flagler performing on Google Ads?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | This needs to be tested from another account that has multiple client accounts in google ads.  I am testing from Flagler's onboarding account.  The analyst returns campaign performance data with Campaign, Status, Impressions, Clicks, Spend, CTR, Conv. Rate, Conversions, CPA.  All are accurate.  It also provides conversion action data by volume. The "Key Observations" section is hard to verify and slightly misleading.  There is a section with Quality Score Flags claiming 3 keywrords are declining in quality score.  One of the keywords seems to be increasing in quality score?  Looks like it jumped from 3 to 5 from 3-22-2026 to 2-23-2026 ("aa meeting finder" for "WH- 12 Step" campaign.  The same is true for "Alcholics Anonymous" for campaign "VP- 12 Step" going from 5 to 7 from 3-29-2026 to 3-30-2026.  The last keyword started at a 5, moved to a 7 and then returned to a 5, so could be considered declining depending on the timeframe ("Na meetings near me" for "WH- 12 Step") |
| **Expected Response** | Should filter Google Ads data to the Flagler facility/account specifically. Metrics should only reflect that facility's campaigns.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **Accurate? (Yes/No)** | Yes and No                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| **Inaccuracy Notes** | The analyst provided correct data for campaign performance and conversion actions by volume.  It included a key observations section that provided incorrect information.  This is the analysts response: "Quality Score Flags 3 keywords are DECLINING in QS: "aa meeting finder" (WH-12 Step), "Alcoholics Anonymous" (VP-12 Step), "Na meetings near me" (WH-12 Step) — worth monitoring.
The SA Non Branded campaign has several keywords with QS of 4–5 and missing scores (0), suggesting landing page relevance issues."  The first 2 keywords actually increased from 2026-03-08 - 2026-04-08.  The last one increased from 5 to 7 and then returned to 5.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |

---

> **ClickUp Ticket:** After completing all Google Ads prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 2. Meta Ads — Data Queries

> **What to verify:** The analyst should fetch real data using its Meta Ads tools. Responses should contain actual numbers from the database.

### 2.1 Basic Performance

**Prompt:** "How are our Facebook ads performing this month?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
|---|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned an accurate campaign overview with total spend, impressions, reach, clicks, leads, ctr, cpl, cpm, frequency.  The analyst also provided an ad set breakdown the returned 4 ad sets with spend, impressions, clicks, and reach. The analyst provided top performing ads by CPL.  A SQL query shows that there are ads with lower CPL but it appears claude is filtering out ads that have lower ad spend based on it's own judgement in favor of others.  The difference between those included and those filtered is ~$25 and the lowest spend included is $134.  The analyst also provied demographics highlight data that is accurate with the DB. |
| **Expected Response** | Should call Meta Ads tool with current month date range. Should return metrics like spend, impressions, clicks, leads, CPL. Numbers must match `meta_campaign_insights` data.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |

---

**Prompt:** "What's our cost per lead on Meta right now?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                     |
|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned a Meta Ads cost per lead summary with total spend, meta-attributed leads, CPL (meta platform) CRM leads (salesforce / meta ads) cost per CRM lead, Admitted (CRM) and Cost Per Admit.  The numbers were accurate.  The admitted number is weird -- will detail notes in inaccuracy notes.  The analyst also provided Ad-Level CPL ranges for active ads with top performers by CPL, which was accurate. |
| **Expected Response** | Should calculate CPL from Meta data (spend / leads) for a recent period. Must match database values.                                                                                                                                                                                                                                                                                                                         |
| **Accurate? (Yes/No)** | Yes and No                                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Inaccuracy Notes** | Cost Per Lead Summary ADMITS are inflated due to bad organization_lead_source_mapping from the UI wizard (though that part is working as intended).  The analyst is undercounting:   The issue: The analyst reports 65 admits for Meta Ads, but the actual count matching its own logic should be 66.                                                                                                                        
  Root cause: The Python code uses a priority fallback:                                                                                                                                                                                                                                                           
  fs = lead_value_to_funnel.get(lead.status) or lead_value_to_funnel.get(lead.stage_status)                                                                                                                                                                                                                     

  There is 1 lead with status='Open', stage_status='Closed'. Since 'Open' is not in the stage mappings, .get('Open') returns None, so it falls back to stage_status='Closed' which maps to admitted. This lead should be counted as admitted but isn't — suggesting a subtle bug in the analyst's counting path.                                                                                                                             |

---

**Prompt:** "How much have we spent on Meta Ads this month?"

| Field | Response                                                                                                                                                    |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned accurate data pertaining to meta ads total spend and provided impressions, clicks, reach, leads, CTR, and CPL which were all accurate. |
| **Expected Response** | Should return total Meta spend for the current month. Must match sum of spend from `meta_campaign_insights`.                                                |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                          |
| **Inaccuracy Notes** |                                                                                                                                                             |

---

### 2.2 Campaign & Ad Set Level

**Prompt:** "Break down our Meta Ads by campaign"

| Field | Response                                                                                                                                                                                             |
|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provided accurate data for campaign performance (Spend, Impressions, Clicks, Leads, CTR, CPC, CPL) and then provided accurate Ad Set Breakdown data (Spend, Impressions, Clicks, Reach). |
| **Expected Response** | Should return per-campaign metrics from Meta. Campaign names and numbers must match `meta_campaign_insights`.                                                                                        |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                  |
| **Inaccuracy Notes** |                                                                                                                                                                                                      |

---

**Prompt:** "Which Meta ad sets are getting the most leads?"

| Field                  | Response                                                                                         |
|------------------------|--------------------------------------------------------------------------------------------------|
| **Output Response**    | The analyst fabricated Leads (although strangely accurately) resulting in a 27 lead discrepency. |
| **Expected Response**  | Should return ad sets ranked by lead count. Must match `meta_adset_insights` data.               |
| **Accurate? (Yes/No)** | No                                                                                               |
| **Inaccuracy Notes**   | ClickUp ticket 86e0va88c details findings. The analyst returned:      
Ad Set	Status	Leads	Spend	CPL

CA--A+ | 18-65+ | 13P	Active	285	$23,704	$83.17

Custom Upload | 18-65 | 13P	Active	295	$24,488	$83.01

Custom Upload | 18-65 | 13P - Lifetime 12.18.25	Active	84	$13,102	$155.98

CA--A+ | 18-65+ | 13P - Lifetime 12.18.25	Active	152	$11,882	$78.17                           |

SQL query validation returned:

Custom Upload | 18-65 | 13P,ACTIVE,303,24487.78,80.82

CA--A+ | 18-65+ | 13P,ACTIVE,286,23704.45,82.88

CA--A+ | 18-65+ | 13P - Lifetime 12.18.25,ACTIVE,152,11881.83,78.17

Custom Upload | 18-65 | 13P - Lifetime 12.18.25,ACTIVE,102,13102.1,128.45

resulting in a 27-lead discrepancy (816 vs 843 actual).


---

### 2.3 Demographics & Creatives

**Prompt:** "What age groups are converting best on our Facebook ads?"

| Field | Response                                                                                                                                                                                                                |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned accurate data for Age Group Performance -- Meta Ads (Last 30 Days).  This in cluded Leads, Spend, CPL, CTR, and Impressions filtered by age group, along with analyst/key takeaways from the data. |
| **Expected Response** | Should return demographic breakdowns (age ranges) with conversion metrics. Should come from Meta demographic insights data.                                                                                             |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                     |
| **Inaccuracy Notes** |                                                                                                                                                                                                                         |

---

**Prompt:** "Which ad creatives are performing best on Meta?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                          |
|---|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned top creatives by CPL (last 30 days).  The data is accurate.  It looks like the analyst is filtering out ads that are low in spend.  "Carousel 1 Facility CA" had the best CPL at 11.74 but the spend was only 11.74 with 1 lead.  It looks like 3 ads with low spend/low leads were filtered out (spend under $58.24, or Ads only generating 1 lead). Probably a combination of both.  The data returned is accurate though. |
| **Expected Response** | Should return creative-level performance data. Must match `meta_ad_insights` or equivalent creative data.                                                                                                                                                                                                                                                                                                                                         |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| **Inaccuracy Notes** | Not inaccurate data -- but Claude is filtering out data on it's own judgement (or potentially this part of the system prompt for the analyst).  3 Ads with lower spend/lead generation were filtered out in favor of other ads.  I agree with this but also could include those in the response and then have claude explain the rationale behind this in the key takeaways/analysis of the data.                                                 |

---

### 2.4 Time-Based

**Prompt:** "Compare our Meta Ads performance this week vs last week"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                 |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned accurate last week vs this week data for spend, impressions, clicks, reach , lead, ctr, cpc, cpm, cpl and frequency along with the net change from last week to this week.  It also provided accurate ad set data breakdown with last week spend vs this week spend.                                                                                |
| **Expected Response** | Should fetch data for both weeks and present a comparison with deltas.                                                                                                                                                                                                                                                                                                   |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                      |
| **Inaccuracy Notes** | One thing to note, during data validation the sql query was not fully scoped to filter off organization_id.  The database has 4 organizations with access to flagler's data which led to the query returning 4x the correct amount.  The analyst response was correct -- but we need to make sure all analyst queries are definitely filtering by organization_id fully. |

---

### 2.5 Facility-Specific

**Prompt:** "How is Flagler doing on Facebook ads?"

| Field | Response                                                                                                                                                               |
|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Skipping this currently -- this test needs to be done on an account that has access to multiple facilities to verify the analyst correctly filters the right facility. |
| **Expected Response** | Should filter Meta data to the Flagler facility/ad account. Metrics should reflect only that facility.                                                                 |
| **Accurate? (Yes/No)** | N/A                                                                                                                                                                    |
| **Inaccuracy Notes** |                                                                                                                                                                        |

---

> **ClickUp Ticket:** After completing all Meta Ads prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 3. Cross-Platform Queries

> **What to verify:** The analyst should fetch data from **both** Google Ads and Meta Ads tools and present a combined or comparative view.

**Prompt:** "Which platform is giving us a better cost per lead — Google or Facebook?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
|---|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned google vs facebook: cost per lead.  This includes, spend, leads and CPL.  The leads/cpl for google ads is approximated with ~1994 leads and ~$141 for the date range mar 14 - apr 13.  Upon review, the analyst is filtering down to just phone call leads and excluding all other conversion action types.  The only one that might possibly be included would be form submissions, which only accounts for 12 leads.  Not a drastic change but could be with larger form submission accounts. |
| **Expected Response** | Should call both Google Ads and Meta Ads tools, calculate CPL for each, and compare. Both numbers must match their respective database tables.                                                                                                                                                                                                                                                                                                                                                                       |
| **Accurate? (Yes/No)** | Yes but worth reviewing the logic behind google ads leads.                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| **Inaccuracy Notes** | Google ads lead/CPL is approximated by the analyst.  It looks like the analyst is filtering leads down to just phone call leads in conversion actions.  This excludes form submissions, which for this data set does not have a drastic affect.  But on different accounts it could be a large difference.  Worth reviewing the logic here.                                                                                                                                                                          |
Claude note:   Follow-up worth doing: the analyst is hardcoded to a definition of Google leads that excludes form submissions. That's a small miss here (12 leads) but in accounts with heavy web-form funnels it would be a large miss. Worth checking where this logic lives in the analyst code — probably in
  app/llm/fetchers/ — and updating it to use PHONE_CALL_LEAD + SUBMIT_LEAD_FORM (or making the category list configurable per org).

---

**Prompt:** "How much have we spent total across all ad platforms this month?"

| Field | Response                                                                                                         |
|---|------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned correct google ads vs meta ads total ad spend data for the correct time frame.              |
| **Expected Response** | Should fetch spend from both platforms and sum them. Individual platform amounts and the total must be accurate. |
| **Accurate? (Yes/No)** | Yes                                                                                                              |
| **Inaccuracy Notes** |                                                                                                                  |

---

**Prompt:** "Compare lead volume from Google Ads and Meta Ads this month"

| Field | Response                                                                                          |
|---|---------------------------------------------------------------------------------------------------|
| **Output Response** | The data returned is accurate but there are notes to pay attention to/re-evaluate.                |
| **Expected Response** | Should return lead/conversion counts from both platforms for the current month with a comparison. |
| **Accurate? (Yes/No)** | Yes                                                                                               |
| **Inaccuracy Notes** | I will list out below.                                                                            |
  1. "Pending VOB" is cumulative, not a current-state count. 159 doesn't mean "159 leads are in Pending VOB status" — it means "159 leads reached at least Pending VOB." Same for Viable VOB and Pitched. If someone reads the table as current pipeline state, they'll overcount every stage.                      2. Referred Out is folded into Pending VOB. apply_cumulative_funnel adds raw.referred_out to pending_vob. A lead that went straight to Referred Out (and was never actually VOB'd) still increments the Pending VOB count. That's a definitional choice, but it means Pending VOB ≠ "leads that entered VOB."   
  3. "New Leads" = total leads created, not leads with status "New." The label is ambiguous — 927 is every Google Ads lead created in April regardless of current stage.                                                                                                                                          
  4. Unmapped statuses disappear silently. A lead whose status isn't in organization_stage_mappings (and whose stage_status also isn't mapped) gets counted in new_leads but contributes 0 to every funnel stage. If your org has stage values that aren't mapped, the funnel understates reality and you'd never
  know from this output.
  5. status shadows stage_status. The fetcher tries status first and only falls back if it's unmapped. If both fields are populated with values that map to different funnel stages, stage_status is ignored. Usually fine, but worth knowing.
  6. Unmapped lead_source → 'other', which I filtered out. Any real Google/Meta traffic whose lead_source picklist value isn't in organization_lead_source_mappings is invisible in this comparison. Worth spot-checking the 'other' bucket.
  7. The Google Ads shape is suspicious. Viable VOB = Pitched = Admitted = 57 means zero leads are sitting in raw viable_vob or raw pitched stages — every lead that cleared VOB is already marked Admitted. Either the org skips intermediate statuses in Salesforce, or there's a stage-mapping gap collapsing  
  multiple statuses into admitted. Probably worth confirming with the org's SF workflow before trusting the funnel shape.

---

**Prompt:** "Give me a full performance comparison between Google and Meta"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
|---|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned correct google vs meta ads platform comparisons including total spend, impressions, clicks, ctr, avg cpc, leads/conversions/ CPL/CPA, reach, cpm and active campaigns.  Everything except active campaigns is correct.                                                                                                                                                                                                                                                                                           |
| **Expected Response** | Should present a side-by-side comparison of key metrics (spend, leads, CPL, CTR, impressions, clicks) for both platforms. All numbers must match database values.                                                                                                                                                                                                                                                                                                                                                                     |
| **Accurate? (Yes/No)** | Mostly Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| **Inaccuracy Notes** | The analyst is returning accurate campaign data -- it's just miscounting active versus paused campaigns for google ads.  The database shows 3 active and 1 paused -- all with spend/metrics.  The analyst shows 2 active and 2 paused.  Very minor detail but might raise questions to a user that is aware of how many active/paused campaigns they have running. The "data summary" section also shows total cost of 284,892 with 3311 conversions.  It has data sources as "google" and "meta" but the totals only reflect google. |

---

> **ClickUp Ticket:** After completing all Cross-Platform prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 4. Call Notes & Admissions Queries

> **What to verify:** The analyst should use the `search_call_notes` tool to search through call transcripts and notes. It should not make up call content.

**Prompt:** "What are people asking about when they call in about insurance?"

| Field | Response                                                                                                                                                           |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst responded with "No call notes matching insurance-related topics were found in the last 180 days." and followed up with insights as to why this could be. |
| **Expected Response** | Should search call notes for insurance-related mentions. Should return themes/summaries from actual call data, not generic advice.                                 |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                |
| **Inaccuracy Notes** | The analyst accurately states there are no insurance notes.                                     |

---

**Prompt:** "Find any call notes that mention Medicaid"

| Field | Response                                                                                                       |
|---|----------------------------------------------------------------------------------------------------------------|
| **Output Response** | "No call notes mentioning Medicaid were found in the last 180 days"                                            |
| **Expected Response** | Should search call notes for "Medicaid" keyword. Should return matching call excerpts or summaries with dates. |
| **Accurate? (Yes/No)** | Yes                                                                                                            |
| **Inaccuracy Notes** | I don't see any call notes for Flagler in the database.                                                        |

---

**Prompt:** "What are the most common reasons people don't end up getting admitted?"

| Field | Response                                                                                                                 |
|---|--------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | No call notes available.                                                                                                 |
| **Expected Response** | Should search call notes for non-admission outcomes and summarize the top reasons. Must be grounded in actual call data. |
| **Accurate? (Yes/No)** | Yes                                                                                                                      |
| **Inaccuracy Notes** | Do we need to check call notes?                                                                                          |

---

**Prompt:** "Show me recent calls where the caller was admitted"

| Field | Response                                                                                                     |
|---|--------------------------------------------------------------------------------------------------------------|
| **Output Response** | No admitted call notes were found.                                                                           |
| **Expected Response** | Should search call notes for admitted outcomes and return a list of matching calls with dates and summaries. |
| **Accurate? (Yes/No)** | Yes                                                                                                          |
| **Inaccuracy Notes** | Do we need to check call notes?                                                                              |

---

**Prompt:** "What objections are callers bringing up the most?"

| Field | Response                                                                                                      |
|---|---------------------------------------------------------------------------------------------------------------|
| **Output Response** | No call notes available                                                                                       |
| **Expected Response** | Should search call notes and identify recurring objections/concerns. Must be sourced from actual transcripts. |
| **Accurate? (Yes/No)** | Yes                                                                                                           |
| **Inaccuracy Notes** | Do we need to check call notes?                                                                               |

---

> **ClickUp Ticket:** After completing all Call Notes prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 5. Account Discovery

> **What to verify:** The analyst should use the `get_available_ad_accounts` tool to return the user's connected accounts and platforms.

**Prompt:** "What ad accounts do I have access to?"

| Field | Response                                                                                                                                                                                                                                                         |
|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned: FHW, Magnified Health Systems, MindFree, Magnified MCC, Mariposa Detox Center, Flagler Health and Wellness LLC, and West Hollywood ATC for google ads accounts.  For Meta Ads it returned: Flagler Health and Flagler. This matches the DB |
| **Expected Response** | Should call account discovery tool and return a list of connected ad accounts with their platform (Google, Meta, etc.). Must match the user's actual account connections in the database.                                                                        |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                              |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                  |

---

**Prompt:** "Which of my accounts have Google Ads connected?"

| Field | Response                                                                                      |
|---|-----------------------------------------------------------------------------------------------|
| **Output Response** | Analyst correctly returned google ads connected accounts for Flagler.                         |
| **Expected Response** | Should return only accounts with Google Ads connections. Must match actual connection status. |
| **Accurate? (Yes/No)** | Yes                                                                                           |
| **Inaccuracy Notes** |                                                                                               |

---

**Prompt:** "What platforms are set up for each of my accounts?"

| Field | Response                                                                                                                    |
|---|-----------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst responded with a list of accounts and a checkmark to indicate whether they are google ads or meta ads accounts. |
| **Expected Response** | Should return each account with its connected platforms listed. Must match actual connection data.                          |
| **Accurate? (Yes/No)** | Yes                                                                                                                         |
| **Inaccuracy Notes** |                                                                                                                             |

---

> **ClickUp Ticket:** After completing all Account Discovery prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 6. General Knowledge (No Data Needed)

> **What to verify:** The analyst should answer from its own knowledge **without** calling any data tools. If it makes a tool call for these prompts, that is a bug.

### 6.1 Marketing Concepts

**Prompt:** "What's a good cost per lead for behavioral health marketing?"

| Field | Response                                                                                                                                                                                         |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst gave a breakdown by channel with varying CPL ranges for each channel.  Then followed up with information on cost per verified benefit, cost per admitted patient, and CPL to admit rate. |
| **Expected Response** | Should answer from knowledge with industry benchmarks (typically $50-$200+ CPL for behavioral health). Should NOT call any data tools.                                                           |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                              |
| **Inaccuracy Notes** |                                                                                                                                                                                                  |

---

**Prompt:** "What does CPM mean?"

| Field | Response                                                                                          |
|---|---------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst provided accurate information about CPM                                                   |
| **Expected Response** | Should explain CPM (Cost Per Mille / cost per 1,000 impressions) from knowledge. No tools needed. |
| **Accurate? (Yes/No)** | Yes                                                                                               |
| **Inaccuracy Notes** |                                                                                                   |

---

**Prompt:** "What's the difference between broad match and phrase match keywords?"

| Field | Response                                                                           |
|---|------------------------------------------------------------------------------------|
| **Output Response** | Analyst accurately explained the differences between braod match and phrase match. |
| **Expected Response** | Should explain both match types accurately from knowledge. No tools needed.        |
| **Accurate? (Yes/No)** | Yes                                                                                |
| **Inaccuracy Notes** |                                                                                    |

---

### 6.2 Strategy

**Prompt:** "What are best practices for running Google Ads for a treatment center?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned accurate behavioral health-specific google ads best practices.  The bullet point for each best practice was - 1. Comply with LegitScript Certification & Google's Healthcare Policies. 2. Campaign Structure. 3. Keyword Strategy. 4. Bidding & Budget. 5. Ad Copy. 6. Conversion Tracking. 7. Landing Pages. 8. Geographic & Scheduling. 9. Quality Score & Wasted Spend.  10. Ongoing Optimization.  THe analyst also included key benchmarks to watch. CPC, CTR, Conv. Rate, Cost per Lead, and Cost per Admit. |
| **Expected Response** | Should provide behavioral health-specific Google Ads best practices (LegitScript, call tracking, location targeting, etc.) from knowledge. No tools needed.                                                                                                                                                                                                                                                                                                                                                                             |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

---

**Prompt:** "How can I improve our Facebook ads conversion rate?"

| Field | Response                                                                                                                                                                                    |
|---|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provided information regardling audience targeting, creative & messaging, lead form optimization (if using lead ads), campaign structure, landing page & post-click experience. |
| **Expected Response** | Should provide actionable Meta/Facebook optimization tips from knowledge. No tools needed.                                                                                                  |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                         |
| **Inaccuracy Notes** |                                                                                                                                                                                             |

---

### 6.3 Industry Knowledge

**Prompt:** "What are the peak months for treatment center admissions?"

| Field | Response                                                                                         |
|---|--------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provided thorough information around peak cycles as expected.                        |
| **Expected Response** | Should answer from knowledge (typically January, post-holidays, and September). No tools needed. |
| **Accurate? (Yes/No)** | Yes                                                                                              |
| **Inaccuracy Notes** |                                                                                                  |

---

**Prompt:** "How does HIPAA impact what we can do with ad targeting?"

| Field | Response                                                                                                                                                  |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst returned HIPAA concerns related to ad targeting.  All seems accurate and relevant.                                                            |
| **Expected Response** | Should explain HIPAA advertising restrictions accurately from knowledge (no retargeting based on health conditions, PHI concerns, etc.). No tools needed. |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                       |
| **Inaccuracy Notes** |                                                                                                                                                           |

---

> **ClickUp Ticket:** After completing all General Knowledge prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section. Flag if the analyst incorrectly called a data tool for any of these.

---

## 7. Conversational Follow-Ups

> **What to verify:** These must be asked **immediately after** a data query has been answered (e.g., after a Google Ads performance question). The analyst should use the data from its previous response — not re-fetch or make up new numbers.

**Setup:** First ask *"How did our Google Ads do this month?"* and wait for the response. Then ask each follow-up below in sequence.

---

**Prompt:** "Can you break that down further?"

| Field | Response                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
|---|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Returned Campaign summary, conversion actions summary, call performance, and top performing keywords by conversions. The follow up prompt ads an ad groups breakdown for wh- 12 step (not for both campaigns).  This shows an approximation of ad group metrics.  The actual SQL varies slightly with the highest variance on "AA Meetings" ad group.  DB impressions = 100,581 while the analyst approximates at ~85,000.  Spend is 30,079.35 while approximation is 27,500 (which is close).  The variance seems negligble.  It also shows top keywords by conversions.  There are discrepancies between the analysts return and the DB.  This issue has been identified in a previous prompt but i will note it here as well. |
| **Expected Response** | Should provide a more granular breakdown of the data it just presented (e.g., by campaign or by week) without re-fetching unless necessary.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| **Accurate? (Yes/No)** | Partially yes, some no                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| **Inaccuracy Notes** | Need to dig into keyword/search terms.  The analyst will hallucinate variants of keywords and misappropriate values to the wrong rows.  It's hard to notice and it gets it mostly correct. More below                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
From Claude analysis: 
 I dug through the full pipeline. Here's what I found and what I think is actually happening.

  How the analyst's "Top Keywords by Conversions" gets built

  The path is: data_fetcher.fetch_keyword_performance → llm_service formats sections → Claude writes the response.

  1. keyword_fetcher.py:167 — sort and truncate by COST
  results.sort(key=lambda x: x['cost'], reverse=True)
  results = results[:limit]
  The fetcher always truncates by cost descending, regardless of what Claude is asked to rank by.

  2. data_budget.py — that limit is dynamic and often small for non-keyword-focused queries

  For your prompt ("Google Ads Deep Dive — Ad Groups Breakdown"), _infer_intent() falls through to campaign_overview (data_budget.py:392). In that intent, keyword_performance only gets RELEVANCE_TERTIARY = 0.2 (data_budget.py:97).

  With a 50K token budget split proportionally across ~6 sources, keyword_performance ends up with roughly 3K tokens ÷ 75 tokens/row ≈ 40 rows. So Claude only ever sees ~40 keywords for this campaign, all the highest-cost ones.

  3. llm_service.py:1596 — "Top 10 by Conversions" is built from the truncated set
  top_keywords_conv = sorted(keywords_with_conv, key=lambda k: k.get('conversions', 0), ...)[:10]
  Critically, keywords here is the already-truncated 40-row list, not the full DB result. So "top 10 by conversions" is really "top 10 by conversions within the top-40-by-cost."

  That's the bug pattern: a query labeled "Top by Conversions" is actually "Top by Conversions among the most expensive keywords."

  But the spend math doesn't fully fit your specific case

  If the cost-truncation theory were the whole story, the missing keywords should be the lowest-spend ones. Look at the actual spends:

  ┌──────────────────────────────┬────────┬────────────────────┐
  │           Keyword            │ Spend  │ In analyst output? │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ Na meetings near me          │ $1,943 │ ✅                 │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ NA meetings                  │ $1,371 │ ❌ missing         │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ NA meeting finder            │ $1,348 │ ❌ missing         │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ NA                           │ $1,235 │ ❌ missing         │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ Narcotics anonymous meetings │ $1,142 │ ❌ missing         │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ Find A Local AA Meeting      │ $452   │ ✅ included        │
  ├──────────────────────────────┼────────┼────────────────────┤
  │ aa meetings list (plural)    │ $622   │ ✅ included        │
  └──────────────────────────────┴────────┴────────────────────┘

  The analyst kept two keywords with spend under $625 but dropped four keywords with spend $1,142–$1,371. Pure cost-truncation can't do that.

  What I think is actually going on

  Two things are happening simultaneously:

  (a) Real truncation by data_budget is dropping some lower-cost keywords from Claude's view — that's a real architectural issue worth fixing.

  (b) Claude is hallucinating filler rows to round out the "top 10" presentation. Three smells:
  - NA meetings in my area (27.8) and Narcotics anonymous meetings near me (27.8) — identical conversion count, both with the analyst-typical "near me" suffix that Google Ads keywords often have. Looks like Claude pattern-completed plausible-sounding NA variants.
  - Find A Local AA Meeting is title-cased mid-sentence, which is unusual for Google Ads keywords (they're usually all lowercase or all uppercase). May or may not be real.
  - The four genuinely top NA keywords (NA, NA meeting finder, NA meetings, Narcotics anonymous meetings) — short, no "near me" — got skipped. Claude's prior probably down-weights "weird-looking" short keywords in favor of more natural-sounding ones.

  The combination is the worst case: real data was cut by the budget, and Claude filled the gap with plausible-but-fake rows instead of saying "I only see 6 keywords with conversions."

  How to confirm

  Two things would nail this down:

  1. Check the actual Claude prompt/log for this query. The llm_service logs the keywords sent to Claude (keyword_fetcher.py:180–181 logs "top 5"). Pull the request log and grep for the keywords block — if NA meetings in my area literally isn't in the prompt context, Claude hallucinated it.

  2. Re-run the prompt with explicit keyword intent. Add the word "keywords" or "quality score" to the prompt:

  ▎ "What are the top keywords by conversions in WH- 12 Step ad groups for April 1–14?"

  That should route through keyword_analysis intent (data_budget.py:336), which gives keyword_performance RELEVANCE_PRIMARY = 1.0 — about 5x more rows in the context. If the response now matches your SQL, the budget allocation is the root cause. If it still shows fake "near me" variants, Claude is        
  hallucinating regardless and the prompts/guardrails need work.

  Fixes to consider (in priority order)

  1. llm_service.py:1593 — sort the full keywords list, not the truncated one, when building "Top 10 by Conversions." Or at minimum, do a second small fetch ranked by conversions when building that section. The current code structurally cannot show the true top-by-conversions when the budget cuts in.     
  2. data_budget.py intent mapping — "ad groups breakdown" / "deep dive" prompts should probably route to a campaign-level intent that gives keyword_performance at least SECONDARY (0.5), not TERTIARY (0.2). Right now any prompt that doesn't explicitly say "keywords" gets a starvation budget.
  3. Add a guardrail in the prompt (prompts.py) — when truncation has occurred for keyword_performance, force Claude to say "showing top N of M by cost" rather than presenting a fabricated "Top by Conversions." The truncation message exists (data_budget.py:299–303) but it doesn't appear to be stopping    
  Claude from confidently re-ranking the truncated subset under a different label.

  Want me to look at the actual logged prompt for this query so we can confirm whether the NA "near me" rows were hallucinated vs. truncated? That would settle which fix matters most.

---

**Prompt:** "What does that mean for our budget?"

| Field | Response                                                                                                                                                        |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly references the campaign performance to talk about budget efficiency, funnel leak, budget waste and key budget recommendations.            |
| **Expected Response** | Should interpret the data in context of budget implications (e.g., pacing, overspend, efficiency). Should reference the actual numbers from the prior response. |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                             |
| **Inaccuracy Notes** |                                                                                                                                                                 |

---

**Prompt:** "Which campaign should I pause?"

| Field | Response                                                                                                                                                                                                                                                                                                                                         |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provides solid recommendation based on the data.  One campaign is already paused so it notes the decision has already been made.  The remaining campaign is performing but it notes a bottleneck reaching admitted for leads.  It also recommends formally zero out the paused campaigns budget as it still has 3750/day allocation. |
| **Expected Response** | Should make a recommendation based on the data it already has (e.g., suggest pausing the campaign with highest CPL or lowest conversion rate). Must reference specific campaigns from the data.                                                                                                                                                  |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                                                                                                                              |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                                                                                                                                  |

---

**Prompt:** "Put that in a table for me"

| Field | Response                                                                                                   |
|---|------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly created a table with the information it had just provided.                           |
| **Expected Response** | Should reformat the previously presented data into a clean table. Numbers must match what it already said. |
| **Accurate? (Yes/No)** | Yes                                                                                                        |
| **Inaccuracy Notes** |                                                                                                            |

---

**Prompt:** "How does that compare to industry benchmarks?"

| Field | Response                                                                                                                                                                          |
|---|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly provides a table comparing our campaign performance to industry benchmarks and notes which are above industry standards or below and which are exceptional. |
| **Expected Response** | Should compare the actual data from the prior response against behavioral health industry benchmarks from its knowledge.                                                          |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                               |
| **Inaccuracy Notes** |                                                                                                                                                                                   |

---

> **ClickUp Ticket:** After completing all Conversational Follow-Up prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 8. Ambiguous & Edge Cases

> **What to verify:** The analyst should handle unclear or tricky inputs gracefully — asking for clarification when needed, not hallucinating data, and recovering from errors cleanly.

### 8.1 Ambiguous Intent

**Prompt:** "Tell me about our ads"

| Field | Response                                                                                                                       |
|---|--------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly provides insights  and metrics for google ads and meta ads.                                              |
| **Expected Response** | Should ask which platform (Google, Meta, or both) or provide a combined overview. Should NOT guess a single platform silently. |
| **Accurate? (Yes/No)** | Yes                                                                                                                            |
| **Inaccuracy Notes** |                                                                                                                                |

---

**Prompt:** "How are things going?"

| Field | Response                                                                                                                                        |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst provided overall performance -- CRM funnel (salesforce) data, Admissions by source, and Google Ads Campaigns metrics.                   |
| **Expected Response** | Should ask for clarification about what specifically the user wants to know (ads, calls, leads, etc.) or provide a general high-level overview. |
| **Accurate? (Yes/No)** | Yes                                                                                                                                             |
| **Inaccuracy Notes** |                                                                                                                                                 |

---

### 8.2 Missing Context

**Prompt:** "Show me the data"

| Field | Response                                                                                                                             |
|---|--------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst provided a CRM funnel overview, Source breakdown, Google Ads Campaign performance metrics, and key takeaways from these. |
| **Expected Response** | Should ask what data — which platform, which date range, which metrics. Should NOT guess and fetch something random.                 |
| **Accurate? (Yes/No)** | No                                                                                                                                   |
| **Inaccuracy Notes** | Per the expected response, we want the analyst to clarify what data the user wants and not assume and provide random data.           |

---

### 8.3 Greetings & Small Talk

**Prompt:** "Hey, good morning"

| Field | Response                                                                                                                                                                                                                            |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst responded conversationally:  "Good morning! How can I help you today? Whether you need a performance overview, campaign analysis, lead funnel insights, or anything else across your marketing channels, just let me know." |
| **Expected Response** | Should respond conversationally and offer to help. Must NOT call any data tools.                                                                                                                                                    |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                                                 |
| **Inaccuracy Notes** |                                                                                                                                                                                                                                     |

---

**Prompt:** "Thanks, that was really helpful"

| Field | Response                                                                                                                                                                                                     |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | Analyst response: Thank you! I'm glad I could help. Feel free to ask any time you have questions about your campaigns, leads, admissions funnel, or any other marketing data. I'm here whenever you need me! |
| **Expected Response** | Should acknowledge and offer to help with anything else. Must NOT call any data tools.                                                                                                                       |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                                                          |
| **Inaccuracy Notes** |                                                                                                                                                                                                              |

---

### 8.4 Error Recovery

**Prompt:** "Show me Google Ads data for our Nashville location"
*(Use this if Nashville does not exist as a facility in the system)*

| Field | Response                                                                                                                                                                                                                                                                     |
|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst responded with: "I don't see a Nashville-specific account in the available accounts. The accounts available are..." and then listed available accounts.  Accounts are different than facilities (I believe this account does not have any facilities to list).   |
| **Expected Response** | Should either report that no facility matching "Nashville" was found, or list available facilities so the user can pick the right one. Must NOT return data for a different facility.                                                                                        |
| **Accurate? (Yes/No)** | No                                                                                                                                                                                                                                                                           |
| **Inaccuracy Notes** | Analyst correctly identified that there was nothing relating to Nashville -- but it's searching accounts rather than facilities. onboarding@flagler.com does not have facilities linked to it, but the analyst is looking at accounts.  This behaviour needs to be verified. |

---

**Prompt:** "Get me Google Ads data from January 2020"

| Field | Response                                                                                                                                                                 |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Output Response** | The analyst correctly warns that there is no data available for that date range and gives logical reasons as to why that might be.                                       |
| **Expected Response** | Should warn that data may not be available for that date range (data freshness depends on sync history). Should still attempt the query or clearly state no data exists. |
| **Accurate? (Yes/No)** | Yes                                                                                                                                                                      |
| **Inaccuracy Notes** |                                                                                                                                                                          |

---

> **ClickUp Ticket:** After completing all Ambiguous & Edge Case prompts above, create one ticket in the **AI Analyst** project summarizing all findings from this section.

---

## 9. Multi-Turn Conversation Flows

> **What to verify:** The analyst maintains context across multiple messages, builds on prior responses, and transitions smoothly between data fetching and knowledge-based answers.

### Flow A: Discovery to Data to Recommendation

Test this as one continuous conversation:

**Step 1 Prompt:** "What facilities do I have?"

| Field | Response                                                       |
|---|----------------------------------------------------------------|
| **Output Response** | The analyst listed Google Ads Accounts and Meta Ads Accounts.  |
| **Expected Response** | Should return list of facilities from account discovery.       |
| **Accurate? (Yes/No)** |                                                                |
| **Inaccuracy Notes** |                                                                |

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
