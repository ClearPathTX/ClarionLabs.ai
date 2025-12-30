# Comprehensive Multi-Table Data System

Your Marketing Analyst Chatbot now has access to **ALL 6 database tables** for complete, accurate answers!

## 🎯 What Changed

**Before:** Only queried `campaign_performance` table
**Now:** Intelligently queries **all 6 tables** based on your question

## 📊 All Available Data Sources

### 1. Campaign Performance Table
**What it contains:**
- Impressions, clicks, interactions
- Cost, CPC, CPM
- Conversions, conversion value
- ROAS, CPA, conversion rate
- Impression share metrics
- Campaign status, type, budget

**Answers questions like:**
- "What's the ROAS for Wellnesshaven?"
- "How much did we spend last month?"
- "Show me conversion rates"

### 2. Keyword Performance Table
**What it contains:**
- Keyword text and match type
- Quality scores (overall, creative, predicted CTR)
- Bid amounts (max CPC, first page CPC, top of page CPC)
- Keyword-level performance metrics
- Ad group information

**Answers questions like:**
- "What's the average quality score?"
- "Which keywords are performing best?"
- "Show me keywords with low quality scores"

### 3. Call Level Data Table
**What it contains:**
- Call tracking and recordings
- Call duration and outcomes
- Caller demographics (age, gender, location)
- Call transcripts
- City, state, zip code data

**Answers questions like:**
- "How many calls did Wellnesshaven get?"
- "What's the average call duration?"
- "Show me call outcomes"
- "Demographics of our callers?"

### 4. CRM Enhancement Table
**What it contains:**
- Lead tracking and status
- VOB (Verification of Benefits) status
- Admission data
- Lead source tracking
- Lead creation dates

**Answers questions like:**
- "How many leads did we generate?"
- "What's the admission rate?"
- "Show me VOB verification rates"
- "Which campaigns generate the most leads?"

### 5. Conversion Actions Table
**What it contains:**
- Conversion action names and categories
- Conversions by action type
- View-through conversions
- Conversion values by action
- All conversions tracking

**Answers questions like:**
- "What types of conversions are we getting?"
- "Show me conversion breakdown by action"
- "Which conversion actions are most valuable?"

### 6. Google Ads Data Table
**What it contains:**
- Ad group level performance
- Engagement metrics
- Search impression share (top, absolute top)
- Lost impression share
- Detailed ad group data

**Answers questions like:**
- "Which ad groups perform best?"
- "Show me engagement rates"
- "What's our impression share?"

## 🧠 Intelligent Table Selection

The system **automatically** decides which tables to query based on your question:

### Question: "Give me Wellnesshaven metrics for oct 17-24"
**Tables queried:**
- ✅ Campaign Performance (main metrics)
- ✅ Call Data (call tracking)
- ✅ CRM Data (leads/admissions)
- ✅ Keyword Performance (keyword insights)
- ✅ Conversion Actions (conversion breakdown)

### Question: "What's the average quality score for Serenity Lodge?"
**Tables queried:**
- ✅ Keyword Performance (quality scores)
- ✅ Campaign Performance (context)

### Question: "Show me call demographics for Recovery Center last week"
**Tables queried:**
- ✅ Call Data (demographics, outcomes)
- ✅ Campaign Performance (campaign context)

### Question: "How many leads did Wellnesshaven generate?"
**Tables queried:**
- ✅ CRM Enhancement (leads, admissions)
- ✅ Campaign Performance (conversions)
- ✅ Call Data (calls that became leads)

## 📈 Cross-Table Analysis

The system now provides **connected insights** across tables:

### Example 1: Campaign to Leads Pipeline
```
"Campaign X Performance (oct 17-24):
- Impressions: 45,000
- Clicks: 2,340 (5.2% CTR)
- Calls: 187 (8% of clicks)
- Leads Generated: 92 (49% of calls)
- VOB Verified: 68 (74% of leads)
- Admitted: 34 (50% of VOB verified leads)
- Total Cost: $12,450
- Cost Per Admission: $366"
```

###Example 2: Quality to Performance Connection
```
"Keywords Analysis:
- Average Quality Score: 7.2/10
- High Quality (8-10): 45 keywords → 5.2% conversion rate
- Medium Quality (6-7): 62 keywords → 3.1% conversion rate
- Low Quality (<6): 18 keywords → 1.4% conversion rate

Recommendation: Pause low quality keywords, reallocate budget to high performers."
```

### Example 3: Call to Admission Funnel
```
"Call Performance Analysis:
- Total Calls: 215
- Average Duration: 8.5 minutes
- Positive Outcomes: 124 (58%)
- Leads Created: 92 (43% of calls)
- Admission Rate: 37% (34 admissions)

Demographics:
- Age 25-34: 42% (highest admission rate: 45%)
- Female: 68% of calls
- Top States: CA (34%), TX (22%), FL (15%)"
```

## 🔧 How It Works

### Architecture

