from contextlib import contextmanager
from typing import Optional, Generator, TYPE_CHECKING
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import QueuePool
from app.core.config import settings

if TYPE_CHECKING:
    from app.core.security import OrganizationContext

# ============================================================================
# Connection Pool Settings for Remote AWS RDS
# - pool_size: Number of persistent connections to maintain
# - max_overflow: Additional connections allowed when pool is exhausted
# - pool_timeout: Seconds to wait for a connection from pool
# - pool_recycle: Seconds before connection is recycled (prevents stale connections)
# - pool_pre_ping: Check connection is alive before using
# ============================================================================
POOL_SETTINGS = {
    "poolclass": QueuePool,
    "pool_size": 10,           # Keep 10 connections ready
    "max_overflow": 20,        # Allow up to 30 total (10 + 20)
    "pool_timeout": 30,        # Wait up to 30s for connection
    "pool_recycle": 1800,      # Recycle connections every 30 minutes
    "pool_pre_ping": True,     # Verify connection is alive
}

# ============================================================================
# PostgreSQL Session Options
# - idle_in_transaction_session_timeout: Kill connections idle in transaction
#   This prevents long-running "idle in transaction" sessions from blocking
#   DDL operations like ALTER TABLE. Set to 5 minutes (300000ms).
# - statement_timeout: Kill queries running longer than 2 minutes (120000ms)
# ============================================================================
def set_pg_session_options(dbapi_conn, connection_record):
    """Set PostgreSQL session options on each connection checkout."""
    cursor = dbapi_conn.cursor()
    # Terminate idle in transaction sessions after 5 minutes
    cursor.execute("SET idle_in_transaction_session_timeout = '300000'")
    # Terminate long-running statements after 2 minutes
    cursor.execute("SET statement_timeout = '120000'")
    cursor.close()

# ============================================================================
# Unified Database Engine (clarion_postgres)
# After Phase 6 consolidation, all tables live in a single database.
# Both marketing and app data share the same connection pool.
# ============================================================================
engine = create_engine(settings.DATABASE_URI, **POOL_SETTINGS)
event.listen(engine, "connect", set_pg_session_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Backward compatibility aliases - both point to the same engine now
marketing_engine = engine
app_engine = engine
MarketingSessionLocal = SessionLocal
AppSessionLocal = SessionLocal

# Base for SQLAlchemy models
Base = declarative_base()

# ============================================================================
# Database Dependencies for FastAPI
# ============================================================================

def get_db():
    """
    Get a database session from the unified database (clarion_postgres).

    After Phase 6 consolidation, all tables live in one database.
    This is the primary dependency for all routes.

    Example:
        @router.get("/data")
        async def get_data(db: Session = Depends(get_db)):
            return db.query(SomeModel).all()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Backward compatibility aliases - all point to the same unified database
get_marketing_db = get_db
get_app_db = get_db


# ============================================================================
# Row Level Security (RLS) Context Management
# ============================================================================
# PostgreSQL RLS uses session variables to determine which organization's
# data to show. These functions set those variables before queries run.
# ============================================================================

def set_rls_context(
    db: Session,
    organization_id: Optional[UUID] = None,
    is_superadmin: bool = False
) -> None:
    """
    Set PostgreSQL session variables for Row Level Security.

    This function sets the 'app.current_org_id' and 'app.is_platform_superadmin'
    session variables that our RLS policies check.

    Args:
        db: SQLAlchemy session
        organization_id: UUID of the current organization (None for system/admin operations)
        is_superadmin: Whether the user is a platform superadmin (can see all data)

    Example:
        # In a route
        set_rls_context(db, org.organization_id, org.is_platform_superadmin)
        results = db.query(SomeModel).all()  # Automatically filtered by RLS
    """
    if organization_id:
        db.execute(text(f"SET LOCAL app.current_org_id = '{str(organization_id)}'"))
    else:
        db.execute(text("SET LOCAL app.current_org_id = ''"))

    db.execute(text(f"SET LOCAL app.is_platform_superadmin = '{str(is_superadmin).lower()}'"))


def clear_rls_context(db: Session) -> None:
    """
    Clear RLS session variables.

    Call this when you need to reset the RLS context, such as
    when switching organizations or ending a request.
    """
    db.execute(text("SET LOCAL app.current_org_id = ''"))
    db.execute(text("SET LOCAL app.is_platform_superadmin = 'false'"))


@contextmanager
def rls_context(
    db: Session,
    organization_id: Optional[UUID] = None,
    is_superadmin: bool = False
) -> Generator[Session, None, None]:
    """
    Context manager for RLS-protected database operations.

    Sets RLS variables, yields the session, then clears variables.

    Example:
        with rls_context(db, org.organization_id, org.is_platform_superadmin) as session:
            results = session.query(SomeModel).all()
    """
    try:
        set_rls_context(db, organization_id, is_superadmin)
        yield db
    finally:
        clear_rls_context(db)


def get_app_db_with_rls(org_context: "OrganizationContext"):
    """
    FastAPI dependency that provides an app database session with RLS context set.

    This is a factory function that creates a dependency with the organization
    context baked in. Use it when you want RLS automatically applied.

    Usage:
        @router.get("/items")
        async def get_items(
            org: OrganizationContext = Depends(get_current_organization),
            db: Session = Depends(lambda: get_app_db_with_rls(org))  # Won't work directly
        ):
            ...

    Note: Due to how FastAPI dependencies work, this is better used with
    the set_rls_context function directly in the route, or use the
    combined dependency pattern below.
    """
    def _get_db_with_rls():
        db = SessionLocal()
        try:
            set_rls_context(db, org_context.organization_id, org_context.is_platform_superadmin)
            yield db
        finally:
            db.close()
    return _get_db_with_rls


# ============================================================================
# Combined Dependencies for RLS
# ============================================================================
# These provide a simpler API for routes that need both org context and RLS.
# ============================================================================

from fastapi import Depends

def get_app_db_rls():
    """
    Get app database session with RLS context set from the current organization.

    This dependency automatically:
    1. Authenticates the user
    2. Gets their organization context
    3. Sets RLS session variables
    4. Returns the database session

    Usage:
        from app.db.session import get_app_db_rls
        from app.core.security import OrganizationContext

        @router.get("/my-data")
        async def get_my_data(
            db: Session = Depends(get_app_db_rls)
        ):
            # RLS is already set! Queries automatically filter by org
            return db.query(MyModel).all()

    Note: This dependency includes user authentication internally.
    If you also need the user or org context object, use the separate
    dependencies instead.
    """
    # Import here to avoid circular imports
    from app.core.security import get_current_organization

    async def _inner(
        org: "OrganizationContext" = Depends(get_current_organization)
    ):
        db = SessionLocal()
        try:
            set_rls_context(db, org.organization_id, org.is_platform_superadmin)
            yield db
        finally:
            db.close()

    return _inner
