"""
Adapters that project already-fetched tool-output dicts into structured blocks.

These are PURE functions. They do no DB work, no Claude calls, no data
fetching, no mutation. The input is `executor.raw_tool_outputs` (populated by
AnalystToolExecutor as a side-effect of normal tool execution); the output
is a list of typed `Block` objects the route handler serializes into
additive SSE events.

If an adapter encounters a shape it doesn't recognize it returns an empty
list rather than raising — blocks are optional enhancement and must never
break the existing `content`/`data_summary`/`tool_call` stream.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from loguru import logger

from app.llm import methodology_rules
from app.llm.block_schemas import (
    Block,
    BlockEnvelope,
    ChartBlock,
    ChartSeries,
    ChartSeriesPoint,
    ComparisonSide,
    ComparisonSummaryBlock,
    ConversationalBridgeBlock,
    ConversationalOpenerBlock,
    ConversationalOutroBlock,
    DataPointer,
    DataSummaryBlock,
    FollowUpChip,
    FollowUpChipsBlock,
    HeadlineBlock,
    KeyTakeawaysBlock,
    KpiBlock,
    KpiItem,
    MethodologyCalloutBlock,
    RecommendationItem,
    RecommendationsBlock,
    TableBlock,
    TableColumn,
    TrendInflectionPoint,
    TrendSummaryBlock,
)
from app.llm.kpi_baselines import classify


def _new_block_id() -> str:
    return f"blk_{uuid.uuid4().hex[:12]}"


def _fmt_currency(v: Optional[float]) -> str:
    if v is None:
        return "—"
    try:
        return f"${float(v):,.0f}" if float(v) >= 100 else f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_int(v: Optional[float]) -> str:
    if v is None:
        return "—"
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return "—"


def _fmt_pct(v: Optional[float]) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.2f}%"
    except (TypeError, ValueError):
        return "—"


def _fmt_ratio(v: Optional[float]) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return "—"


def _provenance(tool: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
    return {"tool_name": tool, "tool_input": tool_input}


def _build_callout_blocks(tool_output: Dict[str, Any]) -> List[Block]:
    """Run methodology rules against a tool_output and wrap any fired callouts
    as MethodologyCalloutBlock instances.

    Synthesizes the fetched-summary shape rules expect (`{"tool": ...,
    "summary": ...}`) directly from the tool_output, so adapters don't need
    a separate fetched_summaries argument plumbed through.
    """
    tool = tool_output.get("tool", "")
    data = tool_output.get("data") or {}
    summary = data.get("summary") if isinstance(data, dict) else None
    rule_input: Dict[str, Any] = {
        "tool": tool,
        "summary": summary if isinstance(summary, dict) else {},
    }
    callouts = methodology_rules.evaluate(rule_input)
    blocks: List[Block] = []
    prov = _provenance(tool, tool_output.get("tool_input") or {})
    for c in callouts:
        blocks.append(
            MethodologyCalloutBlock(
                block_id=_new_block_id(),
                title="Methodology note",
                provenance=prov,
                severity=c.severity,  # type: ignore[arg-type]
                platform=c.platform,
                body=c.body,
                trigger_rule=c.trigger_rule,
            )
        )
    return blocks


# ---------- Confidence reasoning ----------
#
# For Phase 1 Track C: every numeric KPI/Headline gets an optional one-line
# explanation of why the number is what it is. The string is rendered by
# ConfidenceChip's hover tooltip on the frontend. We build it from three
# signals already present in the fetcher's summary dict:
#
#   1. Sample size — total leads / total clicks / total calls (pick the
#      most relevant for the platform).
#   2. Freshness — `last_synced_at` / `days_stale` from the freshness keys
#      already extracted by `_extract_freshness`. Missing-day flags from
#      `warnings` / `anomaly_flags` add a caveat when present.
#   3. Optional band context — if the metric has a baseline in
#      kpi_baselines.yaml AND the value falls in the "review" or "action"
#      band, mention the band so the user understands why we flagged it.
#
# Each helper returns a string OR None. `None` means "no chip" — the
# frontend hides the icon entirely.

def _sample_size_phrase(
    summary: Dict[str, Any],
    *,
    primary_keys: tuple[str, ...],
    label: str,
) -> Optional[str]:
    """Find the first non-zero key from `primary_keys` and format
    "based on N {label}". Returns None if every candidate is zero/missing."""
    for k in primary_keys:
        v = summary.get(k)
        if isinstance(v, (int, float)) and v > 0:
            try:
                return f"based on {int(v):,} {label}"
            except (TypeError, ValueError):
                continue
    return None


def _freshness_phrase(summary: Dict[str, Any]) -> Optional[str]:
    """Return a short phrase about freshness if the data is stale.
    Reads the same shapes as `_extract_freshness` does for the
    DataSummaryBlock — keeps phrasing consistent across surfaces."""
    fresh = _extract_freshness(summary)
    if not fresh:
        return None
    days = fresh.get("days_stale")
    if isinstance(days, (int, float)):
        days_int = int(days)
        if days_int <= 0:
            return "data is current"
        if days_int == 1:
            return "data is 1 day old"
        if days_int <= 3:
            return f"data is {days_int} days old"
        return f"data is {days_int} days stale"
    return None


def _missing_days_phrase(summary: Dict[str, Any]) -> Optional[str]:
    """Surface a missing-days caveat if the warnings/anomaly_flags hint at
    it. We don't try to be clever — any `missing` substring in a warning
    string is enough to mention it."""
    warnings = _extract_warnings(summary)
    for w in warnings:
        wl = w.lower()
        if "missing" in wl or "gap" in wl or "incomplete" in wl:
            return w
    return None


# Map a (platform_short, summary_key) → (kpi_baselines platform, metric)
# tuple. Only metrics with bands defined in kpi_baselines.yaml need to be
# here — others won't get a band hint. Lower-case "platform_short" is the
# platform key used in summary dicts (e.g. "google", "meta").
_BAND_METRIC_MAP: Dict[tuple[str, str], tuple[str, str]] = {
    ("google_ads", "overall_cpa"): ("google_ads", "cpa"),
    ("google_ads", "overall_ctr"): ("google_ads", "ctr"),
    ("meta_ads", "overall_cpl"): ("meta_ads", "cpl"),
    ("meta_ads", "overall_ctr"): ("meta_ads", "ctr"),
    ("meta_ads", "overall_cpm"): ("meta_ads", "cpm"),
    ("meta_ads", "overall_frequency"): ("meta_ads", "frequency"),
    ("ctm", "answer_rate"): ("ctm", "connect_rate"),
    ("ctm", "transfer_rate"): ("ctm", "transfer_rate"),
}


def _band_phrase(platform: str, summary_key: str, value: Optional[float]) -> Optional[str]:
    """If the metric maps to a baseline AND the value falls in a 'review'
    or 'action' band, return a short qualifier. We deliberately stay
    silent for 'good'/'excellent' — the chip is meant to flag concern,
    not boast."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    pair = _BAND_METRIC_MAP.get((platform, summary_key))
    if not pair:
        return None
    bp, bm = pair
    res = classify(bp, bm, v)
    if not res:
        return None
    if res.band not in ("review", "action"):
        return None
    return f"{res.band_label.lower()} band for behavioral health"


def _build_confidence_reasoning(
    summary: Dict[str, Any],
    *,
    sample_keys: tuple[str, ...],
    sample_label: str,
    band_platform: Optional[str] = None,
    band_summary_key: Optional[str] = None,
) -> Optional[str]:
    """Assemble a one-line reasoning string.

    Returns None when none of the signals fire — the chip then renders
    nothing for that metric (preserves the no-chip default)."""
    parts: List[str] = []
    sp = _sample_size_phrase(summary, primary_keys=sample_keys, label=sample_label)
    if sp:
        parts.append(sp)
    fp = _freshness_phrase(summary)
    if fp:
        parts.append(fp)
    mp = _missing_days_phrase(summary)
    if mp:
        parts.append(mp)
    if band_platform and band_summary_key:
        bp = _band_phrase(band_platform, band_summary_key, summary.get(band_summary_key))
        if bp:
            parts.append(bp)
    if not parts:
        return None
    return "; ".join(parts)


