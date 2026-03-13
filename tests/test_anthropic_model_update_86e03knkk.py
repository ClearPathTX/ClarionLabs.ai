"""
Tests for task 86e03knkk — ANTHROPIC_MODEL update to claude-sonnet-4-6

Validates every change made in fix/update-anthropic-model-86e03knkk:
1. settings.ANTHROPIC_MODEL default is now claude-sonnet-4-6
2. New model is registered in both pricing dicts (config.py + cost_monitoring.py)
3. Old hardcoded model string is gone from every fixed route/worker/service file
4. docker-compose.yml fallback uses new model (all 3 services)
5. .env uses new model
6. Legacy pricing entries retained for historical cost tracking
7. Intentionally-different models (haiku, vision) are untouched
"""
import os
import pathlib

# Must set env vars before any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-model-update-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest

ROOT = pathlib.Path(__file__).parent.parent

OLD_MODEL = "claude-sonnet-4-5-20250929"
NEW_MODEL = "claude-sonnet-4-6"

# Files we converted from hardcoded strings to settings.ANTHROPIC_MODEL
FIXED_FILES = [
    "app/routes/googleads_api.py",
    "app/routes/blogpost_api.py",
    "app/routes/media_api.py",
    "app/workers/insight_digest_tasks.py",
    "app/llm/llm_service.py",
    "app/llm/creative_analyzer.py",
    "app/services/copy_learning_service.py",
]

# Files intentionally kept with old model (backwards-compat pricing lookup)
LEGACY_PRICING_FILES = [
    "app/core/config.py",
    "app/llm/cost_monitoring.py",
]

# Models intentionally using a different Claude variant
INTENTIONAL_SPECIALIST_MODELS = {
    "app/llm/smart_query_parser.py": "claude-haiku-4-5-20251001",
    "app/services/vision_analyzer.py": "claude-sonnet-4-20250514",
}


# ---------------------------------------------------------------------------
# 1. settings.ANTHROPIC_MODEL default
# ---------------------------------------------------------------------------

class TestSettingsDefault:
    def test_config_py_default_is_new_model(self):
        """The hardcoded fallback string in config.py must be the new model."""
        content = (ROOT / "app/core/config.py").read_text()
        # The getenv default must reference the new model
        assert f'os.getenv("ANTHROPIC_MODEL", "{NEW_MODEL}")' in content, (
            f"config.py default is not '{NEW_MODEL}'"
        )

    def test_config_py_default_not_old_model(self):
        content = (ROOT / "app/core/config.py").read_text()
        assert f'os.getenv("ANTHROPIC_MODEL", "{OLD_MODEL}")' not in content

    def test_settings_import_resolves_new_model(self):
        """When ANTHROPIC_MODEL env var is unset, settings must return the new model."""
        saved = os.environ.pop("ANTHROPIC_MODEL", None)
        try:
            # Force fresh evaluation — reload the config module
            import importlib
            import app.core.config as cfg
            importlib.reload(cfg)
            assert cfg.settings.ANTHROPIC_MODEL == NEW_MODEL
        finally:
            if saved is not None:
                os.environ["ANTHROPIC_MODEL"] = saved
            importlib.reload(cfg)


# ---------------------------------------------------------------------------
# 2. Pricing dict registration
# ---------------------------------------------------------------------------

class TestPricingRegistration:
    def test_new_model_in_config_pricing(self):
        from app.core.config import settings
        assert NEW_MODEL in settings.ANTHROPIC_PRICING, (
            f"'{NEW_MODEL}' missing from settings.ANTHROPIC_PRICING — token cost tracking broken"
        )

    def test_new_model_pricing_has_valid_values(self):
        from app.core.config import settings
        pricing = settings.ANTHROPIC_PRICING[NEW_MODEL]
        assert "input_per_mtok_cents" in pricing
        assert "output_per_mtok_cents" in pricing
        assert pricing["input_per_mtok_cents"] > 0
        assert pricing["output_per_mtok_cents"] > 0

    def test_new_model_in_cost_monitoring(self):
        from app.llm.cost_monitoring import MODEL_PRICING
        assert NEW_MODEL in MODEL_PRICING, (
            f"'{NEW_MODEL}' missing from cost_monitoring.MODEL_PRICING"
        )

    def test_cost_monitoring_pricing_has_valid_values(self):
        from app.llm.cost_monitoring import MODEL_PRICING
        pricing = MODEL_PRICING[NEW_MODEL]
        assert pricing["input"] > 0
        assert pricing["output"] > 0


