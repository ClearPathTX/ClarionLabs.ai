import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, WifiOff, X } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { analystApi } from '../../services/analystApi'
import {
  conversationApi,
  type Conversation,
  type ConversationDetail,
} from '../../services/conversationApi'
import { projectsApi, type Project, type RecurringTopic } from '../../services/projectsApi'
import type {
  AnalystBlock,
  DataPointer,
  FollowUpChip,
  MessagePart,
} from '../../types/analystBlocks'
import { GlobalNav } from '../../components/navigation/GlobalNav'
import { ProjectSidebar, INBOX_PROJECT_ID } from './ProjectSidebar'
import { ChatStream } from './ChatStream'
import { KnowledgeCanvas, type KnowledgeCanvasHandle } from './KnowledgeCanvas'
import type { AnalystMessage } from './MessageBubble'
import { generateFollowUpChips } from './followUpChips'
import { ToastProvider } from '../../components/ui/Toast'
import { DrillProvider, type DrillDispatcher } from './DrillContext'

import '../../styles/analyst-v3.css'

/** Structured error union surfaced via the composer-banner. Aborts are NOT
 * shown — they're a normal user gesture, not a failure. */
type StreamError =
  | { kind: 'abort' }
  | { kind: 'network'; message: string }
  | { kind: 'server'; message: string }

/** Snapshot of the last submitted turn so Retry / Regenerate can replay it
 * without rebuilding state from scratch. */
interface LastTurn {
  message: string
  conversation_history: Array<{ role: string; content: string }>
  conversation_id?: number
  project_id?: number
  context_brief_id?: number
  context_takeaway_id?: number
  /** Phase 5 Track A — drill-down grounding stash so Retry / Regenerate
   *  replays the same DataPointer the original turn carried. */
  context_data_pointer?: DataPointer
  /** Phase 5 Track C2 — prior-thread grounding stash so Retry / Regenerate
   *  replays the same prior-thread context the seeded turn used. */
  context_thread_id?: number
  /** Phase 6 Track A — anomaly grounding stash. Note that the backend
   *  marks the underlying notification read on the FIRST stream open;
   *  Retry / Regenerate is idempotent on the read flag. */
  context_notification_id?: number
  /** Phase 7 Track A — template-run grounding stash. Set when this turn
   *  arrived from a "your scheduled report ran" notification or a
   *  recent-runs sidebar row. The backend reads the run's stored
   *  result_blocks and grounds the follow-up in those findings. */
  context_template_run_id?: number
  /** Phase 7 Track A — "What changed" view. Both must be set together;
   *  pure prompt-driven, no DB lookup. */
  change_window_start?: string
  change_window_end?: string
}

const SUGGESTION_CHIPS = [
  'How did CPL trend last 14 days?',
  'Which keywords have zero conversions?',
  'Compare Google vs Meta last month',
  'Show me the Salesforce funnel',
]

function newMessageId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function normalizeMessageParts(msg: {
  role: 'user' | 'assistant'
  content: string
  data_summary?: unknown
}): MessagePart[] {
  // Replay path: messages persisted to the DB may carry a data_summary JSON
  // blob alongside markdown content. In V3 we save an ordered `parts` array
  // into data_summary when available; fall back to a single text part.
  const ds = msg.data_summary as
    | { parts?: MessagePart[] }
    | null
    | undefined
  if (ds && Array.isArray(ds.parts) && ds.parts.length > 0) {
    return ds.parts
  }
  return msg.content ? [{ kind: 'text', text: msg.content }] : []
}

/** Shape of the persisted `time_window` JSON column on Message rows. */
function normalizeDateRange(value: unknown):
  | { start: string; end: string }
  | undefined {
  if (!value || typeof value !== 'object') return undefined
  const obj = value as { start?: unknown; end?: unknown }
  if (typeof obj.start === 'string' && typeof obj.end === 'string') {
    return { start: obj.start, end: obj.end }
  }
  return undefined
}

// Collapse-state preference keys. Two booleans persisted to localStorage so
// the user's last layout preference survives reloads. Read once at module
// init via the lazy-state initializer pattern below.
const SIDEBAR_COLLAPSED_KEY = 'analyst.v3.sidebarCollapsed'
const CANVAS_COLLAPSED_KEY = 'analyst.v3.canvasCollapsed'

function readCollapsed(key: string): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.localStorage.getItem(key) === 'true'
  } catch {
    return false
  }
}

function writeCollapsed(key: string, value: boolean): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(key, value ? 'true' : 'false')
  } catch {
    /* swallow — non-fatal */
  }
}

