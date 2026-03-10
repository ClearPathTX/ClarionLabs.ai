# Conversion Prediction System - Implementation Plan

## Project Goal
Build an end-to-end ML system that predicts conversion probability for keywords and phone calls, enabling data-driven optimization of marketing spend and sales prioritization.

---

## Phase 1: Data Preparation & Exploration

### Data Source:
**AWS PostgreSQL Database: `clarion_postgres`**
- All data already exists in the database (no external API integrations needed)
- Tables: `keyword_performance` (27,339 rows), `call_level_data` (458 rows), `crm_enhancement` (237 rows), `ad_group_performance` (360 rows)
- 90+ days of historical data available

### Tasks:
- [ ] **Database connection validation**
  - Verify existing SQLAlchemy models work correctly
  - Test database connection and permissions
  - Document table relationships and join keys (campaign_id, gclid, customer_id)

- [ ] **Data exploration & profiling**
  - Analyze data quality in each table
  - Check for missing values, outliers, duplicates
  - Calculate conversion rates and class balance
  - Identify temporal coverage (date ranges)

- [ ] **Create unified dataset**
  - Join tables: `keyword_performance` + `call_level_data` + `crm_enhancement` + `ad_group_performance`
  - Define conversion target variable from CRM and call outcomes
  - Create master dataset query/view
  - Save as training-ready format

- [ ] **Data validation checks**
  - Verify data integrity across joins
  - Check for data leakage issues
  - Validate temporal consistency
  - Document data anomalies

### Deliverables:
- `data_prep/database_explorer.py` - Data profiling script
- `data_prep/unified_dataset_query.sql` - Master query for joins
- `data_prep/data_quality_report.md` - Data quality findings
- `data_prep/conversion_dataset_builder.py` - Python script to create training data

---

## Phase 2: Data Cleaning & Feature Engineering

### Tasks:
- [ ] **Data cleaning pipeline**
  - Handle missing values (imputation strategies)
  - Remove outliers using IQR or z-score methods
  - Deduplicate records
  - Standardize categorical values

- [ ] **Feature engineering**
  - Create interaction features: `ctr_x_quality`, `cost_per_impression`, `cost_per_click`
  - Generate aggregated metrics (campaign-level, state-level)
  - Encode categorical variables (state, campaign_name, keyword_match_type)
  - Create time-based features (day_of_week, hour_of_day) from call_level_data
  - Leverage existing MarketingFeatureEngineer class from app/ml/

- [ ] **Feature selection**
  - Calculate feature correlations
  - Run feature importance analysis
  - Select top 20-30 features for modeling

- [ ] **Data splitting**
  - Create train/validation/test splits (70/15/15 or 80/20)
  - Ensure temporal ordering if applicable
  - Handle class imbalance (SMOTE, class weights)

### Deliverables:
- `conversion_model/preprocessing/data_cleaner.py`
- `conversion_model/preprocessing/feature_engineering.py` (extend existing MarketingFeatureEngineer)
- `conversion_model/preprocessing/feature_selection.py`
- `conversion_model/data/processed/train_data.parquet`
- `conversion_model/data/processed/validation_data.parquet`
- `conversion_model/data/processed/test_data.parquet`

---

## Phase 3: Model Development

### Tasks:
- [ ] **Baseline model**
  - Train simple logistic regression baseline
  - Document baseline performance metrics

- [ ] **LightGBM model training**
  - Set up training pipeline with cross-validation
  - Tune hyperparameters:
    - `learning_rate`: 0.01 - 0.1
    - `num_leaves`: 15 - 63
    - `max_depth`: 3 - 10
    - `feature_fraction`: 0.6 - 0.9
    - `bagging_fraction`: 0.6 - 0.9
  - Implement early stopping

- [ ] **XGBoost model training (alternative)**
  - Set up XGBoost pipeline
  - Tune hyperparameters
  - Compare with LightGBM

- [ ] **Model versioning**
  - Save models with version tags
  - Track hyperparameters and metrics
  - Use MLflow (already configured in project)

### Deliverables:
- `conversion_model/training_pipeline.py`
- `conversion_model/hyperparameter_tuning.py`
- `conversion_model/models/conversion_predictor_v1.txt` (LightGBM)
- `conversion_model/models/conversion_predictor_xgb_v1.json` (XGBoost)
- MLflow experiment logs (tracked automatically)

