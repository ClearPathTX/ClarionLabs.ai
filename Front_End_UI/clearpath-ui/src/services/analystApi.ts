/**
 * Agentic AI Analyst API Service
 *
 * Unified API for the tool-use analyst endpoint (/analyst/chat/stream).
 * Claude decides when to fetch data — no platform detection needed.
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'
import type {
  AnalystBlock,
  BlockType,
  DataPointer,
} from '../types/analystBlocks'

export interface ModuleContext {
  module: string
  hints?: string[]
}

export interface AnalystChatRequest {
  message: string
  conversation_history?: Array<{ role: string; content: string }>
  conversation_id?: number
  module_context?: ModuleContext
  /** Row id of a clarion_briefs record. Set when the user reached the
   *  analyst by clicking on a daily brief — backend prepends the brief
   *  body to the system prompt so Clarion expands on it instead of
   *  re-deriving. */
  context_brief_id?: number
  /** Row id of a synth_report_takeaways record. Set when the user
   *  reached the analyst by clicking on an insight or recommended
   *  action — backend prepends the takeaway content to the system
   *  prompt for the same grounding reason. */
  context_takeaway_id?: number
  /** Phase 5 Track A — drill-down grounding. Set when the user clicked
   *  a numeric value in a prior assistant block. Carries the value,
   *  label, source block kind, optional entity id/name, and time
   *  window so the analyst can focus its follow-up on that data point.
   *  Compare-to (Track B2) reuses this by setting compare_to_date_range. */
  context_data_pointer?: DataPointer
  /** Phase 5 Track C2 — recurring-topic deep-link grounding. Set when the
   *  user clicked "Open new thread" on a recurring-topic chip in the
   *  right-rail Knowledge Panel. The id points to the prior conversation
   *  (within the same project) most semantically related to the topic;
   *  the backend pulls that thread's recent turns and composes a "PRIOR
   *  THREAD" addendum so the new thread can build on what was already
   *  discussed. */
  context_thread_id?: number
  /** Phase 6 Track A — anomaly grounding. Set when the user reached the
   *  analyst by clicking an anomaly notification in the sidebar inbox
   *  (or via a `?context_notification_id=N` deep link). The backend
   *  loads the notification's `extra_data` (z-score, before/after values,
   *  band-cross, suggested investigation) and composes a "GROUNDING
   *  ARTIFACT (ANOMALY)" addendum so the analyst grounds its first
   *  response in the same evidence the detector saw. */
  context_notification_id?: number
  /** Phase 7 Track A — template-run grounding. Set when the user reached
   *  the analyst by clicking a "your scheduled report ran" notification
   *  or a recent-runs sidebar row. The backend reads the run's stored
   *  `result_blocks` and grounds the follow-up in those findings — so
   *  the user can drill in without re-running tools. */
  context_template_run_id?: number
  /** Phase 7 Track A — "What changed" view. Both fields must be set
   *  together (or both null). The backend composes a paired-period
   *  directive that uses Phase 5's Compare-to substrate at the response
   *  level — no new BlockType. ISO 8601 strings; the backend parses to
   *  datetime. */
  change_window_start?: string
  change_window_end?: string
}

export interface AnalystDataSummary {
  platforms_queried: string[]
  date_ranges: Array<{ start: string; end: string }>
  platform_summaries: Record<string, Record<string, unknown>>
  tools_executed: string[]
}

