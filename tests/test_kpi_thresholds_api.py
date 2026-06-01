"""Unit tests for kpi_thresholds_api (Epic 12 — benchmarks).

Focus on the ThresholdPayload band validator + the platform/metric
allow-list helper, mirroring test_facility_goals.py (the live route is thin;
end-to-end DB exercise is in test_kpi_thresholds.py via BaselineResolver).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from pydantic import ValidationError


class TestThresholdPayloadValidation:
    def test_happy_path(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        out = ThresholdPayload(
            bands=[
                {"tier": "good", "min": 0, "max": 50, "label": "fine"},
                {"tier": "action", "min": 50, "label": "high"},
            ],
            direction="lower_is_better",
        )
        assert len(out.bands) == 2
        assert out.bands[0].tier == "good"

    def test_rejects_unknown_tier(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError) as ei:
            ThresholdPayload(bands=[{"tier": "great", "max": 30}, {"tier": "good", "min": 30}])
        assert "tier must be one of" in str(ei.value)

    def test_rejects_open_open_band(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError) as ei:
            ThresholdPayload(
                bands=[{"tier": "good"}, {"tier": "action", "min": 50}]
            )
        assert "at least one of min/max" in str(ei.value)

    def test_rejects_min_ge_max(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError) as ei:
            ThresholdPayload(
                bands=[
                    {"tier": "good", "min": 50, "max": 30},
                    {"tier": "action", "min": 50},
                ]
            )
        assert "min must be < max" in str(ei.value)

    def test_rejects_duplicate_tier(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError) as ei:
            ThresholdPayload(
                bands=[
                    {"tier": "good", "max": 30},
                    {"tier": "good", "min": 30},
                ]
            )
        assert "at most once" in str(ei.value)

    def test_rejects_too_few_bands(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError):
            ThresholdPayload(bands=[{"tier": "good", "max": 30}])

    def test_rejects_bad_direction(self):
        from app.routes.kpi_thresholds_api import ThresholdPayload

        with pytest.raises(ValidationError) as ei:
            ThresholdPayload(
                bands=[{"tier": "good", "max": 30}, {"tier": "action", "min": 30}],
                direction="sideways",
            )
        assert "direction must be one of" in str(ei.value)


class TestPlatformMetricAllowList:
    def test_unknown_platform_422(self):
        from app.routes.kpi_thresholds_api import _validate_platform_metric

        with pytest.raises(HTTPException) as ei:
            _validate_platform_metric("tiktok_ads", "cpl")
        assert ei.value.status_code == 422

    def test_unknown_metric_422(self):
        from app.routes.kpi_thresholds_api import _validate_platform_metric

        with pytest.raises(HTTPException) as ei:
            _validate_platform_metric("meta_ads", "made_up_metric")
        assert ei.value.status_code == 422

    def test_known_pair_passes(self):
        from app.routes.kpi_thresholds_api import _validate_platform_metric

        # meta_ads.cpl is defined in kpi_baselines.yaml — should not raise.
        _validate_platform_metric("meta_ads", "cpl")
