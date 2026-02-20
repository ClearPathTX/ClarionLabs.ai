# AI Analyst Test Suite - 100 Questions with Verified Answers

> **Generated:** 2026-02-13
> **Data Source:** Production database (`clarion_postgres`) queried directly via SQL
> **Purpose:** Validate that the AI Analyst returns correct, data-backed answers
> **Date range of data:** Google Ads: 2022-06-03 to 2026-02-12 | Meta Ads: 2025-08-03 to 2026-02-12 | Calls: 2025-01-27 to 2026-02-13 | CRM: 2022-06-10 to 2026-02-13

---

## Section 1: Google Ads Campaign Performance (Questions 1-20)

### Q1: How many Google Ads campaigns do we have data for in total?
**Expected Answer:** 64 distinct campaigns across all time, with data spanning from June 2022 to February 2026.

---

### Q2: What is the total Google Ads spend across all campaigns, all time?
**Expected Answer:** $4,933,994.80 total spend across all campaigns.

---

### Q3: How many total clicks have our Google Ads campaigns generated all time?
**Expected Answer:** 362,186 total clicks across all campaigns.

---

### Q4: How many total impressions have our Google Ads campaigns generated all time?
**Expected Answer:** 8,211,342 total impressions across all campaigns.

---

### Q5: How many total conversions have our Google Ads campaigns generated all time?1
**Expected Answer:** 15,952.18 total conversions across all campaigns.

---

### Q6: Which campaign has the highest total spend of all time?
**Expected Answer:** Golden Road Recovery | CPTS (Campaign ID: 20941867162) 2ss1with $1,006,255.01 in total spend. It generated 27,363 clicks and 1,611 conversions.

---

### Q7: Which campaign has the second highest total spend of all time?
**Expected Answer:** Flagler - NonBranded (Campaign ID: 22433802200) with $999,790.77 in total spend. It generated 47,631 clicks and 315 conversions.

---

### Q8: Which campaign has the most conversions of all time?
**Expected Answer:** VP- 12 Step (Campaign ID: 21188466939) with 11,219.70 conversions at a total cost of $468,788.43 (CPA of $41.78).

---

### Q9: What are the top 5 campaigns by total spend?
**Expected Answer:**
1. Golden Road Recovery | CPTS - $1,006,255.01
2. Flagler - NonBranded - $999,790.77
3. VP- 12 Step - $468,788.43 (note: this is 3rd by spend but 1st by conversions)
4. SA - Non Branded - V1 - $342,184.14
5. Magnified AA Campaign - $262,874.75

---

### Q10: Which campaign has the worst (highest) cost per acquisition, with at least 5 conversions?
**Expected Answer:** Kratom NB with a CPA of $5,694.06 (10 conversions at $56,940.55 total spend).

---

### Q11: What are the top 5 worst campaigns by CPA (minimum 5 conversions)?
**Expected Answer:**
1. Kratom NB - CPA $5,694.06 (10 conv, $56,940.55 cost)
2. SA - Non Branded - V1 - CPA $5,264.37 (65 conv, $342,184.14 cost)
3. Flagler - NonBranded - CPA $3,173.94 (315 conv, $999,790.77 cost)
4. FHW EPM - CPA $2,840.33 (13 conv, $36,924.26 cost)
5. MAG BLASTER v2 - CPA $2,043.45 (39 conv, $79,694.37 cost)

---

### Q12: What is the best (lowest) CPA campaign with significant volume?
**Expected Answer:** VP- 12 Step with a CPA of $41.78 (11,219.70 conversions, $468,788.43 spend). This campaign drives the most efficient conversions in the account.

---

### Q13: How many campaigns are currently active (data in the last 7 days)?
**Expected Answer:** 4 campaigns had data in the last 7 days (as of 2026-02-12):
1. Competitor Campaign (PAUSED status) - $6,400.07 spend
2. Compare (ENABLED) - $1,051.43 spend
3. _CPTS_Search_Website_Leads (PAUSED) - $837.38 spend
4. Wellness Haven | Leads-Search - CPTS (PAUSED) - $334.60 spend

---

