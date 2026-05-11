"""
CRM API - Lead and Call Management Module

Features:
- Lead CRUD with full Salesforce parity
- Call tracking and analytics
- B.E.N./VOB integration for eligibility checks
- Campaign performance analytics
- Geographic and conversion analytics
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import Organization, User
from .helpers import get_user_or_api_key, get_org_id_for_user, get_member_role, is_biller_role

from .leads import router as leads_router
from .calls import router as calls_router
from .vob import router as vob_router
from .vob_records import router as vob_records_router
from .analytics import router as analytics_router
from .exports import router as exports_router
from .notes import router as notes_router
from .tasks import router as tasks_router
from .contacts import router as contacts_router
from .list_views import router as list_views_router
from .custom_fields import router as custom_fields_router
from .duplicates import router as duplicates_router
from .timeline import router as timeline_router
from .audit_history import router as audit_history_router
from .picklists import router as picklists_router
from .import_wizard import router as import_wizard_router
from .files import router as files_router
from .workflows import router as workflows_router
from .ctm_lead_sync import router as ctm_lead_sync_router
from .team_groups import router as team_groups_router
from .pre_screen import router as pre_screen_router
from .opportunities import router as opportunities_router
from .prospects import router as prospects_router
from .followers import router as followers_router
from .lead_messenger import router as lead_messenger_router
from .my_facilities import router as my_facilities_router
from .settings import router as settings_router


# ── Biller-gate dependency ──────────────────────────────────────────
# Applied to all non-VOB routers so biller-role users are restricted
# to VOB endpoints only.

async def _reject_biller_dep(
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """FastAPI dependency that blocks biller-role users from non-VOB routes."""
    if user is None:
        return  # API-key auth — no restrictions
    org_id = get_org_id_for_user(user, db)
    if org_id and get_member_role(user, org_id, db) == 'biller':
        raise HTTPException(status_code=403, detail="Biller role can only access VOB endpoints")

_no_biller = [Depends(_reject_biller_dep)]


# Create main router with prefix
router = APIRouter(prefix="/crm", tags=["CRM"])

# ── VOB routes — biller-accessible ──────────────────────────────────
router.include_router(vob_router)
router.include_router(vob_records_router)

# ── All other routes — biller blocked ───────────────────────────────
router.include_router(leads_router, dependencies=_no_biller)
router.include_router(calls_router, dependencies=_no_biller)
router.include_router(analytics_router, dependencies=_no_biller)
router.include_router(exports_router, dependencies=_no_biller)
router.include_router(notes_router, dependencies=_no_biller)
router.include_router(tasks_router, dependencies=_no_biller)
router.include_router(contacts_router, dependencies=_no_biller)
router.include_router(list_views_router, dependencies=_no_biller)
router.include_router(custom_fields_router, dependencies=_no_biller)
router.include_router(duplicates_router, dependencies=_no_biller)
router.include_router(timeline_router, dependencies=_no_biller)
router.include_router(audit_history_router, dependencies=_no_biller)
router.include_router(picklists_router, dependencies=_no_biller)
router.include_router(import_wizard_router, dependencies=_no_biller)
router.include_router(files_router)  # VOB file endpoints need biller access; lead-file endpoints guard internally
router.include_router(workflows_router, dependencies=_no_biller)
router.include_router(ctm_lead_sync_router, dependencies=_no_biller)
router.include_router(team_groups_router, dependencies=_no_biller)
router.include_router(pre_screen_router, dependencies=_no_biller)
router.include_router(prospects_router, dependencies=_no_biller)
router.include_router(opportunities_router, dependencies=_no_biller)
router.include_router(followers_router, dependencies=_no_biller)
router.include_router(lead_messenger_router, dependencies=_no_biller)
router.include_router(my_facilities_router, dependencies=_no_biller)
router.include_router(settings_router, dependencies=_no_biller)


# ── Lightweight org CRM config endpoint ─────────────────────────────
@router.get("/config")
async def get_crm_config(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return CRM-specific org settings + user role for the current user's organization."""
    org_id = get_org_id_for_user(user, db)
    role = get_member_role(user, org_id, db) if org_id else "viewer"
    defaults = {"skip_prospect_stage": True, "disable_lead_delete": False, "user_role": role}
    if not org_id:
        return defaults
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return defaults
    crm_settings = (org.settings or {}).get("crm", {})
    return {
        "skip_prospect_stage": crm_settings.get("skip_prospect_stage", True),
        "disable_lead_delete": crm_settings.get("disable_lead_delete", False),
        "facility_contact_email": crm_settings.get("facility_contact_email", ""),
        "quarterly_admit_target": crm_settings.get("quarterly_admit_target", 18),
        "user_role": role,
    }


