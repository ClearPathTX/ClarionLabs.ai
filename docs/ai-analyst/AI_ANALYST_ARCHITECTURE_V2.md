# AI Analyst Architecture V2: Tool-Use + RAG Hybrid System

> **Status**: Approved - Pending Implementation
> **Created**: 2026-01-13
> **Authors**: Engineering Team

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Current Architecture Analysis](#current-architecture-analysis)
3. [Proposed Architecture](#proposed-architecture)
4. [Phase 1: LLM Tool-Use](#phase-1-llm-tool-use)
5. [Phase 2: RAG Integration](#phase-2-rag-integration)
6. [ML Model Integration](#ml-model-integration)
7. [Implementation Details](#implementation-details)
8. [Performance & Cost Analysis](#performance--cost-analysis)
9. [Migration Strategy](#migration-strategy)
10. [File Structure](#file-structure)

---

## Executive Summary

### Problem Statement

The current AI analyst system suffers from accuracy issues due to its pre-fetch architecture:

| Problem | Impact | Root Cause |
|---------|--------|------------|
| Wrong data fetched | ~30% of queries return irrelevant data | Regex-based query parser misinterprets user intent |
| LLM hallucinations | Makes up numbers not in context | Insufficient grounding, no validation layer |
| Query misunderstanding | Complex queries fail | Parser can't handle ambiguous or multi-part questions |
| No historical context | Can't compare to benchmarks | No pre-computed baselines or summaries |
| No pattern recognition | Can't find "similar" keywords | No semantic search capability |
| ML models siloed | Call/lead predictions not in analyst responses | XGBoost/LightGBM not exposed to Claude |

### Proposed Solution

A 3-layer hybrid architecture combining:

1. **Layer 1: LLM Tool-Use** - Claude dynamically queries data via tools
2. **Layer 2: Table Summary RAG** - Pre-computed narratives for historical context
3. **Layer 3: Semantic Search RAG** - Vector embeddings for pattern recognition

### Expected Outcomes

| Metric | Current | After Phase 1 | After Phase 2 |
|--------|---------|---------------|---------------|
| Accuracy | ~70% | ~90% | ~95% |
| Response Time | 2-5s | 5-10s | 5-12s |
| Token Usage | 1.5-3K | 4-6K | 5-8K |
| Cost per Query | ~$0.01 | ~$0.03 | ~$0.04 |

---

## Current Architecture Analysis

### Current Data Flow

```
User Query (Natural Language)
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  QueryParser (app/llm/query_parser.py)                      │
│  - Regex-based extraction                                   │
│  - Extracts: facilities, dates, metrics, entities           │
│  - Problem: Can't handle ambiguous queries                  │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  FacilityMatcher (app/llm/facility_matcher.py)              │
│  - Maps facility names to campaign_ids                      │
│  - Uses fuzzy matching                                      │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  EnhancedDataFetcher (app/llm/data_fetcher.py)              │
│  - Pre-fetches ALL potentially relevant data                │
│  - Up to 2000 rows per table                                │
│  - Problem: If wrong data fetched, LLM can't recover        │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  ClaudeService (app/llm/llm_service.py)                     │
│  - Receives pre-fetched data as context                     │
│  - Cannot query additional data                             │
│  - Must answer with what it has                             │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
Response (potentially inaccurate if wrong data was fetched)
```

### Key Limitations

1. **No Recovery Mechanism**: If the parser misunderstands, the entire response is wrong
2. **No Clarification**: Can't ask user for more details
3. **Static Context**: LLM can't request additional data mid-response
4. **No Historical Awareness**: No pre-computed baselines or summaries
5. **No Semantic Understanding**: Can't find "similar" keywords or patterns

---

## Proposed Architecture

### 3-Layer Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                     User Query                               │
│  "Why is Forward Recovery's cost per lead increasing?"      │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  LAYER 1: LLM Tool-Use (Real-Time Structured Data)          │
│                                                             │
│  Claude decides what data to fetch:                         │
│  ┌─────────────────────────────────────────────────────┐   │
│  │ Turn 1: list_campaigns(name="Forward Recovery")     │   │
│  │ Turn 2: get_campaign_performance(id=123, dates)     │   │
│  │ Turn 3: get_keyword_performance(campaign_id=123)    │   │
│  │ Turn 4: get_call_predictions(campaign_id=123)       │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Handles: Real-time metrics, ML predictions, specific data  │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  LAYER 2: Table Summary RAG (Historical Context)            │
│                                                             │
│  Vector search retrieves:                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │ • Last month's campaign summary narrative           │   │
│  │ • Q4 2024 baseline metrics                          │   │
│  │ • Similar historical patterns                       │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Handles: "How does this compare to last quarter?"          │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  LAYER 3: Semantic Search RAG (Pattern Recognition)         │
│                                                             │
│  Vector search finds:                                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │ • Similar keyword clusters                          │   │
│  │ • Related search term patterns                      │   │
│  │ • Marketing knowledge base entries                  │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Handles: "Find keywords similar to 'rehab near me'"        │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  GROUNDED RESPONSE                                          │
│                                                             │
│  "Forward Recovery's CPL increased 22% ($78 → $95).        │
│   Root causes:                                              │
│   1. 'addiction treatment' CPA jumped from $65 to $110     │
│   2. New wasteful search term 'free addiction help'        │
│                                                             │
│   Our ML model predicts 75% call probability for the       │
│   keyword 'rehab near me' - consider increasing bids.      │
│                                                             │
│   Compared to Q4 baseline, this is within normal seasonal  │
│   variance (typically 15-20% CPL increase in Q1)."         │
└─────────────────────────────────────────────────────────────┘
```

---

## Phase 1: LLM Tool-Use

### Overview

Replace the pre-fetch pattern with Claude's native tool-use capability. Claude decides what data to fetch based on the user's question.

### Tool Categories

#### 1. Data Discovery Tools

```python
class ListCampaignsTool(BaseTool):
    """
    Discover available campaigns by name, account, or status.
    Use this first to find campaign IDs before querying metrics.
    """
    name = "list_campaigns"

    input_schema = {
        "type": "object",
        "properties": {
            "name_contains": {
                "type": "string",
                "description": "Filter campaigns by name (case-insensitive)"
            },
            "customer_id": {
                "type": "integer",
                "description": "Filter by Google Ads account ID"
            },
            "status": {
                "type": "string",
                "enum": ["ENABLED", "PAUSED", "REMOVED"]
            }
        }
    }

    # Returns: List of campaigns with IDs, names, status, date ranges
```

#### 2. Performance Data Tools

```python
class GetCampaignPerformanceTool(BaseTool):
    """Get campaign metrics for specific campaigns and date range."""
    name = "get_campaign_performance"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Campaign IDs to fetch (required)"
            },
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
            "aggregation": {
                "type": "string",
                "enum": ["daily", "weekly", "monthly", "total"]
            }
        },
        "required": ["campaign_ids"]
    }

    # Returns: Impressions, clicks, cost, conversions, ROAS, CTR, CPA


class GetKeywordPerformanceTool(BaseTool):
    """Get keyword-level performance data with filters."""
    name = "get_keyword_performance"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {"type": "array", "items": {"type": "integer"}},
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
            "min_cost": {"type": "number"},
            "min_clicks": {"type": "integer"},
            "quality_score_below": {"type": "integer"},
            "has_conversions": {"type": "boolean"},
            "limit": {"type": "integer", "default": 50},
            "order_by": {
                "type": "string",
                "enum": ["cost_desc", "conversions_desc", "cpa_asc", "quality_score_asc"]
            }
        }
    }


class GetSearchTermPerformanceTool(BaseTool):
    """Get actual user search queries and their performance."""
    name = "get_search_term_performance"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {"type": "array", "items": {"type": "integer"}},
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
            "zero_conversions_only": {
                "type": "boolean",
                "description": "Only terms with 0 conversions (negative keyword candidates)"
            },
            "has_conversions": {
                "type": "boolean",
                "description": "Only terms with conversions (keyword promotion candidates)"
            },
            "search_term_contains": {"type": "string"},
            "limit": {"type": "integer", "default": 100}
        }
    }
```

#### 3. Call Tracking Tools

```python
class GetCallMetricsTool(BaseTool):
    """Get aggregated call tracking metrics."""
    name = "get_call_metrics"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {"type": "array", "items": {"type": "integer"}},
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
            "group_by": {
                "type": "string",
                "enum": ["state", "city", "outcome", "keyword", "campaign", "day_of_week"]
            },
            "min_duration_seconds": {"type": "integer"},
            "outcome_filter": {"type": "string"}
        }
    }

    # Returns: Call counts, avg duration, outcome breakdown, demographics
