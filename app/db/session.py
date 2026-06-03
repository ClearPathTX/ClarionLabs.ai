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
# Connection Pool Settings
# - pool_size: Number of persistent connections to maintain
# - max_overflow: Additional connections allowed when pool is exhausted
# - pool_timeout: Seconds to wait for a connection from pool
# - pool_recycle: Seconds before connection is recycled (prevents stale connections)
# - pool_pre_ping: Check connection is alive before using
# ============================================================================
POOL_SETTINGS = {
    "poolclass": QueuePool,
    # Defaults tuned for backend API tasks (1 uvicorn worker per task, 4-12 tasks).
    # Celery workers override via task-def env vars to smaller pools (3/5 for
    # ClarionLabs celery, 2/3 for CPTS celery) because Celery multiplies by
    # --concurrency per worker. RDS r6g.large has ~700 max_connections;
    # see scripts/setup-ecs-autoscaling.sh for the full budget math.
    "pool_size": int(os.environ.get("DB_POOL_SIZE", "15")),
    "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", "15")),
    "pool_timeout": int(os.environ.get("DB_POOL_TIMEOUT", "5")),
    "pool_recycle": 1800,      # Recycle connections every 30 minutes
    "pool_pre_ping": os.environ.get("DB_POOL_PRE_PING", "1") not in ("0", "false", "False"),
}

# ============================================================================
# PostgreSQL Session Options
# - idle_in_transaction_session_timeout: Kill connections idle in transaction
#   This prevents long-running "idle in transaction" sessions from blocking
#   DDL operations like ALTER TABLE. Set to 5 minutes (300000ms).
# - statement_timeout: Kill queries running longer than 2 minutes (120000ms)
# ============================================================================
def set_pg_session_options(dbapi_conn, connection_record):
    """Set PostgreSQL session options on each new connection."""
    cursor = dbapi_conn.cursor()
    # Terminate idle in transaction sessions after 5 minutes
    cursor.execute("SET idle_in_transaction_session_timeout = '300000'")
    # Terminate long-running statements after 2 minutes
    cursor.execute("SET statement_timeout = '120000'")
    cursor.close()


def reset_role_on_checkout(dbapi_conn, connection_record, connection_proxy):
    """
    Reset PostgreSQL ROLE on every connection checkout from the pool.

    Prevents stale SET ROLE app_user from leaking between sessions.
    Without this, get_unscoped_session() can receive a connection that
    still has RLS active from a previous request, causing queries to
    return 0 rows instead of the full dataset.
    """
    cursor = dbapi_conn.cursor()
    cursor.execute("RESET ROLE")
    cursor.close()

# ============================================================================
# Consolidated Database (clarion_postgres)
# All tables live in a single database after multi-tenant consolidation.
# ============================================================================
engine = create_engine(settings.DATABASE_URI, **POOL_SETTINGS)
event.listen(engine, "connect", set_pg_session_options)
event.listen(engine, "checkout", reset_role_on_checkout)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ============================================================================
# Connection Pool Monitoring
# Logs pool usage on checkout/checkin to detect exhaustion early.
# ============================================================================
@event.listens_for(engine, "checkout")
def _on_checkout(dbapi_conn, connection_record, connection_proxy):
    pool = engine.pool
    checked_out = pool.checkedout()
    total = pool.size() + pool.overflow()
    if checked_out > pool.size():
        logger.warning(f"[POOL] checkout: {checked_out}/{total} connections in use (overflow active)")


@event.listens_for(engine, "checkin")
def _on_checkin(dbapi_conn, connection_record):
    pool = engine.pool
    checked_out = pool.checkedout()
    total = pool.size() + pool.overflow()
    if checked_out > pool.size():
        logger.warning(f"[POOL] checkin: {checked_out}/{total} connections still in use (overflow active)")

# Base for SQLAlchemy models
Base = declarative_base()

# ============================================================================
# RLS Context Variable
# Set by TenantContext (tenant.py) before get_db() yields the session.
# When set, get_db() activates RLS via SET ROLE + app.current_org_id.
# When None, session runs as postgres superuser (bypasses RLS).
# ============================================================================
_current_org_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    '_current_org_id', default=None
)

# ============================================================================
# Facility Context Variable (Epic 12 Phase 1.5)
# Set by FacilityContext (app/core/facility_context.py) when a route resolves
# the user's current facility. Phase 1 only sets the value; Phase 3's RLS
# policies will read it via current_setting('app.current_facility_id').
# A value of None / empty string means "all facilities" mode (org admins
# in cross-facility views).
# ============================================================================
_current_facility_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    '_current_facility_id', default=None
)

# Track whether RLS role exists (checked once at startup)
_rls_available: bool | None = None


def _check_rls_available(db) -> bool:
    """Check if the app_user role exists (migration 042 has run)."""
    global _rls_available
    if _rls_available is not None:
        return _rls_available
    try:
        result = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'"))
        _rls_available = result.scalar() is not None
        if not _rls_available:
            logger.warning("RLS role 'app_user' not found — running without RLS enforcement")
    except Exception:
        _rls_available = False
    return _rls_available


