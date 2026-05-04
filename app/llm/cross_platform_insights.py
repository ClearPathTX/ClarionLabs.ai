"""
Cross-Platform Insights Mixin

Provides cross-platform (Google Ads + Meta Ads) comparison and insight
generation methods for the InsightsGenerator class.
"""

import asyncio
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta, timezone
from loguru import logger

from app.llm.prompts import CROSS_PLATFORM_SYSTEM_PROMPT, build_context_prompt
from app.llm.smart_query_parser import ParsedQuery, DateRange
from app.llm.conversation_context import ConversationContext
from app.llm.facility_registry import FacilityRegistry
from app.llm.budget_optimizer import CrossPlatformBudgetOptimizer
from app.db.session import SessionLocal, activate_rls, _current_org_id as _org_id_var
from app.llm.meta_data_fetcher import MetaDataFetcher


class CrossPlatformInsightsMixin:
    """Mixin providing cross-platform insight generation for InsightsGenerator."""

    async def _run_meta_in_thread(self, method_name: str, **kwargs):
        """
        Run a synchronous MetaDataFetcher method in a thread pool with a fresh,
        RLS-activated session.

        Using asyncio.to_thread on self.meta_data_fetcher directly is unsafe because
        that fetcher shares the request-scoped SQLAlchemy Session with the async
        Google fetcher — two threads on the same Session is undefined behaviour.
        This helper gives the thread its own isolated Session, re-activates RLS
        using the ContextVar that asyncio.to_thread copies automatically.
        """
        org_id = _org_id_var.get()

        def _do():
            db = SessionLocal()
            try:
                if org_id:
                    activate_rls(db, org_id)
                fetcher = MetaDataFetcher(db)
                return getattr(fetcher, method_name)(**kwargs)
            finally:
                db.close()

        return await asyncio.to_thread(_do)

    async def generate_cross_platform_insight(
        self,
        user_message: str,
        facility_names: Optional[List[str]] = None,
        meta_account_ids: Optional[List[str]] = None,
        google_campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_demographics: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate cross-platform insights comparing Google Ads and Meta Ads.

        This method fetches data from both platforms and provides comparative analysis
        with proper attribution window disclaimers.

        Args:
            user_message: User's question about cross-platform comparison
            facility_names: Facility names to match to both platforms
            meta_account_ids: Explicit Meta ad account IDs
            google_campaign_ids: Explicit Google campaign IDs
            days: Number of days of historical data (default 30)
            include_demographics: Include Meta demographic breakdown
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with cross-platform insight and comparison data
        """
        try:
            logger.info(f"Generating cross-platform insight: facilities={facility_names}, "
                       f"meta_accounts={meta_account_ids}, google_campaigns={google_campaign_ids}, days={days}")

            # 1. Extract facility names from query text
            detected_facilities = self._registry.find_facilities_in_text(user_message)

            # Use facility names from parameter or detected from query
            facilities = facility_names or detected_facilities

            # 2. Match facilities to both platforms
            matched_meta = []
            matched_google = []

            if facilities:
                matched_meta = self.facility_matcher.match_meta_accounts(facilities)
                matched_google = self.facility_matcher.match_facilities(facilities)
                logger.info(f"Matched {len(matched_meta)} Meta accounts, {len(matched_google)} Google campaigns")

            # Use explicit IDs if provided, otherwise use matched
            # If no facilities specified and no explicit IDs, set to None to fetch ALL data
            final_meta_ids = meta_account_ids or ([m["account_id"] for m in matched_meta] if matched_meta else None)
            final_google_ids = google_campaign_ids or ([c["campaign_id"] for c in matched_google] if matched_google else None)

            # Early return: cross-platform comparison requires both platforms to be connected.
            # Check using the org-scoped accounts known to the facility matcher.
            # Skip this check if explicit IDs were passed in — caller already knows what they want.
            if not meta_account_ids and not google_campaign_ids:
                all_meta = self.facility_matcher.get_all_meta_accounts()
                all_google = self.facility_matcher.get_available_google_accounts()
                has_meta = bool(all_meta)
                has_google = bool(all_google)
                if not has_meta or not has_google:
                    missing = "Meta Ads" if not has_meta else "Google Ads"
                    present = "Google Ads" if not has_meta else "Meta Ads"
                    logger.info(f"[cross-platform] Single-platform org: has {present}, missing {missing}")
                    return {
                        "response": (
                            f"Cross-platform comparison requires both Google Ads and Meta Ads to be connected. "
                            f"Your organization currently only has {present} configured. "
                            f"Would you like a {present}-only analysis instead?"
                        ),
                        "needs_clarification": False,
                        "data_summary": None,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }

            # Log whether we're fetching all data or filtered data
            if final_google_ids is None:
                logger.info("No specific campaigns requested - will fetch ALL Google Ads campaigns")
            if final_meta_ids is None:
                logger.info("No specific Meta accounts requested - will fetch ALL Meta accounts")

            # 3. Calculate date range
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=days)

            # 4. Fetch data from both platforms in parallel
            fetch_meta = final_meta_ids is not None or not facilities

            async def _fetch_meta():
                if not fetch_meta:
                    logger.warning("No Meta account IDs available for comparison")
                    return None
                result = await self._run_meta_in_thread(
                    "fetch_comprehensive_data",
                    account_ids=final_meta_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=include_demographics,
                    include_creatives=False,
                )
                logger.info(f"Meta data fetched: {len(result.get('campaigns', []))} campaigns")
                return result

            async def _fetch_google():
                # Pull conversions alongside performance so cross-platform CPL
                # can use the category-filtered lead count (PR #183 §3.1)
                # instead of raw all-category total_conversions.
                result = await self.data_fetcher.fetch_comprehensive_data(
                    campaign_ids=final_google_ids,
                    start_date=start_date.date(),
                    end_date=end_date.date(),
                    metrics_focus=['performance', 'conversions'],
                )
                logger.info(f"Google data fetched: {len(result.get('campaign_performance', []))} campaigns")
                return result

            meta_data, google_data = await asyncio.gather(_fetch_meta(), _fetch_google())

            # 4a. Fetch GA4 website analytics for cross-platform context
            ga4_data = None
            try:
                ga4_data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
                    customer_ids=final_google_ids if final_google_ids else None,
                    start_date=start_date.date() if hasattr(start_date, 'date') else start_date,
                    end_date=end_date.date() if hasattr(end_date, 'date') else end_date,
                    tables_needed=["summary", "landing_pages", "traffic_sources"],
                )
                if ga4_data:
                    logger.info(f"GA4 data fetched for cross-platform: {list(ga4_data.keys())}")
            except Exception as e:
                logger.warning(f"GA4 fetch failed for cross-platform (non-fatal): {e}")

            # 4b. Fetch full funnels for both platforms if query mentions funnel terms
            query_lower = user_message.lower()
            context_full_funnel = None
            context_budget_optimization = None
            funnel_terms = {'funnel', 'pipeline', 'attribution', 'spend to admit',
                            'end to end', 'cost per stage', 'cost per admit', 'stages'}
            if any(term in query_lower for term in funnel_terms):
                google_funnel_result, meta_funnel_result = await asyncio.gather(
                    self.data_fetcher.fetch_full_funnel(
                        campaign_ids=final_google_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date(),
                    ),
                    self._run_meta_in_thread(
                        "fetch_full_funnel",
                        account_ids=final_meta_ids,
                        campaign_ids=None,
                        start_date=start_date,
                        end_date=end_date,
                    ),
                    return_exceptions=True,
                )

                full_funnel = {}
                if isinstance(google_funnel_result, Exception):
                    logger.warning(f"Could not fetch Google funnel: {google_funnel_result}")
                elif google_funnel_result:
                    full_funnel["google"] = google_funnel_result

                if isinstance(meta_funnel_result, Exception):
                    logger.warning(f"Could not fetch Meta funnel: {meta_funnel_result}")
                elif meta_funnel_result:
                    full_funnel["meta"] = meta_funnel_result

                if full_funnel:
                    context_full_funnel = full_funnel

            # 4c. Budget optimization if query mentions budget/allocate terms
            budget_terms = {'budget', 'allocat', 'split', 'how much', 'spend between',
                            'rebalance', 'redistribute'}
            if any(term in query_lower for term in budget_terms):
                try:
                    g_funnel = context_full_funnel.get("google") if context_full_funnel else None
                    m_funnel = context_full_funnel.get("meta") if context_full_funnel else None

                    # If funnels not already fetched, fetch them in parallel now
                    if not g_funnel or not m_funnel:
                        fetch_tasks = [
                            self.data_fetcher.fetch_full_funnel(
                                campaign_ids=final_google_ids,
                                start_date=start_date.date(),
                                end_date=end_date.date(),
                            ) if not g_funnel else asyncio.sleep(0, result=g_funnel),
                            self._run_meta_in_thread(
                                "fetch_full_funnel",
                                account_ids=final_meta_ids,
                                start_date=start_date,
                                end_date=end_date,
                            ) if not m_funnel else asyncio.sleep(0, result=m_funnel),
                        ]
                        g_funnel, m_funnel = await asyncio.gather(*fetch_tasks, return_exceptions=True)
                        if isinstance(g_funnel, Exception):
                            logger.warning(f"Budget opt: could not fetch Google funnel: {g_funnel}")
                            g_funnel = None
                        if isinstance(m_funnel, Exception):
                            logger.warning(f"Budget opt: could not fetch Meta funnel: {m_funnel}")
                            m_funnel = None

                    budget_rec = self.budget_optimizer.recommend_allocation(
                        google_funnel=g_funnel,
                        meta_funnel=m_funnel,
                    )
                    if budget_rec:
                        context_budget_optimization = budget_rec
                except Exception as e:
                    logger.warning(f"Could not generate budget optimization: {e}")

            # 5. Build unified comparison context
            comparison_summary = self._build_cross_platform_comparison(
                meta_data=meta_data,
                google_data=google_data,
                days=days,
                ga4_data=ga4_data,
            )

            context = {
                "cross_platform_comparison": comparison_summary,
                "meta_data": meta_data,
                "google_data": google_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facilities,
                    "matched_meta_accounts": [
                        {"name": m.get("name"), "account_id": m.get("account_id"), "confidence": m.get("confidence")}
                        for m in matched_meta
                    ] if matched_meta else [],
                    "matched_google_campaigns": [
                        {"name": c.get("campaign_name"), "campaign_id": c.get("campaign_id"), "confidence": c.get("confidence")}
                        for c in matched_google
                    ] if matched_google else [],
                    "date_range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
                    "days_analyzed": days
                },
                "attribution_disclaimer": {
                    "google": "30-day click attribution window",
                    "meta": "7-day click / 1-day view attribution window",
                    "note": "Direct CPL/CPA comparisons should account for different attribution models"
                }
            }

            # Merge GA4 data into context so _format_message_with_context renders it
            if ga4_data:
                context.update(ga4_data)

            if context_full_funnel:
                context["full_funnel"] = context_full_funnel
            if context_budget_optimization:
                context["budget_optimization"] = context_budget_optimization

            # 6. Enhanced system prompt with comparison context
            enhanced_prompt = f"""{CROSS_PLATFORM_SYSTEM_PROMPT}

## Current Query Context:
- Facilities analyzed: {', '.join(facilities) if facilities else 'All available'}
- Date range: Last {days} days ({start_date.date()} to {end_date.date()})
- Meta accounts: {len(final_meta_ids) if final_meta_ids else 'All'} accounts
- Google campaigns: {len(final_google_ids) if final_google_ids else 'All'} campaigns

## Data Available:
- Meta Ads: {'✅ Available' if meta_data else '❌ Not available'}
- Google Ads: {'✅ Available' if google_data else '❌ Not available'}
- GA4 Website Analytics: {'✅ Available (sessions, bounce rate, engagement)' if ga4_data else '❌ Not available'}

## CRITICAL COMPARISON RULES:
1. ALWAYS mention attribution window differences when comparing CPL/CPA
2. Meta's shorter attribution window typically shows LOWER lead counts
3. Google's intent-based model typically has HIGHER conversion intent
4. Compare cost efficiency within context of lead quality
5. Include a unified metrics table with side-by-side comparison
6. When GA4 data is available, correlate ad spend with website engagement (bounce rate, session duration, engagement rate)
"""

            # 7. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/cross-platform",
                user_id=user_id,
                organization_id=organization_id,
                request_type="cross_platform_insight",
                extra_data={"facilities": facilities, "days": days}
            )

            # 8. Build response summary
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "platforms_compared": {
                    "meta": {
                        "available": meta_data is not None,
                        "accounts": len(final_meta_ids) if final_meta_ids else "All",
                        "campaigns": len(meta_data.get("campaigns", [])) if meta_data else 0,
                        "total_spend": meta_data.get("summary", {}).get("total_spend", 0) if meta_data else 0,
                        "total_leads": meta_data.get("summary", {}).get("total_leads", 0) if meta_data else 0
                    },
                    "google": {
                        "available": google_data is not None,
                        "campaigns": len(final_google_ids) if final_google_ids else "All",
                        "total_spend": google_data.get("summary", {}).get("total_cost", 0) if google_data else 0,
                        "total_conversions": google_data.get("summary", {}).get("total_conversions", 0) if google_data else 0
                    }
                },
                "comparison_summary": comparison_summary,
                "facilities_analyzed": facilities
            }

            return {
                "response": response,
                "data_summary": data_summary,
                "attribution_disclaimer": {
                    "google": "30-day click attribution window",
                    "meta": "7-day click / 1-day view attribution window",
                    "note": "Direct CPL/CPA comparisons are not apples-to-apples. Google captures conversions up to 30 days after a click; Meta only captures up to 7 days (click) or 1 day (view). Meta's numbers will typically appear lower as a result."
                },
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating cross-platform insight: {str(e)}")
            raise

    def _build_cross_platform_comparison(
        self,
        meta_data: Optional[Dict],
        google_data: Optional[Dict],
        days: int,
        ga4_data: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Build a unified comparison summary between platforms.

        Returns structured comparison data for Claude to analyze.
        """
        comparison = {
            "platforms_available": [],
            "unified_metrics": {},
            "meta_summary": None,
            "google_summary": None,
            "performance_indicators": {}
        }

        # Meta summary
        if meta_data and meta_data.get("summary"):
            meta_summary = meta_data["summary"]
            comparison["platforms_available"].append("Meta (Facebook/Instagram)")
            comparison["meta_summary"] = {
                "spend": meta_summary.get("total_spend", 0),
                "leads": meta_summary.get("total_leads", 0),
                "impressions": meta_summary.get("total_impressions", 0),
                "clicks": meta_summary.get("total_clicks", 0),
                "reach": meta_summary.get("total_reach", 0),
                "cpl": meta_summary.get("overall_cpl"),
                "ctr": meta_summary.get("overall_ctr", 0),
                "cpm": meta_summary.get("overall_cpm", 0),
                "frequency": meta_summary.get("overall_frequency", 0),
                "attribution_window": "7-day click / 1-day view"
            }

        # Google summary
        if google_data and google_data.get("summary"):
            google_summary = google_data["summary"]
            comparison["platforms_available"].append("Google Ads")
            # "leads" comes from conversion_actions filtered by category
            # (PR #183 §3.1 — previously defaulted to PHONE_CALL_LEAD only).
            # Falls back to total_conversions when conversion_actions isn't
            # fetched or returns no categorized rows.
            google_leads = google_summary.get("total_leads")
            if google_leads is None:
                google_leads = google_summary.get("total_conversions", 0)
            google_cpl = google_summary.get("overall_cpl")
            comparison["google_summary"] = {
                "spend": google_summary.get("total_cost", 0),
                "conversions": google_summary.get("total_conversions", 0),
                "leads": google_leads,
                "leads_by_category": google_summary.get("leads_by_category"),
                "lead_action_categories": google_summary.get("lead_action_categories"),
                "impressions": google_summary.get("total_impressions", 0),
                "clicks": google_summary.get("total_clicks", 0),
                "cpa": google_summary.get("overall_cpa"),
                "cpl": google_cpl,
                "ctr": google_summary.get("overall_ctr", 0),
                "roas": google_summary.get("overall_roas", 0),
                "attribution_window": "30-day click"
            }

        # Unified metrics (when both available)
        if comparison["meta_summary"] and comparison["google_summary"]:
            meta = comparison["meta_summary"]
            google = comparison["google_summary"]

            total_spend = meta["spend"] + google["spend"]
            # Prefer category-filtered Google lead count over raw total_conversions
            # (PR #183 §3.1). Falls through to conversions when no conversion_actions
            # data is available (e.g., account-level lead-action rows missing).
            google_leads = google.get("leads") or google.get("conversions", 0) or 0
            meta_leads = meta.get("leads", 0) or 0
            total_leads_conversions = meta_leads + google_leads

            comparison["unified_metrics"] = {
                "total_combined_spend": round(total_spend, 2),
                "total_combined_actions": total_leads_conversions,  # Meta leads + Google leads (category-filtered)
                "spend_allocation": {
                    "meta_percent": round((meta["spend"] / total_spend * 100), 1) if total_spend > 0 else 0,
                    "google_percent": round((google["spend"] / total_spend * 100), 1) if total_spend > 0 else 0
                },
                "action_allocation": {
                    "meta_percent": round((meta_leads / total_leads_conversions * 100), 1) if total_leads_conversions > 0 else 0,
                    "google_percent": round((google_leads / total_leads_conversions * 100), 1) if total_leads_conversions > 0 else 0
                }
            }

            # Performance indicators — compare Meta CPL to Google CPL when available,
            # falling back to CPA (all-conversion) when lead-action data is missing.
            meta_cpl = meta.get("cpl") or 0
            google_cpl = google.get("cpl") or 0
            google_cpa = google.get("cpa") or 0

            if meta_cpl and google_cpl:
                comparison["performance_indicators"]["cpl_comparison"] = {
                    "meta_cpl": meta_cpl,
                    "google_cpl": google_cpl,
                    "difference_percent": round(((meta_cpl - google_cpl) / google_cpl * 100), 1) if google_cpl > 0 else 0,
                    "note": (
                        "Google CPL is based on conversion-action categories "
                        f"{google.get('lead_action_categories') or ['PHONE_CALL_LEAD','SUBMIT_LEAD_FORM']}. "
                        "Attribution windows differ - Meta (7d click/1d view) vs Google (30d click)."
                    )
                }
            elif meta_cpl and google_cpa:
                # Fallback: Meta CPL vs Google CPA (all conversions)
                comparison["performance_indicators"]["cpl_cpa_comparison"] = {
                    "meta_cpl": meta_cpl,
                    "google_cpa": google_cpa,
                    "difference_percent": round(((meta_cpl - google_cpa) / google_cpa * 100), 1) if google_cpa > 0 else 0,
                    "note": (
                        "Google CPA uses all conversion categories (fallback — no "
                        "categorized lead conversions were available). "
                        "Attribution windows differ - Meta (7d click/1d view) vs Google (30d click)."
                    )
                }

            # CTR comparison
            comparison["performance_indicators"]["ctr_comparison"] = {
                "meta_ctr": meta.get("ctr", 0),
                "google_ctr": google.get("ctr", 0),
                "note": "CTR comparison is more directly comparable between platforms"
            }

        # GA4 website metrics (correlate ad spend with website behavior)
        if ga4_data:
            comparison["platforms_available"].append("GA4 Website Analytics")
            ga4_summary_rows = ga4_data.get("ga4_summary", [])
            if ga4_summary_rows and isinstance(ga4_summary_rows, list):
                total_sessions = sum(r.get("total_sessions", 0) for r in ga4_summary_rows)
                total_users = sum(r.get("active_users", 0) for r in ga4_summary_rows)
                total_conversions = sum(r.get("total_conversions", 0) for r in ga4_summary_rows)
                avg_engagement = sum(r.get("engagement_rate", 0) for r in ga4_summary_rows) / len(ga4_summary_rows)
                avg_bounce = sum(r.get("bounce_rate", 0) for r in ga4_summary_rows) / len(ga4_summary_rows)
                avg_duration = sum(r.get("avg_session_duration", 0) for r in ga4_summary_rows) / len(ga4_summary_rows)

                comparison["ga4_website_metrics"] = {
                    "total_sessions": total_sessions,
                    "active_users": total_users,
                    "engagement_rate": round(avg_engagement, 1),
                    "bounce_rate": round(avg_bounce, 1),
                    "avg_session_duration": round(avg_duration, 1),
                    "total_conversions": total_conversions,
                    "note": "Website-level metrics from GA4 — use to evaluate landing page quality across platforms"
                }

        return comparison