---

## Phase 4: Model Evaluation & Validation

### Tasks:
- [ ] **Performance metrics calculation**
  - ROC-AUC score (target: e 0.80)
  - Precision, Recall, F1-score
  - Confusion matrix
  - Calibration curves

- [ ] **Model interpretability**
  - Generate SHAP values for feature importance
  - Create SHAP summary plots
  - Analyze prediction explanations for sample cases

- [ ] **Business validation**
  - Compare predictions against actual conversions
  - Calculate potential ROI improvement
  - Identify high-value prediction segments

- [ ] **Error analysis**
  - Analyze false positives and false negatives
  - Identify patterns in misclassifications
  - Document edge cases

### Deliverables:
- `conversion_model/evaluation/model_evaluator.py`
- `conversion_model/evaluation/shap_analysis.py`
- `conversion_model/results/model_metrics.json`
- `conversion_model/results/feature_importance_plot.png`
- `conversion_model/results/shap_summary_plot.png`
- `conversion_model/results/confusion_matrix.png`
- `conversion_model/results/evaluation_report.md`

---

## Phase 5: Deployment & API Development

### Tasks:
- [ ] **Create prediction API endpoints in existing FastAPI app**
  - Add endpoint: `POST /ml/predict/conversion` (single prediction)
  - Add endpoint: `POST /ml/predict/conversion/batch` (batch predictions)
  - Integrate with existing Celery for async batch processing
  - Implement input validation using Pydantic models
  - Add error handling and logging to existing logs/
  - Extend existing health check to include model status

- [ ] **Model serving integration**
  - Load trained model on API startup
  - Implement model caching for performance
  - Add model version tracking
  - Create model reload endpoint for updates

- [ ] **Integration with existing infrastructure**
  - Store predictions in PostgreSQL (create new table)
  - Add authentication (use existing JWT system)
  - Integrate with existing Celery worker for batch jobs

- [ ] **Integration testing**
  - Test API with sample requests
  - Validate response format
  - Test Celery async predictions
  - Load testing (concurrent requests)

### Deliverables:
- `app/ml/conversion_predictor.py` - Prediction service class
- `app/routers/conversion_predictions.py` - FastAPI endpoints
- `app/models/sqlalchemy_models.py` - Add ConversionPrediction table
- `app/celery_tasks/conversion_tasks.py` - Celery batch prediction task
- `Test/test_conversion_api.py` - API tests

---

## Phase 6: Frontend Dashboard Integration

### Tasks:
- [ ] **Database prediction storage**
  - Store predictions in clarion_postgres database
  - Create prediction history tables
  - Add indexes for fast querying

- [ ] **Backend API endpoints for dashboard**
  - `GET /api/conversion-predictions/keywords` - Get keyword predictions
  - `GET /api/conversion-predictions/calls` - Get call predictions
  - `GET /api/conversion-predictions/campaigns/{id}` - Campaign-level predictions
  - `GET /api/conversion-predictions/stats` - Summary statistics

- [ ] **React Dashboard integration**
  - Create new page: "Conversion Predictions" in Front_End_UI/clearpath-ui
  - Build visualization components using Recharts
  - Add prediction probability charts
  - Create sortable/filterable tables for keywords and calls
  - Add drill-down by campaign, state, keyword

- [ ] **Batch prediction pipeline**
  - Create Celery task for daily batch predictions
  - Schedule using existing Celery infrastructure
  - Update all keywords/calls with latest predictions
  - Store historical predictions for tracking

### Deliverables:
- `app/routers/conversion_dashboard.py` - Dashboard API endpoints
- `Front_End_UI/clearpath-ui/src/pages/ConversionPredictions.tsx` - New dashboard page
- `Front_End_UI/clearpath-ui/src/components/PredictionCharts.tsx` - Chart components
- `Front_End_UI/clearpath-ui/src/services/predictionApi.ts` - API integration
- `app/celery_tasks/batch_predictions.py` - Daily batch prediction task
- `migrations/add_conversion_predictions_tables.sql` - Database migration

---

## Phase 7: Monitoring & MLOps

