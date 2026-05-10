"""
Claude API Service

Handles all interactions with Anthropic's Claude API for generating
marketing insights, campaign analysis, and AI-powered recommendations.
"""

import asyncio
import json
import time
from datetime import datetime
from typing import Optional, List, Dict, Any, Callable, AsyncGenerator, Union
from zoneinfo import ZoneInfo
import httpx
import anthropic
from loguru import logger
from app.core.config import settings
from app.services.circuit_breaker import CircuitBreaker, CircuitBreakerOpen
from app.services.token_usage_service import TokenUsageTracker
from app.services.llm_quota_service import LLMQuotaService
from app.llm.prompt_security import (
    sanitize_user_input,
    sanitize_context_data,
    filter_output,
    get_injection_defense_prompt
)
from app.llm.cost_monitoring import track_usage
from app.llm.tracer import llm_tracer, StatusCode, Status


def _build_today_header(org_timezone: Optional[str]) -> str:
    """
    Build the TODAY'S DATE header injected at the top of every Claude
    system prompt. When ``org_timezone`` is provided, the date is rendered
    in that IANA timezone and the TZ name is included so Claude can
    interpret relative phrases like "yesterday" / "this week" correctly.
    """
    tz_name = org_timezone or "America/New_York"
    try:
        now = datetime.now(ZoneInfo(tz_name))
    except Exception:
        now = datetime.now(ZoneInfo("America/New_York"))
        tz_name = "America/New_York"
    return (
        f"TODAY'S DATE: {now.strftime('%Y-%m-%d (%A)')} "
        f"— interpret all relative dates in the {tz_name} timezone.\n\n"
    )


