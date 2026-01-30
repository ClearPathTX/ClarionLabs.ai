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

-- Grant permissions to postgres superuser
GRANT ALL PRIVILEGES ON DATABASE clarion_postgres_local TO postgres;
GRANT ALL PRIVILEGES ON DATABASE clearpath_app_local TO postgres;

-- =============================================================================
-- Create app_user for RLS (Row Level Security)
-- This user does NOT have BYPASSRLS privilege, so RLS policies apply
-- =============================================================================
CREATE ROLE app_user WITH LOGIN PASSWORD 'app_password_local' NOINHERIT;

-- Grant connect permissions
GRANT CONNECT ON DATABASE clarion_postgres_local TO app_user;
GRANT CONNECT ON DATABASE clearpath_app_local TO app_user;

-- Connect to marketing database and create extensions
\c clarion_postgres_local;

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";      -- For UUID generation
CREATE EXTENSION IF NOT EXISTS "pg_trgm";        -- For fuzzy text search
CREATE EXTENSION IF NOT EXISTS "btree_gin";      -- For GIN indexes

-- Grant schema and table permissions to app_user for RLS
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user;

-- Connect to app database and create extensions
\c clearpath_app_local;

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

-- Grant schema and table permissions to app_user for RLS
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user;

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
    RAISE NOTICE '   - app_user role created (for RLS enforcement)';
    RAISE NOTICE '';
    RAISE NOTICE 'Next steps:';
    RAISE NOTICE '   1. Run: alembic upgrade head';
    RAISE NOTICE '   2. Run: python scripts/setup/seed_local_db.py (optional)';
END $$;