### Tasks:
- [ ] **Model monitoring**
  - Track prediction distribution over time
  - Monitor AUC, F1 on recent data
  - Set up alerts for metric degradation

- [ ] **Data drift detection**
  - Monitor feature distribution changes
  - Detect concept drift in conversion patterns
  - Implement automatic drift alerts

- [ ] **Retraining pipeline**
  - Schedule monthly model retraining
  - Automate model comparison and promotion
  - Implement A/B testing for new models

- [ ] **Logging & observability**
  - Log all predictions with timestamps
  - Track API performance metrics
  - Set up error logging and alerting

### Deliverables:
- `conversion_model/monitoring/model_monitor.py`
- `conversion_model/monitoring/drift_detector.py`
- `app/routers/model_monitoring.py` - Monitoring API endpoints
- `conversion_model/retraining/automated_retraining_pipeline.py`
- `conversion_model/retraining/model_comparison.py`
- `app/celery_tasks/model_retraining.py` - Scheduled retraining task

---

## Phase 8: Documentation & Knowledge Transfer

### Tasks:
- [ ] **Technical documentation**
  - API documentation (OpenAPI/Swagger)
  - Model architecture documentation
  - Deployment runbook
  - Troubleshooting guide

- [ ] **User documentation**
  - User guide for prediction dashboard
  - Interpretation guide for predictions
  - Best practices for using predictions

- [ ] **Code documentation**
  - Add docstrings to all functions
  - Create README files for each module
  - Document configuration parameters

- [ ] **Knowledge transfer**
  - Conduct training sessions for stakeholders
  - Create video walkthroughs
  - Document lessons learned

### Deliverables:
- `docs/API_DOCUMENTATION.md`
- `docs/MODEL_ARCHITECTURE.md`
- `docs/DEPLOYMENT_GUIDE.md`
- `docs/USER_GUIDE.md`
- `docs/TROUBLESHOOTING.md`
- `README.md` (project root)

---

## Success Metrics

### Technical Metrics:
- **ROC-AUC**: e 0.80 on validation set
- **F1-Score**: e 0.70
- **API Latency**: < 100ms for single prediction
- **API Uptime**: e 99.5%

### Business Metrics:
- **Conversion Rate Improvement**: +15% on high-probability keywords
- **Cost Efficiency**: -20% cost per conversion
- **Lead Quality**: +25% sales team close rate on prioritized leads
- **ROI**: 3x return on ML system investment within 6 months

---

## Timeline Estimate

| Phase | Duration | Dependencies |
|-------|----------|--------------|
| Phase 1: Data Preparation | 3-5 days | Database access (already available) |
| Phase 2: Feature Engineering | 1-2 weeks | Phase 1 complete |
| Phase 3: Model Development | 1-2 weeks | Phase 2 complete |
| Phase 4: Model Evaluation | 3-5 days | Phase 3 complete |
| Phase 5: API Development | 1 week | Phase 4 complete |
| Phase 6: Dashboard Integration | 1-2 weeks | Phase 5 complete |
| Phase 7: Monitoring Setup | 1 week | Phase 6 complete |
| Phase 8: Documentation | 3-5 days | Ongoing throughout |
| **Total** | **6-9 weeks** | **1.5-2 months** |

**Note**: Timeline is shorter than typical ML projects because infrastructure already exists (database, FastAPI, frontend, Celery, etc.)

---

## Tech Stack (Leveraging Existing Infrastructure)

### Backend (Already Configured):
- **Language**: Python 3.11+
- **API Framework**: FastAPI 0.115+ (running on port 8000)
- **Database**: AWS PostgreSQL 15+ (`clarion_postgres`)
- **ORM**: SQLAlchemy 2.0+ with Alembic migrations
- **Task Queue**: Celery 5.3+ with Redis 4.6+
- **Authentication**: JWT tokens with python-jose

### ML Stack (Already Installed):
- **Gradient Boosting**: LightGBM 4.0+, XGBoost 2.0+
- **ML Framework**: scikit-learn 1.3+
- **Data Processing**: pandas 2.0+, numpy 1.24+
- **Visualization**: matplotlib 3.7+, seaborn 0.12+, plotly 5.18+
- **Experiment Tracking**: MLflow 2.10+ (configured)
- **Interpretability**: SHAP (to be added)