```
User Question
    ↓
Query Parser
    ├─ Extracts: Facility, Date, Metrics
    └─ Identifies: Report Type
    ↓
Smart Table Selector
    ├─ Metrics mention "quality"? → Include Keyword table
    ├─ Metrics mention "calls"? → Include Call table
    ├─ Metrics mention "leads"? → Include CRM table
    └─ Always include Campaign Performance (base)
    ↓
Enhanced Data Fetcher
    ├─ Queries selected tables
    ├─ Filters by campaign + dates
    ├─ Calculates cross-table metrics
    └─ Returns comprehensive dataset
    ↓
Claude AI
    ├─ Receives ALL relevant data
    ├─ Connects insights across tables
    └─ Generates comprehensive report
```

### Files Created/Updated

1. **[app/llm/data_fetcher.py](../app/llm/data_fetcher.py)** (NEW)
   - `EnhancedDataFetcher` class
   - Methods for all 6 tables
   - Intelligent table selection
   - Cross-table metric calculation

2. **[app/llm/insights_generator.py](../app/llm/insights_generator.py)** (UPDATED)
   - Now uses `EnhancedDataFetcher`
   - Enhanced prompts with all data sources
   - Comprehensive data summaries

3. **[app/llm/query_parser.py](../app/llm/query_parser.py)** (EXISTING)
   - Parses natural language queries
   - Extracts metrics requested

4. **[app/llm/facility_matcher.py](../app/llm/facility_matcher.py)** (EXISTING)
   - Matches facility names to campaigns

## 📊 Sample Response Format

When you ask a question, you now get:

```json
{
  "response": "Comprehensive analysis from Claude...",
  "data_summary": {
    "facilities_requested": ["Wellnesshaven"],
    "matched_campaigns": [{
      "campaign_id": 12345,
      "campaign_name": "WellnessHaven - Brand",
      "confidence": 0.98
    }],
    "date_range": "October 17-24, 2025",
    "days_analyzed": 8,
    "data_sources_used": [
      "Campaign Performance (impressions, clicks, conversions, cost, ROAS)",
      "Call Tracking (call duration, outcomes, demographics)",
      "CRM Data (leads, VOB verification, admissions)",
      "Keyword Performance (quality scores, bids, CTR)",
      "Conversion Actions (by type and category)"
    ],
    "campaigns_analyzed": 1,
    "total_calls": 187,
    "total_leads": 92,
    "keywords_analyzed": 125,
    "metrics": {
      "total_impressions": 45000,
      "total_clicks": 2340,
      "total_cost": 12450.50,
      "total_conversions": 92,
      "overall_roas": 3.8,
      "overall_cpa": 135.33,
      "admission_rate": 36.96,
      "avg_quality_score": 7.2
    }
  },
  "timestamp": "2025-10-27T22:00:00Z"
}
```

## 🎯 Advanced Query Examples

### Full Funnel Analysis
```
"Give me Wellnesshaven full funnel for october"
```
**Returns:**
- Impressions → Clicks → Calls → Leads → VOB → Admissions
- Conversion rates at each stage
- Cost per stage
- Demographics and outcomes

### Quality & Performance Correlation
```
"Show me how keyword quality affects conversions for Serenity Lodge"
```
**Returns:**
- Quality score distribution
- Conversion rates by quality tier
- Recommendations for improvement

### Call Intelligence
```
"Analyze call outcomes for Recovery Center last month"
```
**Returns:**
- Call volume and duration
- Outcome distribution
- Demographics of callers
- Time-of-day patterns

### Lead Quality Analysis
```
"What's the lead quality for Healing Haven?"
```
**Returns:**
- Total leads generated
- VOB verification rates
- Admission rates
- Lead sources
- Cost per admitted patient

## 💡 Benefits of Multi-Table System

1. **Complete Picture**: No more partial answers
2. **Accurate Metrics**: Cross-validated data from multiple sources
3. **Deeper Insights**: Claude can connect dots across tables
4. **Automatic**: You don't need to specify which tables - it figures it out
5. **Fast**: Queries only relevant tables, not everything

## ⚡ Performance

- **Smart Caching**: Campaign names cached to avoid repeated queries
- **Selective Querying**: Only queries tables needed for your question
- **Optimized Joins**: Uses indexed columns for fast retrieval
- **Result Limiting**: Limits keyword/call records to prevent overload

## 🔒 Data Privacy

All data remains in your AWS database. Claude only:
- Receives aggregated metrics
- Sees sample records (not all)
- Doesn't store any data permanently

## 🚀 What This Means For You

**Before:**
Q: "How many leads did Wellnesshaven generate last week?"
A: "I don't have lead data, only conversion metrics"

**Now:**
Q: "How many leads did Wellnesshaven generate last week?"
A: "Wellnesshaven generated 47 leads last week:
- 35 VOB verified (74% rate)
- 18 admitted (38% of verified)
- Average cost per lead: $145
- Average cost per admission: $387
- Top lead sources: Google Search (62%), Display (38%)
- Peak call times: 2-4pm weekdays"

**The chatbot is now a true marketing intelligence platform!** 🎉

---

**Version:** 2.0.0
**Date:** October 2025
**Status:** ✅ Production Ready with Full Data Access
