"""
Analyst Tool Definitions and Executor for Agentic AI Analyst.

Defines the tools Claude can call to fetch marketing data, and the
executor that maps tool calls to existing data fetchers with
multi-tenant isolation.
"""

import asyncio
import json
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    Facility,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
    OrganizationSalesforceLead,
)
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES
from app.services.facility_resolver import FacilityResolver


# ---------------------------------------------------------------------------
# Tool Definitions (Anthropic tools format)
# ---------------------------------------------------------------------------

ANALYST_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "fetch_google_ads_data",
        "description": (
            "Fetch Google Ads performance data for a facility including campaigns, "
            "keywords, search terms, call tracking, conversion actions/goals "
            "(e.g. Approved VOB, Admits), CRM leads, and geographic breakdowns. "
            "For Salesforce CRM funnel and pipeline data, use the dedicated "
            "fetch_salesforce_data tool instead. Always specify a date range."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": (
                        "Name of the facility to fetch data for. "
                        "If omitted, fetches data for all available accounts."
                    ),
                },
                "start_date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "end_date": {
                    "type": "string",
                    "description": (
                        "End date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "metrics_focus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Which data to include. Options: 'keywords', 'search_terms', "
                        "'calls', 'geographic', 'crm', 'salesforce', 'ads', "
                        "'conversions', 'vob', 'admits', 'insurance', "
                        "'ga4', 'ctm', 'cross_attribution', 'campaign_catalog'. "
                        "Defaults to ['keywords', 'ads', 'conversions']. "
                        "Use 'conversions' for Google Ads goal/conversion action data "
                        "(Approved VOB, Admits, Phone Calls, etc.). "
                        "Use 'campaign_catalog' to get the full list of ALL campaigns "
                        "in the account with their current configuration (status, budget, "
                        "bidding strategy, channel type) — includes campaigns with zero "
                        "activity. Essential when the user asks 'what campaigns exist?', "
                        "'list all campaigns', or 'show paused campaigns'."
                    ),
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "fetch_meta_ads_data",
        "description": (
            "Fetch Meta (Facebook/Instagram) Ads performance data for a facility "
            "including campaigns, ad sets, ads, daily trends, demographics, "
            "creatives, and admission attribution."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": (
                        "Name of the facility to fetch data for. "
                        "If omitted, fetches data for all available accounts."
                    ),
                },
                "start_date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "end_date": {
                    "type": "string",
                    "description": (
                        "End date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "include_demographics": {
                    "type": "boolean",
                    "description": "Include age x gender breakdown. Default true.",
                },
                "include_creatives": {
                    "type": "boolean",
                    "description": "Include creative content analysis. Default true.",
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "fetch_ga4_website_data",
        "description": (
            "Fetch Google Analytics 4 website data including sessions, "
            "page views, bounce rates, landing pages, and traffic sources."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": "Name of the facility.",
                },
                "start_date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "end_date": {
                    "type": "string",
                    "description": (
                        "End date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "search_call_notes",
        "description": (
            "Search call transcripts and notes using semantic similarity "
            "to find patterns in admissions barriers, call outcomes, and "
            "patient conversations."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Semantic search query for call notes.",
                },
                "days": {
                    "type": "integer",
                    "description": "Search last N days of call notes. Default 180.",
                },
                "admitted_filter": {
                    "type": "boolean",
                    "description": (
                        "Filter by admission status: true=admitted only, "
                        "false=not admitted only, omit=all."
                    ),
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_available_ad_accounts",
        "description": (
            "List all advertising accounts available to this organization with their "
            "platform connections (Google Ads, Meta Ads, GA4). Use this when "
            "the user's query is ambiguous about which account to pull data from."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "fetch_salesforce_data",
        "description": (
            "Fetch Salesforce CRM data including the lead intake funnel "
            "(new, pending_vob, viable_vob, pitched, admitted), opportunity "
            "pipeline, lead source group breakdowns (Google Ads, Meta Ads, "
            "Other), conversion rates, and lifecycle analysis. This is "
            "independent of ad platform data — use this for any question about "
            "CRM leads, pipeline, admissions funnel, lead sources, or "
            "Salesforce data. For ad spend/clicks/keywords, use the platform-"
            "specific tools instead."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "end_date": {
                    "type": "string",
                    "description": (
                        "End date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "data_sections": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Which data sections to include. Options: 'funnel', "
                        "'source_breakdown', 'leads', 'opportunities', "
                        "'campaigns', 'pipeline', 'lifecycle', 'owners'. "
                        "Defaults to ['funnel', 'source_breakdown']. "
                        "Use 'funnel' for the 5-stage intake funnel with "
                        "conversion rates. Use 'source_breakdown' to see how "
                        "leads from each source group (Google Ads, Meta Ads, "
                        "Other) progress through the funnel. Use 'owners' for "
                        "per-owner lead performance with admit rates."
                    ),
                },
                "source_group_filter": {
                    "type": "string",
                    "description": (
                        "Filter to a specific lead source group: 'google_ads', "
                        "'meta_ads', 'other', or a custom group name. "
                        "Omit to see all sources. Use this when the user asks "
                        "about leads from a specific ad platform."
                    ),
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "fetch_dialer_analytics",
        "description": (
            "Fetch internal Power Dialer performance data for the user's "
            "organization — call volume, answer / transfer / connection / "
            "dead-air rates, per-rep leaderboards, facility + hourly "
            "breakdowns, and lead funnel (claim rates, attempts to claim). "
            "Use this for any question about internal rep performance, "
            "dialer KPIs, speed-to-call, call outcomes, utilization, or the "
            "lead-claim pipeline within the Power Dialer. Always specify a "
            "date range. "
            "IMPORTANT: this dataset is STANDALONE — it is the internal "
            "call-center dialer, NOT ad-platform call tracking. Do not "
            "cross-reference or join with Google Ads, Meta Ads, GA4, or "
            "Salesforce data. Admin access required; will return a "
            "permission error for non-admin users."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "end_date": {
                    "type": "string",
                    "description": (
                        "End date in YYYY-MM-DD format. Interpreted as a "
                        "whole calendar day in the organization's timezone "
                        "(see TODAY'S DATE in the system prompt)."
                    ),
                },
                "focus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Which report sections to include. Options: 'summary' "
                        "(org-wide KPIs), 'daily_trends' (time-series by day), "
                        "'rep_leaderboard' (per-rep breakdown), "
                        "'facility_breakdown' (per-facility), 'hourly_heatmap' "
                        "(call volume + connection rate by hour 0-23), "
                        "'outcome_distribution' (no_answer / voicemail / "
                        "connected etc.), 'lead_funnel' (contacted / claimed / "
                        "exhausted). Defaults to ['summary']. Pass multiple "
                        "to answer compound questions in one call."
                    ),
                },
                "rep_filter": {
                    "type": "string",
                    "description": (
                        "Optional: partial rep name to scope rep_leaderboard "
                        "to a specific rep or small set of reps. Case-"
                        "insensitive substring match against the rep's "
                        "full_name. Only used when 'rep_leaderboard' is in "
                        "focus. Omit to see all reps."
                    ),
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    # ── Phase 2: synthesis tool ─────────────────────────────────────────────
    # `emit_takeaways` does NOT fetch data. It is the structured-output gate
    # the model passes through after data fetches and before narration. The
    # executor handler is a no-op; the block adapter reads the tool_input
    # off `executor.raw_tool_outputs` and projects it into a KeyTakeawaysBlock
    # (plus optionally ComparisonSummaryBlock or TrendSummaryBlock for the
    # hero card).
    {
        "name": "emit_takeaways",
        "description": (
            "Emit the structured Key Takeaways block that leads the response. "
            "Call this AFTER any data fetches and BEFORE writing the narrative. "
            "Provide 3-5 short, scannable bullets capturing the headline story. "
            "Optionally include a verdict (one-line headline), comparison data "
            "(for comparison intents), or trend data (for trend intents). "
            "These structured fields drive the hero card."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "takeaways": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": 6,
                    "description": "3-5 short bullet takeaways (max 6).",
                },
                "verdict": {
                    "type": "string",
                    "description": (
                        "Optional one-line verdict (e.g. 'Meta CPL beats "
                        "Google by $48')."
                    ),
                },
                "intent": {
                    "type": "string",
                    "enum": [
                        "comparison",
                        "trend",
                        "diagnostic",
                        "kpi_check",
                        "how_to",
                        "unknown",
                    ],
                    "description": (
                        "Echo the query intent so the hero renders correctly."
                    ),
                },
                "comparison": {
                    "type": "object",
                    "description": (
                        "Optional: provide for comparison-intent queries."
                    ),
                    "properties": {
                        "metric": {"type": "string"},
                        "winner_label": {"type": "string"},
                        "verdict": {"type": "string"},
                        "sides": {
                            "type": "array",
                            "minItems": 2,
                            "maxItems": 4,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string"},
                                    "value": {"type": "string"},
                                    "metrics": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "label": {"type": "string"},
                                                "value": {"type": "string"},
                                            },
                                            "required": ["label", "value"],
                                        },
                                    },
                                },
                                "required": ["label", "value"],
                            },
                        },
                    },
                    "required": ["sides", "verdict"],
                },
                "trend": {
                    "type": "object",
                    "description": (
                        "Optional: provide for trend-intent queries."
                    ),
                    "properties": {
                        "metric": {"type": "string"},
                        "direction": {
                            "type": "string",
                            "enum": ["up", "down", "flat", "mixed"],
                        },
                        "magnitude": {"type": "string"},
                        "inflection_points": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "x": {"type": ["string", "number"]},
                                    "label": {"type": "string"},
                                    "direction": {
                                        "type": "string",
                                        "enum": ["up", "down", "flat"],
                                    },
                                },
                                "required": ["x", "label"],
                            },
                        },
                    },
                    "required": ["direction"],
                },
            },
            "required": ["takeaways"],
        },
    },
]


