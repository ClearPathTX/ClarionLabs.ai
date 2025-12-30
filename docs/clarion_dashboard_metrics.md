# Clarion Meta Ads Dashboard Metrics

## Overview

This document outlines the key metrics and visualizations for the Meta Ads performance dashboard. These metrics are for business monitoring and decision-making, separate from the data used for Clarion AI training.

---

## Executive KPIs

These are the top-level numbers displayed prominently at the top of the dashboard.

| Metric | Description | Visualization |
|--------|-------------|---------------|
| Total Spend | Total amount spent in period | Big number with trend arrow |
| Total Leads | Total lead conversions | Big number with trend arrow |
| Cost Per Lead | Spend ÷ Leads | Big number with trend arrow |
| Active Campaigns | Count of running campaigns | Simple count |
| Active Ads | Count of running ads | Simple count |

**Trend Comparison:** Compare to previous period (e.g., this week vs last week)

---

## Conversion Funnel

Shows the user journey from impression to conversion.

```
Impressions (2.1M)
      ↓
   Clicks (89K)        CTR: 4.2%
      ↓
Landing Page Views (52K)    LPV Rate: 58%
      ↓
   Leads (1,245)       Conversion Rate: 2.4%
```

| Stage | Metric | Calculated Rate |
|-------|--------|-----------------|
| Top | Impressions | - |
| | Reach | - |
| Middle | Clicks | CTR = Clicks ÷ Impressions |
| | Landing Page Views | LPV Rate = LPV ÷ Clicks |
| Bottom | Leads | Lead Rate = Leads ÷ LPV |

**Visualization:** Funnel chart or vertical bar chart

---

## Trend Charts

### Daily/Weekly Performance

| Metric | Chart Type | Purpose |
|--------|------------|---------|
| Leads over time | Line chart | Volume trend |
| CPL over time | Line chart | Efficiency trend |
| Spend over time | Line chart | Budget pacing |
| Combined view | Multi-line chart | Correlation analysis |

**Time Ranges:**
- Last 7 days (daily)
- Last 30 days (daily)
- Last 12 weeks (weekly)
- Last 12 months (monthly)

### Day of Week Analysis

| Day | Leads | CPL | Spend |
|-----|-------|-----|-------|
| Monday | 185 | $34 | $6,290 |
| Tuesday | 192 | $32 | $6,144 |
| ... | ... | ... | ... |

**Visualization:** Bar chart showing performance by day of week

---

## Campaign Performance

### Campaign Comparison Table

| Campaign | Spend | Leads | CPL | CTR | Status |
|----------|-------|-------|-----|-----|--------|
| Lead Gen - California | $12,500 | 380 | $32.89 | 4.5% | Active |
| Lead Gen - Texas | $8,200 | 215 | $38.14 | 3.8% | Active |
| Awareness - National | $5,000 | 45 | $111.11 | 2.1% | Active |

### Campaign Visualizations

| View | Chart Type |
|------|------------|
| Spend by Campaign | Horizontal bar chart |
| Leads by Campaign | Horizontal bar chart |
| CPL by Campaign | Horizontal bar chart (sorted low→high) |

---

## Top & Bottom Performers

### Top 10 Ads by Leads

| Ad Name | Campaign | Leads | CPL | Spend | CTR |
|---------|----------|-------|-----|-------|-----|
| Hope Headline - Family v2 | CA Lead Gen | 45 | $28.50 | $1,282 | 5.2% |
| Recovery Journey - Video | TX Lead Gen | 38 | $31.20 | $1,186 | 4.8% |
| ... | ... | ... | ... | ... | ... |

### Top 10 Ads by Efficiency (Lowest CPL)

*Filter: Minimum 10 leads to ensure statistical significance*

| Ad Name | Campaign | CPL | Leads | Spend |
|---------|----------|-----|-------|-------|
| Hope Headline - Family v2 | CA Lead Gen | $28.50 | 45 | $1,282 |
| ... | ... | ... | ... | ... |

### Bottom 10 Ads by Efficiency (Highest CPL)

*Filter: Minimum $500 spend to ensure fair comparison*

| Ad Name | Campaign | CPL | Leads | Spend |
|---------|----------|-----|-------|-------|
| Clinical Image - CTA Test | TX Lead Gen | $85.00 | 8 | $680 |
| ... | ... | ... | ... | ... |

---

## Demographic Performance

### By Age Group

| Age | Leads | CPL | Spend | % of Total Leads |
|-----|-------|-----|-------|------------------|
| 18-24 | 89 | $52.00 | $4,628 | 7% |
| 25-34 | 312 | $28.50 | $8,892 | 25% |
| 35-44 | 385 | $31.00 | $11,935 | 31% |
| 45-54 | 268 | $38.00 | $10,184 | 22% |
| 55-64 | 142 | $48.00 | $6,816 | 11% |
| 65+ | 49 | $62.00 | $3,038 | 4% |

**Visualization:** Bar chart with CPL on primary axis, leads as bar width or secondary metric

### By Gender

| Gender | Leads | CPL | Spend | % of Total |
|--------|-------|-----|-------|------------|
| Female | 845 | $32.00 | $27,040 | 68% |
| Male | 400 | $42.00 | $16,800 | 32% |

**Visualization:** Bar chart or pie chart

### Age × Gender Heatmap

Shows CPL across age and gender combinations. Green = low CPL (good), Red = high CPL (poor).

|        | Male | Female |
|--------|------|--------|
| 18-24  | $58  | $48    |
| 25-34  | $35  | $25 🟢 |
| 35-44  | $38  | $28 🟢 |
| 45-54  | $48  | $35    |
| 55-64  | $55  | $45    |
| 65+    | $72  | $58    |

