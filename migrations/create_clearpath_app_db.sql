-- ============================================================================
-- Migration: Create clearpath_app_db Database Schema
-- Date: 2025-11-03
-- Description: Complete schema for application data (users, conversations,
--              notifications) - separate from marketing data in clarion_postgres
-- ============================================================================

-- ============================================================================
-- 1. USERS TABLE
-- Purpose: User accounts for authentication and app access
-- Roles: 'clearpath_employee' (internal) or 'client' (external customer)
-- ============================================================================
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(255),
    role VARCHAR(50) DEFAULT 'client' NOT NULL CHECK (role IN ('clearpath_employee', 'client')),
    is_active BOOLEAN DEFAULT TRUE,
    is_superuser BOOLEAN DEFAULT FALSE,
    -- Access control for clients (null = all access for clearpath_employee)
    allowed_campaign_ids JSONB DEFAULT '[]'::jsonb,
    allowed_customer_ids JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP
);

-- Indexes for users table
CREATE INDEX IF NOT EXISTS ix_users_id ON users(id);
CREATE INDEX IF NOT EXISTS ix_users_email ON users(email);
CREATE INDEX IF NOT EXISTS ix_users_is_active ON users(is_active);
CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);
CREATE INDEX IF NOT EXISTS ix_users_created_at ON users(created_at);
CREATE INDEX IF NOT EXISTS ix_user_email_active ON users(email, is_active);
CREATE INDEX IF NOT EXISTS ix_user_role_active ON users(role, is_active);

COMMENT ON TABLE users IS 'User accounts for authentication and conversation ownership';
COMMENT ON COLUMN users.email IS 'Unique email address for login';
COMMENT ON COLUMN users.hashed_password IS 'Bcrypt hashed password';
COMMENT ON COLUMN users.role IS 'User role: clearpath_employee (internal staff) or client (external customer)';
COMMENT ON COLUMN users.is_superuser IS 'Admin user with full access (typically clearpath_employee)';
COMMENT ON COLUMN users.allowed_campaign_ids IS 'Campaign IDs client can access (null/empty for clearpath_employee = all access)';
COMMENT ON COLUMN users.allowed_customer_ids IS 'Customer/facility IDs client can access (null/empty for clearpath_employee = all access)';


-- ============================================================================
-- 2. CONVERSATIONS TABLE
-- Purpose: Chat conversation sessions with AI assistant
-- ============================================================================
CREATE TABLE IF NOT EXISTS conversations (
    id SERIAL PRIMARY KEY,
    title VARCHAR(500) NOT NULL,
    user_id INTEGER NOT NULL,
    is_pinned BOOLEAN DEFAULT FALSE,
    is_archived BOOLEAN DEFAULT FALSE,
    tags JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_conversations_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
);

