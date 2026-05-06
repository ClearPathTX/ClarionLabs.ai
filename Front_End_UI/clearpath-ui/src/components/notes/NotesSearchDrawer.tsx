/**
 * Phase 7 Track B4 — NotesSearchDrawer
 *
 * Search panel that swaps in for the message-FTS results when the user
 * activates the "Notes" tab in the sidebar search. Mirrors Phase 3's
 * `SearchResultsPanel` shape so the two feel like one feature.
 *
 * Result rendering policy (per the plan):
 *   The backend `snippet` field carries `<mark>...</mark>` highlights from
 *   `ts_headline`, but DOMPurify isn't a current dependency. To avoid
 *   `dangerouslySetInnerHTML` v1 renders the raw `note_text` (truncated to
 *   ~200 chars) and ignores the highlight markup. This is the contract the
 *   plan called out as acceptable.
 *
 * Deep-link contract:
 *   "View in thread" navigates to `/analyst?conversation_id=<id>` with the
 *   message id forwarded via the existing `onSelectConversation` callback,
 *   which AnalystV3 resolves to a `data-message-id` scroll-into-view (see
 *   ChatStream's `pendingScrollMessageIdRef`). The shape mirrors the
 *   message search in `SearchResultsPanel`.
 */

import { useEffect, useRef, useState } from 'react'
import { Loader2 } from 'lucide-react'
import notesApi, { type NoteSearchHit } from '../../services/notesApi'
import {
  conversationApi,
  type Conversation,
} from '../../services/conversationApi'

const DEBOUNCE_MS = 300
const SEARCH_LIMIT = 20
const SNIPPET_CHARS = 200


export interface NotesSearchDrawerProps {
  /** Bound to the same query the sidebar input owns. */
  query: string
  /** Optional project filter. When unset, searches across all the user's notes. */
  projectId?: number | null
  /** Forwards to AnalystV3.onSelectConversation; mid is the source message. */
  onSelectConversation: (conversationId: number, messageId: number) => void
}


function truncate(s: string, max: number): string {
  if (!s) return ''
  if (s.length <= max) return s
  return s.slice(0, max).trimEnd() + '…'
}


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


export function NotesSearchDrawer({
  query,
  projectId,
  onSelectConversation,
}: NotesSearchDrawerProps) {
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [hits, setHits] = useState<NoteSearchHit[]>([])
  const [titlesByConvId, setTitlesByConvId] = useState<Map<number, string>>(
    new Map()
  )
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Monotonic request token so older inflight responses don't overwrite
  // results from a newer query.
  const requestTokenRef = useRef(0)

  // Lazy-load the conversation list once so we can resolve titles for hits.
  // Cheap (paginated to 200) and matches what the sidebar already loads.
  useEffect(() => {
    let cancelled = false
    conversationApi
      .getConversations({ limit: 200 })
      .then((convs: Conversation[]) => {
        if (cancelled) return
        const next = new Map<number, string>()
        for (const c of convs) {
          next.set(c.id, c.title)
        }
        setTitlesByConvId(next)
      })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.error('NotesSearchDrawer: conversations load failed:', err)
      })
    return () => {
      cancelled = true
    }
  }, [])

  // Debounce the query.
  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedQuery(query.trim())
    }, DEBOUNCE_MS)
    return () => window.clearTimeout(handle)
  }, [query])

  // Run the search when the debounced query changes.
  useEffect(() => {
    if (!debouncedQuery) {
      setHits([])
      setLoading(false)
      setError(null)
      return
    }
    const token = ++requestTokenRef.current
    setLoading(true)
    setError(null)
    notesApi
      .searchNotes({
        q: debouncedQuery,
        projectId: projectId ?? undefined,
        limit: SEARCH_LIMIT,
      })
      .then((rows) => {
        if (token !== requestTokenRef.current) return
        setHits(rows)
        setLoading(false)
      })
      .catch((err) => {
        if (token !== requestTokenRef.current) return
        // eslint-disable-next-line no-console
        console.error('NotesSearchDrawer: search failed:', err)
        setError('Search failed — try again.')
        setHits([])
        setLoading(false)
      })
  }, [debouncedQuery, projectId])

  if (!debouncedQuery) {
    return (
      <div className="cla-search-results">
        <div className="cla-search-empty">
          Start typing to search your notes.
        </div>
      </div>
    )
  }

  if (loading && hits.length === 0) {
    return (
      <div className="cla-search-results">
        <span className="cla-search-loading">
          <Loader2 size={12} className="animate-spin" />
          Searching notes…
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

  if (hits.length === 0) {
    return (
      <div className="cla-search-results">
        <div className="cla-search-empty">
          No notes match — try fewer words.
        </div>
      </div>
    )
  }

  return (
    <div className="cla-search-results" data-testid="notes-search-results">
      {hits.map((hit) => {
        const title =
          titlesByConvId.get(hit.conversation_id) ||
          `Conversation #${hit.conversation_id}`
        const time = formatRelativeShort(hit.created_at)
        const body = truncate(hit.note_text, SNIPPET_CHARS)
        return (
          <button
            key={hit.id}
            type="button"
            className="cla-search-result"
            onClick={() =>
              onSelectConversation(hit.conversation_id, hit.message_id)
            }
            aria-label={`View note in ${title}`}
          >
            <div className="cla-search-result-title">
              <span className="cla-thread-title" title={title}>
                {title}
              </span>
              {time ? (
                <span className="cla-search-result-time">{time}</span>
              ) : null}
            </div>
            <div className="cla-search-snippet">{body}</div>
            <div className="cla-search-result-link">View in thread</div>
          </button>
        )
      })}
    </div>
  )
}

export default NotesSearchDrawer
