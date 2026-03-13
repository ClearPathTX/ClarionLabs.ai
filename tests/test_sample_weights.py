"""
Test that ML models correctly accept and apply sample weights.

Verifies Task 1.1: The feedback loop's calculated weights are
passed through to XGBoost and LightGBM .fit() calls.
"""

import numpy as np
import pandas as pd
import pytest
from unittest.mock import patch, MagicMock

from app.ml.call_prediction import CallPredictionModel
from app.ml.lead_prediction import LeadPredictionModel


def _make_call_prediction_df(n: int = 200) -> pd.DataFrame:
    """Create a synthetic training DataFrame for CallPredictionModel."""
    rng = np.random.RandomState(42)
    df = pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=n, freq="D")[:n],
        "keyword_text": [f"rehab near me {i}" for i in range(n)],
        "match_type": rng.choice(["EXACT", "PHRASE", "BROAD"], n),
        "campaign_id": rng.choice([1, 2, 3], n),
        "clicks": rng.randint(1, 100, n).astype(float),
        "impressions": rng.randint(100, 10000, n).astype(float),
        "quality_score": rng.uniform(3, 10, n),
        "ctr": rng.uniform(0.01, 0.15, n),
        "conversions": rng.randint(0, 10, n).astype(float),
        "impression_share": rng.uniform(0.1, 0.9, n),
        "top_impression_pct": rng.uniform(0.0, 0.7, n),
        "avg_cpc": rng.uniform(1.0, 15.0, n),
        "cost_dollars": rng.uniform(10, 500, n),
    })
    # Keyword intent features
    df["has_near_me"] = 1
    for col in [
        "has_inpatient", "has_insurance", "has_detox", "has_pet",
        "has_luxury", "has_phone", "has_duration", "is_alcohol",
        "is_drug", "has_treatment", "has_rehab", "has_center",
    ]:
        df[col] = rng.randint(0, 2, n)
    df["word_count"] = rng.randint(2, 6, n)
    df["char_count"] = rng.randint(10, 40, n)
    df["match_type_encoded"] = rng.randint(0, 3, n)
    df["day_of_week"] = rng.randint(0, 7, n)
    df["is_weekday"] = (df["day_of_week"].between(1, 5)).astype(int)
    df["is_peak_day"] = (df["day_of_week"].isin([2, 3])).astype(int)

    # Targets
    df["calls"] = rng.poisson(1.5, n).astype(float)
    df["has_calls"] = (df["calls"] > 0).astype(int)
    df["answered_calls"] = (df["calls"] * rng.uniform(0.3, 1.0, n)).astype(int)
    df["avg_duration"] = rng.uniform(0, 300, n)

    return df


def _make_lead_prediction_df(n: int = 100) -> pd.DataFrame:
    """Create a synthetic training DataFrame for LeadPredictionModel."""
    rng = np.random.RandomState(42)
    df = pd.DataFrame({
        "ad_group_id": range(n),
        "ad_group_name": [f"ad_group_{i}" for i in range(n)],
        "campaign_id": rng.choice([1, 2, 3], n),
        "campaign_name": rng.choice(["Campaign A", "Campaign B"], n),
        "clicks": rng.randint(10, 500, n).astype(float),
        "impressions": rng.randint(500, 50000, n).astype(float),
        "quality_score": rng.uniform(3, 10, n),
        "ctr": rng.uniform(0.01, 0.15, n),
        "cost": rng.uniform(50, 2000, n),
        "conversions": rng.randint(0, 20, n).astype(float),
        "impression_share": rng.uniform(0.1, 0.9, n),
        "top_impression": rng.uniform(0.0, 0.7, n),
        "unique_keywords": rng.randint(1, 50, n).astype(float),
        "days_active": rng.randint(1, 90, n).astype(float),
    })
    df["cost_per_click"] = df["cost"] / df["clicks"]
    df["conversion_rate"] = df["conversions"] / df["clicks"] * 100
    df["clicks_per_day"] = df["clicks"] / df["days_active"]
    df["leads"] = rng.poisson(2.0, n).astype(float)
    df["has_leads"] = (df["leads"] > 0).astype(int)

    return df


# ---------- CallPredictionModel tests ----------

def test_call_model_trains_without_weights():
    """Baseline: model trains successfully with no weights."""
    df = _make_call_prediction_df()
    model = CallPredictionModel(model_dir="/tmp/test_call_model_no_wt")
    metrics = model.train(df, test_size=0.2)

    assert "classification" in metrics
    assert "regression" in metrics
    assert metrics["classification"]["auc"] > 0


def test_call_model_trains_with_weights():
    """Model trains successfully when sample_weights are provided."""
    df = _make_call_prediction_df()
    weights = np.random.RandomState(99).uniform(0.5, 2.0, len(df))

    model = CallPredictionModel(model_dir="/tmp/test_call_model_wt")
    metrics = model.train(df, test_size=0.2, sample_weights=weights)

    assert "classification" in metrics
    assert "regression" in metrics
    assert metrics["classification"]["auc"] > 0


