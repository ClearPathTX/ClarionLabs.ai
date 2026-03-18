"""
Insights Generator

Combines Claude AI with marketing data to generate actionable insights.

Architecture: Domain-specific insight methods are implemented as mixins:
- GoogleInsightsMixin: Google Ads campaign, keyword, search term insights
- MetaInsightsMixin: Meta Ads insights, smart parsing, anomaly surfacing
- CrossPlatformInsightsMixin: Cross-platform comparison insights
- ContextBuilderMixin: Aggregate metrics and overview statistics helpers

This facade class inherits from all mixins and provides the initialization
layer that sets up all required services (ClaudeService, data fetchers,
parsers, etc.) on self.
"""

from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.llm.llm_service import ClaudeService
from app.llm.facility_matcher import FacilityMatcher
from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.meta_query_parser import MetaQueryParser
from app.llm.meta_data_fetcher import MetaDataFetcher
from app.llm.smart_query_parser import SmartQueryParser
from app.llm.conversation_context import ConversationContextExtractor
from app.llm.ga4_fetcher import GA4DataFetcher
from app.llm.rep_data_fetcher import RepDataFetcher
from app.llm.budget_optimizer import CrossPlatformBudgetOptimizer
from app.llm.facility_registry import FacilityRegistry

from app.llm.google_insights import GoogleInsightsMixin
from app.llm.meta_insights import MetaInsightsMixin
from app.llm.cross_platform_insights import CrossPlatformInsightsMixin
from app.llm.context_builder import ContextBuilderMixin


class InsightsGenerator(
    GoogleInsightsMixin,
    MetaInsightsMixin,
    CrossPlatformInsightsMixin,
    ContextBuilderMixin,
):
    """
    Generates marketing insights by combining Claude AI with campaign data.

    This class orchestrates the flow:
    1. Fetch relevant data from database
    2. Format data for Claude
    3. Generate insights using Claude
    4. Return formatted response

    Domain-specific insight methods are provided by mixin classes:
    - GoogleInsightsMixin: campaign, keyword, smart, search term, general insights
    - MetaInsightsMixin: Meta Ads insights with smart parsing and anomaly surfacing
    - CrossPlatformInsightsMixin: cross-platform comparison insights
    - ContextBuilderMixin: aggregate metrics and overview statistics helpers
    """

    def __init__(self, db: Session, organization_id: Optional[str] = None):
        """
        Initialize the insights generator.

        Args:
            db: SQLAlchemy database session
            organization_id: SaaS org UUID for per-org registry scoping.
                             Pass None for the global/internal registry.
        """
        self.db = db
        self.organization_id = organization_id
        self.claude_service = ClaudeService()
        self.facility_matcher = FacilityMatcher(db, organization_id=organization_id)
        self.data_fetcher = EnhancedDataFetcher(db, organization_id=organization_id)
        # Meta Ads integration
        self.meta_query_parser = MetaQueryParser()
        self.meta_data_fetcher = MetaDataFetcher(db, organization_id=organization_id)
        # Smart parsing with Claude (for 95%+ accuracy) - cached per platform
        self.smart_parser = SmartQueryParser(platform="meta")  # Default for Meta
        self.google_smart_parser = SmartQueryParser(platform="google")  # For Google Ads
        self.context_extractor = ConversationContextExtractor()
        # GA4 website analytics
        self.ga4_fetcher = GA4DataFetcher(db, organization_id=organization_id)
        # Rep/dialer performance analytics
        self.rep_data_fetcher = RepDataFetcher(db, organization_id=organization_id)
        # Cross-platform budget optimizer
        self.budget_optimizer = CrossPlatformBudgetOptimizer()
        # Facility registry for facility name extraction from text (org-scoped)
        self._registry = FacilityRegistry.get_instance(db, organization_id=organization_id)
        logger.info(f"InsightsGenerator initialized (org={organization_id or 'global'})")
