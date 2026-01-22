"""
Meta-specific query parsing extensions.
Integrates with existing QueryParser to detect Meta-related queries.
Enhanced with better NLP patterns for facility names, metrics, and query intent.
"""

import re
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass
from enum import Enum
from difflib import SequenceMatcher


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

# Query intent classification patterns
QUERY_INTENT_PATTERNS: Dict[str, List[str]] = {
    "performance_analysis": [
        "how is", "how are", "how's", "performance", "doing", "performing",
        "stats", "statistics", "metrics", "results", "report"
    ],
    "comparison": [
        "compare", "vs", "versus", "better", "worse", "difference",
        "which one", "which is", "between"
    ],
    "troubleshooting": [
        "why is", "why are", "problem", "issue", "wrong", "not working",
        "dropping", "declining", "decreased", "low", "high cost", "expensive"
    ],
    "recommendation": [
        "recommend", "suggest", "should i", "what should", "advice",
        "improve", "optimize", "help me"
    ],
    "cost_analysis": [
        "cost", "spend", "spending", "budget", "cpl", "cpa", "cpc", "cpm",
        "expensive", "cheap", "affordable"
    ],
    "lead_analysis": [
        "lead", "leads", "conversions", "form submissions", "lead gen",
        "lead form", "submissions"
    ],
    "creative_analysis": [
        "ad", "ads", "creative", "creatives", "copy", "image", "video",
        "headline", "design", "content"
    ],
    "audience_analysis": [
        "audience", "targeting", "demographics", "who is", "age", "gender",
        "interest", "behavior", "lookalike"
    ]
}

# Metric synonyms for better matching
METRIC_SYNONYMS: Dict[str, List[str]] = {
    "cpl": ["cost per lead", "lead cost", "price per lead", "lead price"],
    "cpc": ["cost per click", "click cost", "price per click"],
    "cpm": ["cost per thousand", "cost per mille", "impression cost"],
    "ctr": ["click through rate", "click-through rate", "click rate", "clickthrough"],
    "reach": ["unique users", "people reached", "audience size"],
    "frequency": ["average views", "times shown", "ad frequency"],
    "leads": ["conversions", "form submissions", "lead count", "form fills"],
    "spend": ["cost", "spending", "budget used", "money spent", "ad spend"],
    "impressions": ["views", "times shown", "ad views", "displays"],
    "clicks": ["link clicks", "ad clicks", "click count"]
}

