"""
Meta Insights Mixin

Domain-specific mixin for Meta (Facebook/Instagram) Ads insight generation.
Extracted from InsightsGenerator as part of the modular refactor.
"""

from typing import Optional, Dict, Any, List
import json
import re
from loguru import logger
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.llm.prompts import (
    META_ANALYST_SYSTEM_PROMPT,
    CROSS_PLATFORM_SYSTEM_PROMPT,
    build_context_prompt
)
from app.llm.meta_query_parser import MetaQueryParser, Platform
from app.llm.smart_query_parser import SmartQueryParser, ParsedQuery, DateRange
from app.llm.conversation_context import (
    ConversationContext, ConversationContextExtractor,
    detect_response_style, is_conversational_query,
    is_general_conversational_followup,
)
from app.llm.facility_registry import FacilityRegistry
from app.llm.proven_patterns import fetch_proven_patterns, format_patterns_for_prompt
from app.llm.tracer import llm_tracer, StatusCode, Status
from opentelemetry import context as otel_context, trace as otel_trace


def _query_names_different_facility(query: str, own_account_name: str) -> bool:
    """Return True if the query appears to reference a specific facility that is NOT
    the org's own account. Used to block auto-resolve for cross-org queries.

    Heuristics checked (in order):
    1. Possessive pattern: "Forward Recovery's" — if the named entity doesn't match
       the org's own account name, it's a cross-org query.
    2. Multi-word proper noun phrase: "Quest Behavioral Health performance" — two+
       capitalised words that don't appear in the org's account name.
    """
    own_lower = own_account_name.lower()

    # 1. Possessive: "SomeName's ..."
    # Skip contractions like "What's", "How's", "That's" — these are question/common words,
    # not proper-noun possessives.
    possessive_skip = {"what", "how", "that", "it", "he", "she", "they", "who", "there",
                       "here", "my", "your", "our", "their", "its"}
    for match in re.finditer(r"([A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+){0,4})'s", query):
        named = match.group(1).lower()
        if named in possessive_skip:
            continue
        if own_lower not in named and named not in own_lower:
            return True

    # 2. Multi-word proper noun phrase (≥2 capitalised words, not possessive)
    # Strip leading skip words so sentence-initial verbs ("Show", "Tell") don't absorb
    # the facility name into the match and cause the whole phrase to be skipped.
    skip = {"january", "february", "march", "april", "june", "july", "august",
            "september", "october", "november", "december", "monday", "tuesday",
            "wednesday", "thursday", "friday", "saturday", "sunday",
            "last", "this", "next", "show", "tell", "give", "get",
            "what", "which", "how", "does", "do", "can", "is", "are",
            # Ad platforms / products — never a facility name
            "google", "meta", "facebook", "instagram", "youtube", "bing",
            "tiktok", "linkedin", "twitter", "ads", "adwords",
            # Common account/query terms
            "id", "customer", "account", "campaign", "keyword", "report",
            # Ad structure terms — never a facility name
            "ad", "group", "adgroup", "adset", "creative", "headline",
            "description", "sitelink", "extension", "bidding", "targeting"}
    for match in re.finditer(r"\b([A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+){1,4})\b", query):
        words = match.group(1).split()
        # Drop leading skip words (e.g. "Show" in "Show Golden Road Recovery")
        while words and words[0].lower() in skip:
            words = words[1:]
        if len(words) < 2:
            continue
        phrase = " ".join(words).lower()
        # Also skip if any remaining word is a skip word
        if any(w in skip for w in phrase.split()):
            continue
        if own_lower not in phrase and phrase not in own_lower:
            return True

    return False


def _fetch_recent_anomalies(
    db: Session,
    account_ids: Optional[List[str]] = None,
    days_back: int = 7,
) -> tuple:
    """
    Fetch recent anomaly detection results for Meta Ads accounts.

    Returns:
        (anomaly_data, model_available) where:
        - anomaly_data: compact summary dict for Claude context, or None if no anomalies found
        - model_available: False if the model is not trained/installed, True otherwise
    """
    try:
        from app.ml.meta_anomaly_detection import MetaAnomalyDetector, MetaAnomalyAnalyzer

        detector = MetaAnomalyDetector()
        try:
            detector.load()
        except FileNotFoundError:
            logger.warning("Anomaly detection model not trained — users will not receive anomaly analysis")
            return None, False

        analyzer = MetaAnomalyAnalyzer(db, detector)

        all_anomalies = []
        for account_id in (account_ids or []):
            try:
                result = analyzer.analyze_account_anomalies(
                    account_id=account_id,
                    lookback_days=days_back,
                )
                if result.get("status") == "success":
                    summary = result.get("summary", {})
                    if summary.get("anomaly_days", 0) > 0:
                        # Include only the most important anomalies
                        recent = result.get("recent_anomalies", [])[:3]
                        all_anomalies.append({
                            "account_id": account_id,
                            "anomaly_days": summary["anomaly_days"],
                            "total_days": summary["total_days_analyzed"],
                            "critical_count": summary.get("critical_anomalies", 0),
                            "high_count": summary.get("high_anomalies", 0),
                            "recent": [
                                {
                                    "date": a.get("date"),
                                    "severity": a.get("severity"),
                                    "metrics": [
                                        f"{m['metric']}: {m['direction']} ({m['z_score']:.1f} std devs)"
                                        for m in a.get("anomalous_metrics", [])[:3]
                                    ],
                                }
                                for a in recent
                            ],
                            "today_status": result.get("today_status", {}),
                        })
            except Exception as e:
                logger.warning(f"Anomaly check failed for account {account_id}: {e}")

        if not all_anomalies:
            return None, True

        return {"anomalies": all_anomalies}, True

    except ImportError:
        logger.warning("Meta anomaly detection module not available — users will not receive anomaly analysis")
        return None, False
    except Exception as e:
        logger.warning(f"Anomaly detection error: {e}")
        return None, True


def _format_anomalies_for_prompt(anomaly_data: Dict[str, Any]) -> str:
    """Format detected anomalies into a prompt section for Claude."""
    if not anomaly_data or not anomaly_data.get("anomalies"):
        return ""

    parts = ["\n## Detected Anomalies (Last 7 Days)"]
    parts.append("The anomaly detection system (Isolation Forest) flagged the following:\n")

    for acct in anomaly_data["anomalies"]:
        parts.append(f"**Account {acct['account_id']}:** "
                     f"{acct['anomaly_days']}/{acct['total_days']} anomalous days "
                     f"({acct['critical_count']} critical, {acct['high_count']} high)")

        for a in acct.get("recent", []):
            metrics_str = ", ".join(a.get("metrics", []))
            parts.append(f"  - {a['date']} [{a['severity']}]: {metrics_str}")

        today = acct.get("today_status", {})
        if today.get("is_anomaly"):
            parts.append(f"  - **TODAY is anomalous** ({today.get('severity', 'unknown')} severity)")

    parts.append("")
    parts.append("If relevant to the user's question, mention these anomalies and their potential impact.")
    parts.append("Do NOT repeat anomaly information that was already discussed in previous turns.\n")

    return "\n".join(parts)


