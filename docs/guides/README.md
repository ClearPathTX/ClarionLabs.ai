# ClearPath Tasks Directory

This directory contains detailed task plans and implementation guides for major features.

---

## 📋 Available Tasks

### 🔍 Search Term Keyword Optimizer

**Status**: Planned & Documented ✅

A complete ML-powered system to automatically identify:
1. **What search terms should become keywords?** (based on performance)
2. **What keywords should be negative keywords?** (to save budget)

**Files**:
- 📖 [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md) - **START HERE** (710 lines, complete specification)
- ⚡ [`IMPLEMENTATION_QUICK_REFERENCE.md`](IMPLEMENTATION_QUICK_REFERENCE.md) - Quick overview and architecture
- ✅ [`IMPLEMENTATION_CHECKLIST.md`](IMPLEMENTATION_CHECKLIST.md) - Track implementation progress

**Key Features**:
- ✅ Answers natural language questions via AI Analyst
- ✅ Weekly automated analysis of all search term data
- ✅ Confidence-scored recommendations with ROI estimates
- ✅ Tracks implementation results for continuous improvement
- ✅ API endpoints for programmatic access
- ✅ 7-phase implementation plan with 18 tasks

**Questions It Answers**:
```
"For Forward Recovery in the last 30 days, what search terms should I make keywords?"
"Based on search terms, what keywords should I turn into negative keywords?"
"What's my biggest opportunity to save budget this week?"
"Which search terms are driving the most conversions?"
```

**Technology Stack**:
- ML: Python + scikit-learn scoring algorithms
- Database: SQLAlchemy ORM + PostgreSQL
- Automation: Celery + Redis (weekly tasks)
- API: FastAPI + OpenAPI/Swagger
- LLM: Anthropic Claude API (natural language)

**Implementation Effort**:
- **7 Phases** across 2-3 days
- **18 Tasks** (mostly straightforward)
- **~10 hours** total effort
- No external dependencies

**What You'll Get**:
```
Every Sunday at 2:30 AM:
- Top 20 keyword opportunities per campaign
- Top 20 negative keywords per campaign
- Confidence scores (0-100)
- Estimated monthly ROI
- All stored in database

Every Day:
- Measure recommendations from 7 days ago
- Calculate actual vs. predicted impact
- Update tracking database
- Learn from outcomes

On Demand:
- Query via natural language: "What search terms should be keywords?"
- Get instant recommendations with confidence scores
- API endpoints for integration
- Dashboard visualization ready
```

---

## 🚀 How to Use These Task Documents

### For Project Managers
1. Read [`IMPLEMENTATION_QUICK_REFERENCE.md`](IMPLEMENTATION_QUICK_REFERENCE.md) for overview
2. Use [`IMPLEMENTATION_CHECKLIST.md`](IMPLEMENTATION_CHECKLIST.md) to track progress
3. Reference timeline: 2-3 days, 1 developer

### For Developers
1. **START**: Read [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md) completely
2. **UNDERSTAND**: Review the 7 phases and 18 tasks
3. **CLARIFY**: Answer the 7 questions at end of main document
4. **IMPLEMENT**: Follow implementation sequence, checking off [`IMPLEMENTATION_CHECKLIST.md`](IMPLEMENTATION_CHECKLIST.md)
5. **TEST**: Run unit and integration tests
6. **DEPLOY**: Update AWS deployment scripts

### For Stakeholders
1. Review [`IMPLEMENTATION_QUICK_REFERENCE.md`](IMPLEMENTATION_QUICK_REFERENCE.md)
2. See "Usage After Implementation" section for examples
3. Expected ROI from keyword recommendations + budget savings from negatives

---

## 📂 Directory Structure

```
app/tasks/
├── README.md                                    (this file)
├── SEARCH_TERM_KEYWORD_OPTIMIZER.md            (main spec - 710 lines)
├── IMPLEMENTATION_QUICK_REFERENCE.md           (overview - 250 lines)
├── IMPLEMENTATION_CHECKLIST.md                 (progress tracker - 350 lines)
└── crm_sync.py                                 (existing task)
```

---

## ⚙️ Implementation Phases at a Glance

