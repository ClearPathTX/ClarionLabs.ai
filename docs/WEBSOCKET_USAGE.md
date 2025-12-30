# Real-time Job Status Tracking with WebSockets

The media generation API now supports real-time job status updates using WebSockets.

## Quick Start

### 1. Generate Media
```bash
curl -X POST http://localhost:8000/media/generate \
  -H "Content-Type: application/json" \
  -d '{
    "media_type": "video",
    "prompt": "Serene nature landscape with flowing water",
    "video_length": 10,
    "style_preset": "cinematic",
    "mood_tone": "calm"
  }'
```

Response includes `job_id`:
```json
{
  "id": "media-123",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "video",
  "url": "...",
  "prompt": "...",
  "status": "complete",
  "created_at": "2025-01-10T12:00:00"
}
```

### 2. Monitor Progress with WebSocket

**JavaScript Example:**
```javascript
const jobId = "550e8400-e29b-41d4-a716-446655440000";
const ws = new WebSocket(`ws://localhost:8000/jobs/ws/${jobId}`);

ws.onopen = () => {
  console.log("Connected to job status stream");
  // Optionally send ping to keep connection alive
  setInterval(() => ws.send("ping"), 30000);
};

ws.onmessage = (event) => {
  const message = JSON.parse(event.data);

  if (message.type === "status_update") {
    const status = message.data;
    console.log(`Status: ${status.status}`);
    console.log(`Step: ${status.current_step}`);
    console.log(`Progress: ${status.progress_percent}%`);
    console.log(`Elapsed: ${status.elapsed_seconds}s`);

    // Update UI
    updateProgressBar(status.progress_percent);
    updateStatusText(status.current_step);

    if (status.status === "completed") {
      console.log("Generation complete!");
      displayMedia(status.media_url);
    } else if (status.status === "failed") {
      console.error("Generation failed:", status.error);
      showError(status.error);
    }
  }
};

ws.onerror = (error) => {
  console.error("WebSocket error:", error);
};

ws.onclose = () => {
  console.log("Connection closed");
};
```

**React Hook Example:**
```javascript
import { useEffect, useState } from 'react';

export function useJobStatus(jobId) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [isConnected, setIsConnected] = useState(false);

  useEffect(() => {
    if (!jobId) return;

    const ws = new WebSocket(`ws://localhost:8000/jobs/ws/${jobId}`);

    ws.onopen = () => setIsConnected(true);
    ws.onclose = () => setIsConnected(false);

    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.type === "status_update") {
        setStatus(message.data);
      } else if (message.type === "error") {
        setError(message.message);
      }
    };

    ws.onerror = () => setError("Connection error");

    // Keep connection alive
    const interval = setInterval(() => ws.send("ping"), 30000);

    return () => {
      clearInterval(interval);
      ws.close();
    };
  }, [jobId]);

  return { status, error, isConnected };
}

// Usage in component
function MediaGenerator() {
  const [jobId, setJobId] = useState(null);
  const { status, error } = useJobStatus(jobId);

  const handleGenerate = async (prompt) => {
    const response = await fetch('/media/generate', {
      method: 'POST',
      body: JSON.stringify({ media_type: 'video', prompt }),
    });
    const data = await response.json();
    setJobId(data.job_id);
  };

  return (
    <div>
      <button onClick={() => handleGenerate("nature landscape")}>
        Generate
      </button>
      {status && (
        <>
          <p>Status: {status.status}</p>
          <p>Progress: {status.progress_percent}%</p>
          <div className="progress-bar">
            <div style={{ width: `${status.progress_percent}%` }} />
          </div>
          <p>{status.current_step}</p>
          {status.status === "completed" && (
            <video src={status.media_url} controls />
          )}
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
```

## API Endpoints

### WebSocket
- **`GET ws://localhost:8000/jobs/ws/{job_id}`**
  - Subscribe to real-time job status updates
  - Send `"ping"` periodically to keep connection alive
  - Receives messages with type `"status_update"` or `"error"`

### REST API

#### Get Job Status
```bash
GET /jobs/status/{job_id}
```

Response:
```json
{
  "type": "status_update",
  "data": {
    "id": "job-uuid",
    "status": "generating",
    "current_step": "Generating video with Runway ML...",
    "progress_percent": 45,
    "estimated_duration_seconds": 60,
    "elapsed_seconds": 27,
    "media_type": "video",
    "prompt": "...",
    "error": null,
    "created_at": "2025-01-10T12:00:00",
    "started_at": "2025-01-10T12:00:05",
    "completed_at": null,
    "media_url": null,
    "file_size_bytes": null
  }
}
```

#### Cancel Job
```bash
POST /jobs/cancel/{job_id}
```

Response: Updated job status with status = "cancelled"

#### Get Active Jobs
```bash
GET /jobs/active
```

Response:
```json
{
  "active_jobs": ["job-id-1", "job-id-2", "job-id-3"]
}
```

#### Get User Jobs
```bash
GET /jobs/user-jobs?limit=20
```

Response:
```json
{
  "jobs": [...],
  "total": 5
}
```

## Job Status Lifecycle

```
┌─────────────┐
│   PENDING   │ (Job created, queued)
└──────┬──────┘
       │
┌──────▼─────────────────┐
│ OPTIMIZING_PROMPT      │ (Claude enhancing prompt)
└──────┬──────────────────┘
       │
┌──────▼──────────┐
│   GENERATING    │ (Calling OpenAI/Runway)
└──────┬──────────┘
       │
┌──────▼──────────────┐
│   DOWNLOADING       │ (Fetching generated file)
└──────┬──────────────┘
       │
┌──────▼──────────┐
│   COMPOSITING   │ (Applying overlays)
└──────┬──────────┘
       │
┌──────▼──────────────┐
│   COMPLETED     │ (Success, media_url available)
│   FAILED        │ (Error, check error field)
│   CANCELLED     │ (User cancelled)
└─────────────────┘
```

## Status Fields

- **status**: Current job state (pending, optimizing_prompt, generating, downloading, compositing, completed, failed, cancelled)
- **current_step**: Human-readable description of what's happening
- **progress_percent**: 0-100 progress indicator
- **estimated_duration_seconds**: Initial estimate of total time needed
- **elapsed_seconds**: Actual time spent so far
- **media_url**: URL/path to final media (populated on completion)
- **file_size_bytes**: Size of downloaded file
- **error**: Error message if job failed
- **created_at**: When job was created
- **started_at**: When generation actually started
- **completed_at**: When job finished (success or failure)

## Behavior Notes

- WebSocket connections auto-expire after 60 seconds of inactivity
- Send "ping" every 30 seconds to keep connection alive
- Job data is retained in Redis for 24 hours
- Multiple clients can watch the same job simultaneously
- Generation runs synchronously (returns after completion)
- For parallel multi-job generation, generate multiple requests separately and track with different job_ids

## Error Handling

### WebSocket Disconnection
```javascript
ws.onclose = () => {
  // Fallback to REST API polling
  const statusCheckInterval = setInterval(async () => {
    const response = await fetch(`/jobs/status/${jobId}`);
    const data = await response.json();
    updateUI(data.data);

    if (data.data.status === "completed" || data.data.status === "failed") {
      clearInterval(statusCheckInterval);
    }
  }, 2000);
};
```

### Generation Timeout
If WebSocket closes and job hasn't completed:
1. Check status via REST API
2. If still pending after 10 minutes, job likely timed out
3. Cancel job with `POST /jobs/cancel/{job_id}`
4. Retry generation with same or different prompt
