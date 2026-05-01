"""
CRM Database Session
====================
The CRM tables (CRMEnhancement/CRMLead, notes, tasks, etc.) live in the
consolidated clarion_postgres database (same as the main application).

This module re-exports the main engine and session factory under CRM-specific
names so existing CRM route code (get_crm_db, activate_crm_rls, etc.) keeps
working unchanged while pointing at the correct database.

CRMBase is a separate declarative base used only by alembic_crm migrations.
Runtime CRM models are defined against the main Base (app.db.session.Base).
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.declarative import declarative_base
from loguru import logger

# CRM tables live in clarion_postgres — reuse the main engine and session factory.
from app.db.session import engine as crm_engine, SessionLocal as CRMSessionLocal

# Separate declarative base for alembic_crm migration tracking only.
# Runtime CRM models use the main Base (app.db.session.Base).
CRMBase = declarative_base()


# ============================================================================
# RLS Helpers for CRM sessions
# ============================================================================
_crm_rls_available: bool | None = None


def _check_crm_rls_available(db) -> bool:
    """Check if the app_user role exists in the database."""
    global _crm_rls_available
    if _crm_rls_available is not None:
        return _crm_rls_available
    try:
        result = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'"))
        _crm_rls_available = result.scalar() is not None
        if not _crm_rls_available:
            logger.warning("CRM DB: RLS role 'app_user' not found — running without RLS enforcement")
    except Exception:
        _crm_rls_available = False
    return _crm_rls_available


def activate_crm_rls(db, org_id: str) -> bool:
    """Activate RLS on a CRM db session for the given org_id."""
    if _check_crm_rls_available(db):
        db.execute(text("SET ROLE app_user"))
        db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(org_id)})
        return True
    return False


def deactivate_crm_rls_for_internal_user(db, current_user) -> bool:
    """Deactivate RLS for internal/platform users on CRM session."""
    if getattr(current_user, "user_type", None) != "internal":
        return False
    try:
        db.execute(text("RESET ROLE"))
        logger.debug("CRM RLS deactivated for internal user {}", current_user.id)
        return True
    except (OperationalError, ProgrammingError):
        return False


# ============================================================================
# FastAPI Dependencies
# ============================================================================

def get_crm_db():
    """
    Get CRM database session (clarion_postgres — same as main application DB).

    CRM tables live in the consolidated clarion_postgres database.
    RLS is activated later by TenantContext via activate_crm_rls() on this session.
    RESET ROLE is always called in finally to ensure clean connection return to pool.
    """
    db = CRMSessionLocal()
    try:
        yield db
    finally:
        try:
            db.execute(text("RESET ROLE"))
        except Exception:
            pass
        db.rollback()
        db.close()


def get_crm_org_scoped_session(org_id: str):
    """
    Create a CRM session for org-scoped worker tasks.

    Activates RLS for the given org_id.
    """
    db = CRMSessionLocal()
    try:
        if _check_crm_rls_available(db):
            db.execute(text("SET ROLE app_user"))
            db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(org_id)})
    except Exception as e:
        logger.warning(f"Failed to set CRM RLS for org {org_id}: {e}")
    return db
