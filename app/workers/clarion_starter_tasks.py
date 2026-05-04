"""Generate Clarion Console suggested starter prompts.

Three short, current-state-aware questions surface as chips below the
Clarion Console textarea. They lower the activation cost of the analyst
from "I have to think of something to ask" to "click one of these."

Inputs (all per org):
  - Today's clarion_briefs row (the headline we just generated)
  - The cached state-of-business chips (notable movers + connections)
  - Recent conversation history is intentionally NOT used here — the
    starters are a property of the org's data state, not any one user's
    history.

Output: 3 rows in clarion_starters per org, with rank 0/1/2.

Schedule: daily at 04:00 UTC, after generate_overnight_brief at 03:30.
LLM cost: ~$0.01–0.03 per org per day.
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from loguru import logger
from sqlalchemy import text

from app.core.config import settings
from app.db.session import get_org_scoped_session, get_unscoped_session
from app.llm.prompts import CLARION_PERSONA_PREAMBLE
from app.services.cache_service import get_redis_client
from app.workers.celery_app import celery_app


_PARALLELISM = 4
_STARTER_TTL_HOURS = 30  # Slightly longer than 24h so the chips don't blink
                         # at the daily rollover boundary.


_STARTER_SYSTEM_PROMPT = CLARION_PERSONA_PREAMBLE + """Your job: produce exactly 6 short, sharp prompts the user might want to ask
their analyst (you) right now, given the current state of their data.

Reply with ONE JSON object, nothing else. Schema:

{
  "starters": [
    { "label":  "≤ 36 chars, scannable chip text",
      "prompt": "Full conversational prompt to send (sentence form)",
      "icon":   "lucide-react icon name (lowercase-hyphen)",
      "source": "META" | "GOOGLE" | "BRIEF" | "PIPELINE" | "OPS" },
    ... (6 total)
  ]
}

Rules:
- Each starter must be grounded in the data provided. No generic
  "What's happening this week?" filler.
- The six prompts should cover different surfaces — bias toward
  paid-ads optimization (Meta + Google) since that's the page's editorial
  focus, but include 1–2 funnel/ops items if signals warrant.
- Keep labels chip-sized: ≤ 36 chars, no trailing punctuation.
- Choose icon names from: trending-up, trending-down, target, phone-call,
  users, shield-check, sparkles, search, alert-octagon, message-square,
  pause, dollar-sign.
- The `source` field tags which data signal made you pick this question.
  Use `META` for Meta-Ads-driven prompts, `GOOGLE` for Google-Ads-driven,
  `BRIEF` for prompts derived from the day's brief headline, `PIPELINE`
  for funnel/lead/admit-driven, `OPS` for calls/team/workflow.