# ── Seller Hub: Quota endpoint ──────────────────────────────────────
@router.get("/quota")
async def get_crm_quota(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return quarterly admit quota progress for the current user's organization."""
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func
    from app.models.crm_models import CRMLead

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()
    q_month = (now.month - 1) // 3 * 3 + 1
    quarter_start = datetime(now.year, q_month, 1)
    quarter_end = datetime(now.year, q_month + 3, 1) if q_month + 3 <= 12 else datetime(now.year + 1, (q_month + 3) - 12, 1)
    days_left = max(0, (quarter_end - now).days)

    # Get target from org settings
    target = 18
    if org_id:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            target = (org.settings or {}).get("crm", {}).get("quarterly_admit_target", 18)

    # Count admitted this quarter
    q = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.admitted == True,
        CRMLead.updated_at >= quarter_start,
        CRMLead.updated_at < quarter_end,
    )
    if org_id:
        q = q.filter(CRMLead.organization_id == org_id)
    current = q.scalar() or 0

    # Weekly admits for histogram (last 8 weeks + current partial week)
    eight_weeks_ago = now - timedelta(weeks=8)
    weekly_q = (
        db.query(
            sa_func.date_trunc('week', CRMLead.updated_at).label("week"),
            sa_func.count().label("cnt"),
        )
        .filter(
            CRMLead.admitted == True,
            CRMLead.updated_at >= eight_weeks_ago,
        )
    )
    if org_id:
        weekly_q = weekly_q.filter(CRMLead.organization_id == org_id)
    weekly_rows = weekly_q.group_by("week").order_by("week").all()
    weekly = [{"week": str(r.week)[:10], "count": r.cnt} for r in weekly_rows]

    pace_pct = round((current / max(target, 1)) * 100)
    elapsed_pct = round(((quarter_end - quarter_start).days - days_left) / max((quarter_end - quarter_start).days, 1) * 100)
    pace_delta = current - round(target * elapsed_pct / 100)

    return {
        "target": target,
        "current": current,
        "days_left": days_left,
        "quarter": f"Q{(now.month - 1) // 3 + 1}",
        "pace_pct": pace_pct,
        "pace_delta": pace_delta,
        "weekly": weekly,
    }