# ============================================================================
# Database Dependency for FastAPI
# ============================================================================

def activate_rls(db, org_id: str) -> bool:
    """
    Activate RLS on a db session for the given org_id.

    Called by TenantContext after resolving the org. This must happen on
    the SAME db session that the route handler uses (FastAPI caches get_db()
    per request), because get_db() yields before TenantContext runs.

    Returns True if RLS was activated, False otherwise.
    """
    if _check_rls_available(db):
        db.execute(text("SET ROLE app_user"))
        db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(org_id)})
        return True
    return False


def activate_facility_session(
    db,
    facility_id: Optional[str],
    facility_ids: Optional[list] = None,
) -> bool:
    """Set the session-level facility scope vars for RLS (Epic 12).

    Two session vars drive the facility RLS policy:
      - ``app.current_facility_id``  — a single facility id (SINGLE mode), or
        '' for whole-org / aggregate modes.
      - ``app.current_facility_ids`` — a comma-joined list of facility ids
        for MY-FACILITIES mode (a multi-facility non-admin user viewing an
        aggregate across only their own facilities), or '' otherwise.

    The RLS USING clause passes a row when EITHER var matches (or both are
    empty = whole-org). Always set BOTH so a stale value from an earlier
    statement in the same transaction can't leak into this request.

    Mirrors activate_rls(). Safe to call with all-None (whole-org / no-op).
    Returns True on success, False on any DB-level failure (logged, not
    raised — facility scoping should never block a request on a var hiccup).
    """
    single_value = str(facility_id) if facility_id else ''
    list_value = ",".join(str(f) for f in facility_ids) if facility_ids else ''
    try:
        db.execute(
            text("SELECT set_config('app.current_facility_id', :v, true)"),
            {"v": single_value},
        )
        db.execute(
            text("SELECT set_config('app.current_facility_ids', :v, true)"),
            {"v": list_value},
        )
        return True
    except Exception as e:
        logger.warning(f"Failed to set facility session var: {e}")
        return False


def deactivate_rls_for_internal_user(db, current_user) -> bool:
    """
    Deactivate RLS for internal/platform users by resetting to the default
    database role (postgres superuser), which bypasses all RLS policies.

    Called after activate_rls() runs via TenantContext. SaaS users are
    unaffected — RLS stays active for tenant isolation.

    How it works:
      1. TenantContext calls activate_rls() → SET ROLE app_user (restricted)
      2. This function calls RESET ROLE → reverts to postgres (superuser)
      3. Superusers automatically bypass RLS in PostgreSQL

    Returns True if RLS was deactivated, False otherwise.
    """
    if getattr(current_user, "user_type", None) != "internal":
        return False
    try:
        db.execute(text("RESET ROLE"))
        logger.debug("RLS deactivated for internal user {}", current_user.id)
        return True
    except (OperationalError, ProgrammingError):
        # SQLite (tests) does not support RESET ROLE
        return False


def get_db():
    """
    Get database session (clarion_postgres — consolidated single database).

    RLS is activated later by TenantContext via activate_rls() on this same session.
    RESET ROLE is always called in finally to ensure clean connection return to pool.

    Example:
        @router.get("/data")
        async def get_data(db: Session = Depends(get_db)):
            return db.query(SomeModel).all()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            db.execute(text("RESET ROLE"))
        except Exception:
            pass
        db.rollback()  # Explicitly rollback any uncommitted transaction
        db.close()


def get_org_scoped_session(org_id: str):
    """
    Create a session for org-scoped worker tasks.

    Activates RLS for the given org_id.

    Usage in Celery workers:
        db = get_org_scoped_session(org_id)
        try:
            leads = db.query(Lead).filter(Lead.organization_id == org_id).all()
        finally:
            db.close()
    """
    db = SessionLocal()
    try:
        if _check_rls_available(db):
            db.execute(text("SET ROLE app_user"))
            db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(org_id)})
    except Exception as e:
        logger.warning(f"Failed to set RLS for org {org_id}: {e}")
    return db


def get_app_db():
    """
    Dedicated session for conversation/message persistence.

    Same database (clarion_postgres) as get_db(), but a separate session object
    so that conversation CRUD transactions are isolated from the InsightsGenerator's
    session. This prevents mid-flight commits/rollbacks on the marketing_db session
    from corrupting or losing conversation saves.

    Does NOT activate RLS — Conversation and Message rows are already filtered by
    user_id in the query layer. No org-scoped SET ROLE needed here.

    Example:
        @router.post("/chat")
        async def chat(
            marketing_db: Session = Depends(get_db),
            app_db: Session = Depends(get_app_db),
        ):
            ...
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


def get_unscoped_session():
    """
    Create a session for cross-org operations (ML learning, analytics aggregation).

    Explicitly named to flag intentional bypass of tenant isolation.
    No SET ROLE → runs as postgres → bypasses RLS.

    Usage in Celery workers:
        db = get_unscoped_session()
        try:
            all_data = db.query(Model).all()  # Cross-org intentionally
        finally:
            db.close()
    """
    return SessionLocal()
