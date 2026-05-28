"""Facility recommendation service (Epic 12 Phase 8a UI rework).

Clusters facility suggestions from:
  - Google Ads account names (per-account is fine; Google accounts often
    map 1:1 to a brand).
  - Meta page names (NOT Meta ad-account names — accounts often aggregate
    multiple brands, while a Facebook page is the natural per-facility
    unit).

A "candidate" is an active page/account whose facility_id is NULL
(= org-attributed, awaiting mapping) OR points at an archived/deleted
facility. Rows already assigned to a real active facility are honored
and not surfaced as recommendations.

Two outputs:
  - `existing_matches`: highest-scoring active-facility match for each
    candidate, when score >= threshold.
  - `new_facility_proposals`: clusters of candidates sharing a normalized
    "stem" (industry + noise words stripped) that don't match an existing
    facility. Each proposal carries evidence rows tagged with their
    platform — google/meta_page — so the accept endpoint can stamp the
    right tables.

Dismissed proposals (facility_recommendation_dismissals table) are
filtered out before returning.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    Facility,
    FacilityRecommendationDismissal,
    OrganizationGoogleAdsAccount,
    OrganizationMetaPage,
)

_MIN_MATCH_SCORE = 0.85


def _normalize(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _score(needle: str, hay: str) -> float:
    n = _normalize(needle)
    h = _normalize(hay)
    if not n or not h:
        return 0.0
    if n == h:
        return 1.0
    if n in h or h in n:
        return 0.85
    return 0.0


def _best_match(
    name: str, facilities: list[Facility]
) -> tuple[Optional[Facility], float]:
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
                {"platform": "google" | "meta_page",
                 "account_id": "...",          # google customer_id (str) or page_id
                 "account_name": "...",
                 "facility_id": "...",
                 "facility_name": "...",
                 "score": 0.85},
                ...
            ],
            "new_facility_proposals": [
                {"proposed_name": "Laguna Recovery",
                 "evidence": [
                     {"platform": "meta_page", "account_id": "<page_id>",
                      "account_name": "Laguna View Detox"},
                     {"platform": "google", "account_id": "<customer_id>",
                      "account_name": "Laguna Recovery"},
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

    active_facility_ids = {f.id for f in facilities}

    def _is_candidate(fid: Optional[str]) -> bool:
        """A row is recommendable iff it's org-attributed (NULL) or
        attributed to a facility that no longer exists/is_active.
        """
        if fid is None:
            return True
        return fid not in active_facility_ids

    google = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.is_active == True,  # noqa: E712
        )
        .all()
    )
    pages = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == org_id,
            OrganizationMetaPage.is_active == True,  # noqa: E712
        )
        .all()
    )

    # Dismissals
    dismissals = (
        db.query(FacilityRecommendationDismissal)
        .filter(FacilityRecommendationDismissal.organization_id == org_id)
        .all()
    )
    dismissed_existing: set[tuple[str, str, str]] = set()
    dismissed_proposals_global: set[str] = set()
    dismissed_proposals_scoped: set[tuple[str, str, str]] = set()
    for d in dismissals:
        if d.kind == "existing_match":
            if d.platform and d.account_id and d.facility_id:
                dismissed_existing.add((d.platform, d.account_id, d.facility_id))
        elif d.kind == "new_proposal":
            if d.proposed_name and d.platform and d.account_id:
                dismissed_proposals_scoped.add(
                    (d.proposed_name.lower(), d.platform, d.account_id)
                )
            elif d.proposed_name:
                dismissed_proposals_global.add(d.proposed_name.lower())

    existing_matches: list[dict] = []
    unmatched: list[tuple[str, str, str]] = []  # (platform, id, display_name)

    for g in google:
        if not _is_candidate(g.facility_id):
            continue
        name = g.customer_name or ""
        if not name:
            continue
        best, score = _best_match(name, facilities)
        if best is not None and score >= _MIN_MATCH_SCORE:
            key = ("google", str(g.customer_id), best.id)
            if key not in dismissed_existing:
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

    for p in pages:
        if not _is_candidate(p.facility_id):
            continue
        name = (p.page_name or "").strip()
        if not name:
            continue
        best, score = _best_match(name, facilities)
        if best is not None and score >= _MIN_MATCH_SCORE:
            key = ("meta_page", p.page_id, best.id)
            if key not in dismissed_existing:
                existing_matches.append({
                    "platform": "meta_page",
                    "account_id": p.page_id,
                    "account_name": name,
                    "facility_id": best.id,
                    "facility_name": best.name,
                    "score": score,
                })
        else:
            unmatched.append(("meta_page", p.page_id, name))

    # Cluster unmatched by distinctive-token containment. Industry + noise
    # words are stripped from the keying set so brand prefixes do the work.
    _NOISE_TOKENS = {
        "google", "ads", "meta", "facebook", "fb", "search", "display",
        "brand", "performance", "max", "conversions",
        "lead", "leads", "campaign", "campaigns",
        "account", "accounts", "ad", "main", "primary", "test", "demo",
        "bh", "tx",
        "com", "the", "and", "of",
        # Page-specific noise
        "page", "official",
    }
    _INDUSTRY_TOKENS = {
        "recovery", "health", "behavioral", "treatment", "wellness",
        "center", "centers", "group", "services", "solutions", "care",
        "rehab", "detox", "clinic", "house", "network",
    }

    def stem_tokens(name: str) -> list[str]:
        words = re.findall(r"[a-z0-9]+", name.lower())
        return [w for w in words if w not in _NOISE_TOKENS]

    def distinctive_tokens(name: str) -> frozenset[str]:
        return frozenset(
            w for w in stem_tokens(name) if w not in _INDUSTRY_TOKENS
        )

    Record = tuple[str, str, str, frozenset[str], str]
    records: list[Record] = []
    for platform, aid, name in unmatched:
        distinctive = distinctive_tokens(name)
        if not distinctive:
            continue
        display_stem = " ".join(stem_tokens(name)).strip()
        records.append((platform, aid, name, distinctive, display_stem))

    records.sort(key=lambda r: -len(r[3]))
    clusters: list[dict] = []
    for platform, aid, name, distinctive, display_stem in records:
        merged = False
        for cluster in clusters:
            anchor: frozenset[str] = cluster["distinctive"]
            if distinctive <= anchor or anchor <= distinctive:
                cluster["evidence"].append((platform, aid, name))
                if len(distinctive) > len(anchor):
                    cluster["distinctive"] = distinctive
                if len(display_stem) > len(cluster["display_stem"]):
                    cluster["display_stem"] = display_stem
                merged = True
                break
        if not merged:
            clusters.append({
                "distinctive": distinctive,
                "display_stem": display_stem,
                "evidence": [(platform, aid, name)],
            })

    new_facility_proposals: list[dict] = []
    for cluster in clusters:
        proposed = " ".join(
            w.capitalize() for w in cluster["display_stem"].split()
        )
        if not proposed:
            continue
        proposed_lower = proposed.lower()
        if proposed_lower in dismissed_proposals_global:
            continue
        evidence = [
            (p, aid, n)
            for (p, aid, n) in cluster["evidence"]
            if (proposed_lower, p, aid) not in dismissed_proposals_scoped
        ]
        if not evidence:
            continue
        new_facility_proposals.append({
            "proposed_name": proposed,
            "evidence": [
                {"platform": p, "account_id": aid, "account_name": n}
                for (p, aid, n) in evidence
            ],
        })
    new_facility_proposals.sort(key=lambda p: -len(p["evidence"]))

    return {
        "existing_matches": existing_matches,
        "new_facility_proposals": new_facility_proposals,
    }


__all__ = ["compute_recommendations"]
