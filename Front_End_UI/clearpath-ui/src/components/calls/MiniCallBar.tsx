/**
 * MiniCallBar — floating pill that shows on every route except the
 * dialer page itself when there's a live call. Lets the rep re-open
 * the claim modal or hang up the call from anywhere in the app.
 *
 * Hard rules (must not break these):
 *   1. Clicking "Expand" re-opens the claim modal IN PLACE (no
 *      navigation). The modal is portaled to <body> so it renders
 *      over whatever route the rep is currently on. Reps explicitly
 *      asked for this — being yanked back to /auto-dialer every time
 *      they click expand was disruptive.
 *   2. Clicking "Hang up" ends audio AND forces the claim modal open.
 *      No call should end without a disposition.
 *   3. Bar hides on auth pages always; on /auto-dialer it shows only
 *      when the modal is minimized (the page has its own UI otherwise).
 *   4. Bar is draggable. Position is saved per-device in localStorage
 *      so a rep who likes it bottom-left keeps it bottom-left across
 *      refreshes. Bounded to the viewport so it can't be lost
 *      offscreen.
 */

import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Phone, PhoneOff, GripVertical, Maximize2 } from 'lucide-react'
import { useActiveCallSoft } from '../../contexts/ActiveCallContext'

/** Public/auth routes never show the mini bar — there's no logged-in
 *  rep to attribute a call to. */
const ALWAYS_HIDDEN_ROUTES = new Set([
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/forgot-password',
  '/privacy',
  '/cookie-policy',
])

/** localStorage key for the rep's preferred bar position. We persist
 *  separately from `theme` and other prefs because position is purely
 *  ergonomic and shouldn't sync to the server. */
const POSITION_STORAGE_KEY = 'clarion:mini_call_bar_pos'

/** Default position — bottom-right with breathing room above the
 *  HelpWidget chip (44px tall at bottom 24px right 24px). */
const DEFAULT_POSITION = { right: 16, bottom: 84 }

interface BarPosition {
  /** CSS `left` (px). Mutually exclusive with `right`. */
  left?: number
  /** CSS `right` (px). Mutually exclusive with `left`. */
  right?: number
  /** CSS `top` (px). Mutually exclusive with `bottom`. */
  top?: number
  /** CSS `bottom` (px). Mutually exclusive with `top`. */
  bottom?: number
}

const readPersistedPosition = (): BarPosition => {
  try {
    const raw = localStorage.getItem(POSITION_STORAGE_KEY)
    if (!raw) return DEFAULT_POSITION
    const parsed = JSON.parse(raw) as BarPosition
    // Only accept shapes we recognise. Anything else falls back to default.
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      (typeof parsed.left === 'number' || typeof parsed.right === 'number') &&
      (typeof parsed.top === 'number' || typeof parsed.bottom === 'number')
    ) {
      return parsed
    }
  } catch {
    /* malformed storage — ignore */
  }
  return DEFAULT_POSITION
}

const writePersistedPosition = (pos: BarPosition) => {
  try {
    localStorage.setItem(POSITION_STORAGE_KEY, JSON.stringify(pos))
  } catch {
    /* private mode / quota — non-fatal */
  }
}

