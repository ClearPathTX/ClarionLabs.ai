from sqlalchemy import create_engine, event
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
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
# Consolidated Database (clarion_postgres)
# All tables live in a single database after multi-tenant consolidation.
# ============================================================================
engine = create_engine(settings.DATABASE_URI, **POOL_SETTINGS)
event.listen(engine, "connect", set_pg_session_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base for SQLAlchemy models
Base = declarative_base()

# ============================================================================
# Database Dependency for FastAPI
# ============================================================================

def get_db():
    """
    Get database session (clarion_postgres — consolidated single database).

    Example:
        @router.get("/data")
        async def get_data(db: Session = Depends(get_db)):
            return db.query(SomeModel).all()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()  # Explicitly rollback any uncommitted transaction
        db.close()


def get_org_scoped_session(org_id: str):
    """
    Create a session for org-scoped worker tasks.

    Usage in Celery workers:
        db = get_org_scoped_session(org_id)
        try:
            leads = db.query(Lead).filter(Lead.organization_id == org_id).all()
        finally:
            db.close()
    """
    return SessionLocal()


def get_unscoped_session():
    """
    Create a session for cross-org operations (ML learning, analytics aggregation).

    Explicitly named to flag intentional bypass of tenant isolation.

    Usage in Celery workers:
        db = get_unscoped_session()
        try:
            all_data = db.query(Model).all()  # Cross-org intentionally
        finally:
            db.close()
    """
    return SessionLocal()