# Common facility name variations (for fuzzy matching)
FACILITY_NAME_VARIATIONS: Dict[str, List[str]] = {
    "forward_recovery": [
        "forward recovery", "forwardrecovery", "forward-recovery",
        "forward reovery", "fwd recovery", "fr"
    ],
    "flagler": [
        "flagler", "flaggler", "flager", "flaglar", "fhw",
        "flagler health", "flagler wellness"
    ],
    "golden_road": [
        "golden road", "goldenroad", "golden-road", "gr recovery",
        "golden road recovery"
    ],
    "maple_moon": [
        "maple moon", "maplemoon", "maple-moon", "mm recovery"
    ],
    "spark_to_recovery": [
        "spark to recovery", "sparktorecovery", "spark recovery",
        "s2r", "spark"
    ],
    "stone_river": [
        "stone river", "stoneriver", "stone-river", "sr recovery"
    ],
    "crossroads": [
        "crossroads", "cross roads", "cross-roads", "crossroad"
    ],
    "new_beginnings": [
        "new beginnings", "newbeginnings", "new-beginnings", "nb recovery"
    ],
    "quest": [
        "quest", "quest behavioral", "quest health"
    ],
    "la_wellness": [
        "la wellness", "lawellness", "la wellness haven", "wellness haven la"
    ],
    "cliffside": [
        "cliffside", "cliff side", "cliff-side", "cliffside ad"
    ],
    "better_health": [
        "better health", "betterhealth", "better-health", "bhc"
    ]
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

    def extract_facility_names(self, query: str) -> List[Dict[str, any]]:
        """
        Extract facility names from query using fuzzy matching.

        Returns:
            List of dicts with 'canonical_name', 'matched_term', 'confidence'
        """
        query_lower = query.lower()
        facilities = []

        for canonical, variations in FACILITY_NAME_VARIATIONS.items():
            for variation in variations:
                # Check for word boundary match
                pattern = r'\b' + re.escape(variation) + r'\b'
                if re.search(pattern, query_lower):
                    facilities.append({
                        "canonical_name": canonical,
                        "matched_term": variation,
                        "confidence": 1.0
                    })
                    break
            else:
                # Try fuzzy matching for potential typos
                words = query_lower.split()
                for word in words:
                    if len(word) >= 4:  # Only check words 4+ chars
                        for variation in variations:
                            ratio = SequenceMatcher(None, word, variation).ratio()
                            if ratio >= 0.8:  # 80% similarity threshold
                                facilities.append({
                                    "canonical_name": canonical,
                                    "matched_term": word,
                                    "confidence": ratio
                                })
                                break

        # Deduplicate by canonical name, keeping highest confidence
        seen = {}
        for f in facilities:
            name = f["canonical_name"]
            if name not in seen or f["confidence"] > seen[name]["confidence"]:
                seen[name] = f

        return list(seen.values())

    def detect_query_intent(self, query: str) -> List[str]:
        """
        Detect the intent(s) of the query.

        Returns:
            List of intent types (e.g., ['performance_analysis', 'cost_analysis'])
        """
        query_lower = query.lower()
        intents = []

        for intent, patterns in QUERY_INTENT_PATTERNS.items():
            for pattern in patterns:
                # Use word boundary for multi-word patterns
                if ' ' in pattern:
                    if pattern in query_lower:
                        intents.append(intent)
                        break
                else:
                    # Single word - use regex for word boundary
                    if re.search(r'\b' + re.escape(pattern) + r'\b', query_lower):
                        intents.append(intent)
                        break

        # Default to performance_analysis if no intent detected
        if not intents:
            intents = ["performance_analysis"]

        return intents

    def extract_metrics_with_synonyms(self, query: str) -> List[str]:
        """
        Extract metrics from query, including synonyms.

        Returns:
            List of canonical metric names
        """
        query_lower = query.lower()
        metrics = []

        for canonical, synonyms in METRIC_SYNONYMS.items():
            # Check canonical name
            if re.search(r'\b' + re.escape(canonical) + r'\b', query_lower):
                metrics.append(canonical)
                continue

            # Check synonyms
            for synonym in synonyms:
                if synonym in query_lower:
                    metrics.append(canonical)
                    break

        return list(set(metrics))  # Remove duplicates

    def extract_time_comparison(self, query: str) -> Optional[Dict]:
        """
        Detect if query is asking for time-based comparison.

        Examples:
        - "compare this week vs last week"
        - "month over month performance"
        - "how did we do compared to last month"

        Returns:
            Dict with comparison_type and periods, or None
        """
        query_lower = query.lower()

        # Week over week
        if re.search(r'week\s+(over|vs|versus|compared to)\s+week', query_lower):
            return {"comparison_type": "wow", "periods": ["this_week", "last_week"]}

        # Month over month
        if re.search(r'month\s+(over|vs|versus|compared to)\s+month', query_lower):
            return {"comparison_type": "mom", "periods": ["this_month", "last_month"]}

        # This vs last patterns
        this_last = re.search(
            r'(this|current)\s+(week|month)\s+(vs|versus|compared to|against)\s+(last|previous)\s+(week|month)',
            query_lower
        )
        if this_last:
            period = this_last.group(2)
            return {
                "comparison_type": f"this_vs_last_{period}",
                "periods": [f"this_{period}", f"last_{period}"]
            }

        return None

    def get_full_context(self, query: str) -> Dict:
        """
        Extract comprehensive context from the query for AI analysis.

        Returns:
            Dict with all extracted information
        """
        query_lower = query.lower()

        meta_context = self.extract_meta_context(query)

        return {
            "platform": meta_context.platform.value,
            "intents": self.detect_query_intent(query),
            "facilities": self.extract_facility_names(query),
            "metrics": self.extract_metrics_with_synonyms(query),
            "ad_types": [at.value for at in meta_context.ad_types],
            "placements": [p.value for p in meta_context.placements],
            "wants_creative_analysis": meta_context.creative_analysis_requested,
            "wants_demographics": meta_context.demographic_breakdown_requested,
            "age_ranges": meta_context.age_ranges,
            "genders": meta_context.genders,
            "time_comparison": self.extract_time_comparison(query),
            "wants_video_metrics": meta_context.video_metrics_requested,
            "compare_creatives": meta_context.compare_creatives,
            "raw_query": query
        }
