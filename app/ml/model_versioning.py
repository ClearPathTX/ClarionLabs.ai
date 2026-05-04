"""
Model Versioning System - Stage 3 & 4 Foundation

Manages model versions, comparisons, and performance tracking for ML feedback loop.
Enables A/B testing and safe model rollbacks.
"""

import os
import json
import joblib
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
from loguru import logger
from packaging import version


# Model directories
MODELS_DIR = Path("./models")
CALL_PREDICTION_DIR = MODELS_DIR / "call_prediction"
LEAD_PREDICTION_DIR = MODELS_DIR / "lead_prediction"
MODEL_METADATA_DIR = MODELS_DIR / "metadata"


def _ensure_dir(directory: Path) -> bool:
    """Best-effort directory creation. Returns True on success.

    Crashing at module import time (the previous behaviour) means a single
    permission/filesystem hiccup in the model directory takes down every
    Celery worker that transitively imports this module — even workers that
    have nothing to do with model storage. Log + continue instead; the
    downstream save/load helpers already handle missing dirs.
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        return True
    except (PermissionError, OSError) as e:
        logger.warning(
            "Could not create model directory {} ({}): "
            "model versioning will be unavailable but workers will keep running.",
            directory, e,
        )
        return False


for _dir in (CALL_PREDICTION_DIR, LEAD_PREDICTION_DIR, MODEL_METADATA_DIR):
    _ensure_dir(_dir)


@dataclass
class ModelMetadata:
    """Metadata for a model version"""
    model_type: str  # "call_prediction" or "lead_prediction"
    version: str  # "1.0.0", "1.1.0", "2.0.0_learned", etc.
    created_at: str  # ISO format timestamp
    training_date: str  # When model was trained
    training_samples: int  # Number of training samples
    test_samples: int  # Number of test samples
    metrics: Dict  # Classification/regression metrics
    features: List[str]  # Feature names used
    training_config: Dict  # Training hyperparameters
    feedback_source: Optional[str] = None  # "ml_change_learnings" if trained on feedback
    parent_version: Optional[str] = None  # Previous version if this is an update
    notes: str = ""

    def to_dict(self):
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, default=str)

    @classmethod
    def from_dict(cls, data: Dict):
        return cls(**data)


class ModelVersionManager:
    """Manages model versions, storage, and retrieval"""

    def __init__(self, model_type: str):
        """
        Initialize version manager for a model type

        Args:
            model_type: "call_prediction" or "lead_prediction"
        """
        self.model_type = model_type
        self.base_dir = CALL_PREDICTION_DIR if model_type == "call_prediction" else LEAD_PREDICTION_DIR
        self.metadata_file = MODEL_METADATA_DIR / f"{model_type}_metadata.json"

    def get_all_versions(self) -> Dict[str, ModelMetadata]:
        """Get all available versions of this model"""
        if not self.metadata_file.exists():
            return {}

        with open(self.metadata_file, 'r') as f:
            data = json.load(f)
            return {v: ModelMetadata.from_dict(meta) for v, meta in data.items()}

    def get_active_version(self) -> Tuple[str, ModelMetadata]:
        """
        Get the currently active (production) version

        Returns:
            (version_string, metadata)
        """
        try:
            with open(self.base_dir / "ACTIVE_VERSION", 'r') as f:
                version_str = f.read().strip()

            all_versions = self.get_all_versions()
            if version_str in all_versions:
                return version_str, all_versions[version_str]
        except FileNotFoundError:
            pass

        # Default to latest version
        return self.get_latest_version()

    def get_latest_version(self) -> Tuple[str, ModelMetadata]:
        """Get the most recent version"""
        all_versions = self.get_all_versions()
        if not all_versions:
            return None, None

        latest = max(all_versions.keys(), key=lambda v: self._parse_version(v))
        return latest, all_versions[latest]

    def save_version(self, models: Dict, metadata: ModelMetadata, set_as_active: bool = False) -> str:
        """
        Save a new model version

        Args:
            models: Dict of model objects to save {"classifier": clf, "regressor": reg, "feature_columns": cols}
            metadata: ModelMetadata object
            set_as_active: Whether to make this the active production version

        Returns:
            Version string
        """
        version_str = metadata.version
        version_dir = self.base_dir / version_str

        # Create version directory
        version_dir.mkdir(parents=True, exist_ok=True)

        # Save models
        for name, model_obj in models.items():
            joblib.dump(model_obj, version_dir / f"{name}.pkl")

        # Save metadata
        all_versions = self.get_all_versions()
        all_versions[version_str] = metadata

        with open(self.metadata_file, 'w') as f:
            f.write(metadata.to_json() + "\n")  # Append to file
            # Actually, let's save all versions properly

        # Update metadata file with all versions
        self._update_metadata_file(all_versions)

        # Create symlink to version directory for easy access
        latest_link = self.base_dir / "latest"
        if latest_link.is_symlink():
            latest_link.unlink()
        latest_link.symlink_to(version_dir)

        # Set as active if requested
        if set_as_active:
            self.set_active_version(version_str)

        logger.info(f"Saved {self.model_type} version {version_str} to {version_dir}")
        return version_str

    def load_version(self, version_str: Optional[str] = None) -> Tuple[Dict, ModelMetadata]:
        """
        Load a specific model version

        Args:
            version_str: Version to load (None = active version)

        Returns:
            (models_dict, metadata)
        """
        if version_str is None:
            version_str, metadata = self.get_active_version()
        else:
            all_versions = self.get_all_versions()
            if version_str not in all_versions:
                raise ValueError(f"Version {version_str} not found")
            metadata = all_versions[version_str]

        version_dir = self.base_dir / version_str

        # Load all .pkl files in version directory
        models = {}
        for pkl_file in version_dir.glob("*.pkl"):
            name = pkl_file.stem
            models[name] = joblib.load(pkl_file)

        logger.info(f"Loaded {self.model_type} version {version_str}")
        return models, metadata

    def set_active_version(self, version_str: str) -> None:
        """Set a version as the active production version"""
        all_versions = self.get_all_versions()
        if version_str not in all_versions:
            raise ValueError(f"Version {version_str} not found")

        with open(self.base_dir / "ACTIVE_VERSION", 'w') as f:
            f.write(version_str)

        logger.info(f"Set {self.model_type} active version to {version_str}")

    def compare_versions(self, version1: str, version2: str) -> Dict:
        """
        Compare metrics between two versions

        Returns:
            Dict with metric differences and improvements
        """
        all_versions = self.get_all_versions()

        if version1 not in all_versions or version2 not in all_versions:
            raise ValueError("One or both versions not found")

        meta1 = all_versions[version1]
        meta2 = all_versions[version2]

        comparison = {
            "version1": version1,
            "version2": version2,
            "version1_metrics": meta1.metrics,
            "version2_metrics": meta2.metrics,
            "improvements": {},
            "regressions": {},
        }

        # Compare metrics
        if "classification" in meta1.metrics and "classification" in meta2.metrics:
            auc1 = meta1.metrics["classification"].get("auc", 0)
            auc2 = meta2.metrics["classification"].get("auc", 0)
            auc_improvement = ((auc2 - auc1) / auc1 * 100) if auc1 > 0 else 0
            comparison["improvements"]["auc"] = auc_improvement

        for metric_type in ["regression", "metrics"]:
            if metric_type in meta1.metrics and metric_type in meta2.metrics:
                for metric_name in ["mae", "rmse", "r2"]:
                    if metric_name in meta1.metrics[metric_type] and metric_name in meta2.metrics[metric_type]:
                        val1 = meta1.metrics[metric_type][metric_name]
                        val2 = meta2.metrics[metric_type][metric_name]

                        if metric_name == "r2":
                            # Higher is better
                            improvement = ((val2 - val1) / max(abs(val1), 0.01) * 100) if val1 != 0 else 0
                            comparison["improvements"][metric_name] = improvement
                        else:
                            # MAE/RMSE: lower is better
                            improvement = ((val1 - val2) / val1 * 100) if val1 > 0 else 0
                            comparison["improvements"][metric_name] = improvement

        return comparison

    def get_version_history(self, limit: int = 10) -> List[Tuple[str, ModelMetadata]]:
        """Get recent version history"""
        all_versions = self.get_all_versions()
        sorted_versions = sorted(
            all_versions.items(),
            key=lambda x: x[1].created_at,
            reverse=True
        )
        return sorted_versions[:limit]

    def delete_old_versions(self, keep_count: int = 5) -> None:
        """Delete old versions, keeping only the most recent N"""
        history = self.get_version_history(limit=None)

        if len(history) <= keep_count:
            logger.info(f"Only {len(history)} versions exist, keeping all")
            return

        versions_to_delete = history[keep_count:]
        for version_str, metadata in versions_to_delete:
            version_dir = self.base_dir / version_str
            if version_dir.exists():
                shutil.rmtree(version_dir)
                logger.info(f"Deleted old version {version_str}")

    def _parse_version(self, version_str: str) -> Tuple:
        """Parse version string for comparison"""
        try:
            return version.parse(version_str).base_version.split('.')
        except:
            return (0, 0, 0)

    def _update_metadata_file(self, all_versions: Dict[str, ModelMetadata]) -> None:
        """Update metadata file with all versions"""
        metadata_dict = {v: meta.to_dict() for v, meta in all_versions.items()}
        with open(self.metadata_file, 'w') as f:
            json.dump(metadata_dict, f, indent=2, default=str)


class ModelPerformanceTracker:
    """Tracks and compares model performance over time"""

    def __init__(self, model_type: str):
        """
        Initialize performance tracker

        Args:
            model_type: "call_prediction" or "lead_prediction"
        """
        self.model_type = model_type
        self.version_manager = ModelVersionManager(model_type)
        self.performance_file = MODEL_METADATA_DIR / f"{model_type}_performance_history.json"

    def get_performance_history(self) -> List[Dict]:
        """Get performance tracking history"""
        if not self.performance_file.exists():
            return []

        with open(self.performance_file, 'r') as f:
            return json.load(f)

    def track_version_performance(self, version_str: str, evaluated_on: str, metrics: Dict, notes: str = "") -> None:
        """
        Track performance metrics for a version

        Args:
            version_str: Model version
            evaluated_on: Dataset date range or description
            metrics: Performance metrics from evaluation
            notes: Optional notes about evaluation
        """
        history = self.get_performance_history()

        entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "version": version_str,
            "evaluated_on": evaluated_on,
            "metrics": metrics,
            "notes": notes
        }

        history.append(entry)

        with open(self.performance_file, 'w') as f:
            json.dump(history, f, indent=2, default=str)

        logger.info(f"Tracked performance for {self.model_type} version {version_str}")

    def get_version_performance_trend(self, version_str: str) -> List[Dict]:
        """Get performance trend for a specific version"""
        history = self.get_performance_history()
        return [entry for entry in history if entry["version"] == version_str]

    def detect_performance_degradation(self, version_str: str, threshold_percent: float = 5.0) -> Optional[Dict]:
        """
        Detect if a version shows performance degradation

        Args:
            version_str: Version to check
            threshold_percent: % degradation threshold to flag

        Returns:
            Dict with degradation info or None if no degradation
        """
        trend = self.get_version_performance_trend(version_str)
        if len(trend) < 2:
            return None

        # Compare most recent to first
        first_eval = trend[0]
        latest_eval = trend[-1]

        degradation = {}

        # Check for metric degradation
        for metric in ["auc", "r2", "accuracy"]:
            if metric in first_eval.get("metrics", {}):
                first_val = first_eval["metrics"][metric]
                latest_val = latest_eval["metrics"].get(metric, first_val)
                change_pct = ((latest_val - first_val) / first_val * 100) if first_val != 0 else 0

                if change_pct < -threshold_percent:
                    degradation[metric] = {
                        "first": first_val,
                        "latest": latest_val,
                        "change_pct": change_pct
                    }

        return degradation if degradation else None


def generate_version_string(model_type: str, is_learned: bool = False) -> str:
    """
    Generate a new version string

    Args:
        model_type: "call_prediction" or "lead_prediction"
        is_learned: Whether this is a feedback-learned version

    Returns:
        Version string like "1.0.0" or "2.0.0_learned"
    """
    manager = ModelVersionManager(model_type)
    history = manager.get_version_history(limit=None)

    if not history:
        base_version = "1.0.0"
    else:
        latest_version = history[0][0]
        # Simple versioning: 1.0.0 → 1.1.0 → 1.2.0 → 2.0.0 → 2.0.0_learned
        parts = latest_version.split('_')[0].split('.')
        minor = int(parts[1]) + 1
        base_version = f"{parts[0]}.{minor}.0"

    if is_learned:
        return f"{base_version}_learned"
    return base_version
