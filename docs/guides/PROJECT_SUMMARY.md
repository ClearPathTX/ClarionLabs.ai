# ClearPath ML Analytics - Project Summary

**Created:** October 27, 2025
**Location:** `/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics`

## What Was Created

A complete FastAPI + Celery + ML project connected to your AWS Google Ads Warehouse database, ready for machine learning implementation.

## Project Structure

```
clearpath-ml-analytics/
├── app/
│   ├── core/
│   │   ├── config.py              # AWS database config, settings
│   │   ├── security.py            # API key authentication
│   │   └── task_manager.py        # Celery tasks for async ML operations
│   ├── db/
│   │   └── session.py             # Database session management
│   ├── models/
│   │   └── sqlalchemy_models.py   # Database models (copied from CPTS-backend)
│   ├── routes/
│   │   ├── data_api.py            # Data access endpoints
│   │   └── ml_api.py              # ML training/prediction endpoints
│   ├── services/                  # (Empty - for your business logic)
│   ├── ml/
│   │   └── feature_engineering.py # ML feature extraction utilities
│   ├── utils/                     # (Empty - for utility functions)
│   └── main.py                    # FastAPI application entry point
├── scripts/
│   ├── setup.sh                   # Initial setup script
│   ├── start_services.sh          # Start FastAPI + Celery
│   └── stop_services.sh           # Stop all services
├── logs/                          # Application logs
├── alembic/                       # Database migrations (optional)
├── .env                           # Environment variables (configured)
├── .env.example                   # Environment template
├── .gitignore                     # Git ignore rules
├── pyproject.toml                 # Python dependencies
├── README.md                      # Full documentation
├── QUICKSTART.md                  # 5-minute quick start
└── PROJECT_SUMMARY.md             # This file
```

## Key Features

### ✅ Database Connection
- **Pre-configured** to connect to AWS Google Ads Warehouse
- **Read-only access** to marketing data
- **Validated** connection enforces AWS-only access (no localhost)

### ✅ Database Models
All models from your CPTS-backend project:
- `CampaignPerformance` - Campaign metrics
- `AdGroupPerformance` - Ad group performance
- `KeywordPerformance` - Keyword-level data
- `CRMEnhancement` - Lead/CRM data
- `CallLevelData` - Call tracking
- `ConversionAction` - Conversion tracking

### ✅ API Endpoints

**Data Access:**
- `GET /data/campaigns?days=30` - Get campaign data
- `GET /data/keywords?campaign_id=123&days=30` - Get keyword data

**Machine Learning:**
- `POST /ml/train` - Trigger ML model training (async)
- `GET /ml/predict?campaign_id=123` - Get predictions
- `GET /ml/task/{task_id}` - Check async task status

**Health & Monitoring:**
- `GET /health` - Health check with database validation
- `GET /` - API information

### ✅ Celery Integration
- Async task processing for long-running ML operations
- Redis backend for task queue
- Example task template included
- Supports scheduled tasks (Celery Beat)

### ✅ ML Framework
- **Feature Engineering:** Pre-built feature extraction utilities
- **ML Libraries:** scikit-learn, XGBoost, LightGBM, pandas
- **Experiment Tracking:** MLflow support configured
- **Visualization:** matplotlib, seaborn, plotly

### ✅ Security
- API key authentication
- Configurable via environment variable
- Default dev key: `clearpath-ml-dev-key-2024`

## Environment Configuration

The `.env` file is already configured with:

```bash
# AWS Database (connected to production warehouse)
POSTGRES_SERVER=google-ads-warehouse.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com
POSTGRES_USER=ClearPathGoogleA
POSTGRES_PASSWORD=ClearPath2025
POSTGRES_DB=google_ads_warehouse

# API Security
API_KEY=clearpath-ml-dev-key-2024

# Celery/Redis
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

# MLflow
MLFLOW_TRACKING_URI=http://localhost:5000
MLFLOW_EXPERIMENT_NAME=clearpath-marketing-ml
```

## Quick Start (3 Steps)

### 1. Setup
```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
./scripts/setup.sh
```

### 2. Start Services
```bash
./scripts/start_services.sh
```

### 3. Test
Open: http://127.0.0.1:8000/docs

## Available Data Tables

Access to all AWS warehouse tables:
1. `campaign_performance` - Campaign-level metrics
2. `ad_groups` - Ad group configuration
3. `ad_performance` - Individual ad performance
4. `keyword_performance` - Keyword metrics with quality scores
5. `ad_group_performance` - Historical ad group performance
6. `conversion_actions` - Conversion tracking
7. `crm_enhancement` - Lead and CRM data
8. `call_level_data` - Call tracking metrics
9. `sync_history` - Data sync tracking

## Dependencies Installed

**Core Framework:**
- FastAPI, SQLAlchemy, Celery, Redis, Uvicorn

**ML/Data Science:**
- pandas, numpy, scikit-learn
- XGBoost, LightGBM
- matplotlib, seaborn, plotly
- MLflow

**Development:**
- pytest, black, flake8, mypy
- jupyter, ipykernel

## What to Build Next

### Immediate (Starter Projects)
1. **Campaign Performance Predictor**
   - Predict next week's campaign metrics
   - Features: historical performance, day of week, seasonality
   - Model: Simple regression (sklearn)

