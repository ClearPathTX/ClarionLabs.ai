-- =============================================================================
-- LOCAL DEVELOPMENT DATABASE INITIALIZATION
-- =============================================================================
-- This script runs automatically when the PostgreSQL container starts.
-- It creates both databases needed for the ClearPath application.
--
-- Databases created:
--   1. clarion_postgres_local - Marketing data (Google Ads, Meta, CRM, etc.)
--   2. clearpath_app_local - Application data (users, conversations, etc.)
--
-- After this script runs, you need to run Alembic migrations:
--   alembic upgrade head
-- =============================================================================

-- Create the application database (marketing database is created by Docker env var)
CREATE DATABASE clearpath_app_local;

-- Grant permissions
GRANT ALL PRIVILEGES ON DATABASE clarion_postgres_local TO postgres;
GRANT ALL PRIVILEGES ON DATABASE clearpath_app_local TO postgres;

-- Connect to marketing database and create extensions
\c clarion_postgres_local;

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";      -- For UUID generation
CREATE EXTENSION IF NOT EXISTS "pg_trgm";        -- For fuzzy text search
CREATE EXTENSION IF NOT EXISTS "btree_gin";      -- For GIN indexes

-- Connect to app database and create extensions
\c clearpath_app_local;

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

-- =============================================================================
-- NOTE: Table creation is handled by Alembic migrations
-- After starting the container, run:
--   alembic upgrade head
-- =============================================================================

-- Print success message
DO $$
BEGIN
    RAISE NOTICE '✅ Local development databases initialized successfully!';
    RAISE NOTICE '   - clarion_postgres_local (marketing data)';
    RAISE NOTICE '   - clearpath_app_local (application data)';
    RAISE NOTICE '';
    RAISE NOTICE 'Next steps:';
    RAISE NOTICE '   1. Run: alembic upgrade head';
    RAISE NOTICE '   2. Run: python scripts/setup/seed_local_db.py (optional)';
END $$;