### Q14: How many campaigns were running in the last 30 days and what was the total spend?
**Expected Answer:** 9 campaigns were active in the last 30 days (from max date 2026-02-12), with a combined spend of $272,887.25, generating 26,640 clicks and approximately 1,991 conversions.

---

### Q15: What are the top spending campaigns in the last 30 days?
**Expected Answer:**
1. SA - Non Branded - V1 - $76,258.92 (3,671 clicks, 8 conv)
2. Flagler - NonBranded - $75,986.29 (3,437 clicks, 4 conv)
3. VP- 12 Step - $70,838.70 (16,559 clicks, ~1,948 conv)
4. Competitor Campaign - $19,369.53 (761 clicks, 19 conv)
5. Kratom NB - $11,931.36 (1,549 clicks, 1 conv)

---

### Q16: What types of campaigns do we run?
**Expected Answer:** Two campaign types:
- SEARCH: 61 campaigns, $4,923,182.20 total spend (99.8% of budget)
- PERFORMANCE_MAX: 3 campaigns, $10,812.60 total spend (0.2% of budget)

---

### Q17: What was the date range for the Golden Road Recovery | CPTS campaign?
**Expected Answer:** January 15, 2024 to June 24, 2025 (374 days of data).

---

### Q18: What was the date range for the VP- 12 Step campaign?
**Expected Answer:** November 3, 2025 to January 28, 2026 (71 days of data).

---

### Q19: How does the Flagler campaign compare to the Flagler - NonBranded campaign?
**Expected Answer:**
- **Flagler:** $214,090.25 spend, 433 conversions, CPA $494.43
- **Flagler - NonBranded:** $999,790.77 spend, 315 conversions, CPA $3,173.94
The Flagler branded campaign is significantly more efficient, with 6.4x lower CPA despite having more conversions.

---

### Q20: What is the Wellness Haven campaign's performance?
**Expected Answer:** Wellness Haven | Leads-Search - CPTS spent $203,796.17 total with 267.50 conversions at a CPA of $761.85. In the last 30 days it spent $3,013.17 with 0 conversions.

---

## Section 2: Keyword Performance (Questions 21-40)

### Q21: How many unique keywords are being tracked?
**Expected Answer:** 3,619 unique keywords across 421,188 rows of performance data.

---

### Q22: What is the total spend across all keywords?
**Expected Answer:** $4,784,272.44 total keyword spend.

---

### Q23: Which keyword has the most conversions?
**Expected Answer:** [AA meetings near me] (BROAD match) in the VP- 12 Step campaign with 3,429.23 conversions at $125,782.01 spend (CPA: $36.68, average Quality Score: 3.4).

---

### Q24: What are the top 5 keywords by conversions?
**Expected Answer:**
1. [AA meetings near me] (BROAD) - VP- 12 Step: 3,429.23 conv, $125,782.01 cost, CPA $36.68
2. [Alcoholics Anonymous] (BROAD) - VP- 12 Step: 2,723.46 conv, $111,757.27 cost, CPA $41.03
3. [Na meetings near me] (BROAD) - VP- 12 Step: 947.53 conv, $40,129.38 cost, CPA $42.35
4. [NA meetings] (BROAD) - VP- 12 Step: 805.57 conv, $28,177.77 cost, CPA $34.98
5. [NA] (BROAD) - VP- 12 Step: 751.40 conv, $24,333.93 cost, CPA $32.38

---

### Q25: Which match type performs best by conversions?
**Expected Answer:** BROAD match dominates with 14,850.66 conversions ($2,056,936.39 spend), followed by PHRASE with 2,604.66 conversions ($1,666,276.30 spend), and EXACT with 828.35 conversions ($1,061,059.75 spend).

---

### Q26: Which match type has the most keywords?
**Expected Answer:** EXACT match has the most keywords at 2,536, followed by PHRASE at 1,443, and BROAD at 1,393.

---

### Q27: What is the spend breakdown by match type?
**Expected Answer:**
- BROAD: $2,056,936.39 (43% of total keyword spend)
- PHRASE: $1,666,276.30 (35%)
- EXACT: $1,061,059.75 (22%)

---