# Per-volume-key thresholds for the high/medium boundary. Chosen so a
# typical week of behavioral-health search traffic (≥1k clicks, ≥100 leads,
# ≥200 calls) qualifies as "high" sample, while smaller windows default
# to medium.
_HIGH_SAMPLE_THRESHOLDS: Dict[str, float] = {
    "total_clicks": 1000,
    "total_conversions": 100,
    "total_leads": 100,
    "total_calls": 200,
}


def _classify_confidence_level(
    summary: Dict[str, Any],
    *,
    sample_keys: tuple[str, ...],
    band_platform: Optional[str] = None,
    band_summary_key: Optional[str] = None,
) -> str:
    """Derive a high/medium/low confidence level from data-quality signals.

    Rules:
      • low  — any meaningful sample key < 10, OR a missing-days/gap
               warning is present, OR data is ≥7 days stale.
      • high — sample meets the per-key threshold AND data is current
               (≤1 day) AND no missing-days warning AND no review/action
               band qualifier.
      • medium — everything else (the safe middle).
    """
    # ---- Low signals (any one is sufficient) ----
    # Sample size: pick the first present primary key.
    sample_val: Optional[float] = None
    sample_key_hit: Optional[str] = None
    for k in sample_keys:
        v = summary.get(k)
        if isinstance(v, (int, float)):
            sample_val = float(v)
            sample_key_hit = k
            break
    if sample_val is not None and sample_val < 10:
        return "low"

    # Missing-days / gap warning.
    if _missing_days_phrase(summary):
        return "low"

    # Freshness: ≥7 days stale → low.
    fresh = _extract_freshness(summary)
    days_stale = fresh.get("days_stale") if fresh else None
    if isinstance(days_stale, (int, float)) and days_stale >= 7:
        return "low"

    # ---- High signals (must clear all gates) ----
    high_sample = (
        sample_val is not None
        and sample_key_hit is not None
        and sample_val >= _HIGH_SAMPLE_THRESHOLDS.get(sample_key_hit, 1000)
    )
    current = isinstance(days_stale, (int, float)) and days_stale <= 1
    no_band_concern = True
    if band_platform and band_summary_key:
        bp = _band_phrase(
            band_platform, band_summary_key, summary.get(band_summary_key)
        )
        # _band_phrase only returns a string for 'review' or 'action' —
        # presence of any qualifier means the metric is outside the
        # comfortable band.
        no_band_concern = bp is None
    if high_sample and current and no_band_concern:
        return "high"

    return "medium"


# ---------- Google Ads ----------

def adapt_google_ads(tool_output: Dict[str, Any]) -> List[Block]:
    """Build blocks from the Google Ads fetcher result.

    Produces, when data is present:
      - KpiBlock with cost/clicks/conversions/CTR/ROAS
      - TableBlock of top campaigns by cost (up to 10 rows)
      - TableBlock of top keywords by cost (up to 10 rows)
    Safe on missing sections.
    """
    out: List[Block] = []
    data = tool_output.get("data") or {}
    summary = data.get("summary") or {}
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    date_range = tool_output.get("tool_input", {}) or {}
    date_hint = _date_hint(date_range)

    # Build reasoning helpers for Google Ads — sample size keyed off
    # total_clicks (the most visible volume signal for search), and the
    # band-aware metrics are CTR + CPA.
    def _g_reason(band_key: Optional[str]) -> Optional[str]:
        return _build_confidence_reasoning(
            summary,
            sample_keys=("total_clicks", "total_conversions", "total_leads"),
            sample_label="clicks",
            band_platform="google_ads" if band_key else None,
            band_summary_key=band_key,
        )

    kpi_items: List[KpiItem] = []
    if "total_cost" in summary:
        kpi_items.append(
            KpiItem(
                label="Total spend",
                value=_fmt_currency(summary.get("total_cost")),
                format="currency",
                confidence_reasoning=_g_reason(None),
            )
        )
    if "total_clicks" in summary:
        kpi_items.append(
            KpiItem(
                label="Clicks",
                value=_fmt_int(summary.get("total_clicks")),
                format="number",
                confidence_reasoning=_g_reason(None),
            )
        )
    if "total_conversions" in summary:
        kpi_items.append(
            KpiItem(
                label="Conversions",
                value=_fmt_ratio(summary.get("total_conversions")),
                format="number",
                confidence_reasoning=_g_reason(None),
            )
        )
    if "overall_ctr" in summary:
        kpi_items.append(
            KpiItem(
                label="CTR",
                value=_fmt_pct(summary.get("overall_ctr")),
                format="percent",
                confidence_reasoning=_g_reason("overall_ctr"),
            )
        )
    if "overall_cpa" in summary:
        kpi_items.append(
            KpiItem(
                label="CPA",
                value=_fmt_currency(summary.get("overall_cpa")),
                format="currency",
                confidence_reasoning=_g_reason("overall_cpa"),
            )
        )
    if "overall_roas" in summary:
        kpi_items.append(
            KpiItem(
                label="ROAS",
                value=_fmt_ratio(summary.get("overall_roas")),
                confidence_reasoning=_g_reason(None),
            )
        )
    if kpi_items:
        out.append(
            KpiBlock(
                block_id=_new_block_id(),
                title="Google Ads — headline metrics",
                subtitle=date_hint,
                provenance=prov,
                items=kpi_items,
            )
        )

    campaigns = data.get("campaign_performance") or data.get("ad_group_performance") or []
    if isinstance(campaigns, list) and campaigns:
        rows = sorted(
            campaigns,
            key=lambda c: c.get("cost", 0) or 0,
            reverse=True,
        )[:10]
        if rows:
            out.append(
                TableBlock(
                    block_id=_new_block_id(),
                    title="Top Google campaigns by spend",
                    subtitle=f"{len(campaigns)} campaigns · {date_hint}" if date_hint else f"{len(campaigns)} campaigns",
                    provenance=prov,
                    columns=[
                        TableColumn(key="campaign_name", label="Campaign", format="text"),
                        TableColumn(key="cost", label="Spend", format="currency", align="right"),
                        TableColumn(key="clicks", label="Clicks", format="number", align="right"),
                        TableColumn(key="conversions", label="Conv.", format="number", align="right"),
                        TableColumn(key="ctr", label="CTR", format="percent", align="right"),
                    ],
                    rows=[_project_campaign_row(r) for r in rows],
                    total_rows=len(campaigns),
                )
            )

    keywords = data.get("keyword_performance") or []
    if isinstance(keywords, list) and keywords:
        rows = sorted(keywords, key=lambda k: k.get("cost", 0) or 0, reverse=True)[:10]
        if rows:
            out.append(
                TableBlock(
                    block_id=_new_block_id(),
                    title="Top keywords by spend",
                    subtitle=f"{len(keywords)} keywords",
                    provenance=prov,
                    columns=[
                        TableColumn(key="keyword_text", label="Keyword", format="text"),
                        TableColumn(key="cost", label="Spend", format="currency", align="right"),
                        TableColumn(key="clicks", label="Clicks", format="number", align="right"),
                        TableColumn(key="conversions", label="Conv.", format="number", align="right"),
                        TableColumn(key="quality_score", label="QS", format="number", align="right"),
                    ],
                    rows=[_project_keyword_row(r) for r in rows],
                    total_rows=len(keywords),
                )
            )

    out.extend(_build_callout_blocks(tool_output))
    return out