export interface AnalystStreamCallbacks {
  /** Called when Claude starts executing a data tool (status: 'fetching' | 'done') */
  onToolCall?: (toolName: string, status?: string, parallel?: boolean) => void
  /** Called with aggregated data summary after tools complete */
  onDataSummary?: (data: AnalystDataSummary) => void
  /** Called for each text chunk of Claude's response */
  onChunk: (text: string) => void
  /** V3 structured block — fully assembled (start+payload merged).
   * Only fires when the server has ANALYST_V3_EMIT_BLOCKS=true. Safe to
   * ignore; the `content` stream still carries Claude's prose. */
  onBlock?: (block: AnalystBlock) => void
  /** Phase 1 Track C — fired once per turn the moment any tool resolves
   *  a date range. Drives the TimeWindowChip under the user message. */
  onTimeWindow?: (start: string, end: string) => void
  /** Fired exactly once as the FIRST SSE event. The backend's mini
   *  classifier looks at the user's message and returns a single short
   *  sentence ("Let me pull your Google Ads data.") that the UI shows
   *  immediately under the assistant avatar — long before tool calls or
   *  the deliberate-reveal phase. Optional — clients that don't render
   *  this can ignore. */
  onIntentLine?: (text: string) => void
  /** Fired once when the backend has finished emitting every block, text
   *  chunk, and chip. Signals to the frontend that it can flip from
   *  "buffering" mode into "deliberate reveal" mode and start the paced
   *  reveal animation. Distinct from `onDone`, which fires immediately
   *  after and releases the isStreaming state. */
  onResponseComplete?: () => void
  /** Called when the stream completes */
  onDone: () => void
  /** Called on error */
  onError?: (message: string) => void
}

class AnalystApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = API_URL
  }

  private getAuthHeaders(): HeadersInit {
    const token = authApi.getToken()
    if (!token) {
      throw new Error('Not authenticated. Please log in.')
    }
    return {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    }
  }

  /**
   * Stream a chat message to the agentic analyst.
   *
   * Claude decides whether to fetch data (via tools) or answer from knowledge.
   * SSE events: tool_call → data_summary → content → done
   */
  async streamChat(
    request: AnalystChatRequest,
    callbacks: AnalystStreamCallbacks,
    signal?: AbortSignal
  ): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/analyst/chat/stream`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to stream analyst response')
    }

    const reader = response.body?.getReader()
    const decoder = new TextDecoder()
    if (!reader) throw new Error('Response body is not readable')

    // In-flight block envelopes keyed by block_id. Assembled from the
    // block_start + block_payload pair and emitted at block_end. This lets the
    // UI render a block as a single unit instead of plumbing three phases.
    const pendingBlocks = new Map<
      string,
      {
        block_type: BlockType
        title: string
        subtitle?: string
        payload?: Record<string, unknown>
      }
    >()

    let buffer = ''
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // SSE lines arrive as "data: {...}\n\n"
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? '' // keep incomplete last line

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const jsonStr = trimmed.slice(5).trim()
        if (!jsonStr) continue

        let event: { type: string; [key: string]: unknown }
        try {
          event = JSON.parse(jsonStr)
        } catch {
          continue
        }

        switch (event.type) {
          case 'tool_call':
            callbacks.onToolCall?.(event.tool as string, event.status as string, event.parallel as boolean)
            break
          case 'data_summary':
            callbacks.onDataSummary?.(event.data as AnalystDataSummary)
            break
          case 'time_window':
            callbacks.onTimeWindow?.(event.start as string, event.end as string)
            break
          case 'content':
            callbacks.onChunk(event.text as string)
            break
          case 'block_start': {
            const id = event.block_id as string
            pendingBlocks.set(id, {
              block_type: event.block_type as BlockType,
              title: (event.title as string) ?? '',
              subtitle: event.subtitle as string | undefined,
            })
            break
          }
          case 'block_payload': {
            const id = event.block_id as string
            const existing = pendingBlocks.get(id)
            if (existing) {
              existing.payload = event.payload as Record<string, unknown>
            }
            break
          }
          case 'block_end': {
            const id = event.block_id as string
            const assembled = pendingBlocks.get(id)
            pendingBlocks.delete(id)
            if (!assembled || !assembled.payload) break
            const block = {
              block_id: id,
              block_type: assembled.block_type,
              title: assembled.title,
              subtitle: assembled.subtitle,
              ...assembled.payload,
            } as unknown as AnalystBlock
            callbacks.onBlock?.(block)
            break
          }
          case 'intent_line':
            callbacks.onIntentLine?.(event.text as string)
            break
          case 'response_complete':
            callbacks.onResponseComplete?.()
            break
          case 'done':
            callbacks.onDone()
            break
          case 'error':
            callbacks.onError?.(event.message as string)
            break
        }
      }
    }
  }
}

// Export singleton instance
export const analystApi = new AnalystApiService()

// Export class for testing
export default AnalystApiService