2. **Keyword Quality Score Predictor**
   - Predict quality scores for new keywords
   - Features: keyword text, match type, historical CTR
   - Model: Classification (RandomForest)

3. **Budget Optimizer**
   - Recommend optimal budget allocation
   - Features: ROAS, conversion rates, impression share
   - Model: Optimization (linear programming)

### Advanced Projects
4. **Conversion Rate Prediction**
   - Predict likelihood of conversion by campaign/ad group
   - Use historical conversion data + call data

5. **Audience Segmentation**
   - Cluster analysis on geographic/demographic data
   - K-means or DBSCAN clustering

6. **Anomaly Detection**
   - Detect unusual performance patterns
   - Isolation Forest or Autoencoder

7. **Attribution Modeling**
   - Multi-touch attribution using conversion path data
   - Markov chains or LSTM

## Example ML Workflow

```python
# 1. Extract features
from app.ml.feature_engineering import MarketingFeatureEngineer
from app.db.session import get_db

db = next(get_db())
engineer = MarketingFeatureEngineer(db)
features = engineer.extract_campaign_features(campaign_id=123, days=90)

# 2. Train model
from sklearn.ensemble import RandomForestRegressor
model = RandomForestRegressor()
model.fit(features[['clicks', 'impressions', 'cost']], features['conversions'])

# 3. Make predictions
predictions = model.predict(new_data)

# 4. Track with MLflow
import mlflow
mlflow.log_params({'model': 'RandomForest', 'campaign_id': 123})
mlflow.log_metrics({'rmse': 0.15, 'r2': 0.85})
mlflow.sklearn.log_model(model, 'campaign_predictor')
```

## API Usage Examples

### Get Campaign Data
```bash
curl -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
     "http://localhost:8000/data/campaigns?days=30"
```

### Trigger ML Training
```bash
curl -X POST \
     -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
     -H "Content-Type: application/json" \
     -d '{"task_type": "conversion_predictor", "parameters": {"days": 90}}' \
     "http://localhost:8000/ml/train"
```

### Get Predictions
```bash
curl -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
     "http://localhost:8000/ml/predict?campaign_id=123"
```

## Logs & Monitoring

```bash
# View FastAPI logs
tail -f logs/fastapi.log

# View Celery logs
tail -f logs/celery.log

# Check running processes
ps aux | grep -E "(uvicorn|celery)" | grep -v grep
```

## Database Access

### Via psql
```bash
export PATH="/opt/homebrew/opt/postgresql@15/bin:$PATH"
PGPASSWORD=ClearPath2025 psql -h google-ads-warehouse.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com -U ClearPathGoogleA -d google_ads_warehouse
```

### Via Python
```python
from app.db.session import get_db
db = next(get_db())
# Query using SQLAlchemy
```

## Useful Commands

```bash
# Setup project
./scripts/setup.sh

# Start all services
./scripts/start_services.sh

# Stop all services
./scripts/stop_services.sh

# Activate virtual environment
source venv/bin/activate

# Run Python shell with database access
python3 -c "from app.db.session import get_db; from app.models.sqlalchemy_models import *"
```

## Troubleshooting

### Port 8000 Already in Use
```bash
lsof -ti:8000 | xargs kill -9
```

### Redis Not Running
```bash
brew services start redis
redis-cli ping  # Should return PONG
```

### Database Connection Issues
```bash
# Test connection
PGPASSWORD=ClearPath2025 psql -h google-ads-warehouse.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com -U ClearPathGoogleA -d google_ads_warehouse -c "SELECT 1;"
```

### Check Service Status
```bash
# FastAPI
curl http://localhost:8000/health

# Celery
celery -A app.core.task_manager inspect active
```

## Documentation Files

- **[README.md](README.md)** - Complete documentation
- **[QUICKSTART.md](QUICKSTART.md)** - 5-minute quick start guide
- **[PROJECT_SUMMARY.md](PROJECT_SUMMARY.md)** - This file

## Differences from CPTS-Backend

| Feature | CPTS-Backend | clearpath-ml-analytics |
|---------|--------------|------------------------|
| **Purpose** | Data integration & MCP | ML analytics & predictions |
| **Focus** | ETL, API sync, MCP server | ML models, feature engineering |
| **External APIs** | Salesforce, Google Ads, CTM | None (uses existing data) |
| **Database Access** | Read/Write | Read-only |
| **ML Libraries** | None | scikit-learn, XGBoost, MLflow |
| **Endpoints** | Data integration tasks | ML training/predictions |

## Next Steps

1. **Run Setup:**
   ```bash
   cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
   ./scripts/setup.sh
   ```

2. **Start Services:**
   ```bash
   ./scripts/start_services.sh
   ```

3. **Explore API:**
   - Visit http://127.0.0.1:8000/docs
   - Try the data endpoints
   - Test the ML endpoints

4. **Build Your First Model:**
   - Choose a use case (e.g., conversion prediction)
   - Add model in `app/ml/`
   - Create Celery task
   - Add API endpoint
   - Test and iterate

5. **Open in VSCode:**
   ```bash
   code /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
   ```

---

**Project Status:** ✅ Ready to use
**Database:** ✅ Connected to AWS
**Dependencies:** ✅ Configured
**Documentation:** ✅ Complete

**You're ready to build ML models for ClearPath!** 🚀