```

#### 4. CRM Tools

```python
class GetCRMMetricsTool(BaseTool):
    """Get lead and CRM metrics."""
    name = "get_crm_metrics"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {"type": "array", "items": {"type": "integer"}},
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
            "include_vob_stats": {"type": "boolean", "default": True},
            "include_admission_stats": {"type": "boolean", "default": True}
        }
    }

    # Returns: Lead counts, VOB verification rates, admission rates
```

#### 5. ML Prediction Tools

```python
class GetCallPredictionsTool(BaseTool):
    """
    Get XGBoost call probability predictions for keywords/campaigns.
    Use this to identify high-potential keywords for bid optimization.
    """
    name = "get_call_predictions"

    input_schema = {
        "type": "object",
        "properties": {
            "keyword_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Specific keywords to predict (optional)"
            },
            "campaign_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Get predictions for all keywords in these campaigns"
            },
            "min_probability": {
                "type": "number",
                "description": "Only return keywords with probability above this threshold"
            }
        }
    }

    # Returns: Keyword, call_probability (0-1), confidence level


class GetLeadPredictionsTool(BaseTool):
    """
    Get lead conversion probability predictions.
    Use this to prioritize leads for follow-up.
    """
    name = "get_lead_predictions"

    input_schema = {
        "type": "object",
        "properties": {
            "lead_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Specific leads to predict"
            },
            "campaign_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Get predictions for leads from these campaigns"
            },
            "status_filter": {
                "type": "string",
                "enum": ["new", "contacted", "vob", "qualified"],
                "description": "Filter by lead status"
            }
        }
    }

    # Returns: Lead ID, conversion_probability, predicted_outcome


