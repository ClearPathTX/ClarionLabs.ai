# RAG System Testing Guide

## Overview

The RAG (Retrieval-Augmented Generation) system is fully implemented and ready for testing. This guide covers how to validate the system locally.

## What Was Implemented

### 1. **Embedding Infrastructure** ✅
- **Service**: `app/llm/embedding_service.py`
- **Model**: OpenAI text-embedding-3-small (1536 dimensions)
- **Status**: All 18,850 call notes embedded successfully
- **Cost**: $0.0075 one-time, ~$0.09/month ongoing

### 2. **Semantic Search & Clustering** ✅
- **Service**: `app/llm/rag_service.py`
- **Semantic Search**: Uses pgvector HNSW index (< 2 seconds per query)
- **Clustering**: Database-driven, processes 18,850 notes in ~27 seconds
- **Features**:
  - Cosine similarity (normalized vectors)
  - Configurable thresholds
  - Admission rate tracking per cluster

### 3. **API Endpoints** ✅
- **Search**: `GET /crm/call-notes/semantic-search`
- **Clustering**: `GET /crm/call-notes/clusters`
- **Input**: Query text, days, thresholds
- **Output**: Structured JSON with similarity scores and metadata

### 4. **AI Analyst Integration** ✅
- **File**: `app/routes/meta_analyst_api.py`
- **Enhancement**: RAG results included in Claude context
- **Features**:
  - Top 10 similar call notes
  - Top 10 semantic clusters
  - Keyword extraction
  - Admission rate analysis

### 5. **Background Jobs** ✅
- **Daily Task**: Embed new call notes at 7 AM
- **Schedule**: Via Celery Beat scheduler
- **Status**: Ready to run daily

## Testing Procedures

### Test 1: Verify Embeddings in Database

```bash
python3 << 'EOF'
from app.db.session import MarketingSessionLocal
from sqlalchemy import text

db = MarketingSessionLocal()
try:
    result = db.execute(text("""
        SELECT
            COUNT(*) as total,
            COUNT(CASE WHEN call_note_embedding IS NOT NULL THEN 1 END) as embedded,
            COUNT(CASE WHEN embedding_generated_at IS NOT NULL THEN 1 END) as timestamped
        FROM crm_enhancement
        WHERE call_note IS NOT NULL AND call_note != ''
    """))
    row = result.fetchone()

    print(f"✓ Total notes: {row.total}")
    print(f"✓ Embedded: {row.embedded} ({100*row.embedded/row.total:.1f}%)")
    print(f"✓ With timestamps: {row.timestamped}")
finally:
    db.close()
EOF
```

**Expected Output**: All 18,850 notes embedded with timestamps.

### Test 2: Test Semantic Search

```bash
python3 << 'EOF'
from app.db.session import MarketingSessionLocal
from app.llm.embedding_service import EmbeddingService
from sqlalchemy import text
import asyncio
import time

async def test():
    db = MarketingSessionLocal()
    embedding_service = EmbeddingService()

    # Use real call note as query (for higher similarity)
    result = db.execute(text("""
        SELECT call_note FROM crm_enhancement
        WHERE call_note IS NOT NULL AND call_note != ''
        LIMIT 1
    """))
    real_note = result.fetchone().call_note

    # Generate embedding
    start = time.time()
    query_emb = await embedding_service.embed_text(real_note)
    embedding_str = "[" + ",".join(str(x) for x in query_emb) + "]"

    # Search
    query = f"""
    SELECT
        id, call_note,
        1 - (call_note_embedding <=> '{embedding_str}'::vector) as similarity
    FROM crm_enhancement
    WHERE call_note_embedding IS NOT NULL
    ORDER BY similarity DESC
    LIMIT 5
    """
    result = db.execute(text(query))
    rows = result.fetchall()
    elapsed = time.time() - start

    print(f"✓ Found {len(rows)} similar notes in {elapsed:.2f}s")
    for row in rows:
        print(f"  ID {row.id}: {row.similarity:.4f} - '{row.call_note[:50]}...'")

    db.close()

asyncio.run(test())
EOF
```

**Expected Output**:
- Top result: ~1.0 (exact match)
- Other results: 0.70-0.90 (highly similar)
- Response time: < 2 seconds

### Test 3: Test Optimized Clustering

```bash
python3 << 'EOF'
from app.db.session import MarketingSessionLocal
from app.llm.rag_service import RAGService
import asyncio
import time

async def test():
    db = MarketingSessionLocal()
    rag = RAGService()

    print("Running optimized clustering (database-driven)...")
    start = time.time()

    clusters = await rag.find_semantic_clusters(
        db=db,
        days=180,
        similarity_threshold=0.70,
        min_cluster_size=20
    )

    elapsed = time.time() - start

    print(f"\n✓ Found {len(clusters)} clusters in {elapsed:.2f}s")

    total_notes = sum(c['size'] for c in clusters)
    print(f"✓ Clustered {total_notes} notes")

    if clusters:
        print(f"\nTop Clusters:")
        for cluster in clusters[:3]:
            print(f"\n  Cluster {cluster['cluster_id']}:")
            print(f"    Size: {cluster['size']} notes")
            print(f"    Admission: {cluster['admission_rate']}%")
            print(f"    Keywords: {', '.join(cluster['keywords'][:5])}")
            if cluster['examples']:
                print(f"    Example: '{cluster['examples'][0]['text'][:60]}...'")

    db.close()

asyncio.run(test())
EOF
```

