"""
OpenTelemetry Tracer Setup — LLM Request Lifecycle

Provides a singleton tracer for instrumenting the LLM request pipeline:
  parse → fetch → generate (Claude API) → respond

Behavior:
  - No exporter configured  → no-op tracer (zero overhead, safe default)
  - OTEL_EXPORTER_OTLP_ENDPOINT set → OTLP/HTTP exporter (Jaeger, Datadog, Honeycomb, etc.)
  - OTEL_CONSOLE_EXPORTER=true       → stdout exporter (local debugging only)

Standard span names:
  llm.request        - full lifecycle for one analyst query
  llm.parse_query    - SmartQueryParser / MetaQueryParser phase
  llm.fetch_data     - data fetcher phase (DB queries)
  llm.claude_api     - Anthropic API call (generate_insight / stream_insight)

Standard span attributes (subset):
  llm.request_type   - e.g. "google_insight_smart", "meta_insight"
  llm.platform       - "google" | "meta" | "cross_platform"
  llm.user_id        - requesting user ID (string)
  llm.model          - Claude model string
  llm.input_tokens   - tokens sent to Claude
  llm.output_tokens  - tokens received from Claude
  llm.response_ms    - elapsed time for the Claude API call
  llm.parse_confidence - float 0-1, confidence of the query parser
  llm.parse_method   - "claude" | "regex" | "clarification" | etc.
  llm.facilities_count - number of facilities matched
  llm.campaigns_fetched - number of campaign records returned
"""

import os
from loguru import logger

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace import StatusCode, Status  # re-exported for convenience


def _build_provider() -> TracerProvider:
    resource = Resource.create({
        "service.name": "clearpath-llm",
        "service.version": os.getenv("APP_VERSION", "0.1.0"),
        "deployment.environment": os.getenv("ENVIRONMENT", "development"),
    })
    provider = TracerProvider(resource=resource)

    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    console_export = os.getenv("OTEL_CONSOLE_EXPORTER", "").lower() in ("1", "true", "yes")

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint.rstrip('/')}/v1/traces")
            provider.add_span_processor(BatchSpanProcessor(exporter))
            logger.info(f"OTel OTLP exporter configured → {otlp_endpoint}")
        except Exception as exc:
            logger.warning(f"OTel OTLP exporter setup failed (tracing disabled): {exc}")
    elif console_export:
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        logger.info("OTel console exporter enabled (dev mode)")
    else:
        logger.debug("OTel: no exporter configured — using no-op tracer")

    return provider


_provider = _build_provider()
trace.set_tracer_provider(_provider)

# Single tracer instance shared across all LLM modules
llm_tracer: trace.Tracer = trace.get_tracer(
    "clearpath.llm",
    schema_url="https://opentelemetry.io/schemas/1.11.0",
)

# Re-export for convenience so callers don't need to import OTel directly
__all__ = ["llm_tracer", "StatusCode", "Status"]