### Q28: Which keywords are wasting the most money (zero conversions, highest spend)?
**Expected Answer:** Top 5 money-wasting keywords:
1. [alcohol treatment] (EXACT) - Flagler - NonBranded: 949 clicks, $13,856.28 wasted
2. [alcohol rehab centers near me] (EXACT) - Flagler - NonBranded: 186 clicks, $9,897.44 wasted
3. [inpatient treatment facilities] (EXACT) - Flagler - NonBranded: 355 clicks, $6,915.38 wasted
4. [Inpatient addiction Center] (PHRASE) - Flagler - NonBranded: 138 clicks, $6,317.95 wasted
5. [detox facilities near me] (EXACT) - Flagler - NonBranded: 91 clicks, $4,743.20 wasted

---

### Q29: Which campaign has the most keywords wasting money?
**Expected Answer:** Flagler - NonBranded dominates the wasted spend list, with at least 9 of the top 15 zero-conversion keywords belonging to this campaign. SA - Non Branded - V1 is the second biggest offender.

---

### Q30: What is the average quality score for the top converting keyword?
**Expected Answer:** [AA meetings near me] has an average Quality Score of 3.4, which is below average (Google considers 5-6 average). Despite the low QS, it's the highest converting keyword.

---

### Q31: What is the quality score distribution across all keywords?
**Expected Answer:**
- QS 0: 1,275 keywords (largest group — likely not enough data)
- QS 1: 93 keywords
- QS 2: 68 keywords
- QS 3: 210 keywords
- QS 4: 78 keywords
- QS 5: 191 keywords
- QS 6: 72 keywords
- QS 7: 124 keywords
- QS 8: 41 keywords
- QS 9: 1 keyword
- QS 10: 13 keywords

---

### Q32: How many keywords have a quality score of 7 or above?
**Expected Answer:** 179 keywords (124 with QS 7 + 41 with QS 8 + 1 with QS 9 + 13 with QS 10).

---

### Q33: What is the CPA difference between the best and worst performing keyword (with conversions)?
**Expected Answer:** Best: [NA] (BROAD) at $32.38 CPA. Among the top converters, [aa] (BROAD) has the highest CPA at $67.35. That's roughly a 2x difference even among the best keywords.

---

### Q34: What keyword has the lowest CPA among top converters?
**Expected Answer:** [NA] (BROAD) in VP- 12 Step with a CPA of $32.38 (751.40 conversions, $24,333.93 spend).

---

### Q35: Which keyword has the best quality score among top converters?
**Expected Answer:** [alcohol services] (BROAD) in VP- 12 Step has the highest quality score of 7.0 among top converters, with 201.66 conversions and a CPA of $47.50.

---

### Q36: How much total spend has gone to keywords with zero conversions?
**Expected Answer:** The top 15 zero-conversion keywords alone account for over $69,000 in wasted spend. The full list of zero-conversion keywords in the Flagler - NonBranded and SA - Non Branded - V1 campaigns represents significant waste.

---

### Q37: Are "near me" keywords more effective?
**Expected Answer:** Yes. Among top converters: [AA meetings near me] (3,429 conv, CPA $36.68), [Na meetings near me] (948 conv, CPA $42.35), and [Narcotics anonymous meetings near me] (526 conv, CPA $35.32) all perform well. However, the zero-conversion list also includes "near me" keywords in non-12-step campaigns like [detox facilities near me] and [alcohol rehab centers near me] in Flagler campaigns.

---

### Q38: What is the total number of clicks across all keywords?
**Expected Answer:** 421,118 total clicks across all keyword performance data.

---

### Q39: What is the average CTR by match type?
**Expected Answer:**
- BROAD: 0.0260 (2.60%)
- PHRASE: 0.0264 (2.64%)
- EXACT: 0.0196 (1.96%)
PHRASE match has the slightly highest CTR, while EXACT match has the lowest.

---

### Q40: How much did the [Alcoholics Anonymous] keyword spend?
**Expected Answer:** [Alcoholics Anonymous] (BROAD) in VP- 12 Step spent $111,757.27 generating 25,472 clicks and 2,723.46 conversions with a CPA of $41.03 and average QS of 2.8.

