-- Migration: Add notification system tables
-- Date: 2025-10-29
-- Description: Adds tables for email preferences, campaign alerts, and notifications

-- Create user_email_preferences table
CREATE TABLE IF NOT EXISTS user_email_preferences (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email VARCHAR(255) NOT NULL,
    is_primary BOOLEAN DEFAULT FALSE,
    is_verified BOOLEAN DEFAULT FALSE,
    verification_token VARCHAR(100),
    email_notifications_enabled BOOLEAN DEFAULT TRUE,
    campaign_alerts_enabled BOOLEAN DEFAULT TRUE,
    weekly_digest_enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes for user_email_preferences
CREATE INDEX IF NOT EXISTS ix_email_pref_user_primary ON user_email_preferences(user_id, is_primary);
CREATE INDEX IF NOT EXISTS ix_email_pref_user_id ON user_email_preferences(user_id);

-- Create campaign_alerts table
CREATE TABLE IF NOT EXISTS campaign_alerts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    campaign_id BIGINT,
    campaign_name VARCHAR,
    alert_type VARCHAR(50) NOT NULL,
    threshold_value DOUBLE PRECISION NOT NULL,
    comparison_operator VARCHAR(10) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    notification_method VARCHAR(20) DEFAULT 'both',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes for campaign_alerts
CREATE INDEX IF NOT EXISTS ix_alert_user_active ON campaign_alerts(user_id, is_active);
CREATE INDEX IF NOT EXISTS ix_alert_campaign_type ON campaign_alerts(campaign_id, alert_type);
CREATE INDEX IF NOT EXISTS ix_alert_user_id ON campaign_alerts(user_id);
CREATE INDEX IF NOT EXISTS ix_alert_campaign_id ON campaign_alerts(campaign_id);
CREATE INDEX IF NOT EXISTS ix_alert_type ON campaign_alerts(alert_type);
CREATE INDEX IF NOT EXISTS ix_alert_active ON campaign_alerts(is_active);

-- Create notifications table
CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    notification_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) DEFAULT 'info',
    is_read BOOLEAN DEFAULT FALSE,
    related_campaign_id BIGINT,
    related_alert_id INTEGER REFERENCES campaign_alerts(id) ON DELETE SET NULL,
    metadata JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP
);

-- Create indexes for notifications
CREATE INDEX IF NOT EXISTS ix_notification_user_read ON notifications(user_id, is_read, created_at);
CREATE INDEX IF NOT EXISTS ix_notification_type_created ON notifications(notification_type, created_at);
CREATE INDEX IF NOT EXISTS ix_notification_user_id ON notifications(user_id);
CREATE INDEX IF NOT EXISTS ix_notification_is_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS ix_notification_created_at ON notifications(created_at);
CREATE INDEX IF NOT EXISTS ix_notification_campaign_id ON notifications(related_campaign_id);

-- Update trigger for updated_at columns
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Add triggers for updated_at
CREATE TRIGGER update_user_email_preferences_updated_at
    BEFORE UPDATE ON user_email_preferences
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_campaign_alerts_updated_at
    BEFORE UPDATE ON campaign_alerts
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Add comments for documentation
COMMENT ON TABLE user_email_preferences IS 'Stores user email addresses for notifications with individual preference settings';
COMMENT ON TABLE campaign_alerts IS 'Campaign performance alert rules with thresholds and notification preferences';
COMMENT ON TABLE notifications IS 'In-app notification history for users';

COMMENT ON COLUMN user_email_preferences.verification_token IS 'Token for email verification, cleared after verification';
COMMENT ON COLUMN campaign_alerts.comparison_operator IS 'Comparison operator: >, <, >=, <=, =';
COMMENT ON COLUMN campaign_alerts.notification_method IS 'Notification delivery method: email, in_app, or both';
COMMENT ON COLUMN notifications.metadata IS 'JSON field storing additional notification data like metric values';

-- Success message
DO $$
BEGIN
    RAISE NOTICE 'Migration completed successfully! Notification system tables created.';
END $$;
