# Anthropic Claude LLM Integration

This folder contains documentation and resources for the Anthropic Claude LLM integration in the ClearPath ML Analytics platform.

## Overview

The LLM integration provides AI-powered marketing insights using Anthropic's Claude API. It enables natural language queries about campaign performance, keyword analysis, and actionable recommendations.

## Architecture

```
Frontend (React) → FastAPI Backend → Claude API
                          ↓
                   AWS PostgreSQL Database
```

### Key Components

1. **LLM Service** ([app/llm/llm_service.py](../app/llm/llm_service.py))
   - Core Claude API integration
   - Handles API calls, streaming, and connection validation

2. **Insights Generator** ([app/llm/insights_generator.py](../app/llm/insights_generator.py))
   - Combines Claude with marketing data
   - Generates campaign and keyword insights
   - Aggregates metrics for analysis

3. **Prompt Templates** ([app/llm/prompts.py](../app/llm/prompts.py))
   - Pre-built prompts for marketing analysis
   - System prompt for marketing analyst persona
   - Context builders for data formatting

4. **API Routes** ([app/routes/llm_api.py](../app/routes/llm_api.py))
   - FastAPI endpoints for LLM features
   - Request/response schemas
   - Authentication and error handling

## Setup Instructions

### 1. Get Your Anthropic API Key

