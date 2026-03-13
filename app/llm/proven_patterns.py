"""
Fetch proven patterns from the ML feedback loop tables.

Queries ml_change_learnings and search_term_learnings for high-confidence
patterns that can be injected into Claude prompts so the AI references
real historical outcomes instead of guessing from scratch.
"""

from typing import Dict, List, Optional
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session


def fetch_proven_patterns(
    db: Session,
    organization_id: Optional[str] = None,
    industry: Optional[str] = None,
    limit: int = 10,
    min_confidence: int = 60,
) -> List[Dict]:
    """
    Fetch the top proven patterns from ml_change_learnings and
    search_term_learnings, prioritizing account-level over industry
    over global.

    Args:
        db: Database session (marketing DB / clarion_postgres)
        organization_id: Optional org UUID for account-tier patterns
        industry: Optional industry string for industry-tier patterns
        limit: Max patterns to return
        min_confidence: Minimum confidence score (0-100)

    Returns:
        List of dicts with keys: source, pattern, confidence_label,
        success_count, avg_impact, tier
    """
    patterns: List[Dict] = []

    # --- ml_change_learnings ---
    try:
        patterns.extend(
            _fetch_change_learnings(db, organization_id, industry, min_confidence, limit)
        )
    except Exception as e:
        logger.warning(f"Could not fetch change learnings: {e}")

    # --- search_term_learnings ---
    try:
        patterns.extend(
            _fetch_search_term_learnings(db, organization_id, industry, min_confidence, limit)
        )
    except Exception as e:
        logger.warning(f"Could not fetch search term learnings: {e}")

    # Sort by tier priority (account > industry > global), then by impact
    tier_order = {"account": 0, "industry": 1, "global": 2}
    patterns.sort(key=lambda p: (tier_order.get(p["tier"], 9), -p["avg_impact"]))

    result = patterns[:limit]
    if result:
        logger.info(f"Fetched {len(result)} proven patterns for prompt injection "
                     f"(tiers: {set(p['tier'] for p in result)})")
    return result


def _fetch_change_learnings(
    db: Session,
    organization_id: Optional[str],
    industry: Optional[str],
    min_confidence: int,
    limit: int,
) -> List[Dict]:
    """Fetch from ml_change_learnings with tier priority."""
    # Check if tiered columns exist (added in migration 044)
    try:
        has_tiers = db.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'ml_change_learnings' AND column_name = 'learning_tier'"
        )).fetchone() is not None
    except Exception:
        has_tiers = False

    if has_tiers:
        clauses = ["(learning_tier = 'global' AND organization_id = '__global__')"]
        params: dict = {"min_confidence": min_confidence, "limit": limit}

        if industry:
            clauses.append("(learning_tier = 'industry' AND industry = :industry)")
            params["industry"] = industry
        if organization_id:
            clauses.append("(learning_tier = 'account' AND organization_id = :org_id)")
            params["org_id"] = str(organization_id)

        where_tiers = " OR ".join(clauses)

        rows = db.execute(text(f"""
            SELECT pattern, success_count, avg_impact_score, confidence, learning_tier
            FROM ml_change_learnings
            WHERE confidence >= :min_confidence
              AND ({where_tiers})
            ORDER BY
                CASE learning_tier
                    WHEN 'account' THEN 0
                    WHEN 'industry' THEN 1
                    ELSE 2
                END,
                avg_impact_score DESC
            LIMIT :limit
        """), params).fetchall()
    else:
        # Fallback: no tier columns (pre-migration 044)
        params = {"min_confidence": min_confidence, "limit": limit}
        rows = db.execute(text("""
            SELECT pattern, success_count, avg_impact_score, confidence, 'global' as learning_tier
            FROM ml_change_learnings
            WHERE confidence >= :min_confidence
            ORDER BY avg_impact_score DESC
            LIMIT :limit
        """), params).fetchall()

    return [
        {
            "source": "change_learnings",
            "pattern": row[0],
            "success_count": row[1],
            "avg_impact": float(row[2]),
            "confidence_label": _confidence_label(row[3]),
            "tier": row[4],
        }
        for row in rows
    ]


def _fetch_search_term_learnings(
    db: Session,
    organization_id: Optional[str],
    industry: Optional[str],
    min_confidence: int,
    limit: int,
) -> List[Dict]:
    """Fetch from search_term_learnings with tier priority."""
    # Check if tiered columns exist (they may not if migration hasn't run)
    try:
        has_tiers = db.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'search_term_learnings' AND column_name = 'learning_tier'"
        )).fetchone() is not None
    except Exception:
        has_tiers = False

    if has_tiers:
        clauses = ["(learning_tier = 'global' AND organization_id = '__global__')"]
        params: dict = {"min_confidence": min_confidence, "limit": limit}

        if industry:
            clauses.append("(learning_tier = 'industry' AND industry = :industry)")
            params["industry"] = industry
        if organization_id:
            clauses.append("(learning_tier = 'account' AND organization_id = :org_id)")
            params["org_id"] = str(organization_id)

        where_tiers = " OR ".join(clauses)

        rows = db.execute(text(f"""
            SELECT pattern, measured_count, avg_impact, confidence, learning_tier
            FROM search_term_learnings
            WHERE confidence >= :min_confidence
              AND ({where_tiers})
            ORDER BY
                CASE learning_tier
                    WHEN 'account' THEN 0
                    WHEN 'industry' THEN 1
                    ELSE 2
                END,
                avg_impact DESC
            LIMIT :limit
        """), params).fetchall()
    else:
        # Fallback: no tier columns
        params = {"min_confidence": min_confidence, "limit": limit}
        rows = db.execute(text("""
            SELECT pattern, measured_count, avg_impact, confidence, 'global' as learning_tier
            FROM search_term_learnings
            WHERE confidence >= :min_confidence
            ORDER BY avg_impact DESC
            LIMIT :limit
        """), params).fetchall()

    return [
        {
            "source": "search_term_learnings",
            "pattern": row[0],
            "success_count": row[1],
            "avg_impact": float(row[2]) if row[2] else 0.0,
            "confidence_label": _confidence_label(row[3]),
            "tier": row[4],
        }
        for row in rows
    ]


def _confidence_label(confidence: int) -> str:
    if confidence >= 80:
        return "high"
    elif confidence >= 60:
        return "medium"
    return "low"


def format_patterns_for_prompt(patterns: List[Dict]) -> str:
    """
    Format proven patterns into a prompt section for Claude.

    Returns an empty string if no patterns exist so callers can
    safely concatenate without conditional checks.
    """
    if not patterns:
        return ""

    lines = [
        "\n## Proven Patterns From Historical Outcomes",
        "The following patterns have been extracted from real campaign changes "
        "and measured outcomes. Reference these when making recommendations:",
    ]

    for p in patterns:
        tier_tag = f"[{p['tier']}]" if p["tier"] != "global" else ""
        lines.append(
            f"- {p['pattern']} "
            f"(confidence: {p['confidence_label']}, "
            f"samples: {p['success_count']}, "
            f"avg impact: {p['avg_impact']:.1f}) {tier_tag}"
        )

    lines.append(
        "\nUse these patterns to inform your recommendations. "
        "If a pattern directly applies to the current data, cite it."
    )
    return "\n".join(lines)