def _project_campaign_row(c: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "campaign_name": c.get("campaign_name") or c.get("name") or c.get("ad_group_name") or "—",
        "cost": c.get("cost"),
        "clicks": c.get("clicks"),
        "conversions": c.get("conversions"),
        "ctr": c.get("ctr"),
    }


def _project_keyword_row(k: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "keyword_text": k.get("keyword_text") or k.get("text") or "—",
        "cost": k.get("cost"),
        "clicks": k.get("clicks"),
        "conversions": k.get("conversions"),
        "quality_score": k.get("quality_score"),
    }


# ---------- Meta Ads ----------

def adapt_meta_ads(tool_output: Dict[str, Any]) -> List[Block]:
    out: List[Block] = []
    data = tool_output.get("data") or {}
    summary = data.get("summary") or {}
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    date_hint = _date_hint(tool_output.get("tool_input") or {})

    def _m_reason(band_key: Optional[str]) -> Optional[str]:
        return _build_confidence_reasoning(
            summary,
            sample_keys=("total_leads", "total_clicks", "total_impressions"),
            sample_label="leads",
            band_platform="meta_ads" if band_key else None,
            band_summary_key=band_key,
        )

    kpi_items: List[KpiItem] = []
    if "total_spend" in summary:
        kpi_items.append(KpiItem(
            label="Spend", value=_fmt_currency(summary.get("total_spend")),
            format="currency", confidence_reasoning=_m_reason(None),
        ))
    if "total_leads" in summary:
        kpi_items.append(KpiItem(
            label="Leads", value=_fmt_int(summary.get("total_leads")),
            format="number", confidence_reasoning=_m_reason(None),
        ))
    if summary.get("overall_cpl") is not None:
        kpi_items.append(KpiItem(
            label="CPL", value=_fmt_currency(summary.get("overall_cpl")),
            format="currency", confidence_reasoning=_m_reason("overall_cpl"),
        ))
    if "overall_ctr" in summary:
        kpi_items.append(KpiItem(
            label="CTR", value=_fmt_pct(summary.get("overall_ctr")),
            format="percent", confidence_reasoning=_m_reason("overall_ctr"),
        ))
    if "overall_frequency" in summary:
        kpi_items.append(KpiItem(
            label="Frequency", value=_fmt_ratio(summary.get("overall_frequency")),
            confidence_reasoning=_m_reason("overall_frequency"),
        ))
    if "total_impressions" in summary:
        kpi_items.append(KpiItem(
            label="Impressions", value=_fmt_int(summary.get("total_impressions")),
            format="number", confidence_reasoning=_m_reason(None),
        ))
    if kpi_items:
        out.append(
            KpiBlock(
                block_id=_new_block_id(),
                title="Meta Ads — headline metrics",
                subtitle=date_hint,
                provenance=prov,
                items=kpi_items,
            )
        )

    campaigns = data.get("campaigns") or []
    if isinstance(campaigns, list) and campaigns:
        rows = sorted(campaigns, key=lambda c: c.get("spend", 0) or 0, reverse=True)[:10]
        if rows:
            out.append(
                TableBlock(
                    block_id=_new_block_id(),
                    title="Top Meta campaigns by spend",
                    subtitle=f"{len(campaigns)} campaigns · {date_hint}" if date_hint else f"{len(campaigns)} campaigns",
                    provenance=prov,
                    columns=[
                        TableColumn(key="name", label="Campaign", format="text"),
                        TableColumn(key="spend", label="Spend", format="currency", align="right"),
                        TableColumn(key="leads", label="Leads", format="number", align="right"),
                        TableColumn(key="cpl", label="CPL", format="currency", align="right"),
                        TableColumn(key="ctr", label="CTR", format="percent", align="right"),
                    ],
                    rows=[_project_meta_campaign_row(r) for r in rows],
                    total_rows=len(campaigns),
                )
            )

    daily_trends = data.get("daily_trends") or []
    if isinstance(daily_trends, list) and len(daily_trends) >= 2:
        spend_points = [
            ChartSeriesPoint(x=row.get("date"), y=float(row.get("spend") or 0))
            for row in daily_trends
            if row.get("date") is not None
        ]
        leads_points = [
            ChartSeriesPoint(x=row.get("date"), y=float(row.get("leads") or 0))
            for row in daily_trends
            if row.get("date") is not None
        ]
        if spend_points:
            out.append(
                ChartBlock(
                    block_id=_new_block_id(),
                    title="Meta daily trend",
                    subtitle=f"{len(daily_trends)} days",
                    provenance=prov,
                    chart_type="line",
                    series=[
                        ChartSeries(name="Spend", data=spend_points),
                        *(
                            [ChartSeries(name="Leads", data=leads_points)]
                            if leads_points
                            else []
                        ),
                    ],
                    x_label="Date",
                    y_label="Value",
                )
            )

    out.extend(_build_callout_blocks(tool_output))
    return out


def _project_meta_campaign_row(c: Dict[str, Any]) -> Dict[str, Any]:
    spend = c.get("spend") or 0
    leads = c.get("leads") or 0
    cpl = (spend / leads) if leads else None
    return {
        "name": c.get("name") or c.get("campaign_name") or "—",
        "spend": spend,
        "leads": leads,
        "cpl": cpl,
        "ctr": c.get("ctr"),
    }


# ---------- GA4 ----------

def adapt_ga4(tool_output: Dict[str, Any]) -> List[Block]:
    out: List[Block] = []
    data = tool_output.get("data") or {}
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    date_hint = _date_hint(tool_output.get("tool_input") or {})

    # GA4 fetcher returns sections keyed by name; the "summary" section (if
    # present) is the one we render as KPIs.
    summary = data.get("summary") or {}
    if isinstance(summary, dict) and summary:
        items: List[KpiItem] = []
        if "sessions" in summary:
            items.append(KpiItem(label="Sessions", value=_fmt_int(summary.get("sessions")), format="number"))
        if "users" in summary or "total_users" in summary:
            items.append(
                KpiItem(
                    label="Users",
                    value=_fmt_int(summary.get("users") or summary.get("total_users")),
                    format="number",
                )
            )
        if "bounce_rate" in summary:
            items.append(KpiItem(label="Bounce rate", value=_fmt_pct(summary.get("bounce_rate")), format="percent"))
        if "avg_session_duration" in summary:
            items.append(
                KpiItem(
                    label="Avg session",
                    value=_fmt_ratio(summary.get("avg_session_duration")),
                    format="duration",
                )
            )
        if items:
            out.append(
                KpiBlock(
                    block_id=_new_block_id(),
                    title="GA4 — website overview",
                    subtitle=date_hint,
                    provenance=prov,
                    items=items,
                )
            )

    return out


# ---------- Salesforce ----------