# Phase 4 Track B — recall_project_thread. Append, don't insert, so existing
# tool indices stay stable and the diff stays surgical.
ANALYST_TOOL_DEFINITIONS.append(
    {
        "name": "recall_project_thread",
        "description": (
            "Search the current project's prior threads for relevant prior "
            "conversations. Use when the user references something they "
            "asked before — e.g. 'how does that compare to what I asked "
            "Monday?'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Natural-language description of what to recall."
                    ),
                }
            },
            "required": ["query"],
        },
    }
)


# Phase 5.3 — compare_facilities. Lets users ask the analyst to rank
# their facilities by any metric. Org-admin-only; the handler returns
# a graceful access error when called by a facility-scoped user.
ANALYST_TOOL_DEFINITIONS.append(
    {
        "name": "compare_facilities",
        "description": (
            "Compare performance across the user's facilities. Use when the "
            "user asks to rank, compare, or contrast facilities (e.g., "
            "'which of my facilities had the worst CPL?', 'rank my "
            "facilities by spend last month'). The user must be an org "
            "admin / owner — facility-scoped users get a polite refusal."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "enum": [
                        "spend",
                        "leads",
                        "cpl",
                        "admit_rate",
                        "conversion_rate",
                    ],
                    "description": "Metric to rank facilities by.",
                },
                "start_date": {
                    "type": "string",
                    "description": "Inclusive start date (YYYY-MM-DD).",
                },
                "end_date": {
                    "type": "string",
                    "description": "Inclusive end date (YYYY-MM-DD).",
                },
                "sort_order": {
                    "type": "string",
                    "enum": ["best_to_worst", "worst_to_best"],
                    "description": (
                        "Sort direction. For CPL (lower is better), "
                        "best_to_worst returns lowest first; for the other "
                        "metrics, highest first."
                    ),
                },
                "limit": {
                    "type": "integer",
                    "description": "Max facilities to return (default 10).",
                },
            },
            "required": ["metric", "start_date", "end_date"],
        },
    }
)