| Phase | Duration | Component | Status |
|-------|----------|-----------|--------|
| 1 | 3 hrs | Core ML Model | 📋 Ready |
| 2 | 2 hrs | Data Integration | 📋 Ready |
| 3 | 1.5 hrs | Celery Tasks | 📋 Ready |
| 4 | 2 hrs | LLM Integration | 📋 Ready |
| 5 | 1.5 hrs | API Endpoints | 📋 Ready |
| 6 | 1 hr | Testing | 📋 Ready |
| 7 | 0.5 hr | Documentation | 📋 Ready |
| **TOTAL** | **~11 hrs** | **Complete Feature** | **✅ READY** |

---

## 🎯 Success Criteria

After implementation, you'll be able to:

- ✅ Ask natural language: "What keywords should we make from search terms?"
- ✅ Get recommendations with 80-95% confidence scores
- ✅ See estimated monthly revenue/savings impact
- ✅ Access API endpoints for integration
- ✅ Automate weekly analysis
- ✅ Track which recommendations worked
- ✅ Learn from outcomes to improve recommendations

---

## 🔄 File Relationships

```
SEARCH_TERM_KEYWORD_OPTIMIZER.md
  └─ Contains: Complete specification, all 7 phases, 18 tasks
     └─ Used by: Developers for implementation

IMPLEMENTATION_QUICK_REFERENCE.md
  └─ Contains: Executive summary, key algorithms, timeline
     └─ Used by: Managers, quick overview

IMPLEMENTATION_CHECKLIST.md
  └─ Contains: Detailed checklist for tracking progress
     └─ Used by: Developers & QA during implementation
```

---

## 📊 Example Queries This Enables

After implementation, users can ask:

### Keyword Opportunities
```
"For Forward Recovery campaign in the last 30 days,
 what search terms should I make keywords?"

Response:
- 'inpatient detox programs' (95% confidence, +$1,200/month)
- '30 day rehab insurance' (89% confidence, +$800/month)
- 'luxury treatment near me' (82% confidence, +$600/month)
[... top 5 total ...]
```

### Negative Keywords
```
"Based on search term performance,
 what keywords should I turn into negative keywords?"

Response:
- 'free rehab centers' (95% risk, save $1,350/month)
- 'rehab jobs near me' (92% risk, save $960/month)
- 'best rehab centers' (82% risk, save $420/month)
[... top 5 total ...]
```

### Campaign-Specific Analysis
```
"What's our biggest search term opportunity this week?"

Response:
- High-opportunity search term identified
- Campaign context and benchmarks
- Confidence score and impact estimate
- Recommended next steps
```

---

## 🔗 Related Files in Codebase

These existing files will be modified/extended:

- `/app/ml/` - Add new SearchTermKeywordOptimizer
- `/app/llm/` - Extend data_fetcher, query_parser, prompts
- `/app/models/` - Add new database models
- `/app/routes/` - Add new API endpoints
- `/app/workers/` - Add new Celery tasks
- `/alembic/versions/` - Add database migration
- `/tests/` - Add unit and integration tests
- `/docs/` - Add feature documentation

---

## ✅ Next Steps

1. **Read the main spec**: [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md)
2. **Answer 7 questions** at end of main spec document
3. **Follow implementation sequence** using the checklist
4. **Start with Phase 1**: Create ML model class
5. **Test after each phase** to catch issues early
6. **Deploy to AWS** using updated deployment scripts

---

## 📞 Questions?

Refer to the relevant document:
- **"What do I need to build?"** → [`IMPLEMENTATION_QUICK_REFERENCE.md`](IMPLEMENTATION_QUICK_REFERENCE.md)
- **"How do I build it?"** → [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md) + [`IMPLEMENTATION_CHECKLIST.md`](IMPLEMENTATION_CHECKLIST.md)
- **"What's the timeline?"** → [`IMPLEMENTATION_QUICK_REFERENCE.md`](IMPLEMENTATION_QUICK_REFERENCE.md) (2-3 days)
- **"What's the ROI?"** → [`SEARCH_TERM_KEYWORD_OPTIMIZER.md`](SEARCH_TERM_KEYWORD_OPTIMIZER.md) section 9 (weekly revenue + savings estimates)

---

**Status**: All documentation ready ✅ | Ready for implementation 🚀
