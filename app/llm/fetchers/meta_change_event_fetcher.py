"""
MetaChangeEventFetcherMixin — pulls `meta_ads_change_events` rows for AI
Analyst context (Tier 7 of the linkage plan).

Surfaces the most-recent / most-significant events for the orgs / accounts
the analyst is reasoning about, plus a small text-formatted snapshot the
prompt assembler can drop straight into the system prompt.

Stays read-only — never mutates events, never calls Meta. Confidence-scored
impact attribution lives in `app.services.meta_change_impact`; this module
includes those reports in the data blob so Claude can quote them.

Token discipline:
- Caps event count at MAX_EVENTS_PER_REQUEST (default 50) — beyond that the
  signal-to-noise ratio for a system prompt drops.
- Prefers HIGH-significance events when truncating.
- Skips ACCOUNT-level events for impact computation (no row-level join).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import MetaAdsChangeEvent
from app.services.meta_change_cohort import compute_cohorts
from app.services.meta_change_event_renderer import (
    classify_significance,
    render_event,
    safe_payload,
    translate_object_type,
)
from app.services.meta_change_impact import (
    compute_event_impact,
    compute_multi_window_impact,
)


MAX_EVENTS_PER_REQUEST = 50
DEFAULT_WINDOW_DAYS = 14
HIGH_IMPACT_PREFERENCE = True  # prefer high-significance when truncating


class MetaChangeEventFetcherMixin:
    """Pulls + summarizes change events for the AI Analyst's context blob.

    Mixed into `MetaDataFetcher`; calls `fetch_change_events(...)` from
    `fetch_comprehensive_data` when a query indicates the user cares about
    history (the parser detects intent — see meta_query_parser).
    """

    db: Session
    organization_id: Optional[str]

    def fetch_change_events(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        max_events: int = MAX_EVENTS_PER_REQUEST,
        include_impact: bool = True,
    ) -> Dict[str, Any]:
        """Pull change events for the window + render them for the analyst.

        Args:
            account_ids: Bare ad-account ids (no act_ prefix).
            campaign_ids: Limit to events whose object_id is in this list
                (handles both CAMPAIGN_GROUP events and child object_ids
                via the campaign_ids superset — facility scope upstream).
            start_date: Window start. Defaults to last 14 days.
            end_date: Window end.
            max_events: Hard cap on returned events.
            include_impact: When True, computes pre/post impact reports
                for each non-ACCOUNT event. Off for cheap previews.

        Returns:
            {
              'events': [...rendered event dicts...],
              'summary': { total, by_significance, by_object_type, top_actors,
                           top_event_types, by_day },
              'window': { start, end, days },
              'prompt_section': str  # ready to drop into the system prompt
            }
        """
        if not self.organization_id:
            return self._empty_change_events_response()

        if not end_date:
            end_date = datetime.now(timezone.utc)
        if not start_date:
            start_date = end_date - timedelta(days=DEFAULT_WINDOW_DAYS)

        try:
            query = self.db.query(MetaAdsChangeEvent).filter(
                MetaAdsChangeEvent.organization_id == self.organization_id,
                MetaAdsChangeEvent.event_time >= start_date,
                MetaAdsChangeEvent.event_time <= end_date,
            )
            if account_ids:
                query = query.filter(MetaAdsChangeEvent.account_id.in_(account_ids))
            if campaign_ids:
                # Match against object_id — this catches CAMPAIGN_GROUP events
                # for the campaign and ALSO CAMPAIGN (ad-set) / ADGROUP (ad)
                # events whose object_id happens to be in the campaign list
                # (it shouldn't, but we keep the OR loose for forward-compat).
                query = query.filter(MetaAdsChangeEvent.object_id.in_(campaign_ids))

            # Fetch a generous candidate pool — we'll prioritize HIGH events
            # in Python so the analyst sees the actually-important ones even
            # when total volume exceeds max_events.
            candidate_pool = max(max_events * 3, 150)
            rows = (
                query.order_by(MetaAdsChangeEvent.event_time.desc())
                .limit(candidate_pool)
                .all()
            )
        except Exception as e:  # noqa: BLE001 — fetcher must never crash the analyst
            logger.warning(f"fetch_change_events: query failed — {e}")
            return self._empty_change_events_response()

        if not rows:
            return self._empty_change_events_response()

        # Classify + sort: HIGH first, then by recency. Lets us keep the
        # most-important events when truncating.
        by_significance: Dict[str, List[MetaAdsChangeEvent]] = {
            "high": [],
            "medium": [],
            "low": [],
        }
        for r in rows:
            sig = classify_significance(r.event_type)
            by_significance.setdefault(sig, []).append(r)

        selected: List[MetaAdsChangeEvent] = []
        if HIGH_IMPACT_PREFERENCE:
            selected = (
                by_significance["high"]
                + by_significance["medium"]
                + by_significance["low"]
            )
        else:
            selected = list(rows)
        selected = selected[:max_events]

        # Render + (optionally) impact-score each event.
        rendered_events: List[Dict[str, Any]] = []
        for ev in selected:
            base = self._render_event_for_analyst(ev)
            if include_impact and (ev.object_type or "").upper() != "ACCOUNT":
                try:
                    report = compute_event_impact(self.db, ev)
                    base["impact"] = self._impact_for_analyst(report)
                except Exception as e:  # noqa: BLE001
                    logger.debug(f"impact compute failed for event {ev.id}: {e}")
                    base["impact"] = None
            rendered_events.append(base)

        # Top actors + types over the FULL candidate pool (not just the
        # selected slice) — gives the analyst the right denominator for
        # "Alice made N changes this week" claims even when truncation
        # dropped some of Alice's events.
        actor_counter: Dict[str, int] = {}
        type_counter: Dict[str, int] = {}
        by_object_type_counter: Dict[str, int] = {}
        by_day_counter: Dict[str, int] = {}
        for r in rows:
            if r.actor_name:
                actor_counter[r.actor_name] = actor_counter.get(r.actor_name, 0) + 1
            type_counter[r.event_type] = type_counter.get(r.event_type, 0) + 1
            ot = translate_object_type(r.object_type)
            by_object_type_counter[ot] = by_object_type_counter.get(ot, 0) + 1
            d = r.event_time.date().isoformat()
            by_day_counter[d] = by_day_counter.get(d, 0) + 1

        summary = {
            "total_events": len(rows),
            "events_returned": len(rendered_events),
            "by_significance": {
                "high": len(by_significance["high"]),
                "medium": len(by_significance["medium"]),
                "low": len(by_significance["low"]),
            },
            "by_object_type": by_object_type_counter,
            "top_actors": sorted(
                actor_counter.items(), key=lambda kv: kv[1], reverse=True
            )[:5],
            "top_event_types": sorted(
                type_counter.items(), key=lambda kv: kv[1], reverse=True
            )[:8],
            "by_day": sorted(by_day_counter.items()),
        }

        days = max(1, (end_date - start_date).days)

        # Deep tier — pull cohort aggregates so the analyst can answer "what
        # kinds of changes work here?" alongside per-event detail. Bounded
        # cost (≤ 30 events per cohort × ~10 event types).
        cohorts_data: list[dict] = []
        try:
            cohorts = compute_cohorts(
                self.db, self.organization_id, days=max(days, 90)
            )
            for c in cohorts:
                cohorts_data.append({
                    "event_type": c.event_type,
                    "sample_size": c.sample_size,
                    "wins": c.wins,
                    "regressions": c.regressions,
                    "median_cpl_delta_pct": c.median_cpl_delta_pct,
                    "median_leads_delta_abs": c.median_leads_delta_abs,
                })
        except Exception as e:  # noqa: BLE001
            logger.debug(f"cohort compute failed in analyst fetcher: {e}")

        # Funnel data for the top high-impact event — gives Claude a concrete
        # admit-cycle exemplar to reference without computing N funnels.
        funnel_exemplar: Optional[dict] = None
        if selected and include_impact:
            top_event = next(
                (e for e in selected if classify_significance(e.event_type) == "high"
                 and (e.object_type or "").upper() != "ACCOUNT"),
                None,
            )
            if top_event is not None:
                try:
                    reports = compute_multi_window_impact(self.db, top_event)
                    if reports:
                        # Pick the 60d window (admit-cycle horizon).
                        sixty = next((r for r in reports if r.window_days == 60), reports[-1])
                        funnel_exemplar = self._funnel_for_analyst(top_event, sixty)
                except Exception as e:  # noqa: BLE001
                    logger.debug(f"multi-window compute failed: {e}")

        result = {
            "events": rendered_events,
            "summary": summary,
            "cohorts": cohorts_data,
            "funnel_exemplar": funnel_exemplar,
            "window": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "days": days,
            },
            "prompt_section": self._format_prompt_section(
                rendered_events, summary, days, cohorts_data, funnel_exemplar
            ),
        }
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _empty_change_events_response() -> Dict[str, Any]:
        return {
            "events": [],
            "summary": {
                "total_events": 0,
                "events_returned": 0,
                "by_significance": {"high": 0, "medium": 0, "low": 0},
                "by_object_type": {},
                "top_actors": [],
                "top_event_types": [],
                "by_day": [],
            },
            "window": None,
            "prompt_section": "",
        }

    @staticmethod
    def _render_event_for_analyst(ev: MetaAdsChangeEvent) -> Dict[str, Any]:
        rendered = render_event(
            ev.event_type,
            safe_payload(ev.extra_data),
            ev.translated_event_type,
        )
        return {
            "event_id": ev.id,
            "event_time": ev.event_time.isoformat() if ev.event_time else None,
            "event_type": ev.event_type,
            "object_id": ev.object_id,
            "object_type": translate_object_type(ev.object_type),
            "object_name": ev.object_name,
            "account_id": ev.account_id,
            "actor_name": ev.actor_name,
            "actor_id": ev.actor_id,
            "significance": classify_significance(ev.event_type),
            "headline": rendered.get("headline", ""),
            "diff": rendered.get("diff", []),
        }

    @staticmethod
    def _impact_for_analyst(report) -> Optional[Dict[str, Any]]:
        if not report.applicable:
            return None
        if report.confidence in ("insufficient_data", "unavailable"):
            return None
        return {
            "window_days": report.window_days,
            "confidence": report.confidence,
            "co_event_count": report.co_event_count,
            "headline_metric": report.headline_metric,
            "headline_delta_pct": report.headline_delta_pct,
            "headline_is_improvement": report.headline_is_improvement,
            "spend_delta_pct": report.spend_delta_pct,
            "cpl_delta_pct": report.cpl_delta_pct,
            "leads_delta_abs": report.leads_delta_abs,
            "leads_pre_count": report.leads_pre_count,
            "leads_post_count": report.leads_post_count,
        }

    @staticmethod
    def _funnel_for_analyst(event: MetaAdsChangeEvent, report) -> Dict[str, Any]:
        """One funnel exemplar — surfaced verbatim into the prompt section
        so Claude can quote 'admit-cycle impact in this org typically follows
        budget bumps within 60 days, e.g. event X drove 2 admits worth $Y'."""
        return {
            "event_id": event.id,
            "event_type": event.event_type,
            "object_id": event.object_id,
            "object_name": event.object_name,
            "actor_name": event.actor_name,
            "window_days": report.window_days,
            "confidence": report.confidence,
            "leads_pre": report.funnel.leads_pre if report.funnel else None,
            "leads_post": report.funnel.leads_post if report.funnel else None,
            "leads_delta": report.funnel.leads_delta if report.funnel else None,
            "admits_pre": report.funnel.admits_pre if report.funnel else None,
            "admits_post": report.funnel.admits_post if report.funnel else None,
            "admits_delta": report.funnel.admits_delta if report.funnel else None,
            "revenue_delta": report.funnel.revenue_delta if report.funnel else None,
            "cpa_delta_pct": report.funnel.cpa_delta_pct if report.funnel else None,
            "baseline_available": report.baseline.available if report.baseline else False,
            "adjusted_cpl_delta_pct": (
                report.baseline.adjusted_cpl_delta_pct if report.baseline else None
            ),
        }

    def _format_prompt_section(
        self,
        events: List[Dict[str, Any]],
        summary: Dict[str, Any],
        days: int,
        cohorts: Optional[List[Dict[str, Any]]] = None,
        funnel_exemplar: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Render a system-prompt-ready section the analyst can quote from.

        Designed to be a few hundred tokens at most — the analyst pulls
        the structured `events` array via its tool surface for deep dives;
        this section is the at-a-glance summary that fits in the prompt.
        """
        if not events:
            return ""

        lines: List[str] = []
        lines.append(f"## RECENT META ADS CHANGES (last {days} days)")
        lines.append("")
        lines.append(
            f"{summary['total_events']} total events · "
            f"{summary['by_significance']['high']} high-impact · "
            f"{summary['events_returned']} included below"
        )
        if summary["top_actors"]:
            actors_text = ", ".join(f"{a} ({n})" for a, n in summary["top_actors"][:3])
            lines.append(f"Top actors: {actors_text}")
        if summary["top_event_types"]:
            types_text = ", ".join(
                f"{t.replace('_', ' ')} ({n})" for t, n in summary["top_event_types"][:5]
            )
            lines.append(f"Top event types: {types_text}")
        lines.append("")

        # Show only HIGH events in the prompt section — they're the ones
        # the analyst should bring up unprompted. Cap at 15 lines so the
        # section stays under ~1000 tokens.
        high_events = [e for e in events if e.get("significance") == "high"]
        if not high_events:
            return "\n".join(lines)

        # Cohort section — pattern-level "what kinds of changes work" data.
        # Top-of-mind for Claude when the user asks general "what works?" or
        # comparative questions.
        if cohorts:
            lines.append("Cohort patterns (90-day median impact by event_type):")
            for c in cohorts[:6]:
                cpl_chip = ""
                if c.get("median_cpl_delta_pct") is not None:
                    v = c["median_cpl_delta_pct"]
                    cpl_chip = f" median CPL {'+' if v > 0 else ''}{v:.0f}%"
                lines.append(
                    f"- {c['event_type'].replace('_', ' ')}: "
                    f"n={c['sample_size']}, {c['wins']}W/{c['regressions']}L"
                    f"{cpl_chip}"
                )
            lines.append("")

        # Funnel exemplar — gives Claude a concrete admit-cycle reference.
        if funnel_exemplar:
            fe = funnel_exemplar
            admits = fe.get("admits_delta")
            revenue = fe.get("revenue_delta")
            adj_cpl = fe.get("adjusted_cpl_delta_pct")
            lines.append("Admit-cycle funnel exemplar (60-day post-event):")
            line = f"- {fe.get('event_type', '').replace('_', ' ')}"
            if fe.get("object_name"):
                line += f" on {fe['object_name']}"
            if admits is not None:
                line += f" → {'+' if admits >= 0 else ''}{admits} admits"
            if revenue is not None and revenue != 0:
                line += f", revenue {'+' if revenue >= 0 else ''}${revenue:,.0f}"
            if adj_cpl is not None:
                line += f", baseline-adjusted CPL {'+' if adj_cpl > 0 else ''}{adj_cpl:.0f}%"
            lines.append(line)
            lines.append(
                "(Admit lookback joins crm_enhancement via organization_meta_leads.meta_lead_id.)"
            )
            lines.append("")

        lines.append("Highest-impact changes (most recent first):")
        for ev in high_events[:15]:
            impact_chip = ""
            imp = ev.get("impact")
            if imp:
                if imp.get("headline_metric") == "leads":
                    n = imp.get("leads_delta_abs") or 0
                    if n:
                        impact_chip = f" → {'+' if n > 0 else ''}{n} leads"
                else:
                    v = imp.get("headline_delta_pct")
                    if v is not None:
                        metric = imp.get("headline_metric", "").upper()
                        impact_chip = f" → {metric} {'+' if v > 0 else ''}{v:.0f}%"
                impact_chip += f" ({imp['confidence']})"
            actor_chip = f" by {ev['actor_name']}" if ev.get("actor_name") else ""
            date_chip = ""
            if ev.get("event_time"):
                try:
                    date_chip = f" on {ev['event_time'][:10]}"
                except Exception:  # noqa: BLE001
                    pass
            obj_chip = (
                f" ({ev.get('object_type')}: {ev.get('object_name')})"
                if ev.get("object_name")
                else ""
            )
            lines.append(f"- {ev.get('headline', '(no headline)')}{obj_chip}{actor_chip}{date_chip}{impact_chip}")
        return "\n".join(lines)


__all__ = ["MetaChangeEventFetcherMixin"]