def adapt_salesforce(tool_output: Dict[str, Any]) -> List[Block]:
    out: List[Block] = []
    data = tool_output.get("data") or {}
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    date_hint = _date_hint(tool_output.get("tool_input") or {})

    funnel = data.get("funnel") or {}
    if isinstance(funnel, dict) and funnel:
        # funnel keys are stage names → counts
        counts: Dict[str, Any] = {}
        for k in ("new", "pending_vob", "viable_vob", "pitched", "admitted"):
            if k in funnel:
                counts[k] = funnel[k]
        if counts:
            items = [
                KpiItem(label=k.replace("_", " ").title(), value=_fmt_int(v), format="number")
                for k, v in counts.items()
            ]
            out.append(
                KpiBlock(
                    block_id=_new_block_id(),
                    title="Salesforce funnel",
                    subtitle=date_hint,
                    provenance=prov,
                    items=items,
                )
            )

    source_breakdown = data.get("source_breakdown") or {}
    groups = source_breakdown.get("groups") if isinstance(source_breakdown, dict) else None
    if isinstance(groups, list) and groups:
        rows = [
            {
                "group": g.get("group_label") or g.get("group") or "—",
                "leads": g.get("total_leads") or g.get("leads"),
                "admits": g.get("admitted"),
                "admit_rate": g.get("admit_rate"),
            }
            for g in groups
        ]
        out.append(
            TableBlock(
                block_id=_new_block_id(),
                title="Lead source groups",
                subtitle=date_hint,
                provenance=prov,
                columns=[
                    TableColumn(key="group", label="Source group", format="text"),
                    TableColumn(key="leads", label="Leads", format="number", align="right"),
                    TableColumn(key="admits", label="Admits", format="number", align="right"),
                    TableColumn(key="admit_rate", label="Admit %", format="percent", align="right"),
                ],
                rows=rows,
                total_rows=len(groups),
            )
        )

    owners = data.get("owners") or {}
    owners_list = owners.get("owners") if isinstance(owners, dict) else None
    if isinstance(owners_list, list) and owners_list:
        out.append(
            TableBlock(
                block_id=_new_block_id(),
                title="Top owners by admit rate",
                subtitle=f"{owners.get('total_owners', len(owners_list))} owners",
                provenance=prov,
                columns=[
                    TableColumn(key="owner_name", label="Owner", format="text"),
                    TableColumn(key="total_leads", label="Leads", format="number", align="right"),
                    TableColumn(key="admitted", label="Admits", format="number", align="right"),
                    TableColumn(key="admit_rate", label="Admit %", format="percent", align="right"),
                ],
                rows=owners_list[:15],
                total_rows=len(owners_list),
            )
        )

    out.extend(_build_callout_blocks(tool_output))
    return out


# ---------- Call notes ----------

def adapt_call_notes(tool_output: Dict[str, Any]) -> List[Block]:
    out: List[Block] = []
    data = tool_output.get("data") or {}
    results = data.get("results") or []
    if not isinstance(results, list) or not results:
        return out

    query = data.get("query") or "call notes"
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    rows = []
    for r in results[:20]:
        rows.append(
            {
                "similarity": r.get("similarity"),
                "admitted": bool(r.get("admitted")),
                "call_note": (r.get("call_note") or "")[:300],
                "campaign": r.get("campaign"),
            }
        )

    out.append(
        TableBlock(
            block_id=_new_block_id(),
            title=f"Call notes matching “{query}”",
            subtitle=f"{len(results)} matches",
            provenance=prov,
            columns=[
                TableColumn(key="admitted", label="Admit?", format="text"),
                TableColumn(key="similarity", label="Sim.", format="number", align="right"),
                TableColumn(key="call_note", label="Note", format="text"),
                TableColumn(key="campaign", label="Campaign", format="text"),
            ],
            rows=rows,
            total_rows=len(results),
        )
    )
    return out


# ---------- Dialer ----------

def adapt_dialer(tool_output: Dict[str, Any]) -> List[Block]:
    out: List[Block] = []
    data = tool_output.get("data") or {}
    prov = _provenance(tool_output["tool"], tool_output.get("tool_input") or {})
    date_hint = _date_hint(tool_output.get("tool_input") or {})

    summary = data.get("summary") or {}
    if isinstance(summary, dict) and summary:
        def _d_reason(band_key: Optional[str]) -> Optional[str]:
            return _build_confidence_reasoning(
                summary,
                sample_keys=("total_calls",),
                sample_label="calls",
                band_platform="ctm" if band_key else None,
                band_summary_key=band_key,
            )

        items = []
        if "total_calls" in summary:
            items.append(KpiItem(
                label="Total calls", value=_fmt_int(summary.get("total_calls")),
                format="number", confidence_reasoning=_d_reason(None),
            ))
        if "answer_rate" in summary:
            items.append(KpiItem(
                label="Answer rate", value=_fmt_pct(summary.get("answer_rate")),
                format="percent", confidence_reasoning=_d_reason("answer_rate"),
            ))
        if "transfer_rate" in summary:
            items.append(KpiItem(
                label="Transfer rate", value=_fmt_pct(summary.get("transfer_rate")),
                format="percent", confidence_reasoning=_d_reason("transfer_rate"),
            ))
        if "active_reps" in summary:
            items.append(KpiItem(
                label="Active reps", value=_fmt_int(summary.get("active_reps")),
                format="number", confidence_reasoning=_d_reason(None),
            ))
        if items:
            out.append(
                KpiBlock(
                    block_id=_new_block_id(),
                    title="Power Dialer — overview",
                    subtitle=date_hint,
                    provenance=prov,
                    items=items,
                )
            )

    rep_leaderboard = data.get("rep_leaderboard") or []
    if isinstance(rep_leaderboard, list) and rep_leaderboard:
        rows = rep_leaderboard[:15]
        out.append(
            TableBlock(
                block_id=_new_block_id(),
                title="Top reps",
                subtitle=date_hint,
                provenance=prov,
                columns=[
                    TableColumn(key="full_name", label="Rep", format="text"),
                    TableColumn(key="total_calls", label="Calls", format="number", align="right"),
                    TableColumn(key="answer_rate", label="Answer %", format="percent", align="right"),
                    TableColumn(key="transfer_rate", label="Transfer %", format="percent", align="right"),
                ],
                rows=rows,
                total_rows=len(rep_leaderboard),
            )
        )

    out.extend(_build_callout_blocks(tool_output))
    return out


# ---------- Phase 2: emit_takeaways synthesis tool ----------

_VALID_INTENTS = {
    "comparison",
    "trend",
    "diagnostic",
    "kpi_check",
    "how_to",
    "unknown",
}


def _coerce_kpi_items(metrics: Any) -> List[KpiItem]:
    """Best-effort coerce model-supplied metrics into KpiItem instances.

    Accepts a list of {label, value} dicts. Anything that doesn't have both
    fields is dropped silently — adapters must never raise.
    """
    if not isinstance(metrics, list):
        return []
    out: List[KpiItem] = []
    for m in metrics:
        if not isinstance(m, dict):
            continue
        label = m.get("label")
        value = m.get("value")
        if not isinstance(label, str) or not label.strip():
            continue
        if value is None:
            continue
        try:
            out.append(KpiItem(label=label, value=str(value)))
        except Exception:  # defensive: pydantic validation, etc.
            continue
    return out


def _build_comparison_block(
    tool_input: Dict[str, Any],
    prov: Dict[str, Any],
    date_hint: Optional[str],
) -> Optional[ComparisonSummaryBlock]:
    """Project tool_input.comparison into a ComparisonSummaryBlock.

    Returns None if the comparison field is missing, malformed, or has fewer
    than two well-formed sides.
    """
    comp = tool_input.get("comparison")
    if not isinstance(comp, dict):
        return None
    sides_in = comp.get("sides")
    if not isinstance(sides_in, list):
        return None

    coerced_sides: List[ComparisonSide] = []
    for s in sides_in:
        if not isinstance(s, dict):
            continue
        label = s.get("label")
        value = s.get("value")
        if not isinstance(label, str) or not label.strip():
            continue
        if value is None:
            continue
        try:
            coerced_sides.append(
                ComparisonSide(
                    label=label,
                    value=str(value),
                    metrics=_coerce_kpi_items(s.get("metrics")),
                )
            )
        except Exception:
            continue

    if len(coerced_sides) < 2:
        return None

    # Cap at 4 to satisfy the schema's max_length.
    coerced_sides = coerced_sides[:4]

    # Verdict: prefer the comparison-scoped verdict, then the top-level one.
    verdict = comp.get("verdict") or tool_input.get("verdict") or ""
    if not isinstance(verdict, str) or not verdict.strip():
        # Synthesize a minimal verdict so the schema is satisfied.
        verdict = f"{coerced_sides[0].label} vs {coerced_sides[1].label}"

    metric = comp.get("metric") if isinstance(comp.get("metric"), str) else None
    winner = comp.get("winner_label") if isinstance(comp.get("winner_label"), str) else None

    try:
        return ComparisonSummaryBlock(
            block_id=_new_block_id(),
            title="Comparison",
            subtitle=metric or date_hint,
            provenance=prov,
            sides=coerced_sides,
            winner_label=winner,
            verdict=verdict,
            metric=metric,
            date_range=date_hint,
        )
    except Exception:
        return None


