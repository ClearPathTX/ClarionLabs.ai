/**
 * CoachingBar — floating pill that's the "minimized" state of the
 * coaching session. Shows whenever the coach is actively in a session AND
 * the CoachingModal is minimized. Clicking the body re-opens the modal;
 * the red phone icon ends the session. Draggable via the grip handle on
 * the left edge — position persists per-device in localStorage so the
 * coach can park it wherever feels natural.
 *
 * Mirrors MiniCallBar for the rep's call.
 */

import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Headphones, PhoneOff, Maximize2, GripVertical, Mic, MicOff } from 'lucide-react'

import { useCoaching } from '../../contexts/CoachingContext'

const ALWAYS_HIDDEN_ROUTES = new Set([
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/forgot-password',
  '/privacy',
  '/cookie-policy',
])

const POSITION_STORAGE_KEY = 'clarion:coaching_bar_pos'
const DEFAULT_POSITION: BarPosition = { right: 16, bottom: 84 }

interface BarPosition {
  left?: number
  right?: number
  top?: number
  bottom?: number
}

const readPersistedPosition = (): BarPosition => {
  try {
    const raw = localStorage.getItem(POSITION_STORAGE_KEY)
    if (!raw) return DEFAULT_POSITION
    const parsed = JSON.parse(raw) as BarPosition
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      (typeof parsed.left === 'number' || typeof parsed.right === 'number') &&
      (typeof parsed.top === 'number' || typeof parsed.bottom === 'number')
    ) {
      return parsed
    }
  } catch {
    /* malformed storage — fall through */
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

export function CoachingBar() {
  const { session, modalMinimized, setModalMinimized, stopCoaching, device } = useCoaching()
  const location = useLocation()
  const [, force] = useState(0)
  const [stopping, setStopping] = useState(false)

  // Tick once a second so the duration label refreshes.
  useEffect(() => {
    if (!session) return
    const id = setInterval(() => force((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [session])

  // Drag state: same pattern as MiniCallBar.
  const barRef = useRef<HTMLDivElement>(null)
  const [savedPos, setSavedPos] = useState<BarPosition>(() => readPersistedPosition())
  const [dragPos, setDragPos] = useState<{ top: number; left: number } | null>(null)
  const dragOffsetRef = useRef<{ x: number; y: number } | null>(null)

  useEffect(() => {
    if (!dragPos) return
    const onMove = (e: PointerEvent) => {
      const offset = dragOffsetRef.current
      if (!offset) return
      const el = barRef.current
      const w = el?.offsetWidth ?? 0
      const h = el?.offsetHeight ?? 0
      const left = Math.max(8, Math.min(window.innerWidth - w - 8, e.clientX - offset.x))
      const top = Math.max(8, Math.min(window.innerHeight - h - 8, e.clientY - offset.y))
      setDragPos({ top, left })
    }
    const onUp = () => {
      const el = barRef.current
      if (!el || !dragPos) {
        setDragPos(null)
        return
      }
      // Snap to the nearer pair of edges so window resize doesn't leave
      // the bar floating mid-viewport.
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
    e.currentTarget.setPointerCapture(e.pointerId)
    e.preventDefault()
  }

  if (!session) return null
  if (!modalMinimized) return null
  if (ALWAYS_HIDDEN_ROUTES.has(location.pathname)) return null

  const handleStop = async (e: React.MouseEvent) => {
    e.stopPropagation()
    setStopping(true)
    try {
      await stopCoaching()
    } finally {
      setStopping(false)
    }
  }

  const handleExpand = () => {
    setModalMinimized(false)
  }

  const isConnected = !!session.joined_at
  const accent = isConnected ? 'var(--ok)' : 'var(--accent)'
  const accentSoft = isConnected ? 'var(--ok-soft)' : 'var(--accent-soft)'

  // While dragging, render with absolute top/left from dragPos. Otherwise
  // honor whichever anchor pair was saved.
  const positionStyle: React.CSSProperties = dragPos
    ? { top: dragPos.top, left: dragPos.left, right: 'auto', bottom: 'auto' }
    : {
        top: savedPos.top !== undefined ? savedPos.top : 'auto',
        left: savedPos.left !== undefined ? savedPos.left : 'auto',
        right: savedPos.right !== undefined ? savedPos.right : 'auto',
        bottom: savedPos.bottom !== undefined ? savedPos.bottom : 'auto',
      }

  return (
    <div
      ref={barRef}
      role="status"
      aria-live="polite"
      style={{
        position: 'fixed',
        zIndex: 5000,
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        padding: '6px 10px 6px 6px',
        borderRadius: 999,
        background: 'var(--surface-2)',
        border: `1px solid ${accent}`,
        boxShadow: dragPos
          ? '0 14px 36px rgba(0,0,0,.35)'
          : '0 10px 24px rgba(0,0,0,.25)',
        color: 'var(--ink)',
        fontSize: 13,
        userSelect: dragPos ? 'none' : 'auto',
        cursor: dragPos ? 'grabbing' : 'default',
        ...positionStyle,
      }}
    >
      <button
        type="button"
        onPointerDown={onGripPointerDown}
        aria-label="Drag to reposition"
        title="Drag to move"
        style={{
          width: 22,
          height: 28,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'transparent',
          border: 'none',
          padding: 0,
          color: 'var(--ink-mute)',
          cursor: dragPos ? 'grabbing' : 'grab',
          touchAction: 'none',
        }}
      >
        <GripVertical size={14} />
      </button>

      <button
        type="button"
        onClick={handleExpand}
        title="Re-open the coaching panel"
        aria-label="Re-open coaching panel"
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          background: 'transparent',
          border: 'none',
          padding: '2px 4px',
          color: 'var(--ink)',
          cursor: 'pointer',
          textAlign: 'left',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 28,
            height: 28,
            borderRadius: '50%',
            background: accentSoft,
            color: accent,
          }}
        >
          <Headphones size={14} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.2 }}>
          <div
            style={{
              fontSize: 11,
              color: accent,
              fontWeight: 600,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
            }}
          >
            {isConnected ? `Coaching · ${formatDuration(session.joined_at)}` : 'Connecting…'}
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-soft)' }}>
            {session.rep_name}
            {session.lead_name ? ` → ${session.lead_name}` : ''}
          </div>
        </div>
        <span
          aria-hidden
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 24,
            height: 24,
            borderRadius: '50%',
            background: 'var(--surface)',
            color: 'var(--ink-soft)',
            marginLeft: 4,
          }}
        >
          <Maximize2 size={11} />
        </span>
      </button>

      <button
        type="button"
        onClick={(e) => { e.stopPropagation(); device.toggleMicMute() }}
        disabled={!isConnected}
        title={device.isMicMuted ? 'Unmute mic' : 'Mute mic'}
        aria-label={device.isMicMuted ? 'Unmute mic' : 'Mute mic'}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: 30,
          height: 30,
          borderRadius: '50%',
          border: 'none',
          background: device.isMicMuted ? 'var(--crit-soft)' : 'var(--surface)',
          color: device.isMicMuted ? 'var(--crit)' : 'var(--ink-soft)',
          cursor: !isConnected ? 'not-allowed' : 'pointer',
          opacity: !isConnected ? 0.5 : 1,
        }}
      >
        {device.isMicMuted ? <MicOff size={14} /> : <Mic size={14} />}
      </button>

      <button
        type="button"
        onClick={handleStop}
        disabled={stopping}
        title="Stop coaching"
        aria-label="Stop coaching"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: 30,
          height: 30,
          borderRadius: '50%',
          border: 'none',
          background: 'var(--crit-soft)',
          color: 'var(--crit)',
          cursor: stopping ? 'not-allowed' : 'pointer',
          opacity: stopping ? 0.5 : 1,
        }}
      >
        <PhoneOff size={14} />
      </button>
    </div>
  )
}
