import { useEffect, useRef, useState } from 'react'
import { Loader2 } from 'lucide-react'
import {
  conversationApi,
  type Message,
} from '../../../services/conversationApi'

export interface SearchResultsPanelProps {
  query: string
  onSelectConversation: (conversationId: number, messageId?: number) => void
}

interface SearchResult {
  message: Message
  conversation: { id: number; title: string }
  snippet?: string
  rank?: number
}

const DEBOUNCE_MS = 250
const MIN_QUERY_LEN = 2
const SEARCH_LIMIT = 20

/** Format a timestamp as a tight relative-ish label (e.g. "5m", "2h", "3d",
 *  "May 1"). Inline so we don't pull in a date lib for two callers. */
function formatRelativeShort(ts?: string): string {
  if (!ts) return ''
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ''
  const diffMs = Date.now() - d.getTime()
  const m = Math.floor(diffMs / 60000)
  if (m < 1) return 'now'
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h`
  const days = Math.floor(h / 24)
  if (days < 7) return `${days}d`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/**
 * Render a backend-supplied snippet that contains `<mark>...</mark>` markers
 * around match terms. We avoid `dangerouslySetInnerHTML` and parse the
 * snippet by splitting on the tag, alternating between plain text and
 * highlighted segments. Anything outside that simple grammar is treated as
 * plain text — the backend never inserts other HTML.
 */
function renderSnippet(snippet: string): React.ReactNode[] {
  if (!snippet) return []
  // Split keeping the delimiters. We split first on </mark>, then within
  // each chunk on <mark> so we can identify the highlighted segments.
  const out: React.ReactNode[] = []
  const parts = snippet.split(/<\/mark>/i)
  parts.forEach((part, i) => {
    const inner = part.split(/<mark>/i)
    if (inner.length === 1) {
      // No <mark> in this chunk — emit as plain text.
      if (inner[0]) out.push(inner[0])
    } else {
      // inner[0] is text before <mark>; inner[1] is text inside <mark>...</mark>.
      if (inner[0]) out.push(inner[0])
      if (inner[1]) out.push(<mark key={`m-${i}`}>{inner[1]}</mark>)
    }
  })
  return out
}

/** Fallback when the backend didn't supply a snippet — slice ~120 chars
 *  centered on the first match (case-insensitive). If no match found,
 *  return the head of the message. */
function buildFallbackSnippet(content: string, query: string): string {
  if (!content) return ''
  const lower = content.toLowerCase()
  const q = query.toLowerCase()
  const idx = q ? lower.indexOf(q) : -1
  const radius = 60
  if (idx === -1) {
    return content.length > 140 ? content.slice(0, 140) + '…' : content
  }
  const start = Math.max(0, idx - radius)
  const end = Math.min(content.length, idx + q.length + radius)
  const prefix = start > 0 ? '…' : ''
  const suffix = end < content.length ? '…' : ''
  return prefix + content.slice(start, end) + suffix
}

export function SearchResultsPanel({
  query,
  onSelectConversation,
}: SearchResultsPanelProps) {
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Monotonic request token so older inflight responses don't overwrite
  // results from a newer query.
  const requestTokenRef = useRef(0)

  // Debounce the incoming `query` prop. Clears the timer on each keystroke
  // and only commits the value after DEBOUNCE_MS of stillness.
  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedQuery(query.trim())
    }, DEBOUNCE_MS)
    return () => window.clearTimeout(handle)
  }, [query])

  // Fire the search whenever the debounced query changes.
  useEffect(() => {
    if (debouncedQuery.length < MIN_QUERY_LEN) {
      setResults([])
      setLoading(false)
      setError(null)
      return
    }
    const token = ++requestTokenRef.current
    setLoading(true)
    setError(null)
    conversationApi
      .searchMessages({ query: debouncedQuery, limit: SEARCH_LIMIT })
      .then((rows) => {
        // Discard stale results — only commit when our token is still latest.
        if (token !== requestTokenRef.current) return
        setResults(rows as SearchResult[])
        setLoading(false)
      })
      .catch((err) => {
        if (token !== requestTokenRef.current) return
        // eslint-disable-next-line no-console
        console.error('SearchResultsPanel search failed:', err)
        setError('Search failed — try again.')
        setResults([])
        setLoading(false)
      })
  }, [debouncedQuery])

  // ── Render states ─────────────────────────────────────────────────────
  if (debouncedQuery.length < MIN_QUERY_LEN) {
    return (
      <div className="cla-search-results">
        <div className="cla-search-empty">Type 2+ characters to search messages</div>
      </div>
    )
  }

  if (loading && results.length === 0) {
    return (
      <div className="cla-search-results">
        <span className="cla-search-loading">
          <Loader2 size={12} className="animate-spin" />
          Searching…
        </span>
      </div>
    )
  }

  if (error) {
    return (
      <div className="cla-search-results">
        <div className="cla-search-error">{error}</div>
      </div>
    )
  }

  if (results.length === 0) {
    return (
      <div className="cla-search-results">
        <div className="cla-search-empty">
          No messages match <code>{debouncedQuery}</code>
        </div>
      </div>
    )
  }

  return (
    <div className="cla-search-results">
      {results.map((r, i) => {
        const conv = r.conversation
        const msg = r.message
        const snippetSource =
          r.snippet && r.snippet.length > 0
            ? r.snippet
            : buildFallbackSnippet(msg.content || '', debouncedQuery)
        const time = formatRelativeShort(msg.created_at)
        const key = msg.id ?? `${conv.id}-${i}`
        return (
          <button
            key={key}
            type="button"
            className="cla-search-result"
            onClick={() => onSelectConversation(conv.id, msg.id)}
          >
            <div className="cla-search-result-title">
              <span className="cla-thread-title" title={conv.title}>
                {conv.title}
              </span>
              {time ? <span className="cla-search-result-time">{time}</span> : null}
            </div>
            <div className="cla-search-snippet">
              {r.snippet
                ? renderSnippet(snippetSource)
                : snippetSource}
            </div>
          </button>
        )
      })}
    </div>
  )
}
