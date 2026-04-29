"""
@Mention parsing and notification service.

Parses @username and @GroupName from note/message content, resolves to users,
and dispatches notifications via crm_notification_service.

Usage:
    from app.services.mention_service import parse_and_notify_mentions
    parse_and_notify_mentions(db, org_id, content, sender_name, extra_data)
"""

import re
from typing import Dict, List, Optional, Set

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    OrganizationMember, User,
    CRMTeamGroup, CRMTeamGroupMember,
)

# Matches @word, @first.last, @First_Last — captures the token after @
# Requires first char to be a letter or digit (not underscore) to avoid @_ artifacts
_MENTION_RE = re.compile(r"@([A-Za-z0-9][A-Za-z0-9_.]*)", re.UNICODE)


def parse_mentions(
    content: str,
    org_id: str,
    db: Session,
) -> List[Dict]:
    """
    Parse @mentions from text content and resolve to user IDs.

    Returns list of:
        {"type": "user", "user_id": int, "match": str}
        {"type": "group", "group_id": int, "user_ids": [int, ...], "match": str}

    Lookup order:
        1. Exact match on CRMTeamGroup.name (case-insensitive)
        2. Exact match on User.full_name (case-insensitive, spaces replaced with .)
        3. Prefix match on User.email (before @)
    """
    if not content or "@" not in content:
        return []

    tokens = _MENTION_RE.findall(content)
    if not tokens:
        return []

    # Deduplicate tokens (preserve order)
    seen = set()
    unique_tokens = []
    for t in tokens:
        lower = t.lower()
        if lower not in seen:
            seen.add(lower)
            unique_tokens.append(t)

    results = []
    resolved_user_ids: Set[int] = set()

    # Load org groups and members once
    groups = (
        db.query(CRMTeamGroup)
        .filter(
            CRMTeamGroup.organization_id == org_id,
            CRMTeamGroup.is_active == True,
        )
        .all()
    )
    group_map = {g.name.lower(): g for g in groups}

    # Load org users once
    members = (
        db.query(OrganizationMember, User)
        .join(User, OrganizationMember.user_id == User.id)
        .filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.status == "active",
            User.is_active == True,
        )
        .all()
    )

    for token in unique_tokens:
        token_lower = token.lower()

        # 1. Check group match
        if token_lower in group_map:
            group = group_map[token_lower]
            group_members = (
                db.query(CRMTeamGroupMember.user_id)
                .filter(CRMTeamGroupMember.group_id == group.id)
                .all()
            )
            user_ids = [m.user_id for m in group_members]
            results.append({
                "type": "group",
                "group_id": group.id,
                "group_name": group.name,
                "user_ids": user_ids,
                "match": token,
            })
            resolved_user_ids.update(user_ids)
            continue

        # 2. Check user match by full_name (replace . with space for comparison)
        name_query = token.replace(".", " ").replace("_", " ").lower()
        matched_user = None
        for member, user in members:
            full_name = (user.full_name or "").lower()
            if full_name == name_query:
                matched_user = user
                break

        if not matched_user:
            # 3. Prefix match on email (before @)
            for member, user in members:
                email_prefix = (user.email or "").split("@")[0].lower()
                if email_prefix == token_lower:
                    matched_user = user
                    break

        if matched_user and matched_user.id not in resolved_user_ids:
            results.append({
                "type": "user",
                "user_id": matched_user.id,
                "user_name": matched_user.full_name,
                "match": token,
            })
            resolved_user_ids.add(matched_user.id)

    return results


def notify_mentions(
    db: Session,
    org_id: str,
    mentions: List[Dict],
    sender_name: str,
    content_preview: str,
    extra_data: Optional[Dict] = None,
):
    """
    Send 'mention' notifications to all mentioned users.
    Deduplicates — each user gets at most one notification per call.
    """
    if not mentions:
        return

    from app.services.crm_notification_service import notify_crm_event

    notified: Set[int] = set()
    preview = content_preview[:200] if content_preview else ""

    for mention in mentions:
        if mention["type"] == "user":
            user_ids = [mention["user_id"]]
        else:  # group
            user_ids = mention.get("user_ids", [])

        for uid in user_ids:
            if uid in notified:
                continue
            notified.add(uid)

            try:
                notify_crm_event(
                    db, org_id, "mention", uid,
                    title=f"{sender_name} mentioned you",
                    message=preview,
                    extra_data={
                        **(extra_data or {}),
                        "sender_name": sender_name,
                        "mention_match": mention.get("match"),
                    },
                )
            except Exception as e:
                logger.warning(f"Failed to notify mention for user {uid}: {e}")


def parse_and_notify_mentions(
    db: Session,
    org_id: str,
    content: str,
    sender_name: str,
    extra_data: Optional[Dict] = None,
):
    """Convenience: parse mentions from content and send notifications in one call."""
    mentions = parse_mentions(content, org_id, db)
    if mentions:
        notify_mentions(db, org_id, mentions, sender_name, content, extra_data)
    return mentions
