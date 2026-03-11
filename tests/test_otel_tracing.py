"""
Tests for OpenTelemetry distributed tracing — LLM request lifecycle.

Covers:
  - tracer.py: singleton Tracer is valid; StatusCode/Status are re-exported
  - Span hierarchy: llm.request root → child spans share trace_id + root as parent
  - Root span exception recording + guaranteed end (finally pattern)
  - Root span ends even on early return (clarification path)
  - ClaudeService.generate_insight: llm.claude_api span attributes (model,
    tokens, latency, status) and nesting under an active parent span
"""
import os

# Set required env vars before any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-otel-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from opentelemetry import trace, context as otel_context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.trace import StatusCode, Status


# ---------------------------------------------------------------------------
# Helper — fresh in-memory TracerProvider for each test
# ---------------------------------------------------------------------------

def _make_test_tracer():
    """Return (tracer, exporter). Uses SimpleSpanProcessor (synchronous)."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": "test-llm"}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test.llm")
    return tracer, exporter


# ===========================================================================
# 1. tracer.py — module-level smoke tests
# ===========================================================================

class TestTracerModule:

    def test_llm_tracer_is_not_none(self):
        """llm_tracer must be a non-None Tracer instance after module import."""
        from app.llm.tracer import llm_tracer
        assert llm_tracer is not None

    def test_statuscode_and_status_re_exported(self):
        """StatusCode and Status must be importable directly from tracer module."""
        from app.llm.tracer import StatusCode as SC, Status as S
        assert SC.OK is not None
        assert SC.ERROR is not None
        # Status can be instantiated
        s = S(SC.OK)
        assert s is not None

    def test_noop_span_does_not_raise(self):
        """With no OTLP exporter configured, span ops must be completely silent."""
        from app.llm.tracer import llm_tracer
        with llm_tracer.start_as_current_span("noop.smoke") as span:
            # All of these must be no-ops, not raise
            span.set_attribute("key", "value")
            span.set_attribute("num", 42)
            span.set_status(Status(StatusCode.OK))


# ===========================================================================
# 2. Span hierarchy — root span context propagation pattern
# ===========================================================================

class TestSpanHierarchy:

    def test_child_spans_share_trace_id_and_parent(self):
        """
        Replicates the llm.request + child span pattern from the mixin methods.
        All child spans must:
          - share the root's trace_id  → single connected trace
          - report the root as their parent → correct hierarchy in Jaeger/Honeycomb
        """
        tracer, exporter = _make_test_tracer()

        root = tracer.start_span(
            "llm.request",
            attributes={"llm.platform": "google", "llm.request_type": "google_insight_smart"},
        )
        token = otel_context.attach(trace.set_span_in_context(root))
        try:
            with tracer.start_as_current_span("llm.parse_query") as p:
                p.set_attribute("llm.parse_confidence", 0.95)
            with tracer.start_as_current_span("llm.fetch_data") as f:
                f.set_attribute("llm.campaigns_fetched", 5)
        finally:
            otel_context.detach(token)
            root.end()

        spans = exporter.get_finished_spans()
        assert len(spans) == 3

        root_s = next(s for s in spans if s.name == "llm.request")
        parse_s = next(s for s in spans if s.name == "llm.parse_query")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        # Same trace — all connected
        assert root_s.context.trace_id == parse_s.context.trace_id
        assert root_s.context.trace_id == fetch_s.context.trace_id

        # Children point to root as parent
        assert parse_s.parent.span_id == root_s.context.span_id
        assert fetch_s.parent.span_id == root_s.context.span_id

        # Root itself has no parent
        assert root_s.parent is None

    def test_root_span_attributes_are_preserved(self):
        """Root span attributes (platform, request_type, user_id) must survive export."""
        tracer, exporter = _make_test_tracer()

        root = tracer.start_span(
            "llm.request",
            attributes={
                "llm.platform": "meta",
                "llm.request_type": "meta_insight_smart",
                "llm.user_id": "42",
            },
        )
        token = otel_context.attach(trace.set_span_in_context(root))
        otel_context.detach(token)
        root.end()

        spans = exporter.get_finished_spans()
        assert len(spans) == 1
        s = spans[0]
        assert s.attributes["llm.platform"] == "meta"
        assert s.attributes["llm.request_type"] == "meta_insight_smart"
        assert s.attributes["llm.user_id"] == "42"

    def test_exception_is_recorded_and_span_always_ends(self):
        """
        Simulates the try/except/finally pattern in the mixin methods.
        When an exception is raised:
          - It must be recorded as an event on the root span
          - The span status must be set to ERROR
          - The span must still end (finally runs)
        """
        tracer, exporter = _make_test_tracer()
        _req_span = None
        _req_token = None

        try:
            _req_span = tracer.start_span("llm.request")
            _req_token = otel_context.attach(trace.set_span_in_context(_req_span))
            raise ValueError("DB connection lost")
        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

        spans = exporter.get_finished_spans()
        assert len(spans) == 1
        s = spans[0]
        assert s.name == "llm.request"
        assert s.status.status_code == StatusCode.ERROR
        # Exception event recorded
        exception_events = [e for e in s.events if e.name == "exception"]
        assert len(exception_events) == 1
        assert "DB connection lost" in str(exception_events[0].attributes)

    def test_span_ends_on_early_return(self):
        """
        Simulates the clarification early-return path.
        Even if the try block returns before completion, the finally block must
        end the span (Python always runs finally before propagating the return).
        """
        tracer, exporter = _make_test_tracer()
        _req_span = None
        _req_token = None

        def _simulated_method():
            nonlocal _req_span, _req_token
            _req_span = tracer.start_span("llm.request")
            _req_token = otel_context.attach(trace.set_span_in_context(_req_span))
            try:
                # Clarification path — early return
                return {"needs_clarification": True}
            finally:
                if _req_span:
                    if _req_token:
                        otel_context.detach(_req_token)
                    _req_span.end()

        result = _simulated_method()
        assert result["needs_clarification"] is True

        spans = exporter.get_finished_spans()
        assert len(spans) == 1
        s = spans[0]
        assert s.name == "llm.request"
        # Not an error — it was a successful clarification return
        assert s.status.status_code != StatusCode.ERROR


# ===========================================================================
# 3. ClaudeService.generate_insight — llm.claude_api span
# ===========================================================================

class TestClaudeServiceSpan:

    @pytest.fixture(autouse=True)
    def reset_singleton(self):
        """Reset the ClaudeService singleton before and after each test."""
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()
        yield
        ClaudeService.reset()

    def _fake_anthropic_response(self, input_tokens=100, output_tokens=50, text="Test insight"):
        """Build a mock Anthropic Messages response."""
        resp = MagicMock()
        resp.content = [MagicMock(text=text)]
        resp.usage.input_tokens = input_tokens
        resp.usage.output_tokens = output_tokens
        return resp

    def _make_service(self, mock_client, model="claude-test-model", max_tokens=4096):
        """
        Build a ClaudeService via object.__new__ — bypasses __new__ / __init__ so
        we can inject a mock client without requiring ANTHROPIC_API_KEY.
        """
        from app.llm.llm_service import ClaudeService
        service = object.__new__(ClaudeService)
        service.client = mock_client
        service.model = model
        service.max_tokens = max_tokens
        ClaudeService._instance = service
        ClaudeService._initialized = True
        return service

    @pytest.mark.anyio
    async def test_claude_api_span_attributes(self):
        """
        generate_insight() must produce a single llm.claude_api span with:
          model, call_type, endpoint, request_type, user_id, input/output/total tokens,
          response_ms (>= 0), and status OK.
        """
        tracer, exporter = _make_test_tracer()
        fake_resp = self._fake_anthropic_response(input_tokens=200, output_tokens=75)
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=fake_resp)

        service = self._make_service(mock_client, model="claude-test-model")

        with patch("app.llm.llm_service.llm_tracer", tracer), \
             patch("app.llm.llm_service.sanitize_user_input", side_effect=lambda x: x), \
             patch("app.llm.llm_service.get_injection_defense_prompt", return_value=""), \
             patch("app.llm.llm_service.filter_output", side_effect=lambda x: x), \
             patch("app.llm.llm_service.track_usage"), \
             patch("app.llm.llm_service.TokenUsageTracker") as mock_tu, \
             patch("app.llm.llm_service.LLMQuotaService") as mock_quota:
            mock_tu.track_usage = MagicMock()
            mock_quota.increment_query = MagicMock()
            mock_quota.increment_tokens = MagicMock()

            result = await service.generate_insight(
                user_message="How are my campaigns performing?",
                system_prompt="You are a marketing analyst.",
                endpoint="/test/insights",
                request_type="test_insight",
                user_id=7,
            )

        assert result == "Test insight"

        spans = exporter.get_finished_spans()
        claude_spans = [s for s in spans if s.name == "llm.claude_api"]
        assert len(claude_spans) == 1, f"Expected 1 claude_api span, got {len(claude_spans)}: {[s.name for s in spans]}"

        s = claude_spans[0]
        assert s.attributes["llm.model"] == "claude-test-model"
        assert s.attributes["llm.call_type"] == "non_streaming"
        assert s.attributes["llm.endpoint"] == "/test/insights"
        assert s.attributes["llm.request_type"] == "test_insight"
        assert s.attributes["llm.user_id"] == "7"
        assert s.attributes["llm.input_tokens"] == 200
        assert s.attributes["llm.output_tokens"] == 75
        assert s.attributes["llm.total_tokens"] == 275
        assert s.attributes.get("llm.response_ms", -1) >= 0
        assert s.status.status_code == StatusCode.OK

    @pytest.mark.anyio
    async def test_claude_api_span_nests_under_active_parent(self):
        """
        When called with an active llm.request parent span, the llm.claude_api
        span must be a child: same trace_id, parent_span_id == root span_id.
        This proves the full parse→fetch→generate hierarchy connects in one trace.
        """
        tracer, exporter = _make_test_tracer()
        fake_resp = self._fake_anthropic_response(input_tokens=10, output_tokens=5, text="ok")
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=fake_resp)

        service = self._make_service(mock_client, model="test")

        with patch("app.llm.llm_service.llm_tracer", tracer), \
             patch("app.llm.llm_service.sanitize_user_input", side_effect=lambda x: x), \
             patch("app.llm.llm_service.get_injection_defense_prompt", return_value=""), \
             patch("app.llm.llm_service.filter_output", side_effect=lambda x: x), \
             patch("app.llm.llm_service.track_usage"), \
             patch("app.llm.llm_service.TokenUsageTracker") as mock_tu, \
             patch("app.llm.llm_service.LLMQuotaService") as mock_quota:
            mock_tu.track_usage = MagicMock()
            mock_quota.increment_query = MagicMock()
            mock_quota.increment_tokens = MagicMock()

            # Activate a root llm.request span (as the mixin methods do)
            root = tracer.start_span("llm.request")
            token = otel_context.attach(trace.set_span_in_context(root))
            try:
                await service.generate_insight(
                    user_message="test query",
                    system_prompt="test prompt",
                )
            finally:
                otel_context.detach(token)
                root.end()

        spans = exporter.get_finished_spans()
        root_s = next(s for s in spans if s.name == "llm.request")
        child_s = next(s for s in spans if s.name == "llm.claude_api")

        # Same trace — connected
        assert root_s.context.trace_id == child_s.context.trace_id
        # llm.claude_api is a child of llm.request
        assert child_s.parent is not None
        assert child_s.parent.span_id == root_s.context.span_id

    @pytest.mark.anyio
    async def test_claude_api_span_no_user_id_attribute_when_none(self):
        """
        When user_id is not passed, llm.user_id must NOT appear in span attributes.
        """
        tracer, exporter = _make_test_tracer()
        fake_resp = self._fake_anthropic_response()
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=fake_resp)

        service = self._make_service(mock_client, model="test")

        with patch("app.llm.llm_service.llm_tracer", tracer), \
             patch("app.llm.llm_service.sanitize_user_input", side_effect=lambda x: x), \
             patch("app.llm.llm_service.get_injection_defense_prompt", return_value=""), \
             patch("app.llm.llm_service.filter_output", side_effect=lambda x: x), \
             patch("app.llm.llm_service.track_usage"), \
             patch("app.llm.llm_service.TokenUsageTracker") as mock_tu:
            mock_tu.track_usage = MagicMock()
            await service.generate_insight(
                user_message="test",
                system_prompt="test",
                # No user_id
            )

        spans = exporter.get_finished_spans()
        s = next(s for s in spans if s.name == "llm.claude_api")
        assert "llm.user_id" not in s.attributes


# ===========================================================================
# 4. GoogleInsightsMixin — generate_campaign_insight spans
# ===========================================================================

class TestGoogleInsightSpans:
    """
    Tests for the llm.request + llm.fetch_data spans added to
    GoogleInsightsMixin methods.
    """
    pytestmark = pytest.mark.anyio

    def _make_instance(self):
        """Return a minimal fake GoogleInsightsMixin instance with all deps mocked."""
        from unittest.mock import AsyncMock, MagicMock
        from app.llm.google_insights import GoogleInsightsMixin

        class _Fake(GoogleInsightsMixin):
            pass

        inst = _Fake()
        inst.claude_service = MagicMock()
        inst.claude_service.generate_insight = AsyncMock(return_value="mocked insight")
        inst._fetch_campaign_data = AsyncMock(return_value=[{"id": 1, "name": "Camp A"}])
        inst._fetch_keyword_data = AsyncMock(return_value=[{"id": 10, "keyword": "rehab"}])
        inst._calculate_aggregate_metrics = MagicMock(return_value={})
        inst._summarize_keyword_performance = MagicMock(return_value={})
        # For search_term_insight
        inst.data_fetcher = MagicMock()
        inst.data_fetcher.fetch_search_term_keyword_recommendations = AsyncMock(return_value=[])
        inst.data_fetcher.fetch_search_term_negative_recommendations = AsyncMock(return_value=[])
        inst.data_fetcher.fetch_search_term_performance = AsyncMock(return_value=[])
        return inst

    async def test_campaign_insight_emits_request_and_fetch_spans(self):
        """generate_campaign_insight must produce llm.request + llm.fetch_data spans."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.google_insights.llm_tracer", tracer):
            await inst.generate_campaign_insight(
                user_message="How are my campaigns doing?",
                campaign_ids=[1, 2],
                days=14,
                user_id=5,
            )

        spans = exporter.get_finished_spans()
        names = {s.name for s in spans}
        assert "llm.request" in names
        assert "llm.fetch_data" in names

    async def test_campaign_insight_span_hierarchy(self):
        """llm.fetch_data must be a child of llm.request (same trace, correct parent)."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.google_insights.llm_tracer", tracer):
            await inst.generate_campaign_insight(
                user_message="Campaign performance?",
                campaign_ids=[42],
                days=7,
            )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        # Same trace
        assert req_s.context.trace_id == fetch_s.context.trace_id
        # fetch is child of request
        assert fetch_s.parent is not None
        assert fetch_s.parent.span_id == req_s.context.span_id
        # request has no parent (it's the root)
        assert req_s.parent is None

    async def test_campaign_insight_span_attributes(self):
        """llm.request must carry platform/request_type/user_id; llm.fetch_data must carry counts."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.google_insights.llm_tracer", tracer):
            await inst.generate_campaign_insight(
                user_message="test",
                campaign_ids=[1, 2, 3],
                days=30,
                user_id=99,
            )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        assert req_s.attributes["llm.platform"] == "google"
        assert req_s.attributes["llm.request_type"] == "campaign_insight"
        assert req_s.attributes["llm.user_id"] == "99"

        assert fetch_s.attributes["llm.platform"] == "google"
        assert fetch_s.attributes["llm.date_range_days"] == 30
        assert fetch_s.attributes["llm.campaign_ids_count"] == 3
        assert fetch_s.attributes["llm.campaigns_fetched"] == 1  # our mock returns 1 item

    async def test_campaign_insight_error_records_on_span(self):
        """When _fetch_campaign_data raises, llm.request must record the exception + ERROR status."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()
        inst._fetch_campaign_data = AsyncMock(side_effect=RuntimeError("DB timeout"))

        with patch("app.llm.google_insights.llm_tracer", tracer):
            with pytest.raises(RuntimeError, match="DB timeout"):
                await inst.generate_campaign_insight(
                    user_message="test",
                    campaign_ids=[1],
                    days=7,
                )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        assert req_s.status.status_code == StatusCode.ERROR
        exception_events = [e for e in req_s.events if e.name == "exception"]
        assert len(exception_events) == 1
        assert "DB timeout" in str(exception_events[0].attributes)

    async def test_keyword_insight_emits_spans_with_keywords_fetched(self):
        """generate_keyword_insight must set llm.keywords_fetched on llm.fetch_data."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()
        # Return 3 keywords
        inst._fetch_keyword_data = AsyncMock(return_value=[{}, {}, {}])

        with patch("app.llm.google_insights.llm_tracer", tracer):
            await inst.generate_keyword_insight(
                user_message="Which keywords perform best?",
                campaign_id=100,
                days=30,
            )

        spans = exporter.get_finished_spans()
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")
        assert fetch_s.attributes["llm.keywords_fetched"] == 3
        assert fetch_s.attributes["llm.platform"] == "google"
        assert fetch_s.attributes.get("llm.campaign_id") == "100"

    async def test_request_span_always_ends_on_early_exception(self):
        """llm.request span must be finished even when fetch raises (finally block)."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()
        inst._fetch_campaign_data = AsyncMock(side_effect=ValueError("bad data"))

        with patch("app.llm.google_insights.llm_tracer", tracer):
            with pytest.raises(ValueError):
                await inst.generate_campaign_insight("test", days=7)

        spans = exporter.get_finished_spans()
        req_s = next((s for s in spans if s.name == "llm.request"), None)
        assert req_s is not None, "llm.request span must be finished even after exception"
        # Verify it's actually ended (end_time is set)
        assert req_s.end_time is not None


# ===========================================================================
# 5. MetaInsightsMixin — stream_meta_insight span lifecycle
# ===========================================================================

class TestStreamMetaInsightSpans:
    """
    Tests for the llm.request + llm.fetch_data spans in stream_meta_insight.
    Verifies that the async generator lifecycle correctly ends spans.
    """
    pytestmark = pytest.mark.anyio

    def _make_instance(self):
        from unittest.mock import AsyncMock, MagicMock
        from app.llm.meta_insights import MetaInsightsMixin
        from app.llm.meta_query_parser import Platform

        class _Fake(MetaInsightsMixin):
            pass

        inst = _Fake()

        # Registry — no facilities found in text
        inst._registry = MagicMock()
        inst._registry.find_facilities_in_text = MagicMock(return_value=[])

        # Meta query parser — returns minimal context object
        meta_ctx = MagicMock()
        meta_ctx.demographic_breakdown_requested = False
        meta_ctx.creative_analysis_requested = False
        meta_ctx.platform = Platform.META
        inst.meta_query_parser = MagicMock()
        inst.meta_query_parser.extract_meta_context = MagicMock(return_value=meta_ctx)

        # facility_matcher — not used when account_ids provided
        inst.facility_matcher = MagicMock()

        # meta_data_fetcher — returns minimal data dict
        inst.meta_data_fetcher = MagicMock()
        inst.meta_data_fetcher.fetch_comprehensive_data = MagicMock(return_value={
            "campaigns": [{"id": "c1"}],
            "ads": [{"id": "a1"}, {"id": "a2"}],
            "accounts": [],
            "demographics": [],
            "creatives": [],
            "summary": {},
        })

        # claude_service.stream_insight — async generator yielding one chunk
        async def _fake_stream(*args, **kwargs):
            yield "Here is your insight"

        inst.claude_service = MagicMock()
        inst.claude_service.stream_insight = _fake_stream

        return inst

    async def test_stream_meta_insight_emits_request_and_fetch_spans(self):
        """Exhausting stream_meta_insight must produce llm.request + llm.fetch_data spans."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.meta_insights.llm_tracer", tracer):
            chunks = []
            async for chunk in inst.stream_meta_insight(
                user_message="How are my Meta campaigns?",
                account_ids=["act_123"],
                days=7,
                user_id=3,
            ):
                chunks.append(chunk)

        assert len(chunks) > 0  # at least data_summary, content, done

        spans = exporter.get_finished_spans()
        names = {s.name for s in spans}
        assert "llm.request" in names
        assert "llm.fetch_data" in names

    async def test_stream_meta_insight_span_hierarchy(self):
        """llm.fetch_data must be a child of llm.request in stream_meta_insight."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.meta_insights.llm_tracer", tracer):
            async for _ in inst.stream_meta_insight(
                user_message="Meta spend last week?",
                account_ids=["act_456"],
                days=7,
            ):
                pass

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        assert req_s.context.trace_id == fetch_s.context.trace_id
        assert fetch_s.parent.span_id == req_s.context.span_id

    async def test_stream_meta_insight_fetch_attributes(self):
        """llm.fetch_data must record campaigns_fetched and ads_fetched from meta_data."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.meta_insights.llm_tracer", tracer):
            async for _ in inst.stream_meta_insight(
                user_message="ads performance",
                account_ids=["act_789"],
                days=14,
            ):
                pass

        spans = exporter.get_finished_spans()
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")
        assert fetch_s.attributes["llm.platform"] == "meta"
        assert fetch_s.attributes["llm.date_range_days"] == 14
        assert fetch_s.attributes["llm.campaigns_fetched"] == 1
        assert fetch_s.attributes["llm.ads_fetched"] == 2

    async def test_stream_meta_insight_span_ends_after_exhaustion(self):
        """llm.request span must be finished (end_time set) after generator is exhausted."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.meta_insights.llm_tracer", tracer):
            async for _ in inst.stream_meta_insight(
                user_message="test",
                account_ids=["act_1"],
                days=7,
            ):
                pass

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        assert req_s.end_time is not None


# ===========================================================================
# 6. CrossPlatformInsightsMixin — generate_cross_platform_insight spans
# ===========================================================================

class TestCrossPlatformInsightSpans:
    pytestmark = pytest.mark.anyio

    def _make_instance(self):
        from unittest.mock import AsyncMock, MagicMock
        from app.llm.cross_platform_insights import CrossPlatformInsightsMixin

        class _Fake(CrossPlatformInsightsMixin):
            pass

        inst = _Fake()

        inst._registry = MagicMock()
        inst._registry.find_facilities_in_text = MagicMock(return_value=[])

        inst.facility_matcher = MagicMock()
        inst.facility_matcher.match_meta_accounts = MagicMock(return_value=[])
        inst.facility_matcher.match_facilities = MagicMock(return_value=[])

        inst.meta_data_fetcher = MagicMock()
        inst.meta_data_fetcher.fetch_comprehensive_data = MagicMock(return_value={
            "campaigns": [{"id": "mc1"}, {"id": "mc2"}],
        })
        inst.meta_data_fetcher.fetch_full_funnel = MagicMock(return_value=None)

        inst.data_fetcher = MagicMock()
        inst.data_fetcher.fetch_comprehensive_data = AsyncMock(return_value={
            "campaign_performance": [{"id": 1}],
        })
        inst.data_fetcher.fetch_full_funnel = AsyncMock(return_value=None)

        inst.budget_optimizer = MagicMock()
        inst.budget_optimizer.optimize_budget_allocation = MagicMock(return_value=None)

        inst.smart_parser = MagicMock()
        parsed_q = MagicMock()
        parsed_q.facility_names = []
        parsed_q.date_range = MagicMock()
        parsed_q.date_range.start_date = None
        parsed_q.date_range.end_date = None
        inst.smart_parser.parse_query = AsyncMock(return_value=parsed_q)

        inst.claude_service = MagicMock()
        inst.claude_service.generate_insight = AsyncMock(return_value="cross-platform insight")

        return inst

    async def test_cross_platform_emits_request_and_fetch_spans(self):
        """generate_cross_platform_insight must produce llm.request + llm.fetch_data spans."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.cross_platform_insights.llm_tracer", tracer):
            await inst.generate_cross_platform_insight(
                user_message="Compare Google vs Meta",
                days=30,
                user_id=7,
            )

        spans = exporter.get_finished_spans()
        names = {s.name for s in spans}
        assert "llm.request" in names
        assert "llm.fetch_data" in names

    async def test_cross_platform_span_attributes(self):
        """llm.request must have platform=cross_platform; fetch must have multi-platform counts."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.cross_platform_insights.llm_tracer", tracer):
            await inst.generate_cross_platform_insight(
                user_message="Cross platform comparison",
                days=30,
                user_id=12,
            )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        assert req_s.attributes["llm.platform"] == "cross_platform"
        assert req_s.attributes["llm.request_type"] == "cross_platform_insight"
        assert req_s.attributes["llm.user_id"] == "12"

        assert fetch_s.attributes["llm.platform"] == "cross_platform"
        assert fetch_s.attributes["llm.date_range_days"] == 30

    async def test_cross_platform_span_hierarchy(self):
        """llm.fetch_data must be a child of llm.request."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()

        with patch("app.llm.cross_platform_insights.llm_tracer", tracer):
            await inst.generate_cross_platform_insight(
                user_message="Compare platforms",
                days=7,
            )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        fetch_s = next(s for s in spans if s.name == "llm.fetch_data")

        assert req_s.context.trace_id == fetch_s.context.trace_id
        assert fetch_s.parent.span_id == req_s.context.span_id
        assert req_s.parent is None

    async def test_cross_platform_error_records_on_span(self):
        """When data_fetcher raises, llm.request must have ERROR status + exception event."""
        tracer, exporter = _make_test_tracer()
        inst = self._make_instance()
        inst.data_fetcher.fetch_comprehensive_data = AsyncMock(
            side_effect=ConnectionError("Google Ads API unavailable")
        )

        with patch("app.llm.cross_platform_insights.llm_tracer", tracer):
            with pytest.raises(ConnectionError, match="Google Ads API unavailable"):
                await inst.generate_cross_platform_insight(
                    user_message="Compare spend",
                    days=7,
                )

        spans = exporter.get_finished_spans()
        req_s = next(s for s in spans if s.name == "llm.request")
        assert req_s.status.status_code == StatusCode.ERROR
        exc_events = [e for e in req_s.events if e.name == "exception"]
        assert len(exc_events) == 1