class GetCallForecastTool(BaseTool):
    """
    Get LightGBM call volume forecasts.
    Use this for capacity planning and budget forecasting.
    """
    name = "get_call_forecast"

    input_schema = {
        "type": "object",
        "properties": {
            "campaign_ids": {
                "type": "array",
                "items": {"type": "integer"}
            },
            "days_ahead": {
                "type": "integer",
                "default": 7,
                "description": "Number of days to forecast"
            }
        }
    }

    # Returns: Predicted call volume per day, confidence intervals
```

#### 6. Utility Tools

```python
class AskClarificationTool(BaseTool):
    """
    Ask the user for clarification when the query is ambiguous.
    Use this BEFORE making assumptions about campaigns, dates, or metrics.
    """
    name = "ask_clarification"

    input_schema = {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The clarifying question to ask"
            },
            "options": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional list of choices to present"
            }
        },
        "required": ["question"]
    }
```

### Tool-Use Orchestrator

```python
# app/llm/tool_use_analyst.py

class ToolUseAnalyst:
    """
    Orchestrates multi-turn tool-use conversations with Claude.
    """

    MAX_TOOL_ITERATIONS = 6  # Prevent runaway costs

    def __init__(self, db: Session):
        self.db = db
        self.client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

        # Register all tools
        self.tools = [
            # Data tools
            ListCampaignsTool(db),
            GetCampaignPerformanceTool(db),
            GetKeywordPerformanceTool(db),
            GetSearchTermPerformanceTool(db),
            GetCallMetricsTool(db),
            GetCRMMetricsTool(db),

            # ML tools
            GetCallPredictionsTool(db),
            GetLeadPredictionsTool(db),
            GetCallForecastTool(db),

            # Utility tools
            AskClarificationTool(db),
        ]

        self.tool_map = {tool.name: tool for tool in self.tools}

    async def analyze(
        self,
        user_message: str,
        conversation_history: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """
        Analyze user query using tool-use pattern.

        Returns:
            {
                "response": str,           # Claude's final response
                "tools_used": List[str],   # Which tools were called
                "data_fetched": Dict,      # Counts per tool
                "clarification_needed": bool,
                "clarification_question": Optional[str]
            }
        """
        messages = conversation_history or []
        messages.append({"role": "user", "content": user_message})

        tools_used = []

        for iteration in range(self.MAX_TOOL_ITERATIONS):
            response = self.client.messages.create(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=4096,
                system=self._get_system_prompt(),
                tools=[t.to_claude_tool() for t in self.tools],
                messages=messages
            )

            if response.stop_reason == "tool_use":
                # Process tool calls
                tool_results = await self._process_tool_calls(response, tools_used)

                # Check for clarification request
                if any(t["name"] == "ask_clarification" for t in tool_results):
                    return self._handle_clarification(tool_results)

                # Continue conversation with tool results
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})

            else:
                # Final response
                return {
                    "response": self._extract_text(response),
                    "tools_used": tools_used,
                    "clarification_needed": False
                }

        return {"error": "max_iterations_reached"}
