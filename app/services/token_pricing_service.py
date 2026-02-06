"""
Token Pricing Service for Anthropic API Usage Tracking

Calculates costs based on token usage and model pricing.
All costs are stored in cents to avoid floating-point errors.
"""

from typing import Tuple
from app.core.config import settings


class TokenPricingService:
    """Calculate costs for token usage based on model pricing."""

    @staticmethod
    def get_model_pricing(model: str) -> Tuple[int, int]:
        """
        Get pricing in cents per million tokens for a model.

        Args:
            model: Model identifier (e.g., "claude-sonnet-4-5-20250929")

        Returns:
            Tuple of (input_price_per_mtok_cents, output_price_per_mtok_cents)

        Example:
            >>> TokenPricingService.get_model_pricing("claude-sonnet-4-5-20250929")
            (300000, 1500000)  # $3.00 input, $15.00 output per 1M tokens
        """
        pricing = settings.ANTHROPIC_PRICING.get(
            model,
            settings.ANTHROPIC_PRICING["default"]
        )
        return (
            pricing["input_per_mtok_cents"],
            pricing["output_per_mtok_cents"]
        )

    @staticmethod
    def calculate_cost_cents(
        input_tokens: int,
        output_tokens: int,
        model: str
    ) -> Tuple[int, int, int]:
        """
        Calculate cost in cents based on token usage.

        Args:
            input_tokens: Number of input tokens used
            output_tokens: Number of output tokens generated
            model: Model identifier

        Returns:
            Tuple of (input_cost_cents, output_cost_cents, total_cost_cents)

        Example:
            >>> TokenPricingService.calculate_cost_cents(500, 200, "claude-sonnet-4-5-20250929")
            (150, 300, 450)  # $0.015 input + $0.030 output = $0.045 total

        Formula:
            input_cost = (input_tokens * input_price_cents) // 1,000,000
            output_cost = (output_tokens * output_price_cents) // 1,000,000
        """
        input_price, output_price = TokenPricingService.get_model_pricing(model)

        # Calculate costs: tokens * price_cents / 1,000,000
        # Using integer division to avoid floating-point errors
        input_cost = (input_tokens * input_price) // 1_000_000
        output_cost = (output_tokens * output_price) // 1_000_000

        return input_cost, output_cost, input_cost + output_cost

    @staticmethod
    def format_cost(cost_cents: int) -> str:
        """
        Format cost in cents as a USD string.

        Args:
            cost_cents: Cost in cents

        Returns:
            Formatted string like "$1.23"

        Example:
            >>> TokenPricingService.format_cost(450)
            "$0.45"
        """
        return f"${cost_cents / 100:,.2f}"

    @staticmethod
    def calculate_cost_from_usage_dict(usage: dict, model: str) -> dict:
        """
        Calculate costs from a usage dictionary (convenient for API responses).

        Args:
            usage: Dictionary with 'input_tokens' and 'output_tokens' keys
            model: Model identifier

        Returns:
            Dictionary with costs added:
            {
                'input_tokens': int,
                'output_tokens': int,
                'total_tokens': int,
                'input_cost_cents': int,
                'output_cost_cents': int,
                'total_cost_cents': int,
                'formatted_cost': str  # "$X.XX"
            }
        """
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)

        input_cost, output_cost, total_cost = TokenPricingService.calculate_cost_cents(
            input_tokens, output_tokens, model
        )

        return {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_cost_cents": input_cost,
            "output_cost_cents": output_cost,
            "total_cost_cents": total_cost,
            "formatted_cost": TokenPricingService.format_cost(total_cost)
        }