# ── Seller Hub: Signals endpoint ────────────────────────────────────
@router.get("/signals")
async def get_crm_signals(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return prioritized AI-generated action items for the Seller Hub."""
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func, or_, and_
    from app.models.crm_models import CRMLead, CRMNote
    from app.models.sqlalchemy_models import CRMVOBRecord

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()
    signals = []

    if not org_id:
        return {"signals": signals}

    # 1. Stalled VOBs — sent/in_progress status older than 24h
    stalled_cutoff = now - timedelta(hours=24)
    stalled_vobs = (
        db.query(sa_func.count())
        .select_from(CRMVOBRecord)
        .filter(
            CRMVOBRecord.organization_id == org_id,
            CRMVOBRecord.status.in_(["sent", "in_progress"]),
            CRMVOBRecord.updated_at < stalled_cutoff,
        )
        .scalar() or 0
    )
    if stalled_vobs > 0:
        signals.append({
            "kind": "alert",
            "text": f"{stalled_vobs} VOB{'s' if stalled_vobs != 1 else ''} stalled for 24+ hours — payor follow-up needed.",
            "action": "View VOB queue",
            "action_path": "/vob-dashboard",
            "priority": 1,
        })

    # 2. Untouched inquiries (new leads with no activity, created > 6h ago)
    sla_cutoff = now - timedelta(hours=6)
    untouched = (
        db.query(sa_func.count())
        .select_from(CRMLead)
        .filter(
            CRMLead.organization_id == org_id,
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
            CRMLead.last_activity_at.is_(None),
            CRMLead.created_at < sla_cutoff,
            CRMLead.created_at >= now - timedelta(days=7),
        )
        .scalar() or 0
    )
    if untouched > 0:
        signals.append({
            "kind": "alert",
            "text": f"{untouched} new inquir{'ies' if untouched != 1 else 'y'} untouched past 6h — first-touch SLA at risk.",
            "action": "Open queue",
            "action_path": "/prospects",
            "priority": 2,
        })

    # 3. Cooling prospects (last touch 48-168h ago)
    cool_start = now - timedelta(hours=168)
    cool_end = now - timedelta(hours=48)
    cooling = (
        db.query(sa_func.count())
        .select_from(CRMLead)
        .filter(
            CRMLead.organization_id == org_id,
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
            CRMLead.last_activity_at.between(cool_start, cool_end),
            CRMLead.admitted == False,
        )
        .scalar() or 0
    )
    if cooling > 0:
        signals.append({
            "kind": "heads-up",
            "text": f"{cooling} prospect{'s' if cooling != 1 else ''} cooling — no touch in 2-7 days.",
            "action": "View cooling",
            "action_path": "/my-prospects",
            "priority": 3,
        })

    # 4. VOB failures needing re-run
    denied_vobs = (
        db.query(sa_func.count())
        .select_from(CRMVOBRecord)
        .filter(
            CRMVOBRecord.organization_id == org_id,
            CRMVOBRecord.status == "denied",
            CRMVOBRecord.updated_at >= now - timedelta(days=7),
        )
        .scalar() or 0
    )
    if denied_vobs > 0:
        signals.append({
            "kind": "heads-up",
            "text": f"{denied_vobs} VOB{'s' if denied_vobs != 1 else ''} denied this week — check for secondary insurance.",
            "action": "View denied",
            "action_path": "/vob-dashboard",
            "priority": 4,
        })

    # 5. Wins — admit rate above threshold
    total_leads = (
        db.query(sa_func.count()).select_from(CRMLead)
        .filter(CRMLead.organization_id == org_id, or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)))
        .scalar() or 0
    )
    admitted = (
        db.query(sa_func.count()).select_from(CRMLead)
        .filter(CRMLead.organization_id == org_id, CRMLead.admitted == True, or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)))
        .scalar() or 0
    )
    if total_leads > 0 and admitted > 0:
        rate = round(admitted / total_leads * 100)
        if rate >= 15:
            signals.append({
                "kind": "win",
                "text": f"Admit rate at {rate}% ({admitted}/{total_leads}) — keep the momentum.",
                "action": None,
                "action_path": None,
                "priority": 10,
            })

    signals.sort(key=lambda s: s["priority"])
    return {"signals": signals}


# ── Seller Hub: Narration endpoint (Claude Haiku) ───────────────────
@router.get("/narration")
async def get_crm_narration(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Generate a one-sentence AI narration for the Seller Hub hero banner.

    Uses Claude Haiku for speed (~300ms). Falls back to a template if the
    LLM call fails.
    """
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func, or_
    from app.models.crm_models import CRMLead
    from app.models.sqlalchemy_models import CRMVOBRecord

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()

    if not org_id:
        return {"narration": "Add your first prospect to get started.", "source": "template"}

    # Gather lightweight context
    total = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id,
        or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
    ).scalar() or 0

    admitted = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id, CRMLead.admitted == True,
    ).scalar() or 0

    stalled_vobs = db.query(sa_func.count()).select_from(CRMVOBRecord).filter(
        CRMVOBRecord.organization_id == org_id,
        CRMVOBRecord.status.in_(["sent", "in_progress"]),
        CRMVOBRecord.updated_at < now - timedelta(hours=12),
    ).scalar() or 0

    cooling = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id,
        or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
        CRMLead.last_activity_at.between(now - timedelta(hours=168), now - timedelta(hours=48)),
        CRMLead.admitted == False,
    ).scalar() or 0

    overdue_tasks_count = 0
    try:
        from app.models.crm_models import CRMTask
        overdue_tasks_count = db.query(sa_func.count()).select_from(CRMTask).filter(
            CRMTask.organization_id == org_id,
            CRMTask.status != "done",
            CRMTask.due_date < now.date(),
        ).scalar() or 0
    except Exception:
        pass

    # Top prospect needing attention (highest score with cooling status)
    top_prospect = None
    try:
        top = (
            db.query(CRMLead.contact_name, CRMLead.insurance_name, CRMLead.last_activity_at)
            .filter(
                CRMLead.organization_id == org_id,
                or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
                CRMLead.last_activity_at.between(now - timedelta(hours=168), now - timedelta(hours=12)),
                CRMLead.admitted == False,
            )
            .order_by(CRMLead.lead_score.desc().nullslast())
            .first()
        )
        if top and top.contact_name:
            hrs = int((now - top.last_activity_at).total_seconds() / 3600) if top.last_activity_at else 0
            top_prospect = {"name": top.contact_name, "payer": top.insurance_name, "hours": hrs}
    except Exception:
        pass

    context = {
        "total_pipeline": total,
        "admitted": admitted,
        "stalled_vobs": stalled_vobs,
        "cooling_prospects": cooling,
        "overdue_tasks": overdue_tasks_count,
        "top_prospect": top_prospect,
    }

    # Try Claude Haiku for a natural narration
    try:
        from app.llm.llm_service import ClaudeService
        import anthropic

        claude = ClaudeService()
        response = await claude.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=120,
            system="You are Clarion, an AI admissions coach for behavioral health facilities. Generate ONE concise sentence (max 30 words) summarizing what the seller should focus on right now. Be direct and actionable. Use specific numbers. No greetings or filler.",
            messages=[{"role": "user", "content": f"Pipeline context: {context}"}],
        )
        narration = response.content[0].text.strip()
        return {"narration": narration, "source": "claude"}
    except Exception as e:
        from loguru import logger
        logger.debug(f"Narration LLM fallback: {e}")
        # Template fallback
        parts = []
        if stalled_vobs > 0:
            parts.append(f"{stalled_vobs} VOB{'s' if stalled_vobs != 1 else ''} need eyes")
        if cooling > 0:
            parts.append(f"{cooling} prospect{'s' if cooling != 1 else ''} cooling")
        if overdue_tasks_count > 0:
            parts.append(f"{overdue_tasks_count} overdue task{'s' if overdue_tasks_count != 1 else ''}")
        if top_prospect:
            parts.append(f"Start with {top_prospect['name']}")
        narration = ". ".join(parts) + "." if parts else f"{total} prospects in pipeline, {admitted} admitted."
        return {"narration": narration, "source": "template"}