```

---

## Phase 2: RAG Integration

### Overview

Add semantic search capabilities using pgvector to provide historical context and pattern recognition.

### pgvector Setup

```sql
-- Enable extension on AWS RDS PostgreSQL
CREATE EXTENSION IF NOT EXISTS vector;

-- Verify installation
SELECT * FROM pg_extension WHERE extname = 'vector';
```

### RAG Tables Schema

```sql
-- Layer 2: Campaign Narrative Summaries
-- Generated weekly by background job
CREATE TABLE campaign_summaries (
    id SERIAL PRIMARY KEY,
    campaign_id BIGINT NOT NULL,
    campaign_name VARCHAR(255) NOT NULL,

    -- Time period
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    period_type VARCHAR(20) NOT NULL,  -- 'weekly', 'monthly', 'quarterly'

    -- Denormalized metrics (for quick access)
    total_spend DECIMAL(12,2),
    total_conversions INTEGER,
    roas DECIMAL(6,3),
    cpl DECIMAL(10,2),
    total_calls INTEGER,

    -- Narrative content (Claude-generated)
    summary_text TEXT NOT NULL,
    key_insights TEXT,
    recommendations TEXT,

    -- Vector embedding (OpenAI text-embedding-3-small)
    embedding VECTOR(1536),

    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(campaign_id, period_start, period_end, period_type)
);

-- Index for vector similarity search
CREATE INDEX ON campaign_summaries
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);


-- Layer 2: Historical Baselines
-- Calculated monthly
CREATE TABLE historical_baselines (
    id SERIAL PRIMARY KEY,

    -- Scope
    baseline_type VARCHAR(50) NOT NULL,  -- 'industry', 'account', 'campaign', 'seasonal'
    entity_id BIGINT,                     -- campaign_id or customer_id (NULL for industry)

    -- Time period
    period_type VARCHAR(20) NOT NULL,    -- 'monthly', 'quarterly', 'yearly'
    period_label VARCHAR(50) NOT NULL,   -- 'Q4 2024', 'December 2024', 'Holiday Season'

    -- Baseline metrics (JSONB for flexibility)
    metrics JSONB NOT NULL,
    -- Example: {"avg_cpl": 85, "avg_roas": 3.2, "avg_conversion_rate": 0.12}

    -- Narrative description
    description TEXT NOT NULL,

    -- Vector embedding
    embedding VECTOR(1536),

    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX ON historical_baselines
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 50);


-- Layer 3: Search Term Semantic Clusters
-- Updated weekly via clustering algorithm
CREATE TABLE search_term_clusters (
    id SERIAL PRIMARY KEY,

    -- Cluster identity
    cluster_name VARCHAR(100) NOT NULL,
    intent_category VARCHAR(50) NOT NULL,  -- 'branded', 'competitor', 'informational', 'high_intent', 'low_intent'

    -- Representative terms
    representative_terms TEXT[] NOT NULL,
    term_count INTEGER NOT NULL,

    -- Aggregate performance
    total_impressions BIGINT,
    total_clicks BIGINT,
    total_conversions DECIMAL(10,2),
    total_cost DECIMAL(12,2),
    avg_ctr DECIMAL(6,4),
    avg_conversion_rate DECIMAL(6,4),
    avg_cpa DECIMAL(10,2),

    -- Cluster description (Claude-generated)
    description TEXT NOT NULL,

    -- Vector embedding (cluster centroid)
    embedding VECTOR(1536),

    -- Validity
    computed_at TIMESTAMP DEFAULT NOW(),
    valid_until DATE,

    -- Scope
    campaign_id BIGINT  -- NULL = all campaigns
);