# Epic 12 — get_facility_structure. Lets the analyst pull the org's
# facility roster and exactly which data sources roll up to each facility.
# Available to any user; facility-scoped users still see the full mapping
# (it's their own org's config, not cross-org data).
ANALYST_TOOL_DEFINITIONS.append(
    {
        "name": "get_facility_structure",
        "description": (
            "List this organization's facilities and exactly which Google "
            "Ads accounts/campaigns, Meta accounts/pages, CTM tracking "
            "sources, and Salesforce lead sources roll up to each. Use when "
            "the user asks what facilities they have, what's mapped to a "
            "facility, or how facilities are configured. If the org isn't "
            "split into facilities, this reports that all data is org-level. "
            "To rank facilities by a metric, use compare_facilities instead."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    }
)


def get_analyst_tool_definitions() -> List[Dict[str, Any]]:
    """Return a copy of tool definitions for the Anthropic API."""
    return list(ANALYST_TOOL_DEFINITIONS)


# ---------------------------------------------------------------------------
# Tool Executor
# ---------------------------------------------------------------------------

class AnalystToolExecutor:
    """
    Executes tool calls from Claude's agentic responses.

    Wraps existing data fetchers with multi-tenant isolation.
    Each tool call is validated for org-scoping before execution.
    """

    def __init__(
        self,
        db: Session,
        organization_id: str,
        user_id: int,
        accessible_meta_accounts: Optional[List[str]] = None,
        user_type: str = "saas",
        is_rep_admin: bool = False,
        org_timezone: Optional[str] = None,
        # Phase 4 Track B — conversation context so the
        # recall_project_thread tool can resolve the active project.
        # Optional + defaulted to None so callers that don't care
        # (refresh-pinned-artifact path) still work unchanged.
        conversation_id: Optional[int] = None,
        # Epic 12 Phase 3.3 — facility scoping. ``facility_id`` comes from the
        # request's FacilityContext (set in app/routes/analyst_api.py via
        # Depends(get_facility_context)). ``None`` means "all facilities" mode
        # (org admins on cross-facility view) — handlers fall back to the org's
        # full account set in that case. ``resolver`` is the per-request
        # FacilityResolver instance; if not provided, the executor lazily
        # constructs one. Keeping both optional preserves the legacy single-arg
        # construction path used by some refresh / batch callers.
        facility_id: Optional[str] = None,
        resolver: Optional[FacilityResolver] = None,
        # Epic 12 "All my facilities" (mine) scope — a multi-facility NON-admin
        # user viewing an aggregate across ONLY the facilities they're assigned
        # to. Set instead of facility_id (which stays None in this mode). When
        # present, the ad-data chokepoints union these facilities' accounts and
        # NEVER fall back to the org-wide set. Single-facility and whole-org
        # (admin) requests leave this None and use facility_id / None as before.
        facility_ids: Optional[List[str]] = None,
    ):
        self.db = db
        self.organization_id = organization_id
        self.user_id = user_id
        self.accessible_meta_accounts = accessible_meta_accounts
        self.user_type = user_type
        self.is_rep_admin = is_rep_admin
        self.org_timezone = org_timezone
        self.conversation_id = conversation_id
        self.facility_id = facility_id
        self.facility_ids = facility_ids
        self.fetched_summaries: List[Dict[str, Any]] = []
        # Additive capture for V3 block adapters: stores {tool, tool_input, data}
        # for each handler invocation. Data is a reference to the fetched dict;
        # adapters must treat it as read-only. This list is populated regardless
        # of whether block emission is enabled — capturing is cheap, emitting is
        # what the feature flag gates.
        self.raw_tool_outputs: List[Dict[str, Any]] = []

        # Facility resolver. Lazy via property so non-facility-scoped callers
        # (legacy refresh paths) don't pay the cost; provided pre-built when
        # the route wires it via Depends(get_facility_resolver).
        self._resolver: Optional[FacilityResolver] = resolver

        # Data fetchers are initialized lazily to avoid import overhead
        self._google_fetcher = None
        self._meta_fetcher = None
        self._ga4_fetcher = None
        self._rag_service = None
        self._sf_context = None
        self._parallel_max_chars: Optional[int] = None  # Set during parallel execution

    @property
    def resolver(self) -> FacilityResolver:
        """Lazy FacilityResolver. Built once per executor instance."""
        if self._resolver is None:
            self._resolver = FacilityResolver(
                self.db, self.organization_id, prewarmed=False
            )
        return self._resolver

    def _get_google_facility_scope(
        self, facility_name: Optional[str] = None
    ) -> Tuple[Optional[List[str]], Optional[List[str]]]:
        """Resolve the active scope for Google Ads.

        Resolution order:
          1. Explicit ``facility_name`` argument — looked up in the
             ``facilities`` table, then the resolver returns
             (default_accounts, override_campaigns) for that facility.
             Returns (None, None) (treated by callers as "unknown facility")
             if the name cannot be matched.
          2. ``self.facility_ids`` ("All my facilities" / mine) — union the
             accounts + override campaigns across the user's facilities.
             NEVER falls back to org-wide (security boundary for the subset).
          3. ``self.facility_id`` from the FacilityContext — the request's
             single facility.
          4. Whole-org mode (``facility_id`` AND ``facility_ids`` both None) —
             fall back to the org-wide account list. Override campaigns are
             ``None`` because we already include their parent accounts.
        """
        if facility_name:
            facility = self._resolve_facility_by_name(facility_name)
            if facility is None:
                return None, None
            accounts, overrides = self.resolver.get_facility_campaign_scope(
                str(facility.id), "google"
            )
            return (accounts or None), (overrides or None)

        if self.facility_ids:
            return self._union_facility_scope(self.facility_ids, "google")

        if self.facility_id is None:
            # Whole-org mode — no scoping, fall back to all org accounts.
            return self._get_org_google_customer_ids(), None

        accounts, overrides = self.resolver.get_facility_campaign_scope(
            self.facility_id, "google"
        )
        return (accounts or None), (overrides or None)

    def _get_meta_facility_scope(
        self, facility_name: Optional[str] = None
    ) -> Tuple[Optional[List[str]], Optional[List[str]]]:
        """Same as ``_get_google_facility_scope`` but for Meta Ads."""
        if facility_name:
            facility = self._resolve_facility_by_name(facility_name)
            if facility is None:
                return None, None
            accounts, overrides = self.resolver.get_facility_campaign_scope(
                str(facility.id), "meta"
            )
            return (accounts or None), (overrides or None)

        if self.facility_ids:
            return self._union_facility_scope(self.facility_ids, "meta")

        if self.facility_id is None:
            # Legacy: route layer hands us ``accessible_meta_accounts``
            # for the user's permitted account set; preserve that behavior.
            return self.accessible_meta_accounts, None

        accounts, overrides = self.resolver.get_facility_campaign_scope(
            self.facility_id, "meta"
        )
        return (accounts or None), (overrides or None)

    def _union_facility_scope(
        self, facility_ids: List[str], platform: str
    ) -> Tuple[Optional[List[str]], Optional[List[str]]]:
        """Union (accounts, override_campaigns) across a set of facilities.

        The security boundary for "All my facilities" (mine) ad-data scope.
        Returns the de-duplicated union of every facility's default accounts
        and override campaigns. Crucially this NEVER returns the org-wide set:
        when the user's facilities own no accounts, it returns ([], None) — an
        empty whitelist that the fetcher reads as "no accounts", NOT "all
        accounts" — so a mis-scoped request shows nothing rather than leaking.
        """
        accounts: list[str] = []
        overrides: list[str] = []
        seen_acct: set[str] = set()
        seen_camp: set[str] = set()
        for fid in facility_ids:
            f_accounts, f_overrides = self.resolver.get_facility_campaign_scope(
                fid, platform
            )
            for a in (f_accounts or []):
                if a not in seen_acct:
                    seen_acct.add(a)
                    accounts.append(a)
            for c in (f_overrides or []):
                if c not in seen_camp:
                    seen_camp.add(c)
                    overrides.append(c)
        # Return a concrete (possibly empty) account list — never None, so the
        # fetcher can't interpret it as the org-wide default.
        return accounts, (overrides or None)

    def _resolve_facility_by_name(self, name: str) -> Optional[Facility]:
        """Look up a facility by name within the current org.

        Replaces the fuzzy-match path that previously ran through
        FacilityRegistry. Falls back to ILIKE for partial matches.
        """
        if not name:
            return None
        try:
            exact = (
                self.db.query(Facility)
                .filter(
                    Facility.organization_id == self.organization_id,
                    Facility.name.ilike(name),
                )
                .first()
            )
            if exact:
                return exact
            # Partial match — pick the first row whose name contains the query.
            return (
                self.db.query(Facility)
                .filter(
                    Facility.organization_id == self.organization_id,
                    Facility.name.ilike(f"%{name}%"),
                )
                .first()
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"_resolve_facility_by_name failed for '{name}': {e!r}")
            return None

    @property
    def google_fetcher(self):
        if self._google_fetcher is None:
            from app.llm.data_fetcher import EnhancedDataFetcher
            self._google_fetcher = EnhancedDataFetcher(
                self.db, organization_id=self.organization_id,
                org_timezone=self.org_timezone,
            )
        return self._google_fetcher

    @property
    def meta_fetcher(self):
        if self._meta_fetcher is None:
            from app.llm.meta_data_fetcher import MetaDataFetcher
            self._meta_fetcher = MetaDataFetcher(
                self.db, organization_id=self.organization_id,
                org_timezone=self.org_timezone,
            )
        return self._meta_fetcher

    @property
    def ga4_fetcher(self):
        if self._ga4_fetcher is None:
            from app.llm.ga4_fetcher import GA4DataFetcher
            self._ga4_fetcher = GA4DataFetcher(
                self.db, organization_id=self.organization_id,
                org_timezone=self.org_timezone,
            )
        return self._ga4_fetcher

    @property
    def rag_service(self):
        if self._rag_service is None:
            from app.llm.rag_service import RAGService
            self._rag_service = RAGService()
        return self._rag_service

    @property
    def sf_context(self):
        if self._sf_context is None:
            from app.services.sf_mapping_context import OrgSFContext
            self._sf_context = OrgSFContext(self.db, self.organization_id)
        return self._sf_context

    async def execute(self, tool_use_blocks: List) -> List[Dict[str, Any]]:
        """
        Execute tool calls and return tool_result content blocks.

        When multiple tools are requested in one round, executes them
        in parallel using asyncio.gather for significantly faster response.

        Args:
            tool_use_blocks: List of tool_use content blocks from Claude's response.

        Returns:
            List of tool_result dicts ready for the Anthropic messages API.
        """
        import asyncio

        if len(tool_use_blocks) == 1:
            # Single tool — no parallelization overhead needed
            block = tool_use_blocks[0]
            logger.info(
                f"Executing tool '{block.name}' for org={self.organization_id} "
                f"user={self.user_id}"
            )
            try:
                result_content = await self._execute_one(block.name, block.input)
                return [{
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_content,
                }]
            except Exception as e:
                logger.error(f"Tool '{block.name}' failed: {e}")
                return [{
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": f"Error executing {block.name}: {str(e)}",
                    "is_error": True,
                }]

        # Multiple tools — execute in parallel with reduced data budget per tool
        tool_names = [b.name for b in tool_use_blocks]
        num_tools = len(tool_use_blocks)
        logger.info(
            f"Executing {num_tools} tools in parallel: {tool_names} "
            f"for org={self.organization_id} user={self.user_id}"
        )

        # Set per-tool char limit so total stays under ~200K chars
        self._parallel_max_chars = max(30_000, 200_000 // num_tools)

        async def _run_one(block):
            try:
                result_content = await self._execute_one(block.name, block.input)
                return {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_content,
                }
            except Exception as e:
                logger.error(f"Tool '{block.name}' failed: {e}")
                return {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": f"Error executing {block.name}: {str(e)}",
                    "is_error": True,
                }

        results = await asyncio.gather(*[_run_one(b) for b in tool_use_blocks])
        self._parallel_max_chars = None
        return list(results)

    async def _execute_one(self, name: str, params: Dict[str, Any]) -> str:
        """Route to the appropriate tool handler and return result as string."""
        handlers = {
            "fetch_google_ads_data": self._handle_google_ads,
            "fetch_meta_ads_data": self._handle_meta_ads,
            "fetch_ga4_website_data": self._handle_ga4,
            "search_call_notes": self._handle_call_notes,
            "get_available_ad_accounts": self._handle_get_ad_accounts,
            "fetch_salesforce_data": self._handle_salesforce,
            "fetch_dialer_analytics": self._handle_dialer_analytics,
            "emit_takeaways": self._handle_emit_takeaways,
            # Phase 4 Track B — semantic recall over the project's prior
            # threads. Returns a small JSON-stringified payload Claude
            # can paraphrase in its narrative.
            "recall_project_thread": self._handle_recall_project_thread,
            # Phase 5.3 — cross-facility ranking for org admins.
            "compare_facilities": self._handle_compare_facilities,
            # Epic 12 — facility roster + per-facility data-source mappings.
            "get_facility_structure": self._handle_facility_structure,
        }

        handler = handlers.get(name)
        if not handler:
            return f"Unknown tool: {name}"

        return await handler(params)

    # ----- Tool Handlers -----

    async def _handle_google_ads(self, params: Dict[str, Any]) -> str:
        """Fetch Google Ads data with facility scoping."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")
        metrics_focus = params.get("metrics_focus", ["keywords", "ads", "conversions"])

        # Resolve facility scope. (customer_ids, override_campaign_ids) — the
        # data fetcher knows how to OR them together for shared-account orgs.
        customer_ids, override_campaign_ids = self._get_google_facility_scope(
            facility_name
        )

        # If a facility_name was passed but not found, surface a clear error
        # (matches the old FacilityRegistry path's UX).
        if (
            facility_name
            and customer_ids is None
            and override_campaign_ids is None
        ):
            return (
                f"No Google Ads scope found for facility '{facility_name}'. "
                f"Use the get_available_ad_accounts tool to see available accounts."
            )

        # "All my facilities" guard: facilities with no Google accounts/campaigns
        # must see ZERO data, not org-wide (the fetcher treats an empty
        # customer_ids list as "no filter"). Short-circuit before fetching.
        if self.facility_ids and not customer_ids and not override_campaign_ids:
            return (
                "No Google Ads accounts are connected for your facilities. "
                "There's no Google data to report for the facilities you can access."
            )

        data = await self.google_fetcher.fetch_comprehensive_data(
            customer_ids=customer_ids,
            override_campaign_ids=override_campaign_ids,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=metrics_focus,
        )

        # Fetch campaign catalog when explicitly requested
        if 'campaign_catalog' in metrics_focus:
            catalog = await self.google_fetcher.fetch_campaign_catalog(
                customer_ids=customer_ids,
            )
            if catalog:
                data['campaign_catalog'] = catalog

        summary = data.get("summary", {})
        self.fetched_summaries.append({
            "tool": "fetch_google_ads_data",
            "platform": "google",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "summary": summary,
        })
        self.raw_tool_outputs.append({
            "tool": "fetch_google_ads_data",
            "tool_input": params,
            "data": data,
        })

        data_summary = _build_data_summary(
            tool_name="fetch_google_ads_data",
            platforms=["google_ads"],
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            source_filters_applied={
                "facility_name": facility_name,
                "facility_id": self.facility_id,
                "customer_ids": customer_ids,
                "override_campaign_ids": override_campaign_ids,
                "metrics_focus": metrics_focus,
            },
        )

        return _format_data_for_claude(
            data,
            "Google Ads",
            max_chars=self._parallel_max_chars or 200_000,
            data_summary=data_summary,
        )

    async def _handle_meta_ads(self, params: Dict[str, Any]) -> str:
        """Fetch Meta Ads data with facility scoping."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")
        include_demographics = params.get("include_demographics", True)
        include_creatives = params.get("include_creatives", True)

        # Resolve facility scope. (account_ids, override_campaign_ids) — same
        # OR semantics as the Google handler.
        account_ids, override_campaign_ids = self._get_meta_facility_scope(
            facility_name
        )

        if (
            facility_name
            and account_ids is None
            and override_campaign_ids is None
        ):
            return (
                f"No Meta Ads scope found for facility '{facility_name}'. "
                f"Use the get_available_ad_accounts tool to see available accounts."
            )

        # "All my facilities" guard: a multi-facility user whose facilities own
        # NO Meta accounts/campaigns must see ZERO data — not org-wide. The
        # fetcher treats an empty account list as "no filter" (= all accounts),
        # so we MUST short-circuit here rather than pass it through.
        if self.facility_ids and not account_ids and not override_campaign_ids:
            return (
                "No Meta Ads accounts are connected for your facilities. "
                "There's no Meta data to report for the facilities you can access."
            )

        # MetaDataFetcher uses datetime, not date
        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        data = self.meta_fetcher.fetch_comprehensive_data(
            account_ids=account_ids,
            override_campaign_ids=override_campaign_ids,
            start_date=start_dt,
            end_date=end_dt,
            include_demographics=include_demographics,
            include_creatives=include_creatives,
        )

        summary = data.get("summary", {})
        self.fetched_summaries.append({
            "tool": "fetch_meta_ads_data",
            "platform": "meta",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "summary": summary,
        })
        self.raw_tool_outputs.append({
            "tool": "fetch_meta_ads_data",
            "tool_input": params,
            "data": data,
        })

        data_summary = _build_data_summary(
            tool_name="fetch_meta_ads_data",
            platforms=["meta"],
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            source_filters_applied={
                "facility_name": facility_name,
                "facility_id": self.facility_id,
                "account_ids": account_ids,
                "override_campaign_ids": override_campaign_ids,
                "include_demographics": include_demographics,
                "include_creatives": include_creatives,
            },
        )

        return _format_data_for_claude(
            data,
            "Meta Ads",
            max_chars=self._parallel_max_chars or 200_000,
            data_summary=data_summary,
        )

    async def _handle_ga4(self, params: Dict[str, Any]) -> str:
        """Fetch GA4 website data with facility scoping.

        GA4 is keyed by Google customer_id (no campaign_id granularity), so we
        only consume the ``default_accounts`` side of the facility scope. The
        ``override_campaign_ids`` from the resolver are ignored — there's no
        GA4 equivalent of a "this campaign in another account" override.
        """
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")

        customer_ids_str, _overrides = self._get_google_facility_scope(facility_name)
        customer_ids: Optional[List[int]] = None
        if customer_ids_str:
            try:
                customer_ids = [int(cid) for cid in customer_ids_str]
            except (TypeError, ValueError):
                # Non-numeric customer ids (unexpected) — drop the filter so
                # the call still returns org-level data rather than 500.
                logger.warning(
                    "GA4 handler: non-numeric customer_ids %s; dropping filter",
                    customer_ids_str,
                )
                customer_ids = None

        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
            customer_ids=customer_ids,
            start_date=start_dt,
            end_date=end_dt,
        )

        self.fetched_summaries.append({
            "tool": "fetch_ga4_website_data",
            "platform": "ga4",
            "date_range": {"start": str(start_date), "end": str(end_date)},
        })
        self.raw_tool_outputs.append({
            "tool": "fetch_ga4_website_data",
            "tool_input": params,
            "data": data,
        })

        data_summary = _build_data_summary(
            tool_name="fetch_ga4_website_data",
            platforms=["ga4"],
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            source_filters_applied={
                "facility_name": facility_name,
                "facility_id": self.facility_id,
                "customer_ids": customer_ids,
            },
        )

        return _format_data_for_claude(
            data,
            "GA4 Website",
            max_chars=self._parallel_max_chars or 200_000,
            data_summary=data_summary,
        )

    async def _handle_call_notes(self, params: Dict[str, Any]) -> str:
        """Search call notes with org + facility scoping.

        The underlying ``RAGService.semantic_search`` already filters by
        ``organization_id``. ``facility_id`` is forwarded when set so the
        service can apply a row-level filter via the new facility column on
        the call-notes embeddings table (Epic 12 Phase 4). For now,
        all-facilities mode (``self.facility_id is None``) passes ``None``
        through which the service interprets as "no facility filter".
        """
        query = params["query"]
        days = params.get("days", 180)
        admitted_filter = params.get("admitted_filter")

        rag_kwargs = {
            "db": self.db,
            "query": query,
            "top_k": 30,
            "days": days,
            "admitted_filter": admitted_filter,
            "organization_id": self.organization_id,
        }
        # Pass facility_id only if the RAG service supports it. We probe via
        # ``hasattr`` so the analyst tools file doesn't hard-require the new
        # arg until Phase 4 ships the RAG-side wiring.
        try:
            from inspect import signature

            if "facility_id" in signature(
                self.rag_service.semantic_search
            ).parameters:
                rag_kwargs["facility_id"] = self.facility_id
        except Exception:  # noqa: BLE001
            pass

        results = await self.rag_service.semantic_search(**rag_kwargs)

        self.fetched_summaries.append({
            "tool": "search_call_notes",
            "results_count": len(results),
            "query": query,
        })
        self.raw_tool_outputs.append({
            "tool": "search_call_notes",
            "tool_input": params,
            "data": {"query": query, "results": results},
        })

        if not results:
            return f"No call notes found matching '{query}' in the last {days} days."

        # Format results for Claude
        lines = [f"## Call Notes Search Results ({len(results)} matches)\n"]
        for r in results[:20]:  # Cap at 20 for context window
            admitted = "Admitted" if r.get("admitted") else "Not admitted"
            similarity = r.get("similarity", 0)
            lines.append(
                f"- [{admitted}] (similarity: {similarity:.2f}) "
                f"{r.get('call_note', 'N/A')[:500]}"
            )
            if r.get("campaign"):
                lines.append(f"  Campaign: {r['campaign']}")

        return "\n".join(lines)

    async def _handle_get_ad_accounts(self, params: Dict[str, Any]) -> str:
        """List available ad accounts for the current org.

        Reads directly from ``organization_google_ads_accounts`` and
        ``organization_meta_ads_accounts``. When facility scoping is active
        (``self.facility_id`` is set), the list is filtered to accounts owned
        by that facility plus any cross-account override campaigns.
        """
        try:
            google_q = (
                self.db.query(OrganizationGoogleAdsAccount)
                .filter(
                    OrganizationGoogleAdsAccount.organization_id == self.organization_id,
                    OrganizationGoogleAdsAccount.is_active == True,  # noqa: E712
                )
            )
            meta_q = (
                self.db.query(OrganizationMetaAdsAccount)
                .filter(
                    OrganizationMetaAdsAccount.organization_id == self.organization_id,
                    OrganizationMetaAdsAccount.is_active == True,  # noqa: E712
                )
            )

            override_campaigns_google: List[str] = []
            override_campaigns_meta: List[str] = []
            if self.facility_ids:
                # "All my facilities" — restrict to the union of the user's
                # facilities' accounts + override campaigns. Never org-wide.
                google_q = google_q.filter(
                    OrganizationGoogleAdsAccount.facility_id.in_(self.facility_ids)
                )
                meta_q = meta_q.filter(
                    OrganizationMetaAdsAccount.facility_id.in_(self.facility_ids)
                )
                _g_acc, override_campaigns_google = self._union_facility_scope(
                    self.facility_ids, "google"
                )
                _m_acc, override_campaigns_meta = self._union_facility_scope(
                    self.facility_ids, "meta"
                )
                override_campaigns_google = override_campaigns_google or []
                override_campaigns_meta = override_campaigns_meta or []
            elif self.facility_id is not None:
                google_q = google_q.filter(
                    OrganizationGoogleAdsAccount.facility_id == self.facility_id
                )
                meta_q = meta_q.filter(
                    OrganizationMetaAdsAccount.facility_id == self.facility_id
                )
                _g_acc, override_campaigns_google = self.resolver.get_facility_campaign_scope(
                    self.facility_id, "google"
                )
                _m_acc, override_campaigns_meta = self.resolver.get_facility_campaign_scope(
                    self.facility_id, "meta"
                )

            google_accounts = google_q.all()
            meta_accounts = meta_q.all()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"_handle_get_ad_accounts query failed: {e!r}")
            google_accounts = []
            meta_accounts = []
            override_campaigns_google = []
            override_campaigns_meta = []

        if (
            not google_accounts
            and not meta_accounts
            and not override_campaigns_google
            and not override_campaigns_meta
        ):
            scope_note = (
                " for the active facility" if self.facility_id else ""
            )
            return (
                "No advertising accounts are connected"
                f"{scope_note} for this organization."
            )

        lines = ["## Available Ad Accounts\n"]
        for acct in google_accounts:
            name = acct.customer_name or f"Customer {acct.customer_id}"
            lines.append(
                f"- **{name}** (Google Ads, customer_id={acct.customer_id})"
            )
        for acct in meta_accounts:
            name = acct.account_name or f"Account {acct.account_id}"
            lines.append(
                f"- **{name}** (Meta Ads, account_id={acct.account_id})"
            )
        if override_campaigns_google:
            lines.append(
                "\n_Cross-account Google campaigns assigned to this facility:_ "
                + ", ".join(override_campaigns_google[:10])
                + ("…" if len(override_campaigns_google) > 10 else "")
            )
        if override_campaigns_meta:
            lines.append(
                "_Cross-account Meta campaigns assigned to this facility:_ "
                + ", ".join(override_campaigns_meta[:10])
                + ("…" if len(override_campaigns_meta) > 10 else "")
            )
        return "\n".join(lines)

    async def _handle_salesforce(self, params: Dict[str, Any]) -> str:
        """Fetch Salesforce CRM data with org-specific mapping awareness."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        data_sections = params.get("data_sections", ["funnel", "source_breakdown"])
        source_group_filter = params.get("source_group_filter")

        # Check if org has Salesforce data
        has_sf = self.db.query(
            self.db.query(OrganizationSalesforceLead.id)
            .filter(OrganizationSalesforceLead.organization_id == self.organization_id)
            .exists()
        ).scalar()

        if not has_sf:
            return (
                "No Salesforce data is connected for this organization. "
                "Salesforce must be connected and synced before CRM data is available."
            )

        ctx = self.sf_context
        data: Dict[str, Any] = {}

        # Facility scoping for Salesforce — surface the active facility's
        # lead-source routing so Claude can self-filter and so the
        # data_summary footer reflects the scope. Full row-level facility
        # filtering inside the SF fetchers is deferred (the SF fetchers do
        # not yet accept a facility_id; tracked under Epic 12 follow-up).
        facility_lead_sources: List[Dict[str, Any]] = []
        if self.facility_id is not None:
            for sv, ff, fv in self.resolver.get_facility_lead_source_scope(
                self.facility_id
            ):
                facility_lead_sources.append(
                    {
                        "source_value": sv,
                        "filter_field": ff,
                        "filter_value": fv,
                    }
                )
        if facility_lead_sources:
            # Label clearly so Claude knows these are THIS facility's SF
            # lead sources (the active scope), not the org-wide set.
            data["facility_lead_source_scope"] = facility_lead_sources

        # Metadata: org's configured mappings (so Claude understands the org's setup)
        def _stage_defs(stages):
            return [
                {
                    "stage_key": s.key,
                    "label": s.label,
                    "parent_stage_key": s.parent_stage_key,
                    "is_funnel_stage": s.is_funnel_stage,
                    "is_enabled": s.is_enabled,
                    "is_predefined": s.is_predefined,
                }
                for s in stages
            ]

        data["org_config"] = {
            "source_groups": ctx.source_groups,
            # Which mapping concepts have a SF field assigned. When a concept
            # is False (e.g. opp_lead_source unmapped), any breakdown built on
            # it buckets everything as "Other" — treat that as a config gap to
            # flag, NOT a real finding.
            "field_coverage": ctx.get_field_coverage(),
            "funnel_stages": [
                {"key": k, "label": v["label"], "description": v.get("description", "")}
                for k, v in SYNTH_FUNNEL_STAGES.items()
            ],
            "stage_mappings": {
                "lead_stages": {
                    sf_value: funnel_stage
                    for sf_value, funnel_stage in ctx.lead_value_to_funnel.items()
                },
                "opp_stages": {
                    sf_value: funnel_stage
                    for sf_value, funnel_stage in ctx.opp_value_to_funnel.items()
                },
            },
            # Custom pipeline stages + tree topology (parent_stage_key). The
            # 5 funnel_stages above are the predefined spine; orgs can add
            # custom branches off them. Surface both Lead and Opportunity
            # scopes so Claude honors the org's actual stage structure.
            "pipeline_stages": {
                "lead": _stage_defs(ctx.lead_pipeline_stages),
                "opportunity": _stage_defs(ctx.opp_pipeline_stages),
            },
            "source_mappings": {
                raw_value: {
                    "group": group_name,
                    "label": ctx.source_group_labels.get(group_name, group_name),
                }
                for raw_value, group_name in ctx.source_value_to_group.items()
            },
            # SF lead source value → the ad campaign(s) that produce it, so
            # Claude can tie a Salesforce source back to Google/Meta spend.
            "lead_source_campaign_mappings": {
                source_value: campaigns
                for source_value, campaigns in ctx.source_value_to_campaigns.items()
            },
        }

        if "funnel" in data_sections:
            data["funnel"] = await self.google_fetcher.fetch_salesforce_funnel(
                sf_context=ctx, start_date=start_date, end_date=end_date,
            )

        if "source_breakdown" in data_sections:
            data["source_breakdown"] = await self.google_fetcher.fetch_salesforce_source_breakdown(
                sf_context=ctx, start_date=start_date, end_date=end_date,
                source_group_filter=source_group_filter,
            )

        if "leads" in data_sections:
            data["leads"] = await self.google_fetcher.fetch_salesforce_leads(
                start_date=start_date, end_date=end_date, sf_context=ctx,
            )

        if "opportunities" in data_sections:
            data["opportunities"] = await self.google_fetcher.fetch_salesforce_opportunities(
                start_date=start_date, end_date=end_date, sf_context=ctx,
            )

        if "campaigns" in data_sections:
            data["campaigns"] = await self.google_fetcher.fetch_salesforce_campaigns(
                start_date=start_date, end_date=end_date,
            )

        if "pipeline" in data_sections:
            data["pipeline"] = await self.google_fetcher.fetch_salesforce_pipeline_summary()

        if "lifecycle" in data_sections:
            data["lifecycle"] = await self.google_fetcher.fetch_lead_lifecycle(
                start_date=start_date, end_date=end_date,
            )

        if "owners" in data_sections:
            data["owners"] = await self._fetch_owner_performance(
                ctx, start_date, end_date, source_group_filter,
            )

        self.fetched_summaries.append({
            "tool": "fetch_salesforce_data",
            "platform": "salesforce",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "sections": data_sections,
        })
        self.raw_tool_outputs.append({
            "tool": "fetch_salesforce_data",
            "tool_input": params,
            "data": data,
        })

        data_summary = _build_data_summary(
            tool_name="fetch_salesforce_data",
            platforms=["salesforce"],
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            source_filters_applied={
                "source_group_filter": source_group_filter,
                "data_sections": data_sections,
                "facility_id": self.facility_id,
                "facility_lead_source_scope": facility_lead_sources or None,
            },
        )

        return _format_data_for_claude(
            data,
            "Salesforce CRM",
            max_chars=self._parallel_max_chars or 200_000,
            data_summary=data_summary,
        )

    async def _handle_dialer_analytics(self, params: Dict[str, Any]) -> str:
        """
        Fetch internal Power Dialer KPIs. Admin-only (is_rep_admin=True).

        Admin gating happens here rather than by hiding the tool definition,
        so there is a single code path and Claude relays the denial naturally.
        """
        if not self.is_rep_admin:
            return (
                "Power Dialer analytics are restricted to rep admins. "
                "The current user does not have the required role."
            )

        from app.services import dialer_analytics_service as das

        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        focus = params.get("focus") or ["summary"]
        rep_filter = (params.get("rep_filter") or "").strip()

        valid_sections = {
            "summary", "daily_trends", "rep_leaderboard",
            "facility_breakdown", "hourly_heatmap",
            "outcome_distribution", "lead_funnel",
        }
        sections = [s for s in focus if s in valid_sections] or ["summary"]

        # Resolve rep_filter (only consumed by rep_leaderboard)
        rep_ids_filter: Optional[List[int]] = None
        rep_filter_resolution: Optional[Dict[str, Any]] = None
        if rep_filter:
            matches = das.resolve_rep_ids_by_name(
                self.db, self.organization_id, rep_filter
            )
            if not matches:
                rep_filter_resolution = {
                    "query": rep_filter,
                    "matched": [],
                    "note": (
                        f"No rep in this organization matched '{rep_filter}'. "
                        f"Leaderboard will include all reps."
                    ),
                }
            else:
                rep_ids_filter = [m["rep_id"] for m in matches]
                rep_filter_resolution = {
                    "query": rep_filter,
                    "matched": matches,
                }

        payload: Dict[str, Any] = {
            "date_range": {
                "start": str(start_date),
                "end": str(end_date),
            },
            "sections_returned": sections,
        }
        if rep_filter_resolution is not None:
            payload["rep_filter"] = rep_filter_resolution

        # Dialer analytics functions don't yet accept facility_id (Epic 12
        # Phase 4 will extend them). For now: when ``facility_breakdown`` is
        # requested with facility scoping active, surface the active
        # facility in the payload so downstream renderers (and Claude) know
        # to highlight that row. Other sections receive org-wide data; the
        # data_summary footer carries the facility_id so the LLM can frame
        # appropriately.
        for section in sections:
            if section == "summary":
                payload["summary"] = das.get_summary(
                    self.db, self.organization_id, start_date, end_date
                )
            elif section == "daily_trends":
                payload["daily_trends"] = das.get_daily_trends(
                    self.db, self.organization_id, start_date, end_date
                )
            elif section == "rep_leaderboard":
                payload["rep_leaderboard"] = das.get_rep_leaderboard(
                    self.db, self.organization_id, start_date, end_date,
                    rep_ids=rep_ids_filter,
                )
            elif section == "facility_breakdown":
                payload["facility_breakdown"] = das.get_facility_breakdown(
                    self.db, self.organization_id, start_date, end_date
                )
                if self.facility_id is not None:
                    payload["active_facility_id"] = self.facility_id
            elif section == "hourly_heatmap":
                payload["hourly_heatmap"] = das.get_hourly_heatmap(
                    self.db, self.organization_id, start_date, end_date
                )
            elif section == "outcome_distribution":
                payload["outcome_distribution"] = das.get_outcome_distribution(
                    self.db, self.organization_id, start_date, end_date
                )
            elif section == "lead_funnel":
                payload["lead_funnel"] = das.get_lead_funnel(
                    self.db, self.organization_id, start_date, end_date
                )

        summary_keys: Dict[str, Any] = {}
        if "summary" in payload:
            s = payload["summary"]
            summary_keys = {
                "total_calls": s.get("total_calls"),
                "answer_rate": s.get("answer_rate"),
                "transfer_rate": s.get("transfer_rate"),
                "active_reps": s.get("active_reps"),
            }
        self.fetched_summaries.append({
            "tool": "fetch_dialer_analytics",
            "platform": "power_dialer",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "sections": sections,
            "summary": summary_keys,
        })
        self.raw_tool_outputs.append({
            "tool": "fetch_dialer_analytics",
            "tool_input": params,
            "data": payload,
        })

        data_summary = _build_data_summary(
            tool_name="fetch_dialer_analytics",
            platforms=["power_dialer"],
            start_date=start_date,
            end_date=end_date,
            organization_id=self.organization_id,
            source_filters_applied={
                "sections": sections,
                "rep_filter": rep_filter or None,
                "facility_id": self.facility_id,
            },
        )

        return _format_data_for_claude(
            payload, "Power Dialer",
            max_chars=self._parallel_max_chars or 200_000,
            data_summary=data_summary,
        )

    async def _handle_emit_takeaways(self, params: Dict[str, Any]) -> str:
        """
        Synthesis tool — does NOT fetch data.

        `emit_takeaways` is the structured-output gate the model passes
        through after data fetches and before narration. The block adapter
        reads `tool_input` directly off `executor.raw_tool_outputs`; this
        handler simply records the call so the adapter can find it, then
        returns a tiny acknowledgement string so Claude proceeds straight
        to text streaming.
        """
        # Capture for the block adapter. `data` is intentionally a copy of
        # the inputs so adapters can rely on `tool_input` even if upstream
        # mutates the params dict later.
        self.fetched_summaries.append({
            "tool": "emit_takeaways",
            "platform": "synthesis",
            "summary": {"intent": params.get("intent", "unknown")},
        })
        self.raw_tool_outputs.append({
            "tool": "emit_takeaways",
            "tool_input": dict(params),
            "data": {"status": "emitted"},
        })

        logger.info(
            f"emit_takeaways called for org={self.organization_id} "
            f"intent={params.get('intent', 'unknown')} "
            f"takeaways={len(params.get('takeaways') or [])}"
        )

        return "Takeaways emitted. Proceed to narration."

    # ----- Helpers -----

    async def _fetch_owner_performance(
        self, ctx, start_date, end_date, source_group_filter=None,
    ) -> Dict[str, Any]:
        """Fetch per-owner lead performance with funnel-mapped admit rates."""
        from collections import defaultdict
        from app.services.sf_mapping_context import (
            apply_cumulative_funnel,
            resolve_lead_funnel_stage,
        )

        query = self.db.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == self.organization_id,
            OrganizationSalesforceLead.created_date >= start_date,
            OrganizationSalesforceLead.created_date < end_date + timedelta(days=1),
            OrganizationSalesforceLead.is_deleted == False,  # noqa: E712
        )
        if source_group_filter:
            source_vals = ctx.get_source_values_for_group(source_group_filter)
            if source_vals:
                query = query.filter(OrganizationSalesforceLead.lead_source.in_(source_vals))

        leads = query.all()

        owner_funnel = defaultdict(lambda: {k: 0 for k in SYNTH_FUNNEL_STAGES})
        owner_totals = defaultdict(int)

        for lead in leads:
            owner = lead.owner_name or "Unassigned"
            owner_totals[owner] += 1
            # See PR #183 §2.1 — tie-break to the more-advanced funnel stage
            # so owners aren't under-credited when a lead's `status` maps to
            # an early stage while `stage_status` maps to a later one.
            fs = resolve_lead_funnel_stage(
                ctx.lead_value_to_funnel, lead.status, lead.stage_status,
            )
            if fs and fs != "new" and fs in SYNTH_FUNNEL_STAGES:
                owner_funnel[owner][fs] += 1

        _div = lambda n, d: round(n / d * 100, 2) if d else 0.0
        result = []
        for owner in sorted(owner_totals, key=lambda o: owner_totals[o], reverse=True)[:15]:
            funnel = owner_funnel[owner]
            funnel["new"] = owner_totals[owner]
            apply_cumulative_funnel(funnel)
            result.append({
                "owner_name": owner,
                "total_leads": owner_totals[owner],
                "admitted": funnel.get("admitted", 0),
                "admit_rate": _div(funnel.get("admitted", 0), owner_totals[owner]),
                "pending_vob": funnel.get("pending_vob", 0),
                "viable_vob": funnel.get("viable_vob", 0),
                "pitched": funnel.get("pitched", 0),
            })

        return {"owners": result, "total_owners": len(owner_totals)}

    # ----- Phase 4 Track B: recall_project_thread -----

    async def _handle_recall_project_thread(self, params: Dict[str, Any]) -> str:
        """Semantic-search the active project's prior threads for prior
        conversations relevant to the user's current question. Resolves
        the project from the executor's ``conversation_id`` (the active
        thread's project), then runs a cosine-similarity search over
        ``messages.embedding`` for OTHER conversations in the same project.

        Returns a JSON-encoded payload Claude can paraphrase:
            {"threads": [
                {
                  "conversation_id": int,
                  "title": str,
                  "summary": str,
                  "first_message_at": str,  # ISO
                  "similarity": float,
                },
                ...
            ]}

        When no project / no embeddings / no matches, returns a
        friendly empty payload — never raises.
        """
        result = self.execute_recall_project_thread(params.get("query", ""))
        return json.dumps(result, default=str)

    def execute_recall_project_thread(self, query: str) -> dict:
        """Synchronous core of ``recall_project_thread``. Exposed as a
        method (rather than a free function) so tests can call it directly
        with a mocked executor + DB.

        Returns: {"threads": [...]} or an "error" key when something
        unrecoverable happens. Never raises.
        """
        from sqlalchemy import text as _sql_text

        empty: Dict[str, Any] = {"threads": []}
        if not query or not query.strip():
            return {**empty, "note": "empty query"}

        if self.conversation_id is None:
            # No active thread context — recall is a no-op.
            return {**empty, "note": "no active conversation"}

        # Resolve the project for the active conversation. Org-scoped so a
        # malicious caller can't recall threads from a different tenant
        # even if RLS were misconfigured.
        try:
            row = self.db.execute(
                _sql_text(
                    "SELECT project_id FROM conversations "
                    "WHERE id = :cid AND organization_id = :org"
                ),
                {"cid": self.conversation_id, "org": self.organization_id},
            ).fetchone()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"recall_project_thread: project resolve failed: {e!r}")
            return {**empty, "error": "project resolve failed"}

        if not row or row[0] is None:
            return {**empty, "note": "thread is not in a project"}

        project_id = row[0]

        # Embed the query.
        try:
            from app.llm.embedding_service import EmbeddingService
            svc = EmbeddingService()
            query_vec = asyncio.run(svc.embed_text(query))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"recall_project_thread: query embed failed: {e!r}")
            return {**empty, "error": "embedding failed"}

        if not query_vec:
            return {**empty, "error": "embedding empty"}

        embedding_str = "[" + ",".join(str(x) for x in query_vec) + "]"

        # Cosine similarity over the project's assistant messages,
        # EXCLUDING the active conversation. Group to one row per prior
        # conversation (best-similarity match), order by similarity DESC,
        # take top 3.
        try:
            sql = _sql_text(
                """
                SELECT
                    c.id AS conversation_id,
                    c.title AS title,
                    MIN(m.created_at) AS first_message_at,
                    MAX(1 - (m.embedding <=> :embedding_str::vector)) AS similarity,
                    (ARRAY_AGG(
                        m.summary ORDER BY 1 - (m.embedding <=> :embedding_str::vector) DESC
                    ))[1] AS summary
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE c.project_id = :pid
                  AND c.organization_id = :org
                  AND c.id <> :active_cid
                  AND m.embedding IS NOT NULL
                  AND m.role = 'assistant'
                GROUP BY c.id, c.title
                ORDER BY similarity DESC
                LIMIT 3
                """
            )
            rows = self.db.execute(
                sql,
                {
                    "embedding_str": embedding_str,
                    "pid": project_id,
                    "org": self.organization_id,
                    "active_cid": self.conversation_id,
                },
            ).fetchall()
        except Exception as e:  # noqa: BLE001
            # Most common in test/dev where pgvector isn't available.
            logger.warning(f"recall_project_thread: similarity query failed: {e!r}")
            return {**empty, "error": "similarity query failed"}

        threads: List[Dict[str, Any]] = []
        for r in rows:
            threads.append(
                {
                    "conversation_id": r.conversation_id,
                    "title": r.title or "",
                    "summary": (r.summary or "").strip(),
                    "first_message_at": r.first_message_at.isoformat()
                    if r.first_message_at
                    else None,
                    "similarity": round(float(r.similarity or 0.0), 3),
                }
            )

        return {"threads": threads}

    def _get_org_google_customer_ids(self) -> Optional[List[str]]:
        """Return every active Google Ads customer_id for this org.

        Used by ``_get_google_facility_scope`` in all-facilities mode (org
        admins on cross-facility view). Reads directly from
        ``organization_google_ads_accounts`` — the canonical source after
        Epic 12. Returns ``None`` (not ``[]``) when the org has no
        connected accounts, so downstream fetchers don't add a contradictory
        ``customer_id IN ()`` clause.
        """
        try:
            rows = (
                self.db.query(OrganizationGoogleAdsAccount.customer_id)
                .filter(
                    OrganizationGoogleAdsAccount.organization_id == self.organization_id,
                    OrganizationGoogleAdsAccount.is_active == True,  # noqa: E712
                )
                .all()
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"_get_org_google_customer_ids query failed: {e!r}")
            return None
        ids = [str(r[0]) for r in rows if r[0] is not None]
        return ids or None

    # -----------------------------------------------------------------
    # Epic 12 — get_facility_structure
    # -----------------------------------------------------------------

    async def _handle_facility_structure(self, params: Dict[str, Any]) -> str:
        """Return the org's facility roster + per-facility data-source mappings.

        Reuses the per-request FacilityResolver's reverse-cache view. When
        the org isn't split into facilities (0/1), returns a short string the
        LLM can paraphrase rather than an empty list.
        """
        try:
            structure = self.resolver.get_org_facility_structure()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"get_facility_structure failed: {e!r}")
            return json.dumps({"error": "Could not load facility structure."})

        if len(structure) < 2:
            return (
                "This organization isn't split into facilities; all data is "
                "org-level. There are no per-facility mappings to report."
            )

        return json.dumps(
            {
                "facility_count": len(structure),
                "active_facility_id": self.facility_id,
                "facilities": structure,
            },
            default=str,
        )

    # -----------------------------------------------------------------
    # Phase 5.3 — compare_facilities
    # -----------------------------------------------------------------

    async def _handle_compare_facilities(self, params: Dict[str, Any]) -> str:
        """Rank the org's facilities by a metric over a date window.

        Org admin / owner only. Facility-scoped users get a polite
        access-error string the LLM can paraphrase.

        Returns JSON the LLM can narrate. Shape:
            {"metric": str, "sort_order": str, "limit": int,
             "ranked": [
                {"facility_id": ..., "facility_name": ..., "value": ...,
                 "rank": ..., "percentile": ..., "winner": bool,
                 "delta_vs_org_total": ...}, ...
             ],
             "org_aggregate": ..., "alerts": [...]}
        """
        # Auth gate. We don't have a TenantContext here — fall back to a
        # role lookup against OrganizationMember for self.user_id.
        try:
            from app.models.sqlalchemy_models import OrganizationMember

            membership = (
                self.db.query(OrganizationMember)
                .filter(
                    OrganizationMember.user_id == self.user_id,
                    OrganizationMember.organization_id == self.organization_id,
                )
                .first()
            )
            role = (membership.role if membership else None) or ""
        except Exception as e:
            logger.warning(f"compare_facilities auth lookup failed: {e}")
            role = ""

        if role not in ("owner", "admin"):
            return json.dumps(
                {
                    "error": (
                        "Cross-facility comparison is only available to org "
                        "admins and owners. You'll need to ask an admin to "
                        "share the comparison, or scope your question to a "
                        "single facility."
                    )
                }
            )

        metric = params.get("metric")
        start_date = _parse_date(params.get("start_date"))
        end_date = _parse_date(params.get("end_date"))
        sort_order = params.get("sort_order", "best_to_worst")
        limit = int(params.get("limit", 10) or 10)

        from app.services.benchmark_service import (
            SUPPORTED_METRICS,
            compute_facility_benchmark,
        )

        if metric not in SUPPORTED_METRICS:
            return json.dumps(
                {
                    "error": (
                        f"Unknown metric: {metric}. Supported: "
                        + ", ".join(SUPPORTED_METRICS)
                    )
                }
            )

        try:
            payload = compute_facility_benchmark(
                self.db,
                org_id=self.organization_id,
                start_date=start_date,
                end_date=end_date,
                metrics=[metric],
            )
        except Exception as e:
            logger.exception(f"compare_facilities benchmark failed: {e}")
            return json.dumps({"error": "Benchmark computation failed."})

        # Sort by the chosen metric in the requested direction.
        # `best_to_worst` means rank=1 first; the rank already accounts
        # for whether lower is better (CPL) or higher is better.
        ranked = sorted(
            [
                {
                    "facility_id": f["id"],
                    "facility_name": f["name"],
                    # `is_default` was dropped in migration 234 — the
                    # benchmark payload no longer carries it (reading it
                    # used to KeyError). Surface is_active instead.
                    "is_active": f.get("is_active", True),
                    "value": f["metrics"][metric]["value"],
                    "rank": f["metrics"][metric]["rank"],
                    "percentile": f["metrics"][metric]["percentile"],
                    "winner": f["metrics"][metric]["winner"],
                    "delta_vs_org_total": f["delta_vs_org_total"][metric],
                }
                for f in payload["facilities"]
            ],
            key=lambda x: (
                x["rank"] is None,
                (x["rank"] or 9999)
                if sort_order == "best_to_worst"
                else -(x["rank"] or 0),
            ),
        )

        return json.dumps(
            {
                "metric": metric,
                "sort_order": sort_order,
                "limit": limit,
                "date_range": payload["date_range"],
                "ranked": ranked[:limit],
                "org_aggregate": payload["org_aggregate"].get(metric),
                "alerts": [
                    a for a in payload["alerts"] if a["metric"] == metric
                ],
            },
            default=str,
        )


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _parse_date(date_str: str) -> date:
    """Parse YYYY-MM-DD string to date object."""
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        # Fallback: try common formats
        for fmt in ["%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"]:
            try:
                return datetime.strptime(date_str, fmt).date()
            except ValueError:
                continue
        # Default to today if unparseable
        logger.warning(f"Could not parse date '{date_str}', defaulting to today")
        return date.today()


def _format_data_for_claude(
    data: Dict[str, Any],
    platform_label: str,
    max_chars: int = 200_000,
    data_summary: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Format fetched data as a readable string for Claude.

    Converts the dict to a structured text representation that fits
    within reasonable context window limits. max_chars is reduced
    during parallel multi-tool execution.

    If data_summary is provided, prepend a deterministic <data_summary>
    block Claude can cite verbatim (prevents hallucinated "Data Summary"
    footers — bug #5).
    """
    if not data:
        body = f"No {platform_label} data found for the specified date range."
    else:
        try:
            text = json.dumps(data, indent=2, default=str)
            if len(text) > max_chars:
                text = text[:max_chars] + "\n\n... [data truncated for size]"
            body = f"## {platform_label} Data\n\n```json\n{text}\n```"
        except (TypeError, ValueError) as e:
            logger.warning(f"Failed to serialize {platform_label} data: {e}")
            return f"Error formatting {platform_label} data: {str(e)}"

    if data_summary:
        try:
            summary_json = json.dumps(data_summary, indent=2, default=str)
        except (TypeError, ValueError):
            summary_json = str(data_summary)
        header = (
            f"<data_summary>\n{summary_json}\n</data_summary>\n\n"
            "# The block above is the authoritative source for any "
            "'Data Summary' footer you write. Do not invent dates, "
            "platforms, source filters, or organization IDs — copy them "
            "verbatim from <data_summary> or omit the field.\n\n"
        )
        return header + body

    return body


def _build_data_summary(
    tool_name: str,
    platforms: List[str],
    start_date: date,
    end_date: date,
    organization_id: Optional[str],
    source_filters_applied: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Build the deterministic data_summary block attached to every tool result.

    Fields:
      date_range          — actual start/end used for this fetch
      platforms           — the platforms the tool queried (google_ads, meta, salesforce, etc.)
      source_filters_applied — any source/platform filter in effect (None if none)
      organization_id     — tenant the query ran against
      fetched_at          — UTC timestamp when the tool result was produced
      tool                — name of the tool that emitted this block
    """
    summary: Dict[str, Any] = {
        "tool": tool_name,
        "platforms": platforms,
        "date_range": {
            "start": start_date.isoformat() if start_date else None,
            "end": end_date.isoformat() if end_date else None,
        },
        "source_filters_applied": source_filters_applied or None,
        "organization_id": organization_id,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
    }
    if extra:
        summary.update(extra)
    return summary
