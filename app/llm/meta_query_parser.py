"""
Meta-specific query parsing extensions.
Integrates with existing QueryParser to detect Meta-related queries.
"""

from typing import Dict, List, Optional, Set
from dataclasses import dataclass
from enum import Enum


class Platform(Enum):
    """Advertising platform types."""
    GOOGLE = "google"
    META = "meta"
    BOTH = "both"


class MetaAdType(Enum):
    """Meta Ads campaign objectives."""
    LEAD_AD = "lead_ad"
    TRAFFIC = "traffic"
    CONVERSIONS = "conversions"
    ENGAGEMENT = "engagement"
    VIDEO_VIEWS = "video_views"
    BRAND_AWARENESS = "brand_awareness"


class MetaPlacement(Enum):
    """Meta Ads placement options."""
    FACEBOOK_FEED = "facebook_feed"
    INSTAGRAM_FEED = "instagram_feed"
    INSTAGRAM_STORIES = "instagram_stories"
    FACEBOOK_STORIES = "facebook_stories"
    AUDIENCE_NETWORK = "audience_network"
    MESSENGER = "messenger"
    REELS = "reels"


@dataclass
class MetaQueryContext:
    """Extended context for Meta-specific queries."""
    platform: Platform
    ad_types: List[MetaAdType]
    placements: List[MetaPlacement]
    creative_analysis_requested: bool
    demographic_breakdown_requested: bool
    audience_interests: List[str]
    age_ranges: List[str]
    genders: List[str]
    compare_creatives: bool
    video_metrics_requested: bool


# Platform detection keywords
META_KEYWORDS: Set[str] = {
    "meta", "facebook", "fb", "instagram", "ig", "insta",
    "meta ads", "facebook ads", "instagram ads",
    "lead ad", "lead ads", "lead form", "lead gen",
    "reels", "stories", "feed", "placement",
    "audience network", "messenger ads",
    "lookalike", "custom audience", "interest targeting",
    "cpl", "cost per lead", "lead cost"
}

GOOGLE_KEYWORDS: Set[str] = {
    "google", "google ads", "adwords", "search ads",
    "display ads", "pmax", "performance max",
    "keywords", "search terms", "quality score",
    "gclid", "click id"
}

# Meta-specific metrics
META_METRICS: Dict[str, str] = {
    "reach": "unique users who saw the ad",
    "frequency": "average times each user saw the ad",
    "cpl": "cost per lead",
    "cpm": "cost per 1000 impressions",
    "cpc": "cost per click",
    "ctr": "click-through rate",
    "lead_count": "number of leads generated",
    "video_views": "video view count",
    "thruplays": "video views to 97%+",
    "video_p25": "video 25% watched",
    "video_p50": "video 50% watched",
    "video_p75": "video 75% watched",
    "video_p100": "video 100% watched",
    "engagement": "likes + comments + shares",
    "link_clicks": "clicks to destination",
    "landing_page_views": "landing page loads",
    "quality_ranking": "ad quality vs competitors",
    "engagement_rate_ranking": "engagement vs competitors",
    "conversion_rate_ranking": "conversion rate vs competitors"
}

# Demographic patterns
AGE_PATTERNS: Dict[str, List[str]] = {
    "18-24": ["18-24", "young", "gen z", "college"],
    "25-34": ["25-34", "millennials", "young adults"],
    "35-44": ["35-44", "middle age", "gen x"],
    "45-54": ["45-54", "older adults"],
    "55-64": ["55-64", "seniors", "baby boomers"],
    "65+": ["65+", "elderly", "retirees"]
}

GENDER_PATTERNS: Dict[str, List[str]] = {
    "male": ["male", "men", "man", "guys"],
    "female": ["female", "women", "woman", "ladies"],
    "all": ["all genders", "both", "everyone"]
}