def _build_trend_block(
    tool_input: Dict[str, Any],
    prov: Dict[str, Any],
    date_hint: Optional[str],
) -> Optional[TrendSummaryBlock]:
    """Project tool_input.trend into a TrendSummaryBlock.

    Returns None when the trend field is missing or has no valid direction.
    Series defaults to a single empty placeholder so the pydantic min_length=1
    constraint is honored even when the model didn't pass series data — the
    frontend's TrendSummaryBlockView is expected to gracefully handle empty
    series data.
    """
    trend = tool_input.get("trend")
    if not isinstance(trend, dict):
        return None
    direction = trend.get("direction")
    if direction not in ("up", "down", "flat", "mixed"):
        return None

    # Coerce inflection points
    inflections: List[TrendInflectionPoint] = []
    raw_pts = trend.get("inflection_points")
    if isinstance(raw_pts, list):
        for p in raw_pts:
            if not isinstance(p, dict):
                continue
            x = p.get("x")
            label = p.get("label")
            if x is None or not isinstance(label, str) or not label.strip():
                continue
            d = p.get("direction")
            if d not in ("up", "down", "flat", None):
                d = None
            try:
                inflections.append(
                    TrendInflectionPoint(x=x, label=label, direction=d)
                )
            except Exception:
                continue

    # Coerce series — schema requires min_length=1, so we always supply at
    # least one. Track 3 (frontend) renders gracefully when the series is empty.
    series_in = trend.get("series")
    coerced_series: List[ChartSeries] = []
    if isinstance(series_in, list):
        for s in series_in:
            if not isinstance(s, dict):
                continue
            name = s.get("name")
            data = s.get("data")
            if not isinstance(name, str) or not name.strip():
                continue
            points: List[ChartSeriesPoint] = []
            if isinstance(data, list):
                for pt in data:
                    if not isinstance(pt, dict):
                        continue
                    if pt.get("x") is None or pt.get("y") is None:
                        continue
                    try:
                        points.append(
                            ChartSeriesPoint(x=pt["x"], y=float(pt["y"]))
                        )
                    except (TypeError, ValueError):
                        continue
            try:
                coerced_series.append(ChartSeries(name=name, data=points))
            except Exception:
                continue
    if not coerced_series:
        # Placeholder series so min_length=1 is satisfied. The frontend
        # treats empty data as "no chart".
        coerced_series = [ChartSeries(name="series", data=[])]

    metric = trend.get("metric") if isinstance(trend.get("metric"), str) else None
    magnitude = trend.get("magnitude") if isinstance(trend.get("magnitude"), str) else None

    try:
        return TrendSummaryBlock(
            block_id=_new_block_id(),
            title="Trend",
            subtitle=metric or date_hint,
            provenance=prov,
            direction=direction,
            magnitude=magnitude,
            series=coerced_series,
            inflection_points=inflections,
            metric=metric,
            date_range=date_hint,
        )
    except Exception:
        return None


def adapt_emit_takeaways(tool_output: Dict[str, Any]) -> List[Block]:
    """Adapt the synthesis-tool's input into one or more blocks.

    `tool_output` shape (consistent with other adapters):
      {
        "tool": "emit_takeaways",
        "platform": ...,        # may be missing
        "tool_input": { ... },  # what Claude passed to emit_takeaways
        "summary": ...          # may be present from executor wrapping
      }

    Always emits a KeyTakeawaysBlock. Conditionally emits a
    ComparisonSummaryBlock when `tool_input.comparison.sides` is provided
    with len >= 2, and a TrendSummaryBlock when `tool_input.trend` is
    provided with at least direction set.

    Returns blocks in this order: [comparison_or_trend?, takeaways].
    Why: the comparison/trend blocks are hoisted into the hero by the
    frontend (Track 3) — emitting them first means they reach the client
    before the takeaways block.
    """
    out: List[Block] = []
    tool_input = tool_output.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return out

    prov = _provenance(tool_output.get("tool", "emit_takeaways"), tool_input)
    date_hint = _date_hint(tool_input)

    # ── Hero block first (comparison or trend) ─────────────────────────────
    # Emit at most one hero — if the model supplied both (unusual), prefer
    # comparison because the classifier should have picked one or the other.
    comparison_block = _build_comparison_block(tool_input, prov, date_hint)
    if comparison_block is not None:
        out.append(comparison_block)
    else:
        trend_block = _build_trend_block(tool_input, prov, date_hint)
        if trend_block is not None:
            out.append(trend_block)

    # ── Takeaways block (always emitted when bullets are well-formed) ──────
    raw_takeaways = tool_input.get("takeaways")
    if not isinstance(raw_takeaways, list):
        return out  # No bullets = no takeaways block (still keep any hero)

    # Coerce to non-empty strings; cap to 6 (schema max_length).
    bullets: List[str] = []
    for t in raw_takeaways:
        if isinstance(t, str) and t.strip():
            bullets.append(t.strip())
        elif t is not None:
            s = str(t).strip()
            if s:
                bullets.append(s)
        if len(bullets) >= 6:
            break
    if not bullets:
        return out  # min_length=1 in the schema — nothing to emit

    intent_in = tool_input.get("intent")
    if intent_in not in _VALID_INTENTS:
        intent_in = "unknown"

    verdict_in = tool_input.get("verdict")
    if not isinstance(verdict_in, str) or not verdict_in.strip():
        verdict_in = None

    try:
        out.append(
            KeyTakeawaysBlock(
                block_id=_new_block_id(),
                title="Key takeaways",
                subtitle=date_hint,
                provenance=prov,
                takeaways=bullets,
                verdict=verdict_in,
                intent=intent_in,
            )
        )
    except Exception as e:
        logger.warning(
            f"adapt_emit_takeaways: failed to build KeyTakeawaysBlock: {e}"
        )

    return out


# ---------- Dispatcher ----------

ADAPTER_BY_TOOL = {
    "fetch_google_ads_data": adapt_google_ads,
    "fetch_meta_ads_data": adapt_meta_ads,
    "fetch_ga4_website_data": adapt_ga4,
    "fetch_salesforce_data": adapt_salesforce,
    "search_call_notes": adapt_call_notes,
    "fetch_dialer_analytics": adapt_dialer,
    "emit_takeaways": adapt_emit_takeaways,
}


def adapt_tool_output(tool_output: Dict[str, Any]) -> List[Block]:
    """Route a single tool output through its adapter. Returns [] on any error."""
    adapter = ADAPTER_BY_TOOL.get(tool_output.get("tool", ""))
    if not adapter:
        return []
    try:
        return adapter(tool_output)
    except Exception as e:  # defensive: blocks must never break the stream
        logger.warning(
            f"Block adapter for {tool_output.get('tool')} failed: {e}. "
            f"Continuing without blocks for this tool."
        )
        return []


# ---------- Aggregate data_summary block ----------

_FACILITY_KEYS = ("facilities", "facility_names", "facility_ids")
_FRESHNESS_KEYS = ("last_synced_at", "freshness_hours", "days_stale", "data_through")
_WARNING_KEYS = ("warnings", "anomaly_flags")


