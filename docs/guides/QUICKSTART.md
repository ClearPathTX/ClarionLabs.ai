# Quick Start Guide - ClearPath ML Analytics

## 5-Minute Setup

### 1. Install Dependencies

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install project
pip install -e .
```

### 2. Verify Environment

The `.env` file is already configured with AWS database credentials:
```bash
cat .env
```

### 3. Start Services

```bash
# Make sure Redis is running
brew services start redis

# Start everything
./scripts/start_services.sh
```

### 4. Test the API

Open your browser:
- **API Docs:** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/health

Or use curl:
```bash
# Health check
curl http://127.0.0.1:8000/health

# Get campaign data (requires API key)
curl -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
     "http://127.0.0.1:8000/data/campaigns?days=30"
```

### 5. View Logs

```bash
# FastAPI logs
tail -f logs/fastapi.log

# Celery logs
tail -f logs/celery.log
```

## What's Available?

### API Endpoints

1. **Data Access:**
   - `GET /data/campaigns?days=30` - Campaign performance
   - `GET /data/keywords?days=30` - Keyword data

2. **Machine Learning:**
   - `POST /ml/train` - Trigger ML training
   - `GET /ml/predict?campaign_id=123` - Get predictions
   - `GET /ml/task/{task_id}` - Check task status

3. **Health:**
   - `GET /health` - Health check
   - `GET /` - API info

### Database Tables

All data comes from AWS `google_ads_warehouse`:
- `campaign_performance`
- `keyword_performance`
- `ad_group_performance`
- `crm_enhancement`
- `call_level_data`
- `conversion_actions`

## Next Steps

### Add Your First ML Model

1. Create model in `app/ml/your_model.py`
2. Add Celery task in `app/core/task_manager.py`
3. Add API endpoint in `app/routes/ml_api.py`
4. Test via `/docs` interface

### Example: Train a Simple Model

```python
# app/ml/simple_predictor.py
from sklearn.linear_model import LinearRegression
import pandas as pd

class ConversionPredictor:
    def __init__(self):
        self.model = LinearRegression()

    def train(self, X, y):
        self.model.fit(X, y)

    def predict(self, X):
        return self.model.predict(X)
```

See [README.md](README.md) for full documentation.

## Troubleshooting

**Port 8000 in use?**
```bash
lsof -ti:8000 | xargs kill -9
```

**Redis not running?**
```bash
brew services start redis
redis-cli ping  # Should return PONG
```

**Database connection?**
```bash
PGPASSWORD=ClearPath2025 psql -h google-ads-warehouse.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com -U ClearPathGoogleA -d google_ads_warehouse -c "SELECT 1;"
```

## Stop Services

```bash
./scripts/stop_services.sh
```

---

**You're ready to build ML models!** 🚀