**Visualization:** Heatmap with color gradient

---

## Creative Performance

### By CTA Type

| CTA | Leads | CPL | CTR | Usage Count |
|-----|-------|-----|-----|-------------|
| CALL_NOW | 520 | $30.50 | 4.8% | 45 ads |
| LEARN_MORE | 380 | $38.00 | 3.9% | 62 ads |
| SIGN_UP | 245 | $42.00 | 3.2% | 28 ads |
| CONTACT_US | 100 | $55.00 | 2.8% | 12 ads |

**Visualization:** Bar chart sorted by CPL

### By Landing Page

| Landing Page | Leads | CPL | LPV | Conversion Rate |
|--------------|-------|-----|-----|-----------------|
| /get-help | 680 | $32.00 | 28,500 | 2.4% |
| /free-assessment | 420 | $35.00 | 15,200 | 2.8% |
| /call-now | 145 | $45.00 | 4,800 | 3.0% |

---

## Quality Signals

### Quality Ranking Distribution

| Ranking | Ad Count | % of Ads |
|---------|----------|----------|
| Above Average | 42 | 33% |
| Average | 58 | 46% |
| Below Average (35%) | 18 | 14% |
| Below Average (20%) | 7 | 6% |
| Below Average (10%) | 2 | 1% |

**Visualization:** Pie chart or donut chart

### Problem Ads Alert

Ads with BELOW_AVERAGE rankings that need attention:

| Ad Name | Quality | Engagement | Conversion | Spend | Action |
|---------|---------|------------|------------|-------|--------|
| Clinical Test v3 | Below 20% | Below 35% | Average | $850 | Review |
| Generic CTA v1 | Average | Below 20% | Below 35% | $620 | Review |

---

## Targeting Performance

### By Interest

| Interest | Leads | CPL | Spend |
|----------|-------|-----|-------|
| Mental health | 520 | $30.00 | $15,600 |
| Self-help | 380 | $33.00 | $12,540 |
| Psychology | 245 | $38.00 | $9,310 |
| Wellness | 100 | $52.00 | $5,200 |

**Visualization:** Horizontal bar chart sorted by CPL

### By Location (State/Region)

| State | Leads | CPL | Spend |
|-------|-------|-----|-------|
| California | 380 | $32.00 | $12,160 |
| Texas | 285 | $36.00 | $10,260 |
| Florida | 195 | $38.00 | $7,410 |
| New York | 142 | $42.00 | $5,964 |

**Visualization:** Map with color gradient or bar chart

### By Audience Type

| Audience Type | Leads | CPL | Spend |
|---------------|-------|-----|-------|
| Interest-based | 680 | $35.00 | $23,800 |
| Lookalike | 320 | $28.00 | $8,960 |
| Retargeting | 245 | $22.00 | $5,390 |

---

## Video Performance

*Only applicable if running video ads*

### Video Completion Funnel

| Stage | Views | % of Plays |
|-------|-------|------------|
| Video Plays | 85,000 | 100% |
| 25% Watched | 52,000 | 61% |
| 50% Watched | 38,000 | 45% |
| 75% Watched | 28,000 | 33% |
| 100% Watched | 18,000 | 21% |
| ThruPlay (15s+) | 42,000 | 49% |

**Visualization:** Funnel chart

### Video Metrics by Ad

| Video Ad | ThruPlay Rate | Avg Watch Time | Cost/ThruPlay | Leads |
|----------|---------------|----------------|---------------|-------|
| Recovery Journey | 52% | 18.5s | $0.45 | 38 |
| Hope Story | 48% | 15.2s | $0.52 | 29 |
| Family Testimonial | 61% | 22.3s | $0.38 | 45 |

---

## Dashboard Filters

| Filter | Options | Purpose |
|--------|---------|---------|
| Date Range | Last 7/30/90 days, Custom | Time period selection |
| Campaign | All, Specific campaign | Drill down |
| Ad Set | All, Specific ad set | Drill down |
| Status | Active only, All | Focus on running ads |
| Min Spend | $0, $100, $500, $1000 | Filter low-data ads |
| Min Leads | 0, 5, 10, 20 | Statistical significance |

---

## Dashboard Pages Summary

### Page 1: Executive Summary
- KPI cards (Spend, Leads, CPL, Active Ads)
- Leads & CPL trend line (30 days)
- Conversion funnel
- Top 5 campaigns by leads

### Page 2: Campaign & Ad Performance
- Campaign comparison table
- Top 10 ads by leads
- Top 10 ads by efficiency
- Problem ads (below average quality)

### Page 3: Audience Analysis
- Performance by age group
- Performance by gender
- Age × Gender heatmap
- Performance by interest
- Performance by location

### Page 4: Creative Analysis
- Performance by CTA type
- Performance by landing page
- Quality ranking distribution
- Video performance (if applicable)

---

## Metric Definitions

| Metric | Formula | Notes |
|--------|---------|-------|
| CTR | Clicks ÷ Impressions × 100 | Click-through rate |
| CPL | Spend ÷ Leads | Cost per lead |
| CPC | Spend ÷ Clicks | Cost per click |
| CPM | Spend ÷ Impressions × 1000 | Cost per 1000 impressions |
| LPV Rate | Landing Page Views ÷ Clicks × 100 | Landing page view rate |
| Lead Conv Rate | Leads ÷ Landing Page Views × 100 | Lead conversion rate |
| ThruPlay Rate | ThruPlays ÷ Video Plays × 100 | Quality video view rate |
| Frequency | Impressions ÷ Reach | Avg times each person saw ad |
