import { useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'

interface MADrawerProps {
  open: boolean
  onClose: () => void
  title?: string
  children: ReactNode
  /** Optional sub-line shown below the title in the eyebrow line. */
  subtitle?: string
  /** Override the default 480px panel width. */
  width?: number
}

/**
 * MADrawer — slide-in side panel for drill-down detail surfaces in the
 * Meta Ads dashboard. Portal-mounted to document.body, slides from the right,
 * dismissible via ESC or backdrop click.
 *
 * Internal markup uses the .meta-slab chrome class once Workstream A lands
 * the new tokens; until then we fall back to inline styles using Clarion
 * tokens (var(--surface), var(--hairline), var(--shadow-overlay)) so the
 * component is theme-aware and standalone.
 */
export function MADrawer({
  open,
  onClose,
  title,
  subtitle,
  children,
  width = 480,
}: MADrawerProps) {
  const panelRef = useRef<HTMLDivElement | null>(null)

  // ESC closes
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  // Focus the panel on open so screen readers + keyboard land here.
  useEffect(() => {
    if (open && panelRef.current) {
      panelRef.current.focus()
    }
  }, [open])

  // Lock body scroll while drawer is open.
  useEffect(() => {
    if (!open) return
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = prev
    }
  }, [open])

  if (!open) return null

  const node = (
    <div
      role="presentation"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1200,
        pointerEvents: 'auto',
      }}
    >
      {/* Backdrop */}
      <div
        onClick={onClose}
        aria-hidden="true"
        style={{
          position: 'absolute',
          inset: 0,
          background: 'rgba(8, 12, 18, 0.55)',
          backdropFilter: 'blur(2px)',
          WebkitBackdropFilter: 'blur(2px)',
          opacity: 1,
          transition: 'opacity 180ms ease-out',
        }}
      />

      {/* Slide-in panel */}
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={title || 'Detail panel'}
        tabIndex={-1}
        className="meta-slab"
        style={{
          position: 'absolute',
          top: 0,
          right: 0,
          height: '100vh',
          width,
          maxWidth: '100vw',
          background: 'var(--surface, #11161d)',
          color: 'var(--ink, #e6edf3)',
          borderLeft: '1px solid var(--hairline, rgba(30,58,95,0.45))',
          boxShadow: 'var(--shadow-overlay, 0 24px 48px rgba(0,0,0,0.45))',
          borderTopLeftRadius: 'var(--r-card, 14px)',
          borderBottomLeftRadius: 'var(--r-card, 14px)',
          display: 'flex',
          flexDirection: 'column',
          outline: 'none',
          transform: 'translateX(0)',
          transition: 'transform 220ms cubic-bezier(0.2, 0.7, 0.2, 1)',
          animation: 'meta-drawer-slide-in 220ms cubic-bezier(0.2, 0.7, 0.2, 1) both',
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: '14px 18px',
            borderBottom: '1px solid var(--hairline, rgba(30,58,95,0.45))',
            flex: '0 0 auto',
          }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            {title && (
              <div
                style={{
                  fontSize: 14,
                  fontWeight: 600,
                  color: 'var(--ink, #e6edf3)',
                  letterSpacing: '-0.01em',
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {title}
              </div>
            )}
            {subtitle && (
              <div
                style={{
                  fontSize: 11,
                  color: 'var(--ink-mute, #8b95a5)',
                  marginTop: 2,
                  letterSpacing: '0.04em',
                  textTransform: 'uppercase',
                }}
              >
                {subtitle}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            style={{
              width: 28,
              height: 28,
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              border: '1px solid var(--hairline-2, rgba(30,58,95,0.5))',
              background: 'transparent',
              color: 'var(--ink-soft, #b8c1cc)',
              borderRadius: 'var(--r-md, 8px)',
              cursor: 'pointer',
              transition: 'background 120ms ease-out, color 120ms ease-out',
            }}
            onMouseEnter={e => {
              e.currentTarget.style.background = 'var(--surface-2, rgba(30,58,95,0.25))'
              e.currentTarget.style.color = 'var(--ink, #e6edf3)'
            }}
            onMouseLeave={e => {
              e.currentTarget.style.background = 'transparent'
              e.currentTarget.style.color = 'var(--ink-soft, #b8c1cc)'
            }}
          >
            <X size={14} />
          </button>
        </div>

        {/* Body */}
        <div
          style={{
            flex: 1,
            minHeight: 0,
            overflowY: 'auto',
            padding: 18,
          }}
        >
          {children}
        </div>
      </div>

      {/* Slide-in keyframes — scoped to the drawer so they don't leak. */}
      <style>{`
        @keyframes meta-drawer-slide-in {
          from { transform: translateX(24px); opacity: 0; }
          to   { transform: translateX(0);    opacity: 1; }
        }
      `}</style>
    </div>
  )

  return createPortal(node, document.body)
}