function AnalystV3Surface() {
  const [projects, setProjects] = useState<Project[]>([])
  const [activeProjectId, setActiveProjectId] = useState<number | null>(null)
  const [activeConversationId, setActiveConversationId] = useState<number | null>(null)
  const [conversationTitle, setConversationTitle] = useState<string | null>(null)
  const [currentConversation, setCurrentConversation] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<AnalystMessage[]>([])
  // Per-assistant-message accumulator updated synchronously by the SSE
  // chunk/block callbacks. We CANNOT read `messages` state from inside
  // `onDone` because React batches state updates from event handlers —
  // the latest `content` chunks may not have committed by the time
  // onDone fires, so reading state directly misses them. We also can't
  // read via `setMessages((prev) => ...)` because that updater runs in
  // a future render, not synchronously. The ref pattern sidesteps both:
  // every text/block chunk lands in the ref AT CALLBACK TIME, and
  // onDone reads it immediately. The ref entry is cleared once the
  // message is persisted.
  const assistantStreamPartsRef = useRef<
    Map<string | number, MessagePart[]>
  >(new Map())
  // Guard set so StrictMode's double-invocation of onDone doesn't fire
  // the addMessage POST twice (we've shipped this dedupe bug before).
  const persistedAssistantIdsRef = useRef<Set<string | number>>(new Set())
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [lastError, setLastError] = useState<StreamError | null>(null)
  const [sidebarToken, setSidebarToken] = useState(0)
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() =>
    readCollapsed(SIDEBAR_COLLAPSED_KEY)
  )
  // Phase 10 Track B2 — right-rail auto-collapse on first load.
  // Detect the "never explicitly toggled" case by reading raw localStorage
  // (readCollapsed coerces to a boolean and loses the null signal). When
  // the key is unset we default to collapsed so the rail doesn't eat 15%
  // of horizontal real estate before the user has any active project.
  // First-time users get a tighter chat, and an explicit expand toggles
  // the persistent preference for every reload thereafter.
  const [canvasCollapsed, setCanvasCollapsed] = useState<boolean>(() => {
    if (typeof window === 'undefined') return true
    try {
      const raw = window.localStorage.getItem(CANVAS_COLLAPSED_KEY)
      if (raw === null) return true
    } catch {
      return true
    }
    return readCollapsed(CANVAS_COLLAPSED_KEY)
  })
  const abortRef = useRef<AbortController | null>(null)
  const lastTurnRef = useRef<LastTurn | null>(null)
  // Grounding ids (brief/takeaway row ids) seeded from URL params on mount.
  // Read-and-cleared by the next streamChat call so they apply to ONE turn
  // only — subsequent prompts are ungrounded follow-ups. Stashed into
  // `lastTurnRef` so retry/regenerate replays the same grounding.
  const pendingGroundingRef = useRef<{
    context_brief_id?: number
    context_takeaway_id?: number
    /** Phase 5 Track C2 — prior-thread id from the recurring-topic deep
     *  link. Read-and-cleared by the next handleSend / runStream call so
     *  it applies to ONE turn only. */
    context_thread_id?: number
    /** Phase 6 Track A — anomaly notification id from the sidebar inbox
     *  click. Read-and-cleared the same way; the backend grounds the
     *  first system prompt in the notification's evidence and marks the
     *  row read on stream open. */
    context_notification_id?: number
    /** Phase 7 Track A — template-run id from a recent-runs sidebar
     *  click or "your scheduled report ran" notification. The backend
     *  loads the run's seed_question + result_blocks. */
    context_template_run_id?: number
    /** Phase 7 Track A — "What changed" view. Both timestamps must be
     *  set together; the backend composes a paired-period directive. */
    change_window_start?: string
    change_window_end?: string
  } | null>(null)
  // Phase 3 (Track FE-C) — message-scroll deep-link target. When the user
  // clicks a search-result row, the sidebar passes us the conversation id
  // AND the message id; we stash the message id here so ChatStream can
  // scroll-into-view + flash once it has finished hydrating the messages
  // for that conversation. Single-shot: ChatStream clears the ref after
  // consumption so subsequent re-renders don't re-trigger the scroll.
  const pendingScrollMessageIdRef = useRef<number | null>(null)
  const seededRef = useRef(false)
  const [searchParams, setSearchParams] = useSearchParams()
  // Phase 4 Track C — handle exposed by KnowledgeCanvas so the pin-toast's
  // "View" action can uncollapse the right rail and scroll to the new
  // pinned artifact.
  const canvasRef = useRef<KnowledgeCanvasHandle | null>(null)
  // Phase 5 Track A — drill-down DataPointer staged by a DrillableValue
  // click. Read-and-cleared by the next handleSend / runStream call so it
  // applies to ONE turn only. Mirrors the lifecycle of pendingGroundingRef.
  const pendingDataPointerRef = useRef<DataPointer | null>(null)

  // Persist collapse preferences. Side-effect runs whenever the toggle
  // state changes; the writes are localStorage-only so they're cheap.
  useEffect(() => {
    writeCollapsed(SIDEBAR_COLLAPSED_KEY, sidebarCollapsed)
  }, [sidebarCollapsed])
  useEffect(() => {
    writeCollapsed(CANVAS_COLLAPSED_KEY, canvasCollapsed)
  }, [canvasCollapsed])

  // ── Auto-seed from URL (?q, ?context_brief_id, ?context_takeaway_id, ?context_thread_id, ?context_notification_id, ?context_template_run_id, ?change_window_start, ?change_window_end, ?project_id) ──
  // Pulse cards, SynthReport CTAs, dashboard signal previews, the right-rail
  // recurring-topic deep-link (Phase 5 C2), the anomaly inbox (Phase 6 B1),
  // and the templates / "What changed" surfaces (Phase 7 B1/B2/B3) all route
  // to /analyst with these params. We read them once on mount, stash any
  // grounding ids into a ref so the very next streamChat call attaches them,
  // optionally pre-select the project, then clear the URL (replace, not push)
  // so a refresh doesn't re-fire. The small setTimeout lets the initial
  // render settle before handleSend runs.
  useEffect(() => {
    if (seededRef.current) return
    const q = (searchParams.get('q') || '').trim()
    const briefIdRaw = searchParams.get('context_brief_id')
    const takeawayIdRaw = searchParams.get('context_takeaway_id')
    const threadIdRaw = searchParams.get('context_thread_id')
    const notificationIdRaw = searchParams.get('context_notification_id')
    const templateRunIdRaw = searchParams.get('context_template_run_id')
    const changeWindowStartRaw = searchParams.get('change_window_start')
    const changeWindowEndRaw = searchParams.get('change_window_end')
    const projectIdRaw = searchParams.get('project_id')

    const briefId = briefIdRaw ? Number(briefIdRaw) : NaN
    const takeawayId = takeawayIdRaw ? Number(takeawayIdRaw) : NaN
    const threadId = threadIdRaw ? Number(threadIdRaw) : NaN
    const notificationId = notificationIdRaw ? Number(notificationIdRaw) : NaN
    const templateRunId = templateRunIdRaw ? Number(templateRunIdRaw) : NaN
    const projectId = projectIdRaw ? Number(projectIdRaw) : NaN

    if (!q && !Number.isFinite(projectId)) return
    seededRef.current = true

    if (Number.isFinite(projectId)) {
      setActiveProjectId(projectId)
    }

    if (q) {
      pendingGroundingRef.current = {
        context_brief_id: Number.isFinite(briefId) ? briefId : undefined,
        context_takeaway_id: Number.isFinite(takeawayId) ? takeawayId : undefined,
        context_thread_id: Number.isFinite(threadId) ? threadId : undefined,
        context_notification_id: Number.isFinite(notificationId) ? notificationId : undefined,
        context_template_run_id: Number.isFinite(templateRunId) ? templateRunId : undefined,
        // "What changed" — both must be present and parseable for the backend
        // to splice the WHAT-CHANGED ARTIFACT addendum. The backend is also
        // defensive (silent no-op when only one is set).
        change_window_start: changeWindowStartRaw || undefined,
        change_window_end: changeWindowEndRaw || undefined,
      }
      setTimeout(() => {
        void handleSend(q)
      }, 50)
    }

    setSearchParams({}, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Conversation deep-link from pinned artifact "Open in source thread"
  // (and similar surfaces). Watches `?conversation=N&message=N` on every
  // URL change — unlike the one-shot ?q= seed above, this runs each time
  // the user clicks a deep-link, even when AnalystV3 is already mounted.
  // Idempotent: just sets the conversation id (and message scroll ref);
  // no streaming side-effects.
  useEffect(() => {
    const conversationIdRaw = searchParams.get('conversation')
    const messageIdRaw = searchParams.get('message')
    if (!conversationIdRaw) return
    const conversationId = Number(conversationIdRaw)
    if (!Number.isFinite(conversationId)) return
    const messageId = messageIdRaw ? Number(messageIdRaw) : NaN
    if (Number.isFinite(messageId)) {
      pendingScrollMessageIdRef.current = messageId
    }
    setActiveConversationId(conversationId)
    // Clear so a refresh doesn't re-fire the deep-link.
    const next = new URLSearchParams(searchParams)
    next.delete('conversation')
    next.delete('message')
    setSearchParams(next, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams])

  // Load projects once on mount so the Knowledge canvas can look up the
  // active project (the sidebar fetches its own copy for rendering).
  useEffect(() => {
    let cancelled = false
    projectsApi
      .list()
      .then((list) => {
        if (!cancelled) setProjects(list)
      })
      .catch(() => {
        /* ignore — sidebar surfaces its own errors */
      })
    return () => {
      cancelled = true
    }
  }, [sidebarToken])

  // Listen for pin-success broadcasts from PinButton anywhere in the
  // tree and bump the sidebar token so the KnowledgeCanvas re-fetches.
  // Without this the new pin only shows after a full page reload.
  useEffect(() => {
    const onPinned = () => setSidebarToken((t) => t + 1)
    window.addEventListener('clarion:artifact-pinned', onPinned)
    return () =>
      window.removeEventListener('clarion:artifact-pinned', onPinned)
  }, [])

  const activeProject: Project | null = useMemo(() => {
    if (activeProjectId == null || activeProjectId === INBOX_PROJECT_ID) return null
    return projects.find((p) => p.id === activeProjectId) ?? null
  }, [projects, activeProjectId])

  // Load messages when the active conversation changes.
  useEffect(() => {
    if (activeConversationId == null) {
      setMessages([])
      setConversationTitle(null)
      setCurrentConversation(null)
      return
    }
    // CRITICAL: do NOT reload-from-DB while a stream is in flight.
    // handleSend creates a brand-new conversation mid-stream and then
    // calls setActiveConversationId(created.id) — which fires this
    // effect. Without the guard, this overwrites the in-memory
    // streaming `messages` array with restored-from-DB copies that have
    // DIFFERENT ids, orphaning the streaming assistant message. The
    // deliberate-reveal animator then can't find the message it's
    // supposed to drain. Skip the reload while streaming; the
    // post-stream `onDone` persists the final message so the next
    // navigation to this conversation will rehydrate correctly.
    if (isStreaming) return
    let cancelled = false
    conversationApi
      .getConversation(activeConversationId)
      .then((conv: ConversationDetail) => {
        if (cancelled) return
        setConversationTitle(conv.title)
        // Strip messages to land a `Conversation` record (header pin button reads is_pinned).
        const { messages: _msgs, ...meta } = conv
        void _msgs
        setCurrentConversation(meta as Conversation)
        // Phase 1 Track C — `time_window` is persisted on the
        // assistant message (since the date range is resolved by the
        // analyst at tool-call time), but the chip renders under the
        // preceding user message. Walk pairs and propagate the range
        // backward so the chip survives a page refresh.
        const restored = conv.messages.map((m) => ({
          id: m.id ?? newMessageId('msg'),
          role: m.role,
          parts: normalizeMessageParts(m),
          error: m.error,
          timestamp: m.created_at,
          dateRange: normalizeDateRange(
            (m as { time_window?: unknown }).time_window
          ),
        }))
        for (let i = 0; i < restored.length; i++) {
          const cur = restored[i]
          if (cur.role !== 'assistant' || !cur.dateRange) continue
          for (let j = i - 1; j >= 0; j--) {
            if (restored[j].role === 'user') {
              if (!restored[j].dateRange) {
                restored[j] = { ...restored[j], dateRange: cur.dateRange }
              }
              break
            }
          }
        }
        setMessages(restored)
      })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.error('Load conversation failed:', err)
      })
    return () => {
      cancelled = true
    }
  }, [activeConversationId])

  /** Refetch the active conversation's metadata after a PATCH (pin / unpin / etc.). */
  const refreshCurrentConversation = useCallback(() => {
    if (activeConversationId == null) return
    conversationApi
      .getConversation(activeConversationId)
      .then((conv) => {
        const { messages: _m, ...meta } = conv
        void _m
        setCurrentConversation(meta as Conversation)
      })
      .catch(() => {
        /* best-effort */
      })
    setSidebarToken((t) => t + 1)
  }, [activeConversationId])

  const onSelectProject = useCallback((projectId: number | null) => {
    setActiveProjectId(projectId)
    setActiveConversationId(null)
    setMessages([])
    setConversationTitle(null)
  }, [])

  const onSelectConversation = useCallback(
    (conversationId: number | null, messageId?: number) => {
      // Search-result rows pass a target messageId. Stash it so ChatStream
      // can scroll-into-view + flash after the conversation hydrates.
      if (messageId != null) {
        pendingScrollMessageIdRef.current = messageId
      }
      setActiveConversationId(conversationId)
    },
    []
  )

  const onNewThread = useCallback(() => {
    setActiveConversationId(null)
    setConversationTitle(null)
    setMessages([])
  }, [])

  /**
   * Append a text chunk to the assistant message's REVEAL QUEUE.
   *
   * During an in-flight stream, text chunks arriving from the SSE
   * `content` event are buffered in `revealQueue` rather than pushed
   * straight into `parts`. The deliberate-reveal animator (triggered by
   * `response_complete`) is the only thing that drains the queue into
   * `parts` — that's how we control the pacing.
   *
   * Critically, each streamed text chunk is kept as a SEPARATE queue
   * entry (no coalescing here). The animator ticks once per entry with
   * a short gap (~15ms), which gives the user the "typewriter" feel
   * even though the chunks were already received in bulk. Coalescing
   * happens at reveal time so the rendered DOM stays one <ReactMarkdown>
   * node per prose blob.
   *
   * If the stream has already finished revealing (no queue, or the
   * caller is appending after onDone — e.g. legacy code paths), fall
   * back to writing directly into `parts` so the message still updates.
   */
  const appendAssistantText = (assistantId: string | number, chunk: string) => {
    // Sync-side accumulator: always push the chunk into the ref so
    // onDone can read the FULL stream regardless of React's render
    // timing. See `assistantStreamPartsRef` declaration above.
    const live = assistantStreamPartsRef.current.get(assistantId) ?? []
    assistantStreamPartsRef.current.set(assistantId, [
      ...live,
      { kind: 'text', text: chunk },
    ])

    setMessages((prev) =>
      prev.map((msg) => {
        if (msg.id !== assistantId) return msg
        // Buffering mode: queue is initialized (even if empty).
        if (msg.revealQueue !== undefined) {
          return {
            ...msg,
            revealQueue: [...msg.revealQueue, { kind: 'text', text: chunk }],
            toolsStatus: null,
          }
        }
        // Fallback: legacy path, write directly to parts.
        const parts = [...msg.parts]
        const last = parts[parts.length - 1]
        if (last && last.kind === 'text') {
          parts[parts.length - 1] = { kind: 'text', text: last.text + chunk }
        } else {
          parts.push({ kind: 'text', text: chunk })
        }
        return { ...msg, parts, toolsStatus: null }
      })
    )
  }

  const appendAssistantBlock = (assistantId: string | number, block: AnalystBlock) => {
    // Sync-side accumulator (see assistantStreamPartsRef declaration).
    const live = assistantStreamPartsRef.current.get(assistantId) ?? []
    assistantStreamPartsRef.current.set(assistantId, [
      ...live,
      { kind: 'block', block },
    ])

    setMessages((prev) =>
      prev.map((msg) => {
        if (msg.id !== assistantId) return msg
        if (msg.revealQueue !== undefined) {
          return {
            ...msg,
            revealQueue: [...msg.revealQueue, { kind: 'block', block }],
            toolsStatus: null,
          }
        }
        return {
          ...msg,
          parts: [...msg.parts, { kind: 'block', block }],
          toolsStatus: null,
        }
      })
    )
  }

  /** Set the intent-line text on the assistant message. Wired to the
   *  backend's `intent_line` SSE event which fires immediately on stream
   *  open (before any tool calls). The line stays visible for the life
   *  of the message — it's not part of the deliberate-reveal queue. */
  const setAssistantIntentLine = (assistantId: string | number, text: string) => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === assistantId ? { ...msg, intentLine: text } : msg
      )
    )
  }

  /**
   * Deliberate-reveal animator.
   *
   * Drains the message's `revealQueue` into `parts` one entry at a time
   * with paced timing so the response builds top-down at a comfortable
   * reading speed. Conversational blocks (opener / bridge / outro) get
   * a longer pause after they're revealed so the typewriter inside the
   * <ConversationalBlockView> has time to finish before the next block
   * crashes in.
   *
   * Called from `onResponseComplete` — the backend tells us "all blocks
   * + text are buffered on your side now, play it back."
   */
  const startDeliberateReveal = (assistantId: string | number) => {
    const REVEAL_BASE_MS = 280  // gap between non-conversational blocks
    const REVEAL_CONVERSATIONAL_MS = 700  // gap after opener/bridge/outro
    const REVEAL_TAKEAWAYS_MS = 500  // gap after the verdict slab
    // Tight gap between streamed prose chunks. Each chunk is appended
    // to the previous text part (coalesced at reveal time) so the user
    // sees a single growing paragraph rather than dozens of separate
    // markdown blocks. 15ms keeps a typewriter feel without dragging.
    const REVEAL_TEXT_MS = 15

    const tick = () => {
      setMessages((cur) => {
        const m = cur.find((x) => x.id === assistantId)
        if (!m) return cur
        const remaining = m.revealQueue ?? []
        if (remaining.length === 0) {
          return cur.map((x) =>
            x.id === assistantId ? { ...x, revealQueue: undefined } : x
          )
        }
        const [next, ...rest] = remaining
        // Coalesce consecutive text chunks so the prose body doesn't
        // fragment into many tiny <ReactMarkdown> blocks.
        const parts = [...m.parts]
        const last = parts[parts.length - 1]
        if (next.kind === 'text' && last && last.kind === 'text') {
          parts[parts.length - 1] = {
            kind: 'text',
            text: last.text + next.text,
          }
        } else {
          parts.push(next)
        }
        // Pick the delay for the NEXT tick based on what we just revealed.
        let delayMs: number = REVEAL_BASE_MS
        if (next.kind === 'block') {
          const t = next.block.block_type
          if (
            t === 'conversational_opener' ||
            t === 'conversational_bridge' ||
            t === 'conversational_outro'
          ) {
            delayMs = REVEAL_CONVERSATIONAL_MS
          } else if (t === 'takeaways') {
            delayMs = REVEAL_TAKEAWAYS_MS
          }
        } else if (next.kind === 'text') {
          delayMs = REVEAL_TEXT_MS
        }
        if (rest.length > 0) {
          window.setTimeout(tick, delayMs)
        }
        return cur.map((x) =>
          x.id === assistantId
            ? { ...x, parts, revealQueue: rest }
            : x
        )
      })
    }
    // First tick fires on the next event-loop turn so React commits
    // the response_complete state before we mutate the queue.
    window.setTimeout(tick, 0)
  }

  const setAssistantTools = (assistantId: string | number, status: string | null) => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === assistantId ? { ...msg, toolsStatus: status } : msg
      )
    )
  }

  /** Phase 1 Track C — record a tool phase transition on an assistant
   *  message. `executing` appends a new active phase (or keeps the
   *  existing one if the same tool is already pending). `done` flips
   *  the matching phase's `done` flag to true. Falls back to mutating
   *  the legacy `toolsStatus` so the strip stays in sync if anything
   *  reads it. */
  const recordToolPhase = (
    assistantId: string | number,
    tool: string,
    status: 'executing' | 'done'
  ) => {
    setMessages((prev) =>
      prev.map((msg) => {
        if (msg.id !== assistantId) return msg
        const phases = msg.toolPhases ? [...msg.toolPhases] : []
        if (status === 'executing') {
          const idx = phases.findIndex((p) => p.tool === tool && !p.done)
          if (idx === -1) phases.push({ tool, done: false })
        } else {
          const idx = phases.findIndex((p) => p.tool === tool && !p.done)
          if (idx >= 0) phases[idx] = { ...phases[idx], done: true }
          else phases.push({ tool, done: true })
        }
        return {
          ...msg,
          toolPhases: phases,
          // Clear the legacy strip — the new chip subsumes it.
          toolsStatus: null,
        }
      })
    )
  }

  /** Flip the assistant message into "Analyzing..." mode after all tool
   *  fetches resolve and the LLM begins streaming text. */
  const setAssistantAnalyzing = (
    assistantId: string | number,
    analyzing: boolean
  ) => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === assistantId
          ? { ...msg, analyzing, toolsStatus: null }
          : msg
      )
    )
  }

  /** Attach the resolved `time_window` to the most-recent user message
   *  so the TimeWindowChip can render under it. We walk the array
   *  backwards because the user message immediately precedes the
   *  in-flight assistant shell. */
  const attachUserDateRange = (
    assistantId: string | number,
    range: { start: string; end: string }
  ) => {
    setMessages((prev) => {
      const idx = prev.findIndex((m) => m.id === assistantId)
      if (idx === -1) return prev
      // Find the user message immediately before the assistant.
      let userIdx = -1
      for (let i = idx - 1; i >= 0; i--) {
        if (prev[i].role === 'user') {
          userIdx = i
          break
        }
      }
      if (userIdx === -1) return prev
      const next = [...prev]
      next[userIdx] = { ...next[userIdx], dateRange: range }
      return next
    })
  }

  /**
   * Run a stream against the analyst endpoint. Shared by `handleSend` (new
   * turn) and `regenerateLastTurn` (replay) — the only difference is whether
   * we append fresh user/assistant messages or reuse an existing assistant
   * shell. `contextBriefId`/`contextTakeawayId` are optional grounding ids
   * forwarded into the request body for one turn only.
   */
  const runStream = useCallback(
    async (params: {
      assistantId: string
      userText: string
      conversationHistory: Array<{ role: string; content: string }>
      conversationId?: number
      contextBriefId?: number
      contextTakeawayId?: number
      /** Phase 5 Track A — drill-down grounding. Set when this turn was
       *  triggered by the user clicking a numeric value in a prior block.
       *  Carried into the request body as `context_data_pointer`. */
      contextDataPointer?: DataPointer
      /** Phase 5 Track C2 — prior-thread grounding. Set when this turn
       *  arrived from the recurring-topic deep-link UI. Carried into the
       *  request body as `context_thread_id`. */
      contextThreadId?: number
      /** Phase 6 Track A — anomaly grounding. Set when this turn arrived
       *  from the sidebar anomaly-inbox click. Carried into the request
       *  body as `context_notification_id`; the backend marks the row
       *  read on stream open. */
      contextNotificationId?: number
      /** Phase 7 Track A — template-run grounding. Set when this turn
       *  arrived from a "your scheduled report ran" notification or a
       *  recent-runs sidebar click. */
      contextTemplateRunId?: number
      /** Phase 7 Track A — "What changed" view. Both must be set together
       *  (both or neither). Pure prompt-driven on the backend. */
      changeWindowStart?: string
      changeWindowEnd?: string
    }) => {
      const {
        assistantId,
        userText,
        conversationHistory,
        conversationId,
        contextBriefId,
        contextTakeawayId,
        contextDataPointer,
        contextThreadId,
        contextNotificationId,
        contextTemplateRunId,
        changeWindowStart,
        changeWindowEnd,
      } = params
      const abort = new AbortController()
      abortRef.current = abort
      setLastError(null)

      try {
        // Capture the resolved time-window for the user message AND so we
        // can persist it to Message.time_window when the assistant turn
        // saves. Holds null until the first tool resolves a date range.
        let resolvedRange: { start: string; end: string } | null = null

        await analystApi.streamChat(
          {
            message: userText,
            conversation_history: conversationHistory,
            conversation_id: conversationId,
            context_brief_id: contextBriefId,
            context_takeaway_id: contextTakeawayId,
            context_data_pointer: contextDataPointer,
            context_thread_id: contextThreadId,
            context_notification_id: contextNotificationId,
            context_template_run_id: contextTemplateRunId,
            change_window_start: changeWindowStart,
            change_window_end: changeWindowEnd,
          },
          {
            onToolCall: (toolName, status) => {
              if (status === 'executing') {
                recordToolPhase(assistantId, toolName, 'executing')
              } else if (status === 'done') {
                recordToolPhase(assistantId, toolName, 'done')
                setAssistantAnalyzing(assistantId, true)
              }
            },
            onDataSummary: () => {
              /* Data summary also arrives as a block; ignore legacy event. */
            },
            onTimeWindow: (start, end) => {
              resolvedRange = { start, end }
              attachUserDateRange(assistantId, { start, end })
            },
            onIntentLine: (text) => {
              setAssistantIntentLine(assistantId, text)
            },
            onResponseComplete: () => {
              startDeliberateReveal(assistantId)
            },
            onChunk: (text) => {
              // First text chunk implies fetches are done — stay in
              // analyzing mode until onDone clears it.
              setAssistantAnalyzing(assistantId, true)
              appendAssistantText(assistantId, text)
            },
            onBlock: (block) => {
              appendAssistantBlock(assistantId, block)
            },
            onDone: () => {
              setIsStreaming(false)
              setAssistantAnalyzing(assistantId, false)
              setAssistantTools(assistantId, null)
              abortRef.current = null

              // StrictMode (dev) can re-run this callback. Persist
              // exactly once per assistantId.
              if (persistedAssistantIdsRef.current.has(assistantId)) return
              persistedAssistantIdsRef.current.add(assistantId)

              // Read the full ordered stream from the ref we've been
              // pushing into synchronously during the stream. This is
              // the AUTHORITATIVE source for persistence because:
              //   1. React state updates from SSE handlers are batched —
              //      reading `messages` state directly from inside
              //      onDone misses the most recent chunks.
              //   2. setMessages((prev) => ...) updaters run in a
              //      future render, not synchronously — we can't grab
              //      `prev` into a local var here.
              // The ref is populated alongside every setMessages call
              // in appendAssistantText / appendAssistantBlock.
              const allParts: MessagePart[] =
                assistantStreamPartsRef.current.get(assistantId) ?? []
              assistantStreamPartsRef.current.delete(assistantId)
              const body = allParts
                .filter((p) => p.kind === 'text')
                .map((p) => (p as { kind: 'text'; text: string }).text)
                .join('')

              if (conversationId != null) {
                // Phase 1 Track C — collect any per-block confidence
                // reasoning so the chip survives a page refresh.
                const reasoningMap: Record<string, string> = {}
                for (const part of allParts) {
                  if (part.kind !== 'block') continue
                  const blk = part.block as
                    | (AnalystBlock & {
                        confidence_reasoning?: string
                        items?: Array<{
                          label: string
                          confidence_reasoning?: string
                        }>
                      })
                  if (blk.confidence_reasoning) {
                    reasoningMap[blk.block_id] = blk.confidence_reasoning
                  }
                  // KPI items also carry per-item reasoning; store under
                  // a `${block_id}:${label}` composite key so the chip
                  // can be looked up on rehydrate (out of scope for
                  // Phase 1 — we just persist for future use).
                  if (Array.isArray(blk.items)) {
                    for (const item of blk.items) {
                      if (item.confidence_reasoning) {
                        reasoningMap[
                          `${blk.block_id}:${item.label}`
                        ] = item.confidence_reasoning
                      }
                    }
                  }
                }

                conversationApi
                  .addMessage(conversationId, {
                    role: 'assistant',
                    content: body,
                    data_summary: { parts: allParts },
                    time_window: resolvedRange ?? undefined,
                    confidence_reasoning:
                      Object.keys(reasoningMap).length > 0
                        ? reasoningMap
                        : undefined,
                  })
                  .catch(() => {
                    /* best-effort */
                  })
              }

              const chips = generateFollowUpChips(body, userText)
              if (chips.length > 0) {
                setMessages((prev) =>
                  prev.map((m) =>
                    m.id === assistantId ? { ...m, followUpChips: chips } : m
                  )
                )
              }
            },
            onError: (errMsg) => {
              // Server-emitted SSE error event. Leave the partial bubble
              // intact — surface the failure in the composer banner.
              setLastError({ kind: 'server', message: errMsg })
              setAssistantAnalyzing(assistantId, false)
              setAssistantTools(assistantId, null)
              setIsStreaming(false)
              abortRef.current = null
            },
          },
          abort.signal
        )
      } catch (err) {
        const name = (err as { name?: string }).name
        if (name === 'AbortError') {
          // User-initiated stop — silent. Drop the spinner, keep partial output.
          setLastError({ kind: 'abort' })
          setIsStreaming(false)
          setAssistantTools(assistantId, null)
          abortRef.current = null
          return
        }
        // eslint-disable-next-line no-console
        console.error('Stream failed:', err)
        const message = (err as Error).message ?? 'Unknown error'
        const isNetwork = err instanceof TypeError
        setLastError(
          isNetwork ? { kind: 'network', message } : { kind: 'server', message }
        )
        setAssistantTools(assistantId, null)
        setIsStreaming(false)
        abortRef.current = null
      }
    },
    []
  )

  const handleSend = useCallback(async (messageOverride?: string) => {
    // messageOverride lets the URL-param auto-seed effect bypass the
    // controlled input state (which hasn't flushed by the time the effect
    // fires). The Composer's onSend continues to call this with no args.
    const trimmed = (messageOverride ?? input).trim()
    if (!trimmed || isStreaming) return

    const userMsg: AnalystMessage = {
      id: newMessageId('user'),
      role: 'user',
      parts: [{ kind: 'text', text: trimmed }],
      timestamp: new Date().toISOString(),
    }
    const assistantMsg: AnalystMessage = {
      id: newMessageId('asst'),
      role: 'assistant',
      parts: [],
      revealQueue: [],
      timestamp: new Date().toISOString(),
      toolPhases: [],
      analyzing: false,
      toolsStatus: 'Thinking…',
    }
    setMessages((prev) => [...prev, userMsg, assistantMsg])
    setInput('')
    setIsStreaming(true)
    setLastError(null)

    // Ensure a conversation exists before streaming so that project_context
    // and persistence work end-to-end.
    let convId = activeConversationId
    try {
      if (convId == null) {
        const title = trimmed.length > 60 ? trimmed.slice(0, 57) + '…' : trimmed
        const projectToAttach =
          activeProjectId != null && activeProjectId !== INBOX_PROJECT_ID
            ? activeProjectId
            : undefined
        const created = await conversationApi.createConversation({
          title,
          project_id: projectToAttach,
          messages: [{ role: 'user', content: trimmed }],
        })
        convId = created.id
        setActiveConversationId(created.id)
        setConversationTitle(created.title)
        setSidebarToken((t) => t + 1)
      } else {
        await conversationApi.addMessage(convId, {
          role: 'user',
          content: trimmed,
        })
      }
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Persist user message failed:', err)
      // Continue streaming anyway — persistence is best-effort.
    }

    const conversationHistory = messages
      .slice(-10)
      .flatMap<{ role: string; content: string }>((m) => {
        const text = m.parts
          .filter((p) => p.kind === 'text')
          .map((p) => (p as { kind: 'text'; text: string }).text)
          .join('\n')
        if (!text) return []
        return [{ role: m.role, content: text }]
      })

    // One-shot grounding: read-and-clear so only this turn carries the IDs.
    // Stashed into `lastTurnRef` below so retry/regenerate replays the same
    // grounding when the seeded turn fails or the user asks for another take.
    const grounding = pendingGroundingRef.current ?? {}
    pendingGroundingRef.current = null

    // Phase 5 Track A — same single-shot pattern for the drill-down
    // DataPointer staged by a DrillableValue click.
    const dataPointer = pendingDataPointerRef.current ?? undefined
    pendingDataPointerRef.current = null

    // Snapshot the turn so Retry / Regenerate can replay it verbatim.
    lastTurnRef.current = {
      message: trimmed,
      conversation_history: conversationHistory,
      conversation_id: convId ?? undefined,
      project_id:
        activeProjectId != null && activeProjectId !== INBOX_PROJECT_ID
          ? activeProjectId
          : undefined,
      context_brief_id: grounding.context_brief_id,
      context_takeaway_id: grounding.context_takeaway_id,
      context_data_pointer: dataPointer,
      context_thread_id: grounding.context_thread_id,
      context_notification_id: grounding.context_notification_id,
      context_template_run_id: grounding.context_template_run_id,
      change_window_start: grounding.change_window_start,
      change_window_end: grounding.change_window_end,
    }

    await runStream({
      assistantId: assistantMsg.id as string,
      userText: trimmed,
      conversationHistory,
      conversationId: convId ?? undefined,
      contextBriefId: grounding.context_brief_id,
      contextTakeawayId: grounding.context_takeaway_id,
      contextDataPointer: dataPointer,
      contextThreadId: grounding.context_thread_id,
      contextNotificationId: grounding.context_notification_id,
      contextTemplateRunId: grounding.context_template_run_id,
      changeWindowStart: grounding.change_window_start,
      changeWindowEnd: grounding.change_window_end,
    })
  }, [input, isStreaming, messages, activeConversationId, activeProjectId, runStream])

  /**
   * Replay the last submitted turn — used by both the composer-banner Retry
   * button and the per-message Regenerate action. We append a fresh
   * assistant shell (instead of mutating the previous one) so the user can
   * still see what failed alongside what came back.
   */
  const regenerateLastTurn = useCallback(async () => {
    const turn = lastTurnRef.current
    if (!turn || isStreaming) return

    const assistantMsg: AnalystMessage = {
      id: newMessageId('asst'),
      role: 'assistant',
      parts: [],
      revealQueue: [],
      timestamp: new Date().toISOString(),
      toolPhases: [],
      analyzing: false,
      toolsStatus: 'Thinking…',
    }
    setMessages((prev) => [...prev, assistantMsg])
    setIsStreaming(true)
    setLastError(null)

    await runStream({
      assistantId: assistantMsg.id as string,
      userText: turn.message,
      conversationHistory: turn.conversation_history,
      conversationId: turn.conversation_id,
      contextBriefId: turn.context_brief_id,
      contextTakeawayId: turn.context_takeaway_id,
      contextDataPointer: turn.context_data_pointer,
      contextThreadId: turn.context_thread_id,
      contextNotificationId: turn.context_notification_id,
      contextTemplateRunId: turn.context_template_run_id,
      changeWindowStart: turn.change_window_start,
      changeWindowEnd: turn.change_window_end,
    })
  }, [isStreaming, runStream])

  /**
   * Per-message regenerate. Trim the messages array back to (and excluding)
   * the assistant message being replaced, then re-fire `runStream` with the
   * preceding user message as the prompt.
   */
  const handleRegenerateMessage = useCallback(
    async (messageId: string | number) => {
      if (isStreaming) return

      const idx = messages.findIndex((m) => m.id === messageId)
      if (idx === -1) return
      // Find the immediately-preceding user message (the prompt that produced
      // this assistant turn).
      let userIdx = -1
      for (let i = idx - 1; i >= 0; i--) {
        if (messages[i].role === 'user') {
          userIdx = i
          break
        }
      }
      if (userIdx === -1) return
      const userMsg = messages[userIdx]
      const userText = userMsg.parts
        .filter((p) => p.kind === 'text')
        .map((p) => (p as { kind: 'text'; text: string }).text)
        .join('\n')
        .trim()
      if (!userText) return

      // Trim everything after the user message (drops the failed assistant
      // turn + anything below it) and append a fresh assistant shell.
      const trimmed = messages.slice(0, userIdx + 1)
      const assistantMsg: AnalystMessage = {
        id: newMessageId('asst'),
        role: 'assistant',
        parts: [],
        revealQueue: [],
        timestamp: new Date().toISOString(),
        toolsStatus: 'Thinking…',
      }
      setMessages([...trimmed, assistantMsg])
      setIsStreaming(true)
      setLastError(null)

      // Build conversation_history from messages BEFORE the user prompt.
      const history = trimmed
        .slice(0, userIdx)
        .slice(-10)
        .flatMap<{ role: string; content: string }>((m) => {
          const text = m.parts
            .filter((p) => p.kind === 'text')
            .map((p) => (p as { kind: 'text'; text: string }).text)
            .join('\n')
          if (!text) return []
          return [{ role: m.role, content: text }]
        })

      lastTurnRef.current = {
        message: userText,
        conversation_history: history,
        conversation_id: activeConversationId ?? undefined,
      }

      await runStream({
        assistantId: assistantMsg.id as string,
        userText,
        conversationHistory: history,
        conversationId: activeConversationId ?? undefined,
      })
    },
    [isStreaming, messages, activeConversationId, runStream]
  )

  const handleStop = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
  }, [])

  /**
   * Phase 1 Track C — adjust the time window on a previous user message.
   * Replaces everything after that user message with a fresh assistant
   * shell and re-runs the stream. The user message is rewritten with
   * the new dateRange so the chip immediately reflects the request.
   *
   * The new range is appended to the message text as a hint to Claude —
   * the analyst's tools accept `start_date` / `end_date` per call but
   * the LLM picks them via tool inputs, so the surest way to nudge it
   * is in the prompt itself.
   */
  const handleChangeTimeWindow = useCallback(
    async (
      messageId: string | number,
      start: string,
      end: string
    ) => {
      if (isStreaming) return
      const idx = messages.findIndex((m) => m.id === messageId)
      if (idx === -1) return
      const userMsg = messages[idx]
      if (userMsg.role !== 'user') return

      const baseText = userMsg.parts
        .filter((p) => p.kind === 'text')
        .map((p) => (p as { kind: 'text'; text: string }).text)
        .join('\n')
        .trim()
      if (!baseText) return

      const promptText = `${baseText}\n\n(Use the date range ${start} to ${end} for this analysis.)`

      // Rewrite the user message with the adjusted dateRange chip and
      // drop everything after it.
      const trimmed = messages.slice(0, idx + 1).map((m, i) =>
        i === idx ? { ...m, dateRange: { start, end } } : m
      )
      const assistantMsg: AnalystMessage = {
        id: newMessageId('asst'),
        role: 'assistant',
        parts: [],
        revealQueue: [],
        timestamp: new Date().toISOString(),
        toolPhases: [],
        analyzing: false,
        toolsStatus: 'Thinking…',
      }
      setMessages([...trimmed, assistantMsg])
      setIsStreaming(true)
      setLastError(null)

      const history = trimmed
        .slice(0, idx)
        .slice(-10)
        .flatMap<{ role: string; content: string }>((m) => {
          const text = m.parts
            .filter((p) => p.kind === 'text')
            .map((p) => (p as { kind: 'text'; text: string }).text)
            .join('\n')
          if (!text) return []
          return [{ role: m.role, content: text }]
        })

      lastTurnRef.current = {
        message: promptText,
        conversation_history: history,
        conversation_id: activeConversationId ?? undefined,
      }

      await runStream({
        assistantId: assistantMsg.id as string,
        userText: promptText,
        conversationHistory: history,
        conversationId: activeConversationId ?? undefined,
      })
    },
    [isStreaming, messages, activeConversationId, runStream]
  )

  const handleChipClick = (chip: string) => {
    setInput(chip)
  }

  /**
   * Phase 5 Track C1 — handler for backend-emitted typed follow-up chips
   * (FollowUpChip). Two paths:
   *
   *   1. Pointer-carrying chip (`context_data_pointer` set): stash the
   *      pointer in `pendingDataPointerRef` so the next runStream picks
   *      it up — same single-shot lifecycle as DrillableValue clicks.
   *      The composer is seeded with `prefilled_query`; if the chip's
   *      `auto_submit` flag is true (backend default), fire handleSend
   *      immediately with the prefilled text.
   *
   *   2. Plain chip (no pointer): seed the composer with `prefilled_query`
   *      and auto-submit per the chip's flag. The legacy heuristic chips
   *      arrive at this surface as raw strings via the existing
   *      `onChipClick` path — they never call this handler.
   *
   * Both paths route through `handleSend(prefilled_query)` so the same
   * persistence + tool execution lifecycle runs for chip-driven turns.
   */
  const handleTypedChipClick = useCallback(
    (chip: FollowUpChip) => {
      if (chip.context_data_pointer) {
        pendingDataPointerRef.current = chip.context_data_pointer
      }
      setInput(chip.prefilled_query)
      if (chip.auto_submit) {
        void handleSend(chip.prefilled_query)
      }
    },
    [handleSend]
  )

  /**
   * Phase 5 Track A — drill dispatcher consumed by every `<DrillableValue>`
   * in the block tree via `<DrillProvider>`. Two modes:
   *
   *   'submit' — user clicked the value itself. Build a focused
   *              follow-up message, stash the DataPointer in
   *              `pendingDataPointerRef` (so the next handleSend picks
   *              it up), and fire handleSend immediately.
   *   'seed'   — user clicked the `?` affordance. Stash the pointer +
   *              pre-fill the composer, but don't submit. The user
   *              edits the question and hits Enter, which routes
   *              through handleSend like a normal turn — the pointer
   *              still rides along because it's in the ref.
   *
   * The drafted message text ("Drill into ${label}") is intentionally
   * concise; the structured pointer carries the heavy context. Compare-
   * to (Track B2) calls this same dispatcher with `compare_to_date_range`
   * pre-set on the pointer, with a "Compare ..." draft.
   */
  const handleDrill = useCallback<DrillDispatcher>(
    (pointer, mode) => {
      pendingDataPointerRef.current = pointer
      const isCompare = !!pointer.compare_to_date_range
      const draft = isCompare
        ? `Compare ${pointer.label} against the prior window.`
        : `Drill into ${pointer.label} (${pointer.value}).`
      setInput(draft)
      if (mode === 'submit') {
        // Defer one tick so the input state lands before handleSend
        // reads it (handleSend honors messageOverride, but the ref
        // for the data pointer has already been set so we're safe to
        // pass the override directly).
        void handleSend(draft)
      }
    },
    [handleSend]
  )

  const handleProjectUpdated = (updated: Project) => {
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
  }

  // "View" action on the pin-success toast — uncollapse the right rail and
  // scroll the freshly pinned artifact into view.
  const handleViewPinned = useCallback(() => {
    canvasRef.current?.expandAndFocusPinned()
    // Bump the sidebar token so the KnowledgeCanvas re-fetches and surfaces
    // the new artifact even if the local pin didn't already trigger a reload.
    setSidebarToken((t) => t + 1)
  }, [])

  // Recurring-topic click → seed the composer with a query about that topic.
  // Stays in the current thread; Phase 5 Track C2 adds a separate
  // affordance ("Open new thread") for the spawn-new-thread flow below.
  const handleRecurringTopicClick = useCallback((topic: RecurringTopic) => {
    setInput(`Tell me more about ${topic.topic}`)
  }, [])

  // Phase 5 Track C2 — recurring-topic deep-link. Resolves the prior
  // conversation in the active project most semantically related to the
  // topic, clears the current thread state to spawn a fresh thread, then
  // fires a seeded turn whose system prompt is grounded in the matched
  // prior conversation (via context_thread_id). Falls back to the
  // seed-composer behavior when no prior thread clears the similarity
  // floor (or the request fails) — better a working fallback than a
  // broken click.
  const handleOpenNewThreadForTopic = useCallback(
    async (topic: RecurringTopic) => {
      const projectId =
        activeProjectId != null && activeProjectId !== INBOX_PROJECT_ID
          ? activeProjectId
          : null
      // No project context → no recurring-topic memory to ground from;
      // fall back to in-thread seed-composer.
      if (projectId == null) {
        setInput(`Tell me more about ${topic.topic}`)
        return
      }

      let bestThreadId: number | null = null
      try {
        const res = await projectsApi.getBestThreadForTopic(
          projectId,
          topic.topic
        )
        bestThreadId = res.thread_id
      } catch {
        // API failure — fall through to fallback path; never block the click.
        bestThreadId = null
      }

      if (bestThreadId == null) {
        // No good match — preserve the existing in-thread seed behavior so
        // the click is never a dead-end.
        setInput(`Tell me more about ${topic.topic}`)
        return
      }

      // Spawn a fresh thread: clear active conversation + messages so
      // handleSend below creates a new conversation. Stash the prior-
      // thread id in pendingGroundingRef so the very next streamChat
      // attaches it as the grounding source. The URL-param effect on
      // mount is the canonical seed path; since the user is mid-session
      // we drive the same plumbing manually here.
      setActiveConversationId(null)
      setConversationTitle(null)
      setMessages([])
      pendingGroundingRef.current = {
        context_thread_id: bestThreadId,
      }
      const seededQuery = `Tell me more about ${topic.topic}`
      setTimeout(() => {
        void handleSend(seededQuery)
      }, 50)
    },
    [activeProjectId, handleSend]
  )

  const shellCls = [
    'cla-shell',
    sidebarCollapsed ? 'sidebar-collapsed' : '',
    canvasCollapsed ? 'canvas-collapsed' : '',
  ]
    .filter(Boolean)
    .join(' ')

  /**
   * Composer-banner: surfaces a network/server failure with a one-click
   * Retry. Aborts are silent (the user just stopped — that's not an error).
   * Auto-clears the moment the next stream submit fires.
   */
  const errorBanner =
    lastError && lastError.kind !== 'abort' ? (
      <StreamErrorBanner
        error={lastError}
        onRetry={regenerateLastTurn}
        onDismiss={() => setLastError(null)}
      />
    ) : null

  return (
    <div className="cla cla-cp mc-shell">
      <GlobalNav module={{ title: 'AI Analyst' }} />
      <div className={shellCls}>
        <ProjectSidebar
          activeProjectId={activeProjectId}
          activeConversationId={activeConversationId}
          onSelectProject={onSelectProject}
          onSelectConversation={onSelectConversation}
          onNewThread={onNewThread}
          refreshToken={sidebarToken}
          collapsed={sidebarCollapsed}
          onToggleCollapsed={() => setSidebarCollapsed((v) => !v)}
        />
        <DrillProvider onDrill={handleDrill}>
          <ChatStream
            project={activeProject}
            conversationTitle={conversationTitle}
            conversationId={activeConversationId}
            currentConversation={currentConversation}
            messages={messages}
            input={input}
            onInputChange={setInput}
            onSend={handleSend}
            onStop={handleStop}
            isStreaming={isStreaming}
            suggestionChips={SUGGESTION_CHIPS}
            onChipClick={handleChipClick}
            onTypedChipClick={handleTypedChipClick}
            onRegenerate={handleRegenerateMessage}
            onChangeTimeWindow={handleChangeTimeWindow}
            composerBanner={errorBanner}
            onConversationUpdated={refreshCurrentConversation}
            pendingScrollMessageIdRef={pendingScrollMessageIdRef}
            onViewPinned={handleViewPinned}
          />
        </DrillProvider>
        <KnowledgeCanvas
          ref={canvasRef}
          project={activeProject}
          refreshToken={sidebarToken}
          onProjectUpdated={handleProjectUpdated}
          collapsed={canvasCollapsed}
          onToggleCollapsed={() => setCanvasCollapsed((v) => !v)}
          onRecurringTopicClick={handleRecurringTopicClick}
          onRecurringTopicOpenNewThread={handleOpenNewThreadForTopic}
        />
      </div>
    </div>
  )
}

