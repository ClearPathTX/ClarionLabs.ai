# Data Accuracy Assurance Guide

## Overview

This guide explains how to ensure all questions you ask about your data are answered accurately. The system now includes comprehensive validation tools that cross-check data across multiple sources.

---

## ✅ What's Been Implemented

### 1. **Data Validation API** (`/api/v1/validation`)
A new set of endpoints that verify data accuracy before reporting:

- Cross-validates metrics across all tables
- Checks data consistency
- Identifies anomalies and discrepancies
- Provides audit trails for all queries

### 2. **DataValidator Class** (`app/utils/data_validator.py`)
Core validation engine that:
- Validates date ranges
- Verifies aggregations
- Cross-checks metrics
- Generates quality reports
- Logs all queries for audit

---

## 🎯 How to Ensure Accurate Answers

### Method 1: Use the Validation API Endpoints

#### A. Validate Campaign Data
```bash
# Get comprehensive validation report for a specific campaign
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21" \
  -H "X-API-Key: your-api-key"
```

**Returns:**
- Google Ads metrics (clicks, impressions, conversions, ROAS)
- Call tracking data
- CRM/Lead data
- Data quality checks
- Warnings for anomalies
- Query audit log

#### B. Cross-Validate All Metrics
```bash
# Validate metrics across all data sources for a date range
curl -X POST "http://localhost:8000/api/v1/validation/validate-metrics" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "start_date": "2025-10-14",
    "end_date": "2025-10-21",
    "campaign_filter": "Wellness Haven"
  }'
```

#### C. Verify Specific Numbers
```bash
# Verify a specific metric matches expected value
curl -X POST "http://localhost:8000/api/v1/validation/verify-aggregation?table_name=ad_group_performance&metric=clicks&expected_value=422&tolerance=0.01" \
  -H "X-API-Key: your-api-key"
```

**Returns:**
- Whether actual value matches expected
- Actual value from database
- Percentage difference
- Query used

#### D. Get Data Quality Report
```bash
# Get overall data quality score and report
curl "http://localhost:8000/api/v1/validation/data-quality-report?start_date=2025-10-14&end_date=2025-10-21" \
  -H "X-API-Key: your-api-key"
```

**Returns:**
- Quality score (0-100)
- Quality grade (A-F)
- All metrics
- Data quality checks
- Warnings

### Method 2: Use the Database Check Scripts

#### Quick Database Check
```bash
python check_database.py
```
Shows:
- All tables and row counts
- Date ranges available
- Sample data from each table

#### Detailed Campaign Verification
```bash
python verify_campaign_data.py
```
Shows:
- Date ranges in each table
- Campaign search results
- Detailed metrics for specific campaigns

---

## 📊 Pros and Cons of the Validation System

### ✅ PROS

1. **Automatic Cross-Validation**
   - Queries all data sources simultaneously
   - Ensures consistency across Google Ads, Call Tracking, and CRM
   - Catches discrepancies automatically

2. **Audit Trail**
   - Every query is logged with timestamp
   - Can trace back how any number was calculated
   - Provides query hash for deduplication

3. **Data Quality Scoring**
   - Objective quality metrics (0-100 score)
   - Letter grades for easy understanding
   - Specific warnings for issues

4. **Multiple Validation Methods**
   - API endpoints for programmatic access
   - Python scripts for manual verification
   - Markdown/JSON export for reporting

5. **Prevents Common Errors**
   - Validates date ranges before querying
   - Checks for future dates
   - Warns about large date ranges
   - Identifies missing data

6. **Real-time Verification**
   - Verify any reported number instantly
   - Compare expected vs actual values
   - Set custom tolerance levels

### ⚠️ CONS

1. **Performance Overhead**
   - Extra queries add ~1-2 seconds to response time
   - Multiple table scans for cross-validation
   - May slow down during large date ranges

   **Mitigation:** Use caching for frequently accessed date ranges

2. **Complexity**
   - More endpoints to understand
   - Requires knowing which validation to use
   - Learning curve for new users

   **Mitigation:** This guide provides examples and use cases

3. **Storage Requirements**
   - Query logs consume database space
   - Audit trail grows over time

   **Mitigation:** Implement log rotation/archival

4. **False Positives**
   - Strict validation may flag acceptable variations
   - Need to tune tolerance levels

   **Mitigation:** Customizable tolerance parameters

5. **Not Real-time Data Updates**
   - Validates current database state
   - Doesn't detect if data becomes stale

   **Mitigation:** Regular scheduled validations

6. **Dependency on Database Health**
   - If database is slow, validation is slow
   - Single point of failure

   **Mitigation:** Database health monitoring

---

## 🔍 Best Practices for Accurate Answers

### 1. **Always Validate Important Decisions**
Before making business decisions based on data:
```bash
# Get validation report
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21&format=markdown"
```

### 2. **Check Data Quality Regularly**
Run weekly data quality reports:
```bash
python -c "
from app.db.session import get_db
from app.utils.data_validator import DataValidator
from datetime import datetime, timedelta

db = next(get_db())
validator = DataValidator(db)

end = datetime.now()
start = end - timedelta(days=7)

report = validator.cross_validate_metrics(
    date_range=(start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d'))
)

print(validator.export_validation_report(report, format='markdown'))
"
```

