"""
Token Usage Tracking Service

Tracks Anthropic API token usage for cost monitoring and analytics.
Uses async queue pattern for non-blocking batch insertion.
"""

from datetime import datetime, timezone
from typing import Optional, Dict, Any
from loguru import logger

from app.services.token_pricing_service import TokenPricingService


class TokenUsageTracker:
    """
    Service for tracking token usage from Anthropic API calls.

    This uses an async queue pattern (similar to UserActivity tracking)
    to avoid blocking API responses while recording usage data.
    """

    @staticmethod
    def track_usage(
        # Token counts (from Anthropic response.usage)
        input_tokens: int,
        output_tokens: int,

        # API details
        model: str,
        endpoint: str,
        call_type: str,  # 'streaming' or 'non_streaming'

        # Context (optional)
        user_id: Optional[int] = None,
        organization_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
        message_id: Optional[int] = None,
        request_type: Optional[str] = None,
        response_time_ms: Optional[int] = None,
        extra_data: Optional[Dict[str, Any]] = None,

        # Error tracking
        error: bool = False,
        error_message: Optional[str] = None
    ) -> None:
        """
        Track token usage from an Anthropic API call.

        This method queues usage data for async batch insertion,
        so it returns immediately without blocking.

        Args:
            input_tokens: Number of input tokens sent to API
            output_tokens: Number of output tokens received from API
            model: Claude model identifier (e.g., "claude-sonnet-4-5-20250929")
            endpoint: API endpoint path (e.g., "/meta-analyst/insights")
            call_type: 'streaming' or 'non_streaming'
            user_id: User ID who made the request (optional)
            conversation_id: Conversation ID if part of chat (optional)
            message_id: Message ID if saved to conversations (optional)
            request_type: Type of request for analytics (e.g., "meta_insight_smart")
            response_time_ms: Response time in milliseconds
            extra_data: Additional context (campaign_ids, account_ids, etc.)
            error: Whether the API call failed
            error_message: Error message if failed

        Example:
            >>> TokenUsageTracker.track_usage(
            ...     input_tokens=500,
            ...     output_tokens=200,
            ...     model="claude-sonnet-4-5-20250929",
            ...     endpoint="/meta-analyst/insights/smart",
            ...     call_type="non_streaming",
            ...     user_id=123,
            ...     request_type="meta_insight_smart",
            ...     extra_data={"account_ids": ["123"], "days": 30}
            ... )
        """
        try:
            # Calculate costs using TokenPricingService
            input_price, output_price = TokenPricingService.get_model_pricing(model)
            input_cost, output_cost, total_cost = TokenPricingService.calculate_cost_cents(
                input_tokens, output_tokens, model
            )

            # Build usage record
            usage_data = {
                "user_id": user_id,
                "organization_id": organization_id,
                "conversation_id": conversation_id,
                "message_id": message_id,
                "endpoint": endpoint,
                "model": model,
                "call_type": call_type,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
                "input_cost_cents": input_cost,
                "output_cost_cents": output_cost,
                "total_cost_cents": total_cost,
                "input_price_per_mtok_cents": input_price,
                "output_price_per_mtok_cents": output_price,
                "request_type": request_type,
                "response_time_ms": response_time_ms,
                "error": error,
                "error_message": error_message,
                "extra_data": extra_data,
                "created_at": datetime.now(timezone.utc)
            }

            # Import here to avoid circular dependency
            from app.workers.token_tasks import queue_token_usage_for_insert

            # Queue for async batch insertion
            queue_token_usage_for_insert(usage_data)

            # Log for monitoring
            if error:
                logger.error(
                    f"Token usage (ERROR): {input_tokens}in + {output_tokens}out | "
                    f"{TokenPricingService.format_cost(total_cost)} | "
                    f"{request_type or endpoint} | Error: {error_message}"
                )
            else:
                logger.info(
                    f"Token usage: {input_tokens}in + {output_tokens}out = "
                    f"{TokenPricingService.format_cost(total_cost)} | "
                    f"{request_type or endpoint} | "
                    f"user_id={user_id} | {response_time_ms}ms"
                )

        except Exception as e:
            # Don't fail the request if tracking fails
            logger.error(f"Failed to track token usage: {e}")

    @staticmethod
    def track_usage_from_response(
        response: Any,  # anthropic.types.Message
        endpoint: str,
        call_type: str,
        model: str,
        user_id: Optional[int] = None,
        organization_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
        message_id: Optional[int] = None,
        request_type: Optional[str] = None,
        response_time_ms: Optional[int] = None,
        extra_data: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Convenience method to track usage directly from an Anthropic response object.

        Args:
            response: Anthropic Message response with .usage attribute
            endpoint: API endpoint path
            call_type: 'streaming' or 'non_streaming'
            model: Claude model identifier
            (other args same as track_usage)

        Example:
            >>> response = client.messages.create(...)
            >>> TokenUsageTracker.track_usage_from_response(
            ...     response=response,
            ...     endpoint="/llm/insights",
            ...     call_type="non_streaming",
            ...     model="claude-sonnet-4-5-20250929",
            ...     user_id=123
            ... )
        """
        if hasattr(response, 'usage'):
            TokenUsageTracker.track_usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                model=model,
                endpoint=endpoint,
                call_type=call_type,
                user_id=user_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                message_id=message_id,
                request_type=request_type,
                response_time_ms=response_time_ms,
                extra_data=extra_data
            )
        else:
            logger.warning(f"Response object has no usage attribute: {type(response)}")