/**
 * One-line error strip rendered above the composer. Two visual variants:
 * amber for network failures, rose for server failures. Right-aligned
 * Retry replays the last submitted turn; the X button just dismisses.
 */
interface StreamErrorBannerProps {
  error: Exclude<StreamError, { kind: 'abort' }>
  onRetry: () => void
  onDismiss: () => void
}

function StreamErrorBanner({ error, onRetry, onDismiss }: StreamErrorBannerProps) {
  const isNetwork = error.kind === 'network'
  const Icon = isNetwork ? WifiOff : AlertTriangle
  const copy = isNetwork
    ? 'Connection lost. Retry?'
    : 'Clarion ran into an issue. Retry?'
  const tone = isNetwork ? 'warn' : 'error'

  return (
    <div className={`cla-stream-banner cla-stream-banner-${tone}`} role="alert">
      <Icon size={14} className="cla-stream-banner-ic" />
      <span className="cla-stream-banner-text">{copy}</span>
      <button
        type="button"
        className="cla-stream-banner-retry"
        onClick={onRetry}
      >
        Retry
      </button>
      <button
        type="button"
        className="cla-stream-banner-x"
        onClick={onDismiss}
        aria-label="Dismiss"
      >
        <X size={12} />
      </button>
    </div>
  )
}

/** Top-level analyst surface — wraps the substrate in a ToastProvider so
 *  any descendant (PinButton, future toast users) can call useToast(). */
export function AnalystV3() {
  return (
    <ToastProvider>
      <AnalystV3Surface />
    </ToastProvider>
  )
}

export default AnalystV3