CREATE INDEX ON search_term_clusters
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 50);


-- Supporting: Marketing Knowledge Base
-- Manually curated + expanded over time
CREATE TABLE marketing_knowledge (
    id SERIAL PRIMARY KEY,

    -- Categorization
    category VARCHAR(50) NOT NULL,  -- 'metrics', 'strategy', 'troubleshooting', 'industry'
    topic VARCHAR(200) NOT NULL,

    -- Content
    content TEXT NOT NULL,

    -- When this knowledge applies
    applicable_contexts TEXT[],

    -- Priority for retrieval
    priority INTEGER DEFAULT 50,  -- Higher = more important

    -- Vector embedding
    embedding VECTOR(1536),

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX ON marketing_knowledge
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 50);
```

### RAG Service Implementation

```python
# app/llm/rag_service.py

class RAGService:
    """
    Retrieval-Augmented Generation service using pgvector.
    """

    def __init__(self, db: Session):
        self.db = db
        self.openai_client = openai.OpenAI()
        self.embedding_model = "text-embedding-3-small"

    def get_embedding(self, text: str) -> List[float]:
        """Generate embedding using OpenAI."""
        response = self.openai_client.embeddings.create(
            model=self.embedding_model,
            input=text
        )
        return response.data[0].embedding

    async def retrieve_relevant_context(
        self,
        query: str,
        campaign_ids: Optional[List[int]] = None,
        top_k: int = 5
    ) -> Dict[str, List[Dict]]:
        """
        Retrieve relevant context from all RAG sources.
        """
        query_embedding = self.get_embedding(query)

        # Parallel retrieval from all sources
        results = await asyncio.gather(
            self._retrieve_summaries(query_embedding, campaign_ids, top_k),
            self._retrieve_baselines(query_embedding, top_k=3),
            self._retrieve_clusters(query_embedding, top_k=3),
            self._retrieve_knowledge(query_embedding, top_k=3)
        )

        return {
            "campaign_summaries": results[0],
            "baselines": results[1],
            "similar_clusters": results[2],
            "knowledge": results[3]
        }

    async def _retrieve_summaries(
        self,
        query_embedding: List[float],
        campaign_ids: Optional[List[int]],
        top_k: int
    ) -> List[Dict]:
        """Retrieve similar campaign summaries."""

        sql = """
            SELECT
                campaign_id, campaign_name,
                period_start, period_end, period_type,
                summary_text, key_insights, recommendations,
                total_spend, total_conversions, roas, cpl,
                1 - (embedding <=> :embedding::vector) as similarity
            FROM campaign_summaries
            WHERE (:campaign_ids IS NULL OR campaign_id = ANY(:campaign_ids))
            ORDER BY embedding <=> :embedding::vector
            LIMIT :top_k
        """

        result = self.db.execute(text(sql), {
            "embedding": str(query_embedding),
            "campaign_ids": campaign_ids,
            "top_k": top_k
        })

        return [dict(row._mapping) for row in result]
```

### Background Jobs for RAG Data

```python
# app/tasks/rag_tasks.py

from celery import shared_task
from datetime import datetime, timedelta