class MetaInsightsMixin:
    """Mixin providing Meta (Facebook/Instagram) Ads insight generation methods."""

    async def generate_meta_insight(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate AI insights for Meta (Facebook/Instagram) Ads data.

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        _req_span = None
        _req_token = None
        try:
            _req_span = llm_tracer.start_span(
                "llm.request",
                attributes={
                    "llm.platform": "meta",
                    "llm.request_type": "meta_insight",
                    "llm.user_id": str(user_id) if user_id else "",
                }
            )
            _req_token = otel_context.attach(otel_trace.set_span_in_context(_req_span))
            logger.info(f"Generating Meta insight: accounts={account_ids}, campaigns={campaign_ids}, "
                       f"days={days}, include_creatives={include_creatives}, compare_google={compare_with_google}")

            # 1. Parse the query to extract context
            # Use org-scoped registry to avoid exposing other orgs' facility names
            _org_registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            facility_names = _org_registry.find_facilities_in_text(user_message)
            meta_context = self.meta_query_parser.extract_meta_context(user_message)

            logger.info(f"Query parsed: platform={meta_context.platform}, "
                       f"demographics={meta_context.demographic_breakdown_requested}, "
                       f"creatives={meta_context.creative_analysis_requested}")

            # 2. If no account IDs provided, try to match from facilities in query
            if not account_ids and facility_names:
                matched = self.facility_matcher.match_meta_accounts(facility_names)
                account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched Meta accounts from facilities: {account_ids}")

            # 3. Calculate date range
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=days)

            # 4. Fetch Meta data
            with llm_tracer.start_as_current_span("llm.fetch_data") as fetch_span:
                fetch_span.set_attribute("llm.platform", "meta")
                fetch_span.set_attribute("llm.date_range_days", days)
                fetch_span.set_attribute("llm.account_ids_count",
                                         len(account_ids) if account_ids else 0)
                meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                    account_ids=account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=meta_context.demographic_breakdown_requested,
                    include_creatives=include_creatives or meta_context.creative_analysis_requested,
                    include_change_events=meta_context.change_history_requested,
                )
                fetch_span.set_attribute("llm.campaigns_fetched",
                                         len(meta_data.get("campaigns", [])))
                fetch_span.set_attribute("llm.ads_fetched",
                                         len(meta_data.get("ads", [])))

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads, "
                       f"{len(meta_data.get('demographics', []))} demographic rows")

            # 5. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or meta_context.platform == Platform.BOTH:
                google_campaigns = self.facility_matcher.match_facilities(facility_names)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison: {len(google_campaigns)} campaigns")

            # 6. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facility_names,
                    "platform": meta_context.platform.value,
                    "demographics_requested": meta_context.demographic_breakdown_requested,
                    "creative_analysis_requested": meta_context.creative_analysis_requested
                }
            }

            if google_data:
                context["google_data"] = google_data

            # Wire Meta data_warnings into Claude's context as data_truncation_notes
            _meta_warnings_ns = meta_data.get("data_warnings") or []
            if _meta_warnings_ns:
                context["data_truncation_notes"] = _meta_warnings_ns

            # 7. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
                logger.info("Using cross-platform system prompt")
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT
                logger.info("Using Meta analyst system prompt")

            # Tier 7 — when the parser flagged a change-history query, splice
            # the rendered change-events section into the system prompt so
            # Claude is biased to use it. The structured data is also in
            # context_data so Claude can quote specific events.
            change_events_data = meta_data.get("change_events") if isinstance(meta_data, dict) else None
            if change_events_data and change_events_data.get("prompt_section"):
                system_prompt = system_prompt + "\n\n" + change_events_data["prompt_section"]
                logger.info(
                    f"Spliced change-events prompt section: "
                    f"{change_events_data['summary']['events_returned']} events"
                )

            # 8. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights",
                user_id=user_id,
                organization_id=organization_id,
                request_type="meta_insight",
                extra_data={"account_ids": account_ids, "days": days}
            )

            # 9. Build response summary
            _meta_campaigns = meta_data.get("campaigns", [])
            _meta_summary = meta_data.get("summary", {})
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(_meta_campaigns),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "data_sources": meta_data.get("data_sources", []),
                "summary_metrics": _meta_summary,
                "confidence_score": self._calculate_confidence_score(
                    data_points=len(meta_data.get("ads", [])) or len(_meta_campaigns),
                    campaigns_analyzed=len(_meta_campaigns),
                    days=days,
                    has_cost_data=bool(_meta_summary.get("total_spend") or _meta_summary.get("total_cost")),
                    has_conversion_data=bool(_meta_summary.get("total_leads") or _meta_summary.get("total_conversions")),
                ),
                "anomaly_detection_available": False,
                "anomaly_detection_warning": "Anomaly detection is only available via the smart insight endpoint.",
            }

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
            logger.error(f"Error generating Meta insight: {str(e)}")
            raise
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

    async def stream_meta_insight(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ):
        """
        Stream AI insights for Meta (Facebook/Instagram) Ads data.

        Uses Server-Sent Events (SSE) format to stream response chunks in real-time.

        SSE Event Types:
        - data_summary: Initial data summary (JSON)
        - content: Streaming text chunks from Claude
        - done: Completion signal

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context

        Yields:
            SSE-formatted strings (event: type\\ndata: content\\n\\n)
        """
        try:
            logger.info(f"Streaming Meta insight: accounts={account_ids}, campaigns={campaign_ids}, "
                       f"days={days}, include_creatives={include_creatives}, compare_google={compare_with_google}")

            # 1. Extract facility names using org-scoped registry
            _org_registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            facility_names = _org_registry.find_facilities_in_text(user_message)
            meta_context = self.meta_query_parser.extract_meta_context(user_message)

            # 2. If no account IDs provided, try to match from facilities in query
            if not account_ids and facility_names:
                matched = self.facility_matcher.match_meta_accounts(facility_names)
                account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched Meta accounts from facilities: {account_ids}")

            # 3. Calculate date range
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=days)

            # 4. Fetch Meta data
            meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                account_ids=account_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=meta_context.demographic_breakdown_requested,
                include_creatives=include_creatives or meta_context.creative_analysis_requested
            )

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads")

            # 5. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or meta_context.platform == Platform.BOTH:
                google_campaigns = self.facility_matcher.match_facilities(facility_names)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison: {len(google_campaigns)} campaigns")

            # 6. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facility_names,
                    "platform": meta_context.platform.value,
                    "demographics_requested": meta_context.demographic_breakdown_requested,
                    "creative_analysis_requested": meta_context.creative_analysis_requested
                }
            }

            if google_data:
                context["google_data"] = google_data

            # Wire Meta data_warnings into Claude's context as data_truncation_notes
            _meta_warnings = meta_data.get("data_warnings") or []
            if _meta_warnings:
                context["data_truncation_notes"] = _meta_warnings
                logger.info(f"[DataBudget] {len(_meta_warnings)} Meta truncation warning(s) injected into stream context")

            # 7. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT

            # 8. Build data summary and yield it first
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(meta_data.get("campaigns", [])),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "summary_metrics": meta_data.get("summary", {}),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "anomaly_detection_available": False,
                "anomaly_detection_warning": "Anomaly detection is only available via the smart insight endpoint.",
            }

            # Yield data summary as first SSE event
            yield f"event: data_summary\ndata: {json.dumps(data_summary)}\n\n"

            # 9. Stream insight using Claude
            logger.info("Starting Claude streaming response")
            async for chunk in self.claude_service.stream_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights/stream",
                user_id=user_id,
                organization_id=organization_id,
                request_type="meta_insight_stream",
                extra_data={"account_ids": account_ids, "days": days}
            ):
                # Yield each text chunk as SSE content event
                yield f"event: content\ndata: {json.dumps({'text': chunk})}\n\n"

            # 10. Yield completion signal
            yield f"event: done\ndata: {json.dumps({'status': 'complete'})}\n\n"
            logger.info("Streaming Meta insight completed")

        except Exception as e:
            logger.error(f"Error streaming Meta insight: {str(e)}")
            # Yield error event
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
            raise

    async def generate_meta_insight_smart(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        include_demographics: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
    ) -> Dict[str, Any]:
        """
        Generate AI insights for Meta Ads with smart parsing and clarification support.

        This is the enhanced version that uses Claude for query parsing,
        supports follow-up queries with conversation context, and can request
        clarification when the query is ambiguous.

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            include_demographics: Whether to include demographic breakdown
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context
            clarification_response: User's response to a clarification request

        Returns:
            Dictionary with insight response, clarification request, or error
        """
        _req_span = None
        _req_token = None
        try:
            _req_span = llm_tracer.start_span(
                "llm.request",
                attributes={
                    "llm.platform": "meta",
                    "llm.request_type": "meta_insight_smart",
                    "llm.user_id": str(user_id) if user_id else "",
                }
            )
            _req_token = otel_context.attach(otel_trace.set_span_in_context(_req_span))
            logger.info(f"Smart Meta insight: query='{user_message[:50]}...'")

            # 1. Get available Meta accounts for parsing context.
            # Per-org registry returns only this org's linked accounts — no cross-tenant leakage.
            from app.llm.facility_registry import Platform as RegistryPlatform
            _org_registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            available_accounts = _org_registry.get_available_accounts_for_parser(RegistryPlatform.META)
            logger.info(f"[org-scope] Org {organization_id}: {len(available_accounts)} Meta accounts visible")
            # Distinct facility names — used for auto-resolve logic (one facility = no ambiguity,
            # even if that facility has multiple ad accounts under it).
            _distinct_facility_names = {acc["name"] for acc in available_accounts}

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Handle clarification response if provided
            # When user responds to a clarification, build ParsedQuery directly from their
            # selection instead of re-parsing the original ambiguous query (which would
            # just trigger clarification again — the infinite loop bug).
            parsed = None
            if clarification_response:
                logger.info(f"Processing clarification response: {clarification_response}")
                # If the frontend included the original parse_log_id, mark it as corrected
                prev_parse_log_id = clarification_response.get("parse_log_id")
                if prev_parse_log_id:
                    try:
                        from app.services.parser_accuracy_service import ParserAccuracyService
                        ParserAccuracyService.mark_correction(prev_parse_log_id)
                    except Exception as e:
                        logger.warning(f"Could not mark parser correction: {e}")

                selected_value = clarification_response.get("selected")
                clarification_type = clarification_response.get("type", "facility")

                if selected_value and clarification_type == "facility":
                    if selected_value == "all":
                        logger.info("Clarification resolved: all accounts selected")
                        parsed = ParsedQuery(
                            raw_query=user_message,
                            facilities=[],
                            account_ids=[],
                            metrics=[],
                            date_range=DateRange(type="relative", value="last_30_days"),
                            intent="performance",
                            confidence=0.95,
                            parse_method="clarification",
                        )
                    else:
                        matched_facility = None
                        matched_account_id = None
                        for acc in available_accounts:
                            if (selected_value == acc["account_id"] or
                                    selected_value.lower() == acc["name"].lower()):
                                matched_facility = acc["name"]
                                matched_account_id = acc["account_id"]
                                break

                        if matched_facility:
                            logger.info(f"Clarification resolved: facility={matched_facility}, account_id={matched_account_id}")
                            parsed = ParsedQuery(
                                raw_query=user_message,
                                facilities=[matched_facility],
                                account_ids=[matched_account_id],
                                metrics=[],
                                date_range=DateRange(type="relative", value="last_30_days"),
                                intent="performance",
                                confidence=0.95,
                                parse_method="clarification",
                            )
                        else:
                            logger.warning(f"Clarification facility value not matched: {selected_value}")

                elif selected_value and clarification_type == "date":
                    logger.info(f"Clarification resolved: date={selected_value}")
                    parsed = ParsedQuery(
                        raw_query=user_message,
                        facilities=[],
                        account_ids=[],
                        metrics=[],
                        date_range=DateRange(type="relative", value=selected_value),
                        intent="performance",
                        confidence=0.90,
                        parse_method="clarification",
                    )

                elif selected_value and clarification_type == "intent":
                    logger.info(f"Clarification resolved: intent={selected_value}")
                    parsed = ParsedQuery(
                        raw_query=user_message,
                        facilities=[],
                        account_ids=[],
                        metrics=[],
                        date_range=DateRange(type="relative", value="last_30_days"),
                        intent=selected_value,
                        confidence=0.90,
                        parse_method="clarification",
                    )

            # 4. Parse query with Claude-powered smart parser
            # Only runs if clarification didn't already resolve the query
            if parsed is None:
                with llm_tracer.start_as_current_span("llm.parse_query") as parse_span:
                    parse_span.set_attribute("llm.platform", "meta")
                    parse_span.set_attribute("llm.query_len", len(user_message))
                    parsed = await self.smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        user_id=user_id,
                        organization_id=organization_id,
                        db=self.db,
                        user_tz=user_tz,
                    )
                    parse_span.set_attribute("llm.parse_confidence", float(parsed.confidence))
                    parse_span.set_attribute("llm.parse_method", parsed.parse_method or "")
                    parse_span.set_attribute("llm.parse_intent", parsed.intent or "")
                    parse_span.set_attribute("llm.facilities_count", len(parsed.facilities or []))

            logger.info(f"Smart parser result: confidence={parsed.confidence}, "
                       f"facilities={parsed.facilities}, intent={parsed.intent}, "
                       f"method={parsed.parse_method}")

            # 5. Merge with conversation context for follow-up queries
            if conv_context.has_context():
                parsed = self.context_extractor.merge_with_parsed_query(
                    parsed_query=parsed,
                    context=conv_context,
                    query=user_message,
                    available_accounts=available_accounts
                )
                logger.info(f"After context merge: facilities={parsed.facilities}")

            # --- CONVERSATIONAL GATE (before clarification to catch follow-ups) ---
            response_style = detect_response_style(user_message)
            if (is_conversational_query(user_message, parsed, conv_context) or
                    is_general_conversational_followup(user_message, conv_context)):
                logger.info("Conversational query detected (meta) — skipping data fetch")
                conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                conv_response = await self.claude_service.generate_insight(
                    user_message=user_message,
                    system_prompt=conv_prompt,
                    context_data=None,
                    conversation_history=conversation_history,
                    endpoint="/meta-analyst/insights/smart",
                    user_id=user_id,
                    organization_id=organization_id,
                    request_type="meta_insight_conversational",
                )
                return {
                    "response": conv_response,
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": None,
                    "parsed_query": parsed.to_dict(),
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
            # --- END CONVERSATIONAL GATE ---

            # 5.5 Pre-emptive cross-org block for single-facility SaaS orgs.
            # Fires regardless of what Claude parsed — catches the case where Claude
            # substituted the org's own facility name instead of flagging ambiguity.
            # Uses distinct facility names (not raw account count) so orgs with multiple
            # accounts under one facility still get the cross-org guard.
            if len(_distinct_facility_names) == 1:
                own_name = next(iter(_distinct_facility_names))
                if _query_names_different_facility(user_message, own_name):
                    logger.warning(
                        f"[pre-check] Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocked"
                    )
                    return {
                        "response": (
                            f"Your account only has access to {own_name} data. "
                            "I'm unable to retrieve data for other organizations."
                        ),
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }

            # 6. Check if clarification is needed
            if parsed.needs_clarification():
                # Auto-resolve facility ambiguity when org has exactly one distinct facility.
                # A facility may have multiple ad accounts (e.g. different campaigns per account)
                # but still represents a single client — no clarification needed.
                # Guard: if the query explicitly names a facility outside this org's accounts,
                # do NOT auto-resolve — return a clear no-access message instead.
                if parsed.ambiguity == "facility" and len(_distinct_facility_names) == 1:
                    own_name = next(iter(_distinct_facility_names))
                    if _query_names_different_facility(user_message, own_name):
                        logger.warning(
                            f"Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocking auto-resolve"
                        )
                        return {
                            "response": (
                                f"Your account only has access to {own_name} data. "
                                "I'm unable to retrieve data for other organizations."
                            ),
                            "needs_clarification": False,
                            "clarification": None,
                            "data_summary": None,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                    parsed.ambiguity = None
                    parsed.facilities = [own_name]
                    logger.info(f"Auto-resolved single-account org to: {parsed.facilities[0]}")
                # Fallback: parse errors/timeouts with conversation history → let Claude answer
                elif parsed.ambiguity in ("error", "timeout", "parse_error") and conv_context.last_data_summary:
                    logger.info(f"Parse {parsed.ambiguity} with data history — falling back to conversational path")
                    response_style = detect_response_style(user_message)
                    conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                    conv_response = await self.claude_service.generate_insight(
                        user_message=user_message,
                        system_prompt=conv_prompt,
                        context_data=None,
                        conversation_history=conversation_history,
                        endpoint="/meta-analyst/insights/smart",
                        user_id=user_id,
                        organization_id=organization_id,
                        request_type="meta_insight_conversational_fallback",
                    )
                    return {
                        "response": conv_response,
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "parsed_query": parsed.to_dict(),
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    }
                else:
                    logger.info(f"Query needs clarification: {parsed.ambiguity}")
                    return self._build_clarification_response(parsed, available_accounts)

            # 6.5 Handle SEARCH intent - search across all accounts without asking for facility
            if parsed.intent == "search" and parsed.search_term:
                logger.info(f"Handling search query: type={parsed.search_type}, term='{parsed.search_term}'")
                return await self._handle_search_query(
                    parsed_query=parsed,
                    account_ids=account_ids,  # Optional filter
                    user_message=user_message
                )

            # 7. Use parsed account IDs or fall back to provided ones
            effective_account_ids = parsed.account_ids if parsed.account_ids else account_ids

            # If still no accounts but we have facilities, try to match
            if not effective_account_ids and parsed.facilities:
                matched = self.facility_matcher.match_meta_accounts(parsed.facilities)
                effective_account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched accounts from parsed facilities: {effective_account_ids}")

            # Org-level safety net: scope to org's own Meta accounts when nothing resolved.
            # Prevents cross-tenant leakage for SaaS orgs. CP returns None → no restriction.
            if not effective_account_ids:
                org_allowed = self._get_org_allowed_meta_account_ids(organization_id)
                if org_allowed:
                    effective_account_ids = list(org_allowed)
                    logger.info(f"[org-scope] Applied org-level Meta account constraint: {effective_account_ids}")

            # 8. Calculate date range from parsed query
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates(user_tz=user_tz)
                start_date = datetime.combine(start_date_dt, datetime.min.time())
                end_date = datetime.combine(end_date_dt, datetime.max.time())
            else:
                try:
                    today = datetime.now(ZoneInfo(user_tz)).date()
                except Exception:
                    today = datetime.now(ZoneInfo("America/New_York")).date()
                end_date = datetime.combine(today, datetime.max.time())
                start_date = datetime.combine(today - timedelta(days=days), datetime.min.time())

            # 9. Determine what data to include
            should_include_demographics = (
                include_demographics or
                parsed.include_demographics or
                parsed.intent == "audience_analysis"
            )
            should_include_creatives = (
                include_creatives or
                parsed.include_creatives or
                parsed.intent == "creative_analysis"
            )

            # 10. Fetch Meta data
            with llm_tracer.start_as_current_span("llm.fetch_data") as fetch_span:
                fetch_span.set_attribute("llm.platform", "meta")
                fetch_span.set_attribute("llm.account_ids_count",
                                         len(effective_account_ids) if effective_account_ids else 0)
                meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=should_include_demographics,
                    include_creatives=should_include_creatives
                )
                fetch_span.set_attribute("llm.campaigns_fetched",
                                         len(meta_data.get("campaigns", [])))
                fetch_span.set_attribute("llm.ads_fetched",
                                         len(meta_data.get("ads", [])))

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads")

            # 10b. Fetch admit attribution for Meta
            try:
                admit_attr = self.meta_data_fetcher.fetch_admit_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if admit_attr:
                    meta_data["admit_attribution"] = admit_attr
                    totals = admit_attr.get("totals", {})
                    logger.info(
                        f"Meta admit attribution: {totals.get('admitted', 0)} admits, "
                        f"CPA=${totals.get('cost_per_admit', 'N/A')}"
                    )

                ad_attr = self.meta_data_fetcher.fetch_ad_level_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if ad_attr:
                    meta_data["ad_level_attribution"] = ad_attr
                    logger.info(f"Meta ad-level attribution: {len(ad_attr)} ads with lead data")
            except Exception as e:
                logger.warning(f"Could not fetch Meta admit attribution: {e}")

            # 10c. Fetch recent anomalies for proactive surfacing
            anomaly_data = None
            anomaly_model_available = True
            try:
                anomaly_data, anomaly_model_available = _fetch_recent_anomalies(
                    self.db,
                    account_ids=effective_account_ids,
                    days_back=7,
                )
                if anomaly_data:
                    logger.info(f"Anomalies detected for {len(anomaly_data['anomalies'])} accounts")
                elif not anomaly_model_available:
                    logger.info("Anomaly detection model unavailable — warning will be surfaced to user")
            except Exception as e:
                logger.warning(f"Anomaly fetch failed (non-blocking): {e}")

            # 11. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or (parsed.comparison and parsed.comparison.type == "platform"):
                google_campaigns = self.facility_matcher.match_facilities(parsed.facilities)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison")

            # 12. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "metrics_requested": parsed.metrics,
                    "date_range": parsed.date_range.to_dict() if hasattr(parsed.date_range, 'to_dict') else None,
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }

            if google_data:
                context["google_data"] = google_data

            # Wire Meta data_warnings into Claude's context as data_truncation_notes
            _meta_warnings = meta_data.get("data_warnings") or []
            if _meta_warnings:
                context["data_truncation_notes"] = _meta_warnings
                logger.info(f"[DataBudget] {len(_meta_warnings)} Meta truncation warning(s) injected into context")

            # 13. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT

            # Inject proven patterns from ML feedback loop
            try:
                patterns = fetch_proven_patterns(self.db, organization_id=organization_id, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    system_prompt += patterns_section
                    logger.info(f"Injected {len(patterns)} proven patterns into Meta Ads prompt")
            except Exception as e:
                logger.warning(f"Could not inject proven patterns: {e}")

            # 13b. Inject anomaly context if detected
            if anomaly_data:
                anomaly_section = _format_anomalies_for_prompt(anomaly_data)
                if anomaly_section:
                    system_prompt += anomaly_section
                    logger.info("Injected anomaly context into Meta Ads prompt")

            # Inject response style hints
            if response_style["length"] == "brief":
                system_prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
            if response_style["format"] == "bullets":
                system_prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
            if response_style["tone"] == "simple":
                system_prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

            # 14. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights/smart",
                user_id=user_id,
                organization_id=organization_id,
                request_type="meta_insight_smart",
                extra_data={"account_ids": effective_account_ids, "days": (end_date - start_date).days}
            )

            # 15. Build response with parsed query info for transparency
            _smart_meta_campaigns = meta_data.get("campaigns", [])
            _smart_meta_summary = meta_data.get("summary", {})
            _smart_meta_days = (end_date - start_date).days
            _smart_warnings = meta_data.get("data_warnings") or []
            data_summary = {
                "time_period_days": _smart_meta_days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(_smart_meta_campaigns),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "data_sources": meta_data.get("data_sources", []),
                "summary_metrics": _smart_meta_summary,
                "data_freshness": meta_data.get("data_freshness"),
                "data_warnings": _smart_warnings,
                "confidence_score": self._calculate_confidence_score(
                    data_points=len(meta_data.get("ads", [])) or len(_smart_meta_campaigns),
                    campaigns_analyzed=len(_smart_meta_campaigns),
                    days=_smart_meta_days,
                    has_cost_data=bool(_smart_meta_summary.get("total_spend") or _smart_meta_summary.get("total_cost")),
                    has_conversion_data=bool(_smart_meta_summary.get("total_leads") or _smart_meta_summary.get("total_conversions")),
                    data_warnings=_smart_warnings if isinstance(_smart_warnings, list) else None,
                ),
                "anomaly_detection_available": anomaly_model_available,
                "anomaly_detection_warning": (
                    "Anomaly detection model is not yet trained — unusual metric spikes may not be surfaced automatically."
                    if not anomaly_model_available else None
                ),
            }

            return {
                "response": response,
                "needs_clarification": False,
                "clarification": None,
                "data_summary": data_summary,
                "parsed_query": parsed.to_dict(),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
            logger.error(f"Error generating smart Meta insight: {str(e)}")
            raise
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

    async def stream_meta_insight_smart(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        include_demographics: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
    ):
        """
        Streaming version of generate_meta_insight_smart.

        Yields SSE-compatible JSON lines (one per yield):
          {"type": "data_summary", "data": {...}}   — first event (metadata)
          {"type": "content",      "text": "..."}   — Claude text chunks
          {"type": "done"}                          — stream complete
          {"type": "early_return", "data": {...}}   — clarification / cross-org block / search
          {"type": "error",        "message": "..."} — unexpected failure
        """
        _req_span = None
        _req_token = None
        try:
            _req_span = llm_tracer.start_span(
                "llm.request",
                attributes={
                    "llm.platform": "meta",
                    "llm.request_type": "meta_insight_smart_stream",
                    "llm.user_id": str(user_id) if user_id else "",
                }
            )
            _req_token = otel_context.attach(otel_trace.set_span_in_context(_req_span))
            logger.info(f"Streaming smart Meta insight: query='{user_message[:50]}...'")

            # 1. Get available Meta accounts for parsing context.
            from app.llm.facility_registry import Platform as RegistryPlatform
            _org_registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            available_accounts = _org_registry.get_available_accounts_for_parser(RegistryPlatform.META)
            logger.info(f"[org-scope] Org {organization_id}: {len(available_accounts)} Meta accounts visible")
            _distinct_facility_names = {acc["name"] for acc in available_accounts}

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Handle clarification response if provided
            parsed = None
            if clarification_response:
                logger.info(f"Processing clarification response: {clarification_response}")
                prev_parse_log_id = clarification_response.get("parse_log_id")
                if prev_parse_log_id:
                    try:
                        from app.services.parser_accuracy_service import ParserAccuracyService
                        ParserAccuracyService.mark_correction(prev_parse_log_id)
                    except Exception as e:
                        logger.warning(f"Could not mark parser correction: {e}")

                selected_value = clarification_response.get("selected")
                clarification_type = clarification_response.get("type", "facility")

                if selected_value and clarification_type == "facility":
                    if selected_value == "all":
                        parsed = ParsedQuery(
                            raw_query=user_message,
                            facilities=[],
                            account_ids=[],
                            metrics=[],
                            date_range=DateRange(type="relative", value="last_30_days"),
                            intent="performance",
                            confidence=0.95,
                            parse_method="clarification",
                        )
                    else:
                        matched_facility = None
                        matched_account_id = None
                        for acc in available_accounts:
                            if (selected_value == acc["account_id"] or
                                    selected_value.lower() == acc["name"].lower()):
                                matched_facility = acc["name"]
                                matched_account_id = acc["account_id"]
                                break
                        if matched_facility:
                            parsed = ParsedQuery(
                                raw_query=user_message,
                                facilities=[matched_facility],
                                account_ids=[matched_account_id],
                                metrics=[],
                                date_range=DateRange(type="relative", value="last_30_days"),
                                intent="performance",
                                confidence=0.95,
                                parse_method="clarification",
                            )

                elif selected_value and clarification_type == "date":
                    parsed = ParsedQuery(
                        raw_query=user_message,
                        facilities=[],
                        account_ids=[],
                        metrics=[],
                        date_range=DateRange(type="relative", value=selected_value),
                        intent="performance",
                        confidence=0.90,
                        parse_method="clarification",
                    )

                elif selected_value and clarification_type == "intent":
                    parsed = ParsedQuery(
                        raw_query=user_message,
                        facilities=[],
                        account_ids=[],
                        metrics=[],
                        date_range=DateRange(type="relative", value="last_30_days"),
                        intent=selected_value,
                        confidence=0.90,
                        parse_method="clarification",
                    )

            # 4. Parse query with Claude-powered smart parser
            if parsed is None:
                with llm_tracer.start_as_current_span("llm.parse_query") as parse_span:
                    parse_span.set_attribute("llm.platform", "meta")
                    parse_span.set_attribute("llm.query_len", len(user_message))
                    parsed = await self.smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        user_id=user_id,
                        organization_id=organization_id,
                        db=self.db,
                        user_tz=user_tz,
                    )
                    parse_span.set_attribute("llm.parse_confidence", float(parsed.confidence))
                    parse_span.set_attribute("llm.parse_method", parsed.parse_method or "")
                    parse_span.set_attribute("llm.parse_intent", parsed.intent or "")
                    parse_span.set_attribute("llm.facilities_count", len(parsed.facilities or []))

            logger.info(f"Smart parser result: confidence={parsed.confidence}, "
                       f"facilities={parsed.facilities}, intent={parsed.intent}")

            # 5. Merge with conversation context for follow-up queries
            if conv_context.has_context():
                parsed = self.context_extractor.merge_with_parsed_query(
                    parsed_query=parsed,
                    context=conv_context,
                    query=user_message,
                    available_accounts=available_accounts
                )

            # --- CONVERSATIONAL GATE (before clarification to catch follow-ups) ---
            response_style = detect_response_style(user_message)
            if (is_conversational_query(user_message, parsed, conv_context) or
                    is_general_conversational_followup(user_message, conv_context)):
                logger.info("Conversational query (meta stream) — skipping data fetch")
                conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                yield json.dumps({"type": "data_summary", "data": None})
                async for chunk in self.claude_service.stream_insight(
                    user_message=user_message,
                    system_prompt=conv_prompt,
                    context_data=None,
                    conversation_history=conversation_history,
                    endpoint="/meta-analyst/insights/smart/stream",
                    user_id=user_id,
                    organization_id=organization_id,
                    request_type="meta_insight_conversational_stream",
                ):
                    yield json.dumps({"type": "content", "text": chunk})
                yield json.dumps({"type": "done"})
                return
            # --- END CONVERSATIONAL GATE ---

            # 5.5 Pre-emptive cross-org block
            if len(_distinct_facility_names) == 1:
                own_name = next(iter(_distinct_facility_names))
                if _query_names_different_facility(user_message, own_name):
                    logger.warning(f"[pre-check] Cross-org query detected for org '{own_name}' (stream) — blocked")
                    yield json.dumps({"type": "early_return", "data": {
                        "response": (
                            f"Your account only has access to {own_name} data. "
                            "I'm unable to retrieve data for other organizations."
                        ),
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }})
                    yield json.dumps({"type": "done"})
                    return

            # 6. Check if clarification is needed
            if parsed.needs_clarification():
                if parsed.ambiguity == "facility" and len(_distinct_facility_names) == 1:
                    own_name = next(iter(_distinct_facility_names))
                    if _query_names_different_facility(user_message, own_name):
                        logger.warning(f"Cross-org query (stream) — blocking auto-resolve for org '{own_name}'")
                        yield json.dumps({"type": "early_return", "data": {
                            "response": (
                                f"Your account only has access to {own_name} data. "
                                "I'm unable to retrieve data for other organizations."
                            ),
                            "needs_clarification": False,
                            "clarification": None,
                            "data_summary": None,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }})
                        yield json.dumps({"type": "done"})
                        return
                    parsed.ambiguity = None
                    parsed.facilities = [own_name]
                    logger.info(f"Auto-resolved single-account org to: {parsed.facilities[0]}")
                # Fallback: parse errors/timeouts with conversation history → let Claude answer
                elif parsed.ambiguity in ("error", "timeout", "parse_error") and conv_context.last_data_summary:
                    logger.info(f"Parse {parsed.ambiguity} with data history (stream) — falling back to conversational path")
                    response_style = detect_response_style(user_message)
                    conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                    yield json.dumps({"type": "data_summary", "data": None})
                    async for chunk in self.claude_service.stream_insight(
                        user_message=user_message,
                        system_prompt=conv_prompt,
                        context_data=None,
                        conversation_history=conversation_history,
                        endpoint="/meta-analyst/insights/smart/stream",
                        user_id=user_id,
                        organization_id=organization_id,
                        request_type="meta_insight_conversational_fallback_stream",
                    ):
                        yield json.dumps({"type": "content", "text": chunk})
                    yield json.dumps({"type": "done"})
                    return
                else:
                    logger.info(f"Query needs clarification (stream): {parsed.ambiguity}")
                    clarification_resp = self._build_clarification_response(parsed, available_accounts)
                    yield json.dumps({"type": "early_return", "data": clarification_resp})
                    yield json.dumps({"type": "done"})
                    return

            # 6.5 Handle SEARCH intent
            if parsed.intent == "search" and parsed.search_term:
                logger.info(f"Handling search query (stream): type={parsed.search_type}, term='{parsed.search_term}'")
                search_result = await self._handle_search_query(
                    parsed_query=parsed,
                    account_ids=account_ids,
                    user_message=user_message
                )
                yield json.dumps({"type": "early_return", "data": search_result})
                yield json.dumps({"type": "done"})
                return

            # 7. Resolve effective account IDs
            effective_account_ids = parsed.account_ids if parsed.account_ids else account_ids
            if not effective_account_ids and parsed.facilities:
                matched = self.facility_matcher.match_meta_accounts(parsed.facilities)
                effective_account_ids = [m["account_id"] for m in matched]
            if not effective_account_ids:
                org_allowed = self._get_org_allowed_meta_account_ids(organization_id)
                if org_allowed:
                    effective_account_ids = list(org_allowed)
                    logger.info(f"[org-scope] Applied org-level Meta account constraint: {effective_account_ids}")

            # 8. Calculate date range from parsed query
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates(user_tz=user_tz)
                start_date = datetime.combine(start_date_dt, datetime.min.time())
                end_date = datetime.combine(end_date_dt, datetime.max.time())
            else:
                try:
                    today = datetime.now(ZoneInfo(user_tz)).date()
                except Exception:
                    today = datetime.now(ZoneInfo("America/New_York")).date()
                end_date = datetime.combine(today, datetime.max.time())
                start_date = datetime.combine(today - timedelta(days=days), datetime.min.time())

            # 9. Determine what data to include
            should_include_demographics = (
                include_demographics or
                parsed.include_demographics or
                parsed.intent == "audience_analysis"
            )
            should_include_creatives = (
                include_creatives or
                parsed.include_creatives or
                parsed.intent == "creative_analysis"
            )

            # 10. Fetch Meta data
            with llm_tracer.start_as_current_span("llm.fetch_data") as fetch_span:
                fetch_span.set_attribute("llm.platform", "meta")
                fetch_span.set_attribute("llm.account_ids_count",
                                         len(effective_account_ids) if effective_account_ids else 0)
                meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=should_include_demographics,
                    include_creatives=should_include_creatives
                )
                fetch_span.set_attribute("llm.campaigns_fetched", len(meta_data.get("campaigns", [])))
                fetch_span.set_attribute("llm.ads_fetched", len(meta_data.get("ads", [])))

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads")

            # 10b. Fetch admit attribution
            try:
                admit_attr = self.meta_data_fetcher.fetch_admit_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if admit_attr:
                    meta_data["admit_attribution"] = admit_attr
                ad_attr = self.meta_data_fetcher.fetch_ad_level_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if ad_attr:
                    meta_data["ad_level_attribution"] = ad_attr
            except Exception as e:
                logger.warning(f"Could not fetch Meta admit attribution: {e}")

            # 10c. Fetch anomalies
            anomaly_data = None
            anomaly_model_available = True
            try:
                anomaly_data, anomaly_model_available = _fetch_recent_anomalies(
                    self.db,
                    account_ids=effective_account_ids,
                    days_back=7,
                )
            except Exception as e:
                logger.warning(f"Anomaly fetch failed (non-blocking): {e}")

            # 11. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or (parsed.comparison and parsed.comparison.type == "platform"):
                google_campaigns = self.facility_matcher.match_facilities(parsed.facilities)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )

            # 12. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "metrics_requested": parsed.metrics,
                    "date_range": parsed.date_range.to_dict() if hasattr(parsed.date_range, 'to_dict') else None,
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }
            if google_data:
                context["google_data"] = google_data
            _meta_warnings = meta_data.get("data_warnings") or []
            if _meta_warnings:
                context["data_truncation_notes"] = _meta_warnings

            # 13. Select system prompt and inject context
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT

            try:
                patterns = fetch_proven_patterns(self.db, organization_id=organization_id, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    system_prompt += patterns_section
            except Exception as e:
                logger.warning(f"Could not inject proven patterns: {e}")

            if anomaly_data:
                anomaly_section = _format_anomalies_for_prompt(anomaly_data)
                if anomaly_section:
                    system_prompt += anomaly_section

            if response_style["length"] == "brief":
                system_prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
            if response_style["format"] == "bullets":
                system_prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
            if response_style["tone"] == "simple":
                system_prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

            # 14. Build data summary and yield it before streaming Claude
            _smart_meta_campaigns = meta_data.get("campaigns", [])
            _smart_meta_summary = meta_data.get("summary", {})
            _smart_meta_days = (end_date - start_date).days
            _smart_warnings = meta_data.get("data_warnings") or []
            data_summary = {
                "time_period_days": _smart_meta_days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(_smart_meta_campaigns),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "data_sources": meta_data.get("data_sources", []),
                "summary_metrics": _smart_meta_summary,
                "data_freshness": meta_data.get("data_freshness"),
                "data_warnings": _smart_warnings,
                "confidence_score": self._calculate_confidence_score(
                    data_points=len(meta_data.get("ads", [])) or len(_smart_meta_campaigns),
                    campaigns_analyzed=len(_smart_meta_campaigns),
                    days=_smart_meta_days,
                    has_cost_data=bool(_smart_meta_summary.get("total_spend") or _smart_meta_summary.get("total_cost")),
                    has_conversion_data=bool(_smart_meta_summary.get("total_leads") or _smart_meta_summary.get("total_conversions")),
                    data_warnings=_smart_warnings if isinstance(_smart_warnings, list) else None,
                ),
                "anomaly_detection_available": anomaly_model_available,
                "anomaly_detection_warning": (
                    "Anomaly detection model is not yet trained — unusual metric spikes may not be surfaced automatically."
                    if not anomaly_model_available else None
                ),
            }
            yield json.dumps({"type": "data_summary", "data": data_summary})

            # 15. Stream Claude response
            logger.info("Starting Meta streaming response")
            async for chunk in self.claude_service.stream_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights/smart/stream",
                user_id=user_id,
                organization_id=organization_id,
                request_type="meta_insight_smart_stream",
                extra_data={"account_ids": effective_account_ids, "days": _smart_meta_days}
            ):
                yield json.dumps({"type": "content", "text": chunk})

            yield json.dumps({"type": "done"})
            logger.info("Streaming smart Meta insight completed")

        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
            logger.error(f"Error in stream_meta_insight_smart: {str(e)}")
            yield json.dumps({"type": "error", "message": "Stream failed. Please try again."})
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

    def _get_org_allowed_meta_account_ids(self, organization_id: Optional[str]) -> Optional[set]:
        """
        Return the set of Meta account_ids the given org is allowed to query,
        or None if no restriction should be applied.

        Returns None (no restriction) when:
        - organization_id is not provided
        - the org has no linked OrganizationMetaAdsAccount rows
          (e.g. internal ClarionLabs org — still sees everything)
        """
        if not organization_id:
            return None
        try:
            from app.models.sqlalchemy_models import OrganizationMetaAdsAccount
            rows = self.db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.organization_id == organization_id,
                OrganizationMetaAdsAccount.is_active == True,
            ).all()
            if not rows:
                return None
            return {r.account_id for r in rows}
        except Exception as e:
            logger.warning(f"[org-scope] Could not load allowed Meta account_ids for org {organization_id}: {e}")
            return None

    def _build_clarification_response(
        self,
        parsed: ParsedQuery,
        available_accounts: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Build a clarification request response."""
        clarification = {
            "type": parsed.ambiguity,
            "question": parsed.suggested_clarification or self._generate_clarification_question(parsed),
            "options": [],
            "allow_custom": True,
            "partial_understanding": parsed.to_dict()
        }

        # Build options based on ambiguity type
        if parsed.ambiguity == "facility":
            if parsed.suggested_options:
                clarification["options"] = [
                    {"value": opt, "label": opt}
                    for opt in parsed.suggested_options
                ]
            else:
                # Suggest available accounts
                clarification["options"] = [
                    {"value": acc["account_id"], "label": acc["name"]}
                    for acc in available_accounts[:5]  # Limit to 5 options
                ]
            clarification["options"].append({"value": "all", "label": "All accounts"})

        elif parsed.ambiguity == "date":
            clarification["options"] = [
                {"value": "last_7_days", "label": "Last 7 days"},
                {"value": "last_30_days", "label": "Last 30 days"},
                {"value": "last_month", "label": "Last month"},
                {"value": "this_month", "label": "This month"},
            ]

        elif parsed.ambiguity == "metric":
            clarification["options"] = [
                {"value": "all", "label": "All metrics"},
                {"value": "cpl", "label": "Cost Per Lead (CPL)"},
                {"value": "leads", "label": "Lead count"},
                {"value": "spend", "label": "Spend/Budget"},
            ]

        elif parsed.ambiguity == "intent":
            clarification["options"] = [
                {"value": "performance", "label": "Performance report"},
                {"value": "recommendation", "label": "Recommendations"},
                {"value": "troubleshooting", "label": "Troubleshoot issues"},
                {"value": "comparison", "label": "Compare data"},
            ]

        elif parsed.ambiguity in ["timeout", "error", "parse_error"]:
            clarification["options"] = [
                {"value": "retry", "label": "Try again"},
                {"value": "simplify", "label": "I'll simplify my question"},
            ]

        # Defensive guard: if facility ambiguity produced no real account options,
        # don't return an unanswerable dialog — return a clear error instead.
        real_options = [o for o in clarification["options"] if o.get("value") != "all"]
        if parsed.ambiguity == "facility" and not real_options:
            logger.warning("_build_clarification_response: facility ambiguity but no account options — returning error")
            return {
                "response": (
                    "No Meta Ads accounts are connected to your organization. "
                    "Please connect a Meta Ads account in Settings to use the AI Analyst."
                ),
                "needs_clarification": False,
                "error": "no_accounts_connected",
                "data_summary": None,
                "parsed_query": parsed.to_dict(),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        return {
            "response": None,
            "needs_clarification": True,
            "clarification": clarification,
            "data_summary": None,
            "parsed_query": parsed.to_dict(),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    def _generate_clarification_question(self, parsed: ParsedQuery) -> str:
        """Generate a clarification question based on ambiguity type."""
        questions = {
            "facility": "Which Meta Ads account would you like to analyze?",
            "date": "What time period would you like to look at?",
            "metric": "Which metrics are you most interested in?",
            "intent": "What would you like me to help you with?",
            "timeout": "I'm having trouble understanding. Could you try rephrasing?",
            "error": "Something went wrong. Could you try again?",
            "parse_error": "I couldn't understand that. Could you rephrase?",
        }
        return questions.get(parsed.ambiguity, "Could you please clarify your request?")

    async def _handle_search_query(
        self,
        parsed_query: ParsedQuery,
        account_ids: Optional[List[str]] = None,
        user_message: str = ""
    ) -> Dict[str, Any]:
        """
        Handle search/discovery queries (e.g., "which facility has creative X").

        Instead of asking for facility clarification, this searches across all
        accounts to find the requested entity.

        Args:
            parsed_query: The parsed query with search_term and search_type
            account_ids: Optional filter by account IDs (None = search all)
            user_message: Original user query for response context

        Returns:
            Dictionary with search results formatted as insight response
        """
        search_term = parsed_query.search_term
        search_type = parsed_query.search_type or "creative"  # Default to creative

        logger.info(f"Executing search: type={search_type}, term='{search_term}'")

        # Execute the search across all accounts
        results = self.meta_data_fetcher.search_by_name(
            search_term=search_term,
            search_type=search_type,
            account_ids=account_ids
        )

        # Format the response
        if results:
            # Group results by facility for clear presentation
            facilities_found = {}
            for result in results:
                facility_name = result.get("facility_name", "Unknown")
                if facility_name not in facilities_found:
                    facilities_found[facility_name] = []
                facilities_found[facility_name].append(result)

            # Build human-readable response
            entity_type_names = {
                "creative": "creative",
                "campaign": "campaign",
                "ad": "ad",
                "adset": "ad set"
            }
            entity_name = entity_type_names.get(search_type, "item")

            if len(facilities_found) == 1:
                facility_name = list(facilities_found.keys())[0]
                count = len(results)
                response_text = f"Found **{count}** {entity_name}(s) matching \"{search_term}\" in **{facility_name}**:\n\n"
            else:
                response_text = f"Found \"{search_term}\" in **{len(facilities_found)}** facilities:\n\n"

            # Add details for each facility
            for facility_name, facility_results in facilities_found.items():
                response_text += f"### {facility_name}\n"
                for r in facility_results[:5]:  # Limit to 5 per facility
                    if search_type == "creative":
                        name = r.get("creative_name", "Unknown")
                        headline = r.get("headline", "")
                        response_text += f"- **{name}**"
                        if headline:
                            response_text += f" - \"{headline}\""
                        response_text += "\n"
                    elif search_type == "campaign":
                        name = r.get("campaign_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"
                    elif search_type == "ad":
                        name = r.get("ad_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"
                    elif search_type == "adset":
                        name = r.get("adset_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"

                if len(facility_results) > 5:
                    response_text += f"- ... and {len(facility_results) - 5} more\n"
                response_text += "\n"

        else:
            response_text = f"No {search_type}s found matching \"{search_term}\" across any accounts.\n\n"
            response_text += "**Suggestions:**\n"
            response_text += "- Check the spelling of the name\n"
            response_text += "- Try a partial name (e.g., \"Image\" instead of \"Image Ad 5\")\n"
            response_text += "- The entity may have been deleted or renamed\n"

        return {
            "response": response_text,
            "needs_clarification": False,
            "clarification": None,
            "data_summary": {
                "search_type": search_type,
                "search_term": search_term,
                "results_count": len(results),
                "facilities_found": list(facilities_found.keys()) if results else []
            },
            "search_results": results,
            "parsed_query": parsed_query.to_dict(),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