---

## Section 3: Call Tracking Data (Questions 41-55)

### Q41: How many total calls are in the system?
**Expected Answer:** 73,033 total calls in the call_level_data table.

---

### Q42: How many unique callers have we received?
**Expected Answer:** 14,523 unique callers (by phone number).

---

### Q43: What is the date range for call data?
**Expected Answer:** January 27, 2025 to February 13, 2026 (approximately 12.5 months of data).

---

### Q44: What is the average call duration?
**Expected Answer:** 60.8 seconds average across all calls.

---

### Q45: What is the most common call outcome?
**Expected Answer:** "answered" with 41,473 calls (56.8% of all calls), with an average duration of 102.2 seconds.

---

### Q46: What are all the call outcomes and their counts?
**Expected Answer:**
1. answered: 41,473 calls (avg 102.2s)
2. completed: 10,760 calls (avg 0.0s)
3. delivered: 8,184 calls (avg 0.0s)
4. no answer: 5,307 calls (avg 34.7s)
5. undelivered: 2,314 calls
6. hangup: 1,888 calls (avg 4.3s)
7. received: 1,558 calls
8. busy: 1,123 calls (avg 8.8s)
9. sent: 310 calls
10. failed: 59 calls
Plus minor categories: unreachable (30), unsent (11), canceled (10), queued (4), in progress (2)

---

### Q47: Which state generates the most calls?
**Expected Answer:** California (CA) with 9,068 calls and an average duration of 86.1 seconds.

---

### Q48: What are the top 5 states by call volume?
**Expected Answer:**
1. CA: 9,068 calls (avg 86.1s)
2. FL: 5,711 calls (avg 66.8s)
3. TX: 5,370 calls (avg 58.8s)
4. NY: 3,787 calls (avg 68.1s)
5. AL: 2,560 calls (avg 64.5s)

---

### Q49: How many different states do calls come from?
**Expected Answer:** 70 different states/regions are represented in the call data.

---

### Q50: Which state has the longest average call duration?
**Expected Answer:** Among the top 15 states by volume, California (CA) has the longest average call duration at 86.1 seconds, followed by Illinois (IL) at 68.8 seconds and Georgia (GA) at 68.7 seconds.

---

### Q51: Which state has the shortest average call duration among top states?
**Expected Answer:** Tennessee (TN) has the shortest average duration at 43.7 seconds among the top 15 states by volume.

---

### Q52: How many calls are associated with campaigns?
**Expected Answer:** Calls are linked to 31 different campaigns. The top campaign by call volume is Wellness Haven | Leads-Search - CPTS (Campaign 22396777377) with 234 calls.

---

### Q53: Which campaign generates the most calls?
**Expected Answer:** Wellness Haven | Leads-Search - CPTS with 234 calls and the longest average duration at 351.3 seconds (almost 6 minutes per call).

---

### Q54: Which campaign has the longest average call duration?
**Expected Answer:** Compare campaign with an average call duration of 537.4 seconds (nearly 9 minutes), though it only has 12 calls. Among higher-volume campaigns, ForwardRecovery|CPTS | Search Campaign has 406.8 seconds average across 29 calls.

---

### Q55: How many hangup calls do we get?
**Expected Answer:** 1,888 hangup calls with an average duration of just 4.3 seconds.

---

## Section 4: CRM & Lead Data (Questions 56-70)

### Q56: How many total leads are in the CRM?
**Expected Answer:** 63,532 total leads (excluding deleted records).

---

### Q57: How many leads have been admitted?
**Expected Answer:** 807 leads have been admitted.

---

### Q58: What is the overall admission rate?
**Expected Answer:** 1.27% (807 admitted out of 63,532 total leads).

---

### Q59: How many leads have been VOB verified?
**Expected Answer:** 1,926 leads have been VOB verified.

---

### Q60: What is the most common lead status?
**Expected Answer:** "State Insurance/Medicaid/Medicare/No Insurance" with 29,444 leads (46.3% of all leads). This indicates nearly half of all leads are filtered out due to insurance issues.

---