const formatDuration = (startedAtIso: string | null | undefined): string => {
  if (!startedAtIso) return '0:00'
  const start = new Date(startedAtIso).getTime()
  if (Number.isNaN(start)) return '0:00'
  const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000))
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${s.toString().padStart(2, '0')}`
}

export function MiniCallBar() {
  const ctx = useActiveCallSoft()
  const location = useLocation()
  const [, force] = useState(0)

  const hasLiveCall = ctx?.hasLiveCall ?? false

  // Tick once a second so the duration timer ticks while we're rendered.
  useEffect(() => {
    if (!hasLiveCall) return
    const id = setInterval(() => force((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [hasLiveCall])

  // ── Drag state ──
  // We track an "active" position (renders as inline top/left during
  // drag) and a "saved" position (persisted to localStorage at the
  // anchor that's currently active, so the bar stays anchored on
  // resize). On drag-end we commit the active position to saved.
  const barRef = useRef<HTMLDivElement>(null)
  const [savedPos, setSavedPos] = useState<BarPosition>(() => readPersistedPosition())
  const [dragPos, setDragPos] = useState<{ top: number; left: number } | null>(null)
  const dragOffsetRef = useRef<{ x: number; y: number } | null>(null)

  // Pointer-move listener attaches only while dragging — keeps the
  // pointermove fast-path clear on the rest of the page.
  useEffect(() => {
    if (!dragPos) return
    const onMove = (e: PointerEvent) => {
      const offset = dragOffsetRef.current
      if (!offset) return
      const el = barRef.current
      const w = el?.offsetWidth ?? 0
      const h = el?.offsetHeight ?? 0
      // Clamp to viewport so the bar can't be dragged off-screen.
      const left = Math.max(8, Math.min(window.innerWidth - w - 8, e.clientX - offset.x))
      const top = Math.max(8, Math.min(window.innerHeight - h - 8, e.clientY - offset.y))
      setDragPos({ top, left })
    }
    const onUp = () => {
      // Commit: snap to the nearest edge so resize doesn't leave the
      // bar floating in the middle. Whichever edge is closer becomes
      // the anchor.
      const el = barRef.current
      if (!el || !dragPos) {
        setDragPos(null)
        return
      }
      const w = el.offsetWidth
      const h = el.offsetHeight
      const vw = window.innerWidth
      const vh = window.innerHeight
      const distLeft = dragPos.left
      const distRight = vw - dragPos.left - w
      const distTop = dragPos.top
      const distBottom = vh - dragPos.top - h
      const next: BarPosition =
        distLeft < distRight
          ? { left: Math.max(8, distLeft) }
          : { right: Math.max(8, distRight) }
      if (distTop < distBottom) {
        next.top = Math.max(8, distTop)
      } else {
        next.bottom = Math.max(8, distBottom)
      }
      setSavedPos(next)
      writePersistedPosition(next)
      setDragPos(null)
      dragOffsetRef.current = null
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
  }, [dragPos])

  const onGripPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    const el = barRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    dragOffsetRef.current = { x: e.clientX - rect.left, y: e.clientY - rect.top }
    setDragPos({ top: rect.top, left: rect.left })
    // Capture so we keep getting events even if the pointer leaves
    // the grip handle's hit area mid-drag.
    e.currentTarget.setPointerCapture(e.pointerId)
    e.preventDefault()
  }

  if (!ctx) return null
  if (!hasLiveCall) return null
  if (ALWAYS_HIDDEN_ROUTES.has(location.pathname)) return null

  const { claimModalData, claimModalMinimized, isCallActive, hangup, reopenClaimModal } = ctx

  // On /auto-dialer the page has its own full-screen call UI, so the mini
  // bar is normally redundant there. The exception is when the rep
  // minimized the claim modal — that's the *one* time we want a
  // floating "re-open" handle on the dialer page itself.
  if (location.pathname === '/auto-dialer' && !claimModalMinimized) return null

  const callerName = claimModalData?.lead_name || 'Active call'
  const callerPhone = claimModalData?.lead_phone || ''
  const startedAt = claimModalData?.timestamp ?? null

  // Style: while dragging, render with absolute top/left from dragPos.
  // Otherwise honor whichever anchor pair the rep saved.
  const style: React.CSSProperties = dragPos
    ? { top: dragPos.top, left: dragPos.left, right: 'auto', bottom: 'auto' }
    : {
        top: savedPos.top !== undefined ? savedPos.top : 'auto',
        left: savedPos.left !== undefined ? savedPos.left : 'auto',
        right: savedPos.right !== undefined ? savedPos.right : 'auto',
        bottom: savedPos.bottom !== undefined ? savedPos.bottom : 'auto',
      }

  const handleExpand = () => {
    // Re-open the claim modal on whatever route we're currently on.
    // The modal is portaled to <body> so it renders over BEN, CRM,
    // wherever — no navigation. Reps explicitly asked for this; being
    // bounced back to /auto-dialer every time was disruptive.
    reopenClaimModal()
  }

  const handleHangup = () => {
    void hangup()
  }

  return (
    <div
      ref={barRef}
      className={`mini-call-bar${dragPos ? ' is-dragging' : ''}`}
      role="status"
      aria-live="polite"
      style={style}
    >
      <button
        type="button"
        className="mini-call-bar-grip"
        onPointerDown={onGripPointerDown}
        aria-label="Drag to reposition"
        title="Drag to move"
      >
        <GripVertical size={12} />
      </button>
      <div className="mini-call-bar-pulse" data-active={isCallActive ? 'true' : 'false'}>
        <Phone size={14} />
      </div>
      <div className="mini-call-bar-text">
        <div className="mini-call-bar-name">{callerName}</div>
        <div className="mini-call-bar-meta">
          {callerPhone && <span>{callerPhone}</span>}
          {callerPhone && <span aria-hidden> · </span>}
          <span>{formatDuration(startedAt)}</span>
        </div>
      </div>
      <button
        type="button"
        className="mini-call-bar-btn mini-call-bar-btn-secondary"
        onClick={handleExpand}
        aria-label="Expand claim modal"
        title="Expand claim modal"
      >
        <Maximize2 size={14} />
      </button>
      <button
        type="button"
        className="mini-call-bar-btn mini-call-bar-btn-danger"
        onClick={handleHangup}
        aria-label="Hang up"
        title="Hang up"
      >
        <PhoneOff size={14} />
      </button>
    </div>
  )
}

export default MiniCallBar
