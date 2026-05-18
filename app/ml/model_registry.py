"""
ML Model Registry — DB-backed versioning, A/B testing, and prediction routing.

Replaces the filesystem-only ModelVersionManager with a queryable
PostgreSQL-backed registry.  Every train/save call writes a row to
ml_model_versions; A/B tests are configured in ml_ab_tests; per-prediction
logs land in ml_predictions_log so test results are computable post-hoc.

Public classes:
    UnifiedModelVersionManager  – register, activate, load, compare versions
    ABTestManager               – create/start/stop tests, route predictions,
                                  compute Welch t-test significance
    PredictionRouter            – thin wrapper: auto-detects running tests and
                                  returns the correct version_id + test_id
"""

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
from loguru import logger
from scipy import stats
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import MLABTest, MLModelVersion, MLPredictionLog

MODELS_BASE_DIR = Path("./models")

VALID_MODEL_TYPES = [
    "lead",
    "creative",
    "fatigue",
    "demographic",
    "anomaly",
    "call_prediction",
    "lead_prediction",
]


def _compute_file_hash(path: str) -> Optional[str]:
    """SHA-256 hash of a file for integrity checks."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


# =============================================================================
# UnifiedModelVersionManager
# =============================================================================

class UnifiedModelVersionManager:
    """
    DB-backed model version manager.

    Saves model pkl files to disk (./models/<model_type>/<version>/) AND
    registers every version in ml_model_versions so they are queryable,
    auditable, and linkable to A/B tests.

    Also writes the legacy ACTIVE_VERSION flat-file for backward compat
    with old model loaders that haven't been migrated yet.
    """

    def __init__(self, model_type: str, db: Session):
        self.model_type = model_type
        self.db = db
        self.model_dir = MODELS_BASE_DIR / model_type

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register_version(
        self,
        models: Dict[str, Any],
        version_string: str,
        metrics: Optional[Dict] = None,
        training_params: Optional[Dict] = None,
        training_data_info: Optional[Dict] = None,
        feature_columns: Optional[List[str]] = None,
        feedback_source: Optional[str] = None,
        parent_version_string: Optional[str] = None,
        notes: str = "",
        set_as_active: bool = False,
        created_by_user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        training_started_at: Optional[datetime] = None,
    ) -> MLModelVersion:
        """
        Persist model artifacts to disk and create an ml_model_versions row.

        Args:
            models:               Dict of {name: object} — each entry is
                                  joblib-dumped to <version_dir>/<name>.pkl.
            version_string:       Semantic version, e.g. "1.2.0" or "1.2.0_learned".
            metrics:              Training/eval metrics dict (mae, rmse, auc, …).
            training_params:      Hyperparameters used during training.
            training_data_info:   Metadata about the training dataset.
            feature_columns:      Ordered list of feature names.
            feedback_source:      "ml_change_learnings", "manual", "scheduled", etc.
            parent_version_string: version_string of the previous version for lineage.
            notes:                Free-text notes.
            set_as_active:        Promote this version to active immediately.
            created_by_user_id:   Audit trail.
            organization_id:      Org-scoped models (None = global).
            training_started_at:  When training began (for duration calc).

        Returns:
            The newly created MLModelVersion row.
        """
        version_dir = self.model_dir / version_string
        version_dir.mkdir(parents=True, exist_ok=True)

        primary_path: Optional[str] = None
        for name, obj in models.items():
            path = version_dir / f"{name}.pkl"
            joblib.dump(obj, path)
            if primary_path is None:
                primary_path = str(path)

        # Verify pkls actually landed before committing the DB row.
        # Why: an empty/Noneish models dict + a swallowed exception in the
        # caller would otherwise produce a registered-but-unloadable version,
        # which masked itself for ~8 weeks on the creative model.
        landed = sorted(version_dir.glob("*.pkl"))
        if not landed:
            raise FileNotFoundError(
                f"register_version wrote zero .pkl files to {version_dir} "
                f"for {self.model_type} v{version_string}. Refusing to "
                f"register a row that points at an empty artifact directory."
            )

        model_file_hash = _compute_file_hash(primary_path) if primary_path else None

        completed_at = datetime.utcnow()
        duration_s: Optional[int] = None
        if training_started_at:
            duration_s = int((completed_at - training_started_at).total_seconds())

        # Resolve parent FK
        parent_id: Optional[int] = None
        if parent_version_string:
            parent = (
                self.db.query(MLModelVersion)
                .filter_by(model_type=self.model_type, version_string=parent_version_string)
                .first()
            )
            parent_id = parent.id if parent else None

        row = MLModelVersion(
            model_type=self.model_type,
            version_string=version_string,
            status="registered",
            is_active=False,
            training_started_at=training_started_at,
            training_completed_at=completed_at,
            training_duration_seconds=duration_s,
            training_params=training_params or {},
            training_data_info=training_data_info or {},
            metrics=metrics or {},
            feature_columns=feature_columns or [],
            parent_version_id=parent_id,
            feedback_source=feedback_source,
            model_file_path=str(version_dir),
            model_file_hash=model_file_hash,
            notes=notes,
            created_by_user_id=created_by_user_id,
            organization_id=organization_id,
        )
        self.db.add(row)
        self.db.flush()  # populate row.id before potential activate call

        if set_as_active:
            self._set_active(row)

        self.db.commit()
        self.db.refresh(row)
        logger.info(
            f"[model-registry] Registered {self.model_type} v{version_string} "
            f"(id={row.id}, active={row.is_active})"
        )
        return row

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def list_versions(
        self,
        status: Optional[str] = None,
        limit: int = 20,
    ) -> List[MLModelVersion]:
        """List versions newest-first, optionally filtered by status."""
        q = self.db.query(MLModelVersion).filter_by(model_type=self.model_type)
        if status:
            q = q.filter_by(status=status)
        return q.order_by(MLModelVersion.created_at.desc()).limit(limit).all()

    def get_version(self, version_id: int) -> Optional[MLModelVersion]:
        return (
            self.db.query(MLModelVersion)
            .filter_by(id=version_id, model_type=self.model_type)
            .first()
        )

    def get_active_version(self) -> Optional[MLModelVersion]:
        return (
            self.db.query(MLModelVersion)
            .filter_by(model_type=self.model_type, is_active=True)
            .first()
        )

    def next_version_string(self, is_learned: bool = False) -> str:
        """
        Auto-generate the next version string based on existing DB entries.

        Pattern: 1.0.0 → 1.1.0 → 1.2.0 → ...
        Appends '_learned' suffix when is_learned=True.
        """
        latest = self.list_versions(limit=1)
        if not latest:
            base = "1.0.0"
        else:
            parts = latest[0].version_string.split("_")[0].split(".")
            try:
                base = f"{parts[0]}.{int(parts[1]) + 1}.0"
            except (IndexError, ValueError):
                base = "1.0.0"
        return f"{base}_learned" if is_learned else base

    # ------------------------------------------------------------------
    # Activation
    # ------------------------------------------------------------------

    def activate_version(self, version_id: int) -> MLModelVersion:
        """
        Atomically promote a version to active.
        Previous active version is archived.
        """
        version = self.get_version(version_id)
        if not version:
            raise ValueError(
                f"Version id={version_id} not found for model_type={self.model_type}"
            )
        self._set_active(version)
        self.db.commit()
        self.db.refresh(version)
        logger.info(
            f"[model-registry] Activated {self.model_type} v{version.version_string}"
        )
        return version

    def _set_active(self, target: MLModelVersion) -> None:
        """Deactivate all versions for this model_type, then activate target (no commit)."""
        self.db.query(MLModelVersion).filter(
            MLModelVersion.model_type == self.model_type,
            MLModelVersion.is_active == True,  # noqa: E712
        ).update(
            {"is_active": False, "status": "archived"},
            synchronize_session="fetch",
        )
        target.is_active = True
        target.status = "active"

        # Backward compat: also write ACTIVE_VERSION flat file
        active_file = self.model_dir / "ACTIVE_VERSION"
        active_file.parent.mkdir(parents=True, exist_ok=True)
        active_file.write_text(target.version_string)

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------

    def load_version(
        self, version_string: Optional[str] = None
    ) -> Tuple[Dict[str, Any], MLModelVersion]:
        """
        Load pkl files for a given version (default: active version).

        Returns:
            (models_dict, MLModelVersion row)
            where models_dict keys are the pkl file stems.
        """
        if version_string is None:
            row = self.get_active_version()
            if row is None:
                raise FileNotFoundError(
                    f"No active version found for model_type={self.model_type}"
                )
        else:
            row = (
                self.db.query(MLModelVersion)
                .filter_by(model_type=self.model_type, version_string=version_string)
                .first()
            )
            if row is None:
                raise ValueError(
                    f"Version '{version_string}' not found for model_type={self.model_type}"
                )

        version_dir = Path(row.model_file_path)
        if not version_dir.exists():
            raise FileNotFoundError(
                f"Model artifact directory missing for {self.model_type} "
                f"v{row.version_string} (id={row.id}): {version_dir} does not exist."
            )

        pkl_files = sorted(version_dir.glob("*.pkl"))
        if not pkl_files:
            raise FileNotFoundError(
                f"Model artifact directory empty for {self.model_type} "
                f"v{row.version_string} (id={row.id}): no .pkl files in {version_dir}."
            )

        models: Dict[str, Any] = {}
        for pkl_file in pkl_files:
            models[pkl_file.stem] = joblib.load(pkl_file)

        return models, row

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------

    def compare_versions(self, version_id_a: int, version_id_b: int) -> Dict:
        """
        Side-by-side metric comparison for two versions.

        Positive improvement_pct means version B is better than A.
        For error metrics (mae, rmse): lower is better, so positive = B reduced error.
        For quality metrics (auc, r2): higher is better, so positive = B increased score.
        """
        a = self.get_version(version_id_a)
        b = self.get_version(version_id_b)
        if not a or not b:
            raise ValueError(
                f"One or both version IDs not found: {version_id_a}, {version_id_b}"
            )

        def _flatten(d: Dict, prefix: str = "") -> Dict[str, float]:
            out: Dict[str, float] = {}
            for k, v in d.items():
                if isinstance(v, dict):
                    out.update(_flatten(v, f"{prefix}{k}_"))
                elif isinstance(v, (int, float)):
                    out[f"{prefix}{k}"] = float(v)
            return out

        flat_a = _flatten(a.metrics or {})
        flat_b = _flatten(b.metrics or {})
        improvements: Dict[str, Optional[float]] = {}

        for key in set(flat_a) | set(flat_b):
            val_a = flat_a.get(key)
            val_b = flat_b.get(key)
            if val_a and val_b and val_a != 0:
                if any(x in key for x in ("mae", "rmse", "loss", "error")):
                    # Lower is better
                    improvements[key] = round((val_a - val_b) / val_a * 100, 2)
                else:
                    # Higher is better (auc, r2, f1, accuracy, …)
                    improvements[key] = round((val_b - val_a) / abs(val_a) * 100, 2)

        return {
            "version_a": {
                "id": a.id,
                "version": a.version_string,
                "status": a.status,
                "metrics": a.metrics,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            },
            "version_b": {
                "id": b.id,
                "version": b.version_string,
                "status": b.status,
                "metrics": b.metrics,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            },
            "improvements_b_over_a_pct": improvements,
            "active_version": (
                a.version_string
                if a.is_active
                else b.version_string
                if b.is_active
                else None
            ),
        }


# =============================================================================
# ABTestManager
# =============================================================================

class ABTestManager:
    """
    Create, run, and evaluate A/B tests between two model versions.

    Traffic routing is deterministic: hash(routing_key) % 100 is compared
    against treatment_split_pct so the same routing_key always goes to the
    same arm within a test.

    After collecting enough predictions with actual_value back-filled, call
    get_test_results() to compute per-arm MAE/RMSE and a Welch t-test.
    """

    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def create_test(
        self,
        model_type: str,
        test_name: str,
        control_version_id: int,
        treatment_version_id: int,
        split_pct: int = 50,
        split_rule: str = "random",
        primary_metric: str = "mae",
        min_sample_size: int = 100,
        description: str = "",
        notes: str = "",
        created_by_user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> MLABTest:
        """
        Create a new A/B test in 'draft' status.

        Args:
            split_pct: Percentage of traffic routed to *treatment* (0-100).
                       Remainder goes to control.
        """
        test = MLABTest(
            model_type=model_type,
            test_name=test_name,
            description=description,
            status="draft",
            control_version_id=control_version_id,
            treatment_version_id=treatment_version_id,
            control_split_pct=100 - split_pct,
            treatment_split_pct=split_pct,
            split_rule=split_rule,
            primary_metric=primary_metric,
            min_sample_size=min_sample_size,
            notes=notes,
            created_by_user_id=created_by_user_id,
            organization_id=organization_id,
        )
        self.db.add(test)
        self.db.commit()
        self.db.refresh(test)
        logger.info(f"[ab-test] Created '{test_name}' (id={test.id})")
        return test

    def start_test(self, test_id: int) -> MLABTest:
        test = self._get_or_raise(test_id)
        if test.status not in ("draft", "paused"):
            raise ValueError(f"Cannot start test in status '{test.status}'")
        test.status = "running"
        test.started_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(test)
        logger.info(f"[ab-test] Started test id={test_id}")
        return test

    def stop_test(self, test_id: int) -> MLABTest:
        test = self._get_or_raise(test_id)
        if test.status != "running":
            raise ValueError(f"Cannot stop test in status '{test.status}'")
        test.status = "completed"
        test.ended_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(test)
        logger.info(f"[ab-test] Stopped test id={test_id}")
        return test

    def cancel_test(self, test_id: int) -> MLABTest:
        test = self._get_or_raise(test_id)
        test.status = "cancelled"
        test.ended_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(test)
        logger.info(f"[ab-test] Cancelled test id={test_id}")
        return test

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------

    def route_prediction(self, test_id: int, routing_key: str) -> int:
        """
        Deterministically return control_version_id or treatment_version_id.

        Uses MD5(routing_key) % 100 vs treatment_split_pct for consistent
        assignment of the same routing_key to the same arm.

        If the test is not running, always returns control_version_id.
        """
        test = self._get_or_raise(test_id)
        if test.status != "running":
            return test.control_version_id
        bucket = int(hashlib.md5(routing_key.encode()).hexdigest(), 16) % 100
        return (
            test.treatment_version_id
            if bucket < test.treatment_split_pct
            else test.control_version_id
        )

    # ------------------------------------------------------------------
    # Prediction logging
    # ------------------------------------------------------------------

    def log_prediction(
        self,
        ab_test_id: Optional[int],
        model_version_id: int,
        model_type: str,
        prediction_value: float,
        actual_value: Optional[float] = None,
        user_id: Optional[int] = None,
        account_id: Optional[str] = None,
        campaign_id: Optional[str] = None,
        ad_id: Optional[str] = None,
        prediction_input: Optional[Dict] = None,
    ) -> MLPredictionLog:
        residual = (
            (actual_value - prediction_value) if actual_value is not None else None
        )
        log = MLPredictionLog(
            ab_test_id=ab_test_id,
            model_type=model_type,
            model_version_id=model_version_id,
            prediction_value=prediction_value,
            actual_value=actual_value,
            residual=residual,
            user_id=user_id,
            account_id=account_id,
            campaign_id=campaign_id,
            ad_id=ad_id,
            prediction_input=prediction_input,
        )
        self.db.add(log)
        self.db.commit()
        return log

    # ------------------------------------------------------------------
    # Results + significance
    # ------------------------------------------------------------------

    def get_test_results(self, test_id: int) -> Dict:
        """
        Compute per-arm metrics and Welch t-test significance.

        Persists p_value + is_statistically_significant back to the test row.

        Returns a dict with:
            control / treatment arm metrics (n, mae, rmse, mean_prediction, mean_actual)
            p_value, is_statistically_significant, improvement_pct
            recommendation string
        """
        test = self._get_or_raise(test_id)

        ctrl_logs = (
            self.db.query(MLPredictionLog)
            .filter_by(ab_test_id=test_id, model_version_id=test.control_version_id)
            .all()
        )
        trt_logs = (
            self.db.query(MLPredictionLog)
            .filter_by(ab_test_id=test_id, model_version_id=test.treatment_version_id)
            .all()
        )

        def _arm_metrics(logs: List[MLPredictionLog]) -> Dict:
            with_actuals = [l for l in logs if l.actual_value is not None]
            if not with_actuals:
                return {
                    "n_total": len(logs),
                    "n_with_actuals": 0,
                    "mae": None,
                    "rmse": None,
                    "mean_prediction": None,
                    "mean_actual": None,
                }
            errors = [abs(l.actual_value - l.prediction_value) for l in with_actuals]
            sq_errors = [(l.actual_value - l.prediction_value) ** 2 for l in with_actuals]
            return {
                "n_total": len(logs),
                "n_with_actuals": len(with_actuals),
                "mae": round(float(np.mean(errors)), 4),
                "rmse": round(float(np.sqrt(np.mean(sq_errors))), 4),
                "mean_prediction": round(
                    float(np.mean([l.prediction_value for l in with_actuals])), 4
                ),
                "mean_actual": round(
                    float(np.mean([l.actual_value for l in with_actuals])), 4
                ),
            }

        ctrl_m = _arm_metrics(ctrl_logs)
        trt_m = _arm_metrics(trt_logs)

        # Welch t-test on absolute errors (requires ≥ 10 samples per arm)
        p_value: Optional[float] = None
        is_significant: Optional[bool] = None
        improvement_pct: Optional[float] = None

        ctrl_errors = [
            abs(l.actual_value - l.prediction_value)
            for l in ctrl_logs
            if l.actual_value is not None
        ]
        trt_errors = [
            abs(l.actual_value - l.prediction_value)
            for l in trt_logs
            if l.actual_value is not None
        ]

        if len(ctrl_errors) >= 10 and len(trt_errors) >= 10:
            _, p_val = stats.ttest_ind(ctrl_errors, trt_errors, equal_var=False)
            p_value = round(float(p_val), 4)
            is_significant = p_value < 0.05

        if ctrl_m["mae"] and trt_m["mae"] and ctrl_m["mae"] > 0:
            improvement_pct = round(
                (ctrl_m["mae"] - trt_m["mae"]) / ctrl_m["mae"] * 100, 2
            )

        meets_min = (
            ctrl_m["n_total"] >= (test.min_sample_size or 0)
            and trt_m["n_total"] >= (test.min_sample_size or 0)
        )

        result = {
            "test_id": test_id,
            "test_name": test.test_name,
            "model_type": test.model_type,
            "status": test.status,
            "started_at": test.started_at.isoformat() if test.started_at else None,
            "ended_at": test.ended_at.isoformat() if test.ended_at else None,
            "control": {"version_id": test.control_version_id, **ctrl_m},
            "treatment": {"version_id": test.treatment_version_id, **trt_m},
            "primary_metric": test.primary_metric,
            "improvement_pct": improvement_pct,
            "p_value": p_value,
            "is_statistically_significant": is_significant,
            "meets_min_sample_size": meets_min,
            "recommendation": self._recommend(improvement_pct, is_significant, meets_min),
        }

        # Persist stats back to the test row
        if p_value is not None:
            test.p_value = p_value
            test.is_statistically_significant = is_significant
        if ctrl_m["mae"] is not None:
            test.control_mean = ctrl_m["mae"]
        if trt_m["mae"] is not None:
            test.treatment_mean = trt_m["mae"]

        # Set winner FK when result is conclusive
        if is_significant and improvement_pct is not None:
            if improvement_pct > 5:
                test.winner_version_id = test.treatment_version_id
            elif improvement_pct < -5:
                test.winner_version_id = test.control_version_id

        self.db.commit()

        return result

    # ------------------------------------------------------------------
    # List
    # ------------------------------------------------------------------

    def list_tests(
        self,
        model_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 20,
    ) -> List[MLABTest]:
        q = self.db.query(MLABTest)
        if model_type:
            q = q.filter_by(model_type=model_type)
        if status:
            q = q.filter_by(status=status)
        return q.order_by(MLABTest.created_at.desc()).limit(limit).all()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_or_raise(self, test_id: int) -> MLABTest:
        test = self.db.query(MLABTest).filter_by(id=test_id).first()
        if not test:
            raise ValueError(f"A/B test id={test_id} not found")
        return test

    @staticmethod
    def _recommend(
        improvement_pct: Optional[float],
        is_significant: Optional[bool],
        meets_min_sample: bool,
    ) -> str:
        if not meets_min_sample:
            return "Collect more data before concluding — minimum sample size not yet reached."
        if improvement_pct is None:
            return "No actual values back-filled yet — cannot compute recommendation."
        if is_significant and improvement_pct > 5:
            return (
                f"Treatment is significantly better ({improvement_pct:+.1f}% MAE reduction). "
                f"Promote treatment to active version."
            )
        if is_significant and improvement_pct < -5:
            return (
                f"Treatment is significantly worse ({improvement_pct:+.1f}% MAE increase). "
                f"Keep control version."
            )
        if not is_significant:
            return "No statistically significant difference yet. Continue collecting predictions."
        return f"Marginal difference ({improvement_pct:+.1f}%). Monitor and decide based on business priorities."


# =============================================================================
# PredictionRouter
# =============================================================================

class PredictionRouter:
    """
    Routes a prediction request to the correct model version.

    Priority:
      1. Explicit ab_test_id passed by caller
      2. Any currently running A/B test for this model_type (auto-detect)
      3. Active version

    Returns (version_id, ab_test_id_used) where ab_test_id_used is None
    when routing falls back to the active version.
    """

    def __init__(self, db: Session):
        self.db = db
        self.ab_manager = ABTestManager(db)

    def get_version_for_request(
        self,
        model_type: str,
        routing_key: str,
        ab_test_id: Optional[int] = None,
    ) -> Tuple[Optional[int], Optional[int]]:
        """
        Returns (version_id, ab_test_id_used).

        Args:
            model_type:   One of VALID_MODEL_TYPES.
            routing_key:  Deterministic key for consistent routing
                          (e.g. str(user_id) or str(account_id)).
            ab_test_id:   If provided, route within this specific test.

        Returns:
            (version_id, ab_test_id) — ab_test_id is None if no test is active.
        """
        # 1. Explicit test
        if ab_test_id:
            version_id = self.ab_manager.route_prediction(ab_test_id, routing_key)
            return version_id, ab_test_id

        # 2. Auto-detect running test
        running = (
            self.db.query(MLABTest)
            .filter_by(model_type=model_type, status="running")
            .first()
        )
        if running:
            version_id = self.ab_manager.route_prediction(running.id, routing_key)
            return version_id, running.id

        # 3. Active version
        active = (
            self.db.query(MLModelVersion)
            .filter_by(model_type=model_type, is_active=True)
            .first()
        )
        if active:
            return active.id, None

        return None, None
