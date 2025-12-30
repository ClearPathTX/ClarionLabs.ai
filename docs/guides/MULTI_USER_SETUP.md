# Multi-User Authentication Setup Guide

This guide explains how to deploy and use the multi-user authentication system for ClearPath ML Analytics.

## Overview

The system now supports multiple users with:
- ✅ JWT token-based authentication
- ✅ User registration and login
- ✅ Isolated conversation histories per user
- ✅ Automatic conversation saving to AWS database
- ✅ Secure password hashing with bcrypt
- ✅ 7-day token expiration

---

## 1. Installation & Dependencies

### Install New Dependencies

The multi-user system requires two new packages:

```bash
# Using pip
pip install "python-jose[cryptography]>=3.3.0" "passlib[bcrypt]>=1.7.4"

# OR using poetry (if you're using poetry)
poetry install
```

**New Dependencies Added:**
- `python-jose[cryptography]` - JWT token encoding/decoding
- `passlib[bcrypt]` - Secure password hashing

---

## 2. Environment Configuration

### Required Environment Variables

Add the following to your `.env` file:

```bash
# JWT Secret Key (REQUIRED - Generate a secure key!)
SECRET_KEY=your-super-secret-key-here-change-this-in-production

# Optional: Token expiration (default: 7 days)
ACCESS_TOKEN_EXPIRE_MINUTES=10080

# Existing variables (make sure these are set)
ANTHROPIC_API_KEY=your-anthropic-key
POSTGRES_SERVER=your-aws-rds-endpoint
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your-password
POSTGRES_DB=clarion_postgres
```

### Generate a Secure SECRET_KEY

**IMPORTANT:** Never use the default secret key in production!

```bash
# Generate a secure random key
openssl rand -hex 32

# OR in Python
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the output and set it as `SECRET_KEY` in your `.env` file.

---

## 3. Database Migration

### Run the Migration

The migration will:
1. Create the `users` table
2. Update `conversations.user_id` to be a foreign key
3. Create a default admin user (email: `admin@clearpath.com`, password: `admin123`)

```bash
# Run the migration
alembic upgrade head

# OR if alembic is not in PATH
python -m alembic upgrade head
```

### Expected Output

```
INFO  [alembic.runtime.migration] Running upgrade  -> 001_add_user_auth
✅ Migration completed: User authentication tables added
```

### Post-Migration: Change Default Admin Password

The migration creates a default admin account for existing data. **Change this password immediately:**

```bash
# Using the API (after starting the server)
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@clearpath.com", "password": "admin123"}'

# Then change the password using the token
curl -X POST http://localhost:8000/auth/change-password \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -H "Content-Type: application/json" \
  -d '{"current_password": "admin123", "new_password": "YourNewSecurePassword123!"}'
```

---

## 4. API Usage

### Authentication Flow

#### 1. Register a New User

```bash
POST /auth/register
Content-Type: application/json

{
  "email": "user@example.com",
  "password": "SecurePassword123!",
  "full_name": "John Doe"
}
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 604800,
  "user": {
    "id": 1,
    "email": "user@example.com",
    "full_name": "John Doe",
    "is_active": true
  }
}
```

#### 2. Login (Existing User)

```bash
POST /auth/login
Content-Type: application/json

{
  "email": "user@example.com",
  "password": "SecurePassword123!"
}
```

**Response:** Same as registration

#### 3. Use the Token

Include the token in the `Authorization` header for all protected endpoints:

```bash
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

---

## 5. Using the Chat Endpoints

### New User-Authenticated Chat Endpoint

The new `/llm/chat` endpoint automatically:
- Validates user authentication
- Creates/loads conversations
- Saves all messages to the database
- Isolates data per user

#### Start a New Conversation

```bash
POST /llm/chat
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "message": "What were my top campaigns last month?",
  "conversation_id": null
}
```

