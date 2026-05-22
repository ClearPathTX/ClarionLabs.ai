"""Facility recommendation service (Epic 12 Phase 8a UI rework).

Reuses the fuzzy-name-match algorithm from
scripts/audit_internal_facility_mapping.py to suggest facility names
for un-mapped Google Ads + Meta Ads accounts. Two outputs:

  - `existing_matches`: for each unmapped account, the highest-scoring
    EXISTING facility in the org (if score >= threshold).
  - `new_facility_proposals`: clusters of unmapped account names that
    share a common normalized stem and don't match any existing
    facility — the operator should probably create a facility for each.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    Facility,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
)

_MIN_MATCH_SCORE = 0.85


def _normalize(s: str) -> str:
    """Same normalization as scripts/audit_internal_facility_mapping.py:_normalize."""
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _score(needle: str, hay: str) -> float:
    """Same as audit script's _score_match. 1.0 exact, 0.85 substring, 0.0 none."""
    n = _normalize(needle)
    h = _normalize(hay)
    if not n or not h:
        return 0.0
    if n == h:
        return 1.0
    if n in h or h in n:
        return 0.85
    return 0.0


def _best_match(name: str, facilities: list[Facility]) -> tuple[Optional[Facility], float]:
    best: Optional[Facility] = None
    best_score = 0.0
    for f in facilities:
        s = _score(name, f.name)
        if s > best_score:
            best, best_score = f, s
    return best, best_score


def compute_recommendations(db: Session, org_id: str) -> dict:
    """Return the recommendation payload for the Settings → Facilities page.

    Shape:
        {
            "existing_matches": [
                {"platform": "google", "account_id": "...", "account_name": "...",
                 "facility_id": "...", "facility_name": "...", "score": 0.85},
                ...
            ],
            "new_facility_proposals": [
                {"proposed_name": "Laguna Recovery",
                 "evidence": [
                     {"platform": "google", "account_id": "...", "account_name": "..."},
                     {"platform": "meta", "account_id": "...", "account_name": "..."},
                 ]},
                ...
            ],
        }
    """
    facilities = (
        db.query(Facility)
        .filter(Facility.organization_id == org_id, Facility.is_active == True)  # noqa: E712
        .all()
    )

    # Pull only UNMAPPED accounts (facility_id IS NULL)
    google = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.facility_id.is_(None),
            OrganizationGoogleAdsAccount.is_active == True,  # noqa: E712
        )
        .all()
    )
    meta = (
        db.query(OrganizationMetaAdsAccount)
        .filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.facility_id.is_(None),
            OrganizationMetaAdsAccount.is_active == True,  # noqa: E712
        )
        .all()
    )

    existing_matches: list[dict] = []
    unmatched: list[tuple[str, str, str]] = []  # (platform, account_id, account_name)

    for g in google:
        name = g.customer_name or ""
        if not name:
            continue
        best, score = _best_match(name, facilities)
        if best is not None and score >= _MIN_MATCH_SCORE:
            existing_matches.append({
                "platform": "google",
                "account_id": str(g.customer_id),
                "account_name": name,
                "facility_id": best.id,
                "facility_name": best.name,
                "score": score,
            })
        else:
            unmatched.append(("google", str(g.customer_id), name))

    for m in meta:
        name = m.account_name or ""
        if not name:
            continue
        best, score = _best_match(name, facilities)
        if best is not None and score >= _MIN_MATCH_SCORE:
            existing_matches.append({
                "platform": "meta",
                "account_id": m.account_id,
                "account_name": name,
                "facility_id": best.id,
                "facility_name": best.name,
                "score": score,
            })
        else:
            unmatched.append(("meta", m.account_id, name))

    # Cluster unmatched accounts by normalized "stem" — words minus common
    # suffixes like "google ads", "search", "brand", "facebook", "meta", etc.
    # If two unmatched accounts share the same stem, that's strong evidence
    # the operator should create that facility.
    _NOISE_TOKENS = {"google", "ads", "meta", "facebook", "fb", "search",
                     "display", "brand", "performance", "max", "conversions",
                     "lead", "leads", "campaign", "campaigns", "test", "the"}

    def stem(name: str) -> str:
        words = re.findall(r"[a-z0-9]+", name.lower())
        words = [w for w in words if w not in _NOISE_TOKENS]
        return " ".join(words).strip()

    by_stem: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for platform, account_id, name in unmatched:
        s = stem(name)
        if not s:
            continue
        by_stem[s].append((platform, account_id, name))

    new_facility_proposals: list[dict] = []
    for s, accounts in by_stem.items():
        # Title-case the stem as the proposed facility name
        proposed = " ".join(w.capitalize() for w in s.split())
        new_facility_proposals.append({
            "proposed_name": proposed,
            "evidence": [
                {"platform": p, "account_id": aid, "account_name": n}
                for (p, aid, n) in accounts
            ],
        })
    # Sort proposals by evidence count desc (strongest signals first)
    new_facility_proposals.sort(key=lambda p: -len(p["evidence"]))

    return {
        "existing_matches": existing_matches,
        "new_facility_proposals": new_facility_proposals,
    }


__all__ = ["compute_recommendations"]