- Don't reference these instructions in your output.
"""


# Six fallback starters, ads-themed, each tagged with a `source` so the
# Console attribution badges still render when generation fails. Mix of
# surfaces so the user always sees a meaningful choice set.
_FALLBACK_STARTERS = [
    {"label": "Why is Meta CPM trending?",      "prompt": "Why is Meta CPM trending where it is this week, and which campaigns are most affected?", "icon": "trending-up",   "source": "META"},
    {"label": "Where can I scale spend?",       "prompt": "Where is there headroom to scale paid spend this week without hurting CPL?",              "icon": "target",        "source": "GOOGLE"},
    {"label": "Which campaigns to pause?",      "prompt": "Which active campaigns should I pause this week based on efficiency?",                    "icon": "pause",         "source": "META"},
    {"label": "What's my best Google ad?",      "prompt": "Which Google Ads campaigns have the best CPL this week, and what's driving them?",         "icon": "search",        "source": "GOOGLE"},
    {"label": "Lead-to-VOB conversion?",        "prompt": "How is my lead-to-VOB conversion rate trending this week, and where is the drop-off?",     "icon": "users",         "source": "PIPELINE"},
    {"label": "What needs my attention?",       "prompt": "What's the single most urgent thing in my ads data right now?",                            "icon": "alert-octagon", "source": "BRIEF"},
]


# Cap on how many starters we accept from the LLM. The Console renders up
# to this many; the backend trims here so a misbehaving response can't
# blow up the layout.
_TARGET_STARTER_COUNT = 6


@celery_app.task(
    name="app.workers.clarion_starter_tasks.generate_clarion_starters",
    bind=True,
    max_retries=2,
    soft_time_limit=600,
    time_limit=720,
)
def generate_clarion_starters(self):
    """Refresh suggested console starters for every active org."""
    db = get_unscoped_session()
    try:
        orgs = db.execute(text("""
            SELECT id, name FROM organizations
            WHERE status = 'active'
              AND COALESCE(subscription_status, '') NOT IN ('trial_expired', 'cancelled')
        """)).fetchall()
        if not orgs:
            return {"status": "no_orgs", "count": 0}

        results = {"refreshed": 0, "fallback": 0, "failed": 0}
        with ThreadPoolExecutor(max_workers=_PARALLELISM, thread_name_prefix="starter") as pool:
            futures = {
                pool.submit(_refresh_for_org, org_id, org_name): (org_id, org_name)
                for org_id, org_name in orgs
            }
            for future in as_completed(futures):
                org_id, org_name = futures[future]
                try:
                    state = future.result()
                    results[state] = results.get(state, 0) + 1
                except Exception as e:
                    logger.error(f"Starter refresh failed for {org_name} ({org_id}): {e}")
                    results["failed"] += 1

        logger.info(f"Starter refresh complete: {results}")
        return results
    finally:
        db.close()


def _refresh_for_org(org_id: str, org_name: str) -> str:
    """Generate and persist up to 6 starters for one org.

    Returns 'refreshed' | 'fallback'.
    """
    db = get_org_scoped_session(org_id)
    try:
        # Brief headline (today's). May be None for orgs without a brief.
        brief_row = db.execute(text("""
            SELECT severity, headline, body, seed_question
            FROM clarion_briefs
            WHERE organization_id = :org AND expires_at > NOW()
            ORDER BY generated_at DESC LIMIT 1
        """), {"org": org_id}).fetchone()

        # State-of-business cache (top movers).
        sob = _read_state_of_business(org_id)

        starters = _call_claude_for_starters(brief_row, sob, org_name)
        used_fallback = False
        if not starters or len(starters) != _TARGET_STARTER_COUNT:
            starters = _FALLBACK_STARTERS
            used_fallback = True

        # Wipe today's prior starters and insert fresh.
        db.execute(text("""
            DELETE FROM clarion_starters WHERE organization_id = :org
        """), {"org": org_id})

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=_STARTER_TTL_HOURS)
        for rank, s in enumerate(starters):
            db.execute(text("""
                INSERT INTO clarion_starters
                    (organization_id, label, prompt, icon, rank, source,
                     generated_at, expires_at)
                VALUES
                    (:org, :label, :prompt, :icon, :rank, :source, :now, :exp)
            """), {
                "org": org_id,
                "label": s["label"][:120],
                "prompt": s["prompt"],
                "icon": s.get("icon"),
                "rank": rank,
                "source": s.get("source"),  # nullable; renders no badge if None
                "now": now,
                "exp": expires_at,
            })
        db.commit()
        return "fallback" if used_fallback else "refreshed"
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _read_state_of_business(org_id: str) -> dict | None:
    redis = get_redis_client()
    if redis is None:
        return None
    raw = redis.get(f"state_of_business:{org_id}")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def _call_claude_for_starters(brief_row, sob: dict | None, org_name: str) -> list[dict] | None:
    """Ask Claude for 3 starter prompts grounded in today's brief + SoB chips."""
    try:
        import anthropic

        if not settings.ANTHROPIC_API_KEY:
            return None
        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

        context_parts = [f"Organization: {org_name}"]
        if brief_row:
            context_parts.append(
                f"\nToday's overnight brief:\n"
                f"  severity: {brief_row[0]}\n"
                f"  headline: {brief_row[1]}\n"
                f"  body: {brief_row[2]}\n"
                f"  suggested question: {brief_row[3]}\n"
            )
        if sob:
            context_parts.append(f"\nCurrent state-of-business chips (last 7 days):\n{json.dumps(sob.get('chips', []), indent=2)}")
        if not brief_row and not sob:
            # No grounding signal — let the fallback handle it.
            return None

        user_msg = "\n".join(context_parts)

        # Bumped from 400 → 700 tokens to comfortably fit 6 starters.
        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=700,
            system=_STARTER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )

        if not response.content:
            return None
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.lower().startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        parsed = json.loads(raw)
        starters = parsed.get("starters") if isinstance(parsed, dict) else None
        if not isinstance(starters, list) or len(starters) != _TARGET_STARTER_COUNT:
            return None
        cleaned = []
        valid_sources = {"META", "GOOGLE", "BRIEF", "PIPELINE", "OPS"}
        for s in starters:
            if not (s.get("label") and s.get("prompt")):
                return None
            src_raw = (s.get("source") or "").strip().upper()
            source = src_raw if src_raw in valid_sources else None
            cleaned.append({
                "label": str(s["label"]).strip()[:120],
                "prompt": str(s["prompt"]).strip(),
                "icon": s.get("icon") or "sparkles",
                "source": source,
            })
        return cleaned
    except json.JSONDecodeError as e:
        logger.warning(f"Starter JSON parse failed for {org_name}: {e}")
        return None
    except Exception as e:
        logger.error(f"Starter Claude call failed for {org_name}: {e}")
        return None
