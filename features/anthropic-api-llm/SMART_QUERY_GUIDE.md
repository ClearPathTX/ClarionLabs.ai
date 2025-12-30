# Smart Query System - Natural Language Understanding

Your Marketing Analyst Chatbot now has **intelligent query parsing** that understands natural language questions!

## 🎯 What It Does

The system automatically:
1. **Extracts facility/campaign names** - Recognizes "Wellnesshaven", "Serenity Lodge", etc.
2. **Parses date ranges** - Understands "oct 17-24", "last week", "september 2024"
3. **Matches to database** - Fuzzy matches facility names to actual campaigns
4. **Fetches correct data** - Pulls exact date ranges from database
5. **Generates reports** - Claude analyzes with full context

## ✅ Example Queries That Work

### Specific Facility + Date Range
```
"Give me Wellnesshaven metric report for oct 17-24"
```
**What happens:**
- Extracts: "Wellnesshaven"
- Date range: October 17-24, 2025
- Matches to campaign in database
- Fetches data for those exact dates
- Claude generates report

### Multiple Facilities
```
"Compare Serenity Lodge vs Healing Haven for last month"
```
**What happens:**
- Extracts: "Serenity Lodge", "Healing Haven"
- Date range: Last month (full month)
- Matches both to campaigns
- Compares performance

### Relative Dates
```
"Show me Recovery Center performance last week"
```
**What happens:**
- Extracts: "Recovery Center"
- Date range: Last Monday - Sunday
- Auto-calculates dates
- Generates weekly report

### Month/Year
```
"Wellnesshaven stats for september 2024"
```
**What happens:**
- Extracts: "Wellnesshaven"
- Date range: Sept 1-30, 2024
- Full month analysis

## 📅 Supported Date Formats

| Format | Example | Result |
|--------|---------|--------|
| **Month range** | "oct 17-24" | October 17-24, current year |
| **Month range** | "october 17 - 24" | Same (flexible spacing) |
| **Last period** | "last week" | Previous Monday-Sunday |
| **Last period** | "last month" | Full previous month |
| **This period** | "this week" | Monday to today |
| **This period** | "this month" | First of month to today |
| **Days ago** | "7 days ago" | Last 7 days |
| **Days ago** | "30 days ago" | Last 30 days |
| **Simple** | "yesterday" | Previous day |
| **Simple** | "today" | Current day |
| **Month/year** | "september 2024" | Full month |
| **ISO range** | "2024-10-17 to 2024-10-24" | Exact dates |

## 🏥 Facility Name Matching

### How It Works

The system uses **fuzzy matching** to find campaigns even with:
- **Typos**: "Wellneshaven" → "Wellnesshaven"
- **Partial names**: "Serenity" → "Serenity Lodge"
- **Case variations**: "RECOVERY CENTER" → "Recovery Center"

### Confidence Scores

- **95-100%**: Exact match
- **80-94%**: High confidence (likely correct)
- **60-79%**: Medium confidence (probable match)
- **<60%**: No match (won't use)

### Example Matches

```
User types: "wellnesshaven" (lowercase, no caps)
Matches to: "WellnessHaven" in database
Confidence: 95% (high)
```

```
User types: "Serenity"
Matches to: "Serenity Lodge Recovery Center"
Confidence: 85% (high - partial match)
```

## 🎨 Query Examples by Use Case

### Daily Check-ins
```
"How did Wellnesshaven do yesterday?"
"Show me today's performance for Healing Haven"
```

### Weekly Reports
```
"Give me Serenity Lodge weekly report"
"Last week's stats for Recovery Center"
"Compare all facilities this week"
```

### Monthly Analysis
```
"Wellnesshaven performance for october"
"Show me September metrics for all campaigns"
"Monthly comparison: Serenity vs Recovery Center"
```

### Custom Ranges
```
"Wellnesshaven oct 17-24 report"
"Show me 14 days ago performance for Healing Haven"
"Last 90 days for all facilities"
```

### Performance Questions
```
"What's the ROAS for Wellnesshaven last month?"
"Show me conversion rates for Serenity Lodge this week"
"How much did we spend on Recovery Center in September?"
```

### Comparisons
```
"Compare Wellnesshaven vs Serenity Lodge last month"
"Which facility had the best ROAS in October?"
"Show me all facilities performance for last week"
```

## 🔧 How It's Built

### Architecture

```
User Query: "Give me Wellnesshaven report for oct 17-24"
     ↓
Query Parser (query_parser.py)
     ├─ Extracts: ["Wellnesshaven"]
     ├─ Date: Oct 17-24, 2025
     └─ Metrics: ["performance"]
     ↓
Facility Matcher (facility_matcher.py)
     ├─ Searches database for "Wellnesshaven"
     ├─ Finds: Campaign ID 12345
     └─ Confidence: 98%
     ↓
Data Fetcher (insights_generator.py)
     ├─ Queries database
     ├─ Filters: Campaign 12345, Oct 17-24
     └─ Returns: 8 days of data
     ↓
Claude AI
     ├─ Receives data + context
     ├─ Analyzes metrics
     └─ Generates report
     ↓
Response to User
```

### Files Created

1. **[app/llm/query_parser.py](../app/llm/query_parser.py)**
   - Extracts facilities, dates, metrics
   - Supports 7 date pattern types
   - Identifies report types

2. **[app/llm/facility_matcher.py](../app/llm/facility_matcher.py)**
   - Fuzzy matches facility names
   - Caches campaigns for speed
   - Returns confidence scores

3. **[app/llm/insights_generator.py](../app/llm/insights_generator.py)**
   - `generate_smart_insight()` method
   - Orchestrates parsing → matching → fetching
   - Enhanced prompts with context

## 📊 Response Format

When you ask a question, you get back:

```json
{
  "response": "Claude's detailed analysis...",
  "data_summary": {
    "facilities_requested": ["Wellnesshaven"],
    "campaigns_analyzed": 1,
    "matched_campaigns": [
      {
        "campaign_id": 12345,
        "campaign_name": "WellnessHaven - Brand Campaign",
        "confidence": 0.98,
        "match_type": "exact"
      }
    ],
    "date_range": "October 17-24, 2025",
    "start_date": "2025-10-17",
    "end_date": "2025-10-24",
    "days_analyzed": 8,
    "report_type": "summary",
    "metrics_included": ["performance"]
  },
  "timestamp": "2025-10-27T21:30:00Z"
}
```

## 💡 Tips for Best Results

### ✅ Do This:
- **Use proper facility names**: "Wellnesshaven" (not just "wellness")
- **Be specific with dates**: "oct 17-24" is better than "recently"
- **Ask clear questions**: "Show me X for Y dates" works great

### ⚠️ Avoid This:
- **Too vague**: "how are we doing?" (no facility, no dates)
- **Unclear dates**: "a while ago" (use "last month" or "30 days ago")
- **Multiple questions**: Break into separate queries

## 🧪 Testing

Try these queries to test:

```bash
curl -X POST "http://127.0.0.1:8000/llm/insights" \
  -H "X-API-Key: clearpath-ml-dev-key-2024" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Give me Wellnesshaven metric report for oct 17-24"
  }'
```

---

**The system is smart enough to understand what you mean, not just what you type!** 🧠
