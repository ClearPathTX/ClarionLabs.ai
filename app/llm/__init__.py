"""
LLM Integration Module

This module provides integration with Anthropic's Claude API for:
- Marketing insights generation
- Campaign performance analysis
- Natural language query processing
- AI-powered recommendations
"""

from app.llm.llm_service import ClaudeService
from app.llm.insights_generator import InsightsGenerator

__all__ = ["ClaudeService", "InsightsGenerator"]