class MetaQueryParser:
    """
    Extends QueryParser with Meta Ads specific parsing.
    """

    def __init__(self):
        self.meta_keywords = META_KEYWORDS
        self.google_keywords = GOOGLE_KEYWORDS
        self.meta_metrics = META_METRICS

    def detect_platform(self, query: str) -> Platform:
        """
        Detect which advertising platform(s) the query refers to.

        Args:
            query: User's natural language query

        Returns:
            Platform enum indicating Google, Meta, or Both
        """
        query_lower = query.lower()

        has_meta = any(kw in query_lower for kw in self.meta_keywords)
        has_google = any(kw in query_lower for kw in self.google_keywords)

        # Check for comparison keywords
        comparison_keywords = ["compare", "vs", "versus", "comparison", "both platforms"]
        is_comparison = any(kw in query_lower for kw in comparison_keywords)

        if is_comparison or (has_meta and has_google):
            return Platform.BOTH
        elif has_meta:
            return Platform.META
        elif has_google:
            return Platform.GOOGLE
        else:
            # Default to META for this endpoint (users explicitly chose Meta endpoint)
            return Platform.META

    def extract_meta_context(self, query: str) -> MetaQueryContext:
        """
        Extract Meta-specific context from query.

        Args:
            query: User's natural language query

        Returns:
            MetaQueryContext with all extracted information
        """
        query_lower = query.lower()

        return MetaQueryContext(
            platform=self.detect_platform(query),
            ad_types=self._extract_ad_types(query_lower),
            placements=self._extract_placements(query_lower),
            creative_analysis_requested=self._wants_creative_analysis(query_lower),
            demographic_breakdown_requested=self._wants_demographics(query_lower),
            audience_interests=self._extract_interests(query_lower),
            age_ranges=self._extract_age_ranges(query_lower),
            genders=self._extract_genders(query_lower),
            compare_creatives=self._wants_creative_comparison(query_lower),
            video_metrics_requested=self._wants_video_metrics(query_lower)
        )

    def _extract_ad_types(self, query: str) -> List[MetaAdType]:
        """Extract ad objective types from query."""
        ad_types = []

        if any(kw in query for kw in ["lead", "leads", "lead gen", "lead form"]):
            ad_types.append(MetaAdType.LEAD_AD)
        if any(kw in query for kw in ["traffic", "website traffic", "link clicks"]):
            ad_types.append(MetaAdType.TRAFFIC)
        if any(kw in query for kw in ["conversion", "conversions", "purchase"]):
            ad_types.append(MetaAdType.CONVERSIONS)
        if any(kw in query for kw in ["engagement", "likes", "comments", "shares"]):
            ad_types.append(MetaAdType.ENGAGEMENT)
        if any(kw in query for kw in ["video", "video views", "watch"]):
            ad_types.append(MetaAdType.VIDEO_VIEWS)
        if any(kw in query for kw in ["awareness", "brand", "reach"]):
            ad_types.append(MetaAdType.BRAND_AWARENESS)

        return ad_types

    def _extract_placements(self, query: str) -> List[MetaPlacement]:
        """Extract ad placement preferences from query."""
        placements = []

        if "facebook feed" in query or "fb feed" in query:
            placements.append(MetaPlacement.FACEBOOK_FEED)
        if "instagram feed" in query or "ig feed" in query:
            placements.append(MetaPlacement.INSTAGRAM_FEED)
        if "stories" in query:
            if "instagram" in query or "ig" in query:
                placements.append(MetaPlacement.INSTAGRAM_STORIES)
            elif "facebook" in query or "fb" in query:
                placements.append(MetaPlacement.FACEBOOK_STORIES)
            else:
                placements.extend([MetaPlacement.INSTAGRAM_STORIES, MetaPlacement.FACEBOOK_STORIES])
        if "reels" in query:
            placements.append(MetaPlacement.REELS)
        if "messenger" in query:
            placements.append(MetaPlacement.MESSENGER)
        if "audience network" in query:
            placements.append(MetaPlacement.AUDIENCE_NETWORK)

        return placements

    def _wants_creative_analysis(self, query: str) -> bool:
        """Check if user wants creative/ad content analysis."""
        creative_keywords = [
            "creative", "creatives", "ad copy", "ad image", "ad video",
            "headline", "headlines", "image", "images", "video", "videos",
            "what does the ad look like", "show me the ad", "ad content",
            "best performing ad", "top ad", "worst ad", "analyze the ad"
        ]
        return any(kw in query for kw in creative_keywords)

    def _wants_demographics(self, query: str) -> bool:
        """Check if user wants demographic breakdown."""
        demo_keywords = [
            "demographic", "demographics", "age", "gender", "age group",
            "who is", "audience", "by age", "by gender", "male", "female",
            "men", "women", "young", "old", "breakdown by"
        ]
        return any(kw in query for kw in demo_keywords)

    def _extract_interests(self, query: str) -> List[str]:
        """Extract audience interest mentions."""
        # Placeholder - would use NLP extraction for more complex queries
        interests = []
        interest_patterns = [
            "interested in", "interest:", "targeting", "audience:"
        ]
        # Simple extraction - could be enhanced with NER
        return interests

    def _extract_age_ranges(self, query: str) -> List[str]:
        """Extract age range specifications."""
        age_ranges = []
        for age_key, patterns in AGE_PATTERNS.items():
            if any(p in query for p in patterns):
                age_ranges.append(age_key)
        return age_ranges

    def _extract_genders(self, query: str) -> List[str]:
        """Extract gender specifications."""
        genders = []
        for gender_key, patterns in GENDER_PATTERNS.items():
            if any(p in query for p in patterns):
                genders.append(gender_key)
        return genders

    def _wants_creative_comparison(self, query: str) -> bool:
        """Check if user wants to compare different creatives."""
        comparison_keywords = [
            "compare creative", "compare ads", "which ad", "best ad",
            "a/b test", "ab test", "split test", "creative comparison",
            "top performing creative", "creative performance"
        ]
        return any(kw in query for kw in comparison_keywords)

    def _wants_video_metrics(self, query: str) -> bool:
        """Check if user wants video-specific metrics."""
        video_keywords = [
            "video", "watch time", "view rate", "video views",
            "thruplay", "video completion", "video engagement",
            "25%", "50%", "75%", "100%", "watched"
        ]
        return any(kw in query for kw in video_keywords)