@shared_task
def generate_weekly_campaign_summaries():
    """
    Generate narrative summaries for all campaigns.
    Schedule: Every Sunday at 11 PM
    """
    db = MarketingSessionLocal()
    claude = ClaudeService()
    openai_client = openai.OpenAI()

    try:
        end_date = datetime.utcnow().date()
        start_date = end_date - timedelta(days=7)

        # Get all campaigns with data
        campaigns = get_campaigns_with_data(db, start_date, end_date)

        for campaign in campaigns:
            # Fetch weekly metrics
            metrics = fetch_campaign_metrics(db, campaign.id, start_date, end_date)

            # Generate narrative using Claude
            prompt = f"""
            Generate a concise weekly performance summary for this Google Ads campaign:

            Campaign: {campaign.name}
            Period: {start_date} to {end_date}

            Metrics:
            - Spend: ${metrics['cost']:,.2f}
            - Conversions: {metrics['conversions']}
            - ROAS: {metrics['roas']:.2f}x
            - CPL: ${metrics['cpl']:.2f}
            - Calls: {metrics['calls']}
            - Top Keywords: {metrics['top_keywords']}

            Provide:
            1. 2-3 sentence performance summary
            2. Key insights (bullet points)
            3. Recommendations (if any issues found)
            """

            summary = claude.generate(prompt)

            # Generate embedding
            full_text = f"Campaign {campaign.name} week of {start_date}: {summary['text']}"
            embedding = openai_client.embeddings.create(
                model="text-embedding-3-small",
                input=full_text
            ).data[0].embedding

            # Upsert to database
            upsert_campaign_summary(db, campaign.id, start_date, end_date,
                                   metrics, summary, embedding)

        db.commit()

    finally:
        db.close()


@shared_task
def calculate_monthly_baselines():
    """
    Calculate and store monthly performance baselines.
    Schedule: 1st of each month at 2 AM
    """
    # Implementation: Aggregate previous month metrics
    # Generate baseline descriptions
    # Store with embeddings
    pass


@shared_task
def update_search_term_clusters():
    """
    Re-cluster search terms by semantic similarity.
    Schedule: Every Monday at 3 AM
    """
    # Implementation:
    # 1. Fetch search terms from past 30 days
    # 2. Generate embeddings for each term
    # 3. Cluster using HDBSCAN
    # 4. Generate cluster descriptions
    # 5. Store cluster centroids
    pass
```

---

## ML Model Integration

### Current ML Components

| Model | Algorithm | Purpose | Current Integration |
|-------|-----------|---------|---------------------|
| Search Term Optimizer | Various | Score keyword opportunities | ✅ Passed to Claude |
| Call Predictor | XGBoost | Predict call probability | ❌ Dashboard only |
| Lead Predictor | Custom | Predict lead conversion | ❌ Dashboard only |
| Call Forecaster | LightGBM | Forecast call volume | ❌ Dashboard only |

### New Integration via Tools

After Phase 1, all ML models will be accessible to Claude:

```python
# Example: Claude using ML predictions in analysis

# User asks: "Which keywords should I increase bids on?"

# Claude's internal reasoning:
# 1. First, get current keyword performance
# 2. Then, get ML predictions for call probability
# 3. Combine both to make recommendations

# Tool calls:
# Turn 1: get_keyword_performance(campaign_id=123, order_by="conversions_desc")
# Turn 2: get_call_predictions(campaign_id=123, min_probability=0.7)

# Claude's response:
"""
Based on performance data and ML predictions, I recommend increasing bids on:

1. **"rehab near me"** - Currently $2.50 CPC, 15 conversions
   - ML Call Probability: 82% (high confidence)
   - Recommendation: Increase bid to $3.00

2. **"addiction treatment center"** - Currently $3.20 CPC, 12 conversions
   - ML Call Probability: 75% (high confidence)
   - Recommendation: Increase bid to $3.80

These keywords have both strong historical performance AND high predicted
call probability from our ML model.
"""
```

---

## Implementation Details

### File Structure

```
app/llm/
├── __init__.py
├── llm_service.py              # Existing - add generate_with_tools()
├── prompts.py                  # Existing - add tool-optimized prompts
├── query_parser.py             # Existing - keep for backward compatibility
├── data_fetcher.py             # Existing - keep for backward compatibility
├── insights_generator.py       # Existing - keep for backward compatibility
├── facility_matcher.py         # Existing - keep for backward compatibility
│
├── tools/                      # NEW: Phase 1
│   ├── __init__.py
│   ├── base.py                 # BaseTool abstract class
│   ├── campaign_tools.py       # list_campaigns, get_campaign_performance
│   ├── keyword_tools.py        # get_keyword_performance, get_search_term_performance
│   ├── call_tools.py           # get_call_metrics
│   ├── crm_tools.py            # get_crm_metrics
│   ├── ml_tools.py             # get_call_predictions, get_lead_predictions, get_call_forecast
│   └── clarification.py        # ask_clarification
│
├── tool_use_analyst.py         # NEW: Phase 1 - Main orchestrator
│
└── rag_service.py              # NEW: Phase 2 - RAG retrieval

