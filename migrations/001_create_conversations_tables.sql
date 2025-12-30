-- Migration: Create conversations and messages tables
-- Date: 2025-10-29
-- Description: Add support for storing conversation history

-- Create conversations table
CREATE TABLE IF NOT EXISTS conversations (
    id SERIAL PRIMARY KEY,
    title VARCHAR(500) NOT NULL,
    user_id VARCHAR(100),
    is_pinned BOOLEAN DEFAULT FALSE,
    is_archived BOOLEAN DEFAULT FALSE,
    tags JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create messages table
CREATE TABLE IF NOT EXISTS messages (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    data_summary JSONB,
    error BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_conversation
        FOREIGN KEY (conversation_id)
        REFERENCES conversations(id)
        ON DELETE CASCADE
);

-- Create indexes for conversations
CREATE INDEX IF NOT EXISTS ix_conversations_id ON conversations(id);
CREATE INDEX IF NOT EXISTS ix_conversations_user_id ON conversations(user_id);
CREATE INDEX IF NOT EXISTS ix_conversations_is_pinned ON conversations(is_pinned);
CREATE INDEX IF NOT EXISTS ix_conversations_is_archived ON conversations(is_archived);
CREATE INDEX IF NOT EXISTS ix_conversations_created_at ON conversations(created_at);
CREATE INDEX IF NOT EXISTS ix_conversation_user_created ON conversations(user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_conversation_pinned_created ON conversations(is_pinned, created_at);

-- Create indexes for messages
CREATE INDEX IF NOT EXISTS ix_messages_id ON messages(id);
CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS ix_messages_created_at ON messages(created_at);
CREATE INDEX IF NOT EXISTS ix_message_conversation_created ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS ix_message_role ON messages(role, created_at);

-- Create function to automatically update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Create trigger for conversations updated_at
DROP TRIGGER IF EXISTS update_conversations_updated_at ON conversations;
CREATE TRIGGER update_conversations_updated_at
    BEFORE UPDATE ON conversations
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Comments for documentation
COMMENT ON TABLE conversations IS 'Stores chat conversation sessions with the AI Marketing Analyst';
COMMENT ON TABLE messages IS 'Stores individual messages within conversations';
COMMENT ON COLUMN conversations.title IS 'Conversation title (auto-generated or user-defined)';
COMMENT ON COLUMN conversations.user_id IS 'User identifier (for future multi-user support)';
COMMENT ON COLUMN conversations.is_pinned IS 'Whether conversation is pinned to top of list';
COMMENT ON COLUMN conversations.is_archived IS 'Whether conversation is archived';
COMMENT ON COLUMN conversations.tags IS 'Array of tags for categorization';
COMMENT ON COLUMN messages.role IS 'Message sender: "user" or "assistant"';
COMMENT ON COLUMN messages.data_summary IS 'JSON data summary from AI responses';
COMMENT ON COLUMN messages.error IS 'Whether the message contains an error';