# ---------------------------------------------------------------------------
# 3. Old hardcoded model string removed from fixed files
# ---------------------------------------------------------------------------

class TestHardcodedModelRemoved:
    @pytest.mark.parametrize("rel_path", FIXED_FILES)
    def test_old_model_not_in_file(self, rel_path):
        content = (ROOT / rel_path).read_text()
        assert OLD_MODEL not in content, (
            f"{rel_path} still contains hardcoded '{OLD_MODEL}'"
        )

    @pytest.mark.parametrize("rel_path", FIXED_FILES)
    def test_file_uses_settings_or_new_model(self, rel_path):
        """Each fixed file must reference settings.ANTHROPIC_MODEL or the new model fallback."""
        content = (ROOT / rel_path).read_text()
        uses_settings = "settings.ANTHROPIC_MODEL" in content
        uses_getenv_new = f'os.getenv("ANTHROPIC_MODEL", "{NEW_MODEL}")' in content
        assert uses_settings or uses_getenv_new, (
            f"{rel_path} neither uses 'settings.ANTHROPIC_MODEL' nor the new model getenv fallback"
        )


# ---------------------------------------------------------------------------
# 4. docker-compose.yml — all 3 service defaults updated
# ---------------------------------------------------------------------------

class TestDockerCompose:
    def setup_method(self):
        self.content = (ROOT / "docker-compose.yml").read_text()

    def test_no_old_model_default(self):
        old_pattern = f"ANTHROPIC_MODEL=${{ANTHROPIC_MODEL:-{OLD_MODEL}}}"
        assert old_pattern not in self.content, (
            f"docker-compose.yml still has old default: {old_pattern}"
        )

    def test_new_model_default_present(self):
        new_pattern = f"ANTHROPIC_MODEL=${{ANTHROPIC_MODEL:-{NEW_MODEL}}}"
        assert new_pattern in self.content, (
            f"docker-compose.yml missing new default: {new_pattern}"
        )

    def test_new_model_default_appears_three_times(self):
        """Backend + celery worker + celery beat must all be updated."""
        new_pattern = f"ANTHROPIC_MODEL=${{ANTHROPIC_MODEL:-{NEW_MODEL}}}"
        count = self.content.count(new_pattern)
        assert count == 3, (
            f"Expected 3 occurrences of new default in docker-compose.yml, found {count}"
        )


# ---------------------------------------------------------------------------
# 5. .env file
# ---------------------------------------------------------------------------

class TestEnvFile:
    def test_env_model_is_new(self):
        env_path = ROOT / ".env"
        if not env_path.exists():
            pytest.skip(".env not present (expected in CI)")
        for line in env_path.read_text().splitlines():
            if line.startswith("ANTHROPIC_MODEL="):
                assert line.strip() == f"ANTHROPIC_MODEL={NEW_MODEL}", (
                    f".env has '{line.strip()}', expected 'ANTHROPIC_MODEL={NEW_MODEL}'"
                )
                return
        pytest.fail("ANTHROPIC_MODEL line not found in .env")


# ---------------------------------------------------------------------------
# 6. Legacy pricing retained (historical cost tracking must not break)
# ---------------------------------------------------------------------------

class TestLegacyPricingRetained:
    def test_old_model_in_config_pricing(self):
        """Old model must remain in pricing dict for historical records."""
        from app.core.config import settings
        assert OLD_MODEL in settings.ANTHROPIC_PRICING, (
            f"Removed legacy pricing for '{OLD_MODEL}' — historical token cost lookups will break"
        )

    def test_old_model_in_cost_monitoring(self):
        from app.llm.cost_monitoring import MODEL_PRICING
        assert OLD_MODEL in MODEL_PRICING, (
            f"Removed legacy pricing for '{OLD_MODEL}' — historical token cost lookups will break"
        )


# ---------------------------------------------------------------------------
# 7. Specialist models untouched
# ---------------------------------------------------------------------------

class TestSpecialistModelsUntouched:
    @pytest.mark.parametrize("rel_path,expected_model", INTENTIONAL_SPECIALIST_MODELS.items())
    def test_specialist_model_unchanged(self, rel_path, expected_model):
        """Haiku (speed) and vision-specific models must not have been changed."""
        content = (ROOT / rel_path).read_text()
        assert expected_model in content, (
            f"{rel_path} no longer contains intentional specialist model '{expected_model}'"
        )