app/tasks/
├── __init__.py
└── rag_tasks.py                # NEW: Phase 2 - Background jobs

app/models/
└── sqlalchemy_models.py        # Add RAG table models (Phase 2)
```

### API Endpoints

```python
# app/routes/llm_api.py

# Existing endpoint (unchanged)
@router.post("/llm/insights")
async def generate_insight(request: InsightRequest, ...):
    """V1 endpoint - uses pre-fetch pattern"""
    # ... existing implementation ...


# New endpoint (Phase 1)
@router.post("/llm/insights/v2")
async def generate_insight_v2(request: InsightRequest, ...):
    """V2 endpoint - uses tool-use pattern"""
    analyst = ToolUseAnalyst(db)
    result = await analyst.analyze(
        user_message=request.message,
        conversation_history=request.conversation_history
    )
    return InsightResponse(**result)
```

### System Prompt for Tool-Use

```python
TOOL_USE_SYSTEM_PROMPT = """
You are an expert marketing analyst for ClearPath Marketing Analytics,
specializing in Google Ads optimization for behavioral health facilities.

## Your Capabilities

You have access to tools that let you query:
- Campaign performance metrics
- Keyword and search term data
- Call tracking information
- CRM lead data
- ML model predictions (call probability, lead conversion, call forecasts)

## How to Answer Questions

1. **Understand First**: Before querying, understand what the user is asking.

2. **Find Campaigns**: If the user mentions a facility name, use `list_campaigns`
   to find the correct campaign IDs.

3. **Query Specific Data**: Use appropriate tools to get needed data.
   Don't over-fetch - only query what's necessary.

4. **Ask for Clarification**: If the query is ambiguous (e.g., "how did we do?"
   without specifying which campaign), use `ask_clarification`.

5. **Use ML Predictions**: When recommending bid changes or prioritizing leads,
   use the ML prediction tools to support your recommendations.

6. **Ground Your Response**: Every number MUST come from tool results.
   Never estimate or make up numbers.

## Anti-Hallucination Rules

- NEVER generate numbers not returned by tools
- If you don't have data, say "I don't have data for..."
- Always cite which tool/query provided each metric
- When using ML predictions, note the confidence level

## Response Format

- Use markdown tables for comparisons
- Use specific numbers from tool results
- Provide actionable recommendations
- Be concise but thorough
"""
```

---

## Performance & Cost Analysis

### Response Time Breakdown

| Component | Current | Phase 1 | Phase 2 |
|-----------|---------|---------|---------|
| Query parsing | 50ms | 0ms (Claude does it) | 0ms |
| Data fetching | 500ms | 200-800ms per tool | 200-800ms per tool |
| RAG retrieval | N/A | N/A | 150-300ms |
| LLM generation | 2-4s | 3-5s (multiple turns) | 3-5s |
| **Total** | **2-5s** | **5-10s** | **5-12s** |

### Token Usage

| Scenario | Current | Phase 1 | Phase 2 |
|----------|---------|---------|---------|
| Simple query | 1,500 | 3,000 | 4,000 |
| Complex query | 3,000 | 6,000 | 8,000 |
| Multi-turn | N/A | 8,000 | 10,000 |

### Cost Estimate

| Model | Cost per 1K tokens | Queries/month | Monthly Cost |
|-------|-------------------|---------------|--------------|
| Claude Sonnet | $0.003 input / $0.015 output | 10,000 | ~$200-400 |
| OpenAI Embeddings | $0.00002 / 1K tokens | N/A | ~$5-10 |
| **Total** | | | **~$200-410** |

---

## Migration Strategy

### Phase 1 Rollout

1. **Week 1-2**: Build tool infrastructure and core tools
2. **Week 3**: Create `/insights/v2` endpoint
3. **Week 4**: Internal testing with subset of queries
4. **Week 5**: A/B test with 10% of traffic
5. **Week 6**: Gradual rollout to 100%

### Rollback Plan

- Keep `/insights` (v1) fully functional
- Feature flag to route traffic: `USE_TOOL_USE_ANALYST=true/false`
- If accuracy drops or latency spikes, flip flag to route back to v1
- Monitor: accuracy, latency, token usage, error rates

### Phase 2 Rollout

1. **Week 1**: Enable pgvector, create tables
2. **Week 2**: Seed knowledge base, build RAG service
3. **Week 3**: Set up Celery jobs for summary generation
4. **Week 4**: Integrate RAG into tool-use flow
5. **Week 5**: A/B test with 10% of traffic
6. **Week 6**: Full rollout

---

## Dependencies

### Phase 1 (No new dependencies)

All required packages already in project:
- `anthropic` - Claude API with tool-use support
- `sqlalchemy` - Database queries
- `pydantic` - Schema validation

### Phase 2

```toml
# Add to pyproject.toml

