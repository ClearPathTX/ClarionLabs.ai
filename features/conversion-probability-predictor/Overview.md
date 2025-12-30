# 🧠 Conversion Prediction System — Engineering Plan

## 🎯 Goal
Predict the likelihood that a keyword or phone call will result in a **conversion**, allowing automatic ranking of keywords, campaigns, or phone leads by their **revenue potential**.

### Example Use Cases
- “Which keywords or states are most likely to generate conversions today?”
- “Which calls are high quality (likely customers) vs. spam?”
- Feed model predictions into **bid strategies** or **sales prioritization systems**.

---

## 🧩 Model Overview

| Component | Description |
|------------|--------------|
| **Model Type** | Gradient Boosted Trees (LightGBM or XGBoost) |
| **Target Variable** | `conversion > 0` (binary classification) |
| **Top Features** | Quality Scores, CTR Metrics, Cost Metrics, Campaign/Location Tags |
| **Evaluation Metrics** | ROC-AUC, Precision, Recall, F1 |

---

## ⚙️ System Pipeline

### 1. Problem Definition
- Define the business goal: *Predict conversion probability for each keyword or call.*
- Establish success metrics: **AUC ≥ 0.80**, balanced **Precision/Recall**.
- Translate marketing KPIs into measurable ML outcomes.

---

### 2. Data Engineering & Preparation
- Extract and merge data from:
  - **Google Ads** (keyword/campaign data)
  - **Call Tracking Metrics** (call logs)
  - **CRM or Sales Data** (conversion outcomes)
- Clean and preprocess:
  - Handle missing values and outliers
  - Normalize or scale numerical features if needed
- Engineer new features:
  - `ctr_x_quality = click_through_rate * quality_score`
  - `cost_per_impression = cost_micros / impressions`
  - Encode categorical variables (`state`, `campaign_name`)

---

### 3. Model Development
- Split data: 80% training / 20% validation
- Train a **LightGBM** or **XGBoost** binary classifier

#### Example Training Code
```python
import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score, f1_score

# Prepare data
X = df[top_features]
y = (df['conversions'] > 0).astype(int)
X_train, X_val, y_train, y_val = train_test_split(X, y, test_size=0.2, random_state=42)

# Train model
train_data = lgb.Dataset(X_train, label=y_train)
val_data = lgb.Dataset(X_val, label=y_val)

params = {
    'objective': 'binary',
    'metric': ['auc', 'binary_error'],
    'learning_rate': 0.05,
    'num_leaves': 31,
    'feature_fraction': 0.8,
    'bagging_fraction': 0.8,
    'bagging_freq': 5
}

model = lgb.train(params, train_data, valid_sets=[val_data], early_stopping_rounds=50)
model.save_model('conversion_predictor.txt')
```

---

### 4. Model Evaluation
- Evaluate with **ROC-AUC**, **Precision**, **Recall**, and **F1-score**
- Visualize confusion matrix and feature importance
- Use **SHAP** for feature-level interpretability

#### Example Evaluation Code
```python
roc_auc = roc_auc_score(y_val, model.predict(X_val))
f1 = f1_score(y_val, (model.predict(X_val) > 0.5).astype(int))
print(f"ROC-AUC: {roc_auc:.3f}, F1: {f1:.3f}")
```

---

### 5. Deployment & Integration
- Export trained model: `conversion_predictor.txt` or `model.json`
- Deploy as a **REST API** or **AWS Lambda** function
- Integrate predictions into:
  - Google Ads bidding strategies
  - CRM lead ranking
  - Business dashboards

---

### 6. Monitoring & Retraining
- **Monitor:**
  - Model metrics (AUC, F1)
  - Data drift (feature distribution changes)
- Retrain periodically (e.g., every 30 days)
- Store logs for predictions and outcomes

---

### 7. Communication & Reporting
- Create dashboards for stakeholders showing:
  - Top converting keywords, campaigns, or states
  - Weekly model performance trends
- Deliver actionable insights:
  - *"Increase spend on campaigns with predicted conversion ≥ 0.75."*
  - *"Flag calls below 0.25 probability as potential spam."*

---

## 🧑‍💻 Role of the ML Engineer

| Responsibility | Description |
|----------------|-------------|
| **Problem Framing** | Translate business goals into ML problem statements |
| **Data Preparation** | Collect, clean, and engineer datasets |
| **Model Development** | Train and optimize predictive models |
| **Deployment** | Integrate model into production pipelines |
| **Monitoring** | Detect drift and retrain as needed |
| **Communication** | Present insights and recommendations to teams |

---

## 🧾 Deliverables
- `conversion_predictor.txt` — Trained LightGBM model
- `training_pipeline.py` — Data prep + model training
- `model_metrics.json` — ROC-AUC, F1, Precision, Recall
- `feature_importance_plot.png` — Visual insights
- `deployment_api.py` — REST-serving endpoint
- **Documentation:** This .md file

---

## 🔮 Future Enhancements
- Add temporal features (day of week, hour of day)
- Integrate real-time data streams (AWS Kinesis / Kafka)
- Deploy online learning for continuous adaptation
- Extend predictions to revenue forecasting (not just binary conversion)

---

## 🧭 End-to-End System Flow

```mermaid
flowchart LR
    A[Raw Data Sources] --> B[Data Cleaning & Feature Engineering]
    B --> C[Model Training LightGBM/XGBoost]
    C --> D[Model Evaluation ROC-AUC, F1]
    D --> E[Deployment API / Lambda]
    E --> F[Predictions in Marketing / Sales Systems]
    F --> G[Monitoring & Retraining]
    G --> B
```

---

## 📝 Project Metadata

**Author:** Benjamin Castro
**Role:** Machine Learning Engineer
**Date:** 2025
**Project:** Conversion Prediction System (LightGBM/XGBoost)