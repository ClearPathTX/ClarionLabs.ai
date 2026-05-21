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

// ---------------------------------------------------------------------------
// Persistence helpers
// ---------------------------------------------------------------------------

const LS_POS = 'bNotes.position'
const LS_SIZE = 'bNotes.size'
const LS_ACTIVE = 'bNotes.activeId'
const LS_EXPANDED = 'bNotes.expanded'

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

  const [expanded, setExpanded] = useState<boolean>(
    () => readJSON<boolean>(LS_EXPANDED, false),
  )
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
  useEffect(() => writeJSON(LS_EXPANDED, expanded), [expanded])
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
  const handleToggle = useCallback(() => {
    setExpanded((e) => {
      const next = !e
      // When opening, re-clamp position to fit the panel; when closing, re-clamp to the bubble.
      const nextSize = next ? size : { w: BUBBLE_SIZE, h: BUBBLE_SIZE }
      setPosition((p) => clampToViewport(p, nextSize))
      if (!next) void flushSave()
      return next
    })
  }, [size, flushSave])

  const handleNew = useCallback(async () => {
    try {
      const created = await bNotesApi.create({ title: 'Untitled', body: '' })
      setNotes((prev) => [created, ...prev])
      setActiveId(created.id)
    } catch (e) {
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

  if (!expanded) {
    return (
      <div
        style={containerStyle}
        onPointerDown={onDragPointerDown}
        onPointerMove={onDragPointerMove}
        onPointerUp={(e) => onDragPointerUp(e, { onClick: handleToggle })}
        onPointerCancel={(e) => onDragPointerUp(e)}
        className="select-none"
        aria-label="Open B Notes"
        role="button"
      >
        <BBubble />
      </div>
    )
  }

  return (
    <div
      style={containerStyle}
      className="flex flex-col rounded-2xl shadow-2xl overflow-hidden border
                 border-slate-200 dark:border-slate-700
                 bg-white dark:bg-slate-900
                 text-slate-900 dark:text-slate-100"
    >
      {/* Header — drag handle. Logo-themed: dark glassy fill + iridescent
          top rim, matching the bubble FAB. Stays dark in both light + dark
          mode so the logo feel is consistent with the bubble. */}
      <div
        className="relative flex items-center gap-2 px-3 py-2 text-white cursor-move select-none"
        style={{
          background:
            'radial-gradient(circle at 30% 20%, rgba(255,255,255,0.06), rgba(20,20,30,0.95) 60%, rgba(0,0,0,0.95) 100%)',
        }}
        onPointerDown={onDragPointerDown}
        onPointerMove={onDragPointerMove}
        onPointerUp={onDragPointerUp}
        onPointerCancel={onDragPointerUp}
      >
        {/* Iridescent top-rim strip — same pastel palette as the FAB. */}
        <div
          aria-hidden
          className="absolute inset-x-0 top-0 h-[2px]"
          style={{
            background:
              'linear-gradient(90deg, #c6a3ff, #ffd1f0, #fff1bf, #b7f7c4, #b6e6ff, #d6c4ff, #c6a3ff)',
          }}
        />
        <div className="font-semibold tracking-tight">B Notes</div>
        <div className="flex-1" />
        <button
          type="button"
          className="text-white/80 hover:text-white px-2 leading-none text-lg"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={handleToggle}
          aria-label="Minimize"
          title="Minimize"
        >
          ×
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 flex min-h-0">
        {/* Sidebar: past notes */}
        <div className="w-40 shrink-0 flex flex-col
                        border-r border-slate-200 dark:border-slate-700
                        bg-slate-50 dark:bg-slate-800/60">
          <div className="px-2 py-2 border-b border-slate-200 dark:border-slate-700 flex items-center gap-1">
            <button
              type="button"
              onClick={handleNew}
              className="btn btn-xs btn-primary w-full"
              title="New note"
            >
              + New
            </button>
          </div>
          <div className="flex-1 overflow-y-auto">
            {loading && notes.length === 0 && (
              <div className="p-3 text-xs text-slate-500 dark:text-slate-400">Loading…</div>
            )}
            {!loading && notes.length === 0 && (
              <div className="p-3 text-xs text-slate-500 dark:text-slate-400">
                No notes yet. Click "+ New" to start.
              </div>
            )}
            {notes.map((n) => (
              <button
                key={n.id}
                type="button"
                onClick={() => setActiveId(n.id)}
                className={
                  'w-full text-left px-2 py-2 border-b ' +
                  'border-slate-200/70 dark:border-slate-700/60 ' +
                  'hover:bg-slate-100 dark:hover:bg-slate-700/50 ' +
                  (n.id === activeId
                    ? 'bg-slate-200/80 dark:bg-slate-700/70'
                    : '')
                }
              >
                <div className="text-xs font-semibold truncate text-slate-900 dark:text-slate-100">
                  {n.title || 'Untitled'}
                </div>
                <div className="text-[10px] truncate text-slate-500 dark:text-slate-400">
                  {new Date(n.updated_at).toLocaleString()}
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Editor */}
        <div className="flex-1 flex flex-col min-w-0
                        bg-white dark:bg-slate-900">
          {activeNote ? (
            <>
              <input
                type="text"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                placeholder="Untitled"
                className="px-3 py-2 font-semibold text-sm
                           bg-transparent
                           text-slate-900 dark:text-slate-100
                           placeholder:text-slate-400 dark:placeholder:text-slate-500
                           border-b border-slate-200 dark:border-slate-700
                           focus:outline-none"
              />
              <textarea
                value={draftBody}
                onChange={(e) => setDraftBody(e.target.value)}
                placeholder="Write your notes here…"
                className="flex-1 w-full resize-none px-3 py-2 text-sm leading-relaxed
                           bg-transparent
                           text-slate-900 dark:text-slate-100
                           placeholder:text-slate-400 dark:placeholder:text-slate-500
                           border-0 focus:outline-none"
              />
              <div className="flex items-center gap-2 px-3 py-1.5 text-[11px]
                              border-t border-slate-200 dark:border-slate-700
                              bg-slate-50 dark:bg-slate-800/40
                              text-slate-500 dark:text-slate-400">
                <span>
                  {dirtyRef.current ? 'Saving…' : 'Saved'}
                </span>
                <div className="flex-1" />
                <button
                  type="button"
                  className="px-2 py-0.5 rounded text-red-600 dark:text-red-400
                             hover:bg-red-50 dark:hover:bg-red-900/30 font-medium"
                  onClick={handleDelete}
                  title="Delete this note"
                >
                  Delete
                </button>
              </div>
            </>
          ) : (
            <div className="flex-1 flex items-center justify-center p-4 text-sm text-center
                            text-slate-500 dark:text-slate-400">
              No note selected.
              <br />
              Click "+ New" to start one.
            </div>
          )}
        </div>
      </div>

      {error && (
        <div className="px-3 py-1 text-[11px] border-t
                        text-red-700 dark:text-red-300
                        bg-red-50 dark:bg-red-900/30
                        border-red-200 dark:border-red-800">
          {error}
        </div>
      )}

      {/* Resize handle — bottom-right corner */}
      <div
        onPointerDown={onResizePointerDown}
        onPointerMove={onResizePointerMove}
        onPointerUp={onResizePointerUp}
        onPointerCancel={onResizePointerUp}
        className="absolute bottom-0 right-0 w-4 h-4 cursor-nwse-resize"
        style={{
          background:
            'linear-gradient(135deg, transparent 0%, transparent 50%, rgba(127,127,127,0.6) 50%, rgba(127,127,127,0.6) 60%, transparent 60%, transparent 70%, rgba(127,127,127,0.6) 70%, rgba(127,127,127,0.6) 80%, transparent 80%)',
        }}
        aria-label="Resize"
        role="separator"
      />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Visuals
// ---------------------------------------------------------------------------

/** Collapsed soap-bubble FAB — iridescent rim, glossy highlight, white "B". */
function BBubble() {
  return (
    <div
      className="relative w-full h-full cursor-grab active:cursor-grabbing hover:scale-105 transition-transform"
      title="B Notes"
    >
      {/* Iridescent rim — conic rainbow ring */}
      <div
        className="absolute inset-0 rounded-full"
        style={{
          background:
            'conic-gradient(from 220deg, #c6a3ff, #ffd1f0, #fff1bf, #b7f7c4, #b6e6ff, #d6c4ff, #c6a3ff)',
          filter: 'blur(0.3px)',
        }}
        aria-hidden
      />
      {/* Glassy translucent fill — sits inside the rim */}
      <div
        className="absolute rounded-full"
        style={{
          inset: 2,
          background:
            'radial-gradient(circle at 35% 30%, rgba(255,255,255,0.08), rgba(20,20,30,0.55) 55%, rgba(0,0,0,0.55) 100%)',
          boxShadow:
            'inset 0 -8px 18px rgba(255,255,255,0.18), inset 0 8px 18px rgba(0,0,0,0.35)',
        }}
        aria-hidden
      />
      {/* Specular highlight — top-left soft blob */}
      <div
        className="absolute rounded-full"
        style={{
          left: '18%',
          top: '15%',
          width: '22%',
          height: '14%',
          background:
            'radial-gradient(ellipse at center, rgba(255,255,255,0.95), rgba(255,255,255,0) 70%)',
          filter: 'blur(0.5px)',
        }}
        aria-hidden
      />
      {/* Small bottom shimmer */}
      <div
        className="absolute rounded-full"
        style={{
          left: '30%',
          bottom: '12%',
          width: '40%',
          height: '8%',
          background:
            'radial-gradient(ellipse at center, rgba(255,255,255,0.35), rgba(255,255,255,0) 70%)',
          filter: 'blur(1px)',
        }}
        aria-hidden
      />
      {/* The "B" mark */}
      <div className="absolute inset-0 flex items-center justify-center">
        <BMark className="w-[58%] h-[58%] text-white" />
      </div>
    </div>
  )
}

/** Chunky white "B" with the tiny period dot, matching the bubble photo. */
function BMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden focusable="false">
      <text
        x="46%"
        y="54%"
        textAnchor="middle"
        dominantBaseline="middle"
        fontFamily="'Helvetica Neue', Helvetica, Arial, ui-sans-serif, system-ui, sans-serif"
        fontWeight={900}
        fontSize="26"
        fill="currentColor"
        style={{ filter: 'drop-shadow(0 1px 1px rgba(0,0,0,0.35))' }}
      >
        B
      </text>
      {/* Tiny period dot to the right, matches the photo's "B." mark */}
      <circle cx="25" cy="20" r="1.4" fill="currentColor" />
    </svg>
  )
}

export default BNotesBubble