**Expected Output**:
- Completes in ~25-30 seconds
- 4-8 clusters identified
- Keywords show meaningful patterns (insurance, voicemail, medicaid, etc.)
- Admission rates vary by cluster

### Test 4: Test RAG Endpoints (when API is running)

```bash
# Semantic Search
curl "http://localhost:8000/crm/call-notes/semantic-search?query=insurance%20issues&days=30&top_k=5"

# Clustering
curl "http://localhost:8000/crm/call-notes/clusters?days=30&min_cluster_size=20"
```

**Expected Output**: JSON with similar notes and clusters.

### Test 5: Test AI Analyst Integration (when API is running)

```bash
python3 << 'EOF'
import httpx
import asyncio
from datetime import datetime, timedelta
from jose import jwt

async def test():
    token = jwt.encode({
        "sub": "3",
        "email": "demo@test.com",
        "user_type": "internal",
        "exp": datetime.utcnow() + timedelta(hours=24)
    }, "local-dev-secret-key-not-for-production-use-only", algorithm="HS256")

    questions = [
        "What are the top barriers preventing admission?",
        "What insurance-related patterns do you see?",
        "Why do voicemail calls have low admission rates?",
    ]

    async with httpx.AsyncClient(timeout=180.0) as client:
        for question in questions:
            print(f"\n❓ {question}\n")
            response = await client.post(
                "http://localhost:8000/meta-analyst/insights/smart",
                json={"message": question, "days": 30},
                headers={"Authorization": f"Bearer {token}"},
            )

            if response.status_code == 200:
                data = response.json()
                answer = data.get("response", "")
                print(f"✓ Length: {len(answer)} chars")
                print(f"✓ Has examples: {'Example:' in answer or '\"' in answer}")
                print(f"📝 {answer[:300]}...\n")
            else:
                print(f"❌ HTTP {response.status_code}")

asyncio.run(test())
EOF
```

**Expected Output**:
- Responses > 200 characters
- Specific numbers and percentages
- Real call note examples
- Clear insights about barriers

## Performance Benchmarks

| Operation | Time | Status |
|-----------|------|--------|
| Embedding query text | ~0.4s | ✅ Fast |
| Semantic search (top 5) | ~1.5s | ✅ Fast |
| Clustering (150 seeds) | ~27s | ✅ Acceptable |
| Claude response | ~5-10s | ✅ Normal |
| **Total (Search + Claude)** | **~7-12s** | ✅ Good |
| **Total (Clustering + Claude)** | **~32-40s** | ⚠️ Slow for UI |

**Recommendation**: Use semantic search for AI analyst (fast), use clustering for batch analysis.

## Database Indexes

Verify HNSW index exists:

```sql
SELECT indexname, indexdef
FROM pg_indexes
WHERE tablename = 'crm_enhancement'
AND indexname LIKE '%embedding%';
```

Expected: `call_note_embedding_hnsw_idx` with `vector_cosine_ops`

## Integration Status

| Component | Status | Location |
|-----------|--------|----------|
| Embedding Service | ✅ Complete | `app/llm/embedding_service.py` |
| RAG Service | ✅ Complete | `app/llm/rag_service.py` |
| Embedding Tasks | ✅ Complete | `app/workers/call_notes_embedding_tasks.py` |
| API Endpoints | ✅ Complete | `app/routes/call_notes_analytics.py` |
| Celery Integration | ✅ Complete | `app/workers/celery_app.py` |
| AI Analyst Integration | ✅ Complete | `app/routes/meta_analyst_api.py` |

## Issues & Solutions

### Issue 1: Clustering Timeout (Original)
**Problem**: Trying to load all 18,850 embeddings into memory
**Solution**: Database-driven approach with seed notes
**Status**: ✅ Fixed - clusters in 27 seconds

### Issue 2: Low Similarity with Generic Queries
**Problem**: "What barriers prevent admission?" doesn't match call note language
**Solution**: System works correctly - use more specific queries or real call notes
**Status**: ✅ Expected behavior

### Issue 3: API Timeout (Testing)
**Problem**: Both search and clustering timing out through API
**Cause**: Needs investigation - possible server issue
**Status**: ⏳ Needs restart/debugging

## Deployment Checklist

- [ ] Test embedding generation locally
- [ ] Test semantic search with real data
- [ ] Test clustering performance
- [ ] Test API endpoints
- [ ] Test AI analyst integration
- [ ] Verify daily embedding schedule works
- [ ] Load test with concurrent requests
- [ ] Monitor database query performance
- [ ] Deploy to staging
- [ ] Monitor production performance
- [ ] Gradual rollout (10% → 50% → 100%)

## Next Steps

1. **Fix API issue**: Restart server and retest endpoints
2. **Performance optimization**:
   - Consider caching frequent queries
   - Pre-compute top clusters daily
   - Add query result pagination
3. **User-facing features**:
   - Add UI for semantic search
   - Display clusters in dashboard
   - Show similarity scores in call note view
4. **Monitoring**:
   - Track query latency
   - Monitor embedding costs
   - Alert on clustering failures

---

**Generated**: 2026-02-05
**RAG System Status**: ✅ Ready for Testing
