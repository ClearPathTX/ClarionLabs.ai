i# Anthropic Claude LLM - Quick Start Guide

Get your AI-powered marketing analyst up and running in 5 minutes!

## Step 1: Get Your API Key (2 minutes)

1. Go to: [https://console.anthropic.com/](https://console.anthropic.com/)
2. Sign up or log in
3. Click **"API Keys"** in the left sidebar
4. Click **"Create Key"**
5. Copy your key (starts with `sk-ant-`)

## Step 2: Add to Environment (1 minute)

Open your `.env` file and add:

```bash
ANTHROPIC_API_KEY=sk-ant-api03-paste-your-key-here
```

That's it! The other settings have defaults:
- Model: `claude-3-5-sonnet-20241022` (best balance)
- Max tokens: `4096`

## Step 3: Install Dependencies (1 minute)

```bash
# Install the Anthropic SDK
pip install anthropic

# OR if using poetry
poetry install
```

## Step 4: Start Your Services (30 seconds)

```bash
./scripts/start_services.sh
```

## Step 5: Test It! (30 seconds)

```bash
# Test that Claude is connected
curl -X GET "http://127.0.0.1:8000/llm/health" \
  -H "X-API-Key: clearpath-ml-dev-key-2024"
```

Expected output:
```json
{
  "status": "healthy",
  "claude_api_connected": true,
  "model": "claude-3-5-sonnet-20241022"
}
```

## Step 6: Ask Your First Question!

```bash
curl -X POST "http://127.0.0.1:8000/llm/insights" \
  -H "X-API-Key: clearpath-ml-dev-key-2024" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "How did my campaigns perform in the last 30 days?",
    "days": 30
  }'
```

## You're Done!

Your AI marketing analyst is ready. Try these questions:

- "Which campaigns have the best ROAS?"
- "What keywords should I optimize?"
- "Show me conversion trends"
- "Compare this week to last week"

## View All Endpoints

Open your browser: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

Look for the **"LLM Insights"** section with endpoints like:
- `POST /llm/insights` - Ask questions
- `POST /llm/insights/stream` - Real-time streaming
- `POST /llm/analyze/campaign` - Campaign analysis
- `POST /llm/analyze/keywords` - Keyword analysis

## Troubleshooting

**Problem:** "ANTHROPIC_API_KEY must be set"
- Check your `.env` file has the key
- Restart your services

**Problem:** "claude_api_connected": false
- Verify your API key is valid
- Check internet connection
- Check Anthropic console for issues

**Problem:** No responses or empty data
- Make sure your database has campaign data
- Try adjusting the `days` parameter
- Check database connection in `/health`

## Next Steps

1. **Integrate with frontend** - Add chat UI to your React app
2. **Customize prompts** - Edit [app/llm/prompts.py](../app/llm/prompts.py)
3. **Add caching** - Reduce API costs
4. **Read full docs** - Check [README.md](README.md) for details

---

Need help? Check the [full documentation](README.md) or contact the dev team.