### Q61: What are the top 5 lead statuses?
**Expected Answer:**
1. State Insurance/Medicaid/Medicare/No Insurance: 29,444
2. Not Seeking Substance Abuse/Wrong Number: 9,908
3. Needs Follow Up - Insurance: 3,301
4. New Lead: 2,854
5. Long Term Follow Up: 2,630

---

### Q62: How many leads are in "Admitted" status?
**Expected Answer:** 774 leads have the "Admitted" status. (Note: 807 have the admitted boolean flag set to true, slightly higher due to data reconciliation.)

---

### Q63: Which campaign generates the most leads?
**Expected Answer:** Wellness Haven | Leads-Search - CPTS with 193 leads, 8 admitted (4.1% admission rate), and 10 VOB verified.

---

### Q64: What are the top 5 campaigns by lead count?
**Expected Answer:**
1. Wellness Haven | Leads-Search - CPTS: 193 leads (8 admitted, 4.1%)
2. _CPTS | Search | Residential & Inpatient Rehab | US | mCPC: 97 leads (3 admitted, 3.1%)
3. Campaign 20941867162 (Golden Road): 95 leads (0 admitted)
4. Competitor Campaign: 63 leads (1 admitted, 1.6%)
5. Campaign 22396777377 (Wellness Haven): 36 leads (0 admitted)

---

### Q65: Which campaign has the best admission rate (with at least 5 leads)?
**Expected Answer:** CPTS | Search Campaign with 16.7% admission rate (1 admitted out of 6 leads) — though sample size is small. Among larger campaigns, Wellness Haven | Leads-Search - CPTS at 4.1% (8/193) and ForwardRecovery|CPTS | Search Campaign at 3.6% (1/28) are the best.

---

### Q66: What is the top lead source?
**Expected Answer:** TTH with 15,965 leads, followed by MM - GOOGLE ADS with 4,436 leads.

---

### Q67: What are the top 5 lead sources?
**Expected Answer:**
1. TTH: 15,965 leads
2. MM - GOOGLE ADS: 4,436 leads
3. Quest2Recovery LP: 3,660 leads
4. Direct Callback Number: 2,830 leads
5. Pathways - Google Ads: 2,566 leads

---

### Q68: How many leads have "Do Not Call" status?
**Expected Answer:** 284 leads are marked as "Do Not Call."

---

### Q69: How many leads are duplicates?
**Expected Answer:** 850 leads are marked as "Duplicate Call."

---

### Q70: How many leads are currently in "New Lead" status?
**Expected Answer:** 2,854 leads are in "New Lead" status, indicating they haven't been contacted yet.

---

## Section 5: Search Term Performance (Questions 71-85)

### Q71: How many unique search terms have been tracked?
**Expected Answer:** 524,239 unique search terms.

---

### Q72: What is the total spend on search terms?
**Expected Answer:** $3,835,055.67 total cost across all search term data.

---

### Q73: What is the top converting search term?
**Expected Answer:** "aa meetings near me" in the VP- 12 Step campaign with 1,982.08 conversions, 25,165 clicks, and $95,845.07 in cost.

---

### Q74: What are the top 5 search terms by conversions?
**Expected Answer:**
1. "aa meetings near me" (VP- 12 Step): 1,982.08 conv, $95,845.07 cost
2. "alcoholics anonymous" (VP- 12 Step): 814.37 conv, $40,157.96 cost
3. "na meetings near me" (VP- 12 Step): 674.31 conv, $26,759.34 cost
4. "aa meetings" (VP- 12 Step): 405.83 conv, $19,299.34 cost
5. "aa meeting near me" (VP- 12 Step): 287.17 conv, $12,947.41 cost

---

### Q75: What search terms waste the most money (zero conversions)?
**Expected Answer:** Top 5 wasted search terms:
1. "alcohol rehab near me" (SA - Non Branded - V1): 58 clicks, $3,509.12 wasted
2. "rehabs near me" (Flagler - NonBranded): 66 clicks, $3,411.79 wasted
3. "alcohol detox near me" (Flagler - NonBranded): 22 clicks, $2,126.09 wasted
4. "7 oh withdrawal" (Kratom NB): 336 clicks, $2,003.31 wasted
5. "na meetings" (Flagler): 229 clicks, $1,966.84 wasted

