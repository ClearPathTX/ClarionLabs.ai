# Data Accuracy - Quick Reference Card

## 🎯 3 Simple Steps to Ensure Accurate Answers

### 1️⃣ Ask Your Question Normally
Example: "How did Wellness Haven perform Oct 14-21?"

### 2️⃣ Validate the Answer
```bash
# Quick validation
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21" -H "X-API-Key: your-api-key"
```

### 3️⃣ Check the Quality Score
- **A (90-100):** ✅ Trust the data
- **B (80-89):** ✅ Good, minor issues
- **C (70-79):** ⚠️ Review warnings
- **D-F (<70):** ❌ Investigate before deciding

---

## 📊 Pros vs Cons at a Glance

| ✅ PROS | ⚠️ CONS |
|---------|---------|
| **Automatic cross-validation** across all tables | **1-2 second** performance overhead |
| **Audit trail** of all queries | **Learning curve** for new features |
| **Quality scoring** (0-100) with grades | **Query logs** consume storage |
| **Instant verification** of any metric | **May flag** acceptable variations |
| **Catches discrepancies** automatically | **Depends on** database health |
| **Multiple validation methods** (API, scripts) | **Not real-time** data updates |

---

## 🔍 When to Use Each Tool

### Use `/validation/validate-campaign/{name}` when:
- ✅ Verifying AI-generated reports
- ✅ Making business decisions
- ✅ Preparing presentations

### Use `/validation/validate-metrics` when:
- ✅ Checking data across all campaigns
- ✅ Daily/weekly data quality checks
- ✅ Investigating discrepancies

### Use `/validation/verify-aggregation` when:
- ✅ Double-checking specific numbers
- ✅ Verifying calculations
- ✅ Comparing expected vs actual

### Use `/validation/data-quality-report` when:
- ✅ Morning health checks
- ✅ Weekly quality reviews
- ✅ Setting up alerts

### Use Python scripts when:
- ✅ Manual verification needed
- ✅ Exploring data structure
- ✅ One-time investigations

---

## ⚡ Quick Commands

### Validate Campaign (JSON)
```bash
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21" -H "X-API-Key: $API_KEY"
```

### Validate Campaign (Markdown Report)
```bash
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21&format=markdown" -H "X-API-Key: $API_KEY"
```

### Verify Specific Number
```bash
curl -X POST "http://localhost:8000/api/v1/validation/verify-aggregation?table_name=ad_group_performance&metric=clicks&expected_value=422&tolerance=0.01" -H "X-API-Key: $API_KEY"
```

### Get Quality Score
```bash
curl "http://localhost:8000/api/v1/validation/data-quality-report?start_date=2025-10-14&end_date=2025-10-21" -H "X-API-Key: $API_KEY" | jq '.quality_score, .quality_grade'
```

### Database Health Check
```bash
python check_database.py
```

---

## 🎓 Tolerance Levels Cheat Sheet

| Metric Type | Tolerance | Example |
|-------------|-----------|---------|
| Financial ($) | 0.1% | `tolerance=0.001` |
| Counts | 1% | `tolerance=0.01` |
| Rates/Percentages | 5% | `tolerance=0.05` |
| Estimates | 10% | `tolerance=0.10` |

---

## 🚨 Warning Signals

If you see these, investigate:

❌ **"Conversion mismatch"** → Check tracking pixels
❌ **"Low average call duration"** → Review call quality
❌ **Quality Grade D or F** → Don't trust data until fixed
❌ **Multiple warnings** → Data integrity issue

---

## ✅ Best Practice Workflow

```
1. Ask AI for analysis
   ↓
2. Get validation report
   ↓
3. Check quality score
   ↓
4. Review warnings
   ↓
5. Verify key metrics
   ↓
6. Make decision
```

---

## 📱 Save These URLs

- Full Guide: `/DATA_ACCURACY_GUIDE.md`
- API Docs: `http://localhost:8000/docs#/Data%20Validation`
- Database Check: `python check_database.py`
- Campaign Verify: `python verify_campaign_data.py`

---

## 💡 Pro Tips

1. **Set up daily quality checks** in cron/scheduled tasks
2. **Always validate before important decisions**
3. **Use markdown format** for readable reports
4. **Monitor quality score trends** over time
5. **Investigate warnings immediately**
6. **Keep audit logs** for compliance

---

## 🎯 Bottom Line

**PROS outweigh CONS** if data accuracy is critical to your business.

The 1-2 second validation overhead is worth it to ensure:
- ✅ Decisions based on accurate data
- ✅ Catching errors before they become problems
- ✅ Audit trail for compliance
- ✅ Confidence in your analytics

**Trade-off:** Slightly slower responses for significantly more reliable answers.