-- Indexes for conversations
CREATE INDEX IF NOT EXISTS ix_conversations_id ON conversations(id);
CREATE INDEX IF NOT EXISTS ix_conversations_user_id ON conversations(user_id);
CREATE INDEX IF NOT EXISTS ix_conversations_is_pinned ON conversations(is_pinned);
CREATE INDEX IF NOT EXISTS ix_conversations_is_archived ON conversations(is_archived);
CREATE INDEX IF NOT EXISTS ix_conversations_created_at ON conversations(created_at);
CREATE INDEX IF NOT EXISTS ix_conversation_user_created ON conversations(user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_conversation_pinned_created ON conversations(is_pinned, created_at);

COMMENT ON TABLE conversations IS 'Chat conversation sessions with the AI Marketing Analyst';
COMMENT ON COLUMN conversations.title IS 'Conversation title (auto-generated or user-defined)';
COMMENT ON COLUMN conversations.user_id IS 'Foreign key to users table';
COMMENT ON COLUMN conversations.is_pinned IS 'Whether conversation is pinned to top of list';
COMMENT ON COLUMN conversations.is_archived IS 'Whether conversation is archived';
COMMENT ON COLUMN conversations.tags IS 'Array of tags for categorization';


-- ============================================================================
-- 3. MESSAGES TABLE
-- Purpose: Individual messages within conversations
-- ============================================================================
CREATE TABLE IF NOT EXISTS messages (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    data_summary JSONB,
    error BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_messages_conversation
        FOREIGN KEY (conversation_id)
        REFERENCES conversations(id)
        ON DELETE CASCADE
);

-- Indexes for messages
CREATE INDEX IF NOT EXISTS ix_messages_id ON messages(id);
CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS ix_messages_created_at ON messages(created_at);
CREATE INDEX IF NOT EXISTS ix_message_conversation_created ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS ix_message_role ON messages(role, created_at);

COMMENT ON TABLE messages IS 'Individual messages within conversations';
COMMENT ON COLUMN messages.role IS 'Message sender: "user" or "assistant"';
COMMENT ON COLUMN messages.content IS 'Message text content';
COMMENT ON COLUMN messages.data_summary IS 'JSON data summary from AI responses';
COMMENT ON COLUMN messages.error IS 'Whether the message contains an error';


-- ============================================================================
-- 4. USER_EMAIL_PREFERENCES TABLE
-- Purpose: Email addresses and notification settings for users
-- Stores: User's email addresses (ben@example.com)
--         Email preferences (wants alerts? yes/no)
-- ============================================================================
CREATE TABLE IF NOT EXISTS user_email_preferences (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL,
    email VARCHAR(255) NOT NULL,
    is_primary BOOLEAN DEFAULT FALSE,
    is_verified BOOLEAN DEFAULT FALSE,
    verification_token VARCHAR(100),
    email_notifications_enabled BOOLEAN DEFAULT TRUE,
    campaign_alerts_enabled BOOLEAN DEFAULT TRUE,
    weekly_digest_enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_email_preferences_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
);

-- Indexes for user_email_preferences
CREATE INDEX IF NOT EXISTS ix_email_pref_user_id ON user_email_preferences(user_id);
CREATE INDEX IF NOT EXISTS ix_email_pref_user_primary ON user_email_preferences(user_id, is_primary);
CREATE INDEX IF NOT EXISTS ix_email_pref_email ON user_email_preferences(email);
CREATE INDEX IF NOT EXISTS ix_email_pref_verified ON user_email_preferences(is_verified);

COMMENT ON TABLE user_email_preferences IS 'User email addresses for notifications with individual preference settings';
COMMENT ON COLUMN user_email_preferences.email IS 'Email address for notifications (e.g., ben@example.com)';
COMMENT ON COLUMN user_email_preferences.is_primary IS 'Primary email address for the user';
COMMENT ON COLUMN user_email_preferences.is_verified IS 'Whether email has been verified';
COMMENT ON COLUMN user_email_preferences.verification_token IS 'Token for email verification, cleared after verification';
COMMENT ON COLUMN user_email_preferences.email_notifications_enabled IS 'Master toggle: Does user want to receive email notifications?';
COMMENT ON COLUMN user_email_preferences.campaign_alerts_enabled IS 'Toggle: Does user want campaign alert emails?';
COMMENT ON COLUMN user_email_preferences.weekly_digest_enabled IS 'Toggle: Does user want weekly digest emails?';


-- ============================================================================
-- 5. CAMPAIGN_ALERTS TABLE
-- Purpose: Campaign performance alert rules and thresholds
-- Stores: Alert rules you create ("notify me when cost > $500")
--         What metric to watch (cost, conversions, etc.)
-- ============================================================================
CREATE TABLE IF NOT EXISTS campaign_alerts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL,
    campaign_id BIGINT,
    campaign_name VARCHAR,
    alert_type VARCHAR(50) NOT NULL,
    threshold_value DOUBLE PRECISION NOT NULL,
    comparison_operator VARCHAR(10) NOT NULL CHECK (comparison_operator IN ('>', '<', '>=', '<=', '=')),
    is_active BOOLEAN DEFAULT TRUE,
    notification_method VARCHAR(20) DEFAULT 'both' CHECK (notification_method IN ('email', 'in_app', 'both')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_campaign_alerts_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
);

-- Indexes for campaign_alerts
CREATE INDEX IF NOT EXISTS ix_alert_user_id ON campaign_alerts(user_id);
CREATE INDEX IF NOT EXISTS ix_alert_campaign_id ON campaign_alerts(campaign_id);
CREATE INDEX IF NOT EXISTS ix_alert_type ON campaign_alerts(alert_type);
CREATE INDEX IF NOT EXISTS ix_alert_is_active ON campaign_alerts(is_active);
CREATE INDEX IF NOT EXISTS ix_alert_user_active ON campaign_alerts(user_id, is_active);
CREATE INDEX IF NOT EXISTS ix_alert_campaign_type ON campaign_alerts(campaign_id, alert_type);

COMMENT ON TABLE campaign_alerts IS 'Campaign performance alert rules with thresholds and notification preferences';
COMMENT ON COLUMN campaign_alerts.campaign_id IS 'Specific campaign to monitor (NULL = all campaigns)';
COMMENT ON COLUMN campaign_alerts.alert_type IS 'Type of alert: cost, conversions, ctr, roas, clicks, impressions, etc.';
COMMENT ON COLUMN campaign_alerts.threshold_value IS 'Threshold value to trigger alert (e.g., 500 for "cost > $500")';
COMMENT ON COLUMN campaign_alerts.comparison_operator IS 'Comparison operator: > (greater than), < (less than), >=, <=, =';
COMMENT ON COLUMN campaign_alerts.is_active IS 'Whether this alert rule is currently active';
COMMENT ON COLUMN campaign_alerts.notification_method IS 'How to notify: email, in_app (bell icon), or both';


-- ============================================================================
-- 6. NOTIFICATIONS TABLE
-- Purpose: In-app notifications for users (powers the bell icon)
-- Stores: History of notifications that were triggered
--         Which ones you've read vs unread (for bell icon badge)
-- ============================================================================
CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL,
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    notification_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) DEFAULT 'info' CHECK (severity IN ('info', 'warning', 'critical')),
    is_read BOOLEAN DEFAULT FALSE,
    related_campaign_id BIGINT,
    related_alert_id INTEGER,
    extra_data JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP,
    CONSTRAINT fk_notifications_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_notifications_alert
        FOREIGN KEY (related_alert_id)
        REFERENCES campaign_alerts(id)
        ON DELETE SET NULL
);

