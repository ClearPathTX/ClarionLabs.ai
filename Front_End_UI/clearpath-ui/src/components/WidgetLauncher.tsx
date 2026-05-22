/**
 * WidgetLauncher — single bottom-right FAB that fans out into a quarter-arc
 * of three utility widgets (B-Notes, Messenger, Help).
 *
 * Idle state: opacity drops + the button slides ~14px off the right edge so it
 * doesn't compete with page content. Hover, focus, or having the wheel open
 * brings it back to full opacity / centered. Same "tucked away" pattern the
 * old MessengerWidget FAB used.
 *
 * Unread-message badge sits on the launcher itself so users still notice new
 * DMs even when the messenger panel is hidden behind the wheel.
 */
import { useEffect, useRef, useState } from 'react'
import { Plus, StickyNote, MessagesSquare, HelpCircle } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { useUnreadCounts } from '../hooks/useUnreadCounts'
import { useWidgetLauncher, type LaunchedWidget } from '../contexts/WidgetLauncherContext'

/** Routes that should not show the launcher at all (login, marketing, etc.). */
const HIDDEN_ON_PATHS = [
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/forgot-password',
  '/privacy',
  '/cookie-policy',
  '/saas/register',
  '/saas/login',
  '/verify-email',
  '/sso/callback',
  // Full-page surfaces where the floating widgets are redundant.
  '/messages',
  '/saas/messages',
]

type WheelItem = {
  key: Exclude<LaunchedWidget, null>
  label: string
  icon: React.ReactNode
  /** Per-widget identity color so each wheel item reads distinctly. Matches
   *  the Mission Control launcher palette (violet=messages, teal=help, purple
   *  for notes). The FAB itself stays accent-teal so the wheel items pop. */
  tint: string
}

const ITEMS: WheelItem[] = [
  { key: 'notes',     label: 'B-Notes',  icon: <StickyNote className="w-4 h-4" />,    tint: '#A78BFA' /* purple-400 */ },
  { key: 'messenger', label: 'Messages', icon: <MessagesSquare className="w-4 h-4" />, tint: '#8B5CF6' /* violet-500, matches MC launcher */ },
  { key: 'help',      label: 'Help',     icon: <HelpCircle className="w-4 h-4" />,    tint: '#22C7A0' /* teal */ },
]

/** Quarter-arc layout. The fan covers 165° → 95° measured CCW from due-east,
 *  so the three icons spread cleanly above-and-to-the-left of the FAB with
 *  ~35° spacing. Radius is launcher-to-icon-center distance. */
const ARC_RADIUS = 110
const ANGLES_DEG = [165, 130, 95]

function offsetFor(index: number): { dx: number; dy: number } {
  const deg = ANGLES_DEG[index] ?? 90
  const rad = (deg * Math.PI) / 180
  return {
    dx: Math.cos(rad) * ARC_RADIUS,
    dy: -Math.sin(rad) * ARC_RADIUS,
  }
}

const FAB_SIZE = 44
const ITEM_SIZE = 40

