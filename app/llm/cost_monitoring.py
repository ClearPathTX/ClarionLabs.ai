"""
AI Cost Monitoring Module

Tracks token usage and estimated costs for Claude API calls.
Provides logging and metrics for AI spend visibility.

Pricing (Claude 4.x / 3.x — verify at https://www.anthropic.com/pricing):
- Claude Sonnet 4.x: $3/M input, $15/M output
- Claude Haiku 3.5: $0.80/M input, $4/M output
- Claude Opus 3: $15/M input, $75/M output
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional
from loguru import logger
import threading


# Claude model pricing per 1M tokens
# NOTE: Pricing for newer models (Claude 4.x) may need verification
# Update these values when official pricing is confirmed
MODEL_PRICING = {
    # Claude 4.6 Sonnet (current default)
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},

    # Claude 4.5 Sonnet (legacy — kept for historical token usage records)
    "claude-sonnet-4-5-20250929": {"input": 3.00, "output": 15.00},

    # Claude 4 Sonnet (new naming convention)
    "claude-sonnet-4-20250514": {"input": 3.00, "output": 15.00},

    # Claude 3.5 Sonnet
    "claude-3-5-sonnet-20241022": {"input": 3.00, "output": 15.00},
    "claude-3-5-sonnet-latest": {"input": 3.00, "output": 15.00},

    # Claude 3.5 Haiku
    "claude-3-5-haiku-20241022": {"input": 0.80, "output": 4.00},
    "claude-3-5-haiku-latest": {"input": 0.80, "output": 4.00},

    # Claude 3 Opus (if used)
    "claude-3-opus-20240229": {"input": 15.00, "output": 75.00},
    "claude-3-opus-latest": {"input": 15.00, "output": 75.00},

    # Legacy models
    "claude-3-sonnet-20240229": {"input": 3.00, "output": 15.00},
    "claude-3-haiku-20240307": {"input": 0.25, "output": 1.25},
}


@dataclass
class UsageMetrics:
    """Track cumulative usage metrics for a session."""
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_calls: int = 0
    total_estimated_cost: float = 0.0
    calls_by_model: Dict[str, int] = field(default_factory=dict)
    tokens_by_model: Dict[str, Dict[str, int]] = field(default_factory=dict)
    session_start: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class CostMonitor:
    """
    Singleton class for tracking AI API costs across the application.

    Thread-safe implementation for accurate tracking in async/multi-threaded environments.
    """

    _instance: Optional['CostMonitor'] = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.metrics = UsageMetrics()
        self._lock = threading.Lock()
        self._initialized = True
        logger.info("CostMonitor initialized for AI usage tracking")

    @classmethod
    def reset_instance(cls) -> None:
        """Reset singleton state. Use in tests to inject a fresh instance."""
        with cls._lock:
            cls._instance = None

    def record_usage(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        request_type: str = "insight"
    ) -> float:
        """
        Record token usage from an API call and calculate estimated cost.

        Args:
            model: The model used (e.g., "claude-3-5-sonnet-20241022")
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            request_type: Type of request for categorization

        Returns:
            Estimated cost in USD
        """
        # Get pricing for the model
        if model not in MODEL_PRICING:
            logger.warning(
                f"Unknown model '{model}' in cost_monitoring — defaulting to Sonnet pricing. "
                "Add this model to MODEL_PRICING to track costs accurately."
            )
        pricing = MODEL_PRICING.get(model, {"input": 3.00, "output": 15.00})

        # Calculate cost (pricing is per 1M tokens)
        input_cost = (input_tokens / 1_000_000) * pricing["input"]
        output_cost = (output_tokens / 1_000_000) * pricing["output"]
        total_cost = input_cost + output_cost

        with self._lock:
            # Update cumulative metrics
            self.metrics.total_input_tokens += input_tokens
            self.metrics.total_output_tokens += output_tokens
            self.metrics.total_calls += 1
            self.metrics.total_estimated_cost += total_cost

            # Track by model
            if model not in self.metrics.calls_by_model:
                self.metrics.calls_by_model[model] = 0
                self.metrics.tokens_by_model[model] = {"input": 0, "output": 0}

            self.metrics.calls_by_model[model] += 1
            self.metrics.tokens_by_model[model]["input"] += input_tokens
            self.metrics.tokens_by_model[model]["output"] += output_tokens

        # Log the usage
        logger.info(
            f"AI Usage | model={model} | "
            f"input_tokens={input_tokens:,} | "
            f"output_tokens={output_tokens:,} | "
            f"cost=${total_cost:.4f} | "
            f"type={request_type}"
        )

        return total_cost

    def get_session_summary(self) -> Dict:
        """
        Get a summary of usage for the current session.

        Returns:
            Dictionary containing usage metrics
        """
        with self._lock:
            return {
                "session_start": self.metrics.session_start.isoformat(),
                "total_calls": self.metrics.total_calls,
                "total_input_tokens": self.metrics.total_input_tokens,
                "total_output_tokens": self.metrics.total_output_tokens,
                "total_tokens": self.metrics.total_input_tokens + self.metrics.total_output_tokens,
                "total_estimated_cost_usd": round(self.metrics.total_estimated_cost, 4),
                "calls_by_model": dict(self.metrics.calls_by_model),
                "tokens_by_model": dict(self.metrics.tokens_by_model),
            }

    def log_session_summary(self):
        """Log a summary of the session's AI usage."""
        summary = self.get_session_summary()
        logger.info(
            f"AI Session Summary | "
            f"calls={summary['total_calls']} | "
            f"tokens={summary['total_tokens']:,} | "
            f"estimated_cost=${summary['total_estimated_cost_usd']:.4f}"
        )

    def reset(self):
        """Reset metrics for a new session."""
        with self._lock:
            self.metrics = UsageMetrics()
        logger.info("CostMonitor metrics reset")


# Global instance for easy access
_cost_monitor: Optional[CostMonitor] = None


def get_cost_monitor() -> CostMonitor:
    """Get the global CostMonitor instance."""
    global _cost_monitor
    if _cost_monitor is None:
        _cost_monitor = CostMonitor()
    return _cost_monitor


def track_usage(model: str, input_tokens: int, output_tokens: int, request_type: str = "insight") -> float:
    """
    Convenience function to track usage without getting the monitor instance.

    Args:
        model: The model used
        input_tokens: Number of input tokens
        output_tokens: Number of output tokens
        request_type: Type of request

    Returns:
        Estimated cost in USD
    """
    return get_cost_monitor().record_usage(model, input_tokens, output_tokens, request_type)