-- Indexes for notifications
CREATE INDEX IF NOT EXISTS ix_notification_user_id ON notifications(user_id);
CREATE INDEX IF NOT EXISTS ix_notification_is_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS ix_notification_created_at ON notifications(created_at);
CREATE INDEX IF NOT EXISTS ix_notification_type ON notifications(notification_type);
CREATE INDEX IF NOT EXISTS ix_notification_campaign_id ON notifications(related_campaign_id);
CREATE INDEX IF NOT EXISTS ix_notification_user_read ON notifications(user_id, is_read, created_at);
CREATE INDEX IF NOT EXISTS ix_notification_type_created ON notifications(notification_type, created_at);
CREATE INDEX IF NOT EXISTS ix_notification_user_unread ON notifications(user_id) WHERE is_read = FALSE;

COMMENT ON TABLE notifications IS 'In-app notification history for users - powers the bell icon';
COMMENT ON COLUMN notifications.notification_type IS 'Type: campaign_alert (from alerts), system (platform updates), info (general)';
COMMENT ON COLUMN notifications.severity IS 'Severity level: info (blue), warning (yellow), critical (red)';
COMMENT ON COLUMN notifications.is_read IS 'Whether user has read this notification (unread = show in bell icon)';
COMMENT ON COLUMN notifications.related_campaign_id IS 'Campaign ID this notification is about';
COMMENT ON COLUMN notifications.related_alert_id IS 'Alert rule that triggered this notification';
COMMENT ON COLUMN notifications.extra_data IS 'JSON field with notification details (metric values, comparisons, etc.)';
COMMENT ON COLUMN notifications.read_at IS 'Timestamp when notification was marked as read';