export function WidgetLauncher() {
  const location = useLocation()
  const { open, openWidget, isWheelOpen, setWheelOpen } = useWidgetLauncher()
  const launcherRef = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState(false)
  const [hoveredItem, setHoveredItem] = useState<Exclude<LaunchedWidget, null> | null>(null)
  const { counts } = useUnreadCounts()

  // Click-outside collapses the wheel.
  useEffect(() => {
    if (!isWheelOpen) return
    const handleClick = (e: MouseEvent) => {
      if (launcherRef.current && !launcherRef.current.contains(e.target as Node)) {
        setWheelOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [isWheelOpen, setWheelOpen])

  // Esc closes the wheel.
  useEffect(() => {
    if (!isWheelOpen) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setWheelOpen(false)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [isWheelOpen, setWheelOpen])

  if (HIDDEN_ON_PATHS.includes(location.pathname)) return null
  if (!authApi.isAuthenticated()) return null
  if (authApi.isClient()) return null

  const toggleWheel = () => setWheelOpen(!isWheelOpen)

  // Idle (no hover/focus, wheel closed) → faded + slid off; otherwise full.
  // The unread badge keeps the launcher noticeable even while faded.
  const isActive = hovered || isWheelOpen
  const unread = counts.total
  const showBadge = unread > 0 && !isWheelOpen
  // Keep the FAB visible enough to spot when unread messages exist, even idle.
  const idleOpacity = unread > 0 ? 0.55 : 0.28

  return (
    <div
      ref={launcherRef}
      className="fixed z-60"
      style={{ bottom: 20, right: 20 }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setHovered(true)}
      onBlur={() => setHovered(false)}
    >
      {/* Fan-out wheel items. Each uses its own identity tint so the three
          icons read as distinct utilities (purple notes / violet messages /
          teal help) instead of identical chips. Hover: scale up + intensify
          tint + lift via shadow. */}
      {ITEMS.map((item, index) => {
        const { dx, dy } = offsetFor(index)
        const isOpenPanel = open === item.key
        const isHovered = hoveredItem === item.key
        const tint = item.tint
        const itemUnread = item.key === 'messenger' ? unread : 0

        // Tint background opacity ramps: 18% idle → 28% hovered → 33% active.
        const bgAlpha = isOpenPanel ? '33' : isHovered ? '47' : '1f'
        const borderAlpha = isOpenPanel ? '80' : isHovered ? '70' : '40'
        // Shadow strength tracks the same ramp.
        let shadow = '0 0 0 rgba(0,0,0,0)'
        if (isOpenPanel)      shadow = `0 8px 22px ${tint}55, 0 0 0 2px ${tint}33`
        else if (isHovered)   shadow = `0 10px 22px ${tint}55`
        else if (isWheelOpen) shadow = `0 6px 14px ${tint}30`

        // Inner translate (hover lift) composes with the outer arc offset.
        const arcTransform = isWheelOpen
          ? `translate(${dx}px, ${dy}px) scale(${isHovered ? 1.08 : 1})`
          : 'translate(0px, 0px) scale(0.5)'

        return (
          <button
            key={item.key}
            type="button"
            onClick={() => openWidget(item.key)}
            onMouseEnter={() => setHoveredItem(item.key)}
            onMouseLeave={() => setHoveredItem((cur) => (cur === item.key ? null : cur))}
            onFocus={() => setHoveredItem(item.key)}
            onBlur={() => setHoveredItem((cur) => (cur === item.key ? null : cur))}
            aria-label={item.label}
            title={item.label}
            className="absolute flex items-center justify-center rounded-2xl focus:outline-none focus:ring-2"
            style={{
              bottom: (FAB_SIZE - ITEM_SIZE) / 2,
              right: (FAB_SIZE - ITEM_SIZE) / 2,
              width: ITEM_SIZE,
              height: ITEM_SIZE,
              background: `${tint}${bgAlpha}`,
              border: `1px solid ${tint}${borderAlpha}`,
              color: tint,
              backdropFilter: 'blur(10px)',
              boxShadow: shadow,
              transform: arcTransform,
              opacity: isWheelOpen ? 1 : 0,
              pointerEvents: isWheelOpen ? 'auto' : 'none',
              cursor: 'pointer',
              transition: `transform 240ms cubic-bezier(0.34, 1.56, 0.64, 1) ${index * 40}ms, opacity 200ms ease ${index * 40}ms, background-color 180ms ease, border-color 180ms ease, box-shadow 180ms ease`,
            }}
          >
            {item.icon}

            {/* Hover label — small chip floating to the LEFT of the icon so
                it doesn't get clipped by the viewport edge. Only shown when
                this item is hovered (not on every wheel item). */}
            {isHovered && isWheelOpen && (
              <span
                className="absolute pointer-events-none whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] font-medium"
                style={{
                  right: ITEM_SIZE + 8,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  background: 'var(--surface-3)',
                  color: 'var(--ink)',
                  border: '1px solid var(--hairline)',
                  boxShadow: '0 4px 10px rgba(0,0,0,0.25)',
                }}
              >
                {item.label}
              </span>
            )}

            {itemUnread > 0 && isWheelOpen && (
              <span
                className="absolute flex items-center justify-center rounded-full text-[9px] font-semibold"
                style={{
                  top: -3,
                  right: -3,
                  minWidth: 16,
                  height: 16,
                  padding: '0 4px',
                  background: 'var(--accent-2)',
                  color: 'var(--accent-2-ink)',
                  boxShadow: '0 0 0 2px var(--canvas)',
                }}
              >
                {itemUnread > 99 ? '99+' : itemUnread}
              </span>
            )}
          </button>
        )
      })}

      {/* Primary launcher button. Filled accent (teal) so it reads as a
          deliberate interactive element rather than a flat chip that blends
          into the page surface. Fades + slides off when idle. */}
      <button
        type="button"
        onClick={toggleWheel}
        aria-label={isWheelOpen ? 'Close widget menu' : 'Open widget menu'}
        aria-expanded={isWheelOpen}
        className="relative flex items-center justify-center rounded-2xl focus:outline-none focus:ring-2"
        style={{
          width: FAB_SIZE,
          height: FAB_SIZE,
          background: 'var(--accent)',
          border: '1px solid var(--accent)',
          color: 'var(--accent-ink)',
          backdropFilter: 'blur(10px)',
          boxShadow: isActive
            ? '0 12px 28px rgba(0, 195, 180, 0.45), 0 4px 10px rgba(0,0,0,0.18)'
            : '0 6px 16px rgba(0, 195, 180, 0.30)',
          opacity: isActive ? 1 : idleOpacity,
          transform: isActive
            ? (isWheelOpen ? 'translateX(0px) rotate(135deg)' : 'translateX(0px) rotate(0deg)')
            : 'translateX(14px) rotate(0deg)',
          transition: 'opacity 220ms ease, transform 240ms cubic-bezier(0.34, 1.56, 0.64, 1), background-color 200ms ease, box-shadow 200ms ease',
        }}
      >
        <Plus className="w-5 h-5" strokeWidth={2.5} />
        {showBadge && (
          <span
            className="absolute flex items-center justify-center rounded-full text-[10px] font-semibold"
            style={{
              top: -4,
              right: -4,
              minWidth: 18,
              height: 18,
              padding: '0 5px',
              background: 'var(--accent-2)',
              color: 'var(--accent-2-ink)',
              boxShadow: '0 0 0 2px var(--canvas)',
            }}
          >
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>
    </div>
  )
}