---

### Q76: How many total conversions came from search terms?
**Expected Answer:** 22,436.25 total conversions from search term data.

---

### Q77: What is the total clicks from search terms?
**Expected Answer:** 379,307 total clicks from search term data.

---

### Q78: What is the total impressions from search terms?
**Expected Answer:** 7,371,829 total impressions from search term data.

---

### Q79: Is "aa org" a good search term?
**Expected Answer:** Yes. "aa org" in VP- 12 Step generated 171.33 conversions from just 693 clicks at $7,582.01 cost. "aa org meetings" also performed well with 130.17 conversions from 587 clicks at $4,808.77.

---

### Q80: What search terms related to "near me" are wasting money?
**Expected Answer:** Several "near me" terms in non-12-step campaigns generate zero conversions:
- "alcohol rehab near me" (SA - Non Branded - V1): $3,509.12 wasted
- "rehabs near me" (Flagler - NonBranded): $3,411.79 wasted
- "alcohol detox near me" (Flagler - NonBranded): $2,126.09 wasted
- "detox near me" (Flagler - NonBranded): $1,781.88 wasted
- "drug rehab near me" (Wellness Haven): $1,684.53 wasted

---

### Q81: What is the "7 oh withdrawal" search term about?
**Expected Answer:** "7 oh withdrawal" is a kratom-related search term appearing in the Kratom NB campaign. It generated 336 clicks but $2,003.31 in cost with zero conversions. This appears to be an irrelevant/low-intent search term wasting budget.

---

### Q82: Which search terms mention "al anon" or "alanon"?
**Expected Answer:** "al anon meetings near me" in VP- 12 Step generated 89 conversions from 1,501 clicks at $4,455.42. The keyword [alanon meeting near me] (BROAD) also generated 206.67 conversions.

---

### Q83: What is the most expensive search term with zero conversions?
**Expected Answer:** "alcohol rehab near me" in SA - Non Branded - V1 at $3,509.12 with 58 clicks and zero conversions.

---

### Q84: How does "rehab centers near me" perform?
**Expected Answer:** "rehab centers near me" in _CPTS_Search_Website_Leads generated 139 clicks at $1,697.63 with zero conversions - a wasted spend search term.

---

### Q85: What search terms contain "california" or reference specific locations?
**Expected Answer:** "california recovery center" in Flagler - NonBranded generated 32 clicks at $1,380.83 with zero conversions. This appears to be a geographic mismatch (Flagler is Florida-based).

---

## Section 6: Meta (Facebook/Instagram) Ads (Questions 86-95)

### Q86: How many Meta Ads accounts are connected?
**Expected Answer:** 21 Meta Ads accounts including: Flagler Health, Golden Road Recovery, LA Wellness Haven, Quest Behavioral Health, New Beginnings, Stone River, Crossroads, Cliffside, Forward Recovery, Spark to Recovery, Maple Moon, Peak Path Health, and others.

---

### Q87: Which Meta Ads account has the highest spend?
**Expected Answer:** Flagler Health (Account ID: 2015927855912915) with $74,032.54 total spend, 2,893,766 impressions, 59,778 clicks, and 2,635,647 reach. Data from November 16, 2025 to February 12, 2026.

---

### Q88: What are the top 5 Meta Ads accounts by spend?
**Expected Answer:**
1. Flagler Health: $74,032.54 (2.9M impr, 59.8K clicks)
2. Golden Road Recovery: $44,985.77 (990K impr, 24.9K clicks)
3. LA Wellness Haven: $27,135.68 (1.2M impr, 19.7K clicks)
4. Quest Behavioral Health: $19,218.54 (502K impr, 13.8K clicks)
5. New Beginnings: $13,958.87 (628K impr, 12.1K clicks)

---

### Q89: What is the total Meta Ads spend across all accounts?
**Expected Answer:** Approximately $227,590 total Meta Ads spend across all 16 accounts with insights data.

---