### Frontend (Already Built):
- **Framework**: React 19+ with TypeScript 5.9+
- **Build Tool**: Vite 7.1+
- **Styling**: Tailwind CSS 4.1+
- **Charts**: Recharts 3.3+
- **Routing**: react-router-dom 7.9+

### Infrastructure:
- **Deployment**: Uvicorn ASGI server, systemd services
- **Logging**: Python logging to logs/ directory
- **Version Control**: Git

---

## Risk Mitigation

| Risk | Impact | Mitigation Strategy |
|------|--------|---------------------|
| Insufficient training data | Medium | We have 28K+ rows spanning 90+ days; acceptable for initial model |
| Class imbalance (few conversions) | High | Use SMOTE, class weights, or focal loss; validate with stratified splits |
| Data quality issues (missing values) | Medium | Implement robust imputation; document data quality in Phase 1 |
| Model drift over time | Medium | Set up automated monitoring and monthly retraining via Celery |
| Low model performance | High | Start with baseline; iterate on features; leverage existing MarketingFeatureEngineer |
| Integration complexity | Low | Infrastructure already exists; just need to add endpoints and UI |
| Limited join keys between tables | Medium | Document join logic carefully; validate data integrity in Phase 1 |

---

## Next Steps

1. **Immediate**: Create `conversion_model/` directory structure
2. **Day 1-2**: Phase 1 - Data exploration and profiling of existing database tables
3. **Day 3-5**: Create unified dataset by joining tables, define target variable
4. **Week 2**: Phase 2 - Feature engineering (extend MarketingFeatureEngineer)
5. **Week 3**: Phase 3 - Train baseline and LightGBM models with MLflow tracking
6. **Week 4**: Phase 4 - Model evaluation and SHAP analysis
7. **Week 5**: Phase 5 - API endpoints in FastAPI app
8. **Week 6-7**: Phase 6 - React dashboard integration
9. **Week 8**: Phase 7 - Monitoring and retraining pipeline
10. **Week 9**: Phase 8 - Documentation and testing

---

## Project Team & Roles

- **ML Engineer** (Benjamin Castro):
  - Model development, feature engineering, deployment
  - End-to-end implementation (data prep → model → API → dashboard)
  - Leverages existing infrastructure and codebase

---

## Project Structure

The conversion prediction system will be organized as follows:

```
clearpath-ml-analytics/
├── conversion_model/              # NEW: All conversion prediction code
│   ├── data_prep/                # Phase 1: Data exploration
│   ├── preprocessing/            # Phase 2: Cleaning & features
│   ├── training_pipeline.py      # Phase 3: Model training
│   ├── evaluation/               # Phase 4: Metrics & SHAP
│   ├── models/                   # Trained model files
│   ├── results/                  # Evaluation outputs
│   ├── monitoring/               # Phase 7: Drift detection
│   └── retraining/              # Phase 7: Auto-retraining
│
├── app/                          # EXISTING: Backend application
│   ├── ml/
│   │   └── conversion_predictor.py  # NEW: Prediction service
│   ├── routers/
│   │   ├── conversion_predictions.py  # NEW: API endpoints
│   │   └── conversion_dashboard.py    # NEW: Dashboard endpoints
│   ├── celery_tasks/
│   │   ├── conversion_tasks.py        # NEW: Batch predictions
│   │   └── model_retraining.py        # NEW: Scheduled retraining
│   └── models/
│       └── sqlalchemy_models.py       # UPDATED: Add prediction tables
│
├── Front_End_UI/clearpath-ui/src/  # EXISTING: React frontend
│   ├── pages/
│   │   └── ConversionPredictions.tsx  # NEW: Prediction dashboard
│   ├── components/
│   │   └── PredictionCharts.tsx       # NEW: Chart components
│   └── services/
│       └── predictionApi.ts           # NEW: API integration
│
├── migrations/                    # EXISTING: SQL migrations
│   └── add_conversion_predictions_tables.sql  # NEW
│
└── Test/                         # EXISTING: Tests
    └── test_conversion_api.py    # NEW: API tests
```

---

**Document Version**: 2.0
**Last Updated**: 2025-10-31
**Status**: Planning Phase - Updated for AWS PostgreSQL only
