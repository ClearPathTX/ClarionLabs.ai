/**
 * B Notes — floating, draggable, resizable notepad bubble.
 *
 * Collapsed: a circular "B" speech-bubble FAB that drags anywhere on screen.
 * Click without dragging → toggles the expanded notepad panel.
 *
 * Expanded: a resizable panel with a sidebar of past notes + an editor.
 * Notes are per-user, persisted server-side via /api/b-notes.
 *
 * Position/size/active-note/expanded are persisted to localStorage so the
 * bubble stays where the user dropped it across sessions.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { authApi } from '../services/authApi'
import bNotesApi, { type BNote } from '../services/bNotesApi'
import { useWidgetLauncher } from '../contexts/WidgetLauncherContext'

// ---------------------------------------------------------------------------
// Persistence helpers
// ---------------------------------------------------------------------------

const LS_POS = 'bNotes.position'
const LS_SIZE = 'bNotes.size'
const LS_ACTIVE = 'bNotes.activeId'

type XY = { x: number; y: number }
type WH = { w: number; h: number }

function readJSON<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    return JSON.parse(raw) as T
  } catch {
    return fallback
  }
}

function writeJSON(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // localStorage full / disabled — ignore
  }
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const BUBBLE_SIZE = 56
const PANEL_DEFAULT: WH = { w: 460, h: 540 }
const PANEL_MIN: WH = { w: 320, h: 360 }
const CLICK_MOVE_THRESHOLD = 5 // px — below this we treat pointerup as a click

function clampToViewport(p: XY, size: WH): XY {
  const maxX = Math.max(0, window.innerWidth - size.w)
  const maxY = Math.max(0, window.innerHeight - size.h)
  return {
    x: Math.min(Math.max(0, p.x), maxX),
    y: Math.min(Math.max(0, p.y), maxY),
  }
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export function BNotesBubble() {
  // Re-check auth on every render. authApi.isAuthenticated() is cheap and
  // returns false for both internal + SaaS logged-out users.
  const isAuthed = authApi.isAuthenticated()

  // Launcher context drives the open/closed state. The standalone bubble FAB
  // was removed in favor of WidgetLauncher; closing the panel routes through
  // closeWidget() so the launcher knows nothing is open.
  const { open: openWidget, closeWidget } = useWidgetLauncher()
  const expanded = openWidget === 'notes'
  const [position, setPosition] = useState<XY>(() =>
    readJSON<XY>(LS_POS, {
      // Mid-right side of viewport — visible regardless of header/footer
      // banners (cookie consent, dialer widget) and any topbar height.
      x: typeof window !== 'undefined' ? window.innerWidth - BUBBLE_SIZE - 24 : 0,
      y: typeof window !== 'undefined' ? Math.max(80, Math.floor(window.innerHeight / 2) - BUBBLE_SIZE) : 80,
    }),
  )
  const [size, setSize] = useState<WH>(() => readJSON<WH>(LS_SIZE, PANEL_DEFAULT))
  const [notes, setNotes] = useState<BNote[]>([])
  const [activeId, setActiveId] = useState<number | null>(
    () => readJSON<number | null>(LS_ACTIVE, null),
  )
  const [loading, setLoading] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)

  // Local draft state — keeps typing fast; server sync is debounced.
  const [draftTitle, setDraftTitle] = useState<string>('')
  const [draftBody, setDraftBody] = useState<string>('')
  const dirtyRef = useRef<boolean>(false)
  const saveTimerRef = useRef<number | null>(null)

  // ---------------------------------------------------------------------
  // Persist UI state
  // ---------------------------------------------------------------------
  useEffect(() => writeJSON(LS_POS, position), [position])
  useEffect(() => writeJSON(LS_SIZE, size), [size])
  useEffect(() => writeJSON(LS_ACTIVE, activeId), [activeId])

  // Re-clamp to viewport on resize so the bubble never gets stranded.
  useEffect(() => {
    function onWinResize() {
      setPosition((p) => clampToViewport(p, expanded ? size : { w: BUBBLE_SIZE, h: BUBBLE_SIZE }))
    }
    window.addEventListener('resize', onWinResize)
    return () => window.removeEventListener('resize', onWinResize)
  }, [expanded, size])

  // ---------------------------------------------------------------------
  // Load notes when authed + expanded
  // ---------------------------------------------------------------------
  const loadNotes = useCallback(async () => {
    if (!isAuthed) return
    setLoading(true)
    setError(null)
    try {
      const list = await bNotesApi.list()
      setNotes(list)
      // Pick the most-recently-updated note if none active, or active was deleted.
      setActiveId((cur) => {
        if (cur != null && list.some((n) => n.id === cur)) return cur
        return list[0]?.id ?? null
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load notes')
    } finally {
      setLoading(false)
    }
  }, [isAuthed])

  useEffect(() => {
    if (isAuthed && expanded) void loadNotes()
  }, [isAuthed, expanded, loadNotes])

  // ---------------------------------------------------------------------
  // Sync draft fields when activeId changes
  // ---------------------------------------------------------------------
  const activeNote = useMemo(
    () => notes.find((n) => n.id === activeId) ?? null,
    [notes, activeId],
  )

  useEffect(() => {
    setDraftTitle(activeNote?.title ?? '')
    setDraftBody(activeNote?.body ?? '')
    dirtyRef.current = false
  }, [activeNote?.id])

  // ---------------------------------------------------------------------
  // Debounced save
  // ---------------------------------------------------------------------
  const queueSave = useCallback(() => {
    if (!activeNote) return
    dirtyRef.current = true
    if (saveTimerRef.current != null) window.clearTimeout(saveTimerRef.current)
    saveTimerRef.current = window.setTimeout(async () => {
      if (!activeNote || !dirtyRef.current) return
      try {
        const updated = await bNotesApi.update(activeNote.id, {
          title: draftTitle,
          body: draftBody,
        })
        setNotes((prev) =>
          prev
            .map((n) => (n.id === updated.id ? updated : n))
            .sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)),
        )
        dirtyRef.current = false
      } catch (e) {
        // 404 on PATCH means the note doesn't exist server-side anymore —
        // typically a stale localStorage activeId from a different env or a
        // note that was deleted in another tab. Silently drop the local
        // ghost and refresh from the server instead of surfacing the error.
        const msg = e instanceof Error ? e.message : ''
        if (msg.toLowerCase().includes('not found')) {
          dirtyRef.current = false
          setNotes((prev) => prev.filter((n) => n.id !== activeNote.id))
          setActiveId((cur) => (cur === activeNote.id ? null : cur))
          void loadNotes()
          return
        }
        setError(msg || 'Save failed')
      }
    }, 600)
  }, [activeNote, draftTitle, draftBody, loadNotes])

  useEffect(() => {
    queueSave()
    return () => {
      if (saveTimerRef.current != null) window.clearTimeout(saveTimerRef.current)
    }
  }, [draftTitle, draftBody, queueSave])

  // Force-save on unmount or when expanded closes.
  const flushSave = useCallback(async () => {
    if (saveTimerRef.current != null) {
      window.clearTimeout(saveTimerRef.current)
      saveTimerRef.current = null
    }
    if (!activeNote || !dirtyRef.current) return
    try {
      await bNotesApi.update(activeNote.id, { title: draftTitle, body: draftBody })
      dirtyRef.current = false
    } catch {
      // Best-effort flush; surfaced through the next normal save if needed.
    }
  }, [activeNote, draftTitle, draftBody])

  useEffect(() => () => void flushSave(), [flushSave])

  // ---------------------------------------------------------------------
  // Drag (works for both bubble and expanded header)
  // ---------------------------------------------------------------------
  const dragStateRef = useRef<{
    startX: number
    startY: number
    origX: number
    origY: number
    moved: boolean
    pointerId: number
  } | null>(null)

  const onDragPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      // Left mouse / touch / pen only. Ignore right-click etc.
      if (e.button !== 0) return
      ;(e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId)
      dragStateRef.current = {
        startX: e.clientX,
        startY: e.clientY,
        origX: position.x,
        origY: position.y,
        moved: false,
        pointerId: e.pointerId,
      }
    },
    [position.x, position.y],
  )

  const onDragPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const ds = dragStateRef.current
      if (!ds || ds.pointerId !== e.pointerId) return
      const dx = e.clientX - ds.startX
      const dy = e.clientY - ds.startY
      if (!ds.moved && Math.hypot(dx, dy) > CLICK_MOVE_THRESHOLD) ds.moved = true
      if (ds.moved) {
        const nextSize = expanded ? size : { w: BUBBLE_SIZE, h: BUBBLE_SIZE }
        setPosition(clampToViewport({ x: ds.origX + dx, y: ds.origY + dy }, nextSize))
      }
    },
    [expanded, size],
  )

  const onDragPointerUp = useCallback(
    (e: React.PointerEvent<HTMLDivElement>, opts?: { onClick?: () => void }) => {
      const ds = dragStateRef.current
      if (!ds || ds.pointerId !== e.pointerId) return
      try {
        ;(e.currentTarget as HTMLDivElement).releasePointerCapture(e.pointerId)
      } catch {
        /* element may have unmounted; ignore */
      }
      const wasClick = !ds.moved
      dragStateRef.current = null
      if (wasClick && opts?.onClick) opts.onClick()
    },
    [],
  )

  // ---------------------------------------------------------------------
  // Resize (custom bottom-right handle)
  // ---------------------------------------------------------------------
  const resizeStateRef = useRef<{
    startX: number
    startY: number
    origW: number
    origH: number
    pointerId: number
  } | null>(null)

  const onResizePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      e.stopPropagation()
      if (e.button !== 0) return
      ;(e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId)
      resizeStateRef.current = {
        startX: e.clientX,
        startY: e.clientY,
        origW: size.w,
        origH: size.h,
        pointerId: e.pointerId,
      }
    },
    [size.w, size.h],
  )

  const onResizePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const rs = resizeStateRef.current
      if (!rs || rs.pointerId !== e.pointerId) return
      e.stopPropagation()
      const nextW = Math.max(PANEL_MIN.w, rs.origW + (e.clientX - rs.startX))
      const nextH = Math.max(PANEL_MIN.h, rs.origH + (e.clientY - rs.startY))
      const maxW = window.innerWidth - position.x
      const maxH = window.innerHeight - position.y
      setSize({ w: Math.min(nextW, maxW), h: Math.min(nextH, maxH) })
    },
    [position.x, position.y],
  )

  const onResizePointerUp = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const rs = resizeStateRef.current
      if (!rs || rs.pointerId !== e.pointerId) return
      e.stopPropagation()
      try {
        ;(e.currentTarget as HTMLDivElement).releasePointerCapture(e.pointerId)
      } catch {
        /* ignore */
      }
      resizeStateRef.current = null
    },
    [],
  )

  // ---------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------
  // Close the panel — the launcher is responsible for re-opening. The collapse-
  // to-bubble path is gone (there's no more standalone bubble), so this just
  // closes the panel and flushes any pending save. Position is re-clamped to
  // the panel size in case the viewport shrank while the panel was open.
  const handleToggle = useCallback(() => {
    setPosition((p) => clampToViewport(p, size))
    void flushSave()
    closeWidget()
  }, [size, flushSave, closeWidget])

  const handleNew = useCallback(async () => {
    try {
      const created = await bNotesApi.create({ title: 'Untitled', body: '' })
      setNotes((prev) => [created, ...prev])
      setActiveId(created.id)
    } catch (e) {
      // Surface the failure visibly so the user sees *why* the button "did nothing".
      // The redesign moved the error banner above the resize handle; it should
      // pop the moment this fires.
      console.error('[B-Notes] create failed:', e)
      setError(e instanceof Error ? e.message : 'Failed to create note')
    }
  }, [])

  const handleDelete = useCallback(async () => {
    if (!activeNote) return
    if (!window.confirm(`Delete "${activeNote.title}"?`)) return
    try {
      await bNotesApi.remove(activeNote.id)
      setNotes((prev) => {
        const next = prev.filter((n) => n.id !== activeNote.id)
        setActiveId(next[0]?.id ?? null)
        return next
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete note')
    }
  }, [activeNote])

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------
  if (!isAuthed) return null

  const containerStyle: React.CSSProperties = {
    position: 'fixed',
    left: position.x,
    top: position.y,
    zIndex: 10000,
    width: expanded ? size.w : BUBBLE_SIZE,
    height: expanded ? size.h : BUBBLE_SIZE,
    touchAction: 'none',
  }

  // The collapsed B-bubble was removed in favor of WidgetLauncher — the
  // launcher's notes icon handles opening. When closed, render nothing.
  if (!expanded) return null

  return (
    <div
      style={{
        ...containerStyle,
        background: 'var(--surface)',
        color: 'var(--ink)',
        border: '1px solid var(--hairline)',
        boxShadow: '0 24px 48px rgba(0,0,0,0.28), 0 8px 16px rgba(0,0,0,0.16)',
      }}
      className="flex flex-col rounded-2xl overflow-hidden"
    >
      {/* Header — drag handle. Tokenized surface with a thin accent rule
          across the top so the panel still has a touch of Clarion identity
          without the dark-only iridescent gradient that fought light mode. */}
      <div
        className="relative flex items-center gap-2 px-3.5 py-2.5 cursor-move select-none"
        style={{
          background: 'var(--surface-2)',
          color: 'var(--ink)',
          borderBottom: '1px solid var(--hairline)',
        }}
        onPointerDown={onDragPointerDown}
        onPointerMove={onDragPointerMove}
        onPointerUp={onDragPointerUp}
        onPointerCancel={onDragPointerUp}
      >
        <div
          aria-hidden
          className="absolute inset-x-0 top-0 h-[2px]"
          style={{ background: 'var(--accent)' }}
        />
        <div className="text-sm font-semibold tracking-tight" style={{ color: 'var(--ink)' }}>
          B Notes
        </div>
        <div className="flex-1" />
        <button
          type="button"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={handleToggle}
          aria-label="Close"
          title="Close"
          className="flex items-center justify-center rounded-md p-1 transition-colors"
          style={{ color: 'var(--ink-soft)' }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = 'var(--hairline)'
            e.currentTarget.style.color = 'var(--ink)'
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = 'transparent'
            e.currentTarget.style.color = 'var(--ink-soft)'
          }}
        >
          <CloseIcon className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 flex min-h-0">
        {/* Sidebar: past notes */}
        <div
          className="w-44 shrink-0 flex flex-col"
          style={{
            background: 'var(--surface-2)',
            borderRight: '1px solid var(--hairline)',
          }}
        >
          <div
            className="px-2 py-2 flex items-center"
            style={{ borderBottom: '1px solid var(--hairline)' }}
          >
            <button
              type="button"
              onClick={handleNew}
              title="New note"
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium transition-colors"
              style={{
                background: 'var(--accent-soft)',
                color: 'var(--accent)',
                border: '1px solid var(--accent-line)',
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.background = 'var(--accent)'
                e.currentTarget.style.color = 'var(--accent-ink)'
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.background = 'var(--accent-soft)'
                e.currentTarget.style.color = 'var(--accent)'
              }}
            >
              <PlusIcon className="w-3 h-3" />
              New note
            </button>
          </div>
          <div className="flex-1 overflow-y-auto">
            {loading && notes.length === 0 && (
              <div className="p-3 text-xs" style={{ color: 'var(--ink-mute)' }}>
                Loading…
              </div>
            )}
            {!loading && notes.length === 0 && (
              <div className="p-3 text-xs leading-relaxed" style={{ color: 'var(--ink-mute)' }}>
                No notes yet. Click <span style={{ color: 'var(--ink-soft)' }}>New note</span> to start.
              </div>
            )}
            {notes.map((n) => {
              const isActive = n.id === activeId
              return (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => setActiveId(n.id)}
                  className="w-full text-left px-3 py-2 transition-colors"
                  style={{
                    background: isActive ? 'var(--accent-soft)' : 'transparent',
                    borderBottom: '1px solid var(--hairline)',
                    borderLeft: `3px solid ${isActive ? 'var(--accent)' : 'transparent'}`,
                  }}
                  onMouseEnter={(e) => {
                    if (!isActive) e.currentTarget.style.background = 'var(--hairline)'
                  }}
                  onMouseLeave={(e) => {
                    if (!isActive) e.currentTarget.style.background = 'transparent'
                  }}
                >
                  <div
                    className="text-xs font-semibold truncate"
                    style={{ color: isActive ? 'var(--accent)' : 'var(--ink)' }}
                  >
                    {n.title || 'Untitled'}
                  </div>
                  <div className="text-[10px] truncate mt-0.5" style={{ color: 'var(--ink-mute)' }}>
                    {new Date(n.updated_at).toLocaleString()}
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Editor */}
        <div className="flex-1 flex flex-col min-w-0" style={{ background: 'var(--surface)' }}>
          {activeNote ? (
            <>
              <input
                type="text"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                placeholder="Untitled"
                className="px-3.5 py-2.5 font-semibold text-sm bg-transparent focus:outline-none"
                style={{
                  color: 'var(--ink)',
                  borderBottom: '1px solid var(--hairline)',
                }}
              />
              <textarea
                value={draftBody}
                onChange={(e) => setDraftBody(e.target.value)}
                placeholder="Write your notes here…"
                className="flex-1 w-full resize-none px-3.5 py-3 text-sm leading-relaxed bg-transparent border-0 focus:outline-none"
                style={{ color: 'var(--ink)' }}
              />
              <div
                className="flex items-center gap-2 px-3.5 py-1.5 text-[11px]"
                style={{
                  borderTop: '1px solid var(--hairline)',
                  background: 'var(--surface-2)',
                  color: 'var(--ink-mute)',
                }}
              >
                <span>{dirtyRef.current ? 'Saving…' : 'Saved'}</span>
                <div className="flex-1" />
                <button
                  type="button"
                  onClick={handleDelete}
                  title="Delete this note"
                  className="rounded-md px-2 py-0.5 font-medium transition-colors"
                  style={{ color: 'var(--accent-2)' }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = 'var(--accent-2-soft)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = 'transparent'
                  }}
                >
                  Delete
                </button>
              </div>
            </>
          ) : (
            <div
              className="flex-1 flex flex-col items-center justify-center gap-1 p-6 text-sm text-center"
              style={{ color: 'var(--ink-mute)' }}
            >
              <div style={{ color: 'var(--ink-soft)' }}>No note selected.</div>
              <div className="text-xs">Click <span style={{ color: 'var(--accent)' }}>New note</span> to start one.</div>
            </div>
          )}
        </div>
      </div>

      {error && (
        <div
          className="px-3.5 py-1.5 text-[11px]"
          style={{
            borderTop: '1px solid var(--accent-2-line)',
            background: 'var(--accent-2-soft)',
            color: 'var(--accent-2)',
          }}
        >
          {error}
        </div>
      )}

      {/* Resize handle — bottom-right corner. Tokenized hairline so it shows
          in both modes without the hardcoded gray. */}
      <div
        onPointerDown={onResizePointerDown}
        onPointerMove={onResizePointerMove}
        onPointerUp={onResizePointerUp}
        onPointerCancel={onResizePointerUp}
        className="absolute bottom-0 right-0 w-4 h-4 cursor-nwse-resize"
        style={{
          background:
            'linear-gradient(135deg, transparent 0%, transparent 50%, var(--ink-mute) 50%, var(--ink-mute) 60%, transparent 60%, transparent 70%, var(--ink-mute) 70%, var(--ink-mute) 80%, transparent 80%)',
          opacity: 0.5,
        }}
        aria-label="Resize"
        role="separator"
      />
    </div>
  )
}

function CloseIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden focusable="false">
      <line x1="18" y1="6" x2="6" y2="18" />
      <line x1="6" y1="6" x2="18" y2="18" />
    </svg>
  )
}

function PlusIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden focusable="false">
      <line x1="12" y1="5" x2="12" y2="19" />
      <line x1="5" y1="12" x2="19" y2="12" />
    </svg>
  )
}

export default BNotesBubble