### Q90: Which Meta campaign has the highest spend?
**Expected Answer:** "IF | Admits | 11.6.25 | ClearPath" for Flagler Health with $70,877.56 spend, 43,148 clicks, and 2,316,544 impressions. Objective: OUTCOME_LEADS, Status: ACTIVE.

---

### Q91: What demographic spends the most on Meta Ads?
**Expected Answer:** Females aged 45-54 have the highest spend at $40,703.22 (1,177,239 impressions, 26,681 clicks), followed by females 35-44 at $35,866.48 and males 45-54 at $27,549.54.

---

### Q92: Which age group gets the most Meta Ad spend?
**Expected Answer:** The 45-54 age group gets the most spend at $68,252.76 combined (female: $40,703.22 + male: $27,549.54), followed by 35-44 at $59,842.97, then 55-64 at $45,346.60.

---

### Q93: Which gender gets more Meta Ad spend?
**Expected Answer:** Females receive significantly more spend: the top female demographics total approximately $130,663 vs approximately $94,674 for males. The 45-54 female segment alone ($40,703) exceeds the 45-54 male segment ($27,550).

---

### Q94: What is the most common Meta campaign objective?
**Expected Answer:** OUTCOME_LEADS is the dominant objective. Nearly all top-spending campaigns use this objective, with one exception: Flagler Health's "LC | Assessments | 12.18.25" campaign uses OUTCOME_TRAFFIC ($3,154.98 spend).

---

### Q95: Which Meta Ads account has the most recent data?
**Expected Answer:** Several accounts have data through February 12, 2026: Flagler Health, Golden Road Recovery, LA Wellness Haven, Quest Behavioral Health, New Beginnings, Peak Path Health, Spark to Recovery, Laguna, Fort Worth Wellness Center, and Wellness Recovery NJ.

---

## Section 7: Conversion Actions & Cross-Platform (Questions 96-100)

### Q96: What are the top conversion actions tracked?
**Expected Answer:**
1. Call Tracking Lead (PHONE_CALL_LEAD): 29,296.33 conversions
2. Calls from ads (PHONE_CALL_LEAD): 19,175.99 conversions
3. Flagler Landing Page Call (CONTACT): 9,954.00 conversions
4. Medicaid Calls (DEFAULT): 7,510.89 conversions
5. NFSI (QUALIFIED_LEAD): 4,907.00 conversions

---

### Q97: What types of conversion actions are most common?
**Expected Answer:** PHONE_CALL_LEAD conversions dominate with Call Tracking Lead (29,296) and Calls from ads (19,176). QUALIFIED_LEAD actions include NFSI (4,907), Onsite VOB Upload (4,215), and VOB (1,705). CONTACT includes Flagler Landing Page Call (9,954) and lp_chat_widget (1,258).

---

### Q98: How does Google Ads compare to Meta Ads on total spend?
**Expected Answer:**
- **Google Ads:** $4,933,994.80 total spend (data since June 2022)
- **Meta Ads:** ~$227,590 total spend (data since August 2025)
Google Ads has ~21.7x the total spend, though Meta has a much shorter history. Both platforms are actively running campaigns.

---

### Q99: How many total leads and calls are in the system across all platforms?
**Expected Answer:**
- **CRM Leads:** 63,532 total leads (807 admitted, 1,926 VOB verified)
- **Call Records:** 73,033 total calls (14,523 unique callers)
- **Admission rate:** 1.27%

---

### Q100: What is the overall picture of marketing performance?
**Expected Answer:** Across all platforms:
- **64 Google Ads campaigns** with $4.93M spent, 362K clicks, 15,952 conversions
- **21 Meta Ads accounts** with ~$228K spent, 163K+ clicks across 16 active accounts
- **73,033 calls** tracked from 14,523 unique callers across 70 states
- **63,532 CRM leads** with 807 admissions (1.27% admission rate)
- **VP- 12 Step** is the most efficient Google campaign (CPA $41.78)
- **Flagler Health** is the top Meta account ($74K spend)
- **California** generates the most calls (9,068)
- Nearly half of leads (46%) are filtered out due to insurance issues
- Top conversion driver: "aa meetings near me" search term with 1,982 conversions