1. Go to [https://console.anthropic.com/](https://console.anthropic.com/)
2. Sign up or log in
3. Navigate to API Keys section
4. Create a new API key
5. Copy the key (starts with `sk-ant-`)

### 2. Configure Environment Variables

Add to your `.env` file:

```bash
# Anthropic API (for AI-powered insights)
ANTHROPIC_API_KEY=sk-ant-api03-your-key-here
ANTHROPIC_MODEL=claude-3-5-sonnet-20241022
ANTHROPIC_MAX_TOKENS=4096
```

**Available Models:**
- `claude-3-5-sonnet-20241022` (Recommended - Best balance of speed and intelligence)
- `claude-3-opus-20240229` (Most capable, slower, more expensive)
- `claude-3-haiku-20240307` (Fastest, most economical)

### 3. Install Dependencies

```bash
# If using pip
pip install anthropic>=0.40.0

# If using poetry (recommended)
poetry install
```

### 4. Verify Installation

Start your FastAPI server and test the health endpoint:

```bash
# Start services
./scripts/start_services.sh

# Test LLM health
curl -X GET "http://127.0.0.1:8000/llm/health" \
  -H "X-API-Key: your-api-key"
```

Expected response:
```json
{
  "status": "healthy",
  "claude_api_connected": true,
  "model": "claude-3-5-sonnet-20241022",
  "timestamp": "2025-01-15T10:30:00Z"
}
```

## API Endpoints

### 1. Generate Insights

**Endpoint:** `POST /llm/insights`

**Description:** Ask natural language questions about marketing data

**Example Request:**
```bash
curl -X POST "http://127.0.0.1:8000/llm/insights" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "How did my campaigns perform last week?",
    "days": 7,
    "include_recommendations": true
  }'
```

**Example Response:**
```json
{
  "response": "Based on your campaign data from the last 7 days:\n\n### Key Performance Summary\n- Total Impressions: 45,000\n- Total Clicks: 2,340 (CTR: 5.2%)\n- Total Conversions: 187\n- Total Cost: $12,450\n- ROAS: 3.8x\n\n### Notable Trends\n1. Weekend performance exceeded weekday by 23%\n2. Mobile conversion rate improved to 4.2%\n3. Top campaign 'Brand Awareness' drove 45% of conversions\n\n### Top 3 Recommendations\n1. **Increase weekend budgets by 20%** - Clear demand spike on Sat/Sun\n2. **Optimize mobile landing pages** - Mobile CTR is strong but conversion lags desktop\n3. **Scale 'Brand Awareness' campaign** - Excellent ROAS of 5.2x with room to grow",
  "data_summary": {
    "campaigns_analyzed": 5,
    "time_period_days": 7,
    "total_impressions": 45000
  },
  "timestamp": "2025-01-15T10:30:00Z"
}
```

### 2. Stream Insights (Real-time)

**Endpoint:** `POST /llm/insights/stream`

**Description:** Get streaming responses for better UX with long analyses

**Example:**
```bash
curl -X POST "http://127.0.0.1:8000/llm/insights/stream" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Analyze my top performing keywords",
    "days": 30
  }'
```

### 3. Campaign Analysis

**Endpoint:** `POST /llm/analyze/campaign`

**Description:** Detailed analysis of a specific campaign

**Example:**
```bash
curl -X POST "http://127.0.0.1:8000/llm/analyze/campaign" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "campaign_id": 12345,
    "question": "What optimizations should I make?",
    "days": 30,
    "compare_to_previous_period": true
  }'
```

### 4. Keyword Analysis

**Endpoint:** `POST /llm/analyze/keywords`

**Description:** Analyze keyword performance and quality scores

**Example:**
```bash
curl -X POST "http://127.0.0.1:8000/llm/analyze/keywords" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "campaign_id": 12345,
    "days": 30,
    "limit": 100
  }'
```

### 5. Performance Comparison

**Endpoint:** `POST /llm/compare`

**Description:** Compare performance across time periods or campaigns

**Example:**
```bash
curl -X POST "http://127.0.0.1:8000/llm/compare" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "comparison_type": "time_period",
    "period_1_days": 30,
    "period_2_days": 30,
    "question": "How did performance change month over month?"
  }'
```

## Example Questions

The LLM can answer questions like:

**Performance Analysis:**
- "How did my campaigns perform last week?"
- "What's my overall ROAS for the past 30 days?"
- "Which campaigns are underperforming?"
- "Show me conversion trends over time"

**Keyword Insights:**
- "Which keywords have the best conversion rates?"
- "What keywords should I add negative matches for?"
- "Analyze my quality scores"
- "Which keywords are wasting budget?"

**Optimization Recommendations:**
- "What should I optimize first?"
- "How can I improve my conversion rate?"
- "Should I increase or decrease bids?"
- "Which campaigns should I scale?"

**Comparisons:**
- "Compare this month to last month"
- "How does Campaign A compare to Campaign B?"
- "What changed in my performance this week?"

## Frontend Integration

### React Example

```typescript
// Example: Call insights endpoint from React
async function askClaude(question: string) {
  const response = await fetch('http://127.0.0.1:8000/llm/insights', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': 'your-api-key'
    },
    body: JSON.stringify({
      message: question,
      days: 30,
      include_recommendations: true
    })
  });

  const data = await response.json();
  return data.response;
}

// Usage in component
const handleSubmit = async (userQuestion: string) => {
  setLoading(true);
  const insight = await askClaude(userQuestion);
  setMessages([...messages, { role: 'assistant', content: insight }]);
  setLoading(false);
};
```

### Streaming Example

```typescript
// Example: Stream responses for real-time display
async function streamInsight(question: string, onChunk: (text: string) => void) {
  const response = await fetch('http://127.0.0.1:8000/llm/insights/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': 'your-api-key'
    },
    body: JSON.stringify({
      message: question,
      days: 30
    })
  });

  const reader = response.body?.getReader();
  const decoder = new TextDecoder();

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    const chunk = decoder.decode(value);
    onChunk(chunk);
  }
}
```

## Cost Management

### Token Usage

- Average insight: 500-2000 tokens (input + output)
- Cost per insight: ~$0.01-$0.05 (using Sonnet)
- Monthly estimate (1000 insights): $10-$50

### Cost Optimization Tips

1. **Use appropriate models:**
   - Haiku for simple queries
   - Sonnet for general insights (recommended)
   - Opus only for complex analysis

2. **Limit context data:**
   - Only fetch relevant campaigns/keywords
   - Use date ranges appropriately
   - Set reasonable limits on data points

3. **Cache responses:**
   - Store common insights
   - Use conversation history wisely
   - Implement client-side caching

## Security Considerations

1. **API Key Protection:**
   - Never commit API keys to git
   - Store in environment variables only
   - Rotate keys regularly

2. **Data Privacy:**
   - Claude processes marketing data
   - Review Anthropic's data handling policy
   - Consider data sensitivity

3. **Rate Limiting:**
   - Implement rate limits on frontend
   - Monitor API usage
   - Set budget alerts in Anthropic console

## Troubleshooting

### Issue: "ANTHROPIC_API_KEY must be set"

**Solution:** Add your API key to `.env`:
```bash
ANTHROPIC_API_KEY=sk-ant-api03-your-actual-key-here
```

### Issue: "Claude API connection validation failed"

**Possible causes:**
1. Invalid API key
2. Network connectivity issues
3. API quota exceeded

**Solution:**
```bash
# Test connection
curl https://api.anthropic.com/v1/messages \
  -H "x-api-key: $ANTHROPIC_API_KEY" \
  -H "anthropic-version: 2023-06-01" \
  -H "content-type: application/json" \
  -d '{"model":"claude-3-5-sonnet-20241022","max_tokens":1024,"messages":[{"role":"user","content":"Hello"}]}'
```

### Issue: Slow responses

**Solutions:**
1. Use streaming endpoint for better UX
2. Switch to Haiku model for faster responses
3. Reduce `ANTHROPIC_MAX_TOKENS` in config
4. Limit data context sent to Claude

### Issue: Unhelpful responses

**Solutions:**
1. Provide more specific questions
2. Include relevant campaign_ids or keyword_ids
3. Adjust time range (days parameter)
4. Check that database has data for the requested period

## Development

### Running Tests

```bash
# Test LLM service
pytest app/llm/

# Test API endpoints
pytest app/routes/test_llm_api.py
```

### Adding Custom Prompts

Edit [app/llm/prompts.py](../app/llm/prompts.py):

```python
CUSTOM_ANALYSIS_PROMPT = """Your custom prompt here..."""

# Use in insights_generator.py
response = await claude_service.generate_insight(
    user_message=question,
    system_prompt=CUSTOM_ANALYSIS_PROMPT,
    context_data=data
)
```

## Next Steps

1. **Add conversation history** - Implement multi-turn conversations
2. **Caching layer** - Add Redis caching for common queries
3. **Usage analytics** - Track most common questions
4. **Fine-tuning prompts** - Optimize based on user feedback
5. **A/B testing** - Test different models and prompts

## Support

- **Anthropic Documentation:** [https://docs.anthropic.com](https://docs.anthropic.com)
- **API Reference:** [https://docs.anthropic.com/claude/reference](https://docs.anthropic.com/claude/reference)
- **ClearPath Issues:** Contact your development team

---

**Last Updated:** January 2025
**Version:** 1.0.0