[tool.poetry.dependencies]
pgvector = ">=0.2.0"        # PostgreSQL vector extension client
hdbscan = ">=0.8.33"        # Clustering algorithm (optional)
```

OpenAI for embeddings already available via existing dependency.

---

## Success Metrics

| Metric | Current | Phase 1 Target | Phase 2 Target | Measurement |
|--------|---------|----------------|----------------|-------------|
| Query accuracy | ~70% | 90% | 95% | Manual review of 100 queries |
| Hallucination rate | ~15% | <5% | <2% | Automated fact-checking |
| User satisfaction | N/A | >80% | >90% | Thumbs up/down feedback |
| Avg response time | 3s | <10s | <12s | P95 latency monitoring |
| Error rate | 2% | <1% | <1% | Error logging |

---

## Appendix: Example Queries & Expected Behavior

### Query 1: Simple Metrics

**User**: "What's Forward Recovery's ROAS this month?"

**Current System**: May fail if "Forward Recovery" doesn't match exactly

**New System**:
```
Turn 1: list_campaigns(name_contains="Forward Recovery")
        → Returns: [{id: 123, name: "Forward Recovery - Search"}]

Turn 2: get_campaign_performance(campaign_ids=[123], this_month)
        → Returns: {roas: 3.2, cost: 15000, conversions: 120}

Response: "Forward Recovery's ROAS this month is 3.2x
          ($15,000 spend, 120 conversions)."
```

### Query 2: Historical Comparison (Phase 2)

**User**: "How does this compare to last quarter?"

**New System** (with RAG):
```
RAG Retrieval: Finds Q4 2024 baseline for Forward Recovery
               → "Q4 avg ROAS: 2.8x, typical seasonal variance: ±15%"

Response: "Current ROAS of 3.2x is 14% above Q4 2024 baseline (2.8x).
          This is within normal seasonal variance."
```

### Query 3: ML-Powered Recommendation

**User**: "Which keywords should I increase bids on?"

**New System**:
```
Turn 1: get_keyword_performance(order_by="conversions_desc", limit=20)
Turn 2: get_call_predictions(min_probability=0.7)

Response: "Based on performance and ML predictions, increase bids on:

          1. 'rehab near me' - 15 conversions, 82% call probability
          2. 'addiction treatment' - 12 conversions, 75% call probability

          Our ML model predicts these keywords will continue
          generating high-quality calls."
```

---

## Appendix: RAG vs Structured Data Decision Matrix

### When to Use Each Approach

| Query Type | Use RAG? | Use SQL Tools? | Why |
|------------|----------|----------------|-----|
| "What's our ROAS?" | No | Yes | Real-time metrics need fresh data |
| "How does this compare to last quarter?" | Yes | Yes | Need historical baseline + current data |
| "Find keywords similar to X" | Yes | No | Semantic similarity search |
| "Which keywords are wasting money?" | No | Yes | Filtering by metrics (cost, conversions=0) |
| "Why is performance declining?" | Yes | Yes | Need patterns + current data |
| "What's the industry benchmark for CPL?" | Yes | No | Knowledge base lookup |

### RAG Content Types

| Content Type | Update Frequency | Storage | Purpose |
|--------------|------------------|---------|---------|
| Campaign summaries | Weekly | pgvector | Historical context |
| Baselines | Monthly | pgvector | Benchmarking |
| Search term clusters | Weekly | pgvector | Pattern recognition |
| Marketing knowledge | Manual | pgvector | Domain expertise |

---

**Document Version**: 1.0
**Last Updated**: 2026-01-13
**Next Review**: Before implementation begins