class ClaudeService:
    """
    Service class for interacting with Anthropic's Claude API.

    This class manages API calls, conversation context, and response formatting
    for the ClearPath Marketing Analytics platform.

    Uses singleton pattern to reuse the same Anthropic client across all requests,
    avoiding connection pool exhaustion.
    """

    _instance: Optional['ClaudeService'] = None
    _initialized: bool = False

    def __new__(cls):
        """Implement singleton pattern to reuse single ClaudeService instance."""
        if cls._instance is None:
            cls._instance = super(ClaudeService, cls).__new__(cls)
        return cls._instance

    def __init__(self, client=None, model: Optional[str] = None):
        """Initialize the Claude service with API credentials (only once).

        Args:
            client: Optional pre-configured Anthropic client (for testing/DI).
                    If provided, skips API key lookup.
            model: Optional model override. Defaults to settings.ANTHROPIC_MODEL.
        """
        # Skip re-initialization if already initialized
        if ClaudeService._initialized:
            return

        if client is not None:
            # Dependency injection path — skip env-var config
            self.client = client
            self.model = model or settings.ANTHROPIC_MODEL
            self.max_tokens = settings.ANTHROPIC_MAX_TOKENS
            self.api_key = "injected"
        else:
            self.api_key = settings.ANTHROPIC_API_KEY
            if not self.api_key:
                logger.warning("ANTHROPIC_API_KEY not found in environment variables")
                raise ValueError("ANTHROPIC_API_KEY must be set in environment")

            self.client = anthropic.AsyncAnthropic(
                api_key=self.api_key,
                timeout=httpx.Timeout(
                    settings.LLM_TIMEOUT_SECONDS,
                    connect=settings.LLM_CONNECT_TIMEOUT_SECONDS,
                ),
                max_retries=0,  # Don't retry on timeout — retries multiply wait time (25s × 3 = 75s)
            )
            self.model = model or settings.ANTHROPIC_MODEL
            self.max_tokens = settings.ANTHROPIC_MAX_TOKENS

        ClaudeService._initialized = True
        logger.info(f"ClaudeService initialized (singleton) with model: {self.model}")

    @classmethod
    def reset(cls) -> None:
        """Reset singleton state. Use in tests to inject a fresh instance."""
        cls._instance = None
        cls._initialized = False

    async def generate_insight(
        self,
        user_message: str,
        system_prompt: str,
        context_data: Optional[Dict[str, Any]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        # Token tracking parameters
        endpoint: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        conversation_id: Optional[int] = None,
        message_id: Optional[int] = None,
        request_type: Optional[str] = None,
        extra_data: Optional[Dict[str, Any]] = None,
        # Tool-use parameters
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_executor: Optional[Callable] = None,
        max_tool_rounds: int = 5,
        # Timezone awareness — pass the org's IANA TZ so "today" in the
        # injected system header reflects the user's calendar, not server time.
        org_timezone: Optional[str] = None,
    ) -> str:
        """
        Generate an insight using Claude based on user query and context data.

        Args:
            user_message: The user's question or request
            system_prompt: System instructions for Claude
            context_data: Optional dictionary containing campaign/keyword data
            conversation_history: Optional list of previous messages for context
            endpoint: API endpoint for tracking (e.g., "/meta-analyst/insights")
            user_id: User ID who made the request
            conversation_id: Conversation ID if part of chat
            message_id: Message ID if saved to conversations
            request_type: Type of request for analytics (e.g., "meta_insight_smart")
            extra_data: Additional context for tracking (campaign_ids, account_ids, etc.)
            tools: Optional list of Anthropic tool definitions for tool-use
            tool_executor: Optional async callback that executes tool_use blocks
                           and returns tool_result content blocks
            max_tool_rounds: Maximum number of tool-use rounds (safety cap)

        Returns:
            Claude's response as a string
        """
        start_time = time.time()
        cb = CircuitBreaker(
            failure_threshold=settings.LLM_CB_FAILURE_THRESHOLD,
            failure_window=settings.LLM_CB_FAILURE_WINDOW,
            recovery_timeout=settings.LLM_CB_RECOVERY_TIMEOUT,
        )
        cb.check()  # Raises CircuitBreakerOpen if circuit is open

        try:
            # SECURITY: Sanitize user input to detect/log prompt injection attempts
            sanitized_message = sanitize_user_input(user_message)

            # Build the messages list
            messages = []

            # Add conversation history if provided
            if conversation_history:
                messages.extend(conversation_history)

            # Build user message with context
            full_user_message = sanitized_message
            if context_data:
                full_user_message = self._format_message_with_context(
                    sanitized_message,
                    context_data
                )

            messages.append({
                "role": "user",
                "content": full_user_message
            })

            # Prepend current date so Claude always knows what "today" is
            today_header = _build_today_header(org_timezone)
            # SECURITY: Add defense-in-depth prompt injection protection
            enhanced_system_prompt = today_header + system_prompt + get_injection_defense_prompt()

            logger.info(f"Sending request to Claude API with {len(messages)} messages")

            # Call Claude API — instrumented with an OTel span
            with llm_tracer.start_as_current_span("llm.claude_api") as api_span:
                api_span.set_attribute("llm.model", self.model)
                api_span.set_attribute("llm.call_type", "non_streaming")
                api_span.set_attribute("llm.endpoint", endpoint or "/llm/unknown")
                api_span.set_attribute("llm.request_type", request_type or "unknown")
                api_span.set_attribute("llm.message_count", len(messages))
                if user_id:
                    api_span.set_attribute("llm.user_id", str(user_id))

                # Build API call kwargs — only include tools if provided
                api_kwargs = dict(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=enhanced_system_prompt,
                    messages=messages,
                )
                if tools:
                    api_kwargs["tools"] = tools

                response = await self.client.messages.create(**api_kwargs)

                # Tool-use loop: if Claude wants to call tools, execute them
                # and re-call the API with the results
                total_input_tokens = 0
                total_output_tokens = 0
                round_count = 0

                while (tools and tool_executor
                       and response.stop_reason == "tool_use"
                       and round_count < max_tool_rounds):
                    round_count += 1
                    logger.info(f"Tool-use round {round_count}: Claude requested tool calls")

                    # Track tokens from this round
                    if hasattr(response, 'usage'):
                        total_input_tokens += response.usage.input_tokens
                        total_output_tokens += response.usage.output_tokens

                    # Extract tool_use blocks and execute them
                    tool_use_blocks = [b for b in response.content if b.type == "tool_use"]
                    logger.info(f"Executing {len(tool_use_blocks)} tool(s): "
                                f"{[b.name for b in tool_use_blocks]}")

                    tool_results = await tool_executor(tool_use_blocks)

                    # Append assistant response + tool results to conversation
                    messages.append({"role": "assistant", "content": response.content})
                    messages.append({"role": "user", "content": tool_results})

                    # Re-call Claude with updated messages
                    api_kwargs["messages"] = messages
                    response = await self.client.messages.create(**api_kwargs)

                # Track final round tokens
                if hasattr(response, 'usage'):
                    total_input_tokens += response.usage.input_tokens
                    total_output_tokens += response.usage.output_tokens
                    api_span.set_attribute("llm.input_tokens", total_input_tokens)
                    api_span.set_attribute("llm.output_tokens", total_output_tokens)
                    api_span.set_attribute("llm.total_tokens",
                                           total_input_tokens + total_output_tokens)
                    api_span.set_attribute("llm.response_ms",
                                           int((time.time() - start_time) * 1000))
                if round_count > 0:
                    api_span.set_attribute("llm.tool_rounds", round_count)
                api_span.set_status(Status(StatusCode.OK))

            # Extract text from final response
            response_text = ""
            for block in response.content:
                if getattr(block, "type", None) == "text" and hasattr(block, "text"):
                    response_text += block.text

            # SECURITY: Filter output for potential system prompt leakage
            filtered_response = filter_output(response_text)

            # Circuit breaker: record success
            cb.record_success()

            # Track token usage (aggregated across all tool-use rounds)
            TokenUsageTracker.track_usage(
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                model=self.model,
                endpoint=endpoint or "/llm/unknown",
                call_type="non_streaming",
                user_id=user_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                message_id=message_id,
                request_type=request_type,
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data=extra_data
            )

            # Quota counters — increment after confirmed successful API call
            if user_id:
                total_tokens = total_input_tokens + total_output_tokens
                LLMQuotaService.increment_query(user_id)
                LLMQuotaService.increment_tokens(user_id, total_tokens)

            logger.info(f"Received response from Claude: {len(filtered_response)} characters")
            return filtered_response

        except anthropic.APIError as e:
            # Circuit breaker: record failure
            cb.record_failure()
            # Track failed API call
            TokenUsageTracker.track_usage(
                input_tokens=0,
                output_tokens=0,
                model=self.model,
                endpoint=endpoint or "/llm/unknown",
                call_type="non_streaming",
                user_id=user_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                message_id=message_id,
                request_type=request_type,
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data=extra_data,
                error=True,
                error_message=str(e)
            )
            logger.error(f"Anthropic API error: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error generating insight: {str(e)}")
            raise

    async def stream_insight(
        self,
        user_message: str,
        system_prompt: str,
        context_data: Optional[Dict[str, Any]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        # Token tracking parameters
        endpoint: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        conversation_id: Optional[int] = None,
        message_id: Optional[int] = None,
        request_type: Optional[str] = None,
        extra_data: Optional[Dict[str, Any]] = None,
        # Tool-use parameters
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_executor: Optional[Callable] = None,
        max_tool_rounds: int = 5,
        # Timezone awareness — see generate_insight() for details.
        org_timezone: Optional[str] = None,
    ):
        """
        Stream an insight using Claude for real-time responses.

        When tools are provided, Claude may request tool calls before generating
        its final text response. During tool-use rounds, this method yields
        structured dict events (type="tool_executed") so callers can emit SSE
        events. The final text response is yielded as plain string chunks.

        Args:
            user_message: The user's question or request
            system_prompt: System instructions for Claude
            context_data: Optional dictionary containing campaign/keyword data
            conversation_history: Optional list of previous messages for context
            endpoint: API endpoint for tracking (e.g., "/meta-analyst/insights/stream")
            user_id: User ID who made the request
            conversation_id: Conversation ID if part of chat
            message_id: Message ID if saved to conversations
            request_type: Type of request for analytics (e.g., "meta_insight_stream")
            extra_data: Additional context for tracking (campaign_ids, account_ids, etc.)
            tools: Optional list of Anthropic tool definitions for tool-use
            tool_executor: Optional async callback that executes tool_use blocks
                           and returns tool_result content blocks
            max_tool_rounds: Maximum number of tool-use rounds (safety cap)

        Yields:
            str chunks of Claude's text response, or dict events for tool execution
        """
        start_time = time.time()
        cb = CircuitBreaker(
            failure_threshold=settings.LLM_CB_FAILURE_THRESHOLD,
            failure_window=settings.LLM_CB_FAILURE_WINDOW,
            recovery_timeout=settings.LLM_CB_RECOVERY_TIMEOUT,
        )
        cb.check()  # Raises CircuitBreakerOpen if circuit is open

        try:
            # SECURITY: Sanitize user input to detect/log prompt injection attempts
            sanitized_message = sanitize_user_input(user_message)

            # Build messages
            messages = []
            if conversation_history:
                messages.extend(conversation_history)

            full_user_message = sanitized_message
            if context_data:
                full_user_message = self._format_message_with_context(
                    sanitized_message,
                    context_data
                )

            messages.append({
                "role": "user",
                "content": full_user_message
            })

            # Prepend current date so Claude always knows what "today" is
            today_header = _build_today_header(org_timezone)
            # SECURITY: Add defense-in-depth prompt injection protection
            enhanced_system_prompt = today_header + system_prompt + get_injection_defense_prompt()

            logger.info("Starting streaming request to Claude API")

            # Stream response — instrumented with an OTel span
            # Note: For streaming, we can't easily filter output post-hoc,
            # but the input sanitization and defense prompt provide protection
            with llm_tracer.start_as_current_span("llm.claude_api") as api_span:
                api_span.set_attribute("llm.model", self.model)
                api_span.set_attribute("llm.call_type", "streaming")
                api_span.set_attribute("llm.endpoint", endpoint or "/llm/unknown")
                api_span.set_attribute("llm.request_type", request_type or "unknown")
                api_span.set_attribute("llm.message_count", len(messages))
                if user_id:
                    api_span.set_attribute("llm.user_id", str(user_id))

                # Build API call kwargs — only include tools if provided
                api_kwargs = dict(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=enhanced_system_prompt,
                    messages=messages,
                )
                if tools:
                    api_kwargs["tools"] = tools

                total_input_tokens = 0
                total_output_tokens = 0
                round_count = 0

                # Tool-use loop: handle intermediate tool calls before final stream
                if tools and tool_executor:
                    # First, do a non-streaming call to check if Claude wants tools
                    response = await self.client.messages.create(**api_kwargs)

                    while (response.stop_reason == "tool_use"
                           and round_count < max_tool_rounds):
                        round_count += 1
                        logger.info(f"Stream tool-use round {round_count}: "
                                    f"Claude requested tool calls")

                        if hasattr(response, 'usage'):
                            total_input_tokens += response.usage.input_tokens
                            total_output_tokens += response.usage.output_tokens

                        # Extract and execute tool calls
                        tool_use_blocks = [b for b in response.content
                                           if b.type == "tool_use"]
                        tool_names = [b.name for b in tool_use_blocks]
                        logger.info(f"Executing {len(tool_use_blocks)} tool(s): "
                                    f"{tool_names}")

                        # Yield "fetching" events BEFORE execution so frontend shows progress
                        parallel = len(tool_use_blocks) > 1
                        for name in tool_names:
                            yield {
                                "type": "tool_executed",
                                "tool": name,
                                "status": "fetching",
                                "parallel": parallel,
                            }

                        tool_results = await tool_executor(tool_use_blocks)

                        # Yield "done" events AFTER execution completes
                        for name in tool_names:
                            yield {
                                "type": "tool_executed",
                                "tool": name,
                                "status": "done",
                            }

                        # Append to conversation
                        messages.append({"role": "assistant",
                                         "content": response.content})
                        messages.append({"role": "user",
                                         "content": tool_results})
                        api_kwargs["messages"] = messages

                        # Re-call to see if more tools needed or ready for text
                        response = await self.client.messages.create(**api_kwargs)

                    # If the final non-streaming response is end_turn (no more tools),
                    # track its tokens and yield the text directly
                    if response.stop_reason != "tool_use":
                        if hasattr(response, 'usage'):
                            total_input_tokens += response.usage.input_tokens
                            total_output_tokens += response.usage.output_tokens

                        # Yield final text from the non-streaming response
                        for block in response.content:
                            if hasattr(block, "text") and block.text:
                                yield block.text

                        # Record OTel + token tracking
                        api_span.set_attribute("llm.input_tokens", total_input_tokens)
                        api_span.set_attribute("llm.output_tokens", total_output_tokens)
                        api_span.set_attribute("llm.total_tokens",
                                               total_input_tokens + total_output_tokens)
                        api_span.set_attribute("llm.response_ms",
                                               int((time.time() - start_time) * 1000))
                        api_span.set_attribute("llm.tool_rounds", round_count)
                        api_span.set_status(Status(StatusCode.OK))

                        TokenUsageTracker.track_usage(
                            input_tokens=total_input_tokens,
                            output_tokens=total_output_tokens,
                            model=self.model,
                            endpoint=endpoint or "/llm/unknown",
                            call_type="streaming_with_tools",
                            user_id=user_id,
                            organization_id=organization_id,
                            conversation_id=conversation_id,
                            message_id=message_id,
                            request_type=request_type,
                            response_time_ms=int((time.time() - start_time) * 1000),
                            extra_data=extra_data
                        )

                        if user_id:
                            total_tokens = total_input_tokens + total_output_tokens
                            LLMQuotaService.increment_query(user_id)
                            LLMQuotaService.increment_tokens(user_id, total_tokens)

                        # Skip the normal streaming path below
                        api_span.set_status(Status(StatusCode.OK))
                        cb.record_success()
                        logger.info(f"Tool-use streaming completed "
                                    f"({round_count} tool rounds)")
                        return

                # Normal streaming path (no tools, or tools=None)
                async with self.client.messages.stream(**api_kwargs) as stream:
                    # Yield text chunks as they arrive
                    async for text in stream.text_stream:
                        yield text

                    # After streaming completes, get final message for token counts
                    final_message = await stream.get_final_message()

                    api_span.set_attribute("llm.input_tokens", final_message.usage.input_tokens)
                    api_span.set_attribute("llm.output_tokens", final_message.usage.output_tokens)
                    api_span.set_attribute("llm.total_tokens",
                                           final_message.usage.input_tokens + final_message.usage.output_tokens)
                    api_span.set_attribute("llm.response_ms",
                                           int((time.time() - start_time) * 1000))
                    api_span.set_status(Status(StatusCode.OK))

                    # Track token usage
                    TokenUsageTracker.track_usage(
                        input_tokens=final_message.usage.input_tokens,
                        output_tokens=final_message.usage.output_tokens,
                        model=self.model,
                        endpoint=endpoint or "/llm/unknown",
                        call_type="streaming",
                        user_id=user_id,
                        organization_id=organization_id,
                        conversation_id=conversation_id,
                        message_id=message_id,
                        request_type=request_type,
                        response_time_ms=int((time.time() - start_time) * 1000),
                        extra_data=extra_data
                    )

                    # Quota counters — increment after confirmed successful stream
                    if user_id:
                        total_tokens = final_message.usage.input_tokens + final_message.usage.output_tokens
                        LLMQuotaService.increment_query(user_id)
                        LLMQuotaService.increment_tokens(user_id, total_tokens)

            # Circuit breaker: record success
            cb.record_success()
            logger.info("Streaming response completed")

        except anthropic.APIError as e:
            # Circuit breaker: record failure
            cb.record_failure()
            # Track failed API call
            TokenUsageTracker.track_usage(
                input_tokens=0,
                output_tokens=0,
                model=self.model,
                endpoint=endpoint or "/llm/unknown",
                call_type="streaming",
                user_id=user_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                message_id=message_id,
                request_type=request_type,
                response_time_ms=int((time.time() - start_time) * 1000),
                extra_data=extra_data,
                error=True,
                error_message=str(e)
            )
            logger.error(f"Anthropic API error during streaming: {str(e)}")
            raise
        except Exception as e:
            import traceback
            logger.error(f"Error streaming insight: {str(e)}\n{traceback.format_exc()}")
            raise

    def _format_message_with_context(
        self,
        message: str,
        context_data: Dict[str, Any]
    ) -> str:
        """
        Format user message with contextual data for Claude.

        CRITICAL: This method formats data in a way that makes it IMPOSSIBLE
        for Claude to miss the actual numbers. We provide metrics in a clear,
        labeled format at the TOP of the message.

        Args:
            message: Original user message
            context_data: Dictionary containing relevant data

        Returns:
            Formatted message string with context
        """
        import json

        context_parts = [message, "\n\n"]

        # ========================================================================
        # ACCOUNT INFORMATION (always inject — prevents customer ID hallucination)
        # ========================================================================
        if "account_info" in context_data and context_data["account_info"]:
            context_parts.append("**ACCOUNT INFORMATION (use these exact values):**\n")
            for acc in context_data["account_info"]:
                context_parts.append(f"- Account Name: {acc.get('name')}\n")
                context_parts.append(f"- Google Ads Customer ID: {acc.get('customer_id')}\n")
            context_parts.append("\n")

        # ========================================================================
        # DATA FRESHNESS WARNINGS (render at top so Claude sees staleness first)
        # ========================================================================
        if "data_freshness" in context_data:
            freshness = context_data["data_freshness"]
            if freshness.get("freshness_warning"):
                context_parts.append("⚠️ DATA FRESHNESS WARNING: " + freshness["freshness_warning"] + "\n")
                context_parts.append(f"Latest data: {freshness.get('latest_data_date', 'unknown')} | "
                                     f"Status: {freshness.get('freshness_status', 'unknown')}\n\n")

        if "ga4_data_freshness" in context_data:
            ga4_fresh = context_data["ga4_data_freshness"]
            if ga4_fresh.get("freshness_warning"):
                context_parts.append("⚠️ GA4 DATA FRESHNESS: " + ga4_fresh["freshness_warning"] + "\n\n")

        # ========================================================================
        # COMPARISON DATA (time period or campaign side-by-side)
        # ========================================================================
        if "period_1" in context_data and "period_2" in context_data:
            p1 = context_data["period_1"] or {}
            p2 = context_data["period_2"] or {}
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 TIME PERIOD COMPARISON — USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")
            for label, metrics in [("PERIOD 1 (more recent)", p1), ("PERIOD 2 (baseline)", p2)]:
                context_parts.append(f"**{label}:**\n")
                context_parts.append(f"- Total Impressions: {metrics.get('total_impressions', 0):,}\n")
                context_parts.append(f"- Total Clicks: {metrics.get('total_clicks', 0):,}\n")
                context_parts.append(f"- CTR: {metrics.get('overall_ctr', 0):.2f}%\n")
                context_parts.append(f"- Total Conversions: {metrics.get('total_conversions', 0)}\n")
                context_parts.append(f"- Total Spend: ${metrics.get('total_cost', 0):,.2f}\n")
                context_parts.append(f"- CPA: ${metrics.get('overall_cpa', 0):,.2f}\n")
                context_parts.append(f"- ROAS: {metrics.get('overall_roas', 0):.2f}x\n\n")
            context_parts.append("⚠️ IMPORTANT: Compute deltas from these exact numbers. Do not estimate.\n")
            context_parts.append("=" * 80 + "\n\n")

        elif any(k.startswith("campaign_") and isinstance(context_data[k], dict) for k in context_data):
            campaign_keys = [k for k in context_data if k.startswith("campaign_") and isinstance(context_data[k], dict)]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 CAMPAIGN COMPARISON DATA — USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")
            for key in campaign_keys:
                metrics = context_data[key] or {}
                context_parts.append(f"**Campaign ID {key[len('campaign_'):]}:**\n")
                context_parts.append(f"- Total Impressions: {metrics.get('total_impressions', 0):,}\n")
                context_parts.append(f"- Total Clicks: {metrics.get('total_clicks', 0):,}\n")
                context_parts.append(f"- CTR: {metrics.get('overall_ctr', 0):.2f}%\n")
                context_parts.append(f"- Total Conversions: {metrics.get('total_conversions', 0)}\n")
                context_parts.append(f"- Total Spend: ${metrics.get('total_cost', 0):,.2f}\n")
                context_parts.append(f"- CPA: ${metrics.get('overall_cpa', 0):,.2f}\n")
                context_parts.append(f"- ROAS: {metrics.get('overall_roas', 0):.2f}x\n\n")
            context_parts.append("⚠️ IMPORTANT: Compare using these exact values. Do not estimate.\n")
            context_parts.append("=" * 80 + "\n\n")

        # ========================================================================
        # CRITICAL: SUMMARY METRICS AT THE TOP (Most Important!)
        # ========================================================================

        # Check for Meta Ads data (nested in meta_data)
        if "meta_data" in context_data and context_data["meta_data"]:
            meta_data = context_data["meta_data"]
            summary = meta_data.get("summary", {})
            campaigns = meta_data.get("campaigns", [])
            ads = meta_data.get("ads", [])

            context_parts.append("=" * 80 + "\n")
            context_parts.append("📱 META ADS METRICS - USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")

            context_parts.append("**OVERALL PERFORMANCE:**\n")
            context_parts.append(f"- Total Spend: ${summary.get('total_spend', 0):,.2f}\n")
            context_parts.append(f"- Total Leads: {summary.get('total_leads', 0)}\n")
            context_parts.append(f"- Cost Per Lead (CPL): ${summary.get('overall_cpl', 0) or 0:,.2f}\n")
            context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
            context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
            context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
            context_parts.append(f"- CPM: ${summary.get('overall_cpm', 0):.2f}\n")
            context_parts.append(f"- Reach: {summary.get('total_reach', 0):,}\n")
            context_parts.append(f"- Frequency: {summary.get('overall_frequency', 0):.2f}\n")
            context_parts.append(f"- Campaigns: {summary.get('campaign_count', 0)}\n")
            context_parts.append(f"- Ads: {summary.get('ad_count', 0)}\n\n")

            # Add campaign details
            if campaigns:
                context_parts.append("**CAMPAIGN BREAKDOWN:**\n")
                for c in campaigns[:10]:
                    # SECURITY: Sanitize campaign name to prevent indirect prompt injection
                    safe_name = sanitize_context_data(c.get('name', 'Unknown'), 'campaign_name')
                    context_parts.append(f"- {safe_name}: ")
                    context_parts.append(f"${c.get('spend', 0):.2f} spend, ")
                    context_parts.append(f"{c.get('leads', 0)} leads, ")
                    context_parts.append(f"CPL: ${c.get('cpl', 0) or 0:.2f}\n")
                context_parts.append("\n")

            # Add top ads
            if ads:
                context_parts.append("**TOP ADS BY SPEND:**\n")
                for a in ads[:10]:
                    # SECURITY: Sanitize ad name to prevent indirect prompt injection
                    safe_name = sanitize_context_data(a.get('name', 'Unknown'), 'ad_name')
                    context_parts.append(f"- {safe_name}: ")
                    context_parts.append(f"${a.get('spend', 0):.2f} spend, ")
                    context_parts.append(f"{a.get('leads', 0)} leads, ")
                    context_parts.append(f"CTR: {a.get('ctr', 0):.2f}%\n")
                context_parts.append("\n")

            context_parts.append("⚠️ IMPORTANT: Use these EXACT values in your response.\n")
            context_parts.append("=" * 80 + "\n\n")

        # Check for Call Notes Analytics data (NEW)
        if "summary" in context_data and isinstance(context_data["summary"], dict):
            summary = context_data["summary"]
            # Check if this looks like call notes data (not campaign data)
            if "total_notes" in summary or "total_admitted" in summary:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("📞 CALL NOTES ANALYTICS DATA - USE THESE EXACT VALUES\n")
                context_parts.append("=" * 80 + "\n\n")

                context_parts.append("**OVERALL CALL NOTES METRICS:**\n")
                context_parts.append(f"- Total Call Notes Analyzed: {summary.get('total_notes', 0):,}\n")
                context_parts.append(f"- Total Admitted to Treatment: {summary.get('total_admitted', 0)}\n")
                context_parts.append(f"- Overall Admission Rate: {summary.get('overall_admission_rate', 0):.1f}%\n")
                context_parts.append(f"- Total Barriers Identified: {summary.get('barriers_count', 0)}\n\n")

                # Add full barrier details if available
                barriers = context_data.get("barriers", [])
                if barriers:
                    context_parts.append("**DETAILED BARRIER BREAKDOWN:**\n")
                    for barrier in barriers[:15]:  # Show top 15 barriers
                        pattern = barrier.get("pattern", "unknown")
                        count = barrier.get("count", 0)
                        admission_rate = barrier.get("admission_rate", 0)
                        severity = barrier.get("severity", "MEDIUM")
                        context_parts.append(f"- {pattern}: {count} mentions, {admission_rate:.1f}% admission rate [{severity}]\n")
                    context_parts.append("\n")

                # Add patterns if available
                patterns = context_data.get("patterns", {})
                if patterns:
                    context_parts.append("**SUBSTANCE & SUCCESS FACTOR PATTERNS:**\n")
                    substances = {k: v for k, v in patterns.items() if any(x in k.lower() for x in ['alcohol', 'meth', 'cocaine', 'marijuana', 'opioid'])}
                    success_factors = {k: v for k, v in patterns.items() if any(x in k.lower() for x in ['family', 'employer', 'self', 'court'])}

                    if substances:
                        context_parts.append("Substances: ")
                        context_parts.append(", ".join([f"{k} ({v})" for k, v in list(substances.items())[:5]]) + "\n")
                    if success_factors:
                        context_parts.append("Success Factors: ")
                        context_parts.append(", ".join([f"{k} ({v})" for k, v in list(success_factors.items())[:5]]) + "\n")
                    context_parts.append("\n")

                context_parts.append("⚠️ IMPORTANT: Use these EXACT metrics when analyzing call notes. These are real data from Salesforce.\n")
                context_parts.append("=" * 80 + "\n\n")

        # Check for Google Ads data in cross-platform context (google_data key)
        if "google_data" in context_data and context_data["google_data"]:
            google_data = context_data["google_data"]
            summary = google_data.get("summary", {})
            campaigns = google_data.get("campaign_performance", [])

            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 GOOGLE ADS METRICS - USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")

            if not campaigns:
                context_parts.append("⚠️ NO DATA AVAILABLE: No campaign performance records found for this date range.\n")
                context_parts.append("Do NOT report $0 spend. Tell the user data is not yet available for this period.\n\n")
            else:
                context_parts.append("**OVERALL GOOGLE ADS PERFORMANCE:**\n")
                context_parts.append(f"- Total Spend: ${summary.get('total_cost', 0):,.2f}\n")
                context_parts.append(f"- Total Conversions: {summary.get('total_conversions', 0):,.1f}\n")
                context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
                context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
                context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
                context_parts.append(f"- Cost Per Conversion (CPA): ${summary.get('overall_cpa', 0):,.2f}\n")
                context_parts.append(f"- Return on Ad Spend (ROAS): {summary.get('overall_roas', 0):.2f}x\n")
                context_parts.append(f"- Conversion Value: ${summary.get('total_conversion_value', 0):,.2f}\n")
                context_parts.append(f"- Campaigns: {len(campaigns)}\n\n")

                context_parts.append("**GOOGLE ADS CAMPAIGN BREAKDOWN:**\n")
                outlier_notes = []
                for c in campaigns[:10]:
                    # SECURITY: Sanitize campaign name to prevent indirect prompt injection
                    safe_name = sanitize_context_data(c.get('campaign_name', 'Unknown'), 'campaign_name')
                    cpa_flag = " ⚠️[CPA OUTLIER — EXCLUDED FROM AVERAGES]" if c.get('cpa_is_outlier') else ""
                    ctr_flag = " ⚠️[CTR OUTLIER — BAD DATA, CAPPED AT 100%]" if c.get('ctr_is_outlier') else ""
                    context_parts.append(f"- {safe_name}: ")
                    context_parts.append(f"${c.get('cost', 0):,.2f} spend, ")
                    context_parts.append(f"{c.get('conversions', 0):.1f} conv, ")
                    context_parts.append(f"CPA: ${c.get('cpa', 0) or 0:,.2f}{cpa_flag}{ctr_flag}\n")
                    if c.get('cpa_is_outlier') or c.get('ctr_is_outlier'):
                        outlier_notes.append(safe_name)
                if outlier_notes:
                    context_parts.append(
                        f"\n⚠️ DATA QUALITY: {', '.join(outlier_notes)} flagged as statistical outliers. "
                        f"Do NOT include their CPA in overall averages. Mention the data quality issue to the user.\n"
                    )
                context_parts.append("\n")

                context_parts.append("⚠️ IMPORTANT: Use these EXACT Google Ads values in your response.\n")
            context_parts.append("=" * 80 + "\n\n")

        # Check for Google Ads summary (existing behavior - for non-cross-platform queries)
        # Exclude call notes data which also has "summary" but with different keys
        elif "summary" in context_data and "meta_data" not in context_data and "total_notes" not in context_data.get("summary", {}) and "total_admitted" not in context_data.get("summary", {}):
            summary = context_data["summary"]
            campaign_perf = context_data.get("campaign_performance") or context_data.get("ad_group_performance") or []

            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 KEY METRICS - USE THESE EXACT VALUES IN YOUR RESPONSE\n")
            context_parts.append("=" * 80 + "\n\n")

            if not campaign_perf:
                context_parts.append("⚠️ NO DATA AVAILABLE: No campaign performance records found for this date range.\n")
                context_parts.append("Do NOT report $0 spend. Tell the user data is not yet available for this period.\n")
                context_parts.append("Google Ads data typically syncs within a few hours after the day ends.\n\n")
            else:
                context_parts.append("**CAMPAIGN PERFORMANCE:**\n")
                context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
                context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
                context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
                context_parts.append(f"- Total Conversions: {summary.get('total_conversions', 0)}\n")
                context_parts.append(f"- Total Cost: ${summary.get('total_cost', 0):,.2f}\n")
                context_parts.append(f"- Conversion Value: ${summary.get('total_conversion_value', 0):,.2f}\n")
                context_parts.append(f"- Return on Ad Spend (ROAS): {summary.get('overall_roas', 0):.2f}x\n")
                context_parts.append(f"- Cost per Conversion: ${(summary.get('overall_cpa') or summary.get('cost_per_conversion') or 0):,.2f}\n")
                context_parts.append(f"- Average Cost per Click (CPC): ${summary.get('average_cpc', 0):.2f}\n")

                if summary.get('total_calls') is not None:
                    context_parts.append(f"\n**CALL TRACKING TOTALS:**\n")
                    context_parts.append(f"- Qualified Calls (inbound, >30s): {summary.get('total_calls', 0)}\n")
                    context_parts.append(f"- Average Call Duration: {summary.get('avg_call_duration', 0):.1f} seconds\n")
                context_parts.append("\n")

                # Warn Claude about any outlier campaigns so it doesn't silently average them in
                outlier_campaigns = [
                    c for c in campaign_perf
                    if c.get('cpa_is_outlier') or c.get('ctr_is_outlier')
                ]
                if outlier_campaigns:
                    context_parts.append("\n⚠️ DATA QUALITY WARNING:\n")
                    for oc in outlier_campaigns:
                        safe_oc_name = sanitize_context_data(oc.get('campaign_name', 'Unknown'), 'campaign_name')
                        if oc.get('cpa_is_outlier'):
                            context_parts.append(
                                f"  - {safe_oc_name}: CPA=${oc.get('cpa', 0):,.2f} is a statistical outlier (>${5000:,}). "
                                f"EXCLUDE from average CPA calculations. Flag this to the user.\n"
                            )
                        if oc.get('ctr_is_outlier'):
                            context_parts.append(
                                f"  - {safe_oc_name}: CTR was >100% (mathematically impossible, bad synced data). Capped at 100%.\n"
                            )
                    context_parts.append("\n")

                context_parts.append("⚠️ IMPORTANT: These are the ONLY metrics you should reference.\n")
                context_parts.append("⚠️ Do NOT generate or estimate any other numbers.\n\n")
            context_parts.append("=" * 80 + "\n\n")

        # ========================================================================
        # AD GROUP PERFORMANCE (when explicitly fetched for ad-group drill-down)
        # ========================================================================
        if "ad_group_performance" in context_data and context_data["ad_group_performance"]:
            ad_groups = context_data["ad_group_performance"]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 AD GROUP PERFORMANCE — USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")
            context_parts.append(f"Total ad groups returned: {len(ad_groups)}\n\n")
            context_parts.append("| Date | Ad Group | Campaign | Status | Spend | Clicks | Impr | CTR | Conv | CPA |\n")
            context_parts.append("|------|----------|----------|--------|-------|--------|------|-----|------|-----|\n")
            for ag in ad_groups[:50]:
                safe_ag_name = sanitize_context_data(ag.get('ad_group_name', 'Unknown'), 'ad_group_name')
                safe_camp_name = sanitize_context_data(ag.get('campaign_name', 'Unknown'), 'campaign_name')
                cpa_str = f"${ag.get('cpa', 0) or 0:,.2f}" if ag.get('cpa') else "N/A"
                date_str = ag.get('date', '') or ''
                context_parts.append(
                    f"| {date_str} | {safe_ag_name} | {safe_camp_name} | {ag.get('ad_group_status', '?')} | "
                    f"${ag.get('cost', 0):,.2f} | {ag.get('clicks', 0):,} | {ag.get('impressions', 0):,} | "
                    f"{ag.get('ctr', 0):.2f}% | {ag.get('conversions', 0):.1f} | {cpa_str} |\n"
                )
            context_parts.append("\n⚠️ IMPORTANT: Use these EXACT ad group values. Do not estimate.\n")
            context_parts.append("=" * 80 + "\n\n")

        # ========================================================================
        # Additional Context (CRM, Calls, Keywords, etc.)
        # ========================================================================

        # Add CRM data if present
        if "crm_data" in context_data:
            crm = context_data["crm_data"]
            context_parts.append("**CRM & LEAD DATA:**\n")
            context_parts.append(f"- Total Leads: {crm.get('total_leads', 0)}\n")
            context_parts.append(f"- VOB Verified: {crm.get('vob_verified', 0)}\n")
            context_parts.append(f"- VOB Rate: {crm.get('vob_rate', 0):.1f}%\n")
            context_parts.append(f"- Admitted: {crm.get('admitted', 0)}\n")
            context_parts.append(f"- Admission Rate: {crm.get('admission_rate', 0):.1f}%\n\n")

        # Add rep performance data if present
        if "rep_summary" in context_data:
            rep = context_data["rep_summary"]
            reps = rep.get("reps", [])
            totals = rep.get("totals", {})
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📞 REP PERFORMANCE DATA - USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")
            context_parts.append("**OVERALL REP METRICS:**\n")
            context_parts.append(f"- Total Calls: {totals.get('total_calls', 0):,}\n")
            context_parts.append(f"- Calls Answered: {totals.get('calls_answered', 0):,}\n")
            context_parts.append(f"- Calls Transferred: {totals.get('calls_transferred', 0):,}\n")
            context_parts.append(f"- Overall Answer Rate: {totals.get('overall_answer_rate', 0):.1f}%\n")
            context_parts.append(f"- Overall Transfer Rate: {totals.get('overall_transfer_rate', 0):.1f}%\n")
            context_parts.append(f"- Active Reps: {totals.get('reps_active', 0)}\n\n")

            if reps:
                context_parts.append("**PER-REP BREAKDOWN:**\n")
                for r in reps[:15]:
                    safe_name = sanitize_context_data(r.get("name", "Unknown"), "rep_name")
                    context_parts.append(
                        f"- {safe_name}: "
                        f"{r.get('total_calls', 0):,} calls, "
                        f"answer rate {r.get('answer_rate', 0):.1f}%, "
                        f"transfer rate {r.get('transfer_rate', 0):.1f}%, "
                        f"avg talk {r.get('avg_talk_time_seconds', 0)}s, "
                        f"{r.get('days_active', 0)} days active\n"
                    )
                context_parts.append("\n")

        if "speed_to_call" in context_data:
            speed = context_data["speed_to_call"]
            context_parts.append("**SPEED TO CALL (Lead Creation → First Call):**\n")
            context_parts.append(f"- Overall Avg Response: {speed.get('overall_avg_response_minutes', 0):.1f} minutes\n")
            context_parts.append(f"- Leads Measured: {speed.get('total_leads_measured', 0):,}\n")
            facilities = speed.get("by_facility", [])
            if facilities:
                context_parts.append("By Facility:\n")
                for f in facilities[:10]:
                    safe_fac = sanitize_context_data(f.get("facility_name", "Unknown"), "facility_name")
                    context_parts.append(
                        f"  - {safe_fac}: "
                        f"avg {f.get('avg_response_minutes', 0):.1f} min, "
                        f"median {f.get('median_response_minutes', 0):.1f} min, "
                        f"p90 {f.get('p90_response_minutes', 0):.1f} min "
                        f"({f.get('leads_with_calls', 0)} leads)\n"
                    )
            context_parts.append("\n")

        if "rep_hourly_distribution" in context_data:
            hourly = context_data["rep_hourly_distribution"]
            if hourly:
                context_parts.append("**CALLING HOURS DISTRIBUTION:**\n")
                active_hours = [h for h in hourly if h.get("total_calls", 0) > 0]
                for h in active_hours:
                    context_parts.append(
                        f"  {h.get('hour_label', '??:00')}: "
                        f"{h.get('total_calls', 0):,} calls "
                        f"({h.get('pct_of_total', 0):.1f}%)\n"
                    )
                context_parts.append("\n")

        if "rep_facility_breakdown" in context_data:
            fac_breakdown = context_data["rep_facility_breakdown"]
            if fac_breakdown:
                context_parts.append("**CALLS BY FACILITY:**\n")
                for fb in fac_breakdown[:15]:
                    safe_fac = sanitize_context_data(fb.get("facility_name", "Unknown"), "facility_name")
                    context_parts.append(
                        f"  - {safe_fac}: "
                        f"{fb.get('total_calls', 0):,} calls, "
                        f"{fb.get('total_transfers', 0)} transfers, "
                        f"transfer rate {fb.get('transfer_rate', 0):.1f}%\n"
                    )
                context_parts.append("\n")

        # Add landing page attribution if present
        if "landing_page_attribution" in context_data:
            lp_data = context_data["landing_page_attribution"]
            if lp_data:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("📄 LANDING PAGE ATTRIBUTION - SESSIONS TO ADMITS\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("| Landing Page | Sessions | Bounce% | Leads | Admits | Session→Lead% | Lead→Admit% |\n")
                context_parts.append("|-------------|----------|---------|-------|--------|--------------|------------|\n")
                for lp in lp_data[:20]:
                    page = sanitize_context_data(lp.get("landing_page", "N/A")[:60], "landing_page")
                    context_parts.append(
                        f"| {page} | {lp.get('sessions', 0):,} | "
                        f"{lp.get('bounce_rate', 0):.1f}% | "
                        f"{lp.get('total_leads', 0)} | "
                        f"{lp.get('admits', 0)} | "
                        f"{lp.get('session_to_lead_rate', 0):.2f}% | "
                        f"{lp.get('lead_to_admit_rate', 0):.1f}% |\n"
                    )
                context_parts.append("\n")

        # Add full funnel data if present
        if "full_funnel" in context_data:
            funnel_data = context_data["full_funnel"]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("🔄 FULL-FUNNEL ATTRIBUTION VIEW\n")
            context_parts.append("=" * 80 + "\n\n")

            for platform_key in ["google", "meta"]:
                pf = funnel_data.get(platform_key)
                if not pf:
                    continue
                label = "GOOGLE ADS" if platform_key == "google" else "META ADS"
                context_parts.append(f"**{label} FUNNEL:**\n")
                context_parts.append(f"  Spend: ${pf.get('spend', 0):,.2f}\n")
                context_parts.append(f"  Impressions: {pf.get('impressions', 0):,}\n")
                context_parts.append(f"  Clicks: {pf.get('clicks', 0):,}\n")
                if "calls" in pf:
                    context_parts.append(f"  Calls: {pf.get('calls', 0):,}\n")
                context_parts.append(f"  Leads: {pf.get('leads', 0):,}\n")
                context_parts.append(f"  VOBs: {pf.get('vobs', 0)}\n")
                context_parts.append(f"  Admits: {pf.get('admits', 0)}\n\n")

                rates = pf.get("conversion_rates", {})
                context_parts.append(f"  Conversion Rates:\n")
                context_parts.append(f"    Impression→Click: {rates.get('impression_to_click', 0):.2f}%\n")
                if "click_to_call" in rates:
                    context_parts.append(f"    Click→Call: {rates.get('click_to_call', 0):.2f}%\n")
                context_parts.append(f"    Click→Lead: {rates.get('click_to_lead', 0):.2f}%\n")
                context_parts.append(f"    Lead→VOB: {rates.get('lead_to_vob', 0):.1f}%\n")
                context_parts.append(f"    VOB→Admit: {rates.get('vob_to_admit', 0):.1f}%\n")
                context_parts.append(f"    Lead→Admit: {rates.get('lead_to_admit', 0):.1f}%\n\n")

                costs = pf.get("cost_per_stage", {})
                context_parts.append(f"  Cost Per Stage:\n")
                context_parts.append(f"    CPC: ${costs.get('cost_per_click', 0):,.2f}\n")
                if "cost_per_call" in costs:
                    context_parts.append(f"    Cost/Call: ${costs.get('cost_per_call', 0):,.2f}\n")
                context_parts.append(f"    CPL: ${costs.get('cost_per_lead', 0):,.2f}\n")
                context_parts.append(f"    Cost/VOB: ${costs.get('cost_per_vob', 0):,.2f}\n")
                context_parts.append(f"    Cost/Admit: ${costs.get('cost_per_admit', 0):,.2f}\n\n")

            context_parts.append("=" * 80 + "\n\n")

        # Add budget optimization recommendation if present
        if "budget_optimization" in context_data:
            bo = context_data["budget_optimization"]
            if bo.get("has_recommendation"):
                context_parts.append("=" * 80 + "\n")
                context_parts.append("💰 BUDGET OPTIMIZATION RECOMMENDATION\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append(f"Confidence: {bo.get('confidence', 'unknown').upper()}\n\n")

                curr = bo.get("current_allocation", {})
                context_parts.append("**Current Allocation:**\n")
                context_parts.append(f"  Google: ${curr.get('google_spend', 0):,.2f} ({curr.get('google_pct', 0):.1f}%)\n")
                context_parts.append(f"  Meta: ${curr.get('meta_spend', 0):,.2f} ({curr.get('meta_pct', 0):.1f}%)\n\n")

                rec = bo.get("recommended_allocation", {})
                context_parts.append("**Recommended Allocation:**\n")
                context_parts.append(f"  Google: ${rec.get('google_spend', 0):,.2f} ({rec.get('google_pct', 0):.1f}%)\n")
                context_parts.append(f"  Meta: ${rec.get('meta_spend', 0):,.2f} ({rec.get('meta_pct', 0):.1f}%)\n\n")

                cpa = bo.get("cpa_comparison", {})
                context_parts.append("**CPA Comparison:**\n")
                g_cpa = cpa.get("google_cost_per_admit")
                m_cpa = cpa.get("meta_cost_per_admit")
                context_parts.append(f"  Google Cost/Admit: {'${:,.2f}'.format(g_cpa) if g_cpa else 'N/A'} ({cpa.get('google_admits', 0)} admits)\n")
                context_parts.append(f"  Meta Cost/Admit: {'${:,.2f}'.format(m_cpa) if m_cpa else 'N/A'} ({cpa.get('meta_admits', 0)} admits)\n\n")

                if bo.get("shift_description"):
                    context_parts.append(f"**Recommendation:** {bo['shift_description']}\n\n")

                for warning in bo.get("warnings", []):
                    context_parts.append(f"⚠️ {warning}\n")
                context_parts.append("\n")

        # Add insurance-by-campaign if present
        if "insurance_by_campaign" in context_data:
            ins_data = context_data["insurance_by_campaign"]
            if ins_data:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🏥 INSURANCE COVERAGE BY CAMPAIGN\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("| Campaign | Leads | Insured | Coverage% | Admits | Insured Admits | Admit Rate | Insured Admit Rate |\n")
                context_parts.append("|----------|-------|---------|----------|--------|---------------|------------|-------------------|\n")
                for ic in ins_data[:20]:
                    safe_name = sanitize_context_data(ic.get("campaign_name", "Unknown"), "campaign_name")
                    deductible_str = f"${ic['avg_deductible']:,.0f}" if ic.get("avg_deductible") else "N/A"
                    context_parts.append(
                        f"| {safe_name} | {ic.get('total_leads', 0)} | "
                        f"{ic.get('insured_count', 0)} | "
                        f"{ic.get('coverage_rate', 0):.1f}% | "
                        f"{ic.get('total_admits', 0)} | "
                        f"{ic.get('insured_admits', 0)} | "
                        f"{ic.get('overall_admit_rate', 0):.1f}% | "
                        f"{ic.get('insured_admit_rate', 0):.1f}% |\n"
                    )
                context_parts.append("\n")

        # Add call data if present
        if "call_data" in context_data:
            calls = context_data["call_data"]
            qualified_calls = calls.get('total_calls', 0)
            raw_calls = calls.get('raw_total_calls', 0)
            threshold = calls.get('qualified_call_threshold_seconds', 30)
            context_parts.append("**CALL TRACKING DATA:**\n")
            context_parts.append(f"- Qualified Calls (inbound, >{threshold}s): {qualified_calls}\n")
            if raw_calls and raw_calls != qualified_calls:
                context_parts.append(f"- Raw Call Events (all types incl. outbound, forms, SMS): {raw_calls}\n")
                context_parts.append(f"  (When reporting call volume, always use the Qualified Calls number)\n")
            avg_talk = calls.get('average_talk_time_seconds') or 0
            avg_dur = calls.get('average_duration_seconds') or calls.get('avg_duration_seconds') or 0
            context_parts.append(
                f"- Average Talk Time (conversation only, excl. ring): {avg_talk:.1f} seconds\n"
            )
            context_parts.append(
                f"- Average Call Duration (total incl. ring time): {avg_dur:.1f} seconds\n"
            )

            # State-level call metrics (sorted by avg duration)
            if "state_metrics" in calls and calls["state_metrics"]:
                context_parts.append("\n**CALL DURATION BY STATE (sorted by avg duration):**\n")
                for state_data in calls["state_metrics"][:10]:  # Top 10 states
                    state = state_data.get('state', 'Unknown')
                    call_count = state_data.get('call_count', 0)
                    avg_duration = state_data.get('avg_duration_seconds') or 0
                    context_parts.append(
                        f"  • {state}: {call_count} calls, "
                        f"avg duration {avg_duration:.1f} seconds\n"
                    )
                context_parts.append("\n")

            # City-level call metrics
            if "city_metrics" in calls and calls["city_metrics"]:
                context_parts.append("**TOP CITIES BY CALL VOLUME:**\n")
                for city_data in calls["city_metrics"][:5]:  # Top 5 cities
                    city = city_data.get('city', 'Unknown')
                    state = city_data.get('state', '')
                    call_count = city_data.get('call_count', 0)
                    avg_duration = city_data.get('avg_duration_seconds') or 0
                    context_parts.append(
                        f"  • {city}, {state}: {call_count} calls, "
                        f"avg duration {avg_duration:.1f} seconds\n"
                    )
                context_parts.append("\n")

            if "call_outcomes" in calls:
                context_parts.append("**CALL OUTCOMES:**\n")
                for outcome, count in calls["call_outcomes"].items():
                    context_parts.append(f"  • {outcome}: {count}\n")
            context_parts.append("\n")

            # ------------------------------------------------------------------
            # AD COPY INTENT → CALL QUALITY
            # RSA headline/description text is not stored in the sync.
            # Keyword and utm_content are the authoritative proxies.
            # ------------------------------------------------------------------
            kq = calls.get("keyword_call_quality", {})
            by_keyword = kq.get("by_keyword", [])
            by_utm = kq.get("by_utm_content", [])

            if by_keyword or by_utm:
                context_parts.append("=" * 80 + "\n")
                context_parts.append(
                    "📞 AD COPY INTENT → CALL QUALITY\n"
                    "NOTE: Google RSA headline/description text is not captured in the data sync.\n"
                    "Keyword (the bid keyword that triggered the ad) and utm_content (the ad variant tag)\n"
                    "are the best available proxies for what ad copy drove each call.\n"
                    "Use these to answer questions about which ad messaging correlates with better calls.\n"
                )
                context_parts.append("=" * 80 + "\n\n")

            if by_keyword:
                context_parts.append(
                    "**KEYWORD → CALL QUALITY** "
                    "(top 25 by avg talk time, min 3 calls, inbound >30s only):\n"
                    "Columns: keyword | calls | answer% | avg_talk_sec | 5min+% | likelihood\n"
                )
                for kw in by_keyword:
                    safe_kw = sanitize_context_data(kw.get('keyword', 'N/A'), 'keyword')
                    context_parts.append(
                        f"  • \"{safe_kw}\": {kw['calls']} calls, "
                        f"{kw['answer_rate_pct']}% answered, "
                        f"{kw['avg_talk_sec']}s avg talk, "
                        f"{kw['pct_5min_plus']}% 5min+, "
                        f"likelihood={kw['avg_likelihood']}\n"
                    )
                context_parts.append("\n")

            if by_utm:
                context_parts.append(
                    "**UTM CONTENT (ad copy variant) → CALL QUALITY** "
                    "(top 25 by avg talk time, min 3 calls):\n"
                    "utm_content is set per-ad and reflects the ad messaging theme.\n"
                )
                for utm in by_utm:
                    safe_utm = sanitize_context_data(utm.get('utm_content', 'N/A'), 'utm_content')
                    context_parts.append(
                        f"  • \"{safe_utm}\": {utm['calls']} calls, "
                        f"{utm['answer_rate_pct']}% answered, "
                        f"{utm['avg_talk_sec']}s avg talk, "
                        f"{utm['pct_5min_plus']}% 5min+, "
                        f"likelihood={utm['avg_likelihood']}\n"
                    )
                context_parts.append("\n")

        # ========================================================================
        # GA4 WEBSITE ANALYTICS DATA
        # ========================================================================

        # GA4 Summary (aggregate website metrics)
        if "ga4_summary" in context_data and context_data["ga4_summary"]:
            ga4_summary = context_data["ga4_summary"]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("🌐 GA4 WEBSITE ANALYTICS — SUMMARY\n")
            context_parts.append("=" * 80 + "\n\n")
            if isinstance(ga4_summary, list) and ga4_summary:
                # Aggregate across date rows
                total_sessions = sum(r.get("total_sessions", 0) for r in ga4_summary)
                total_users = sum(r.get("active_users", 0) for r in ga4_summary)
                total_new_users = sum(r.get("new_users", 0) for r in ga4_summary)
                total_page_views = sum(r.get("total_page_views", 0) for r in ga4_summary)
                total_conversions = sum(r.get("total_conversions", 0) for r in ga4_summary)
                avg_engagement = sum(r.get("engagement_rate", 0) for r in ga4_summary) / len(ga4_summary)
                avg_bounce = sum(r.get("bounce_rate", 0) for r in ga4_summary) / len(ga4_summary)
                avg_duration = sum(r.get("avg_session_duration", 0) for r in ga4_summary) / len(ga4_summary)

                context_parts.append("**WEBSITE PERFORMANCE:**\n")
                context_parts.append(f"- Total Sessions: {total_sessions:,}\n")
                context_parts.append(f"- Active Users: {total_users:,}\n")
                context_parts.append(f"- New Users: {total_new_users:,}\n")
                context_parts.append(f"- Total Page Views: {total_page_views:,}\n")
                context_parts.append(f"- Engagement Rate: {avg_engagement:.1f}%\n")
                context_parts.append(f"- Bounce Rate: {avg_bounce:.1f}%\n")
                context_parts.append(f"- Avg Session Duration: {avg_duration:.1f}s\n")
                context_parts.append(f"- Total Conversions: {total_conversions:,}\n\n")

        # GA4 Traffic Sources
        if "ga4_traffic_sources" in context_data and context_data["ga4_traffic_sources"]:
            sources = context_data["ga4_traffic_sources"]
            if isinstance(sources, list) and sources:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🌐 GA4 WEBSITE ANALYTICS — TRAFFIC SOURCES\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("**TOP TRAFFIC SOURCES (by sessions):**\n")
                sorted_sources = sorted(sources, key=lambda x: x.get("sessions", 0), reverse=True)
                for src in sorted_sources[:20]:
                    source = src.get("source", "unknown")
                    medium = src.get("medium", "unknown")
                    channel = src.get("channel", "")
                    sessions = src.get("sessions", 0)
                    engagement = src.get("engagement_rate", 0)
                    bounce = src.get("bounce_rate", 0)
                    conversions = src.get("conversions", 0)
                    channel_str = f" [{channel}]" if channel else ""
                    context_parts.append(
                        f"- {source} / {medium}{channel_str}: {sessions:,} sessions, "
                        f"{engagement:.1f}% engagement, {bounce:.1f}% bounce, "
                        f"{conversions:,} conversions\n"
                    )
                context_parts.append("\n")

        # GA4 Landing Pages
        if "ga4_landing_pages" in context_data and context_data["ga4_landing_pages"]:
            pages = context_data["ga4_landing_pages"]
            if isinstance(pages, list) and pages:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🌐 GA4 WEBSITE ANALYTICS — LANDING PAGES\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("**TOP LANDING PAGES (by sessions):**\n")
                sorted_pages = sorted(pages, key=lambda x: x.get("sessions", 0), reverse=True)
                for pg in sorted_pages[:20]:
                    page = pg.get("landing_page", "unknown")
                    sessions = pg.get("sessions", 0)
                    bounce = pg.get("bounce_rate", 0)
                    engagement = pg.get("engagement_rate", 0)
                    conversions = pg.get("conversions", 0)
                    conv_rate = pg.get("conversion_rate", 0)
                    context_parts.append(
                        f"- {page}: {sessions:,} sessions, {bounce:.1f}% bounce, "
                        f"{engagement:.1f}% engagement, {conversions:,} conversions "
                        f"({conv_rate:.1f}% conv rate)\n"
                    )
                context_parts.append("\n")

        # GA4 Device Performance
        if "ga4_devices" in context_data and context_data["ga4_devices"]:
            devices = context_data["ga4_devices"]
            if isinstance(devices, list) and devices:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🌐 GA4 WEBSITE ANALYTICS — DEVICE PERFORMANCE\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("**PERFORMANCE BY DEVICE:**\n")
                for dev in devices:
                    category = dev.get("device_category", "unknown")
                    sessions = dev.get("sessions", 0)
                    engagement = dev.get("engagement_rate", 0)
                    bounce = dev.get("bounce_rate", 0)
                    conversions = dev.get("conversions", 0)
                    conv_rate = dev.get("conversion_rate", 0)
                    context_parts.append(
                        f"- {category}: {sessions:,} sessions, {engagement:.1f}% engagement, "
                        f"{bounce:.1f}% bounce, {conversions:,} conversions ({conv_rate:.1f}% conv rate)\n"
                    )
                context_parts.append("\n")

        # GA4 Site Search
        if "ga4_site_search" in context_data and context_data["ga4_site_search"]:
            searches = context_data["ga4_site_search"]
            if isinstance(searches, list) and searches:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🌐 GA4 WEBSITE ANALYTICS — SITE SEARCH\n")
                context_parts.append("=" * 80 + "\n\n")
                context_parts.append("**TOP SITE SEARCH TERMS:**\n")
                sorted_searches = sorted(searches, key=lambda x: x.get("total_searches", 0), reverse=True)
                for term in sorted_searches[:20]:
                    search_term = term.get("search_term", "unknown")
                    total = term.get("total_searches", 0)
                    users = term.get("unique_users", 0)
                    context_parts.append(f"- \"{search_term}\": {total:,} searches, {users:,} unique users\n")
                context_parts.append("\n")

        # Generic handler for extended GA4 tables (pages, geo, events, acquisition, etc.)
        _ga4_extended_keys = [
            "ga4_pages", "ga4_geo", "ga4_events", "ga4_acquisition",
            "ga4_user_types", "ga4_hourly_patterns", "ga4_scroll_depth",
            "ga4_file_downloads", "ga4_outbound_clicks", "ga4_video_engagement",
            "ga4_content_groups", "ga4_languages", "ga4_referrers",
            "ga4_google_ads_bridge",
        ]
        for ga4_key in _ga4_extended_keys:
            if ga4_key in context_data and context_data[ga4_key]:
                rows = context_data[ga4_key]
                if isinstance(rows, list) and rows:
                    label = ga4_key.replace("ga4_", "").replace("_", " ").upper()
                    context_parts.append("=" * 80 + "\n")
                    context_parts.append(f"🌐 GA4 WEBSITE ANALYTICS — {label}\n")
                    context_parts.append("=" * 80 + "\n\n")
                    # Format as key-value pairs per row
                    for row in rows[:20]:
                        parts = [f"{k}: {v}" for k, v in row.items() if v is not None and k != "organization_id"]
                        context_parts.append("- " + " | ".join(parts) + "\n")
                    if len(rows) > 20:
                        context_parts.append(f"... and {len(rows) - 20} more rows\n")
                    context_parts.append("\n")

        # Add search term data if present (what users actually searched for)
        if "search_term_performance" in context_data:
            search_terms = context_data["search_term_performance"]
            if search_terms:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🔍 **SEARCH TERM PERFORMANCE DATA**\n")
                context_parts.append("=" * 80 + "\n")
                context_parts.append("(These are the actual queries users searched on Google)\n\n")
                context_parts.append(f"- Total Unique Search Terms: {len(search_terms)}\n")

                # Calculate aggregate metrics
                total_clicks = sum(st.get('clicks', 0) for st in search_terms)
                total_cost = sum(st.get('cost', 0) for st in search_terms)
                total_conversions = sum(st.get('conversions', 0) for st in search_terms)
                total_impressions = sum(st.get('impressions', 0) for st in search_terms)

                context_parts.append(f"- Total Clicks: {total_clicks:,}\n")
                context_parts.append(f"- Total Cost: ${total_cost:,.2f}\n")
                context_parts.append(f"- Total Conversions: {total_conversions:.1f}\n")
                context_parts.append(f"- Total Impressions: {total_impressions:,}\n\n")

                # Top search terms by cost (highest spend)
                top_by_cost = sorted(search_terms, key=lambda x: x.get('cost', 0), reverse=True)[:20]
                context_parts.append("**TOP 20 SEARCH TERMS BY COST (Highest Spend):**\n")
                context_parts.append("| Search Term | Clicks | Cost | Conv | CPA | Action |\n")
                context_parts.append("|-------------|--------|------|------|-----|--------|\n")
                for st in top_by_cost:
                    # SECURITY: Sanitize search term to prevent indirect prompt injection
                    term = sanitize_context_data(st.get('search_term', 'N/A')[:50], 'search_term')
                    clicks = st.get('clicks', 0)
                    cost = st.get('cost', 0)
                    conv = st.get('conversions', 0)
                    cpa = f"${st.get('cpa'):.2f}" if st.get('cpa') else "N/A"
                    action = "✅ KEEP" if conv > 0 else "🚨 REVIEW"
                    context_parts.append(f"| {term} | {clicks} | ${cost:.2f} | {conv:.1f} | {cpa} | {action} |\n")
                context_parts.append("\n")

                # Search terms with conversions (performers)
                with_conversions = [st for st in search_terms if st.get('conversions', 0) > 0]
                if with_conversions:
                    top_converters = sorted(with_conversions, key=lambda x: x.get('conversions', 0), reverse=True)[:10]
                    context_parts.append("**TOP CONVERTING SEARCH TERMS (These Work!):**\n")
                    for st in top_converters:
                        # SECURITY: Sanitize search term
                        term = sanitize_context_data(st.get('search_term', 'N/A'), 'search_term')
                        conv = st.get('conversions', 0)
                        cost = st.get('cost', 0)
                        cpa = cost / conv if conv > 0 else 0
                        context_parts.append(f"  ✅ [{term}]: {conv:.1f} conversions, ${cost:.2f} cost, CPA: ${cpa:.2f}\n")
                    context_parts.append("\n")

                # Search terms with 0 conversions but high cost (wasteful)
                zero_conv = [st for st in search_terms if st.get('conversions', 0) == 0 and st.get('cost', 0) > 10]
                if zero_conv:
                    worst_performers = sorted(zero_conv, key=lambda x: x.get('cost', 0), reverse=True)[:15]
                    context_parts.append("**🚨 WASTEFUL SEARCH TERMS (0 Conversions, High Cost - Add as Negative Keywords!):**\n")
                    for st in worst_performers:
                        # SECURITY: Sanitize search term
                        term = sanitize_context_data(st.get('search_term', 'N/A'), 'search_term')
                        clicks = st.get('clicks', 0)
                        cost = st.get('cost', 0)
                        context_parts.append(f"  🚨 [{term}]: ${cost:.2f} wasted, {clicks} clicks, 0 conversions\n")
                    context_parts.append("\n")

                context_parts.append("=" * 80 + "\n\n")

        # Add keyword data if present
        if "keyword_performance" in context_data:
            keywords = context_data["keyword_performance"]
            if keywords:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("⚠️ KEYWORD PERFORMANCE DATA — USE THESE EXACT SPEND VALUES (authoritative, overrides any prior values)\n")
                context_parts.append("=" * 80 + "\n")
                # Pre-compute all per-campaign aggregates including zero-impression counts
                from collections import Counter
                campaign_kw_counts = Counter(kw.get('campaign_name', 'Unknown') for kw in keywords)
                campaign_kw_spend = {}
                campaign_kw_zero_imp = {}
                for kw in keywords:
                    cn = kw.get('campaign_name', 'Unknown')
                    campaign_kw_spend[cn] = campaign_kw_spend.get(cn, 0) + kw.get('cost', 0)
                    if kw.get('impressions', 0) == 0:
                        campaign_kw_zero_imp[cn] = campaign_kw_zero_imp.get(cn, 0) + 1
                total_zero_imp = sum(campaign_kw_zero_imp.values())
                total_kws = len(keywords)

                # Lead with account-level totals so Claude anchors on the full picture
                context_parts.append(f"- Total Keywords in Account: {total_kws}\n")
                if total_zero_imp > 0:
                    context_parts.append(
                        f"- Keywords with Zero Impressions (ACCOUNT TOTAL, ALL campaigns): {total_zero_imp}\n"
                    )
                context_parts.append("- Per-campaign breakdown:\n")
                for cn, cnt in campaign_kw_counts.most_common():
                    safe_cn = sanitize_context_data(cn, 'campaign_name')
                    zero_imp_cnt = campaign_kw_zero_imp.get(cn, 0)
                    context_parts.append(
                        f"  • {safe_cn}: {cnt} keywords, ${campaign_kw_spend.get(cn, 0):.2f} spend, "
                        f"{zero_imp_cnt} with zero impressions\n"
                    )
                context_parts.append("\n")

                # Pre-compute status breakdown for the header
                enabled_kws = [kw for kw in keywords if (kw.get('keyword_status') or 'ENABLED') == 'ENABLED']
                paused_kws = [kw for kw in keywords if (kw.get('keyword_status') or '') == 'PAUSED']
                removed_kws = [kw for kw in keywords if (kw.get('keyword_status') or '') == 'REMOVED']
                context_parts.append(
                    f"- Keyword Status Breakdown: {len(enabled_kws)} ENABLED, "
                    f"{len(paused_kws)} PAUSED, {len(removed_kws)} REMOVED "
                    f"(of {total_kws} total)\n\n"
                )

                # Pre-compute QS-bucketed totals — ENABLED keywords only (PAUSED/REMOVED have stale/NULL QS)
                qs_buckets: dict = {}
                for kw in enabled_kws:
                    qs = kw.get('quality_score')
                    if qs is not None:
                        bucket = int(round(float(qs)))
                        if bucket not in qs_buckets:
                            qs_buckets[bucket] = {'count': 0, 'spend': 0.0, 'conv': 0.0, 'clicks': 0}
                        qs_buckets[bucket]['count'] += 1
                        qs_buckets[bucket]['spend'] += kw.get('cost', 0)
                        qs_buckets[bucket]['conv'] += kw.get('conversions', 0)
                        qs_buckets[bucket]['clicks'] += kw.get('clicks', 0)
                if qs_buckets:
                    context_parts.append(
                        f"⚠️ AUTHORITATIVE QUALITY SCORE DISTRIBUTION — computed from {len(enabled_kws)} ENABLED keywords only.\n"
                        f"⚠️ PAUSED/REMOVED keywords are excluded (Google stops updating QS when paused).\n"
                        f"⚠️ USE THESE EXACT NUMBERS. Do NOT re-count or re-sum from the sample tables below.\n"
                        f"⚠️ The keyword tables below are TOP-N SAMPLES only and do NOT represent the full set.\n"
                    )
                    for qs_val in sorted(qs_buckets.keys()):
                        b = qs_buckets[qs_val]
                        context_parts.append(
                            f"  QS {qs_val}: {b['count']} keywords, ${b['spend']:.2f} spend, "
                            f"{b['conv']:.1f} conv, {b['clicks']} clicks\n"
                        )
                    context_parts.append("\n")

                # Zero-impression block already computed above (campaign_kw_zero_imp / total_zero_imp)
                # Re-emit a bolded standalone reminder so Claude sees the total twice
                if total_zero_imp > 0:
                    context_parts.append(
                        f"⚠️ REMINDER — ACCOUNT-WIDE ZERO-IMPRESSION TOTAL: {total_zero_imp} keywords "
                        f"across ALL campaigns have zero impressions in this period. "
                        f"When asked 'how many keywords have zero impressions', the answer is {total_zero_imp}.\n\n"
                    )

                # Warn Claude about keyword-level outliers before the spend table
                kw_outliers = [
                    kw for kw in keywords
                    if kw.get('cpa_is_outlier') or kw.get('ctr_is_outlier') or kw.get('cpc_is_outlier')
                ]
                if kw_outliers:
                    context_parts.append("⚠️ KEYWORD DATA QUALITY FLAGS:\n")
                    for kw in kw_outliers[:10]:
                        safe_kw = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        flags = []
                        if kw.get('cpa_is_outlier'):
                            flags.append(f"CPA=${kw.get('cost_per_conversion', 0):,.2f} (outlier >${5000:,})")
                        if kw.get('cpc_is_outlier'):
                            flags.append(f"CPC=${kw.get('average_cpc', 0):.2f} (outlier >${500})")
                        if kw.get('ctr_is_outlier'):
                            flags.append("CTR was >100% (bad data, capped)")
                        context_parts.append(
                            f"  ⚠️ [{safe_kw} {kw.get('match_type', '')}]: {', '.join(flags)} — EXCLUDE from averages\n"
                        )
                    context_parts.append("\n")

                # Show top 50 keywords by SPEND (includes all fields Claude needs for cost analysis)
                top_keywords_spend = sorted(keywords, key=lambda k: k.get('cost', 0), reverse=True)[:50]
                if top_keywords_spend:
                    context_parts.append(f"**Top {len(top_keywords_spend)} Keywords by Spend (SAMPLE — use pre-computed totals above for aggregate statistics):**\n")
                    for kw in top_keywords_spend:
                        cpa = kw.get('cost_per_conversion')
                        if not cpa and kw.get('conversions', 0) > 0 and kw.get('cost', 0) > 0:
                            cpa = kw.get('cost') / kw.get('conversions')
                        cpa_str = f"${cpa:.2f}" if cpa else "N/A"
                        if kw.get('cpa_is_outlier'):
                            cpa_str += " ⚠️[OUTLIER]"
                        safe_keyword = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        safe_campaign = sanitize_context_data(kw.get('campaign_name', 'N/A'), 'campaign_name')
                        safe_ag_name = sanitize_context_data(kw.get('ad_group_name', '') or '', 'ad_group_name')
                        status_tag = kw.get('keyword_status') or 'ENABLED'
                        context_parts.append(
                            f"  • {safe_keyword} [{kw.get('match_type', 'N/A')}] ({safe_campaign} / {safe_ag_name}) [{status_tag}]: "
                            f"spend=${kw.get('cost', 0):.2f}, "
                            f"clicks={kw.get('clicks', 0)}, "
                            f"conversions={kw.get('conversions', 0):.1f}, "
                            f"CPA={cpa_str}, "
                            f"QS={kw.get('quality_score', 'N/A')}\n"
                        )
                    context_parts.append("\n")

                # Show top 15 keywords by clicks (with spend included)
                top_keywords_clicks = sorted(keywords, key=lambda k: k.get('clicks', 0), reverse=True)[:10]
                if top_keywords_clicks:
                    context_parts.append("**Top 10 Keywords by Clicks:**\n")
                    for kw in top_keywords_clicks:
                        cpa = kw.get('cost_per_conversion')
                        if not cpa and kw.get('conversions', 0) > 0 and kw.get('cost', 0) > 0:
                            cpa = kw.get('cost') / kw.get('conversions')
                        cpa_str = f"${cpa:.2f}" if cpa else "N/A"
                        safe_keyword = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        safe_campaign = sanitize_context_data(kw.get('campaign_name', 'N/A'), 'campaign_name')
                        safe_ag_name = sanitize_context_data(kw.get('ad_group_name', '') or '', 'ad_group_name')
                        status_tag = kw.get('keyword_status') or 'ENABLED'
                        context_parts.append(
                            f"  • {safe_keyword} [{kw.get('match_type', 'N/A')}] ({safe_campaign} / {safe_ag_name}) [{status_tag}]: "
                            f"spend=${kw.get('cost', 0):.2f}, "
                            f"{kw.get('clicks', 0)} clicks, "
                            f"{kw.get('conversions', 0):.1f} conversions, "
                            f"CPA: {cpa_str}, "
                            f"QS: {kw.get('quality_score', 'N/A')}\n"
                        )
                    context_parts.append("\n")

                # Show top 10 keywords by BEST cost per conversion (lowest CPA)
                keywords_with_cpa = [k for k in keywords if k.get('cost_per_conversion') and k.get('cost_per_conversion') > 0]
                if keywords_with_cpa:
                    top_keywords_cpa = sorted(keywords_with_cpa, key=lambda k: k.get('cost_per_conversion', float('inf')))[:10]
                    context_parts.append("**Top 10 Keywords by BEST Cost Per Conversion (Lowest CPA):**\n")
                    for kw in top_keywords_cpa:
                        safe_keyword = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        safe_campaign = sanitize_context_data(kw.get('campaign_name', 'N/A'), 'campaign_name')
                        safe_ag_name = sanitize_context_data(kw.get('ad_group_name', '') or '', 'ad_group_name')
                        status_tag = kw.get('keyword_status') or 'ENABLED'
                        context_parts.append(
                            f"  • {safe_keyword} [{kw.get('match_type', 'N/A')}] ({safe_campaign} / {safe_ag_name}) [{status_tag}]: "
                            f"spend=${kw.get('cost', 0):.2f}, "
                            f"CPA: ${kw.get('cost_per_conversion', 0):.2f}, "
                            f"{kw.get('conversions', 0)} conversions, "
                            f"{kw.get('clicks', 0)} clicks, "
                            f"QS: {kw.get('quality_score', 'N/A')}\n"
                        )
                    context_parts.append("\n")

                # Show top 10 keywords by conversions — prefer pre-computed
                # rankings from the fetcher (built from FULL aggregation before
                # truncation) to avoid re-ranking the already-truncated sample.
                # See ClickUp 86e0tac6e.
                kw_rankings = context_data.get("keyword_performance_rankings") or {}
                pre_top_conv = kw_rankings.get('_top_by_conversions') or []
                if pre_top_conv:
                    top_keywords_conv = [k for k in pre_top_conv if k.get('conversions', 0) > 0][:10]
                else:
                    keywords_with_conv = [k for k in keywords if k.get('conversions', 0) > 0]
                    top_keywords_conv = sorted(keywords_with_conv, key=lambda k: k.get('conversions', 0), reverse=True)[:10]
                if top_keywords_conv:
                    context_parts.append("**Top 10 Keywords by Conversions:**\n")
                    for kw in top_keywords_conv:
                        cpa = kw.get('cost_per_conversion')
                        if not cpa and kw.get('conversions', 0) > 0 and kw.get('cost', 0) > 0:
                            cpa = kw.get('cost') / kw.get('conversions')
                        cpa_str = f"${cpa:.2f}" if cpa else "N/A"
                        safe_keyword = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        safe_campaign = sanitize_context_data(kw.get('campaign_name', 'N/A'), 'campaign_name')
                        safe_ag_name = sanitize_context_data(kw.get('ad_group_name', '') or '', 'ad_group_name')
                        status_tag = kw.get('keyword_status') or 'ENABLED'
                        context_parts.append(
                            f"  • {safe_keyword} [{kw.get('match_type', 'N/A')}] ({safe_campaign} / {safe_ag_name}) [{status_tag}]: "
                            f"spend=${kw.get('cost', 0):.2f}, "
                            f"{kw.get('conversions', 0):.1f} conversions, "
                            f"CPA: {cpa_str}, "
                            f"{kw.get('clicks', 0)} clicks\n"
                        )
                context_parts.append("\n")

                # Show zero-conversion keywords with significant spend (waste analysis)
                # Only ENABLED keywords — PAUSED ones already stopped spending
                wasteful_keywords = [
                    k for k in keywords
                    if k.get('conversions', 0) == 0
                    and k.get('cost', 0) > 50
                    and (k.get('keyword_status') or 'ENABLED') == 'ENABLED'
                ]
                if wasteful_keywords:
                    wasteful_keywords.sort(key=lambda k: k.get('cost', 0), reverse=True)
                    shown = wasteful_keywords[:20]
                    # Pre-compute all totals in Python — never let Claude sum these
                    total_waste = sum(kw.get('cost', 0) for kw in shown)
                    top10_waste = sum(kw.get('cost', 0) for kw in shown[:10])
                    secondary_waste = sum(kw.get('cost', 0) for kw in shown[10:])
                    context_parts.append("**⚠️ Zero-Conversion Keywords with Significant Spend — ENABLED ONLY (actionable waste):**\n")
                    context_parts.append(f"  PRE-COMPUTED TOTALS — use these exact figures, do NOT recalculate:\n")
                    context_parts.append(f"    • Top-10 subtotal:  ${top10_waste:.2f}\n")
                    if len(shown) > 10:
                        context_parts.append(f"    • Keywords 11–{len(shown)} subtotal: ${secondary_waste:.2f}\n")
                    context_parts.append(f"    • TOTAL WASTE ({len(shown)} keywords shown): ${total_waste:.2f}\n")
                    context_parts.append(
                        f"  ⚠️ ARITHMETIC RULE: Do NOT compute a new subtotal for any subset of the keywords below.\n"
                        f"  When recommending keywords to pause, state individual spend amounts only.\n"
                        f"  If you must cite a total savings figure, use ONLY the pre-computed values above.\n\n"
                    )
                    for kw in shown:
                        safe_keyword = sanitize_context_data(kw.get('keyword_text', 'N/A'), 'keyword_text')
                        safe_campaign = sanitize_context_data(kw.get('campaign_name', 'N/A'), 'campaign_name')
                        safe_ag_name = sanitize_context_data(kw.get('ad_group_name', '') or '', 'ad_group_name')
                        context_parts.append(
                            f"  • {safe_keyword} [{kw.get('match_type', 'N/A')}] ({safe_campaign} / {safe_ag_name}) [ENABLED]: "
                            f"spend=${kw.get('cost', 0):.2f}, "
                            f"{kw.get('clicks', 0)} clicks, "
                            f"0 conversions\n"
                        )
                    context_parts.append("\n")

        # ========================================================================
        # ADS PERFORMANCE (ad strength + copy group signals)
        # ========================================================================
        if "ads_performance" in context_data:
            ads = context_data["ads_performance"]
            if ads:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("📋 ADS PERFORMANCE\n")
                context_parts.append(
                    "NOTE: RSA headline/description text is not captured in the data sync — "
                    "copy fields will be empty. Use ad_group_name as the copy intent label "
                    "and ad_strength as a Google quality signal.\n"
                )
                context_parts.append("=" * 80 + "\n\n")

                # Aggregate by ad_strength for the paradox insight
                from collections import defaultdict
                strength_agg = defaultdict(lambda: {'ads': 0, 'clicks': 0, 'cost': 0.0, 'conversions': 0.0, 'impressions': 0})
                group_agg = defaultdict(lambda: {'clicks': 0, 'cost': 0.0, 'conversions': 0.0, 'ad_strength': '', 'campaign': ''})

                for ad in ads:
                    s = ad.get('ad_strength') or 'UNKNOWN'
                    strength_agg[s]['ads'] += 1
                    strength_agg[s]['clicks'] += ad.get('clicks', 0)
                    strength_agg[s]['cost'] += ad.get('cost', 0)
                    strength_agg[s]['conversions'] += ad.get('conversions', 0)
                    strength_agg[s]['impressions'] += ad.get('impressions', 0)

                    g = sanitize_context_data(ad.get('ad_group_name') or 'Unknown', 'ad_group_name')
                    group_agg[g]['clicks'] += ad.get('clicks', 0)
                    group_agg[g]['cost'] += ad.get('cost', 0)
                    group_agg[g]['conversions'] += ad.get('conversions', 0)
                    group_agg[g]['ad_strength'] = s
                    group_agg[g]['campaign'] = sanitize_context_data(ad.get('campaign_name') or '', 'campaign_name')

                context_parts.append("**AD STRENGTH BREAKDOWN** (Google's copy quality rating):\n")
                for s, m in sorted(strength_agg.items(), key=lambda x: x[1]['clicks'], reverse=True):
                    ctr = m['clicks'] / m['impressions'] * 100 if m['impressions'] else 0
                    context_parts.append(
                        f"  • {s}: {m['ads']} ads, {m['clicks']:,} clicks, "
                        f"${m['cost']:,.2f} cost, {m['conversions']:.1f} conv, {ctr:.2f}% CTR\n"
                    )
                context_parts.append(
                    "  ⚠️ IMPORTANT: Higher ad strength does NOT always mean better call quality. "
                    "See the keyword/utm_content call quality data above for actual call engagement by copy intent.\n\n"
                )

                top_groups = sorted(group_agg.items(), key=lambda x: x[1]['cost'], reverse=True)[:15]
                if top_groups:
                    context_parts.append("**TOP AD GROUPS BY SPEND** (ad_group_name = copy intent label):\n")
                    for g, m in top_groups:
                        cpa = m['cost'] / m['conversions'] if m['conversions'] > 0 else None
                        cpa_str = f"${cpa:,.2f} CPA" if cpa else "no conv"
                        context_parts.append(
                            f"  • [{m['ad_strength']}] {g} ({m['campaign']}): "
                            f"{m['clicks']:,} clicks, ${m['cost']:,.2f} cost, {cpa_str}\n"
                        )
                    context_parts.append("\n")

        # Add campaign/ad group details if present
        # Prioritize ad_group_performance for drill-downs; fall back to campaign_performance
        campaign_data = None
        ad_group_data = context_data.get("ad_group_performance")
        campaign_performance_data = context_data.get("campaign_performance")

        if ad_group_data and len(ad_group_data) > 0:
            campaign_data = ad_group_data  # Ad group drill-down
        else:
            campaign_data = campaign_performance_data

        if campaign_data:
            # Check if this is ad group data (has ad_group_id) or campaign data
            if campaign_data and len(campaign_data) > 0 and 'ad_group_id' in campaign_data[0]:
                # ============================================================================
                # AD GROUP LEVEL DATA - Critical for "What Worked/Didn't Work" questions
                # ============================================================================
                context_parts.append("=" * 80 + "\n")
                context_parts.append("**📊 AD GROUP PERFORMANCE BREAKDOWN**\n")
                context_parts.append("=" * 80 + "\n")
                context_parts.append(f"Total Ad Groups: {len(campaign_data)}\n\n")

                # Sort by ROAS descending (best first) for "what worked"
                by_roas = sorted(campaign_data, key=lambda x: x.get('roas', 0), reverse=True)

                # Sort by ROAS ascending (worst first) for "what didn't work"
                worst_by_roas = sorted(campaign_data, key=lambda x: x.get('roas', 0))

                # Top performers
                context_parts.append("**✅ TOP PERFORMING AD GROUPS (by ROAS - Highest Return):**\n")
                for i, ag in enumerate(by_roas[:5], 1):  # Top 5
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    # SECURITY: Sanitize names to prevent indirect prompt injection
                    safe_ag_name = sanitize_context_data(ag.get('ad_group_name', 'N/A'), 'ad_group_name')
                    safe_camp_name = sanitize_context_data(ag.get('campaign_name', 'N/A'), 'campaign_name')
                    context_parts.append(
                        f"{i}. Ad Group: {safe_ag_name} "
                        f"(Campaign: {safe_camp_name})\n"
                        f"   Clicks: {ag.get('clicks', 0)}, Conversions: {ag.get('conversions', 0):.1f}, "
                        f"Cost: ${ag.get('cost', 0):,.2f}, ROAS: {roas_str}, CPA: {cpa_str}\n\n"
                    )

                # Bottom performers
                context_parts.append("**🚨 WORST PERFORMING AD GROUPS (by ROAS - Lowest Return):**\n")
                for i, ag in enumerate(worst_by_roas[:5], 1):  # Bottom 5
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    # SECURITY: Sanitize names to prevent indirect prompt injection
                    safe_ag_name = sanitize_context_data(ag.get('ad_group_name', 'N/A'), 'ad_group_name')
                    safe_camp_name = sanitize_context_data(ag.get('campaign_name', 'N/A'), 'campaign_name')
                    context_parts.append(
                        f"{i}. Ad Group: {safe_ag_name} "
                        f"(Campaign: {safe_camp_name})\n"
                        f"   Clicks: {ag.get('clicks', 0)}, Conversions: {ag.get('conversions', 0):.1f}, "
                        f"Cost: ${ag.get('cost', 0):,.2f}, ROAS: {roas_str}, CPA: {cpa_str}\n\n"
                    )

                # All ad groups for reference
                context_parts.append("**📋 ALL AD GROUPS (for reference, sorted by ROAS):**\n")
                for ag in by_roas:
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    # SECURITY: Sanitize ad group name
                    safe_ag_name = sanitize_context_data(ag.get('ad_group_name', 'N/A'), 'ad_group_name')
                    context_parts.append(
                        f"  • {safe_ag_name}: "
                        f"Clicks={ag.get('clicks', 0)}, Conversions={ag.get('conversions', 0):.1f}, "
                        f"Cost=${ag.get('cost', 0):,.2f}, ROAS={roas_str}, CPA={cpa_str}\n"
                    )
                context_parts.append("\n" + "=" * 80 + "\n\n")
            else:
                # Campaign level data - aggregate by campaign and calculate conversion rates
                from collections import defaultdict
                campaign_aggregates = defaultdict(lambda: {
                    'impressions': 0,
                    'clicks': 0,
                    'conversions': 0,
                    'cost': 0,
                    'conversion_value': 0
                })

                for record in campaign_data:
                    campaign_id = record.get('campaign_id')
                    # SECURITY: Sanitize campaign name when storing
                    campaign_name = sanitize_context_data(record.get('campaign_name', 'Unknown'), 'campaign_name')
                    campaign_aggregates[campaign_id]['name'] = campaign_name
                    campaign_aggregates[campaign_id]['impressions'] += record.get('impressions', 0)
                    campaign_aggregates[campaign_id]['clicks'] += record.get('clicks', 0)
                    campaign_aggregates[campaign_id]['conversions'] += record.get('conversions', 0)
                    campaign_aggregates[campaign_id]['cost'] += record.get('cost', 0)
                    campaign_aggregates[campaign_id]['conversion_value'] += record.get('conversion_value', 0)

                # Calculate derived metrics and sort by conversion rate
                campaigns_list = []
                for campaign_id, metrics in campaign_aggregates.items():
                    clicks = metrics['clicks']
                    conversions = metrics['conversions']
                    cost = metrics['cost']
                    conversion_value = metrics['conversion_value']

                    conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0
                    ctr = (clicks / metrics['impressions'] * 100) if metrics['impressions'] > 0 else 0
                    cpa = (cost / conversions) if conversions > 0 else 0
                    roas = (conversion_value / cost) if cost > 0 else 0

                    campaigns_list.append({
                        'name': metrics['name'],
                        'conversion_rate': conversion_rate,
                        'conversions': conversions,
                        'clicks': clicks,
                        'impressions': metrics['impressions'],
                        'cost': cost,
                        'ctr': ctr,
                        'cpa': cpa,
                        'roas': roas
                    })

                # Sort by conversion rate (descending)
                campaigns_list.sort(key=lambda x: x['conversion_rate'], reverse=True)

                context_parts.append("**CAMPAIGN PERFORMANCE (sorted by CONVERSION RATE - HIGHEST FIRST):**\n")
                context_parts.append(f"- Total Campaigns: {len(campaigns_list)}\n\n")

                for i, camp in enumerate(campaigns_list[:20], 1):  # Show top 20
                    context_parts.append(
                        f"{i}. **{camp['name']}**\n"
                        f"   - Conversion Rate: {camp['conversion_rate']:.2f}%\n"
                        f"   - Conversions: {camp['conversions']:.0f} from {camp['clicks']:,} clicks\n"
                        f"   - CTR: {camp['ctr']:.2f}%\n"
                        f"   - Impressions: {camp['impressions']:,}\n"
                        f"   - Cost: ${camp['cost']:,.2f}\n"
                        f"   - Cost per Conversion: ${camp['cpa']:,.2f}\n"
                        f"   - ROAS: {camp['roas']:.2f}x\n\n"
                    )

                context_parts.append("\n")

                # Also provide daily/weekly trend data for time-series analysis
                if campaign_data and len(campaign_data) > 3:  # Only if we have meaningful temporal data
                    from datetime import datetime, timedelta
                    from collections import defaultdict

                    # Group by campaign and week
                    weekly_data = defaultdict(lambda: defaultdict(lambda: {
                        'impressions': 0,
                        'clicks': 0,
                        'conversions': 0,
                        'cost': 0,
                        'conversion_value': 0,
                        'dates': []
                    }))

                    for record in campaign_data:
                        # SECURITY: Sanitize campaign name for weekly data
                        campaign_name = sanitize_context_data(record.get('campaign_name', 'Unknown'), 'campaign_name')
                        date_str = record.get('date')

                        if date_str:
                            # Parse date and determine week number
                            if isinstance(date_str, str):
                                record_date = datetime.fromisoformat(date_str.replace('Z', '+00:00')).date()
                            else:
                                record_date = date_str

                            # Calculate week number from start date
                            start_date = min(datetime.fromisoformat(r.get('date').replace('Z', '+00:00')).date()
                                           if isinstance(r.get('date'), str) else r.get('date')
                                           for r in campaign_data if r.get('date'))
                            week_num = ((record_date - start_date).days // 7) + 1

                            weekly_data[campaign_name][week_num]['impressions'] += record.get('impressions', 0)
                            weekly_data[campaign_name][week_num]['clicks'] += record.get('clicks', 0)
                            weekly_data[campaign_name][week_num]['conversions'] += record.get('conversions', 0)
                            weekly_data[campaign_name][week_num]['cost'] += record.get('cost', 0)
                            weekly_data[campaign_name][week_num]['conversion_value'] += record.get('conversion_value', 0)
                            weekly_data[campaign_name][week_num]['dates'].append(record_date)

                    # Display week-over-week data
                    context_parts.append("**WEEKLY PERFORMANCE TRENDS (for time-series analysis):**\n\n")

                    for campaign_name in sorted(weekly_data.keys()):
                        weeks = sorted(weekly_data[campaign_name].keys())
                        if len(weeks) > 1:  # Only show if multiple weeks
                            context_parts.append(f"**{campaign_name}:**\n")

                            for week_num in weeks:
                                week_data = weekly_data[campaign_name][week_num]
                                clicks = week_data['clicks']
                                conversions = week_data['conversions']
                                cost = week_data['cost']

                                conv_rate = (conversions / clicks * 100) if clicks > 0 else 0
                                cpa = (cost / conversions) if conversions > 0 else 0

                                date_range = f"{min(week_data['dates'])} to {max(week_data['dates'])}"

                                context_parts.append(
                                    f"  Week {week_num} ({date_range}): "
                                    f"{conversions:.0f} conv, {clicks:,} clicks, "
                                    f"{conv_rate:.2f}% conv rate, "
                                    f"${cost:,.2f} spend, ${cpa:,.2f} CPA\n"
                                )

                            # Calculate week-over-week change
                            if len(weeks) >= 2:
                                first_week = weekly_data[campaign_name][weeks[0]]
                                last_week = weekly_data[campaign_name][weeks[-1]]

                                first_conv_rate = (first_week['conversions'] / first_week['clicks'] * 100) if first_week['clicks'] > 0 else 0
                                last_conv_rate = (last_week['conversions'] / last_week['clicks'] * 100) if last_week['clicks'] > 0 else 0

                                conv_rate_change = last_conv_rate - first_conv_rate
                                trend = "📈 IMPROVING" if conv_rate_change > 0 else "📉 DECLINING" if conv_rate_change < 0 else "→ STABLE"

                                context_parts.append(
                                    f"  **Trend:** {trend} "
                                    f"(Week 1: {first_conv_rate:.2f}% → Week {weeks[-1]}: {last_conv_rate:.2f}%, "
                                    f"Change: {conv_rate_change:+.2f}pp)\n\n"
                                )

                    context_parts.append("\n")

        # Add conversion actions if present
        # IMPORTANT: conversion_actions is ACCOUNT-LEVEL — no campaign_id exists in this table.
        # Always label it clearly so Claude never attributes these totals to a single campaign.
        if "conversion_actions" in context_data and context_data["conversion_actions"]:
            actions = context_data["conversion_actions"]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 CONVERSION ACTION BREAKDOWN\n")
            context_parts.append("⚠️  ACCOUNT-LEVEL TOTALS — These numbers span the ENTIRE Google Ads account\n")
            context_parts.append("    across ALL campaigns. DO NOT attribute them to any individual campaign.\n")
            context_parts.append("=" * 80 + "\n\n")
            for action in actions[:20]:
                safe_name = sanitize_context_data(
                    action.get('conversion_action_name', 'Unknown'), 'conversion_action_name'
                )
                context_parts.append(
                    f"- {safe_name} ({action.get('conversion_action_category', 'N/A')}): "
                    f"{action.get('all_conversions', 0):.1f} conversions, "
                    f"${action.get('all_conversions_value', 0):,.0f} value\n"
                )
            context_parts.append("\n")

        # Add query understanding if present
        if "query_understanding" in context_data:
            qu = context_data["query_understanding"]
            context_parts.append("**QUERY CONTEXT:**\n")
            context_parts.append(f"- Date Range: {qu.get('date_range', 'N/A')}\n")
            context_parts.append(f"- Report Type: {qu.get('report_type', 'N/A')}\n")
            if qu.get('facilities_requested'):
                context_parts.append(f"- Facilities: {', '.join(qu['facilities_requested'])}\n")
            context_parts.append("\n")

        # Add data truncation warnings from budget system
        if "data_truncation_notes" in context_data:
            notes = context_data["data_truncation_notes"]
            if notes:
                context_parts.append("**⚠️ DATA SCOPE NOTES:**\n")
                for note in notes:
                    context_parts.append(f"- {note}\n")
                context_parts.append("\n")

        context_parts.append("=" * 80 + "\n")
        context_parts.append("⚠️ REMINDER: Use ONLY the metrics shown above. Do not generate any other numbers.\n")
        context_parts.append("=" * 80 + "\n")

        return "".join(context_parts)

    async def validate_connection(self) -> dict:
        """
        Validate that the Claude API connection is working.

        Returns:
            dict with keys:
              - status: "healthy" | "degraded" | "unhealthy"
              - error_category: None | "timeout" | "rate_limited" | "auth_error"
                                | "connection_error" | "unknown"
        """
        import httpx

        try:
            await self.client.messages.create(
                model=self.model,
                max_tokens=10,
                messages=[{"role": "user", "content": "Hi"}],
                timeout=httpx.Timeout(5.0),
            )
            logger.info("Claude API connection validated successfully")
            return {"status": "healthy", "error_category": None}

        except anthropic.APITimeoutError as e:
            logger.warning(f"Claude API health check timed out: {e}")
            return {"status": "degraded", "error_category": "timeout"}

        except anthropic.RateLimitError as e:
            logger.warning(f"Claude API rate limited during health check: {e}")
            return {"status": "degraded", "error_category": "rate_limited"}

        except anthropic.AuthenticationError as e:
            logger.error(f"Claude API authentication failed during health check: {e}")
            return {"status": "unhealthy", "error_category": "auth_error"}

        except anthropic.APIConnectionError as e:
            logger.error(f"Claude API connection error during health check: {e}")
            return {"status": "unhealthy", "error_category": "connection_error"}

        except Exception as e:
            logger.error(f"Claude API health check failed with unexpected error: {e}")
            return {"status": "unhealthy", "error_category": "unknown"}