def test_call_model_weighted_differs_from_unweighted():
    """
    Training with non-uniform weights should produce different model
    parameters than training with uniform weights (same data, same seed).
    """
    df = _make_call_prediction_df(300)

    # Uniform (no weights)
    model_a = CallPredictionModel(model_dir="/tmp/test_call_cmp_a")
    model_a.train(df, test_size=0.2, random_state=42)

    # Heavily skewed weights: boost high-call samples
    weights = np.ones(len(df))
    weights[df["calls"] >= 3] = 2.0
    weights = weights / weights.mean()

    model_b = CallPredictionModel(model_dir="/tmp/test_call_cmp_b")
    model_b.train(df, test_size=0.2, random_state=42, sample_weights=weights)

    # Feature importances should differ
    imp_a = model_a.classifier.feature_importances_
    imp_b = model_b.classifier.feature_importances_
    assert not np.allclose(imp_a, imp_b, atol=1e-6), (
        "Weighted and unweighted models should produce different feature importances"
    )


# ---------- LeadPredictionModel tests ----------

def test_lead_model_trains_without_weights():
    """Baseline: lead model trains successfully with no weights."""
    df = _make_lead_prediction_df()
    model = LeadPredictionModel(model_dir="/tmp/test_lead_model_no_wt")
    metrics = model.train(df, test_size=0.2)

    assert "metrics" in metrics
    assert metrics["metrics"]["mae"] >= 0


def test_lead_model_trains_with_weights():
    """Lead model trains successfully when sample_weights are provided."""
    df = _make_lead_prediction_df()
    weights = np.random.RandomState(99).uniform(0.5, 2.0, len(df))

    model = LeadPredictionModel(model_dir="/tmp/test_lead_model_wt")
    metrics = model.train(df, test_size=0.2, sample_weights=weights)

    assert "metrics" in metrics
    assert metrics["metrics"]["mae"] >= 0


def test_lead_model_weighted_differs_from_unweighted():
    """Weighted training should produce different model parameters."""
    df = _make_lead_prediction_df(200)

    model_a = LeadPredictionModel(model_dir="/tmp/test_lead_cmp_a")
    model_a.train(df, test_size=0.2, random_state=42)

    weights = np.ones(len(df))
    weights[df["leads"] >= 3] = 2.0
    weights = weights / weights.mean()

    model_b = LeadPredictionModel(model_dir="/tmp/test_lead_cmp_b")
    model_b.train(df, test_size=0.2, random_state=42, sample_weights=weights)

    imp_a = model_a.regressor.feature_importances_
    imp_b = model_b.regressor.feature_importances_
    assert not np.allclose(imp_a, imp_b, atol=1e-6), (
        "Weighted and unweighted models should produce different feature importances"
    )


# ---------- Integration: feedback_driven_training passes weights ----------

def test_feedback_training_passes_weights_to_call_model():
    """
    Verify that retrain_call_prediction_with_feedback passes
    calculated sample_weights through to model.train().
    """
    from app.ml.feedback_driven_training import retrain_call_prediction_with_feedback

    fake_df = _make_call_prediction_df(100)
    fake_weights = np.random.uniform(0.5, 2.0, len(fake_df))

    with patch("app.ml.feedback_driven_training.get_db_session") as mock_db, \
         patch("app.ml.feedback_driven_training.CallPredictionFeatureEngineer") as mock_eng, \
         patch("app.ml.feedback_driven_training.calculate_sample_weights", return_value=fake_weights) as mock_calc, \
         patch("app.ml.feedback_driven_training.CallPredictionModel") as mock_model_cls, \
         patch("app.ml.feedback_driven_training.ModelVersionManager"), \
         patch("app.ml.feedback_driven_training.generate_version_string", return_value="v1.0.0-test"):

        mock_db.return_value = MagicMock()
        mock_eng.return_value.create_training_dataset.return_value = fake_df

        mock_model = MagicMock()
        mock_model.train.return_value = {
            "classification": {"auc": 0.85, "accuracy": 0.80},
            "regression": {"mae": 1.5, "rmse": 2.0, "r2": 0.60},
            "feature_importance": pd.DataFrame({"feature": ["a"], "importance": [1.0]}),
            "train_samples": 80,
            "test_samples": 20,
        }
        mock_model.feature_columns = ["clicks", "impressions"]
        mock_model.classifier = MagicMock()
        mock_model.regressor = MagicMock()
        mock_model_cls.return_value = mock_model

        result = retrain_call_prediction_with_feedback(days=30, apply_feedback=True)

        # Verify train() was called WITH sample_weights
        mock_model.train.assert_called_once()
        call_kwargs = mock_model.train.call_args
        assert call_kwargs[1].get("sample_weights") is not None or \
               (len(call_kwargs[0]) >= 3 and call_kwargs[0][2] is not None), \
            "sample_weights must be passed to model.train()"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
