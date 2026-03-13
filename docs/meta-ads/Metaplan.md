# Meta Ads AI Analyst Integration Plan

> **Version:** 1.0
> **Created:** 2026-01-16
> **Status:** Planning
> **Scope:** Connect Claude AI Analyst to Meta Ads data (PostgreSQL + S3) with self-improving ML models

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Current Architecture Analysis](#2-current-architecture-analysis)
3. [Meta Data Integration Architecture](#3-meta-data-integration-architecture)
4. [Query Parser Extensions](#4-query-parser-extensions)
5. [Data Fetcher Implementation](#5-data-fetcher-implementation)
6. [S3 Media Integration](#6-s3-media-integration)
7. [Claude Prompt Engineering](#7-claude-prompt-engineering)
8. [ML Models for Continuous Improvement](#8-ml-models-for-continuous-improvement)
9. [API Endpoints](#9-api-endpoints)
10. [Database Schema Extensions](#10-database-schema-extensions)
11. [Implementation Phases](#11-implementation-phases)
12. [Testing Strategy](#12-testing-strategy)
13. [Monitoring & Observability](#13-monitoring--observability)

---

## 1. Executive Summary

### Objective

Extend the existing Claude-powered AI Analyst to analyze Meta (Facebook/Instagram) advertising data alongside Google Ads, enabling natural language queries like:

- "Compare Meta vs Google Ads performance for Forward Recovery last month"
- "Which Meta ad creative had the highest CTR?"
- "Show me demographic breakdown for our best performing Meta campaigns"
- "What's the CPL trend for Facebook lead ads?"

### Key Deliverables

| Deliverable | Description |
|-------------|-------------|
| **Meta Query Parser** | NLP extraction for Meta-specific entities, metrics, and filters |
| **Meta Data Fetcher** | Multi-table aggregation across 8 Meta tables |
| **S3 Media Analysis** | Claude Vision integration for ad creative analysis |
| **Cross-Platform Insights** | Unified Google + Meta performance comparison |
| **Self-Improving ML** | Audience optimization, creative scoring, CPL prediction models |
| **Feedback Loop** | User feedback collection driving model retraining |

---

## 2. Current Architecture Analysis

### Existing AI Analyst Flow (Google Ads)

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         USER QUERY                                        │
│              "What worked for Forward Recovery last week?"                │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                      QUERY PARSER                                         │
│  • Extract facilities: ["Forward Recovery"]                               │
│  • Extract date range: last_7_days                                        │
│  • Extract metrics: [performance, conversions]                            │
│  • Extract entities: {states, zips, keywords}                             │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                    FACILITY MATCHER                                       │
│  • "Forward Recovery" → campaign_ids: [4505060346]                        │
│  • Confidence score: 0.95                                                 │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                 ENHANCED DATA FETCHER                                     │
│  ┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐             │
│  │ ad_group_performance │ │keyword_performance│ │search_term_perf │             │
│  └────────┬────────┘ └────────┬────────┘ └────────┬────────┘             │
│           └──────────────────┼──────────────────┘                        │
│                              ▼                                            │
│  ┌─────────────────┐ ┌─────────────────┐                                 │
│  │  call_level_data │ │ crm_enhancement │                                 │
│  └────────┬────────┘ └────────┬────────┘                                 │
│           └──────────┴────────┘                                          │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                    CLAUDE AI (Anthropic)                                  │
│  • System prompt with marketing expertise                                 │
│  • Formatted data context                                                 │
│  • Conversation history                                                   │
│  • Generates actionable insights                                          │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                     INSIGHT RESPONSE                                      │
│  • Markdown formatted analysis                                            │
│  • Specific recommendations with exact metrics                            │
│  • Action items with keyword/campaign names                               │
└──────────────────────────────────────────────────────────────────────────┘
```

### Components to Extend

| Component | File | Extension Needed |
|-----------|------|------------------|
| Query Parser | `app/llm/query_parser.py` | Add Meta keywords, platforms, ad types |
| Data Fetcher | `app/llm/data_fetcher.py` | Add Meta table queries |
| Facility Matcher | `app/llm/facility_matcher.py` | Map facilities to Meta account IDs |
| Prompts | `app/llm/prompts.py` | Add Meta-specific analysis rules |
| Insights Generator | `app/llm/insights_generator.py` | Orchestrate Meta data flow |
| LLM Service | `app/llm/llm_service.py` | Add image analysis for creatives |

---

## 3. Meta Data Integration Architecture

### Target Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         USER QUERY                                        │
│     "Compare Meta vs Google for Forward Recovery, show top creatives"    │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                   ENHANCED QUERY PARSER                                   │
│  • Platform detection: ["meta", "google"]                                 │
│  • Extract facilities: ["Forward Recovery"]                               │
│  • Extract metrics: [performance, creatives]                              │
│  • Extract Meta-specific: {ad_type, objective, placement}                 │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                 UNIFIED FACILITY MATCHER                                  │
│  • "Forward Recovery" → Google: [4505060346]                              │
│  • "Forward Recovery" → Meta: [1364220978822205]                          │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│               MULTI-PLATFORM DATA FETCHER                                 │
│                                                                           │
│  ┌─────────────── GOOGLE ADS ───────────────┐                            │
│  │ ad_group_performance │ keyword_perf │ calls   │                            │
│  └──────────────────────────────────────────┘                            │
│                        +                                                  │
│  ┌─────────────── META ADS ─────────────────┐                            │
│  │ campaigns │ ad_sets │ ads │ insights     │                            │
│  │ creatives │ images │ videos │ demographics│                            │
│  └──────────────────────────────────────────┘                            │
│                        +                                                  │
│  ┌─────────────── AWS S3 ───────────────────┐                            │
│  │ Image URLs │ Video URLs │ Thumbnails     │                            │
│  └──────────────────────────────────────────┘                            │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                    CLAUDE AI + VISION                                     │
│  • Cross-platform comparison prompts                                      │
│  • Creative image analysis (Claude Vision)                                │
│  • Unified KPI calculations                                               │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│              UNIFIED INSIGHT RESPONSE                                     │
│  • Platform comparison tables                                             │
│  • Creative performance with thumbnails                                   │
│  • Cross-channel attribution insights                                     │
└──────────────────────────────────────────────────────────────────────────┘
```

### Data Source Mapping

| Meta Table | Purpose | Key Fields for AI |
|------------|---------|-------------------|
| `meta_ads_accounts` | Account context | account_id, name, currency |
| `meta_ads_campaigns` | Campaign structure | objective, budget, status, special_ad_categories |
| `meta_ads_ad_sets` | Targeting info | targeting (JSONB), optimization_goal, bid_strategy |
| `meta_ads_ads` | Ad entities | name, status, creative_id |
| `meta_ads_creatives` | Ad content | headline, body, call_to_action, image_hash, video_id |
| `meta_ads_insights_daily` | Performance metrics | spend, impressions, clicks, reach, frequency, actions (JSONB) |
| `meta_ads_insights_demographics` | Audience breakdown | age, gender, spend, impressions, clicks, actions |
| `meta_ads_images` | Image metadata | image_hash, s3_path, width, height |
| `meta_ads_videos` | Video metadata | video_id, s3_path, thumbnail_s3_path, duration |

---

## 4. Query Parser Extensions

### New File: `app/llm/meta_query_parser.py`

```python
"""
Meta-specific query parsing extensions.
Integrates with existing QueryParser to detect Meta-related queries.
"""

from typing import Dict, List, Optional, Set
from dataclasses import dataclass
from enum import Enum

class Platform(Enum):
    GOOGLE = "google"
    META = "meta"
    BOTH = "both"

class MetaAdType(Enum):
    LEAD_AD = "lead_ad"
    TRAFFIC = "traffic"
    CONVERSIONS = "conversions"
    ENGAGEMENT = "engagement"
    VIDEO_VIEWS = "video_views"
    BRAND_AWARENESS = "brand_awareness"

class MetaPlacement(Enum):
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
META_KEYWORDS = {
    "meta", "facebook", "fb", "instagram", "ig", "insta",
    "meta ads", "facebook ads", "instagram ads",
    "lead ad", "lead ads", "lead form", "lead gen",
    "reels", "stories", "feed", "placement",
    "audience network", "messenger ads",
    "lookalike", "custom audience", "interest targeting",
    "cpl", "cost per lead", "lead cost"
}

GOOGLE_KEYWORDS = {
    "google", "google ads", "adwords", "search ads",
    "display ads", "pmax", "performance max",
    "keywords", "search terms", "quality score",
    "gclid", "click id"
}

# Meta-specific metrics
META_METRICS = {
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
AGE_PATTERNS = {
    "18-24": ["18-24", "young", "gen z", "college"],
    "25-34": ["25-34", "millennials", "young adults"],
    "35-44": ["35-44", "middle age", "gen x"],
    "45-54": ["45-54", "older adults"],
    "55-64": ["55-64", "seniors", "baby boomers"],
    "65+": ["65+", "elderly", "retirees"]
}

GENDER_PATTERNS = {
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
        """Detect which advertising platform(s) the query refers to."""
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
            # Default to BOTH for general queries
            return Platform.BOTH

    def extract_meta_context(self, query: str) -> MetaQueryContext:
        """Extract Meta-specific context from query."""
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
        # This would be enhanced with actual interest category matching
        interests = []
        interest_patterns = [
            "interested in", "interest:", "targeting", "audience:"
        ]
        # Placeholder - would use NLP extraction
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
```

### Integration with Existing QueryParser

Modify `app/llm/query_parser.py`:

```python
# Add to existing QueryParser class

from app.llm.meta_query_parser import MetaQueryParser, MetaQueryContext, Platform

class QueryParser:
    def __init__(self):
        # ... existing init ...
        self.meta_parser = MetaQueryParser()

    def parse(self, query: str) -> Dict:
        """Enhanced parse method with Meta support."""
        # Existing parsing logic
        result = self._parse_existing(query)

        # Add Meta context
        meta_context = self.meta_parser.extract_meta_context(query)
        result["platform"] = meta_context.platform.value
        result["meta_context"] = meta_context

        return result
```

---

## 5. Data Fetcher Implementation

### New File: `app/llm/meta_data_fetcher.py`

```python
"""
Meta Ads data fetcher for AI Analyst.
Mirrors the pattern of EnhancedDataFetcher for Google Ads.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.meta_models import (
    MetaAdsAccount, MetaAdsCampaign, MetaAdsAdSet,
    MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics, MetaAdsImage, MetaAdsVideo
)


class MetaDataFetcher:
    """
    Fetches and aggregates Meta Ads data for AI analysis.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def fetch_comprehensive_data(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        include_demographics: bool = True,
        include_creatives: bool = True,
        include_media: bool = False
    ) -> Dict[str, Any]:
        """
        Fetch comprehensive Meta Ads data for AI analysis.

        Returns structured data for Claude to analyze.
        """
        # Default to last 30 days if no date range
        if not end_date:
            end_date = datetime.now()
        if not start_date:
            start_date = end_date - timedelta(days=30)

        # Parallel fetch for performance
        results = await asyncio.gather(
            self._fetch_account_summary(account_ids),
            self._fetch_campaign_performance(account_ids, campaign_ids, start_date, end_date),
            self._fetch_adset_performance(account_ids, campaign_ids, start_date, end_date),
            self._fetch_ad_performance(account_ids, campaign_ids, start_date, end_date),
            self._fetch_daily_trends(account_ids, campaign_ids, start_date, end_date),
            self._fetch_demographics(account_ids, campaign_ids, start_date, end_date) if include_demographics else None,
            self._fetch_creative_performance(account_ids, campaign_ids, start_date, end_date) if include_creatives else None,
            return_exceptions=True
        )

        return {
            "accounts": results[0] if not isinstance(results[0], Exception) else [],
            "campaigns": results[1] if not isinstance(results[1], Exception) else [],
            "ad_sets": results[2] if not isinstance(results[2], Exception) else [],
            "ads": results[3] if not isinstance(results[3], Exception) else [],
            "daily_trends": results[4] if not isinstance(results[4], Exception) else [],
            "demographics": results[5] if results[5] and not isinstance(results[5], Exception) else [],
            "creatives": results[6] if results[6] and not isinstance(results[6], Exception) else [],
            "date_range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
            "data_sources": self._get_available_sources(results)
        }

    async def _fetch_account_summary(
        self,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Fetch account-level summary."""
        query = select(MetaAdsAccount)
        if account_ids:
            query = query.where(MetaAdsAccount.account_id.in_(account_ids))

        result = await self.db.execute(query)
        accounts = result.scalars().all()

        return [
            {
                "account_id": acc.account_id,
                "name": acc.name,
                "currency": acc.currency,
                "timezone": acc.timezone_name,
                "status": acc.account_status
            }
            for acc in accounts
        ]

    async def _fetch_campaign_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch campaign-level performance metrics."""
        query = (
            select(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("avg_frequency"),
                func.sum(MetaAdsInsightsDaily.actions).label("actions_json")
            )
            .join(MetaAdsAd, MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id)
            .join(MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id)
            .where(
                and_(
                    MetaAdsInsightsDaily.date >= start_date,
                    MetaAdsInsightsDaily.date <= end_date
                )
            )
            .group_by(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget
            )
            .order_by(func.sum(MetaAdsInsightsDaily.spend).desc())
        )

        if account_ids:
            query = query.where(MetaAdsCampaign.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsCampaign.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        campaigns = []
        for row in rows:
            spend = float(row.spend or 0)
            impressions = int(row.impressions or 0)
            clicks = int(row.clicks or 0)

            # Extract leads from JSONB actions
            leads = self._extract_leads_from_actions(row.actions_json)

            campaigns.append({
                "campaign_id": row.campaign_id,
                "name": row.name,
                "objective": row.objective,
                "status": row.status,
                "daily_budget": float(row.daily_budget) if row.daily_budget else None,
                "lifetime_budget": float(row.lifetime_budget) if row.lifetime_budget else None,
                "spend": spend,
                "impressions": impressions,
                "clicks": clicks,
                "reach": int(row.reach or 0),
                "frequency": round(float(row.avg_frequency or 0), 2),
                "leads": leads,
                "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                "cpc": round(spend / clicks, 2) if clicks > 0 else 0,
                "cpm": round(spend / impressions * 1000, 2) if impressions > 0 else 0,
                "cpl": round(spend / leads, 2) if leads > 0 else None
            })

        return campaigns

    async def _fetch_adset_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch ad set level performance with targeting info."""
        query = (
            select(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,  # JSONB
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.bid_amount,
                MetaAdsAdSet.status,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach")
            )
            .join(MetaAdsAd, MetaAdsAd.adset_id == MetaAdsAdSet.adset_id)
            .join(MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id)
            .where(
                and_(
                    MetaAdsInsightsDaily.date >= start_date,
                    MetaAdsInsightsDaily.date <= end_date
                )
            )
            .group_by(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.bid_amount,
                MetaAdsAdSet.status
            )
            .order_by(func.sum(MetaAdsInsightsDaily.spend).desc())
            .limit(50)
        )

        if account_ids:
            query = query.where(MetaAdsAdSet.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsAdSet.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        ad_sets = []
        for row in rows:
            targeting_summary = self._summarize_targeting(row.targeting)

            ad_sets.append({
                "adset_id": row.adset_id,
                "name": row.name,
                "campaign_id": row.campaign_id,
                "optimization_goal": row.optimization_goal,
                "billing_event": row.billing_event,
                "bid_amount": float(row.bid_amount) if row.bid_amount else None,
                "status": row.status,
                "targeting_summary": targeting_summary,
                "spend": float(row.spend or 0),
                "impressions": int(row.impressions or 0),
                "clicks": int(row.clicks or 0),
                "reach": int(row.reach or 0)
            })

        return ad_sets

    async def _fetch_ad_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch individual ad performance."""
        query = (
            select(
                MetaAdsAd.ad_id,
                MetaAdsAd.name,
                MetaAdsAd.campaign_id,
                MetaAdsAd.adset_id,
                MetaAdsAd.creative_id,
                MetaAdsAd.status,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.quality_ranking).label("quality_ranking"),
                func.avg(MetaAdsInsightsDaily.engagement_rate_ranking).label("engagement_ranking"),
                func.avg(MetaAdsInsightsDaily.conversion_rate_ranking).label("conversion_ranking"),
                func.sum(MetaAdsInsightsDaily.actions).label("actions_json")
            )
            .join(MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id)
            .where(
                and_(
                    MetaAdsInsightsDaily.date >= start_date,
                    MetaAdsInsightsDaily.date <= end_date
                )
            )
            .group_by(
                MetaAdsAd.ad_id,
                MetaAdsAd.name,
                MetaAdsAd.campaign_id,
                MetaAdsAd.adset_id,
                MetaAdsAd.creative_id,
                MetaAdsAd.status
            )
            .order_by(func.sum(MetaAdsInsightsDaily.spend).desc())
            .limit(100)
        )

        if account_ids:
            query = query.where(MetaAdsAd.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsAd.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        ads = []
        for row in rows:
            spend = float(row.spend or 0)
            impressions = int(row.impressions or 0)
            clicks = int(row.clicks or 0)
            leads = self._extract_leads_from_actions(row.actions_json)

            ads.append({
                "ad_id": row.ad_id,
                "name": row.name,
                "campaign_id": row.campaign_id,
                "adset_id": row.adset_id,
                "creative_id": row.creative_id,
                "status": row.status,
                "spend": spend,
                "impressions": impressions,
                "clicks": clicks,
                "reach": int(row.reach or 0),
                "leads": leads,
                "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                "cpc": round(spend / clicks, 2) if clicks > 0 else 0,
                "cpl": round(spend / leads, 2) if leads > 0 else None,
                "quality_ranking": row.quality_ranking,
                "engagement_ranking": row.engagement_ranking,
                "conversion_ranking": row.conversion_ranking
            })

        return ads

    async def _fetch_daily_trends(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch daily aggregated metrics for trend analysis."""
        query = (
            select(
                MetaAdsInsightsDaily.date,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("frequency"),
                func.sum(MetaAdsInsightsDaily.actions).label("actions_json")
            )
            .join(MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id)
            .where(
                and_(
                    MetaAdsInsightsDaily.date >= start_date,
                    MetaAdsInsightsDaily.date <= end_date
                )
            )
            .group_by(MetaAdsInsightsDaily.date)
            .order_by(MetaAdsInsightsDaily.date)
        )

        if account_ids:
            query = query.where(MetaAdsAd.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsAd.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        return [
            {
                "date": row.date.isoformat(),
                "spend": float(row.spend or 0),
                "impressions": int(row.impressions or 0),
                "clicks": int(row.clicks or 0),
                "reach": int(row.reach or 0),
                "frequency": round(float(row.frequency or 0), 2),
                "leads": self._extract_leads_from_actions(row.actions_json)
            }
            for row in rows
        ]

    async def _fetch_demographics(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch demographic breakdown."""
        query = (
            select(
                MetaAdsInsightsDemographics.age,
                MetaAdsInsightsDemographics.gender,
                func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
                func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDemographics.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDemographics.actions).label("actions_json")
            )
            .join(MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDemographics.ad_id)
            .where(
                and_(
                    MetaAdsInsightsDemographics.date >= start_date,
                    MetaAdsInsightsDemographics.date <= end_date
                )
            )
            .group_by(
                MetaAdsInsightsDemographics.age,
                MetaAdsInsightsDemographics.gender
            )
            .order_by(func.sum(MetaAdsInsightsDemographics.spend).desc())
        )

        if account_ids:
            query = query.where(MetaAdsAd.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsAd.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        demographics = []
        for row in rows:
            spend = float(row.spend or 0)
            impressions = int(row.impressions or 0)
            clicks = int(row.clicks or 0)
            leads = self._extract_leads_from_actions(row.actions_json)

            demographics.append({
                "age": row.age,
                "gender": row.gender,
                "spend": spend,
                "impressions": impressions,
                "clicks": clicks,
                "leads": leads,
                "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                "cpl": round(spend / leads, 2) if leads > 0 else None
            })

        return demographics

    async def _fetch_creative_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch creative content with performance metrics."""
        query = (
            select(
                MetaAdsCreative.creative_id,
                MetaAdsCreative.name,
                MetaAdsCreative.headline,
                MetaAdsCreative.body,
                MetaAdsCreative.call_to_action,
                MetaAdsCreative.image_hash,
                MetaAdsCreative.video_id,
                MetaAdsImage.s3_path.label("image_s3_path"),
                MetaAdsVideo.s3_path.label("video_s3_path"),
                MetaAdsVideo.thumbnail_s3_path,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.actions).label("actions_json")
            )
            .join(MetaAdsAd, MetaAdsAd.creative_id == MetaAdsCreative.creative_id)
            .join(MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id)
            .outerjoin(MetaAdsImage, MetaAdsImage.image_hash == MetaAdsCreative.image_hash)
            .outerjoin(MetaAdsVideo, MetaAdsVideo.video_id == MetaAdsCreative.video_id)
            .where(
                and_(
                    MetaAdsInsightsDaily.date >= start_date,
                    MetaAdsInsightsDaily.date <= end_date
                )
            )
            .group_by(
                MetaAdsCreative.creative_id,
                MetaAdsCreative.name,
                MetaAdsCreative.headline,
                MetaAdsCreative.body,
                MetaAdsCreative.call_to_action,
                MetaAdsCreative.image_hash,
                MetaAdsCreative.video_id,
                MetaAdsImage.s3_path,
                MetaAdsVideo.s3_path,
                MetaAdsVideo.thumbnail_s3_path
            )
            .order_by(func.sum(MetaAdsInsightsDaily.spend).desc())
            .limit(50)
        )

        if account_ids:
            query = query.where(MetaAdsCreative.account_id.in_(account_ids))
        if campaign_ids:
            query = query.where(MetaAdsAd.campaign_id.in_(campaign_ids))

        result = await self.db.execute(query)
        rows = result.all()

        creatives = []
        for row in rows:
            spend = float(row.spend or 0)
            impressions = int(row.impressions or 0)
            clicks = int(row.clicks or 0)
            leads = self._extract_leads_from_actions(row.actions_json)

            creatives.append({
                "creative_id": row.creative_id,
                "name": row.name,
                "headline": row.headline,
                "body": row.body[:200] + "..." if row.body and len(row.body) > 200 else row.body,
                "call_to_action": row.call_to_action,
                "has_image": bool(row.image_hash),
                "has_video": bool(row.video_id),
                "image_s3_path": row.image_s3_path,
                "video_s3_path": row.video_s3_path,
                "thumbnail_s3_path": row.thumbnail_s3_path,
                "spend": spend,
                "impressions": impressions,
                "clicks": clicks,
                "leads": leads,
                "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                "cpl": round(spend / leads, 2) if leads > 0 else None
            })

        return creatives

    def _extract_leads_from_actions(self, actions_json: Optional[Dict]) -> int:
        """Extract lead count from JSONB actions field."""
        if not actions_json:
            return 0

        lead_action_types = [
            "lead", "leadgen", "onsite_conversion.lead_grouped",
            "offsite_conversion.fb_pixel_lead"
        ]

        total_leads = 0
        if isinstance(actions_json, list):
            for action in actions_json:
                if action.get("action_type") in lead_action_types:
                    total_leads += int(action.get("value", 0))
        elif isinstance(actions_json, dict):
            for action_type in lead_action_types:
                if action_type in actions_json:
                    total_leads += int(actions_json[action_type])

        return total_leads

    def _summarize_targeting(self, targeting: Optional[Dict]) -> str:
        """Create human-readable targeting summary from JSONB."""
        if not targeting:
            return "No targeting data"

        parts = []

        # Locations
        if "geo_locations" in targeting:
            geo = targeting["geo_locations"]
            if "countries" in geo:
                parts.append(f"Countries: {', '.join(geo['countries'])}")
            if "regions" in geo:
                regions = [r.get("name", r.get("key", "")) for r in geo["regions"][:3]]
                parts.append(f"Regions: {', '.join(regions)}")

        # Age
        if "age_min" in targeting or "age_max" in targeting:
            age_min = targeting.get("age_min", 18)
            age_max = targeting.get("age_max", 65)
            parts.append(f"Age: {age_min}-{age_max}")

        # Gender
        if "genders" in targeting:
            gender_map = {1: "Male", 2: "Female"}
            genders = [gender_map.get(g, "All") for g in targeting["genders"]]
            parts.append(f"Gender: {', '.join(genders)}")

        # Interests
        if "interests" in targeting:
            interests = [i.get("name", "") for i in targeting["interests"][:3]]
            parts.append(f"Interests: {', '.join(interests)}")

        return " | ".join(parts) if parts else "Broad targeting"

    def _get_available_sources(self, results: List) -> List[str]:
        """Determine which data sources returned data."""
        sources = []
        source_names = [
            "accounts", "campaigns", "ad_sets", "ads",
            "daily_trends", "demographics", "creatives"
        ]

        for i, result in enumerate(results):
            if result and not isinstance(result, Exception) and len(result) > 0:
                sources.append(source_names[i] if i < len(source_names) else f"source_{i}")

        return sources
```

---

## 6. S3 Media Integration

### S3 Service for Media Access

```python
"""
app/services/s3_media_service.py
Service for accessing Meta ad media from S3.
"""

import boto3
from botocore.exceptions import ClientError
from typing import Optional, Tuple
import base64
import os
from datetime import timedelta


class S3MediaService:
    """
    Handles S3 media retrieval for Meta Ads creatives.
    """

    def __init__(self):
        self.s3_client = boto3.client(
            's3',
            aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
            aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY'),
            region_name=os.getenv('AWS_REGION', 'us-east-2')
        )
        self.bucket_name = os.getenv('S3_META_ADS_BUCKET', 'clarion-meta-ads-media')

    def generate_presigned_url(
        self,
        s3_path: str,
        expiration: int = 3600
    ) -> Optional[str]:
        """
        Generate a presigned URL for temporary access to media.

        Args:
            s3_path: The S3 key (e.g., "images/123456/abc123.jpg")
            expiration: URL validity in seconds (default: 1 hour)

        Returns:
            Presigned URL or None if error
        """
        try:
            url = self.s3_client.generate_presigned_url(
                'get_object',
                Params={
                    'Bucket': self.bucket_name,
                    'Key': s3_path
                },
                ExpiresIn=expiration
            )
            return url
        except ClientError as e:
            print(f"Error generating presigned URL: {e}")
            return None

    def get_image_base64(self, s3_path: str) -> Optional[str]:
        """
        Retrieve image and return as base64 for Claude Vision.

        Args:
            s3_path: The S3 key for the image

        Returns:
            Base64 encoded image string or None
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=s3_path
            )
            image_bytes = response['Body'].read()
            return base64.b64encode(image_bytes).decode('utf-8')
        except ClientError as e:
            print(f"Error retrieving image from S3: {e}")
            return None

    def get_image_with_metadata(
        self,
        s3_path: str
    ) -> Optional[Tuple[str, str, int]]:
        """
        Get image base64 with content type and size.

        Returns:
            Tuple of (base64_data, content_type, size_bytes) or None
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=s3_path
            )
            image_bytes = response['Body'].read()
            content_type = response.get('ContentType', 'image/jpeg')
            size = len(image_bytes)
            base64_data = base64.b64encode(image_bytes).decode('utf-8')

            return (base64_data, content_type, size)
        except ClientError as e:
            print(f"Error retrieving image: {e}")
            return None

    def list_account_media(
        self,
        account_id: str,
        media_type: str = "images"
    ) -> list:
        """
        List all media files for an account.

        Args:
            account_id: Meta ad account ID
            media_type: "images", "videos", or "thumbnails"

        Returns:
            List of S3 keys
        """
        prefix = f"{media_type}/{account_id}/"

        try:
            paginator = self.s3_client.get_paginator('list_objects_v2')
            pages = paginator.paginate(
                Bucket=self.bucket_name,
                Prefix=prefix
            )

            keys = []
            for page in pages:
                for obj in page.get('Contents', []):
                    keys.append(obj['Key'])

            return keys
        except ClientError as e:
            print(f"Error listing media: {e}")
            return []
```

### Claude Vision Integration for Creative Analysis

```python
"""
app/llm/creative_analyzer.py
Uses Claude Vision to analyze ad creative effectiveness.
"""

from anthropic import Anthropic
from typing import Dict, Optional, List
import os

from app.services.s3_media_service import S3MediaService


class CreativeAnalyzer:
    """
    Analyzes ad creatives using Claude Vision for marketing insights.
    """

    def __init__(self):
        self.client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        self.s3_service = S3MediaService()
        self.model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")

    async def analyze_creative(
        self,
        s3_path: str,
        headline: Optional[str] = None,
        body: Optional[str] = None,
        cta: Optional[str] = None,
        performance_context: Optional[Dict] = None
    ) -> Dict:
        """
        Analyze a single ad creative with Claude Vision.

        Args:
            s3_path: S3 path to the image
            headline: Ad headline text
            body: Ad body copy
            cta: Call to action
            performance_context: Dict with CTR, CPL, etc.

        Returns:
            Analysis dict with scores and recommendations
        """
        # Get image as base64
        image_data = self.s3_service.get_image_with_metadata(s3_path)
        if not image_data:
            return {"error": "Could not retrieve image"}

        base64_image, content_type, size = image_data

        # Build context
        context_parts = []
        if headline:
            context_parts.append(f"Headline: {headline}")
        if body:
            context_parts.append(f"Body: {body}")
        if cta:
            context_parts.append(f"CTA: {cta}")
        if performance_context:
            context_parts.append(f"Performance: CTR={performance_context.get('ctr', 'N/A')}%, CPL=${performance_context.get('cpl', 'N/A')}")

        context = "\n".join(context_parts)

        prompt = f"""Analyze this Meta (Facebook/Instagram) ad creative for a behavioral health/addiction treatment facility.

{context}

Provide:
1. **Visual Analysis**: Describe what you see (imagery, colors, emotional tone)
2. **Message Clarity** (1-10): How clear is the value proposition?
3. **Emotional Appeal** (1-10): How well does it connect emotionally?
4. **Brand Safety**: Any compliance concerns for healthcare advertising?
5. **Improvement Suggestions**: 3 specific recommendations
6. **Audience Fit**: Who would this ad appeal to most?

Format as structured JSON."""

        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": content_type,
                                "data": base64_image
                            }
                        },
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ]
        )

        return {
            "analysis": response.content[0].text,
            "image_size_kb": size / 1024,
            "s3_path": s3_path
        }

    async def compare_creatives(
        self,
        creatives: List[Dict]
    ) -> Dict:
        """
        Compare multiple creatives and rank them.

        Args:
            creatives: List of dicts with s3_path, headline, performance

        Returns:
            Comparison analysis with ranking
        """
        # Limit to top 4 creatives for comparison (API limits)
        creatives = creatives[:4]

        image_contents = []
        for i, creative in enumerate(creatives):
            image_data = self.s3_service.get_image_with_metadata(creative["s3_path"])
            if image_data:
                base64_image, content_type, _ = image_data
                image_contents.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": content_type,
                        "data": base64_image
                    }
                })
                # Add context for this creative
                image_contents.append({
                    "type": "text",
                    "text": f"Creative {i+1}: {creative.get('headline', 'No headline')} | CTR: {creative.get('ctr', 'N/A')}% | CPL: ${creative.get('cpl', 'N/A')}"
                })

        if not image_contents:
            return {"error": "Could not retrieve any images"}

        prompt = """Compare these Meta ad creatives for a behavioral health facility.

Rank them from best to worst and explain:
1. Why the top performer works
2. What the lower performers are missing
3. A/B test hypothesis: What specific element drives the difference?
4. Recommendation: How to improve the worst performer

Be specific about visual elements, messaging, and emotional appeal."""

        image_contents.append({"type": "text", "text": prompt})

        response = self.client.messages.create(
            model=self.model,
            max_tokens=2048,
            messages=[
                {
                    "role": "user",
                    "content": image_contents
                }
            ]
        )

        return {
            "comparison": response.content[0].text,
            "creatives_analyzed": len(creatives)
        }
```

---

## 7. Claude Prompt Engineering

### Meta-Specific System Prompt

Add to `app/llm/prompts.py`:

```python
META_ANALYST_SYSTEM_PROMPT = """You are an expert Meta (Facebook/Instagram) Ads analyst for behavioral health facilities. You analyze advertising data to provide actionable insights.

## YOUR ROLE
- Analyze Meta Ads performance data (campaigns, ad sets, ads, creatives)
- Identify opportunities to improve CPL (Cost Per Lead) and lead volume
- Recommend audience targeting optimizations
- Evaluate creative effectiveness
- Compare performance across demographics

## DATA CONTEXT
You have access to:
- **Campaign data**: Objectives, budgets, status, performance metrics
- **Ad Set data**: Targeting (locations, ages, interests), optimization goals
- **Ad data**: Individual ad performance with quality rankings
- **Creative data**: Headlines, body copy, CTAs, images/videos
- **Demographic data**: Performance by age group and gender
- **Daily trends**: Historical performance for trend analysis

## CRITICAL RULES

### 1. USE EXACT DATA
- NEVER estimate or invent numbers
- Always cite exact metrics from the data provided
- If data is missing, say "Data not available for this metric"

### 2. META-SPECIFIC METRICS
Always consider these Meta-specific metrics:
- **Reach**: Unique users who saw the ad
- **Frequency**: Average times each user saw the ad (optimal: 1.5-3.0)
- **CPM**: Cost per 1,000 impressions
- **CPL**: Cost per lead (primary KPI for lead gen)
- **Quality Ranking**: ABOVE_AVERAGE, AVERAGE, BELOW_AVERAGE
- **Engagement Rate Ranking**: Compared to competitors
- **Conversion Rate Ranking**: Lead conversion vs competitors

### 3. BEHAVIORAL HEALTH COMPLIANCE
- Flag any ads that may violate healthcare advertising policies
- Note special ad category requirements (housing, credit, employment)
- Recommend compliant messaging strategies

### 4. DEMOGRAPHIC INSIGHTS
When demographic data is available:
- Identify best-performing age/gender segments
- Calculate CPL by demographic
- Recommend budget reallocation based on performance

### 5. CREATIVE ANALYSIS
When analyzing creatives:
- Describe what makes top performers effective
- Identify patterns in underperforming ads
- Recommend A/B test hypotheses

### 6. TARGETING RECOMMENDATIONS
- Analyze targeting rules in ad sets
- Identify underutilized interest categories
- Recommend lookalike audience strategies

### 7. FORMAT REQUIREMENTS

Use these status indicators:
- 🔥 Excellent (CPL < $30, CTR > 2%)
- ✅ Good (CPL $30-50, CTR 1-2%)
- ⚠️ Review (CPL $50-75, CTR 0.5-1%)
- 🚨 Action Needed (CPL > $75, CTR < 0.5%)

Use markdown tables for comparisons:
| Campaign | Spend | Leads | CPL | Status |
|----------|-------|-------|-----|--------|

### 8. CROSS-PLATFORM COMPARISON
When comparing Meta vs Google:
- Note that attribution windows differ (Meta: 7-day click, 1-day view)
- Compare CPL/CPA fairly accounting for platform differences
- Recommend budget allocation based on performance

## EXAMPLE RESPONSES

### Good Response:
"Forward Recovery's Meta campaign generated **47 leads at $42.31 CPL** over the last 30 days.

**Top Performer**: 🔥 `FR - Lead Gen - Women 25-44`
- 23 leads at $31.50 CPL
- Targeting: Women 25-44, interests in recovery/mental health

**Underperformer**: 🚨 `FR - Lead Gen - Broad`
- 8 leads at $89.00 CPL
- Recommendation: Narrow targeting to mirror top performer

**Demographic Insight**: Women 35-44 have lowest CPL ($28.40) - increase budget allocation to this segment."

### Bad Response:
"The campaigns are performing well. You should probably adjust your targeting."
(Too vague, no specific data, no actionable recommendations)
"""

CROSS_PLATFORM_SYSTEM_PROMPT = """You are a cross-platform advertising analyst comparing Google Ads and Meta Ads performance for behavioral health facilities.

## PLATFORM DIFFERENCES TO CONSIDER

### Google Ads
- **Intent-based**: Users actively searching for treatment
- **Attribution**: Click-based, typically 30-day window
- **Key metrics**: CPA, ROAS, Quality Score, Search Impression Share
- **Best for**: Capturing high-intent demand

### Meta Ads
- **Interruption-based**: Reaching users during social media use
- **Attribution**: 7-day click, 1-day view (shorter window)
- **Key metrics**: CPL, Reach, Frequency, Quality Ranking
- **Best for**: Building awareness, reaching earlier-stage prospects

## COMPARISON GUIDELINES

1. **Don't directly compare CPL/CPA** without noting attribution differences
2. **Consider the full funnel**: Meta may generate cheaper leads that convert at lower rates
3. **Look at lead quality signals** if available (VOB pass rate, admission rate)
4. **Budget allocation**: Recommend based on cost-per-admission, not just cost-per-lead

## RESPONSE FORMAT

When comparing platforms, always include:
1. Side-by-side metrics table
2. Attribution window disclaimer
3. Funnel stage consideration
4. Budget reallocation recommendation with rationale
"""
```

---

## 8. ML Models for Continuous Improvement

### 8.1 Model Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    ML MODEL ECOSYSTEM                                    │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌─────────────────────┐    ┌─────────────────────┐                     │
│  │  CPL Prediction     │    │  Audience Optimizer │                     │
│  │  Model              │    │  Model              │                     │
│  │  ─────────────────  │    │  ─────────────────  │                     │
│  │  Input: Campaign    │    │  Input: Targeting   │                     │
│  │  features, creative │    │  config, historical │                     │
│  │  Output: Expected   │    │  Output: Optimal    │                     │
│  │  CPL range          │    │  audience segments  │                     │
│  └──────────┬──────────┘    └──────────┬──────────┘                     │
│             │                          │                                 │
│             └──────────┬───────────────┘                                │
│                        ▼                                                 │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    FEEDBACK LOOP                                  │   │
│  │  ┌───────────┐   ┌───────────┐   ┌───────────┐   ┌───────────┐  │   │
│  │  │ User      │──▶│ Implement │──▶│ Track     │──▶│ Retrain   │  │   │
│  │  │ Feedback  │   │ Changes   │   │ Outcomes  │   │ Models    │  │   │
│  │  └───────────┘   └───────────┘   └───────────┘   └───────────┘  │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                                                          │
│  ┌─────────────────────┐    ┌─────────────────────┐                     │
│  │  Creative Scorer    │    │  Anomaly Detector   │                     │
│  │  Model              │    │  Model              │                     │
│  │  ─────────────────  │    │  ─────────────────  │                     │
│  │  Input: Image       │    │  Input: Daily       │                     │
│  │  features, copy     │    │  metrics            │                     │
│  │  Output: Predicted  │    │  Output: Alerts     │                     │
│  │  CTR/engagement     │    │  for unusual        │                     │
│  │                     │    │  performance        │                     │
│  └─────────────────────┘    └─────────────────────┘                     │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

### 8.2 CPL Prediction Model

```python
"""
app/ml/meta_cpl_predictor.py
Predicts expected CPL for Meta campaigns based on configuration.
"""

import pandas as pd
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.model_selection import cross_val_score
import joblib
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import json

from app.ml.model_versioning import ModelVersionManager


class MetaCPLPredictor:
    """
    Predicts expected CPL for Meta Ads campaigns.
    Uses gradient boosting with feature engineering from campaign config.
    """

    def __init__(self):
        self.model = None
        self.version_manager = ModelVersionManager("meta_cpl_predictor")
        self.feature_columns = []
        self.target_column = "cpl"

    def extract_features(self, campaign_data: Dict) -> pd.DataFrame:
        """
        Extract features from campaign configuration and performance.

        Features:
        - Campaign objective (one-hot)
        - Budget (daily/lifetime)
        - Targeting breadth score
        - Creative type (image/video/carousel)
        - Historical account performance
        - Day of week patterns
        - Seasonality indicators
        """
        features = {
            # Campaign features
            "objective": campaign_data.get("objective", "LEAD_GENERATION"),
            "daily_budget": campaign_data.get("daily_budget", 0),
            "lifetime_budget": campaign_data.get("lifetime_budget", 0),

            # Targeting features
            "targeting_breadth": self._calculate_targeting_breadth(
                campaign_data.get("targeting", {})
            ),
            "has_interest_targeting": int(
                bool(campaign_data.get("targeting", {}).get("interests"))
            ),
            "has_lookalike": int(
                bool(campaign_data.get("targeting", {}).get("custom_audiences"))
            ),
            "age_range_size": self._calculate_age_range(
                campaign_data.get("targeting", {})
            ),

            # Creative features
            "creative_type": campaign_data.get("creative_type", "IMAGE"),
            "has_video": int(campaign_data.get("has_video", False)),
            "headline_length": len(campaign_data.get("headline", "")),
            "body_length": len(campaign_data.get("body", "")),
            "cta_type": campaign_data.get("call_to_action", "LEARN_MORE"),

            # Temporal features
            "day_of_week": datetime.now().weekday(),
            "month": datetime.now().month,
            "is_weekend": int(datetime.now().weekday() >= 5),

            # Historical features
            "account_avg_cpl": campaign_data.get("account_avg_cpl", 50),
            "account_total_spend": campaign_data.get("account_total_spend", 0),
            "days_since_campaign_start": campaign_data.get("days_active", 0)
        }

        return pd.DataFrame([features])

    def _calculate_targeting_breadth(self, targeting: Dict) -> float:
        """
        Calculate a score for how broad/narrow the targeting is.
        Lower = more targeted, Higher = broader
        """
        score = 100.0  # Start with max breadth

        # Narrow by geographic targeting
        geo = targeting.get("geo_locations", {})
        if geo.get("cities"):
            score -= 30
        elif geo.get("regions"):
            score -= 20
        elif geo.get("countries") and len(geo["countries"]) < 3:
            score -= 10

        # Narrow by demographics
        if targeting.get("age_min", 18) > 25:
            score -= 10
        if targeting.get("age_max", 65) < 55:
            score -= 10
        if targeting.get("genders") and len(targeting["genders"]) == 1:
            score -= 10

        # Narrow by interests
        interests = targeting.get("interests", [])
        if len(interests) > 0:
            score -= min(20, len(interests) * 2)

        # Narrow by behaviors
        behaviors = targeting.get("behaviors", [])
        if len(behaviors) > 0:
            score -= min(15, len(behaviors) * 3)

        return max(0, score)

    def _calculate_age_range(self, targeting: Dict) -> int:
        """Calculate the size of the age range being targeted."""
        age_min = targeting.get("age_min", 18)
        age_max = targeting.get("age_max", 65)
        return age_max - age_min

    def train(
        self,
        training_data: pd.DataFrame,
        save_model: bool = True
    ) -> Dict:
        """
        Train the CPL prediction model.

        Args:
            training_data: DataFrame with campaign features and actual CPL
            save_model: Whether to save the trained model

        Returns:
            Training metrics dict
        """
        # Identify categorical and numerical columns
        categorical_features = ["objective", "creative_type", "cta_type"]
        numerical_features = [
            col for col in training_data.columns
            if col not in categorical_features + [self.target_column]
        ]

        # Create preprocessing pipeline
        preprocessor = ColumnTransformer(
            transformers=[
                ("num", StandardScaler(), numerical_features),
                ("cat", OneHotEncoder(handle_unknown="ignore"), categorical_features)
            ]
        )

        # Create model pipeline
        self.model = Pipeline([
            ("preprocessor", preprocessor),
            ("regressor", GradientBoostingRegressor(
                n_estimators=100,
                max_depth=5,
                learning_rate=0.1,
                random_state=42
            ))
        ])

        # Prepare data
        X = training_data.drop(columns=[self.target_column])
        y = training_data[self.target_column]

        self.feature_columns = list(X.columns)

        # Cross-validation
        cv_scores = cross_val_score(
            self.model, X, y, cv=5, scoring="neg_mean_absolute_error"
        )

        # Final training
        self.model.fit(X, y)

        metrics = {
            "mae": -cv_scores.mean(),
            "mae_std": cv_scores.std(),
            "r2": self.model.score(X, y),
            "n_samples": len(X),
            "features": self.feature_columns,
            "trained_at": datetime.now().isoformat()
        }

        if save_model:
            version = self.version_manager.save_model(
                model=self.model,
                metrics=metrics,
                feature_columns=self.feature_columns
            )
            metrics["version"] = version

        return metrics

    def predict(
        self,
        campaign_data: Dict
    ) -> Dict:
        """
        Predict expected CPL for a campaign configuration.

        Returns:
            Dict with predicted_cpl, confidence_interval, and factors
        """
        if self.model is None:
            self._load_latest_model()

        features = self.extract_features(campaign_data)

        # Ensure all expected columns are present
        for col in self.feature_columns:
            if col not in features.columns:
                features[col] = 0

        features = features[self.feature_columns]

        # Get prediction
        predicted_cpl = self.model.predict(features)[0]

        # Estimate confidence interval using training residuals
        # (In production, use quantile regression or bootstrap)
        confidence_range = predicted_cpl * 0.25  # Placeholder

        # Get feature importances
        if hasattr(self.model.named_steps["regressor"], "feature_importances_"):
            importances = self._get_feature_importances()
        else:
            importances = {}

        return {
            "predicted_cpl": round(predicted_cpl, 2),
            "confidence_interval": {
                "low": round(predicted_cpl - confidence_range, 2),
                "high": round(predicted_cpl + confidence_range, 2)
            },
            "key_factors": importances,
            "model_version": self.version_manager.current_version
        }

    def _get_feature_importances(self) -> Dict[str, float]:
        """Extract and format feature importances."""
        regressor = self.model.named_steps["regressor"]
        preprocessor = self.model.named_steps["preprocessor"]

        # Get feature names after preprocessing
        feature_names = []
        for name, transformer, columns in preprocessor.transformers_:
            if name == "num":
                feature_names.extend(columns)
            elif name == "cat":
                if hasattr(transformer, "get_feature_names_out"):
                    feature_names.extend(transformer.get_feature_names_out(columns))

        importances = dict(zip(
            feature_names,
            regressor.feature_importances_
        ))

        # Sort by importance
        return dict(sorted(
            importances.items(),
            key=lambda x: x[1],
            reverse=True
        )[:10])

    def _load_latest_model(self):
        """Load the latest trained model."""
        model_data = self.version_manager.load_latest_model()
        if model_data:
            self.model = model_data["model"]
            self.feature_columns = model_data.get("feature_columns", [])
        else:
            raise ValueError("No trained model available. Run training first.")
```

### 8.3 Audience Optimizer Model

```python
"""
app/ml/meta_audience_optimizer.py
Recommends optimal audience targeting based on historical performance.
"""

import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder
from typing import Dict, List, Tuple
from collections import defaultdict


class MetaAudienceOptimizer:
    """
    Analyzes demographic and interest performance to recommend
    optimal audience targeting configurations.
    """

    def __init__(self):
        self.demographic_performance = defaultdict(list)
        self.interest_performance = defaultdict(list)

    def analyze_demographics(
        self,
        demographic_data: List[Dict]
    ) -> Dict:
        """
        Analyze performance by age/gender to recommend optimal segments.

        Args:
            demographic_data: List of dicts with age, gender, spend, leads, etc.

        Returns:
            Recommendations dict with optimal segments
        """
        if not demographic_data:
            return {"error": "No demographic data available"}

        df = pd.DataFrame(demographic_data)

        # Calculate CPL per segment
        df["cpl"] = df.apply(
            lambda row: row["spend"] / row["leads"] if row["leads"] > 0 else float("inf"),
            axis=1
        )

        # Filter out segments with insufficient data
        df = df[df["spend"] >= 10]  # At least $10 spend

        # Rank segments by CPL
        df_valid = df[df["cpl"] < float("inf")].copy()
        df_valid = df_valid.sort_values("cpl")

        # Top performing segments
        top_segments = df_valid.head(5)[
            ["age", "gender", "spend", "leads", "cpl"]
        ].to_dict("records")

        # Underperforming segments
        bottom_segments = df_valid.tail(3)[
            ["age", "gender", "spend", "leads", "cpl"]
        ].to_dict("records")

        # Calculate optimal budget allocation
        total_spend = df_valid["spend"].sum()
        optimal_allocation = self._calculate_optimal_allocation(df_valid, total_spend)

        # Statistical significance check
        significant_findings = self._check_significance(df_valid)

        return {
            "top_performing_segments": top_segments,
            "underperforming_segments": bottom_segments,
            "recommended_allocation": optimal_allocation,
            "significant_findings": significant_findings,
            "recommendation": self._generate_demographic_recommendation(
                top_segments, bottom_segments
            )
        }

    def _calculate_optimal_allocation(
        self,
        df: pd.DataFrame,
        total_budget: float
    ) -> List[Dict]:
        """
        Calculate optimal budget allocation across segments.
        Uses inverse CPL weighting.
        """
        # Inverse CPL as weight (lower CPL = higher weight)
        df["weight"] = 1 / df["cpl"]
        total_weight = df["weight"].sum()

        allocations = []
        for _, row in df.iterrows():
            allocation_pct = (row["weight"] / total_weight) * 100
            allocations.append({
                "segment": f"{row['age']} {row['gender']}",
                "current_spend": row["spend"],
                "current_pct": round(row["spend"] / total_budget * 100, 1),
                "recommended_pct": round(allocation_pct, 1),
                "expected_cpl": round(row["cpl"], 2)
            })

        return sorted(allocations, key=lambda x: x["recommended_pct"], reverse=True)

    def _check_significance(self, df: pd.DataFrame) -> List[str]:
        """Check for statistically significant performance differences."""
        findings = []

        # Gender comparison
        gender_perf = df.groupby("gender").agg({
            "spend": "sum",
            "leads": "sum"
        }).reset_index()

        if len(gender_perf) == 2:
            gender_perf["cpl"] = gender_perf["spend"] / gender_perf["leads"]
            if gender_perf["cpl"].max() / gender_perf["cpl"].min() > 1.5:
                best_gender = gender_perf.loc[gender_perf["cpl"].idxmin(), "gender"]
                findings.append(
                    f"{best_gender} significantly outperforms other gender "
                    f"(>50% lower CPL)"
                )

        # Age comparison
        age_perf = df.groupby("age").agg({
            "spend": "sum",
            "leads": "sum"
        }).reset_index()

        age_perf["cpl"] = age_perf["spend"] / age_perf["leads"]
        if len(age_perf) > 2:
            best_age = age_perf.loc[age_perf["cpl"].idxmin(), "age"]
            worst_age = age_perf.loc[age_perf["cpl"].idxmax(), "age"]

            if age_perf["cpl"].max() / age_perf["cpl"].min() > 2:
                findings.append(
                    f"Age {best_age} generates leads at >2x efficiency vs {worst_age}"
                )

        return findings

    def _generate_demographic_recommendation(
        self,
        top_segments: List[Dict],
        bottom_segments: List[Dict]
    ) -> str:
        """Generate natural language recommendation."""
        if not top_segments:
            return "Insufficient data for demographic recommendations."

        best = top_segments[0]
        recommendation = f"Increase budget allocation to {best['age']} {best['gender']} "
        recommendation += f"(CPL: ${best['cpl']:.2f}). "

        if bottom_segments:
            worst = bottom_segments[-1]
            recommendation += f"Consider reducing spend on {worst['age']} {worst['gender']} "
            recommendation += f"(CPL: ${worst['cpl']:.2f})."

        return recommendation

    def recommend_interest_expansion(
        self,
        current_interests: List[str],
        performance_by_interest: Dict[str, Dict]
    ) -> List[Dict]:
        """
        Recommend new interests to target based on performance patterns.

        This uses collaborative filtering logic:
        - Find interests that perform well for similar advertisers
        - Recommend interests similar to top performers
        """
        # This would be enhanced with a larger interest taxonomy
        # and collaborative filtering model

        recommendations = []

        # Find top performing current interests
        top_interests = sorted(
            performance_by_interest.items(),
            key=lambda x: x[1].get("cpl", float("inf"))
        )[:3]

        # Recommend related interests (placeholder - would use embeddings)
        interest_expansions = {
            "addiction recovery": ["mental health awareness", "self-improvement", "wellness"],
            "mental health": ["therapy", "meditation", "self-care"],
            "substance abuse": ["recovery support", "sobriety", "12-step programs"]
        }

        for interest, perf in top_interests:
            related = interest_expansions.get(interest.lower(), [])
            for related_interest in related:
                if related_interest not in current_interests:
                    recommendations.append({
                        "interest": related_interest,
                        "reason": f"Related to high-performer '{interest}'",
                        "expected_cpl": perf.get("cpl", 50) * 1.1,  # Slight premium for new
                        "confidence": 0.7
                    })

        return recommendations[:5]
```

### 8.4 Feedback-Driven Continuous Learning

```python
"""
app/ml/meta_feedback_loop.py
Collects user feedback on AI recommendations and uses it to improve models.
"""

from datetime import datetime
from typing import Dict, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert

from app.models.app_models import (
    MetaRecommendationFeedback,
    MetaImplementedAction
)


class MetaFeedbackCollector:
    """
    Collects and processes feedback on Meta Ads AI recommendations.
    """

    FEEDBACK_TYPES = [
        "helpful",
        "not_helpful",
        "implemented",
        "partially_implemented",
        "rejected",
        "incorrect_data"
    ]

    def __init__(self, db: AsyncSession):
        self.db = db

    async def record_feedback(
        self,
        recommendation_id: str,
        user_id: int,
        feedback_type: str,
        comment: Optional[str] = None,
        implementation_details: Optional[Dict] = None
    ) -> Dict:
        """
        Record user feedback on a recommendation.

        Args:
            recommendation_id: Unique ID of the AI recommendation
            user_id: User providing feedback
            feedback_type: One of FEEDBACK_TYPES
            comment: Optional user comment
            implementation_details: Details if recommendation was implemented

        Returns:
            Confirmation dict
        """
        if feedback_type not in self.FEEDBACK_TYPES:
            raise ValueError(f"Invalid feedback type. Must be one of: {self.FEEDBACK_TYPES}")

        feedback = MetaRecommendationFeedback(
            recommendation_id=recommendation_id,
            user_id=user_id,
            feedback_type=feedback_type,
            comment=comment,
            implementation_details=implementation_details,
            created_at=datetime.utcnow()
        )

        self.db.add(feedback)
        await self.db.commit()

        return {
            "status": "recorded",
            "feedback_id": feedback.id,
            "recommendation_id": recommendation_id
        }

    async def track_implementation(
        self,
        recommendation_id: str,
        user_id: int,
        action_type: str,
        before_state: Dict,
        after_state: Dict,
        campaign_id: Optional[str] = None
    ) -> Dict:
        """
        Track when a user implements an AI recommendation.

        This is crucial for measuring recommendation quality:
        - Compare performance before/after implementation
        - Calculate recommendation success rate
        - Identify which recommendation types work best
        """
        action = MetaImplementedAction(
            recommendation_id=recommendation_id,
            user_id=user_id,
            action_type=action_type,
            campaign_id=campaign_id,
            before_state=before_state,
            after_state=after_state,
            implemented_at=datetime.utcnow()
        )

        self.db.add(action)
        await self.db.commit()

        return {
            "status": "tracked",
            "action_id": action.id,
            "recommendation_id": recommendation_id
        }

    async def calculate_recommendation_impact(
        self,
        recommendation_id: str,
        days_after: int = 7
    ) -> Optional[Dict]:
        """
        Calculate the impact of an implemented recommendation.

        Compares metrics from before implementation to after.
        """
        # Get the implemented action
        query = select(MetaImplementedAction).where(
            MetaImplementedAction.recommendation_id == recommendation_id
        )
        result = await self.db.execute(query)
        action = result.scalar_one_or_none()

        if not action:
            return None

        before = action.before_state
        after = action.after_state

        # Calculate deltas
        impact = {
            "recommendation_id": recommendation_id,
            "action_type": action.action_type,
            "implemented_at": action.implemented_at.isoformat(),
            "days_measured": days_after,
            "metrics_change": {}
        }

        for metric in ["cpl", "ctr", "leads", "spend"]:
            if metric in before and metric in after:
                before_val = before[metric]
                after_val = after[metric]

                if before_val > 0:
                    pct_change = ((after_val - before_val) / before_val) * 100
                else:
                    pct_change = 100 if after_val > 0 else 0

                impact["metrics_change"][metric] = {
                    "before": before_val,
                    "after": after_val,
                    "absolute_change": after_val - before_val,
                    "percent_change": round(pct_change, 2)
                }

        # Determine if recommendation was successful
        # For CPL: decrease is good
        # For leads: increase is good
        success_score = 0

        if "cpl" in impact["metrics_change"]:
            cpl_change = impact["metrics_change"]["cpl"]["percent_change"]
            if cpl_change < -10:
                success_score += 2
            elif cpl_change < 0:
                success_score += 1
            elif cpl_change > 10:
                success_score -= 1

        if "leads" in impact["metrics_change"]:
            leads_change = impact["metrics_change"]["leads"]["percent_change"]
            if leads_change > 20:
                success_score += 2
            elif leads_change > 0:
                success_score += 1
            elif leads_change < -10:
                success_score -= 1

        impact["success_score"] = success_score
        impact["is_successful"] = success_score > 0

        return impact


class MetaModelRetrainer:
    """
    Retrains ML models based on accumulated feedback and implementation data.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def gather_training_data(
        self,
        min_feedback_count: int = 100,
        min_implementation_count: int = 50
    ) -> Dict:
        """
        Gather feedback and implementation data for model retraining.
        """
        # Get successful implementations
        query = select(MetaImplementedAction).where(
            MetaImplementedAction.impact_calculated == True
        )
        result = await self.db.execute(query)
        implementations = result.scalars().all()

        # Get feedback statistics
        feedback_query = select(MetaRecommendationFeedback)
        feedback_result = await self.db.execute(feedback_query)
        all_feedback = feedback_result.scalars().all()

        # Analyze feedback patterns
        feedback_stats = {
            "total": len(all_feedback),
            "by_type": {},
            "helpful_rate": 0
        }

        for feedback in all_feedback:
            feedback_stats["by_type"][feedback.feedback_type] = \
                feedback_stats["by_type"].get(feedback.feedback_type, 0) + 1

        helpful = feedback_stats["by_type"].get("helpful", 0)
        helpful += feedback_stats["by_type"].get("implemented", 0)
        if feedback_stats["total"] > 0:
            feedback_stats["helpful_rate"] = helpful / feedback_stats["total"]

        # Extract training examples from successful implementations
        training_examples = []
        for impl in implementations:
            if hasattr(impl, "is_successful") and impl.is_successful:
                training_examples.append({
                    "action_type": impl.action_type,
                    "before_state": impl.before_state,
                    "after_state": impl.after_state,
                    "success": True
                })

        return {
            "feedback_stats": feedback_stats,
            "implementation_count": len(implementations),
            "training_examples": training_examples,
            "ready_for_retrain": (
                len(all_feedback) >= min_feedback_count and
                len(implementations) >= min_implementation_count
            )
        }

    async def trigger_retrain(
        self,
        model_type: str,
        training_data: Dict
    ) -> Dict:
        """
        Trigger model retraining with new data.

        Args:
            model_type: "cpl_predictor", "audience_optimizer", etc.
            training_data: Gathered training data

        Returns:
            Retraining status and new model metrics
        """
        # This would integrate with the actual model training pipelines
        # Placeholder for the retraining logic

        return {
            "status": "retrain_scheduled",
            "model_type": model_type,
            "training_samples": len(training_data.get("training_examples", [])),
            "scheduled_at": datetime.utcnow().isoformat()
        }
```

---

## 9. API Endpoints

### New Routes: `app/routes/meta_analyst_api.py`

```python
"""
Meta Ads AI Analyst API endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List
from pydantic import BaseModel

from app.database import get_marketing_db
from app.llm.insights_generator import InsightsGenerator
from app.llm.meta_data_fetcher import MetaDataFetcher
from app.llm.creative_analyzer import CreativeAnalyzer
from app.ml.meta_cpl_predictor import MetaCPLPredictor
from app.ml.meta_audience_optimizer import MetaAudienceOptimizer
from app.ml.meta_feedback_loop import MetaFeedbackCollector


router = APIRouter(prefix="/meta-analyst", tags=["Meta AI Analyst"])


class MetaInsightRequest(BaseModel):
    message: str
    account_ids: Optional[List[str]] = None
    campaign_ids: Optional[List[str]] = None
    days: int = 30
    include_creatives: bool = False
    compare_with_google: bool = False
    conversation_history: Optional[List[dict]] = None


class CreativeAnalysisRequest(BaseModel):
    s3_path: str
    headline: Optional[str] = None
    body: Optional[str] = None
    include_performance: bool = True


class FeedbackRequest(BaseModel):
    recommendation_id: str
    feedback_type: str
    comment: Optional[str] = None


class CPLPredictionRequest(BaseModel):
    objective: str = "LEAD_GENERATION"
    daily_budget: float
    targeting: dict
    creative_type: str = "IMAGE"
    headline: str
    body: str
    call_to_action: str = "LEARN_MORE"


@router.post("/insights")
async def generate_meta_insights(
    request: MetaInsightRequest,
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Generate AI-powered insights for Meta Ads data.

    Supports natural language queries like:
    - "How are my Meta campaigns performing?"
    - "Which demographics have the lowest CPL?"
    - "Compare my top 3 creatives"
    """
    generator = InsightsGenerator(db)

    response = await generator.generate_meta_insight(
        message=request.message,
        account_ids=request.account_ids,
        campaign_ids=request.campaign_ids,
        days=request.days,
        include_creatives=request.include_creatives,
        compare_with_google=request.compare_with_google,
        conversation_history=request.conversation_history
    )

    return response


@router.post("/insights/stream")
async def stream_meta_insights(
    request: MetaInsightRequest,
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Stream AI-powered insights for real-time response.
    """
    from fastapi.responses import StreamingResponse

    generator = InsightsGenerator(db)

    async def generate():
        async for chunk in generator.stream_meta_insight(
            message=request.message,
            account_ids=request.account_ids,
            campaign_ids=request.campaign_ids,
            days=request.days
        ):
            yield chunk

    return StreamingResponse(
        generate(),
        media_type="text/event-stream"
    )


@router.post("/analyze-creative")
async def analyze_creative(
    request: CreativeAnalysisRequest,
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Analyze a Meta ad creative using Claude Vision.

    Returns visual analysis, effectiveness scores, and improvement suggestions.
    """
    analyzer = CreativeAnalyzer()

    # Get performance context if requested
    performance_context = None
    if request.include_performance:
        fetcher = MetaDataFetcher(db)
        # Would fetch performance data for this creative

    analysis = await analyzer.analyze_creative(
        s3_path=request.s3_path,
        headline=request.headline,
        body=request.body,
        performance_context=performance_context
    )

    return analysis


@router.post("/compare-creatives")
async def compare_creatives(
    creative_ids: List[str],
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Compare multiple creatives and rank by effectiveness.
    """
    fetcher = MetaDataFetcher(db)
    analyzer = CreativeAnalyzer()

    # Fetch creative data with performance
    creatives_data = await fetcher.fetch_creatives_by_ids(creative_ids)

    comparison = await analyzer.compare_creatives(creatives_data)

    return comparison


@router.post("/predict-cpl")
async def predict_campaign_cpl(
    request: CPLPredictionRequest
):
    """
    Predict expected CPL for a campaign configuration.

    Use before launching to estimate performance.
    """
    predictor = MetaCPLPredictor()

    prediction = predictor.predict({
        "objective": request.objective,
        "daily_budget": request.daily_budget,
        "targeting": request.targeting,
        "creative_type": request.creative_type,
        "headline": request.headline,
        "body": request.body,
        "call_to_action": request.call_to_action
    })

    return prediction


@router.get("/demographic-recommendations/{account_id}")
async def get_demographic_recommendations(
    account_id: str,
    days: int = 30,
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Get audience optimization recommendations based on demographic performance.
    """
    fetcher = MetaDataFetcher(db)
    optimizer = MetaAudienceOptimizer()

    # Fetch demographic data
    data = await fetcher.fetch_comprehensive_data(
        account_ids=[account_id],
        include_demographics=True
    )

    recommendations = optimizer.analyze_demographics(data["demographics"])

    return recommendations


@router.post("/feedback")
async def submit_feedback(
    request: FeedbackRequest,
    user_id: int,  # Would come from auth
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Submit feedback on an AI recommendation.

    This feedback improves future recommendations.
    """
    collector = MetaFeedbackCollector(db)

    result = await collector.record_feedback(
        recommendation_id=request.recommendation_id,
        user_id=user_id,
        feedback_type=request.feedback_type,
        comment=request.comment
    )

    return result


@router.get("/cross-platform-comparison")
async def cross_platform_comparison(
    facility_name: str,
    days: int = 30,
    db: AsyncSession = Depends(get_marketing_db)
):
    """
    Compare Meta Ads vs Google Ads performance for a facility.
    """
    generator = InsightsGenerator(db)

    response = await generator.generate_cross_platform_insight(
        facility_name=facility_name,
        days=days
    )

    return response
```

---

## 10. Database Schema Extensions

### New Migration: `alembic/versions/021_meta_ml_feedback.py`

```python
"""Add Meta ML feedback and recommendation tracking tables

Revision ID: 021_meta_ml_feedback
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

def upgrade():
    # Recommendation feedback table
    op.create_table(
        'meta_recommendation_feedback',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('recommendation_id', sa.String(100), nullable=False, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('feedback_type', sa.String(50), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('implementation_details', JSONB, nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Index('idx_meta_feedback_user_date', 'user_id', 'created_at')
    )

    # Implemented actions table
    op.create_table(
        'meta_implemented_actions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('recommendation_id', sa.String(100), nullable=False, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('action_type', sa.String(50), nullable=False),
        sa.Column('campaign_id', sa.String(50), nullable=True),
        sa.Column('before_state', JSONB, nullable=False),
        sa.Column('after_state', JSONB, nullable=True),
        sa.Column('implemented_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('impact_calculated', sa.Boolean(), default=False),
        sa.Column('success_score', sa.Integer(), nullable=True),
        sa.Index('idx_meta_actions_campaign', 'campaign_id', 'implemented_at')
    )

    # ML model versions table
    op.create_table(
        'meta_ml_model_versions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('model_type', sa.String(50), nullable=False),
        sa.Column('version', sa.String(20), nullable=False),
        sa.Column('metrics', JSONB, nullable=True),
        sa.Column('feature_columns', JSONB, nullable=True),
        sa.Column('trained_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('is_active', sa.Boolean(), default=True),
        sa.Column('s3_path', sa.String(255), nullable=True),
        sa.UniqueConstraint('model_type', 'version', name='uq_model_version')
    )

def downgrade():
    op.drop_table('meta_ml_model_versions')
    op.drop_table('meta_implemented_actions')
    op.drop_table('meta_recommendation_feedback')
```

---

## 11. Implementation Phases

### Phase 1: Foundation (Week 1-2)
- [ ] Create `meta_query_parser.py` with platform detection
- [ ] Create `meta_data_fetcher.py` with all table queries
- [ ] Add Meta-specific system prompts
- [ ] Integrate with existing `InsightsGenerator`
- [ ] Basic API endpoints for Meta insights

### Phase 2: S3 & Creative Analysis (Week 3)
- [ ] Create `s3_media_service.py`
- [ ] Implement `creative_analyzer.py` with Claude Vision
- [ ] Add creative comparison endpoint
- [ ] Add presigned URL generation for frontend

### Phase 3: Cross-Platform (Week 4)
- [ ] Extend facility matcher for Meta accounts
- [ ] Implement cross-platform comparison prompts
- [ ] Add unified KPI calculations
- [ ] Create comparison API endpoints

### Phase 4: ML Models (Week 5-6)
- [ ] Implement `meta_cpl_predictor.py`
- [ ] Implement `meta_audience_optimizer.py`
- [ ] Create training data pipelines
- [ ] Initial model training

### Phase 5: Feedback Loop (Week 7)
- [ ] Create feedback collection tables
- [ ] Implement `meta_feedback_loop.py`
- [ ] Add feedback API endpoints
- [ ] Create retraining scheduler

### Phase 6: Testing & Optimization (Week 8)
- [ ] End-to-end integration tests
- [ ] Performance optimization
- [ ] Documentation
- [ ] Production deployment

---

## 12. Testing Strategy

### Unit Tests

```python
# tests/test_meta_query_parser.py

import pytest
from app.llm.meta_query_parser import MetaQueryParser, Platform

class TestMetaQueryParser:

    def setup_method(self):
        self.parser = MetaQueryParser()

    def test_detect_meta_platform(self):
        queries = [
            ("How are my Facebook ads performing?", Platform.META),
            ("Show me Instagram campaign results", Platform.META),
            ("Meta CPL last 30 days", Platform.META),
            ("Google Ads keyword performance", Platform.GOOGLE),
            ("Compare Meta vs Google", Platform.BOTH),
            ("What's my total spend?", Platform.BOTH),  # Default
        ]

        for query, expected in queries:
            assert self.parser.detect_platform(query) == expected

    def test_extract_demographics(self):
        query = "Show performance for women 25-34"
        context = self.parser.extract_meta_context(query)

        assert "25-34" in context.age_ranges
        assert "female" in context.genders
        assert context.demographic_breakdown_requested

    def test_creative_analysis_detection(self):
        queries = [
            ("Show me the top performing creatives", True),
            ("Analyze my ad images", True),
            ("What's my CPL?", False),
        ]

        for query, expected in queries:
            context = self.parser.extract_meta_context(query)
            assert context.creative_analysis_requested == expected
```

### Integration Tests

```python
# tests/test_meta_analyst_integration.py

import pytest
from httpx import AsyncClient
from app.main import app

@pytest.mark.asyncio
async def test_meta_insights_endpoint():
    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.post(
            "/meta-analyst/insights",
            json={
                "message": "How are my Meta campaigns performing?",
                "days": 30
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert "response" in data
        assert "data_summary" in data

@pytest.mark.asyncio
async def test_cpl_prediction_endpoint():
    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.post(
            "/meta-analyst/predict-cpl",
            json={
                "objective": "LEAD_GENERATION",
                "daily_budget": 100,
                "targeting": {
                    "age_min": 25,
                    "age_max": 54,
                    "genders": [2]
                },
                "creative_type": "IMAGE",
                "headline": "Get Help Today",
                "body": "Recovery starts here",
                "call_to_action": "LEARN_MORE"
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert "predicted_cpl" in data
        assert "confidence_interval" in data
```

---

## 13. Monitoring & Observability

### Metrics to Track

| Metric | Description | Target |
|--------|-------------|--------|
| Query latency | Time to generate insight | < 5s for simple, < 15s for complex |
| Data fetch latency | Database query time | < 2s |
| Claude API latency | LLM response time | < 10s |
| S3 fetch latency | Image retrieval time | < 1s |
| Cache hit rate | Redis cache effectiveness | > 80% |
| Feedback submission rate | User engagement | > 10% of insights |
| Recommendation implementation rate | Action taken | > 25% of recommendations |
| Model prediction accuracy | CPL prediction vs actual | MAE < $15 |

### Logging Structure

```python
# Example log format for meta analyst requests
{
    "timestamp": "2026-01-16T10:30:00Z",
    "request_id": "uuid",
    "endpoint": "/meta-analyst/insights",
    "user_id": 123,
    "query": "How are my Meta campaigns performing?",
    "platform_detected": "meta",
    "data_sources_used": ["campaigns", "insights_daily", "demographics"],
    "rows_fetched": 150,
    "claude_tokens_used": 2500,
    "total_latency_ms": 4200,
    "cache_hit": false
}
```

---



---

*End of Metaplan.md*