-- ============================================================================
-- TRIGGERS FOR AUTOMATIC TIMESTAMP UPDATES
-- ============================================================================

-- Function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Trigger for users table
DROP TRIGGER IF EXISTS update_users_updated_at ON users;
CREATE TRIGGER update_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger for conversations table
DROP TRIGGER IF EXISTS update_conversations_updated_at ON conversations;
CREATE TRIGGER update_conversations_updated_at
    BEFORE UPDATE ON conversations
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger for user_email_preferences table
DROP TRIGGER IF EXISTS update_user_email_preferences_updated_at ON user_email_preferences;
CREATE TRIGGER update_user_email_preferences_updated_at
    BEFORE UPDATE ON user_email_preferences
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger for campaign_alerts table
DROP TRIGGER IF EXISTS update_campaign_alerts_updated_at ON campaign_alerts;
CREATE TRIGGER update_campaign_alerts_updated_at
    BEFORE UPDATE ON campaign_alerts
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();


-- ============================================================================
-- DEFAULT DATA - SAMPLE USERS AND ALERTS
-- ============================================================================

-- Insert default ClearPath employee (admin)
INSERT INTO users (email, hashed_password, full_name, role, is_active, is_superuser, allowed_campaign_ids, allowed_customer_ids)
VALUES (
    'admin@clearpath.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5ND2U0sJbN1v6',  -- Password: 'changeme123'
    'ClearPath Admin',
    'clearpath_employee',
    TRUE,
    TRUE,
    NULL,  -- NULL = access to all campaigns
    NULL   -- NULL = access to all customers
)
ON CONFLICT (email) DO NOTHING;

-- Insert sample client user
INSERT INTO users (email, hashed_password, full_name, role, is_active, is_superuser, allowed_campaign_ids, allowed_customer_ids)
VALUES (
    'client@example.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5ND2U0sJbN1v6',  -- Password: 'changeme123'
    'Sample Client',
    'client',
    TRUE,
    FALSE,
    '[12345, 67890]'::jsonb,  -- Can only access specific campaigns
    '[1, 2]'::jsonb           -- Can only access specific customers
)
ON CONFLICT (email) DO NOTHING;


-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================

-- Count tables created
DO $$
DECLARE
    table_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO table_count
    FROM information_schema.tables
    WHERE table_schema = 'public'
    AND table_name IN ('users', 'conversations', 'messages', 'user_email_preferences', 'campaign_alerts', 'notifications');

    RAISE NOTICE 'Created % tables in clearpath_app_db', table_count;
END $$;

-- Display table information
SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;

-- Success message
DO $$
BEGIN
    RAISE NOTICE '============================================================================';
    RAISE NOTICE 'Migration completed successfully!';
    RAISE NOTICE 'Database: clearpath_app_db';
    RAISE NOTICE '';
    RAISE NOTICE 'Tables created:';
    RAISE NOTICE '  1. users - User authentication and accounts (with role: clearpath_employee/client)';
    RAISE NOTICE '  2. conversations - Chat conversation sessions';
    RAISE NOTICE '  3. messages - Individual chat messages';
    RAISE NOTICE '  4. user_email_preferences - Email settings and preferences';
    RAISE NOTICE '  5. campaign_alerts - Alert rules ("notify when cost > $500")';
    RAISE NOTICE '  6. notifications - In-app notification history (powers bell icon)';
    RAISE NOTICE '';
    RAISE NOTICE 'Default users created:';
    RAISE NOTICE '  - admin@clearpath.com (clearpath_employee, superuser)';
    RAISE NOTICE '  - client@example.com (client, limited access)';
    RAISE NOTICE '  Default password for both: changeme123';
    RAISE NOTICE '';
    RAISE NOTICE 'Next steps:';
    RAISE NOTICE '  1. Change default passwords';
    RAISE NOTICE '  2. Update .env file with APP_DB_* connection details';
    RAISE NOTICE '  3. Run application configuration updates';
    RAISE NOTICE '  4. Test database connections';
    RAISE NOTICE '============================================================================';
END $$;
