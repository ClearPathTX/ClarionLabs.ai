from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
from app.core.config import settings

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
# Marketing Data Database (clarion_postgres)
# Contains: google_ads_data, keyword_performance, call_level_data, crm_enhancement
# ============================================================================
marketing_engine = create_engine(settings.DATABASE_URI, **POOL_SETTINGS)
# Apply PostgreSQL session options to all connections
event.listen(marketing_engine, "connect", set_pg_session_options)
MarketingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=marketing_engine)

# ============================================================================
# Application Data Database (clearpath_app_db)
# Contains: users, conversations, messages, user_email_preferences,
#           campaign_alerts, notifications
# ============================================================================
app_engine = create_engine(settings.APP_DATABASE_URI, **POOL_SETTINGS)
# Apply PostgreSQL session options to all connections
event.listen(app_engine, "connect", set_pg_session_options)
AppSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)

# Base for SQLAlchemy models
Base = declarative_base()

# ============================================================================
# Database Dependencies for FastAPI
# ============================================================================

def get_marketing_db():
    """
    Get marketing database session (clarion_postgres).

    Use this for routes that access:
    - google_ads_data
    - keyword_performance
    - call_level_data
    - crm_enhancement
    - campaign_performance
    - conversion_actions

    Example:
        @router.get("/data")
        async def get_data(db: Session = Depends(get_marketing_db)):
            return db.query(GoogleAdsData).all()
    """
    db = MarketingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_app_db():
    """
    Get application database session (clearpath_app_db).

    Use this for routes that access:
    - users
    - conversations
    - messages
    - user_email_preferences
    - campaign_alerts
    - notifications

    Example:
        @router.post("/login")
        async def login(db: Session = Depends(get_app_db)):
            return db.query(User).filter_by(email=email).first()
    """
    db = AppSessionLocal()
    try:
        yield db
    finally:
        db.close()


# Backward compatibility - defaults to marketing DB
def get_db():
    """
    [DEPRECATED] Use get_marketing_db() or get_app_db() instead.

    This function is kept for backward compatibility and defaults to marketing database.
    New code should explicitly use get_marketing_db() or get_app_db().
    """
    return get_marketing_db()


# ============================================================================
# RLS-Aware Database Sessions (Multi-Tenant)
# ============================================================================

def set_rls_context(db, organization_id: str = None, is_superuser: bool = False):
    """
    Set PostgreSQL session variables for Row Level Security.

    This must be called at the start of each request to set the org context
    for RLS policies to work correctly.

    Args:
        db: SQLAlchemy session
        organization_id: UUID string of the current user's organization
        is_superuser: If True, bypasses RLS (sees all data)
    """
    if organization_id:
        db.execute(text(f"SET app.current_org_id = '{organization_id}'"))
    else:
        db.execute(text("SET app.current_org_id = ''"))

    db.execute(text(f"SET app.is_superuser = '{str(is_superuser).lower()}'"))


def get_marketing_db_with_rls(organization_id: str = None, is_superuser: bool = False):
    """
    Get marketing database session with RLS context set.

    Usage:
        @router.get("/leads")
        async def get_leads(
            current_user: User = Depends(get_current_user),
            db: Session = Depends(lambda: get_marketing_db_with_rls(
                current_user.organization_id,
                current_user.is_superuser
            ))
        ):
            return db.query(PowerDialerLead).all()  # RLS filters automatically
    """
    db = MarketingSessionLocal()
    try:
        set_rls_context(db, organization_id, is_superuser)
        yield db
    finally:
        db.close()


def get_app_db_with_rls(organization_id: str = None, is_superuser: bool = False):
    """
    Get application database session with RLS context set.
    """
    db = AppSessionLocal()
    try:
        set_rls_context(db, organization_id, is_superuser)
        yield db
    finally:
        db.close()


# ============================================================================
# FastAPI Dependencies for RLS-Aware Sessions
# ============================================================================

class RLSMarketingDB:
    """
    FastAPI dependency that provides an RLS-aware marketing database session.

    Usage in routes:
        from app.db.session import RLSMarketingDB
        from app.core.security import get_current_user

        @router.get("/leads")
        async def get_leads(
            current_user: User = Depends(get_current_user),
            rls_db: RLSMarketingDB = Depends()
        ):
            db = rls_db.get_session(current_user)
            try:
                return db.query(PowerDialerLead).all()
            finally:
                db.close()
    """

    def get_session(self, user):
        """
        Get a database session with RLS context set for the given user.

        Args:
            user: Authenticated user object with organization_id and is_superuser attributes
        """
        db = MarketingSessionLocal()
        org_id = str(user.organization_id) if user.organization_id else None
        is_superuser = getattr(user, 'is_superuser', False)
        set_rls_context(db, org_id, is_superuser)
        return db


class RLSAppDB:
    """
    FastAPI dependency that provides an RLS-aware application database session.
    """

    def get_session(self, user):
        """
        Get a database session with RLS context set for the given user.
        """
        db = AppSessionLocal()
        org_id = str(user.organization_id) if user.organization_id else None
        is_superuser = getattr(user, 'is_superuser', False)
        set_rls_context(db, org_id, is_superuser)
        return db


def get_rls_marketing_db(current_user):
    """
    Convenience function to get RLS-aware marketing DB session.

    Usage:
        @router.get("/leads")
        async def get_leads(current_user: User = Depends(get_current_user)):
            db = get_rls_marketing_db(current_user)
            try:
                return db.query(PowerDialerLead).all()
            finally:
                db.close()
    """
    db = MarketingSessionLocal()
    org_id = str(current_user.organization_id) if current_user.organization_id else None
    is_superuser = getattr(current_user, 'is_superuser', False)
    set_rls_context(db, org_id, is_superuser)
    return db


def get_rls_app_db(current_user):
    """
    Convenience function to get RLS-aware app DB session.
    """
    db = AppSessionLocal()
    org_id = str(current_user.organization_id) if current_user.organization_id else None
    is_superuser = getattr(current_user, 'is_superuser', False)
    set_rls_context(db, org_id, is_superuser)
    return db
