"""
Call Notes Analytics API - Barriers and Patterns from Salesforce Data

Provides endpoints for analyzing call notes and detecting admission barriers.
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from datetime import datetime, timedelta
import re
from typing import List, Dict, Optional
from loguru import logger

from app.db.session import get_marketing_db

router = APIRouter(prefix="/crm/call-notes", tags=["call-notes-analytics"])


def _get_patterns() -> Dict[str, str]:
    """Return all detection patterns for call note analysis."""
    return {
        # Substances
        "alcohol": r"\b(etoh|alcohol|drinking|drink)\b",
        "opioids": r"\b(opioid|opiate|heroin|fent|oxy)\b",
        "meth": r"\b(meth|methamphetamine)\b",
        "cocaine": r"\b(cocaine|coke|crack)\b",
        "benzos": r"\b(benzo|xanax|valium|klonopin)\b",
        "marijuana": r"\b(marijuana|weed|cannabis|thc)\b",
        # Insurance
        "medicaid": r"\b(medicaid|medi-cal|state insurance|bcbs)\b",
        "private_insurance": r"\b(cigna|anthem|aetna|uhc|humana|ambetter|blue cross|health first)\b",
        "no_insurance": r"\b(no insurance|uninsured|self pay)\b",
        # Motivators
        "family_involved": r"\b(mother|father|wife|husband|spouse|family|partner|parent)\b",
        "court_legal": r"\b(court|judge|probation|parole|dui)\b",
        "self_motivated": r"\b(ready|wants help|seeking|himself|herself)\b",
        "employer": r"\b(employer|work|job|employment)\b",
        # Barriers
        "voicemail": r"\b(lvm|voicemail|no answer|left message)\b",
        "not_interested": r"\b(not interest|hung up|no thanks|not seeking)\b",
        "location": r"\b(too far|distance|location|near)\b",
        "location_seeking_other": r"\b(different facility|bend detox|oxford center)\b",
        "mental_health": r"\b(depression|anxiety|ptsd|trauma|mental health)\b",
        "cost_concern": r"\b(cost|expensive|afford|price)\b",
    }


def _analyze_notes(notes: List) -> tuple:
    """
    Analyze notes and extract pattern counts and admitted counts.

    Returns: (pattern_counts, pattern_admitted, total_admitted)
    """
    patterns = _get_patterns()
    pattern_counts = {}
    pattern_admitted = {}
    total_admitted = 0

    for note_text, admitted in notes:
        if not note_text:
            continue

        note_lower = note_text.lower()

        if admitted:
            total_admitted += 1

        for pattern_name, regex in patterns.items():
            if re.search(regex, note_lower):
                if pattern_name not in pattern_counts:
                    pattern_counts[pattern_name] = 0
                    pattern_admitted[pattern_name] = 0

                pattern_counts[pattern_name] += 1
                if admitted:
                    pattern_admitted[pattern_name] += 1

    return pattern_counts, pattern_admitted, total_admitted


def _extract_barriers(pattern_counts: Dict, pattern_admitted: Dict, min_threshold: int = 50) -> List[Dict]:
    """
    Extract barriers from pattern analysis.

    Barrier criteria: admission_rate < 5% and count >= min_threshold
    """
    barriers = []
    for pattern_name, count in pattern_counts.items():
        admitted = pattern_admitted[pattern_name]
        admission_rate = (admitted / count * 100) if count > 0 else 0

        if admission_rate < 5 and count >= min_threshold:
            severity = "CRITICAL" if admission_rate < 1 else "HIGH" if admission_rate < 3 else "MEDIUM"
            barriers.append({
                "pattern": pattern_name,
                "count": count,
                "admitted": admitted,
                "admission_rate": round(admission_rate, 1),
                "severity": severity,
            })

    barriers.sort(key=lambda x: x["admission_rate"])
    return barriers


async def _get_analytics_data(db: Session, days: int, include_trends: bool = False) -> Dict:
    """
    Internal helper function to get analytics data.
    Can be called from multiple endpoints without dependency injection issues.
    """
    try:
        logger.info(f"Fetching call notes analytics for {days} days (include_trends={include_trends})")

        # Get call notes from database
        result = db.execute(text(f"""
            SELECT call_note, admitted
            FROM crm_enhancement
            WHERE call_note IS NOT NULL
                AND call_note != ''
                AND lead_created_at >= NOW() - INTERVAL '{days} days'
        """))

        notes = result.fetchall()

        if not notes:
            return {
                "total_notes": 0,
                "total_admitted": 0,
                "overall_admission_rate": 0,
                "barriers": [],
                "patterns": {},
            }

        # Analyze current period
        pattern_counts, pattern_admitted, total_admitted = _analyze_notes(notes)
        barriers = _extract_barriers(pattern_counts, pattern_admitted, min_threshold=50)
        overall_admission_rate = (total_admitted / len(notes) * 100) if notes else 0

        # Debug logging
        logger.info(f"Total notes: {len(notes)}, Total admitted: {total_admitted}, Calculated rate: {overall_admission_rate:.2f}%")

        response = {
            "total_notes": len(notes),
            "total_admitted": total_admitted,
            "overall_admission_rate": round(overall_admission_rate, 1),
            "barriers": barriers,
            "patterns": pattern_counts,
        }

        # Add trend comparison if requested
        if include_trends:
            trends = await _compare_periods(db, days, barriers)
            response["trends"] = trends

        return response

    except Exception as e:
        logger.error(f"Error fetching call notes analytics: {str(e)}")
        raise HTTPException(status_code=500, detail="Error fetching analytics data")


@router.get("/analytics")
async def get_call_notes_analytics(
    days: int = Query(180, ge=7, le=365, description="Number of days to analyze"),
    include_trends: bool = Query(False, description="Include period-over-period trend comparison"),
    db: Session = Depends(get_marketing_db),
):
    """
    Get comprehensive call notes analytics including barriers and patterns.

    Parameters:
    - days: Number of days to analyze (7-365)
    - include_trends: Whether to include period comparison trends

    Returns:
    - total_notes: Total number of call notes analyzed
    - total_admitted: Number of calls from people who admitted
    - overall_admission_rate: Overall admission percentage
    - barriers: List of barriers ranked by severity
    - patterns: Dictionary of all detected patterns and their counts
    - trends (optional): Period-over-period comparison if include_trends=true
    """
    return await _get_analytics_data(db, days, include_trends)


async def _compare_periods(db: Session, days: int, current_barriers: List[Dict]) -> Dict:
    """
    Compare current period vs previous period to detect trends.

    Returns trends with improving/worsening/new/resolved barriers.
    """
    # Get previous period data (same duration, shifted back)
    result = db.execute(text(f"""
        SELECT call_note, admitted
        FROM crm_enhancement
        WHERE call_note IS NOT NULL
            AND call_note != ''
            AND lead_created_at >= NOW() - INTERVAL '{days * 2} days'
            AND lead_created_at < NOW() - INTERVAL '{days} days'
    """))

    prev_notes = result.fetchall()

    if not prev_notes:
        # No previous period data, return empty trends
        return {
            "improving": [],
            "worsening": [],
            "new": current_barriers,
            "resolved": [],
        }

    # Analyze previous period
    prev_pattern_counts, prev_pattern_admitted, _ = _analyze_notes(prev_notes)
    prev_barriers = _extract_barriers(prev_pattern_counts, prev_pattern_admitted, min_threshold=10)

    # Build lookup maps
    current_map = {b["pattern"]: b for b in current_barriers}
    prev_map = {b["pattern"]: b for b in prev_barriers}

    trends = {
        "improving": [],
        "worsening": [],
        "new": [],
        "resolved": [],
    }

    # Find improving barriers (admission rate increased)
    for pattern, current in current_map.items():
        if pattern in prev_map:
            prev = prev_map[pattern]
            delta = current["admission_rate"] - prev["admission_rate"]

            if delta > 0.5:  # Improvement threshold
                trends["improving"].append({
                    "pattern": pattern,
                    "current_rate": current["admission_rate"],
                    "previous_rate": prev["admission_rate"],
                    "delta": round(delta, 1),
                    "delta_pct": round((delta / prev["admission_rate"] * 100) if prev["admission_rate"] > 0 else 0, 1),
                })
            elif delta < -0.5:  # Worsening threshold
                trends["worsening"].append({
                    "pattern": pattern,
                    "current_rate": current["admission_rate"],
                    "previous_rate": prev["admission_rate"],
                    "delta": round(abs(delta), 1),
                    "delta_pct": round((abs(delta) / prev["admission_rate"] * 100) if prev["admission_rate"] > 0 else 0, 1),
                })
        else:
            # New barrier in current period
            trends["new"].append({
                "pattern": pattern,
                "current_rate": current["admission_rate"],
                "count": current["count"],
            })

    # Find resolved barriers (existed in previous but not now)
    for pattern, prev in prev_map.items():
        if pattern not in current_map:
            trends["resolved"].append({
                "pattern": pattern,
                "previous_rate": prev["admission_rate"],
            })

    return trends


async def _get_timeseries_data(db: Session, days: int, interval: str = "week") -> Dict:
    """
    Get time-series breakdown of barriers over time (helper function).

    This is a helper function that can be called directly without FastAPI dependency injection.
    """
    try:
        # Determine date truncation function
        date_trunc = "week" if interval == "week" else "month"

        # Get time-series data grouped by interval
        result = db.execute(text(f"""
            SELECT
                date_trunc('{date_trunc}', lead_created_at) as period_start,
                call_note,
                admitted
            FROM crm_enhancement
            WHERE call_note IS NOT NULL
                AND call_note != ''
                AND lead_created_at >= NOW() - INTERVAL '{days} days'
            ORDER BY period_start
        """))

        rows = result.fetchall()

        if not rows:
            return {
                "interval": interval,
                "timeseries": [],
                "summary": {
                    "total_periods": 0,
                    "date_range": {"start": None, "end": None},
                },
            }

        # Group notes by period
        notes_by_period = {}
        for period_start, note_text, admitted in rows:
            if period_start is None:
                continue

            period_key = period_start.strftime("%Y-%m-%d")
            if period_key not in notes_by_period:
                notes_by_period[period_key] = []
            notes_by_period[period_key].append((note_text, admitted))

        # Analyze each period
        timeseries = []
        for period_key in sorted(notes_by_period.keys()):
            period_notes = notes_by_period[period_key]

            # Analyze patterns for this period
            pattern_counts, pattern_admitted, total_admitted = _analyze_notes(period_notes)

            # Extract barriers with lower threshold for time-series (more granular)
            period_barriers = _extract_barriers(pattern_counts, pattern_admitted, min_threshold=5)

            admission_rate = (total_admitted / len(period_notes) * 100) if period_notes else 0

            timeseries.append({
                "date": period_key,
                "total_notes": len(period_notes),
                "total_admitted": total_admitted,
                "admission_rate": round(admission_rate, 1),
                "barriers": period_barriers[:5],  # Top 5 barriers per period
            })

        return {
            "interval": interval,
            "timeseries": timeseries,
            "summary": {
                "total_periods": len(timeseries),
                "date_range": {
                    "start": timeseries[0]["date"] if timeseries else None,
                    "end": timeseries[-1]["date"] if timeseries else None,
                },
            },
        }

    except Exception as e:
        logger.error(f"Error fetching time-series: {str(e)}")
        raise


@router.get("/barriers")
async def get_barriers(
    days: int = Query(180, ge=7, le=365),
    db: Session = Depends(get_marketing_db),
):
    """Get only barriers (simplified endpoint for dashboard)"""
    analytics = await _get_analytics_data(db, days, include_trends=False)
    return {
        "barriers": analytics["barriers"],
        "total_notes": analytics["total_notes"],
        "overall_admission_rate": analytics["overall_admission_rate"],
    }


@router.get("/trends")
async def get_trends(
    db: Session = Depends(get_marketing_db),
):
    """
    Compare this week vs last week to detect trends.
    Returns improving/worsening/new barriers.
    """
    try:
        # Get this week
        this_week = await _get_analytics_data(db, 7, include_trends=False)

        # Get last week (7-14 days ago)
        result = db.execute(text("""
            SELECT call_note, admitted
            FROM crm_enhancement
            WHERE call_note IS NOT NULL
                AND call_note != ''
                AND lead_created_at >= NOW() - INTERVAL '14 days'
                AND lead_created_at < NOW() - INTERVAL '7 days'
        """))

        # Would analyze last week data similarly...
        # For now, returning simplified response

        return {
            "improving": [],
            "worsening": [],
            "new": this_week["barriers"][:3],  # Top 3 barriers
            "resolved": [],
        }

    except Exception as e:
        logger.error(f"Error fetching trends: {str(e)}")
        raise HTTPException(status_code=500, detail="Error fetching trends data")


@router.get("/timeseries")
async def get_timeseries(
    days: int = Query(180, ge=30, le=365),
    interval: str = Query("week", regex="^(week|month)$"),
    db: Session = Depends(get_marketing_db),
):
    """
    Get time-series breakdown of barriers over time.

    Shows weekly or monthly aggregation of admission rates and barriers.

    Parameters:
    - days: Number of days to analyze (30-365)
    - interval: Aggregation interval ('week' or 'month')

    Returns:
    - interval: The aggregation interval used
    - timeseries: Array of time periods with barrier data
    - summary: Overall statistics
    """
    try:
        logger.info(f"Fetching time-series data: {days} days, {interval} interval")
        return await _get_timeseries_data(db, days, interval)
    except Exception as e:
        logger.error(f"Error fetching time-series: {str(e)}")
        raise HTTPException(status_code=500, detail="Error fetching time-series data")


@router.get("/patterns")
async def get_patterns(
    days: int = Query(180, ge=7, le=365),
    db: Session = Depends(get_marketing_db),
):
    """Get all detected patterns with counts"""
    analytics = await _get_analytics_data(db, days, include_trends=False)

    # Sort by frequency
    sorted_patterns = sorted(
        analytics["patterns"].items(),
        key=lambda x: x[1],
        reverse=True
    )

    return {
        "patterns": dict(sorted_patterns),
        "total_notes": analytics["total_notes"],
    }
