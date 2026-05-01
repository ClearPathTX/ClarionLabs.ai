import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { analystApi } from '../../services/analystApi'
import { conversationApi, type ConversationDetail } from '../../services/conversationApi'
import { projectsApi, type Project } from '../../services/projectsApi'
import type { AnalystBlock, MessagePart } from '../../types/analystBlocks'
import { GlobalNav } from '../../components/navigation/GlobalNav'
import { ProjectSidebar, INBOX_PROJECT_ID } from './ProjectSidebar'
import { ChatStream } from './ChatStream'
import { KnowledgeCanvas } from './KnowledgeCanvas'
import type { AnalystMessage } from './MessageBubble'

import '../../styles/analyst-v3.css'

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

export function AnalystV3() {
  const [projects, setProjects] = useState<Project[]>([])
  const [activeProjectId, setActiveProjectId] = useState<number | null>(null)
  const [activeConversationId, setActiveConversationId] = useState<number | null>(null)
  const [conversationTitle, setConversationTitle] = useState<string | null>(null)
  const [messages, setMessages] = useState<AnalystMessage[]>([])
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [sidebarToken, setSidebarToken] = useState(0)
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() =>
    readCollapsed(SIDEBAR_COLLAPSED_KEY)
  )
  const [canvasCollapsed, setCanvasCollapsed] = useState<boolean>(() =>
    readCollapsed(CANVAS_COLLAPSED_KEY)
  )
  const abortRef = useRef<AbortController | null>(null)
  // Grounding ids (brief/takeaway row ids) seeded from URL params on mount.
  // Read-and-cleared by the next streamChat call so they apply to ONE turn
  // only — subsequent prompts are ungrounded follow-ups.
  const pendingGroundingRef = useRef<{
    context_brief_id?: number
    context_takeaway_id?: number
  } | null>(null)
  const seededRef = useRef(false)
  const [searchParams, setSearchParams] = useSearchParams()

  // Persist collapse preferences. Side-effect runs whenever the toggle
  // state changes; the writes are localStorage-only so they're cheap.
  useEffect(() => {
    writeCollapsed(SIDEBAR_COLLAPSED_KEY, sidebarCollapsed)
  }, [sidebarCollapsed])
  useEffect(() => {
    writeCollapsed(CANVAS_COLLAPSED_KEY, canvasCollapsed)
  }, [canvasCollapsed])

  // ── Auto-seed from URL (?q, ?context_brief_id, ?context_takeaway_id, ?project_id) ──
  // Pulse cards, SynthReport CTAs, and dashboard signal previews all link to
  // /analyst with these params. V3 had been silently dropping them. We read
  // them once on mount, stash any grounding ids into a ref so the very next
  // streamChat call attaches them, optionally pre-select the project, then
  // clear the URL (replace, not push) so a refresh doesn't re-fire. The
  // small setTimeout lets the initial render settle before handleSend runs.
  useEffect(() => {
    if (seededRef.current) return
    const q = (searchParams.get('q') || '').trim()
    const briefIdRaw = searchParams.get('context_brief_id')
    const takeawayIdRaw = searchParams.get('context_takeaway_id')
    const projectIdRaw = searchParams.get('project_id')

    const briefId = briefIdRaw ? Number(briefIdRaw) : NaN
    const takeawayId = takeawayIdRaw ? Number(takeawayIdRaw) : NaN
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
      }
      setTimeout(() => {
        void handleSend(q)
      }, 50)
    }

    setSearchParams({}, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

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

  const activeProject: Project | null = useMemo(() => {
    if (activeProjectId == null || activeProjectId === INBOX_PROJECT_ID) return null
    return projects.find((p) => p.id === activeProjectId) ?? null
  }, [projects, activeProjectId])

  // Load messages when the active conversation changes.
  useEffect(() => {
    if (activeConversationId == null) {
      setMessages([])
      setConversationTitle(null)
      return
    }
    let cancelled = false
    conversationApi
      .getConversation(activeConversationId)
      .then((conv: ConversationDetail) => {
        if (cancelled) return
        setConversationTitle(conv.title)
        setMessages(
          conv.messages.map((m) => ({
            id: m.id ?? newMessageId('msg'),
            role: m.role,
            parts: normalizeMessageParts(m),
            error: m.error,
            timestamp: m.created_at,
          }))
        )
      })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.error('Load conversation failed:', err)
      })
    return () => {
      cancelled = true
    }
  }, [activeConversationId])

  const onSelectProject = useCallback((projectId: number | null) => {
    setActiveProjectId(projectId)
    setActiveConversationId(null)
    setMessages([])
    setConversationTitle(null)
  }, [])

  const onSelectConversation = useCallback((conversationId: number | null) => {
    setActiveConversationId(conversationId)
  }, [])

  const onNewThread = useCallback(() => {
    setActiveConversationId(null)
    setConversationTitle(null)
    setMessages([])
  }, [])

  const appendAssistantText = (assistantId: string | number, chunk: string) => {
    setMessages((prev) =>
      prev.map((msg) => {
        if (msg.id !== assistantId) return msg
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
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === assistantId
          ? { ...msg, parts: [...msg.parts, { kind: 'block', block }], toolsStatus: null }
          : msg
      )
    )
  }

  const setAssistantTools = (assistantId: string | number, status: string | null) => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === assistantId ? { ...msg, toolsStatus: status } : msg
      )
    )
  }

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
      timestamp: new Date().toISOString(),
      toolsStatus: 'Thinking…',
    }
    setMessages((prev) => [...prev, userMsg, assistantMsg])
    setInput('')
    setIsStreaming(true)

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

    const abort = new AbortController()
    abortRef.current = abort

    // One-shot grounding: read-and-clear so only this turn carries the IDs.
    const grounding = pendingGroundingRef.current
    pendingGroundingRef.current = null

    try {
      await analystApi.streamChat(
        {
          message: trimmed,
          conversation_history: conversationHistory,
          conversation_id: convId ?? undefined,
          ...(grounding ?? {}),
        },
        {
          onToolCall: (toolName, status) => {
            if (status === 'executing') {
              const label = toolName.replace(/^fetch_/, '').replace(/_/g, ' ')
              setAssistantTools(assistantMsg.id, `Fetching ${label}…`)
            } else if (status === 'done') {
              setAssistantTools(assistantMsg.id, 'Analyzing…')
            }
          },
          onDataSummary: () => {
            // Data summary is also sent as a block; ignore the legacy event.
          },
          onChunk: (text) => {
            appendAssistantText(assistantMsg.id, text)
          },
          onBlock: (block) => {
            appendAssistantBlock(assistantMsg.id, block)
          },
          onDone: () => {
            setIsStreaming(false)
            setAssistantTools(assistantMsg.id, null)
            abortRef.current = null

            // Persist assistant message with its assembled parts.
            const msgToPersist = { ...assistantMsg }
            setMessages((prev) => {
              const finalMsg = prev.find((m) => m.id === assistantMsg.id)
              if (finalMsg && convId != null) {
                const body = finalMsg.parts
                  .filter((p) => p.kind === 'text')
                  .map((p) => (p as { kind: 'text'; text: string }).text)
                  .join('')
                conversationApi
                  .addMessage(convId, {
                    role: 'assistant',
                    content: body,
                    data_summary: { parts: finalMsg.parts },
                  })
                  .catch(() => {
                    /* best-effort */
                  })
              }
              return prev
            })
            void msgToPersist
          },
          onError: (errMsg) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsg.id
                  ? {
                      ...m,
                      parts: [{ kind: 'text', text: `Error: ${errMsg}` }],
                      error: true,
                      toolsStatus: null,
                    }
                  : m
              )
            )
            setIsStreaming(false)
            abortRef.current = null
          },
        },
        abort.signal
      )
    } catch (err) {
      if ((err as { name?: string }).name === 'AbortError') {
        setIsStreaming(false)
        setAssistantTools(assistantMsg.id, null)
        return
      }
      // eslint-disable-next-line no-console
      console.error('Stream failed:', err)
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id
            ? {
                ...m,
                parts: [{ kind: 'text', text: `Error: ${(err as Error).message}` }],
                error: true,
                toolsStatus: null,
              }
            : m
        )
      )
      setIsStreaming(false)
      abortRef.current = null
    }
  }, [input, isStreaming, messages, activeConversationId, activeProjectId])

  const handleStop = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
  }, [])

  const handleChipClick = (chip: string) => {
    setInput(chip)
  }

  const handleProjectUpdated = (updated: Project) => {
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
  }

  const shellCls = [
    'cla-shell',
    sidebarCollapsed ? 'sidebar-collapsed' : '',
    canvasCollapsed ? 'canvas-collapsed' : '',
  ]
    .filter(Boolean)
    .join(' ')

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
        <ChatStream
          project={activeProject}
          conversationTitle={conversationTitle}
          conversationId={activeConversationId}
          messages={messages}
          input={input}
          onInputChange={setInput}
          onSend={handleSend}
          onStop={handleStop}
          isStreaming={isStreaming}
          suggestionChips={SUGGESTION_CHIPS}
          onChipClick={handleChipClick}
        />
        <KnowledgeCanvas
          project={activeProject}
          refreshToken={sidebarToken}
          onProjectUpdated={handleProjectUpdated}
          collapsed={canvasCollapsed}
          onToggleCollapsed={() => setCanvasCollapsed((v) => !v)}
        />
      </div>
    </div>
  )
}

export default AnalystV3