**Response:**
```json
{
  "conversation_id": 123,
  "conversation_title": "What were my top campaigns last month?",
  "user_message_id": 456,
  "assistant_message_id": 457,
  "response": "Based on your campaign data...",
  "data_summary": {
    "campaigns_analyzed": 15,
    "date_range": "..."
  },
  "created_at": "2025-01-29T10:30:00"
}
```

#### Continue an Existing Conversation

```bash
POST /llm/chat
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "message": "What about conversion rates?",
  "conversation_id": 123
}
```

The system automatically loads conversation history and maintains context!

#### Streaming Response (Real-time)

For a better UX with long responses:

```bash
POST /llm/chat/stream
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "message": "Give me a detailed analysis",
  "conversation_id": 123
}
```

Response streams text in real-time and saves to database when complete.

---

## 6. Conversation Management

### Get All User Conversations

```bash
GET /conversations
Authorization: Bearer YOUR_TOKEN_HERE
```

**Query Parameters:**
- `include_archived` (bool): Include archived conversations
- `search` (string): Search in conversation titles
- `limit` (int): Max results (default: 50)
- `offset` (int): Pagination offset

### Get a Specific Conversation

```bash
GET /conversations/123
Authorization: Bearer YOUR_TOKEN_HERE
```

Returns conversation with all messages.

### Update Conversation Metadata

```bash
PATCH /conversations/123
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "title": "Updated Title",
  "is_pinned": true,
  "tags": ["important", "campaigns"]
}
```

### Delete a Conversation

```bash
DELETE /conversations/123
Authorization: Bearer YOUR_TOKEN_HERE
```

Permanently deletes the conversation and all messages.

---

## 7. User Management Endpoints

### Get Current User Profile

```bash
GET /auth/me
Authorization: Bearer YOUR_TOKEN_HERE
```

### Update Profile

```bash
PATCH /auth/me
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "full_name": "Jane Doe"
}
```

### Change Password

```bash
POST /auth/change-password
Authorization: Bearer YOUR_TOKEN_HERE
Content-Type: application/json

{
  "current_password": "OldPassword123!",
  "new_password": "NewPassword123!"
}
```

### Delete Account

```bash
DELETE /auth/me
Authorization: Bearer YOUR_TOKEN_HERE
```

⚠️ **Warning:** This permanently deletes the user and ALL their conversations!

---

## 8. Security Considerations

### For Production Deployment

1. **Generate Secure SECRET_KEY**
   ```bash
   openssl rand -hex 32
   ```
   Never commit this to version control!

2. **Use HTTPS**
   - JWT tokens should only be transmitted over HTTPS
   - Configure SSL/TLS certificates

3. **Password Requirements**
   - Minimum 8 characters (enforced)
   - Recommend: uppercase, lowercase, numbers, special characters

4. **Token Storage (Frontend)**
   - Store tokens in `httpOnly` cookies (best security)
   - OR `localStorage` (easier but less secure)
   - Never store in `sessionStorage` for persistent login

5. **Database Security**
   - Passwords are hashed with bcrypt (strength: 12 rounds)
   - Never log passwords or tokens
   - Use AWS RDS security groups

6. **Rate Limiting**
   - Consider adding rate limiting to auth endpoints
   - Prevent brute-force attacks

---

## 9. Backward Compatibility

### Legacy API Key Endpoints

The old API key authentication still works for system-to-system calls:

```bash
# Old style (still supported)
GET /llm/insights
X-API-Key: your-api-key

# OR
GET /llm/insights
Authorization: your-api-key
```

**Protected Endpoints (require JWT):**
- `/conversations/*` - All conversation endpoints
- `/llm/chat` - New user chat endpoint
- `/llm/chat/stream` - Streaming chat
- `/auth/me` - User profile
- `/auth/change-password` - Password changes

**Public Endpoints:**
- `/auth/register` - User registration
- `/auth/login` - User login
- `/health` - Health check
- `/` - API info

**Legacy API Key Endpoints:**
- `/llm/insights` - Legacy insights (not conversation-aware)
- `/llm/insights/stream` - Legacy streaming
- `/ml/*` - ML endpoints
- `/data/*` - Data endpoints

---

## 10. Testing the Implementation

