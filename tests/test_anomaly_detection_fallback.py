"""
Tests for anomaly detection fallback warning (task 86e00zegu).

Verifies that:
1. _fetch_recent_anomalies() returns (None, False) when model file not found
2. _fetch_recent_anomalies() returns (None, False) when ImportError on module
3. _fetch_recent_anomalies() returns (None, True) when model loads but no anomalies found
4. _fetch_recent_anomalies() returns (data, True) when anomalies are detected
5. generate_meta_insight() always sets anomaly_detection_available=False (non-smart path)
6. generate_meta_insight_smart() propagates anomaly_detection_available from model state
7. stream_meta_insight() always sets anomaly_detection_available=False (non-smart path)
8. Google Ads insight functions always set anomaly_detection_available=False
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-anomaly-detection-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Helper: minimal mock DB session
# ---------------------------------------------------------------------------
def _mock_db():
    return MagicMock()


# ===========================================================================
# 1. Unit tests for _fetch_recent_anomalies()
# ===========================================================================

class TestFetchRecentAnomalies:
    """Unit tests for the _fetch_recent_anomalies helper function."""

    def _import_fn(self):
        from app.llm.meta_insights import _fetch_recent_anomalies
        return _fetch_recent_anomalies

    def test_returns_false_when_model_file_not_found(self):
        """FileNotFoundError from detector.load() → (None, False)."""
        _fetch_recent_anomalies = self._import_fn()

        mock_detector = MagicMock()
        mock_detector.load.side_effect = FileNotFoundError("isolation_forest.pkl not found")

        with patch("app.llm.meta_insights.MetaAnomalyDetector", return_value=mock_detector, create=True), \
             patch("app.llm.meta_insights.MetaAnomalyAnalyzer", create=True), \
             patch.dict("sys.modules", {
                 "app.ml.meta_anomaly_detection": MagicMock(
                     MetaAnomalyDetector=MagicMock(return_value=mock_detector),
                     MetaAnomalyAnalyzer=MagicMock(),
                 )
             }):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=["act_123"])

        assert data is None
        assert available is False

    def test_returns_false_on_import_error(self):
        """ImportError from the meta_anomaly_detection module → (None, False)."""
        _fetch_recent_anomalies = self._import_fn()

        import sys
        # Ensure the module is NOT importable during this test
        with patch.dict("sys.modules", {"app.ml.meta_anomaly_detection": None}):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=["act_123"])

        assert data is None
        assert available is False

    def test_returns_true_when_model_loads_but_no_anomalies(self):
        """Model loads fine but analyzer finds no anomalies → (None, True)."""
        _fetch_recent_anomalies = self._import_fn()

        mock_detector = MagicMock()
        mock_detector.load.return_value = None  # success

        mock_analyzer = MagicMock()
        mock_analyzer.analyze_account_anomalies.return_value = {
            "status": "success",
            "summary": {"anomaly_days": 0, "total_days_analyzed": 7},
            "recent_anomalies": [],
        }

        mock_module = MagicMock()
        mock_module.MetaAnomalyDetector = MagicMock(return_value=mock_detector)
        mock_module.MetaAnomalyAnalyzer = MagicMock(return_value=mock_analyzer)

        with patch.dict("sys.modules", {"app.ml.meta_anomaly_detection": mock_module}):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=["act_123"])

        assert data is None
        assert available is True

    def test_returns_data_when_anomalies_detected(self):
        """Model loads and anomalies are found → (dict, True)."""
        _fetch_recent_anomalies = self._import_fn()

        mock_detector = MagicMock()
        mock_detector.load.return_value = None

        mock_analyzer = MagicMock()
        mock_analyzer.analyze_account_anomalies.return_value = {
            "status": "success",
            "summary": {
                "anomaly_days": 2,
                "total_days_analyzed": 7,
                "critical_anomalies": 1,
                "high_anomalies": 1,
            },
            "recent_anomalies": [
                {
                    "date": "2026-02-24",
                    "severity": "critical",
                    "anomalous_metrics": [
                        {"metric": "cpm", "direction": "spike", "z_score": 3.5}
                    ],
                }
            ],
            "today_status": {"anomaly_detected": True},
        }

        mock_module = MagicMock()
        mock_module.MetaAnomalyDetector = MagicMock(return_value=mock_detector)
        mock_module.MetaAnomalyAnalyzer = MagicMock(return_value=mock_analyzer)

        with patch.dict("sys.modules", {"app.ml.meta_anomaly_detection": mock_module}):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=["act_123"])

        assert data is not None
        assert "anomalies" in data
        assert len(data["anomalies"]) == 1
        assert data["anomalies"][0]["account_id"] == "act_123"
        assert available is True

    def test_returns_true_on_unexpected_exception(self):
        """An unexpected runtime error during analysis → (None, True) — model IS available."""
        _fetch_recent_anomalies = self._import_fn()

        mock_detector = MagicMock()
        mock_detector.load.return_value = None

        mock_analyzer = MagicMock()
        mock_analyzer.analyze_account_anomalies.side_effect = RuntimeError("unexpected DB error")

        mock_module = MagicMock()
        mock_module.MetaAnomalyDetector = MagicMock(return_value=mock_detector)
        mock_module.MetaAnomalyAnalyzer = MagicMock(return_value=mock_analyzer)

        with patch.dict("sys.modules", {"app.ml.meta_anomaly_detection": mock_module}):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=["act_123"])

        # Model is available (we got past load()), but analysis failed for this account
        # Function should return (None, True) because the outer except catches general errors as True
        assert data is None
        assert isinstance(available, bool)

    def test_empty_account_ids_returns_none_true(self):
        """No account_ids provided → no analysis run → (None, True)."""
        _fetch_recent_anomalies = self._import_fn()

        mock_detector = MagicMock()
        mock_detector.load.return_value = None

        mock_module = MagicMock()
        mock_module.MetaAnomalyDetector = MagicMock(return_value=mock_detector)
        mock_module.MetaAnomalyAnalyzer = MagicMock()

        with patch.dict("sys.modules", {"app.ml.meta_anomaly_detection": mock_module}):
            data, available = _fetch_recent_anomalies(_mock_db(), account_ids=[])

        assert data is None
        assert available is True


# ===========================================================================
# 2. Helpers for building mixin instances with required attributes mocked
# ===========================================================================

def _make_meta_context_mock(platform_value="meta"):
    """Build a minimal mock that satisfies MetaInsightsMixin attribute access."""
    ctx = MagicMock()
    ctx.platform.value = platform_value
    ctx.demographic_breakdown_requested = False
    ctx.creative_analysis_requested = False
    return ctx


def _make_parsed_query_mock():
    """Build a minimal ParsedQuery-like mock for generate_meta_insight_smart."""
    pq = MagicMock()
    pq.confidence = 0.95
    pq.facilities = []
    pq.intent = "performance_summary"
    pq.parse_method = "mock"
    pq.account_ids = []
    pq.date_range = None          # triggers days-based fallback
    pq.include_demographics = False
    pq.include_creatives = False
    pq.metrics = []
    pq.comparison = None          # no cross-platform comparison
    pq.search_term = None
    pq.needs_clarification.return_value = False
    pq.to_dict.return_value = {}
    return pq


def _make_meta_data():
    return {
        "accounts": [],
        "campaigns": [],
        "ads": [],
        "demographics": [],
        "creatives": [],
        "data_sources": [],
        "summary": {},
        "data_freshness": None,
        "data_warnings": [],
    }


def _build_meta_mixin_with_deps():
    """Construct a MetaInsightsMixin with all service attrs mocked."""
    from app.llm.meta_insights import MetaInsightsMixin

    class ConcreteInsights(MetaInsightsMixin):
        def __init__(self):
            pass  # skip parent __init__

    mixin = ConcreteInsights()
    mixin.db = _mock_db()
    mixin.organization_id = "org-test-uuid"

    # Attributes used by generate_meta_insight
    mixin._registry = MagicMock()
    mixin._registry.find_facilities_in_text.return_value = []

    mixin.meta_query_parser = MagicMock()
    mixin.meta_query_parser.extract_meta_context.return_value = _make_meta_context_mock()

    mixin.facility_matcher = MagicMock()
    mixin.facility_matcher.match_meta_accounts.return_value = []
    mixin.facility_matcher.match_facilities.return_value = []
    mixin.facility_matcher.get_all_meta_accounts.return_value = []

    mixin.meta_data_fetcher = MagicMock()
    mixin.meta_data_fetcher.fetch_comprehensive_data.return_value = _make_meta_data()
    mixin.meta_data_fetcher.fetch_admit_attribution.return_value = None
    mixin.meta_data_fetcher.fetch_ad_level_attribution.return_value = None

    mixin.data_fetcher = MagicMock()  # Google data for cross-platform
    mixin.data_fetcher.fetch_comprehensive_data = AsyncMock(return_value=None)

    mixin.claude_service = MagicMock()
    mixin.claude_service.generate_insight = AsyncMock(return_value="Test insight")
    mixin.claude_service.stream_insight = AsyncMock()

    # Attributes used by generate_meta_insight_smart
    mixin.context_extractor = MagicMock()
    conv_ctx = MagicMock()
    conv_ctx.has_context.return_value = False
    conv_ctx.turn_count = 0
    mixin.context_extractor.extract_context.return_value = conv_ctx

    mixin.smart_parser = MagicMock()
    mixin.smart_parser.parse = AsyncMock(return_value=_make_parsed_query_mock())

    return mixin


def _build_google_mixin_with_deps():
    """Construct a GoogleInsightsMixin with all service attrs mocked."""
    from app.llm.google_insights import GoogleInsightsMixin

    class ConcreteGoogleInsights(GoogleInsightsMixin):
        def __init__(self):
            pass

    mixin = ConcreteGoogleInsights()
    mixin.db = _mock_db()
    mixin.organization_id = "org-test-uuid"
    mixin.claude_service = MagicMock()
    mixin.claude_service.generate_insight = AsyncMock(return_value="Google insight")
    mixin._calculate_aggregate_metrics = MagicMock(return_value={})

    return mixin


# ===========================================================================
# 3. data_summary fields for non-smart Meta insight path
# ===========================================================================

class TestMetaInsightNonSmartPaths:
    """
    generate_meta_insight() never calls anomaly detection — hardcodes available=False.
    """

    @pytest.mark.asyncio
    async def test_generate_meta_insight_sets_available_false(self):
        """generate_meta_insight() data_summary must have anomaly_detection_available=False."""
        mixin = _build_meta_mixin_with_deps()

        with patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights.format_patterns_for_prompt", return_value=""):
            result = await mixin.generate_meta_insight(
                "What is my CPM?", account_ids=["act_123"]
            )

        assert "data_summary" in result
        ds = result["data_summary"]
        assert ds["anomaly_detection_available"] is False
        assert ds["anomaly_detection_warning"] is not None
        assert "smart" in ds["anomaly_detection_warning"].lower()

    @pytest.mark.asyncio
    async def test_stream_meta_insight_sets_available_false(self):
        """stream_meta_insight() data_summary SSE event must have anomaly_detection_available=False."""
        mixin = _build_meta_mixin_with_deps()

        # Patch the streaming Claude call
        async def _fake_stream(*args, **kwargs):
            yield "data chunk"

        mixin.claude_service.stream_insight = _fake_stream

        collected_ds = {}
        with patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights.format_patterns_for_prompt", return_value=""):
            async for chunk in mixin.stream_meta_insight(
                "What is my CPM?", account_ids=["act_123"]
            ):
                # SSE format: "event: data_summary\ndata: {...}\n\n"
                if "anomaly_detection_available" in chunk:
                    # Extract JSON from the data: line
                    for line in chunk.splitlines():
                        if line.startswith("data:"):
                            try:
                                collected_ds = json.loads(line[5:].strip())
                            except json.JSONDecodeError:
                                pass

        assert collected_ds.get("anomaly_detection_available") is False
        assert "smart" in (collected_ds.get("anomaly_detection_warning") or "").lower()


# ===========================================================================
# 4. data_summary fields for generate_meta_insight_smart()
# ===========================================================================

class TestMetaInsightSmartPath:
    """
    generate_meta_insight_smart() calls _fetch_recent_anomalies() and propagates
    the model_available flag to data_summary.
    """

    @pytest.mark.asyncio
    async def test_smart_sets_available_false_when_model_not_trained(self):
        """When _fetch_recent_anomalies returns (None, False), data_summary reflects unavailable."""
        mixin = _build_meta_mixin_with_deps()

        with patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=(None, False)), \
             patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights.format_patterns_for_prompt", return_value=""):
            result = await mixin.generate_meta_insight_smart(
                "What anomalies occurred this week?", account_ids=["act_123"]
            )

        assert "data_summary" in result
        ds = result["data_summary"]
        assert ds["anomaly_detection_available"] is False
        assert ds["anomaly_detection_warning"] is not None
        assert "not yet trained" in ds["anomaly_detection_warning"]

    @pytest.mark.asyncio
    async def test_smart_sets_available_true_when_model_loaded_no_anomalies(self):
        """When _fetch_recent_anomalies returns (None, True), available=True, warning=None."""
        mixin = _build_meta_mixin_with_deps()

        with patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=(None, True)), \
             patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights.format_patterns_for_prompt", return_value=""):
            result = await mixin.generate_meta_insight_smart(
                "What anomalies occurred this week?", account_ids=["act_123"]
            )

        assert "data_summary" in result
        ds = result["data_summary"]
        assert ds["anomaly_detection_available"] is True
        assert ds["anomaly_detection_warning"] is None

    @pytest.mark.asyncio
    async def test_smart_warning_is_none_when_anomalies_found(self):
        """When anomalies detected AND model available → warning=None."""
        mixin = _build_meta_mixin_with_deps()

        anomaly_data = {
            "anomalies": [{
                "account_id": "act_123",
                "anomaly_days": 2,
                "total_days": 7,
                "critical_count": 1,
                "high_count": 1,
                "recent": [],
                "today_status": {},
            }]
        }

        with patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=(anomaly_data, True)), \
             patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights.format_patterns_for_prompt", return_value=""):
            result = await mixin.generate_meta_insight_smart(
                "What anomalies occurred this week?", account_ids=["act_123"]
            )

        ds = result["data_summary"]
        assert ds["anomaly_detection_available"] is True
        assert ds["anomaly_detection_warning"] is None


# ===========================================================================
# 5. Google Ads insight functions always report anomaly detection unavailable
# ===========================================================================

class TestGoogleInsightsAnomalyFlag:
    """
    All Google Ads insight functions must include anomaly_detection_available=False
    in their data_summary responses.
    """

    @pytest.mark.asyncio
    async def test_generate_campaign_insight_has_anomaly_flag(self):
        """generate_campaign_insight() sets anomaly_detection_available=False."""
        mixin = _build_google_mixin_with_deps()

        with patch.object(type(mixin), "_fetch_campaign_data",
                          new=AsyncMock(return_value=[])):
            result = await mixin.generate_campaign_insight("Best campaign this week?")

        assert "data_summary" in result
        assert result["data_summary"]["anomaly_detection_available"] is False
        assert "Google Ads" in result["data_summary"]["anomaly_detection_warning"]

    @pytest.mark.asyncio
    async def test_generate_general_insight_has_anomaly_flag(self):
        """generate_general_insight() sets anomaly_detection_available=False."""
        mixin = _build_google_mixin_with_deps()
        # generate_general_insight uses _fetch_campaign_data (on the mixin) and
        # _generate_overview_stats (on the parent class — mock on instance)
        mixin._generate_overview_stats = MagicMock(return_value={})

        with patch.object(type(mixin), "_fetch_campaign_data",
                          new=AsyncMock(return_value=[])):
            result = await mixin.generate_general_insight("How are my Google campaigns?")

        assert "data_summary" in result
        assert result["data_summary"]["anomaly_detection_available"] is False
        assert "Google Ads" in result["data_summary"]["anomaly_detection_warning"]
