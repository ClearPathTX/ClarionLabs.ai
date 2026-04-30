/**
 * Agentic AI Analyst API Service
 *
 * Unified API for the tool-use analyst endpoint (/analyst/chat/stream).
 * Claude decides when to fetch data — no platform detection needed.
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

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
          case 'content':
            callbacks.onChunk(event.text as string)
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