### Quick Test Script

```python
import requests

BASE_URL = "http://localhost:8000"

# 1. Register a user
response = requests.post(f"{BASE_URL}/auth/register", json={
    "email": "test@example.com",
    "password": "TestPassword123!",
    "full_name": "Test User"
})
token = response.json()["access_token"]
print(f"✅ Registered user. Token: {token[:20]}...")

# 2. Start a chat
response = requests.post(
    f"{BASE_URL}/llm/chat",
    headers={"Authorization": f"Bearer {token}"},
    json={"message": "What's my campaign performance?"}
)
conversation_id = response.json()["conversation_id"]
print(f"✅ Chat created. Conversation ID: {conversation_id}")

# 3. Continue the conversation
response = requests.post(
    f"{BASE_URL}/llm/chat",
    headers={"Authorization": f"Bearer {token}"},
    json={
        "message": "Show me conversion rates",
        "conversation_id": conversation_id
    }
)
print(f"✅ Conversation continued: {response.json()['response'][:100]}...")

# 4. Get all conversations
response = requests.get(
    f"{BASE_URL}/conversations",
    headers={"Authorization": f"Bearer {token}"}
)
print(f"✅ Found {len(response.json())} conversations")
```

---

## 11. Troubleshooting

### Common Issues

#### "Could not validate credentials"
- Token expired (7 days by default)
- Invalid token format
- SECRET_KEY changed after token was issued
- **Solution:** Login again to get a new token

#### "Conversation not found or access denied"
- Trying to access another user's conversation
- Conversation ID doesn't exist
- **Solution:** Verify conversation_id and user ownership

#### "Email already registered"
- User already exists
- **Solution:** Use `/auth/login` instead

#### Migration Errors
- Make sure AWS database is accessible
- Check POSTGRES_* environment variables
- Run `alembic upgrade head` manually and check logs

---

## 12. Database Schema

### New Tables

#### `users`
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(255),
    is_active BOOLEAN DEFAULT true,
    is_superuser BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now(),
    last_login TIMESTAMP
);
```

### Updated Tables

#### `conversations`
```sql
ALTER TABLE conversations
    ALTER COLUMN user_id TYPE INTEGER,
    ADD CONSTRAINT fk_conversations_user_id
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE;
```

---

## 13. Frontend Integration Example

### React/TypeScript Example

```typescript
// auth.service.ts
class AuthService {
  private baseUrl = 'http://localhost:8000';
  private tokenKey = 'auth_token';

  async register(email: string, password: string, fullName: string) {
    const response = await fetch(`${this.baseUrl}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, full_name: fullName })
    });
    const data = await response.json();
    localStorage.setItem(this.tokenKey, data.access_token);
    return data;
  }

  async login(email: string, password: string) {
    const response = await fetch(`${this.baseUrl}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    });
    const data = await response.json();
    localStorage.setItem(this.tokenKey, data.access_token);
    return data;
  }

  async chat(message: string, conversationId?: number) {
    const token = localStorage.getItem(this.tokenKey);
    const response = await fetch(`${this.baseUrl}/llm/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({ message, conversation_id: conversationId })
    });
    return await response.json();
  }

  logout() {
    localStorage.removeItem(this.tokenKey);
  }
}
```

---

## Summary

Your ClearPath ML Analytics platform is now multi-user ready! 🎉

**What Changed:**
- ✅ Added User authentication with JWT tokens
- ✅ User registration, login, logout endpoints
- ✅ Isolated conversation histories per user
- ✅ New `/llm/chat` endpoint with automatic DB saving
- ✅ All conversations are user-scoped
- ✅ Backward compatible with legacy API key auth

**Next Steps:**
1. Install dependencies: `pip install "python-jose[cryptography]" "passlib[bcrypt]"`
2. Generate SECRET_KEY and add to `.env`
3. Run migration: `alembic upgrade head`
4. Start server: `uvicorn app.main:app --reload`
5. Test with the examples above!

Need help? Check the API docs at `http://localhost:8000/docs`
