"""
Standalone CRM Database Session
================================
Separate engine, session factory, and RLS helpers for the CRM database (clarion_crm).

All CRM models inherit from CRMBase (not the main Base). CRM routes use
get_crm_db() instead of get_db().

The only link to clarion_postgres is organization_id (soft reference).
User IDs are Integer but have no FK constraint (cross-DB).
"""
from __future__ import annotations

import contextvars
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
from loguru import logger
from app.core.config import settings

# ============================================================================
# Connection Pool Settings (mirrors main DB pool config)
# ============================================================================
CRM_POOL_SETTINGS = {
    "poolclass": QueuePool,
    "pool_size": int(os.environ.get("CRM_DB_POOL_SIZE", "20")),
    "max_overflow": int(os.environ.get("CRM_DB_MAX_OVERFLOW", "30")),
    "pool_timeout": 10,
    "pool_recycle": 1800,
    "pool_pre_ping": os.environ.get("CRM_DB_POOL_PRE_PING", "1") not in ("0", "false", "False"),
}


# ============================================================================
# PostgreSQL Session Options
# ============================================================================
def _set_crm_pg_session_options(dbapi_conn, connection_record):
    """Set PostgreSQL session options on each new CRM connection."""
    cursor = dbapi_conn.cursor()
    cursor.execute("SET idle_in_transaction_session_timeout = '300000'")
    cursor.execute("SET statement_timeout = '120000'")
    cursor.close()


def _reset_crm_role_on_checkout(dbapi_conn, connection_record, connection_proxy):
    """Reset PostgreSQL ROLE on every CRM connection checkout from the pool."""
    cursor = dbapi_conn.cursor()
    cursor.execute("RESET ROLE")
    cursor.close()


# ============================================================================
# CRM Database Engine & Session Factory
# ============================================================================
crm_engine = create_engine(settings.CRM_DATABASE_URI, **CRM_POOL_SETTINGS)
event.listen(crm_engine, "connect", _set_crm_pg_session_options)
event.listen(crm_engine, "checkout", _reset_crm_role_on_checkout)
CRMSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=crm_engine)

# Separate declarative base for CRM models
CRMBase = declarative_base()


# ============================================================================
# Connection Pool Monitoring
# ============================================================================
@event.listens_for(crm_engine, "checkout")
def _on_crm_checkout(dbapi_conn, connection_record, connection_proxy):
    pool = crm_engine.pool
    checked_out = pool.checkedout()
    total = pool.size() + pool.overflow()
    if checked_out > pool.size():
        logger.warning(f"[CRM_POOL] checkout: {checked_out}/{total} connections in use (overflow active)")


@event.listens_for(crm_engine, "checkin")
def _on_crm_checkin(dbapi_conn, connection_record):
    pool = crm_engine.pool
    checked_out = pool.checkedout()
    total = pool.size() + pool.overflow()
    if checked_out > pool.size():
        logger.warning(f"[CRM_POOL] checkin: {checked_out}/{total} connections still in use (overflow active)")


# ============================================================================
# RLS Context Variable for CRM DB
# ============================================================================
_crm_current_org_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    '_crm_current_org_id', default=None
)

_crm_rls_available: bool | None = None


def _check_crm_rls_available(db) -> bool:
    """Check if the app_user role exists in the CRM database."""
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
    Get CRM database session (clarion_crm — standalone CRM database).

    RLS is activated later by TenantContext via activate_crm_rls() on this same session.
    RESET ROLE is always called in finally to ensure clean connection return to pool.

    Example:
        @router.get("/leads")
        async def get_leads(crm_db: Session = Depends(get_crm_db)):
            return crm_db.query(CRMLead).all()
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

    Usage in Celery workers:
        db = get_crm_org_scoped_session(org_id)
        try:
            leads = db.query(CRMLead).all()
        finally:
            db.close()
    """
    db = CRMSessionLocal()
    try:
        if _check_crm_rls_available(db):
            db.execute(text("SET ROLE app_user"))
            db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(org_id)})
    except Exception as e:
        logger.warning(f"Failed to set CRM RLS for org {org_id}: {e}")
    return db