### 3. **Verify AI-Generated Reports**
When AI provides numbers, verify them:
```python
# If AI says: "422 clicks"
# Verify it:
curl -X POST "http://localhost:8000/api/v1/validation/verify-aggregation?table_name=ad_group_performance&metric=clicks&expected_value=422"
```

### 4. **Use Appropriate Tolerance**
- **Financial data:** 0.001 (0.1%)
- **Counts (clicks, leads):** 0.01 (1%)
- **Percentages/rates:** 0.05 (5%)
- **Estimated metrics:** 0.10 (10%)

### 5. **Monitor Data Quality Score**
Aim for:
- **Grade A (90-100):** Excellent data quality
- **Grade B (80-89):** Good, minor issues
- **Grade C (70-79):** Acceptable, needs attention
- **Grade D (60-69):** Poor, investigate warnings
- **Grade F (<60):** Critical issues, don't trust data

---

## 📝 Common Use Cases

### Use Case 1: Verify Campaign Performance Report

**Scenario:** AI analyst provides campaign report, you want to verify accuracy.

```bash
# Step 1: Get validation report
curl "http://localhost:8000/api/v1/validation/validate-campaign/Wellness%20Haven?start_date=2025-10-14&end_date=2025-10-21" \
  -H "X-API-Key: your-api-key" > validation_report.json

# Step 2: Check quality score
cat validation_report.json | jq '.quality_score, .quality_grade, .warnings'

# Step 3: Verify specific metrics
curl -X POST "http://localhost:8000/api/v1/validation/verify-aggregation?table_name=ad_group_performance&metric=clicks&expected_value=422" \
  -H "X-API-Key: your-api-key"
```

### Use Case 2: Daily Data Quality Check

**Scenario:** Morning routine to ensure data is healthy.

```python
# Add to cron/scheduled task
python -c "
from app.db.session import get_db
from app.utils.data_validator import DataValidator
from datetime import datetime, timedelta

db = next(get_db())
validator = DataValidator(db)

end = datetime.now()
start = end - timedelta(days=1)

report = validator.cross_validate_metrics(
    date_range=(start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d'))
)

# Email report if quality score < 80
if report.get('quality_score', 100) < 80:
    # Send alert
    print('ALERT: Data quality below threshold!')
    print(validator.export_validation_report(report, format='markdown'))
"
```

### Use Case 3: Investigate Discrepancy

**Scenario:** Google Ads conversions don't match CRM leads.

```bash
# Get detailed cross-validation
curl -X POST "http://localhost:8000/api/v1/validation/validate-metrics" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "start_date": "2025-10-14",
    "end_date": "2025-10-21"
  }' | jq '.data_quality.conversions_vs_leads_diff'
```

---

## 🛠️ Advanced Features

### 1. Query Deduplication
System automatically detects duplicate queries using hash:
```python
from app.utils.data_validator import DataValidator

validator = DataValidator(db)
hash1 = validator.generate_query_hash("SELECT * FROM table", {"date": "2025-10-14"})
hash2 = validator.generate_query_hash("SELECT * FROM table", {"date": "2025-10-14"})
# hash1 == hash2 -> Use cached result
```

### 2. Custom Validation Rules
Extend the validator for custom checks:
```python
from app.utils.data_validator import DataValidator

class CustomValidator(DataValidator):
    def validate_roas_threshold(self, min_roas=1.0):
        """Custom rule: ROAS must exceed threshold"""
        # Your custom validation logic
        pass
```

### 3. Automated Alerting
Set up alerts for data quality issues:
```python
# In your monitoring system
report = validator.cross_validate_metrics(date_range=(start, end))

if report['quality_score'] < 70:
    send_alert("Data quality degraded!")

if 'Conversion mismatch' in str(report['warnings']):
    send_alert("Conversion tracking issue detected!")
```

---

## 🔧 Troubleshooting

### Issue: Validation endpoint returns 500 error
**Solution:** Check database connection and table names
```bash
# Verify tables exist
curl "http://localhost:8000/api/v1/validation/tables/ad_group_performance/metadata" \
  -H "X-API-Key: your-api-key"
```

### Issue: Numbers don't match between validation and regular queries
**Solution:** Check date range formatting and timezone
```bash
# Ensure dates are in YYYY-MM-DD format
# Use same date range in both queries
```

### Issue: Quality score always low
**Solution:** Review warnings and fix underlying data issues
```bash
# Get detailed warnings
curl "http://localhost:8000/api/v1/validation/data-quality-report" \
  -H "X-API-Key: your-api-key" | jq '.warnings'
```

---

## 📈 Summary

### To Ensure Accurate Answers:

1. ✅ **Use validation endpoints** before trusting any report
2. ✅ **Check data quality score** regularly (aim for Grade A)
3. ✅ **Verify specific numbers** when making decisions
4. ✅ **Review warnings** and fix underlying issues
5. ✅ **Set up alerts** for data quality degradation
6. ✅ **Use appropriate tolerance** for different metric types
7. ✅ **Keep audit logs** for traceability

### The validation system provides:
- ✅ Cross-validation across all data sources
- ✅ Automatic anomaly detection
- ✅ Quality scoring (0-100)
- ✅ Query audit trail
- ✅ Multiple validation methods
- ⚠️ Some performance overhead (~1-2 seconds)
- ⚠️ Requires understanding which validation to use

**Bottom Line:** Your questions will be answered accurately if you use the validation tools before trusting any report. The system cross-checks all data sources and warns you about inconsistencies.
