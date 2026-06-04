"""
Meta Ads data fetcher for AI Analyst.
Mirrors the pattern of EnhancedDataFetcher for Google Ads.

Thin facade that inherits domain-specific methods from mixins:
- MetaCampaignFetcherMixin: campaign, adset, daily trends, account summary
- MetaCreativeFetcherMixin: ads, creatives, lead extraction, search
- MetaAttributionFetcherMixin: admit attribution, ad-level attribution, full funnel
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Any
from sqlalchemy import select, func, and_, or_, desc, Integer
from sqlalchemy.orm import Session
from loguru import logger

from app.models.sqlalchemy_models import (
    OrganizationMetaAdsAccount, MetaAdsCampaign, MetaAdsAdSet,
    MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics, MetaAdsImage, MetaAdsVideo,
    PowerDialerLead,
)
from app.llm.data_budget import DataBudget
from app.llm.fetch_cache import make_cache_key, cache_get, cache_set
from app.llm.fetchers import (
    MetaCampaignFetcherMixin,
    MetaCreativeFetcherMixin,
    MetaAttributionFetcherMixin,
    MetaChangeEventFetcherMixin,
)


class MetaDataFetcher(
    MetaCampaignFetcherMixin,
    MetaCreativeFetcherMixin,
    MetaAttributionFetcherMixin,
    MetaChangeEventFetcherMixin,
):
    """
    Fetches and aggregates Meta Ads data for AI analysis.

    Inherits domain-specific methods from mixins while keeping
    orchestration and summary logic in this facade.
    """

    def __init__(
        self,
        db: Session,
        organization_id: Optional[str] = None,
        org_timezone: Optional[str] = None,
    ):
        self.db = db
        self.organization_id = organization_id
        self.org_timezone = org_timezone

    def fetch_comprehensive_data(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        include_demographics: bool = True,
        include_creatives: bool = True,
        include_media: bool = False,
        include_change_events: bool = False,
        data_budget: Optional[DataBudget] = None,
        override_campaign_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Fetch comprehensive Meta Ads data for AI analysis.

        Args:
            account_ids: Filter by account IDs
            campaign_ids: Filter by campaign IDs
            start_date: Start of date range
            end_date: End of date range
            include_demographics: Include demographic breakdown
            include_creatives: Include creative content data
            include_media: Include S3 media paths
            data_budget: Optional DataBudget for token-aware limits

        Returns:
            Structured data dict for Claude to analyze
        """
        # Default to last 30 days if no date range.
        # Use UTC-aware datetime so the fallback is consistent with callers that
        # pass datetime.now(timezone.utc).
        if not end_date:
            end_date = datetime.now(timezone.utc)
        if not start_date:
            start_date = end_date - timedelta(days=30)

        # Facility scoping (Epic 12 Phase 3.3): when both account_ids and
        # override_campaign_ids are set, the underlying mixins' AND-style
        # WHERE clauses would produce an empty intersection. Split into two
        # fetches and merge. When only override_campaign_ids is set (facility
        # owns no whole accounts), fold them into campaign_ids.
        if account_ids and override_campaign_ids:
            return self._fetch_meta_with_facility_or(
                account_ids=account_ids,
                override_campaign_ids=override_campaign_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=include_demographics,
                include_creatives=include_creatives,
                include_media=include_media,
                data_budget=data_budget,
            )
        if override_campaign_ids and not account_ids:
            campaign_ids = list({*(campaign_ids or []), *override_campaign_ids})

        # Cache key uses .date() (day-level granularity) so that repeated queries
        # within the same UTC day share a cache entry regardless of intra-day
        # microsecond differences in end_date.  include_media is included so a
        # request with media=True doesn't get a cache hit on a result that has no
        # media data.
        cache_key = make_cache_key(
            "meta_comprehensive",
            account_ids=account_ids,
            campaign_ids=campaign_ids,
            start_date=start_date.date(),
            end_date=end_date.date(),
            organization_id=self.organization_id,
            demographics=include_demographics,
            creatives=include_creatives,
            media=include_media,
        )
        cached = cache_get(cache_key)
        if cached is not None:
            logger.info("[Cache HIT] meta_comprehensive — returning cached result")
            return cached

        # Build budget if not provided
        if data_budget is None:
            data_budget = DataBudget.for_query(
                tables_needed=["meta_campaigns", "meta_ad_sets", "meta_ads",
                               "meta_daily_trends", "meta_demographics", "meta_creatives"],
            )

        logger.info(f"Fetching Meta data: accounts={account_ids}, campaigns={campaign_ids}, "
                    f"dates={start_date.date()} to {end_date.date()}")

        # Get budget-aware limits
        adset_limit = data_budget.get_row_limit('meta_ad_sets')
        ads_limit = data_budget.get_row_limit('meta_ads')
        creative_limit = data_budget.get_row_limit('meta_creatives')

        # Fetch data from each source
        accounts = self._fetch_account_summary(account_ids)
        campaigns = self._fetch_campaign_performance(account_ids, campaign_ids, start_date, end_date)
        ad_sets = self._fetch_adset_performance(account_ids, campaign_ids, start_date, end_date,
                                                limit=adset_limit)
        ads = self._fetch_ad_performance(account_ids, campaign_ids, start_date, end_date,
                                         limit=ads_limit)
        daily_trends = self._fetch_daily_trends(account_ids, campaign_ids, start_date, end_date)

        demographics = None
        if include_demographics:
            demographics = self._fetch_demographics(account_ids, campaign_ids, start_date, end_date)

        creatives = None
        if include_creatives:
            creatives = self._fetch_creative_performance(account_ids, campaign_ids, start_date, end_date,
                                                          limit=creative_limit)

        # Calculate summary
        summary = self._calculate_comprehensive_summary({
            "campaigns": campaigns,
            "ads": ads,
            "demographics": demographics
        })

        # Get data freshness info
        data_freshness = self._get_data_freshness(account_ids, start_date, end_date)

        # Record actuals and build truncation warnings
        data_budget.record_actual('meta_campaigns', len(campaigns))
        data_budget.record_actual('meta_ad_sets', len(ad_sets))
        data_budget.record_actual('meta_ads', len(ads))
        data_budget.record_actual('meta_daily_trends', len(daily_trends))
        if demographics:
            data_budget.record_actual('meta_demographics', len(demographics))
        if creatives:
            data_budget.record_actual('meta_creatives', len(creatives))
        data_budget.log_token_usage()

        # Check for truncation warnings
        data_warnings = data_budget.get_truncation_warnings()
        if len(ad_sets) >= adset_limit:
            data_warnings.append(f"Ad sets limited to top {adset_limit} by spend. Some ad sets may not be shown.")
        if len(ads) >= ads_limit:
            data_warnings.append(f"Ads limited to top {ads_limit} by spend. Some ads may not be shown.")
        if creatives and len(creatives) >= creative_limit:
            data_warnings.append(f"Creatives limited to top {creative_limit} by spend. Some creatives may not be shown.")

        # Tier 7 — pull change events when the parser flagged this query as
        # history-related ("why did", "what changed", "last week", actor name,
        # etc.). Off by default to keep the fast path cheap; the caller flips
        # `include_change_events=True` based on `MetaQueryParser.intents`.
        change_events_data: Optional[Dict[str, Any]] = None
        if include_change_events:
            try:
                change_events_data = self.fetch_change_events(
                    account_ids=account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(f"fetch_change_events failed (non-fatal): {e}")
                change_events_data = None

        result = {
            "accounts": accounts,
            "campaigns": campaigns,
            "ad_sets": ad_sets,
            "ads": ads,
            "daily_trends": daily_trends,
            "demographics": demographics or [],
            "creatives": creatives or [],
            "change_events": change_events_data,
            "date_range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
            "summary": summary,
            "data_freshness": data_freshness,
            "data_warnings": data_warnings if data_warnings else None,
            "data_sources": self._get_available_sources(
                accounts, campaigns, ad_sets, ads, daily_trends, demographics, creatives
            )
        }

        logger.info(f"Meta data fetch complete: {len(campaigns)} campaigns, {len(ads)} ads, "
                    f"{len(demographics or [])} demographic rows")

        # Store in cache
        cache_set(cache_key, result)

        return result

    def _fetch_meta_with_facility_or(
        self,
        *,
        account_ids: List[str],
        override_campaign_ids: List[str],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        include_demographics: bool,
        include_creatives: bool,
        include_media: bool,
        data_budget: Optional[DataBudget],
    ) -> Dict[str, Any]:
        """Merge two scope-restricted Meta fetches into OR semantics.

        Mirrors ``EnhancedDataFetcher._fetch_with_facility_or``. Run A
        scopes to default accounts; Run B scopes to override campaigns.
        Output is merged with list-concatenation (de-duped on identity
        fields) and dict-union (run A wins on collisions).
        """
        run_a = self.fetch_comprehensive_data(
            account_ids=account_ids,
            campaign_ids=campaign_ids,
            start_date=start_date,
            end_date=end_date,
            include_demographics=include_demographics,
            include_creatives=include_creatives,
            include_media=include_media,
            data_budget=data_budget,
            override_campaign_ids=None,
        )
        run_b = self.fetch_comprehensive_data(
            account_ids=None,
            campaign_ids=override_campaign_ids,
            start_date=start_date,
            end_date=end_date,
            include_demographics=include_demographics,
            include_creatives=include_creatives,
            include_media=include_media,
            data_budget=data_budget,
            override_campaign_ids=None,
        )
        merged = self._merge_meta_facility_runs(run_a, run_b)
        merged['summary'] = self._calculate_comprehensive_summary(merged)
        return merged

    @staticmethod
    def _merge_meta_facility_runs(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
        """De-dup list concat + dict union for Meta facility OR-merging."""
        identity_fields = (
            "campaign_id", "adset_id", "ad_id", "creative_id",
            "account_id", "id",
        )

        def _row_key(row):
            if not isinstance(row, dict):
                return id(row)
            return tuple(row.get(f) for f in identity_fields)

        merged: Dict[str, Any] = {}
        for k in set(a.keys()) | set(b.keys()):
            va = a.get(k)
            vb = b.get(k)
            if va is None:
                merged[k] = vb
            elif vb is None:
                merged[k] = va
            elif isinstance(va, list) and isinstance(vb, list):
                seen = set()
                out = []
                for row in [*va, *vb]:
                    rk = _row_key(row)
                    if rk in seen:
                        continue
                    seen.add(rk)
                    out.append(row)
                merged[k] = out
            elif isinstance(va, dict) and isinstance(vb, dict):
                combined = dict(vb)
                combined.update(va)
                merged[k] = combined
            else:
                merged[k] = va
        return merged

    # =========================================================================
    # FACADE-ONLY METHODS (not delegated to mixins)
    # =========================================================================

    def _fetch_demographics(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch demographic breakdown (age × gender) with lead counts and CPL.

        Single query pulls all raw rows including the actions JSONB column, then
        aggregates spend/impressions/clicks/leads in Python. This avoids the
        previous N+1 pattern (1 aggregate query + 1 extra query per age/gender
        segment) and correctly handles the LEAD_ACTION_TYPES priority chain via
        the shared _extract_leads_from_actions helper.
        """
        try:
            query = self.db.query(
                MetaAdsInsightsDemographics.age,
                MetaAdsInsightsDemographics.gender,
                MetaAdsInsightsDemographics.spend,
                MetaAdsInsightsDemographics.impressions,
                MetaAdsInsightsDemographics.clicks,
                MetaAdsInsightsDemographics.actions,
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.ad_id == MetaAdsInsightsDemographics.ad_id,
                    MetaAdsAd.organization_id == MetaAdsInsightsDemographics.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDemographics.date >= start_date.date(),
                    MetaAdsInsightsDemographics.date <= end_date.date()
                )
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsInsightsDemographics.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            raw_rows = query.all()

            # Aggregate per (age, gender) segment in Python — preserves
            # LEAD_ACTION_TYPES priority order so leads are never double-counted.
            segments: Dict[tuple, Dict] = defaultdict(
                lambda: {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0}
            )
            for row in raw_rows:
                key = (row.age, row.gender)
                segments[key]["spend"] += float(row.spend or 0)
                segments[key]["impressions"] += int(row.impressions or 0)
                segments[key]["clicks"] += int(row.clicks or 0)
                segments[key]["leads"] += self._extract_leads_from_actions(row.actions)

            # Build output sorted by spend descending (mirrors old ORDER BY)
            demographics = []
            for (age, gender), m in sorted(
                segments.items(), key=lambda x: x[1]["spend"], reverse=True
            ):
                spend = round(m["spend"], 2)
                impressions = m["impressions"]
                clicks = m["clicks"]
                leads = m["leads"]
                demographics.append({
                    "age": age,
                    "gender": gender,
                    "spend": spend,
                    "impressions": impressions,
                    "clicks": clicks,
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None,
                })

            return demographics
        except Exception as e:
            logger.error(f"Error fetching demographics: {e}")
            return []

    def _summarize_targeting(self, targeting: Optional[Dict]) -> str:
        """Create human-readable targeting summary from JSONB."""
        if not targeting:
            return "No targeting data"

        parts = []

        try:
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
                if interests:
                    parts.append(f"Interests: {', '.join(interests)}")
        except (TypeError, KeyError, AttributeError) as e:
            logger.warning(f"Error summarizing targeting: {e}")

        return " | ".join(parts) if parts else "Broad targeting"

    def _calculate_comprehensive_summary(self, data: Dict) -> Dict:
        """Calculate summary metrics across all data."""
        campaigns = data.get("campaigns", [])
        ads = data.get("ads", [])
        demographics = data.get("demographics", [])

        total_spend = sum(c.get("spend", 0) for c in campaigns)
        total_impressions = sum(c.get("impressions", 0) for c in campaigns)
        total_clicks = sum(c.get("clicks", 0) for c in campaigns)
        total_reach = sum(c.get("reach", 0) for c in campaigns)
        total_leads = sum(c.get("leads", 0) for c in campaigns)

        return {
            "total_spend": round(total_spend, 2),
            "total_impressions": total_impressions,
            "total_clicks": total_clicks,
            "total_reach": total_reach,
            "total_leads": total_leads,
            "overall_ctr": round((total_clicks / total_impressions * 100), 2) if total_impressions > 0 else 0,
            "overall_cpl": round(total_spend / total_leads, 2) if total_leads > 0 else None,
            "overall_cpm": round(total_spend / total_impressions * 1000, 2) if total_impressions > 0 else 0,
            "overall_frequency": round(total_impressions / total_reach, 2) if total_reach > 0 else 0,
            "campaign_count": len(campaigns),
            "ad_count": len(ads),
            "demographic_segments": len(demographics) if demographics else 0
        }

    def _fetch_video_performance(
        self,
        account_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        limit: int = 20,
    ) -> List[Dict]:
        """Aggregate video usage across ads/creatives with performance metrics."""
        try:
            query = self.db.query(
                MetaAdsVideo.video_id,
                MetaAdsVideo.title,
                MetaAdsVideo.duration_seconds,
                func.count(func.distinct(MetaAdsCreative.creative_id)).label("creative_count"),
                func.sum(MetaAdsInsightsDaily.spend).label("total_spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("total_impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("total_clicks"),
            ).join(
                MetaAdsCreative, and_(
                    MetaAdsCreative.video_id == MetaAdsVideo.video_id,
                    MetaAdsCreative.organization_id == MetaAdsVideo.organization_id,
                )
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.creative_id == MetaAdsCreative.creative_id,
                    MetaAdsAd.organization_id == MetaAdsCreative.organization_id,
                )
            ).join(
                MetaAdsInsightsDaily, and_(
                    MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
                    MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date(),
                )
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsVideo.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsVideo.account_id.in_(account_ids))

            query = query.group_by(
                MetaAdsVideo.video_id,
                MetaAdsVideo.title,
                MetaAdsVideo.duration_seconds,
            ).order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            rows = query.all()
            return [
                {
                    "video_id": row.video_id,
                    "title": row.title,
                    "duration_seconds": float(row.duration_seconds) if row.duration_seconds else None,
                    "creative_count": row.creative_count,
                    "spend": round(float(row.total_spend or 0), 2),
                    "impressions": int(row.total_impressions or 0),
                    "clicks": int(row.total_clicks or 0),
                    "ctr": round(int(row.total_clicks or 0) / int(row.total_impressions or 1) * 100, 2)
                        if int(row.total_impressions or 0) > 0 else 0,
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error fetching video performance: {e}")
            return []

    def _get_data_freshness(
        self,
        account_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, Any]:
        """
        Get data freshness information for transparency.

        Returns:
            Dict with sync timestamps and data coverage info
        """
        try:
            # Get the most recent data date and sync time
            query = self.db.query(
                func.max(MetaAdsInsightsDaily.date).label("latest_data_date"),
                func.max(MetaAdsInsightsDaily.created_at).label("latest_sync_time"),
                func.min(MetaAdsInsightsDaily.date).label("earliest_data_date")
            ).join(
                MetaAdsAd, and_(
                    MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id,
                    MetaAdsAd.organization_id == MetaAdsInsightsDaily.organization_id,
                )
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsInsightsDaily.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))

            result = query.first()

            if result and result.latest_sync_time:
                # Calculate data age
                from datetime import timezone
                sync_time = result.latest_sync_time
                if sync_time.tzinfo is None:
                    sync_time = sync_time.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                hours_old = (now - sync_time).total_seconds() / 3600

                return {
                    "latest_data_date": result.latest_data_date.isoformat() if result.latest_data_date else None,
                    "earliest_data_date": result.earliest_data_date.isoformat() if result.earliest_data_date else None,
                    "last_synced_at": result.latest_sync_time.isoformat() if result.latest_sync_time else None,
                    "data_age_hours": round(hours_old, 1),
                    "freshness_status": "fresh" if hours_old < 24 else ("stale" if hours_old < 72 else "very_stale"),
                    "freshness_warning": None if hours_old < 24 else f"Data is {round(hours_old / 24, 1)} days old"
                }
        except Exception as e:
            logger.warning(f"Error getting data freshness: {e}")

        return {
            "latest_data_date": None,
            "last_synced_at": None,
            "data_age_hours": None,
            "freshness_status": "unknown",
            "freshness_warning": "Unable to determine data freshness"
        }

    def _get_available_sources(self, *args) -> List[str]:
        """Determine which data sources returned data."""
        source_names = [
            "accounts", "campaigns", "ad_sets", "ads",
            "daily_trends", "demographics", "creatives"
        ]

        sources = []
        for i, result in enumerate(args):
            if result and len(result) > 0:
                if i < len(source_names):
                    sources.append(source_names[i])

        return sources
