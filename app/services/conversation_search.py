"""
Full-text search across conversation messages.

Uses Postgres `tsvector` + `websearch_to_tsquery` ranking so the AI Analyst
chat history search returns relevance-ordered hits (with `<mark>`-highlighted
snippets) instead of the older naive `ILIKE %query%` substring match.

The `Message.search_vector` column is maintained by a BEFORE INSERT/UPDATE
trigger (see migration 157_add_message_search_index). Callers only run
SELECTs here.
"""
from typing import Any, Dict, List

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.core.tenant import apply_org_filter
from app.models.sqlalchemy_models import Conversation, Message


def search_messages_fts(
    db: Session,
    user_id: int,
    org_id: str,
    query: str,
    limit: int = 20,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """
    Run a full-text search across the current user's non-archived
    conversation messages.

    Returns a list of dicts (one per matching message) ordered by ts_rank_cd
    desc, then created_at desc. Each dict includes:
        message_id, conversation_id, conversation_title,
        role, content, created_at, rank, snippet

    Snippets wrap matched terms with <mark>...</mark>.
    Empty/whitespace-only queries return an empty list.
    """
    if not query or not query.strip():
        return []

    ts = func.websearch_to_tsquery('english', query)
    rank = func.ts_rank_cd(Message.search_vector, ts).label('rank')
    snippet = func.ts_headline(
        'english',
        Message.content,
        ts,
        'StartSel=<mark>,StopSel=</mark>,MaxFragments=2,MinWords=3,MaxWords=12',
    ).label('snippet')

    q = (
        db.query(Message, Conversation, rank, snippet)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .filter(Message.search_vector.op('@@')(ts))
        .filter(Conversation.user_id == user_id)
        .filter(Conversation.is_archived == False)  # noqa: E712 — SQLA needs `==`
    )
    q = apply_org_filter(q, Conversation, org_id)
    q = q.order_by(desc('rank'), desc(Message.created_at))

    rows = q.limit(limit).offset(offset).all()

    return [
        {
            'message_id': msg.id,
            'conversation_id': conv.id,
            'conversation_title': conv.title,
            'role': msg.role,
            'content': msg.content,
            'created_at': msg.created_at,
            'rank': float(r) if r is not None else 0.0,
            'snippet': sn,
        }
        for msg, conv, r, sn in rows
    ]