def _coerce_facility_value(value: Any) -> List[str]:
    """Normalize a facility-shaped value into a list of strings.

    Accepts: list, tuple, str, dict (uses values()). Anything else → []."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        return [str(v) for v in value.values() if v not in (None, "")]
    if isinstance(value, (list, tuple, set)):
        out: List[str] = []
        for v in value:
            if v is None:
                continue
            if isinstance(v, (str, int, float)):
                s = str(v).strip()
                if s:
                    out.append(s)
            elif isinstance(v, dict):
                # Some upstream sources may emit [{"id": .., "name": ..}]
                name = v.get("name") or v.get("facility_name") or v.get("label")
                if name:
                    out.append(str(name))
        return out
    return []


def _extract_facilities(summary_dict: Dict[str, Any]) -> List[str]:
    """Pull facility names from a single summary dict using priority order."""
    # Per-summary, walk both the top-level and the nested "summary" sub-dict
    # — fetcher outputs vary on which level carries the facility names.
    candidates: List[Dict[str, Any]] = [summary_dict]
    nested = summary_dict.get("summary")
    if isinstance(nested, dict):
        candidates.append(nested)
    tool_input = summary_dict.get("tool_input")
    if isinstance(tool_input, dict):
        candidates.append(tool_input)

    for src in candidates:
        for key in _FACILITY_KEYS:
            if key in src and src[key] not in (None, "", [], {}):
                vals = _coerce_facility_value(src[key])
                if vals:
                    return vals
        # Fall back to a singular `facility_name` key on any candidate.
        single = src.get("facility_name") if isinstance(src, dict) else None
        if isinstance(single, str) and single.strip():
            return [single]
    return []


def _compute_days_stale(last_synced_at: Optional[str]) -> Optional[int]:
    """Best-effort ISO8601 → days-since-now. Returns None on parse failure."""
    if not last_synced_at or not isinstance(last_synced_at, str):
        return None
    try:
        ts = last_synced_at.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt
        return max(0, int(delta.total_seconds() // 86400))
    except (ValueError, TypeError):
        return None


def _extract_freshness(summary_dict: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pull a freshness sub-dict from a summary if any freshness-shaped key exists.

    Returns None if no freshness data is present, otherwise a dict with at
    least one of: last_synced_at, days_stale.
    """
    sources: List[Dict[str, Any]] = [summary_dict]
    nested = summary_dict.get("summary")
    if isinstance(nested, dict):
        sources.append(nested)
    freshness = summary_dict.get("freshness")
    if isinstance(freshness, dict):
        sources.insert(0, freshness)  # explicit freshness dict wins

    last_synced_at: Optional[str] = None
    days_stale: Optional[int] = None
    data_through: Optional[str] = None

    for src in sources:
        if not isinstance(src, dict):
            continue
        if last_synced_at is None and isinstance(src.get("last_synced_at"), str):
            last_synced_at = src["last_synced_at"]
        if days_stale is None and isinstance(src.get("days_stale"), (int, float)):
            days_stale = int(src["days_stale"])
        if days_stale is None and isinstance(src.get("freshness_hours"), (int, float)):
            days_stale = max(0, int(float(src["freshness_hours"]) // 24))
        if data_through is None and isinstance(src.get("data_through"), str):
            data_through = src["data_through"]

    if last_synced_at is None and days_stale is None and data_through is None:
        return None

    if days_stale is None and last_synced_at:
        days_stale = _compute_days_stale(last_synced_at)

    out: Dict[str, Any] = {}
    if last_synced_at is not None:
        out["last_synced_at"] = last_synced_at
    if days_stale is not None:
        out["days_stale"] = days_stale
    if data_through is not None:
        out["data_through"] = data_through
    return out or None


def _extract_warnings(summary_dict: Dict[str, Any]) -> List[str]:
    """Union warnings/anomaly_flags from top-level and nested summary."""
    out: List[str] = []
    sources: List[Dict[str, Any]] = [summary_dict]
    nested = summary_dict.get("summary")
    if isinstance(nested, dict):
        sources.append(nested)
    for src in sources:
        for key in _WARNING_KEYS:
            v = src.get(key)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
            elif isinstance(v, (list, tuple)):
                for w in v:
                    if isinstance(w, str) and w.strip():
                        out.append(w.strip())
    return out


def build_data_summary_block(
    fetched_summaries: List[Dict[str, Any]],
) -> Optional[DataSummaryBlock]:
    """Translate the existing `fetched_summaries` breadcrumb (unchanged) into a
    DataSummaryBlock. Produces a single block regardless of how many tools
    ran.

    Populates:
      - platforms_queried: dedup list of platform names (preserve first-seen order)
      - date_ranges: list of {start, end} dicts as emitted by fetchers
      - tools_executed: ordered list of tool names
      - facilities: union of facility names found across summaries (deduped)
      - warnings: union of `warnings` and `anomaly_flags` arrays/strings (deduped)
      - freshness: per-platform freshness dict; None if no platform exposes any
        freshness-shaped key. We only emit platforms that actually have data.
    """
    if not fetched_summaries:
        return None

    platforms: List[str] = []
    seen_platforms: set = set()
    date_ranges: List[dict] = []
    tools: List[str] = []
    warnings: List[str] = []
    seen_warnings: set = set()
    facilities: List[str] = []
    seen_facilities: set = set()
    freshness_by_platform: Dict[str, Dict[str, Any]] = {}

    for s in fetched_summaries:
        platform = s.get("platform") or s.get("tool") or "unknown"
        if platform not in seen_platforms:
            seen_platforms.add(platform)
            platforms.append(platform)
        tools.append(s.get("tool", "unknown"))
        if "date_range" in s:
            date_ranges.append(s["date_range"])

        for f in _extract_facilities(s):
            if f not in seen_facilities:
                seen_facilities.add(f)
                facilities.append(f)

        for w in _extract_warnings(s):
            if w not in seen_warnings:
                seen_warnings.add(w)
                warnings.append(w)

        fresh = _extract_freshness(s)
        if fresh and platform not in freshness_by_platform:
            freshness_by_platform[platform] = fresh

    return DataSummaryBlock(
        block_id=_new_block_id(),
        title="Data sources",
        subtitle=", ".join(platforms) if platforms else None,
        platforms_queried=platforms,
        date_ranges=date_ranges,
        tools_executed=tools,
        facilities=facilities,
        warnings=warnings,
        freshness=freshness_by_platform if freshness_by_platform else None,
    )


# ---------- Headline synthesis ----------

def synthesize_headline(
    fetched_summaries: List[Dict[str, Any]],
    user_message: str,
) -> Optional[HeadlineBlock]:
    """
    Build a deterministic headline block from the aggregated summaries.

    This is intentionally simple: it pulls the biggest signal out of the
    numbers the fetchers already computed and phrases it as a single-line
    hook for the hero banner. We do NOT call Claude here — the prose narration
    in `content` events is Claude's job. A deterministic headline keeps this
    function cheap, testable, and impossible to hallucinate.
    """
    if not fetched_summaries:
        return None

    # Find the first meaningful summary dict.
    body_parts: List[str] = []
    highlight: Optional[str] = None
    platforms: List[str] = []
    date_range_label: Optional[str] = None
    # Reasoning for the highlight chip — populated alongside `highlight`.
    headline_reasoning: Optional[str] = None
    # Confidence level derived from the same signals that build reasoning.
    confidence_level: str = "medium"

    for s in fetched_summaries:
        platform = s.get("platform") or s.get("tool") or "unknown"
        if platform not in platforms:
            platforms.append(platform)
        if not date_range_label and isinstance(s.get("date_range"), dict):
            dr = s["date_range"]
            start, end = dr.get("start"), dr.get("end")
            if start and end:
                date_range_label = f"{start} → {end}"

        summary = s.get("summary") or {}
        if platform == "google" and not highlight:
            cost = summary.get("total_cost")
            convs = summary.get("total_conversions")
            if cost is not None:
                highlight = _fmt_currency(cost)
                body_parts.append(
                    f"Google Ads spent {_fmt_currency(cost)} with "
                    f"{_fmt_ratio(convs) if convs is not None else '—'} conversions."
                )
                _sample_keys = ("total_clicks", "total_conversions")
                headline_reasoning = _build_confidence_reasoning(
                    summary,
                    sample_keys=_sample_keys,
                    sample_label="clicks",
                    band_platform="google_ads",
                    band_summary_key="overall_cpa",
                )
                confidence_level = _classify_confidence_level(
                    summary,
                    sample_keys=_sample_keys,
                    band_platform="google_ads",
                    band_summary_key="overall_cpa",
                )
        if platform == "meta" and not highlight:
            spend = summary.get("total_spend")
            leads = summary.get("total_leads")
            cpl = summary.get("overall_cpl")
            if spend is not None:
                highlight = _fmt_currency(spend)
                body_parts.append(
                    f"Meta spent {_fmt_currency(spend)} on {_fmt_int(leads)} leads "
                    f"at {_fmt_currency(cpl)} CPL."
                )
                _sample_keys = ("total_leads", "total_clicks")
                headline_reasoning = _build_confidence_reasoning(
                    summary,
                    sample_keys=_sample_keys,
                    sample_label="leads",
                    band_platform="meta_ads",
                    band_summary_key="overall_cpl",
                )
                confidence_level = _classify_confidence_level(
                    summary,
                    sample_keys=_sample_keys,
                    band_platform="meta_ads",
                    band_summary_key="overall_cpl",
                )
        if platform == "power_dialer" and not highlight:
            total_calls = summary.get("total_calls")
            answer_rate = summary.get("answer_rate")
            if total_calls is not None:
                highlight = _fmt_int(total_calls)
                body_parts.append(
                    f"Dialer made {_fmt_int(total_calls)} calls with "
                    f"{_fmt_pct(answer_rate)} answered."
                )
                _sample_keys = ("total_calls",)
                headline_reasoning = _build_confidence_reasoning(
                    summary,
                    sample_keys=_sample_keys,
                    sample_label="calls",
                    band_platform="ctm",
                    band_summary_key="answer_rate",
                )
                confidence_level = _classify_confidence_level(
                    summary,
                    sample_keys=_sample_keys,
                    band_platform="ctm",
                    band_summary_key="answer_rate",
                )

    if not highlight:
        highlight = ", ".join(platforms) if platforms else "Analysis"
        body_parts.append(
            f"Gathered data from {', '.join(platforms)}." if platforms else ""
        )

    return HeadlineBlock(
        block_id=_new_block_id(),
        title="Clarion's answer",
        subtitle=date_range_label,
        highlight=highlight,
        body=" ".join(p for p in body_parts if p).strip(),
        sentiment="neutral",
        confidence=confidence_level,
        date_range=date_range_label,
        confidence_reasoning=headline_reasoning,
    )


# ---------- Conversational frame builders ----------
# Deterministic templates that wrap a data response so it reads like a
# thought rather than a dashboard. Backend-owned so tone stays consistent
# across responses; LLM doesn't have to remember to be conversational.


# Map of fetched-summary platform names → human-readable labels used in
# the opener line. Keep in sync with the platform values used by
# synthesize_headline. Only real DATA platforms appear here — tool names
# like "emit_takeaways" or "recall_project_thread" are filtered out
# before the label is built (see _opener_topic_label).
_PLATFORM_LABELS: Dict[str, str] = {
    "google": "Google Ads",
    "meta": "Meta Ads",
    "ga4": "GA4",
    "salesforce": "Salesforce",
    "power_dialer": "the dialer",
    "ctm": "call tracking",
    "call_notes": "call notes",
}


def _opener_topic_label(fetched_summaries: List[Dict[str, Any]]) -> str:
    """Compose a topic phrase from the platforms queried this turn.
    e.g. "your Google Ads", "your Meta Ads and Salesforce funnel".

    Only real data platforms (those with an entry in _PLATFORM_LABELS)
    contribute to the topic. Non-data tools like emit_takeaways and
    recall_project_thread are skipped so they don't bleed into the
    user-facing line as e.g. "your Google Ads and synthesis"."""
    platforms: List[str] = []
    for s in fetched_summaries or []:
        p = s.get("platform") or s.get("tool")
        if not isinstance(p, str) or not p:
            continue
        # Drop anything we don't recognize as a data platform. Unknown
        # entries are almost always meta-tools (emit_takeaways,
        # recall_project_thread, etc.) — better to under-label than to
        # leak tool names into the opener.
        if p not in _PLATFORM_LABELS:
            continue
        if p not in platforms:
            platforms.append(p)
    labels = [_PLATFORM_LABELS[p] for p in platforms]
    if not labels:
        return "your data"
    if len(labels) == 1:
        return f"your {labels[0]}"
    if len(labels) == 2:
        return f"your {labels[0]} and {labels[1]}"
    head = ", ".join(labels[:-1])
    return f"your {head}, and {labels[-1]}"


# Caps on the conversational frame lines applied defensively in the
# adapter — the prompt also instructs Claude to stay under these counts,
# but we truncate anything longer rather than reject it (graceful
# degradation). Word-based so Claude has a clear mental rule, but the
# truncation operates on characters for safety.
_OPENER_WORD_CAP = 16  # ≤15 words target, +1 slack
_BRIDGE_WORD_CAP = 13
_OUTRO_WORD_CAP = 13


def _trim_to_words(text: str, max_words: int) -> str:
    """Trim text to `max_words` words. Preserves trailing punctuation if
    the trim falls on a sentence boundary; otherwise appends an ellipsis."""
    if not text:
        return text
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    trimmed = " ".join(words[:max_words]).rstrip(",;:")
    if trimmed.endswith((".", "!", "?")):
        return trimmed
    return trimmed + "…"


_DEFAULT_OPENER = "Here are my thoughts on your data."
_DEFAULT_BRIDGE = "To support my read, here's a breakdown of the numbers:"
_DEFAULT_OUTRO = "What would you like to dig into next?"


def build_conversational_opener(
    fetched_summaries: List[Dict[str, Any]],
    custom_body: Optional[str] = None,
) -> Optional[ConversationalOpenerBlock]:
    """Soft framing line that sits above the takeaways. Skipped when no
    fetcher ran (conversational-only turns get no opener). When
    `custom_body` is provided (parsed from Claude's
    `<conversational_frame>` tag), we use that text verbatim — trimmed
    to the opener word cap. Otherwise falls back to a deterministic
    platform-aware template."""
    if not fetched_summaries:
        return None
    if isinstance(custom_body, str) and custom_body.strip():
        body = _trim_to_words(custom_body.strip(), _OPENER_WORD_CAP)
    else:
        topic = _opener_topic_label(fetched_summaries)
        body = f"Here are my thoughts on {topic}."
    return ConversationalOpenerBlock(
        block_id=_new_block_id(),
        block_type="conversational_opener",
        title="Opener",
        body=body,
    )


def build_conversational_bridge(
    fetched_summaries: List[Dict[str, Any]],
    custom_body: Optional[str] = None,
) -> Optional[ConversationalBridgeBlock]:
    """Bridge line between the verdict and the supporting evidence. Only
    emitted when there's actual data behind the takeaways to support."""
    if not fetched_summaries:
        return None
    if isinstance(custom_body, str) and custom_body.strip():
        body = _trim_to_words(custom_body.strip(), _BRIDGE_WORD_CAP)
    else:
        body = _DEFAULT_BRIDGE
    return ConversationalBridgeBlock(
        block_id=_new_block_id(),
        block_type="conversational_bridge",
        title="Bridge",
        body=body,
    )


def build_conversational_outro(
    fetched_summaries: List[Dict[str, Any]],
    custom_body: Optional[str] = None,
) -> Optional[ConversationalOutroBlock]:
    """Closing invite that sits just above the follow-up chip row. Always
    emitted on data turns — the chip row is the substance, this is just
    the framing."""
    if not fetched_summaries:
        return None
    if isinstance(custom_body, str) and custom_body.strip():
        body = _trim_to_words(custom_body.strip(), _OUTRO_WORD_CAP)
        # Outro must read as a question. If Claude forgot the '?', append it.
        if not body.endswith("?"):
            body = body.rstrip(".!,;:") + "?"
    else:
        body = _DEFAULT_OUTRO
    return ConversationalOutroBlock(
        block_id=_new_block_id(),
        block_type="conversational_outro",
        title="Outro",
        body=body,
    )


# ---------- Conversational frame: tag parser ----------
# Claude emits a single `<conversational_frame>{"opener": "...",
# "bridge": "...", "outro": "..."}</conversational_frame>` tag early in
# its response (before any prose) so all three lines can be parsed in one
# pass. Same tag-then-tail pattern as follow_up_chips. The streaming
# filter strips the tag from user-visible markdown so the raw JSON never
# bleeds into the bubble.

_CONVERSATIONAL_FRAME_RE = re.compile(
    r"<conversational_frame>\s*(\{.*?\})\s*</conversational_frame>",
    re.DOTALL | re.IGNORECASE,
)


def extract_conversational_frame_json(response_text: str) -> Optional[str]:
    """Pull the inner JSON string from a `<conversational_frame>` tag.
    Returns None if the tag is absent."""
    if not response_text or not isinstance(response_text, str):
        return None
    m = _CONVERSATIONAL_FRAME_RE.search(response_text)
    if not m:
        return None
    return m.group(1).strip() or None


def strip_conversational_frame_tag(response_text: str) -> str:
    """Remove the `<conversational_frame>` tag block from the response
    text. The route emits parsed conversational blocks separately, so we
    never want the raw tag bleeding into user-visible markdown."""
    if not response_text or not isinstance(response_text, str):
        return response_text
    return _CONVERSATIONAL_FRAME_RE.sub("", response_text).lstrip()


def parse_conversational_frame(
    response_text: str,
) -> Dict[str, Optional[str]]:
    """Parse Claude's `<conversational_frame>` tag into a dict with
    `opener`, `bridge`, `outro` keys. Each value is the raw string
    Claude wrote (or None if absent / malformed). Caller is responsible
    for passing these to the three build_conversational_* functions
    which apply word-cap trimming and fallback defaults."""
    raw = extract_conversational_frame_json(response_text)
    out: Dict[str, Optional[str]] = {
        "opener": None,
        "bridge": None,
        "outro": None,
    }
    if not raw:
        return out
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return out
    if not isinstance(data, dict):
        return out
    for key in ("opener", "bridge", "outro"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            out[key] = v.strip()
    return out


# ---------- Phase 5 Track C1: backend follow-up chips ----------

# Loose regex on the JSON tail block Claude appends. Keep tolerant of
# whitespace and newlines around the tag content. We only extract the
# inner JSON; downstream code parses + validates it.
_FOLLOW_UP_CHIPS_RE = re.compile(
    r"<follow_up_chips>\s*(\{.*?\})\s*</follow_up_chips>",
    re.DOTALL | re.IGNORECASE,
)

# Cap on label length applied defensively in the adapter — the prompt
# also instructs the model to stay ≤40 chars, but we truncate anything
# longer rather than reject it (graceful degradation).
_CHIP_LABEL_MAX = 40


def extract_follow_up_chips_json(response_text: str) -> Optional[str]:
    """Pull the inner JSON string from a `<follow_up_chips>...</follow_up_chips>`
    tag in Claude's response. Returns None if the tag is absent."""
    if not response_text or not isinstance(response_text, str):
        return None
    m = _FOLLOW_UP_CHIPS_RE.search(response_text)
    if not m:
        return None
    return m.group(1).strip() or None


def strip_follow_up_chips_tag(response_text: str) -> str:
    """Remove the `<follow_up_chips>...</follow_up_chips>` tag block from
    the response text. The route emits the parsed block separately, so
    we never want the raw tag bleeding into the user-visible markdown."""
    if not response_text or not isinstance(response_text, str):
        return response_text
    return _FOLLOW_UP_CHIPS_RE.sub("", response_text).rstrip()


def _coerce_data_pointer(raw: Any) -> Optional[DataPointer]:
    """Best-effort coerce a model-supplied dict into a DataPointer. Returns
    None on any validation failure — the chip then fires a plain
    prefilled-query without structured grounding."""
    if not isinstance(raw, dict):
        return None
    try:
        return DataPointer(**raw)
    except Exception:
        return None


def _coerce_chip(raw: Any) -> Optional[FollowUpChip]:
    """Validate one chip dict from the parsed JSON. Drops malformed chips
    rather than raising — block emission must never break the stream."""
    if not isinstance(raw, dict):
        return None
    label = raw.get("label")
    prefilled = raw.get("prefilled_query")
    if not isinstance(label, str) or not label.strip():
        return None
    if not isinstance(prefilled, str) or not prefilled.strip():
        return None
    label = label.strip()
    if len(label) > _CHIP_LABEL_MAX:
        label = label[: _CHIP_LABEL_MAX - 1].rstrip() + "…"
    auto_submit = raw.get("auto_submit", True)
    if not isinstance(auto_submit, bool):
        auto_submit = True
    pointer = _coerce_data_pointer(raw.get("context_data_pointer"))
    try:
        return FollowUpChip(
            label=label,
            prefilled_query=prefilled.strip(),
            context_data_pointer=pointer,
            auto_submit=auto_submit,
        )
    except Exception:
        return None


def build_follow_up_chips_block(
    response_text: str,
    fetched_summaries: List[Dict[str, Any]],
) -> Optional[FollowUpChipsBlock]:
    """Parse Claude's `<follow_up_chips>...</follow_up_chips>` tail block
    into a typed FollowUpChipsBlock.

    Gating:
      - If `fetched_summaries` is empty (pure conversational turn), return
        None unconditionally — the legacy heuristic frontend chips cover
        no-data follow-ups, and we don't want backend chips to appear on
        plain Q&A turns.

    Failure modes (all return None — never raise):
      - Tag is absent from the response.
      - Tag content is not valid JSON.
      - Parsed JSON has no `chips` key, or has zero valid chips.

    Returns a FollowUpChipsBlock with 1-5 well-formed chips when the model
    cooperated. Chips beyond index 4 are dropped (schema cap).
    """
    if not fetched_summaries:
        return None

    raw_json = extract_follow_up_chips_json(response_text)
    if not raw_json:
        return None

    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None

    raw_chips = parsed.get("chips")
    if not isinstance(raw_chips, list):
        return None

    chips: List[FollowUpChip] = []
    for raw in raw_chips:
        chip = _coerce_chip(raw)
        if chip is not None:
            chips.append(chip)
        if len(chips) >= 5:
            break
    if not chips:
        return None

    try:
        return FollowUpChipsBlock(
            block_id=_new_block_id(),
            title="Follow up",
            chips=chips,
        )
    except Exception as e:
        logger.warning(
            f"build_follow_up_chips_block: failed to build block: {e}"
        )
        return None


# ---------- Helpers ----------

def _date_hint(tool_input: Dict[str, Any]) -> Optional[str]:
    start = tool_input.get("start_date")
    end = tool_input.get("end_date")
    if start and end:
        return f"{start} → {end}"
    return None
